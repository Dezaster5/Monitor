from __future__ import annotations

from django.db import OperationalError, ProgrammingError
from django.utils import timezone

from . import mock_data
from .models import IncidentStatus, MonitoredService, ServiceIncident, ServiceSnapshot


def dashboard_payload() -> dict:
    db_payload = _safe(db_dashboard_payload)
    return db_payload or mock_data.dashboard_payload()


def services_summary() -> list[dict]:
    db_payload = _safe(db_services_summary)
    return db_payload or mock_data.services_summary()


def get_service_by_id(service_id: str) -> dict | None:
    db_payload = _safe(lambda: db_service_payload(service_id=service_id))
    if db_payload:
        return db_payload

    service = mock_data.get_service_by_id(service_id)
    return mock_data.service_payload(service) if service else None


def get_service_by_endpoint(endpoint: str) -> dict | None:
    db_payload = _safe(lambda: db_service_payload(endpoint_slug=endpoint))
    if db_payload:
        return db_payload

    service = mock_data.get_service_by_endpoint(endpoint)
    return mock_data.service_payload(service) if service else None


def db_dashboard_payload() -> dict | None:
    services = list(MonitoredService.objects.filter(is_active=True).order_by("name"))
    if not services:
        return None

    latest = latest_snapshots(services)
    if not latest:
        return None

    service_items = []
    for service in services:
        snapshot = latest.get(service.id)
        if not snapshot:
            continue
        display = dict(snapshot.display_payload or {})
        display.setdefault("service_id", service.service_id)
        display.setdefault("endpoint", service.endpoint_slug)
        display.setdefault("name", service.name)
        display.setdefault("type", service.service_type)
        display["status"] = snapshot.status
        service_items.append(display)

    if not service_items:
        return None

    return {
        "generated_at": timezone.now().isoformat(),
        "date_labels": mock_data.date_range(),
        "refresh_interval_seconds": 45,
        "park_rotation_seconds": 30,
        "app_rotation_seconds": 18,
        "counts": build_counts(service_items),
        "services": service_items,
        "events": incident_events(),
    }


def db_services_summary() -> list[dict] | None:
    services = list(MonitoredService.objects.filter(is_active=True).order_by("name"))
    if not services:
        return None

    return [
        {
            "service_id": service.service_id,
            "endpoint": f"/api/v1/monitoring/{service.endpoint_slug}",
            "name": service.name,
            "status": service.status,
            "type": service.service_type,
            "updated_at": service.last_poll_at.isoformat() if service.last_poll_at else None,
            "is_active": service.is_active,
            "poll_interval_seconds": service.poll_interval_seconds,
        }
        for service in services
    ]


def db_service_payload(service_id: str | None = None, endpoint_slug: str | None = None) -> dict | None:
    filters = {"is_active": True}
    if service_id:
        filters["service_id"] = service_id
    if endpoint_slug:
        filters["endpoint_slug"] = endpoint_slug

    service = MonitoredService.objects.filter(**filters).first()
    if not service:
        return None

    snapshot = service.snapshots.order_by("-snapshot_at").first()
    if not snapshot:
        return None

    payload = {
        "service": service.service_id,
        "name": service.name,
        "status": snapshot.status,
        "updated_at": snapshot.snapshot_at.isoformat(),
        "endpoint": f"/api/v1/monitoring/{service.endpoint_slug}",
        "period": {
            "date": snapshot.business_date.isoformat(),
            "date_from": mock_data.date_range()[0],
            "date_to": snapshot.business_date.isoformat(),
            "days": 7,
        },
        "totals": totals_from_snapshot(service, snapshot),
        "display": snapshot.display_payload,
        "raw_payload": snapshot.raw_payload,
        "incidents": [
            {
                "severity": incident.severity,
                "status": incident.status,
                "title": incident.title,
                "message": incident.message,
                "error_code": incident.error_code,
                "error_details": incident.error_details,
                "last_seen_at": incident.last_seen_at.isoformat(),
            }
            for incident in service.incidents.exclude(status=IncidentStatus.RESOLVED).order_by("-last_seen_at")[:10]
        ],
        "poll_logs": [
            {
                "started_at": poll.started_at.isoformat(),
                "status": poll.status,
                "http_status": poll.http_status,
                "duration_ms": poll.duration_ms,
                "error_code": poll.error_code,
                "error_message": poll.error_message,
            }
            for poll in service.poll_logs.order_by("-started_at")[:10]
        ],
    }

    if service.service_type == "park-table":
        payload["parks"] = [
            {
                "park_id": metric.park.code,
                "park_name": metric.park.name,
                "status": metric.status,
                "today": metric.today_value,
                "last_7_days_total": metric.details.get("last_7_days_total"),
                "days": metric.values_7_days,
                "errors_count": metric.errors_count,
                "last_event_at": metric.last_event_at.isoformat() if metric.last_event_at else None,
            }
            for metric in snapshot.park_metrics.select_related("park").all()
        ]
    else:
        payload["stats"] = snapshot.display_payload.get("stats", [])
        payload["checks"] = [
            {
                "key": check.key,
                "label": check.label,
                "state": check.state,
                "value": check.value,
                "details": check.details,
            }
            for check in snapshot.component_checks.all()
        ]

    return payload


def latest_snapshots(services: list[MonitoredService]) -> dict[int, ServiceSnapshot]:
    """Newest snapshot per service.

    Queried one service at a time so the (service, -snapshot_at) index returns a
    single row each. Fetching the whole queryset and keeping the first row per
    service instead walked the entire history - every snapshot ever recorded,
    with its JSON payloads - which grew past available memory and made gunicorn
    workers die with WORKER TIMEOUT / SIGKILL, surfacing as 504 on the dashboard.
    """
    latest = {}
    for service in services:
        snapshot = (
            ServiceSnapshot.objects
            .filter(service_id=service.id)
            .order_by("-snapshot_at")
            .first()
        )
        if snapshot:
            # The caller already holds the service, so avoid a lookup per row.
            snapshot.service = service
            latest[service.id] = snapshot
    return latest


def build_counts(services: list[dict]) -> dict:
    counts = {"working": 0, "warning": 0, "down": 0, "no_data": 0}
    for service in services:
        counts[service.get("status", "no_data")] = counts.get(service.get("status", "no_data"), 0) + 1
    return counts


def incident_events() -> list[dict]:
    incidents = (
        ServiceIncident.objects
        .exclude(status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED])
        .select_related("service", "park")
        .order_by("-severity", "-last_seen_at")[:20]
    )
    events = []
    for incident in incidents:
        service_name = incident.service.name
        if incident.park:
            service_name = f"{service_name} · {incident.park.name}"
        events.append({
            "lvl": "down" if incident.severity == "down" else "warning",
            "svc": service_name,
            "txt": incident.message,
        })
    return events


def totals_from_snapshot(service: MonitoredService, snapshot: ServiceSnapshot) -> dict:
    if service.service_id == "avapass":
        return {
            "registered_today": snapshot.display_payload.get("today"),
            "registered_yesterday": snapshot.display_payload.get("secondaryValue"),
            "errors_count": snapshot.errors_count,
        }
    if service.service_id == "access_control" and isinstance(snapshot.today_value, dict):
        # Polled snapshots wrap the pair as {"value": {"in", "out"}}; mock seeds did not.
        today = snapshot.today_value.get("value", snapshot.today_value)
        week = snapshot.week_value.get("value", snapshot.week_value) if isinstance(snapshot.week_value, dict) else {}
        today = today if isinstance(today, dict) else {}
        week = week if isinstance(week, dict) else {}
        return {
            "entries_today": today.get("in", 0),
            "exits_today": today.get("out", 0),
            "entries_last_7_days": week.get("in", 0),
            "exits_last_7_days": week.get("out", 0),
            "parks_count": snapshot.parks_count,
            "errors_count": snapshot.errors_count,
        }
    return {
        "today": snapshot.today_value,
        "last_7_days": snapshot.week_value,
        "parks_count": snapshot.parks_count,
        "errors_count": snapshot.errors_count,
    }


def _safe(func):
    try:
        return func()
    except (OperationalError, ProgrammingError):
        return None
