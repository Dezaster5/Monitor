from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.db import transaction
from django.utils import timezone

from .models import (
    CheckState,
    ComponentCheck,
    IncidentStatus,
    MonitoredService,
    PollStatus,
    ServiceIncident,
    ServicePollLog,
    ServiceSnapshot,
    ServiceType,
    Severity,
    Status,
)


API_URL = "https://avatracker.online/api/v1/employee-identification/organization-period/"
TOKEN_ENV_NAME = "AVATRACKER_API_TOKEN"


class AvaTrackerPollError(Exception):
    def __init__(self, message: str, *, code: str, http_status: int | None = None):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def ensure_avatracker_service() -> MonitoredService:
    defaults = {
        "name": "AvaTracker",
        "endpoint_slug": "avatracker",
        "service_type": ServiceType.APP,
        "unit": "отметок сегодня",
        "meta_label": "за 7 дней",
        "is_active": True,
        "poll_interval_seconds": 300,
        "source_url": API_URL,
        "timeout_seconds": 30,
        "config": {
            "mode": "avatracker_api",
            "token_env": TOKEN_ENV_NAME,
            "period_days": 7,
            "freshness_warning_minutes": 120,
            "business_hours_start": 9,
        },
        "thresholds": {"retention_days": 30},
    }
    service, created = MonitoredService.objects.get_or_create(
        service_id="avatracker",
        defaults=defaults,
    )
    if created:
        return service

    # The initial mock seed is replaced once by the real integration, without
    # overwriting settings subsequently changed in Django Admin.
    if service.config.get("mode") == "mock" or service.source_url.startswith("https://example.local"):
        for field, value in defaults.items():
            setattr(service, field, value)
        service.save()
    return service


def poll_avatracker() -> dict:
    started_at = timezone.now()
    started_clock = monotonic()
    service = ensure_avatracker_service()
    token = os.environ.get(service.config.get("token_env", TOKEN_ENV_NAME), "").strip()

    try:
        if not token:
            raise AvaTrackerPollError(
                f"Не задана переменная окружения {service.config.get('token_env', TOKEN_ENV_NAME)}",
                code="AVATRACKER_TOKEN_MISSING",
            )
        response = fetch_attendance(service, token, started_at)
        payload = build_payload(response, service, started_at)
        http_status = 200
        error_code = ""
        error_message = ""
    except AvaTrackerPollError as error:
        payload = error_payload(error, started_at)
        http_status = error.http_status
        error_code = error.code
        error_message = str(error)

    duration_ms = round((monotonic() - started_clock) * 1000)
    with transaction.atomic():
        # Fixed mock times must not remain newer than real polling data.
        ServiceSnapshot.objects.filter(service=service, snapshot_at__gt=started_at).update(
            snapshot_at=started_at - timedelta(seconds=1)
        )
        poll_log = create_poll_log(
            service, payload, started_at, duration_ms, http_status, error_code, error_message
        )
        snapshot = create_snapshot(service, payload, started_at)
        create_component_checks(snapshot, payload)
        sync_incident(service, snapshot, poll_log, payload, error_code, error_message)
        update_service_state(service, payload, started_at)
        retention_before = started_at - timedelta(days=int(service.thresholds.get("retention_days", 30)))
        ServiceSnapshot.objects.filter(service=service, snapshot_at__lt=retention_before).delete()
        ServicePollLog.objects.filter(service=service, started_at__lt=retention_before).delete()

    return payload


def fetch_attendance(service: MonitoredService, token: str, checked_at) -> dict:
    days = max(1, int(service.config.get("period_days", 7)))
    period_to = timezone.localdate(checked_at)
    period_from = period_to - timedelta(days=days - 1)
    query = urlencode({"period_from": period_from.isoformat(), "period_to": period_to.isoformat()})
    request = Request(
        f"{service.source_url or API_URL}?{query}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=service.timeout_seconds) as response:
            if response.status != 200:
                raise AvaTrackerPollError(
                    f"AvaTracker API вернул HTTP {response.status}",
                    code="AVATRACKER_HTTP_ERROR",
                    http_status=response.status,
                )
            body = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise AvaTrackerPollError(
            f"AvaTracker API вернул HTTP {error.code}",
            code="AVATRACKER_HTTP_ERROR",
            http_status=error.code,
        ) from error
    except URLError as error:
        raise AvaTrackerPollError(
            f"AvaTracker API недоступен: {error.reason}",
            code="AVATRACKER_NETWORK_ERROR",
        ) from error
    except TimeoutError as error:
        raise AvaTrackerPollError("Превышен таймаут AvaTracker API", code="AVATRACKER_TIMEOUT") from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise AvaTrackerPollError("AvaTracker API вернул некорректный JSON", code="AVATRACKER_INVALID_JSON") from error

    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise AvaTrackerPollError("Неожиданный формат AvaTracker API", code="AVATRACKER_INVALID_PAYLOAD")
    return body


def build_payload(response: dict, service: MonitoredService, checked_at) -> dict:
    local_now = timezone.localtime(checked_at)
    today = local_now.date().isoformat()
    period_days = max(1, int(service.config.get("period_days", 7)))
    total_staff = len(response["results"])
    today_entries = 0
    today_exits = 0
    today_marks = 0
    week_marks = 0
    active_staff = set()
    parks = set()
    latest_mark_at = None

    for row in response["results"]:
        employee_id = row.get("employee_id")
        for daily in row.get("daily_identifications") or []:
            if not isinstance(daily, dict):
                continue
            first = daily.get("first_identification") if isinstance(daily.get("first_identification"), dict) else None
            last = daily.get("last_identification") if isinstance(daily.get("last_identification"), dict) else None
            marks = [first]
            if last and (not first or last.get("id") != first.get("id")):
                marks.append(last)
            week_marks += len([mark for mark in marks if mark])

            for mark in marks:
                if not mark:
                    continue
                park_name = str(mark.get("park_name") or "").strip()
                if park_name:
                    parks.add(park_name)
                mark_time = parse_timestamp(mark.get("auth_time"))
                if mark_time and (latest_mark_at is None or mark_time > latest_mark_at):
                    latest_mark_at = mark_time

            if str(daily.get("date")) != today:
                continue
            if first:
                today_entries += 1
            if last and (not first or last.get("id") != first.get("id")):
                today_exits += 1
            today_marks += len([mark for mark in marks if mark])
            if any(marks) and employee_id is not None:
                active_staff.add(employee_id)

    freshness_minutes = service.config.get("freshness_warning_minutes", 120)
    latest_age_minutes = age_minutes(latest_mark_at, checked_at)
    business_hours_start = int(service.config.get("business_hours_start", 9))
    is_stale = (
        latest_age_minutes is not None
        and latest_age_minutes > freshness_minutes
        and local_now.hour >= business_hours_start
    )
    if today_marks == 0:
        service_status = Status.NO_DATA
        issue = "Сегодня нет отметок сотрудников"
    elif is_stale:
        service_status = Status.WARNING
        issue = f"Нет новых отметок {latest_age_minutes} мин"
    else:
        service_status = Status.WORKING
        issue = ""

    active_count = len(active_staff)
    return {
        "service_id": "avatracker",
        "endpoint": "avatracker",
        "name": "AvaTracker",
        "status": service_status,
        "type": "app",
        "today": today_marks,
        "unit": "отметок сегодня",
        "week": week_marks,
        "metaLabel": "за 7 дней",
        "errors": 1 if issue else 0,
        "updated": local_now.strftime("%H:%M"),
        "stats": [
            {"label": "сотрудники", "value": f"{active_count}/{total_staff}"},
            {"label": "вход/выход", "value": f"{today_entries}/{today_exits}", "tone": "ok"},
            {"label": "площадки", "value": str(len(parks)), "tone": "ok"},
        ],
        "checks": [
            {"label": "AvaTracker API", "value": "online", "state": "ok"},
            {
                "label": "Последняя отметка",
                "value": latest_mark_at.astimezone(timezone.get_current_timezone()).strftime("%H:%M") if latest_mark_at else "нет данных",
                "state": "warning" if is_stale else ("ok" if latest_mark_at else "no_data"),
            },
            {"label": "Данные за период", "value": f"{period_days} дн.", "state": "ok"},
        ],
        "issues": ([{"tone": "warn", "text": issue}] if issue else [{"tone": "ok", "text": "Отметки AvaTracker обновляются"}]),
        "summary": {
            "staff_total": total_staff,
            "staff_active_today": active_count,
            "entries_today": today_entries,
            "exits_today": today_exits,
            "marks_today": today_marks,
            "marks_week": week_marks,
            "parks_with_marks": len(parks),
            "latest_mark_at": latest_mark_at.isoformat() if latest_mark_at else None,
            "latest_age_minutes": latest_age_minutes,
        },
    }


def error_payload(error: AvaTrackerPollError, checked_at) -> dict:
    local_now = timezone.localtime(checked_at)
    status = Status.NO_DATA if error.code == "AVATRACKER_TOKEN_MISSING" else Status.DOWN
    return {
        "service_id": "avatracker",
        "endpoint": "avatracker",
        "name": "AvaTracker",
        "status": status,
        "type": "app",
        "today": 0,
        "unit": "отметок сегодня",
        "week": 0,
        "metaLabel": "за 7 дней",
        "errors": 1,
        "updated": local_now.strftime("%H:%M"),
        "stats": [
            {"label": "сотрудники", "value": "нет данных"},
            {"label": "вход/выход", "value": "-/-"},
            {"label": "площадки", "value": "-"},
        ],
        "checks": [
            {"label": "AvaTracker API", "value": "offline", "state": "down"},
            {"label": "Данные отметок", "value": "недоступны", "state": "down"},
        ],
        "issues": [{"tone": "down", "text": str(error)}],
        "summary": {},
    }


def create_poll_log(service, payload, started_at, duration_ms, http_status, error_code, error_message):
    status = PollStatus.SUCCESS if payload["status"] == Status.WORKING else PollStatus.ERROR
    return ServicePollLog.objects.create(
        service=service,
        started_at=started_at,
        finished_at=timezone.now(),
        duration_ms=duration_ms,
        status=status,
        triggered_by="avatracker-poller",
        endpoint_url=service.source_url or API_URL,
        http_status=http_status,
        request_payload={"period_days": service.config.get("period_days", 7)},
        response_payload={"summary": payload.get("summary", {}), "status": payload["status"]},
        error_code=error_code,
        error_message=error_message,
        error_details={"issues": payload["issues"]} if error_message else {},
    )


def create_snapshot(service, payload, checked_at):
    summary = payload.get("summary", {})
    return ServiceSnapshot.objects.create(
        service=service,
        business_date=timezone.localdate(checked_at),
        snapshot_at=checked_at,
        status=payload["status"],
        today_value={"marks": summary.get("marks_today", 0), "entries": summary.get("entries_today", 0), "exits": summary.get("exits_today", 0)},
        week_value={"marks": summary.get("marks_week", 0)},
        errors_count=payload["errors"],
        parks_count=summary.get("parks_with_marks", 0),
        display_payload=payload,
        raw_payload={"source": "avatracker_api", "summary": summary},
    )


def create_component_checks(snapshot, payload):
    for index, check in enumerate(payload["checks"], start=1):
        ComponentCheck.objects.create(
            snapshot=snapshot,
            key=f"avatracker_{index}",
            label=check["label"],
            state={"ok": CheckState.OK, "warning": CheckState.WARNING, "down": CheckState.DOWN, "no_data": CheckState.NO_DATA}[check["state"]],
            value=check["value"],
            details={},
        )


def sync_incident(service, snapshot, poll_log, payload, error_code, error_message):
    service.incidents.filter(error_code__startswith="MOCK_").exclude(
        status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED]
    ).update(status=IncidentStatus.RESOLVED, resolved_at=timezone.now())
    open_incidents = service.incidents.filter(error_code="AVATRACKER_POLL").exclude(
        status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED]
    )
    if payload["status"] == Status.WORKING:
        open_incidents.update(status=IncidentStatus.RESOLVED, resolved_at=timezone.now())
        return

    message = error_message or payload["issues"][0]["text"]
    values = {
        "snapshot": snapshot,
        "poll_log": poll_log,
        "severity": Severity.DOWN if payload["status"] == Status.DOWN else Severity.WARNING,
        "title": "AvaTracker: данные недоступны" if payload["status"] == Status.DOWN else "AvaTracker: требуется проверка",
        "message": message,
        "error_details": {"error_code": error_code, "summary": payload.get("summary", {})},
        "last_seen_at": snapshot.snapshot_at,
        "resolved_at": None,
    }
    incident = open_incidents.first()
    if incident:
        for field, value in values.items():
            setattr(incident, field, value)
        incident.save()
    else:
        ServiceIncident.objects.create(
            service=service,
            error_code="AVATRACKER_POLL",
            status=IncidentStatus.OPEN,
            first_seen_at=snapshot.snapshot_at,
            **values,
        )


def update_service_state(service, payload, checked_at):
    service.status = payload["status"]
    service.last_poll_at = checked_at
    if payload["status"] == Status.WORKING:
        service.last_success_at = checked_at
    else:
        service.last_error_at = checked_at
    service.save(update_fields=["status", "last_poll_at", "last_success_at", "last_error_at", "updated_at"])


def parse_timestamp(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed


def age_minutes(mark_at: datetime | None, checked_at: datetime) -> int | None:
    if not mark_at:
        return None
    return max(0, round((checked_at - mark_at).total_seconds() / 60))
