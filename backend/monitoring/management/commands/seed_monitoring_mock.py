from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from monitoring import mock_data
from monitoring.external_services import disable_removed_services
from monitoring.internet_lines import seed_default_internet_lines
from monitoring.models import (
    CheckState,
    ComponentCheck,
    IncidentStatus,
    InternetLine,
    InternetLineProbe,
    MonitoredService,
    Park,
    ParkMetric,
    PollStatus,
    ServiceIncident,
    ServicePollLog,
    ServiceSnapshot,
    ServiceType,
    Severity,
    Status,
    StatusRule,
)


class Command(BaseCommand):
    help = "Заполняет админку mock-данными мониторинга: сервисы, парки, история, логи и инциденты."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Удалить текущие monitoring-данные перед сидированием.")
        parser.add_argument(
            "--skip-if-services-exist",
            action="store_true",
            help="Не сидировать данные, если сервисы мониторинга уже есть.",
        )

    def handle(self, *args, **options):
        if options["reset"]:
            self.reset_data()

        internet_lines_count = seed_default_internet_lines()
        disable_removed_services()
        if not options["reset"] and options["skip_if_services_exist"] and MonitoredService.objects.exists():
            self.stdout.write(
                f"Monitoring mock data already exists, service seed skipped; internet lines synced: {internet_lines_count}."
            )
            return

        parks = self.seed_parks()
        created_services = 0
        created_snapshots = 0
        created_incidents = 0

        for service_data in mock_data.DASHBOARD_SERVICES:
            service = self.upsert_service(service_data)
            created_services += 1
            poll_log = self.create_poll_log(service, service_data)
            snapshot = self.create_snapshot(service, service_data)
            created_snapshots += 1
            self.create_child_metrics(snapshot, service_data, parks)
            self.create_status_rules(service, service_data)
            created_incidents += self.create_incidents(service, service_data, snapshot, poll_log, parks)

        self.stdout.write(self.style.SUCCESS(
            f"Готово: сервисов {created_services}, интернет-линий {internet_lines_count}, "
            f"снимков {created_snapshots}, инцидентов {created_incidents}."
        ))

    def reset_data(self):
        InternetLineProbe.objects.all().delete()
        InternetLine.objects.all().delete()
        ServiceIncident.objects.all().delete()
        ComponentCheck.objects.all().delete()
        ParkMetric.objects.all().delete()
        ServiceSnapshot.objects.all().delete()
        ServicePollLog.objects.all().delete()
        StatusRule.objects.all().delete()
        MonitoredService.objects.all().delete()
        Park.objects.all().delete()

    def seed_parks(self) -> dict[str, Park]:
        parks = {}
        for index, park_name in enumerate(mock_data.PARKS, start=1):
            code = mock_data.park_id(park_name)
            park, _ = Park.objects.update_or_create(
                code=code,
                defaults={
                    "name": park_name,
                    "city": park_name.split()[0],
                    "sort_order": index,
                    "is_active": True,
                },
            )
            parks[park_name] = park
        return parks

    def upsert_service(self, data: dict) -> MonitoredService:
        service_type = ServiceType.PARK_TABLE if data["type"] == "park-table" else ServiceType.APP
        is_internet_lines = data["service_id"] == "internet_lines"
        service, _ = MonitoredService.objects.update_or_create(
            service_id=data["service_id"],
            defaults={
                "name": data["name"],
                "endpoint_slug": data["endpoint"],
                "service_type": service_type,
                "unit": data.get("unit", ""),
                "meta_label": data.get("metaLabel", ""),
                "has_park_breakdown": service_type == ServiceType.PARK_TABLE,
                "is_active": True,
                "status": normalize_status(data["status"]),
                "poll_interval_seconds": 60 if data["service_id"] == "internet_lines" else 300,
                "source_url": "" if is_internet_lines else f"https://example.local/api/{data['endpoint']}",
                "config": (
                    {"mode": "icmp", "history_hours": 24}
                    if is_internet_lines
                    else {"mode": "mock", "endpoint": data["endpoint"]}
                ),
                "thresholds": default_thresholds(data),
                "last_poll_at": mock_data.updated_at(data["updated"]),
                "last_success_at": mock_data.updated_at(data["updated"]) if data["status"] != "down" else None,
                "last_error_at": mock_data.updated_at(data["updated"]) if data["status"] != "working" else None,
            },
        )
        return service

    def create_poll_log(self, service: MonitoredService, data: dict) -> ServicePollLog:
        status = PollStatus.SUCCESS if data["status"] == "working" else PollStatus.WARNING
        error_message = ""
        error_details = {}
        if data["status"] != "working":
            issue = next((item for item in data.get("issues", []) if item.get("tone") != "ok"), None)
            error_message = issue["text"] if issue else "Есть проверки с предупреждением"
            error_details = {
                "service_status": data["status"],
                "issues": data.get("issues", []),
                "checks": data.get("checks", []),
            }

        return ServicePollLog.objects.create(
            service=service,
            started_at=mock_data.updated_at(data["updated"]),
            finished_at=mock_data.updated_at(data["updated"]),
            duration_ms=180 + len(data["name"]) * 3,
            status=status,
            triggered_by="scheduled",
            endpoint_url=f"https://example.local/api/{data['endpoint']}",
            http_status=200,
            request_payload={"date": timezone.localdate().isoformat(), "days": 7},
            response_payload={"status": data["status"], "mock": True},
            error_code="MOCK_WARNING" if error_message else "",
            error_message=error_message,
            error_details=error_details,
        )

    def create_snapshot(self, service: MonitoredService, data: dict) -> ServiceSnapshot:
        today_value = mock_data.service_today(data)
        week_value = mock_data.service_week(data)
        if isinstance(today_value, int):
            today_value = {"value": today_value}
        if isinstance(week_value, int):
            week_value = {"value": week_value}

        return ServiceSnapshot.objects.create(
            service=service,
            business_date=timezone.localdate(),
            snapshot_at=mock_data.updated_at(data["updated"]),
            status=normalize_status(data["status"]),
            today_value=today_value,
            week_value=week_value,
            errors_count=data.get("errors", 0),
            parks_count=len(data.get("rows", [])),
            display_payload=data,
            raw_payload={"source": "mock", "payload": data},
        )

    def create_child_metrics(self, snapshot: ServiceSnapshot, data: dict, parks: dict[str, Park]):
        if data["type"] == "park-table":
            dates = mock_data.date_range()
            for row in data["rows"]:
                current = row["values"][-1]
                values = []
                for index, value in enumerate(row["values"]):
                    item = {"date": dates[index], "status": normalize_row_state(row, index)}
                    if isinstance(value, list):
                        item.update({"entries": value[0], "exits": value[1]})
                    else:
                        item["value"] = value
                    values.append(item)

                ParkMetric.objects.create(
                    snapshot=snapshot,
                    park=parks[row["park"]],
                    status=normalize_status(normalize_row_state(row, len(row["values"]) - 1)),
                    today_value=cell_value(current),
                    values_7_days=values,
                    errors_count=1 if normalize_row_state(row, len(row["values"]) - 1) != "ok" else 0,
                    last_event_at=snapshot.snapshot_at,
                    details={"last_7_days_total": mock_data.total_cells(row["values"])},
                )
            return

        for index, check in enumerate(data.get("checks", []), start=1):
            ComponentCheck.objects.create(
                snapshot=snapshot,
                key=f"check_{index}",
                label=check["label"],
                state=normalize_check_state(check["state"]),
                value=check.get("value", ""),
                details={"source": "mock"},
            )

    def create_status_rules(self, service: MonitoredService, data: dict):
        if service.status_rules.exists():
            return

        StatusRule.objects.create(
            service=service,
            name="Ошибки за день",
            metric_key="errors_count",
            operator="gte",
            warning_value=1,
            down_value=10,
            description="Базовое mock-правило: warning при любой ошибке, down при 10+ ошибках.",
        )
        if data["type"] == "park-table":
            StatusRule.objects.create(
                service=service,
                name="Нет свежих данных по парку",
                metric_key="park.status",
                operator="eq",
                warning_value=None,
                down_value=None,
                description="Если по парку нет свежих данных, карточка должна закрепиться в TV-ротации.",
            )

    def create_incidents(self, service: MonitoredService, data: dict, snapshot: ServiceSnapshot, poll_log: ServicePollLog, parks: dict[str, Park]) -> int:
        if service.service_id in {"internet_lines", "avatracker", "restaurant_qr", "kso_park", "nps", "gis_reviews"}:
            return 0

        count = 0

        for issue in data.get("issues", []):
            if issue.get("tone") == "ok":
                continue
            park = find_park(issue["text"], parks)
            ServiceIncident.objects.create(
                service=service,
                park=park,
                snapshot=snapshot,
                poll_log=poll_log,
                severity=normalize_severity(issue.get("tone", "warning")),
                status=IncidentStatus.OPEN,
                title=issue["text"][:220],
                message=issue["text"],
                error_code="MOCK_SERVICE_ISSUE",
                error_details={
                    "issue": issue,
                    "source_endpoint": service.endpoint_slug,
                    "raw_status": data["status"],
                },
                first_seen_at=snapshot.snapshot_at,
                last_seen_at=snapshot.snapshot_at,
            )
            count += 1

        if data["type"] == "app" and data["status"] != "working":
            bad_check = next((check for check in data.get("checks", []) if check.get("state") != "ok"), None)
            message = f"{bad_check['label']}: {bad_check['value']}" if bad_check else "Сервис требует внимания"
            ServiceIncident.objects.create(
                service=service,
                snapshot=snapshot,
                poll_log=poll_log,
                severity=Severity.WARNING,
                status=IncidentStatus.OPEN,
                title=message[:220],
                message=message,
                error_code="MOCK_COMPONENT_WARNING",
                error_details={
                    "check": bad_check,
                    "checks": data.get("checks", []),
                    "stats": data.get("stats", []),
                },
                first_seen_at=snapshot.snapshot_at,
                last_seen_at=snapshot.snapshot_at,
            )
            count += 1

        return count


def normalize_status(value: str) -> str:
    if value == "ok":
        return Status.WORKING
    if value == "warn":
        return Status.WARNING
    return value if value in Status.values else Status.NO_DATA


def normalize_check_state(value: str) -> str:
    if value == "warn":
        return CheckState.WARNING
    return value if value in CheckState.values else CheckState.NO_DATA


def normalize_severity(value: str) -> str:
    if value == "warn":
        return Severity.WARNING
    if value == "warning":
        return Severity.WARNING
    if value == "down":
        return Severity.DOWN
    return Severity.INFO


def normalize_row_state(row: dict, index: int) -> str:
    state = row.get("states", {}).get(index) or row.get("states", {}).get(str(index)) or "ok"
    return state


def cell_value(value):
    if isinstance(value, list):
        return {"in": value[0], "out": value[1]}
    return {"value": value}


def find_park(message: str, parks: dict[str, Park]) -> Park | None:
    for name, park in parks.items():
        short_name = name.replace("Almaty ", "").replace("Astana ", "").replace("Karaganda ", "").replace("Taraz ", "").replace("Shymkent ", "")
        if name in message or short_name in message:
            return park
    return None


def default_thresholds(data: dict) -> dict:
    return {
        "errors_warning": 1,
        "errors_down": 10,
        "no_data_minutes": 15,
        "tv_pin_when_status": ["warning", "down", "no_data"],
        "mock_errors": data.get("errors", 0),
    }
