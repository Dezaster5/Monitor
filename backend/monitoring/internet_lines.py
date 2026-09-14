from __future__ import annotations

import re
import subprocess
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from time import monotonic

from django.db import transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone

from .models import (
    CheckState,
    ComponentCheck,
    IncidentStatus,
    InternetLine,
    InternetLineProbe,
    InternetLineState,
    MonitoredService,
    PollStatus,
    ServiceIncident,
    ServicePollLog,
    ServiceSnapshot,
    ServiceType,
    Severity,
    Status,
)


DEFAULT_INTERNET_LINES = [
    {
        "code": "almaty-vm-megatel",
        "location_code": "almaty-vm",
        "location_name": "Water world Almaty",
        "provider": "MEGATEL-NET",
        "host": "46.8.25.195",
        "sort_order": 10,
    },
    {
        "code": "almaty-zm-bazis",
        "location_code": "almaty-zm",
        "location_name": "Winter world Almaty",
        "provider": "BAZIS-TELECOM",
        "host": "89.107.99.103",
        "sort_order": 20,
    },
    {
        "code": "almaty-zm-nls",
        "location_code": "almaty-zm",
        "location_name": "Winter world Almaty",
        "provider": "NLS",
        "host": "87.255.198.245",
        "sort_order": 21,
    },
    {
        "code": "astana-line-1",
        "location_code": "astana",
        "location_name": "Water world Astana",
        "provider": "Канал 1",
        "host": "195.189.70.133",
        "sort_order": 30,
    },
    {
        "code": "astana-line-2",
        "location_code": "astana",
        "location_name": "Water world Astana",
        "provider": "Канал 2",
        "host": "45.8.119.9",
        "sort_order": 31,
    },
    {
        "code": "duman-kaznetcom",
        "location_code": "duman",
        "location_name": "Magic forest Almaty",
        "provider": "KazNetCom",
        "host": "194.31.135.29",
        "sort_order": 40,
    },
    {
        "code": "duman-nls",
        "location_code": "duman",
        "location_name": "Magic forest Almaty",
        "provider": "NLS",
        "host": "79.143.23.229",
        "sort_order": 41,
    },
    {
        "code": "almaty-rw-freedom",
        "location_code": "almaty-rw",
        "location_name": "Rock world Almaty",
        "provider": "Freedom",
        "host": "128.127.102.154",
        "sort_order": 50,
    },
    {
        "code": "almaty-rw-smartnet",
        "location_code": "almaty-rw",
        "location_name": "Rock world Almaty",
        "provider": "SmartNet",
        "host": "151.236.194.194",
        "sort_order": 51,
    },
    {
        "code": "karaganda-line-1",
        "location_code": "karaganda",
        "location_name": "Rock world Karaganda",
        "provider": "Канал 1",
        "host": "195.245.99.54",
        "sort_order": 60,
    },
    {
        "code": "karaganda-line-2",
        "location_code": "karaganda",
        "location_name": "Rock world Karaganda",
        "provider": "Канал 2",
        "host": "185.217.188.151",
        "sort_order": 61,
    },
    {
        "code": "shymkent-line-1",
        "location_code": "shymkent",
        "location_name": "Winter world Shymkent",
        "provider": "Канал 1",
        "host": "91.132.148.130",
        "sort_order": 70,
    },
    {
        "code": "shymkent-line-2",
        "location_code": "shymkent",
        "location_name": "Winter world Shymkent",
        "provider": "Канал 2",
        "host": "2.135.236.58",
        "sort_order": 71,
    },
    # Tashkent is reached across the border at ~107 ms, so the default 100 ms
    # warning threshold would keep both lines permanently in "warning".
    {
        "code": "tashkent-isp-1",
        "location_code": "tashkent",
        "location_name": "Rock world Tashkent",
        "provider": "ISP 1",
        "host": "91.240.13.61",
        "sort_order": 80,
        "warning_latency_ms": 200,
    },
    {
        "code": "tashkent-isp-2",
        "location_code": "tashkent",
        "location_name": "Rock world Tashkent",
        "provider": "ISP 2",
        "host": "94.158.55.109",
        "sort_order": 81,
        "warning_latency_ms": 200,
    },
]

PACKET_LOSS_RE = re.compile(r"([\d.]+)%\s+packet loss")
RTT_RE = re.compile(r"(?:rtt|round-trip).*?=\s*[\d.]+/([\d.]+)/")


def seed_default_internet_lines() -> int:
    count = 0
    for item in DEFAULT_INTERNET_LINES:
        defaults = {
            "is_active": True,
            "ping_count": 3,
            "timeout_seconds": 2,
            "warning_latency_ms": 100,
            **item,
        }
        code = defaults.pop("code")
        InternetLine.objects.get_or_create(code=code, defaults=defaults)
        count += 1
    return count


def ensure_internet_service() -> MonitoredService:
    service, _ = MonitoredService.objects.get_or_create(
        service_id="internet_lines",
        defaults={
            "name": "Линии провайдеров",
            "endpoint_slug": "internet-lines",
            "service_type": ServiceType.APP,
            "unit": "линий online",
            "meta_label": "доступность 24ч",
            "is_active": True,
            "poll_interval_seconds": 60,
            "source_url": "",
            "timeout_seconds": 3,
            "config": {"probe": "icmp", "history_hours": 24},
            "thresholds": {
                "availability_warning": 99,
                "availability_down": 80,
                "retention_days": 30,
            },
        },
    )
    return service


def ping_target(line: InternetLine) -> dict:
    command = [
        "ping",
        "-n",
        "-c",
        str(line.ping_count),
        "-W",
        str(line.timeout_seconds),
        line.host,
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=(line.timeout_seconds * line.ping_count) + 3,
            check=False,
        )
    except FileNotFoundError:
        return {
            "is_online": False,
            "latency_ms": None,
            "packet_loss_percent": 100.0,
            "error_message": "Команда ping не установлена",
        }
    except subprocess.TimeoutExpired:
        return {
            "is_online": False,
            "latency_ms": None,
            "packet_loss_percent": 100.0,
            "error_message": f"Ping превысил таймаут {line.timeout_seconds * line.ping_count + 3} сек",
        }

    output = f"{completed.stdout}\n{completed.stderr}"
    loss_match = PACKET_LOSS_RE.search(output)
    rtt_match = RTT_RE.search(output)
    packet_loss = float(loss_match.group(1)) if loss_match else (0.0 if completed.returncode == 0 else 100.0)
    latency = float(rtt_match.group(1)) if rtt_match else None
    is_online = packet_loss < 100 and latency is not None

    error_message = ""
    if not is_online:
        error_message = last_meaningful_line(output) or "IP не отвечает на ICMP"
    elif packet_loss > 0:
        error_message = f"Потеря пакетов {packet_loss:.1f}%"

    return {
        "is_online": is_online,
        "latency_ms": latency,
        "packet_loss_percent": packet_loss,
        "error_message": error_message,
    }


def poll_internet_lines() -> dict:
    started_at = timezone.now()
    started_clock = monotonic()
    service = ensure_internet_service()
    lines = list(InternetLine.objects.filter(is_active=True).order_by("sort_order", "location_name", "provider"))

    with ThreadPoolExecutor(max_workers=max(1, min(8, len(lines)))) as executor:
        results = list(executor.map(ping_target, lines)) if lines else []

    with transaction.atomic():
        for line, result in zip(lines, results):
            save_probe(line, result, started_at)

        ServiceSnapshot.objects.filter(service=service, snapshot_at__gt=started_at).update(
            snapshot_at=started_at - timedelta(seconds=1)
        )
        payload = build_internet_lines_payload(lines, started_at)
        duration_ms = round((monotonic() - started_clock) * 1000)
        poll_log = create_poll_log(service, payload, results, started_at, duration_ms)
        snapshot = create_snapshot(service, payload, results, started_at)
        create_component_checks(snapshot, payload)
        sync_incidents(service, snapshot, poll_log, payload)
        update_service_state(service, payload, started_at)

        retention_days = int(service.thresholds.get("retention_days", 30))
        retention_before = started_at - timedelta(days=retention_days)
        InternetLineProbe.objects.filter(checked_at__lt=retention_before).delete()
        ServiceSnapshot.objects.filter(service=service, snapshot_at__lt=retention_before).delete()
        ServicePollLog.objects.filter(service=service, started_at__lt=retention_before).delete()

    return payload


def save_probe(line: InternetLine, result: dict, checked_at) -> None:
    latency = decimal_or_none(result["latency_ms"])
    packet_loss = decimal_or_none(result["packet_loss_percent"])
    InternetLineProbe.objects.create(
        line=line,
        checked_at=checked_at,
        is_online=result["is_online"],
        latency_ms=latency,
        packet_loss_percent=packet_loss,
        error_message=result["error_message"],
    )

    line.last_state = InternetLineState.ONLINE if result["is_online"] else InternetLineState.OFFLINE
    line.last_checked_at = checked_at
    line.last_latency_ms = latency
    line.last_packet_loss_percent = packet_loss
    line.last_error = result["error_message"]
    if result["is_online"]:
        line.last_success_at = checked_at
        line.consecutive_failures = 0
    else:
        line.consecutive_failures += 1
    line.save(update_fields=[
        "last_state",
        "last_checked_at",
        "last_success_at",
        "last_latency_ms",
        "last_packet_loss_percent",
        "last_error",
        "consecutive_failures",
        "updated_at",
    ])


def build_internet_lines_payload(lines: list[InternetLine] | None = None, generated_at=None) -> dict:
    generated_at = generated_at or timezone.now()
    lines = lines if lines is not None else list(
        InternetLine.objects.filter(is_active=True).order_by("sort_order", "location_name", "provider")
    )
    cutoff = generated_at - timedelta(hours=24)
    aggregates = {
        row["line_id"]: row
        for row in (
            InternetLineProbe.objects
            .filter(line__in=lines, checked_at__gte=cutoff)
            .values("line_id")
            .annotate(
                probes_count=Count("id"),
                online_count=Count("id", filter=Q(is_online=True)),
                average_latency_ms=Avg("latency_ms", filter=Q(is_online=True)),
            )
        )
    }

    grouped: OrderedDict[str, dict] = OrderedDict()
    total_probes = 0
    successful_probes = 0
    online_lines = 0

    for line in lines:
        aggregate = aggregates.get(line.id, {})
        probe_count = aggregate.get("probes_count", 0)
        success_count = aggregate.get("online_count", 0)
        total_probes += probe_count
        successful_probes += success_count
        availability = percentage(success_count, probe_count) if probe_count else None
        if line.last_state == InternetLineState.ONLINE:
            online_lines += 1

        line_status = line_display_status(line, availability)
        recent_probes = list(
            line.probes.order_by("-checked_at").values_list("is_online", flat=True)[:18]
        )
        line_item = {
            "code": line.code,
            "provider": line.provider,
            "host": line.host,
            "status": line_status,
            "state": line.last_state,
            "latency_ms": number_or_none(line.last_latency_ms),
            "average_latency_ms_24h": number_or_none(aggregate.get("average_latency_ms")),
            "packet_loss_percent": number_or_none(line.last_packet_loss_percent),
            "availability_24h": availability,
            "last_checked_at": line.last_checked_at.isoformat() if line.last_checked_at else None,
            "last_success_at": line.last_success_at.isoformat() if line.last_success_at else None,
            "consecutive_failures": line.consecutive_failures,
            "error": line.last_error,
            "history": list(reversed(recent_probes)),
        }

        group = grouped.setdefault(line.location_code, {
            "code": line.location_code,
            "name": line.location_name,
            "lines": [],
        })
        group["lines"].append(line_item)

    locations = []
    for group in grouped.values():
        group_lines = group["lines"]
        group_online = sum(1 for line in group_lines if line["state"] == InternetLineState.ONLINE)
        group_known = sum(1 for line in group_lines if line["state"] != InternetLineState.UNKNOWN)
        line_availabilities = [line["availability_24h"] for line in group_lines if line["availability_24h"] is not None]
        group_availability = round(sum(line_availabilities) / len(line_availabilities), 2) if line_availabilities else None

        if group_known == 0:
            group_status = Status.NO_DATA
        elif group_online == 0:
            group_status = Status.DOWN
        elif group_online < len(group_lines) or any(line["status"] == Status.WARNING for line in group_lines):
            group_status = Status.WARNING
        else:
            group_status = Status.WORKING

        locations.append({
            **group,
            "status": group_status,
            "online_lines": group_online,
            "total_lines": len(group_lines),
            "availability_24h": group_availability,
        })

    if not locations:
        overall_status = Status.NO_DATA
    elif any(location["status"] == Status.DOWN for location in locations):
        overall_status = Status.DOWN
    elif any(location["status"] in {Status.WARNING, Status.NO_DATA} for location in locations):
        overall_status = Status.WARNING
    else:
        overall_status = Status.WORKING

    total_lines = len(lines)
    online_percent = percentage(online_lines, total_lines) if total_lines else 0.0
    availability_24h = percentage(successful_probes, total_probes) if total_probes else None
    locations_online = sum(1 for location in locations if location["online_lines"] > 0)
    issues = build_issues(locations)
    local_time = timezone.localtime(generated_at)

    return {
        "service_id": "internet_lines",
        "endpoint": "internet-lines",
        "name": "Линии провайдеров",
        "status": overall_status,
        "type": "app",
        "static": True,
        "today": online_lines,
        "unit": f"из {total_lines} линий online",
        "week": availability_24h or 0,
        "metaLabel": "доступность 24ч",
        "errors": total_lines - online_lines,
        "updated": local_time.strftime("%H:%M"),
        "summary": {
            "online_lines": online_lines,
            "total_lines": total_lines,
            "online_percent": online_percent,
            "availability_24h": availability_24h,
            "online_locations": locations_online,
            "total_locations": len(locations),
        },
        "stats": [
            {"label": "линии online", "value": f"{online_lines}/{total_lines}", "tone": status_tone(overall_status)},
            {"label": "локации работают", "value": f"{locations_online}/{len(locations)}", "tone": status_tone(overall_status)},
            {"label": "доступность 24ч", "value": format_percent(availability_24h)},
        ],
        "checks": [
            {
                "label": location["name"],
                "value": f"{location['online_lines']}/{location['total_lines']} online",
                "state": check_state(location["status"]),
            }
            for location in locations
        ],
        "locations": locations,
        "issues": issues,
    }


def create_poll_log(service, payload, results, started_at, duration_ms) -> ServicePollLog:
    if payload["status"] == Status.WORKING:
        poll_status = PollStatus.SUCCESS
    elif payload["status"] == Status.WARNING:
        poll_status = PollStatus.WARNING
    else:
        poll_status = PollStatus.ERROR

    failed = [
        line
        for location in payload["locations"]
        for line in location["lines"]
        if line["status"] in {Status.WARNING, Status.DOWN}
    ]
    return ServicePollLog.objects.create(
        service=service,
        started_at=started_at,
        finished_at=timezone.now(),
        duration_ms=duration_ms,
        status=poll_status,
        triggered_by="internet-poller",
        endpoint_url="icmp://internet-lines",
        request_payload={"targets": [line.host for line in InternetLine.objects.filter(is_active=True)]},
        response_payload={"summary": payload["summary"], "locations": payload["locations"]},
        error_code="INTERNET_LINES_DEGRADED" if failed else "",
        error_message="; ".join(issue["text"] for issue in payload["issues"] if issue["tone"] != "ok"),
        error_details={"failed_lines": failed, "raw_results": results} if failed else {},
    )


def create_snapshot(service, payload, results, checked_at) -> ServiceSnapshot:
    return ServiceSnapshot.objects.create(
        service=service,
        business_date=timezone.localdate(checked_at),
        snapshot_at=checked_at,
        status=payload["status"],
        today_value={
            "online": payload["summary"]["online_lines"],
            "total": payload["summary"]["total_lines"],
        },
        week_value={"availability_24h": payload["summary"]["availability_24h"]},
        errors_count=payload["errors"],
        parks_count=payload["summary"]["total_locations"],
        display_payload=payload,
        raw_payload={"probe": "icmp", "results": results},
    )


def create_component_checks(snapshot, payload) -> None:
    for location in payload["locations"]:
        for line in location["lines"]:
            value = "offline"
            if line["state"] == InternetLineState.ONLINE:
                value = f"{line['latency_ms']:.1f} мс" if line["latency_ms"] is not None else "online"
            ComponentCheck.objects.create(
                snapshot=snapshot,
                key=line["code"],
                label=f"{location['name']} · {line['provider']}",
                state=check_state(line["status"]),
                value=value,
                details=line,
            )


def sync_incidents(service, snapshot, poll_log, payload) -> None:
    service.incidents.filter(error_code__startswith="MOCK_").exclude(
        status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED]
    ).update(status=IncidentStatus.RESOLVED, resolved_at=timezone.now())

    for location in payload["locations"]:
        for line in location["lines"]:
            error_code = f"INTERNET_LINE_{line['code'].upper().replace('-', '_')}"
            open_incidents = service.incidents.filter(error_code=error_code).exclude(
                status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED]
            )
            if line["status"] == Status.WORKING:
                open_incidents.update(status=IncidentStatus.RESOLVED, resolved_at=timezone.now())
                continue

            severity = Severity.DOWN if location["status"] == Status.DOWN else Severity.WARNING
            message = line_problem_message(location, line)
            incident = open_incidents.first()
            values = {
                "service": service,
                "snapshot": snapshot,
                "poll_log": poll_log,
                "severity": severity,
                "title": f"{location['name']}: {line['provider']} {line['state']}",
                "message": message,
                "error_code": error_code,
                "error_details": {"location": location["name"], "line": line},
                "last_seen_at": snapshot.snapshot_at,
                "resolved_at": None,
            }
            if incident:
                for field, value in values.items():
                    setattr(incident, field, value)
                incident.save()
            else:
                ServiceIncident.objects.create(first_seen_at=snapshot.snapshot_at, status=IncidentStatus.OPEN, **values)


def update_service_state(service, payload, checked_at) -> None:
    service.status = payload["status"]
    service.last_poll_at = checked_at
    service.last_success_at = checked_at
    service.last_error_at = checked_at if payload["status"] != Status.WORKING else None
    service.save(update_fields=["status", "last_poll_at", "last_success_at", "last_error_at", "updated_at"])


def line_display_status(line: InternetLine, availability: float | None) -> str:
    if line.last_state == InternetLineState.UNKNOWN:
        return Status.NO_DATA
    if line.last_state == InternetLineState.OFFLINE:
        return Status.DOWN
    packet_loss = number_or_none(line.last_packet_loss_percent)
    latency = number_or_none(line.last_latency_ms)
    if (
        packet_loss not in {None, 0.0}
        or (latency is not None and latency >= line.warning_latency_ms)
        or (availability is not None and availability < 99)
    ):
        return Status.WARNING
    return Status.WORKING


def build_issues(locations: list[dict]) -> list[dict]:
    issues = []
    for location in locations:
        for line in location["lines"]:
            if line["status"] == Status.WORKING:
                continue
            issues.append({
                "tone": "down" if line["status"] == Status.DOWN else "warn",
                "text": line_problem_message(location, line),
            })
    return issues or [{"tone": "ok", "text": "Все интернет-линии отвечают"}]


def line_problem_message(location: dict, line: dict) -> str:
    if line["state"] == InternetLineState.OFFLINE:
        return f"{location['name']}: {line['provider']} ({line['host']}) не отвечает"
    if line["packet_loss_percent"]:
        return f"{location['name']}: {line['provider']} — потери {line['packet_loss_percent']:.1f}%"
    if line["latency_ms"] is not None:
        return f"{location['name']}: {line['provider']} — задержка {line['latency_ms']:.1f} мс"
    return f"{location['name']}: {line['provider']} требует проверки"


def check_state(status: str) -> str:
    return {
        Status.WORKING: CheckState.OK,
        Status.WARNING: CheckState.WARNING,
        Status.DOWN: CheckState.DOWN,
        Status.NO_DATA: CheckState.NO_DATA,
    }[status]


def status_tone(status: str) -> str:
    return {
        Status.WORKING: "ok",
        Status.WARNING: "warn",
        Status.DOWN: "down",
        Status.NO_DATA: "",
    }[status]


def percentage(value: int, total: int) -> float:
    return round((value / total) * 100, 2) if total else 0.0


def format_percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}%"


def decimal_or_none(value) -> Decimal | None:
    return None if value is None else Decimal(str(round(float(value), 2)))


def number_or_none(value) -> float | None:
    return None if value is None else round(float(value), 2)


def last_meaningful_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1][:500] if lines else ""
