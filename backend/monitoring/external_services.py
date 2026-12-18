from __future__ import annotations

import base64
import errno
import json
import math
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse, urlunparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from django.db import transaction
from django.utils import timezone

from .mock_data import PARKS
from .models import (
    AccessControlServer,
    CheckState,
    ComponentCheck,
    IncidentStatus,
    InternetLineState,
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
)


REMOVED_SERVICE_IDS = ("avatracker", "green_api", "sip_telephony")
AVAPASS_HEALTH_URL = "https://avapass.avatariya.kz/django/api/health/"
AVAPASS_STATS_URL = "https://avapass.avatariya.kz/django/api/v1/monitoring/stats/"
AVAPASS_STATS_WARNING_SECONDS = 15 * 60
ACCESS_CONTROL_HEALTH_PATH = "/health/"
ACCESS_CONTROL_STATS_PATH = "/stats/passes/"
AMPLITUDE_DEFAULT_URL = "https://amplitude.com/api/2"
KSO_DEFAULT_URL = "https://api.avatariya.com/api/v1/order/"
NPS_DEFAULT_URL = "https://api.avatariya.com/api/v1/nps_mailings/statistics/"
BIGDATA_DEFAULT_URL = "https://api.avatariya.com"
MOBILE_ANALYTICS_DEFAULT_URL = "https://app.avatariya.com/api/achievements/analytics/"
MOBILE_KASSA_DEFAULT_URL = "https://queue.killer.avatariya.com/api/payment/auth/parks/"
MOBILE_KASSA_DEFAULT_CITY_ID = 2
MOBILE_KASSA_DEFAULT_CASH_REGISTER_ID = 5000266
SMSC_KZ_BALANCE_URL = "https://smsc.kz/sys/balance.php"
SMSC_UZ_DEFAULT_URL = "https://send.smsxabar.uz/broker-api"
BITRIX_REVIEWS_SOURCE_URL = "https://avatariya.bitrix24.kz/"

BITRIX_ORGANIZATION_PARKS = {
    "70000001067380312": "Almaty Rock World",
    "70000001074422152": "Almaty Ice World",
    "70000001098311649": "Almaty Water World",
    "70000001109158490": "Almaty Magic Forest",
    "70000001066411803": "Astana Water World",
    "70000001096924491": "Karaganda Rock World",
    "70000001052675940": "Taraz Ice World",
    "70000001045808670": "Shymkent Ice World",
    "46605966532": "Almaty Magic Forest",
    "56242282148": "Taraz Ice World",
}
BITRIX_YANDEX_ORGANIZATIONS = {"46605966532", "56242282148"}
# Parks that bill in Uzbek soms. Their amounts must never be added to the
# tenge totals: Tashkent alone was 88% of the sum shown with a tenge sign.
UZS_PARKS = {"Tashkent Rock World"}
CURRENCY_SUFFIX = {"KZT": "₸", "UZS": "сум"}
NPS_PARK_IDS = {
    "Almaty Rock World": 5,
    "Almaty Ice World": 6,
    "Almaty Water World": 5000010,
    "Almaty Magic Forest": 5000012,
    "Astana Water World": 4,
    "Karaganda Rock World": 10,
    "Taraz Ice World": 5000014,
    "Shymkent Ice World": 2,
    "Tashkent Rock World": 5000013,
}


class ExternalPollError(Exception):
    def __init__(self, message: str, *, code: str, http_status: int | None = None):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def disable_removed_services() -> None:
    services = MonitoredService.objects.filter(service_id__in=REMOVED_SERVICE_IDS)
    services.update(is_active=False)
    ServiceIncident.objects.filter(service__in=services).exclude(
        status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED]
    ).update(status=IncidentStatus.RESOLVED, resolved_at=timezone.now())


def poll_all_external_services() -> list[dict]:
    disable_removed_services()
    return [
        poll_avapass(),
        poll_restaurant_qr(),
        poll_kso_park(),
        poll_access_control(),
        poll_nps(),
        poll_gis_reviews(),
        poll_bigdata(),
        poll_mobile_app(),
        poll_mobile_kassa(),
        poll_smsc(),
    ]


def poll_avapass() -> dict:
    started_at = timezone.now()
    started_clock = monotonic()
    service = ensure_service(
        "avapass",
        name="AvaPass",
        endpoint="avapass",
        service_type=ServiceType.APP,
        unit="регистраций сегодня",
        source_url=AVAPASS_HEALTH_URL,
        config={"mode": "avapass_health_and_stats"},
    )
    timeout = max(1, min(service.timeout_seconds, 8))
    payload = {
        "service_id": service.service_id,
        "endpoint": service.endpoint_slug,
        "name": service.name,
        "type": service.service_type,
        "today": None,
        "unit": service.unit,
        "week": None,
        "metaLabel": "вчера",
        "secondaryValue": None,
        "errors": 0,
        "updated": timezone.localtime(started_at).strftime("%H:%M"),
        "stats": avapass_tiles(),
        "checks": [],
        "issues": [],
        "summary": {},
    }
    health_status = stats_status = None
    error = None
    try:
        health, health_status = request_json(AVAPASS_HEALTH_URL, timeout=timeout, allow_redirects=False)
        if health_status != 200 or not isinstance(health, dict) or health.get("status") != "ok":
            raise ExternalPollError("Health-check не подтвердил готовность AvaPass", code="AVAPASS_BAD_HEALTH", http_status=health_status)
    except (ExternalPollError, OSError) as exc:
        error = avapass_request_error(exc)
        health_status = error.http_status or health_status
        payload["status"] = Status.DOWN
        payload["checks"] = [{"label": "Health-check", "value": str(error), "state": "down"}]
    else:
        payload["checks"] = [{"label": "Health-check", "value": "online", "state": "ok"}]
        try:
            token = required_env("AVAPASS_API_TOKEN")
            if not token.isascii() or any(not (33 <= ord(char) <= 126) for char in token):
                raise ExternalPollError("Некорректный токен", code="AVAPASS_INVALID_TOKEN")
            stats, stats_status = request_json(
                AVAPASS_STATS_URL, bearer_token=token, timeout=timeout, allow_redirects=False,
            )
            if stats_status != 200:
                raise ExternalPollError("Неожиданный ответ статистики", code="AVAPASS_BAD_STATS", http_status=stats_status)
            apply_avapass_stats(payload, stats, timezone.now())
        except (ExternalPollError, OSError) as exc:
            error = avapass_request_error(exc)
            stats_status = error.http_status or stats_status
            missing = error.code == "AVAPASS_ENV_MISSING"
            payload["status"] = Status.NO_DATA if missing else Status.WARNING
            payload["checks"].append({
                "label": "Статистика", "value": str(error), "state": "no_data" if missing else "warning",
            })

    if error:
        tone = "down" if payload["status"] == Status.DOWN else "warn"
        check = payload["checks"][-1]
        payload["issues"] = [{"tone": tone, "text": f"{check['label']}: {error}"}]
        payload["errors"] = 1

    persist_poll(
        service, payload, started_at, elapsed_ms(started_clock),
        stats_status if stats_status is not None else health_status,
        {"health_http_status": health_status, "stats_http_status": stats_status},
        error,
    )
    return payload


def avapass_request_error(exc) -> ExternalPollError:
    code = getattr(exc, "code", "AVAPASS_NETWORK_ERROR")
    http_status = getattr(exc, "http_status", None)
    if code == "AVAPASS_ENV_MISSING":
        reason = "Нет токена"
    elif code == "AVAPASS_INVALID_TOKEN":
        reason = "Неверный формат токена"
    elif code in {"AVAPASS_BAD_HEALTH", "AVAPASS_BAD_STATS", "EXTERNAL_INVALID_JSON"}:
        reason = "Некорректный ответ"
    elif http_status in {401, 403}:
        reason = f"Нет доступа ({http_status})"
    elif http_status:
        reason = f"HTTP {http_status}"
    elif code == "EXTERNAL_TIMEOUT" or isinstance(getattr(exc.__cause__, "reason", None), TimeoutError):
        reason = "Таймаут"
    else:
        reason = "Нет соединения"
    return ExternalPollError(reason, code=code, http_status=http_status)


def avapass_tiles(active_passes=None, employees=None, unsynced=None) -> list[dict]:
    return [
        {"label": label, "value": "—" if value is None else f"{value:,}".replace(",", " ")}
        for label, value in (
            ("активные паспорта", active_passes),
            ("на смене", employees),
            ("не в BigData", unsynced),
        )
    ]


def apply_avapass_stats(payload: dict, stats, checked_at) -> None:
    fields = {
        "kids": ("total", "active", "registeredToday", "registeredYesterday", "under120", "over120",
                 "heightUnknown", "withParent", "withoutParent", "syncedWithBigData", "notSyncedWithBigData"),
        "avapasses": ("active", "revoked"),
        "shift": ("employeesOnShift", "forgottenOpenShifts"),
    }
    invalid = ExternalPollError("Некорректная статистика AvaPass", code="AVAPASS_BAD_STATS")
    if not isinstance(stats, dict) or not isinstance(stats.get("generatedAt"), str):
        raise invalid
    try:
        generated_at = datetime.fromisoformat(stats["generatedAt"])
    except ValueError as exc:
        raise invalid from exc
    if timezone.is_naive(generated_at):
        raise invalid

    summary = {"generatedAt": generated_at.isoformat()}
    for section, names in fields.items():
        source = stats.get(section)
        if not isinstance(source, dict):
            raise invalid
        values = {name: source.get(name) for name in names}
        if any(type(value) is not int or value < 0 for value in values.values()):
            raise invalid
        summary[section] = values

    kids = summary["kids"]
    passes = summary["avapasses"]
    shift = summary["shift"]
    payload.update(
        today=kids["registeredToday"],
        secondaryValue=kids["registeredYesterday"],
        stats=avapass_tiles(passes["active"], shift["employeesOnShift"], kids["notSyncedWithBigData"]),
        summary=summary,
    )
    issues = []
    age_seconds = (checked_at - generated_at).total_seconds()
    stale = age_seconds >= AVAPASS_STATS_WARNING_SECONDS or age_seconds < -120
    if stale:
        payload["checks"][0] = {"label": "Статистика", "value": "Проверьте время данных", "state": "warning"}
        issues.append({"tone": "warn", "text": "AvaPass: статистика устарела или метка времени в будущем"})

    forgotten = shift["forgottenOpenShifts"]
    if forgotten:
        issues.append({"tone": "warn", "text": f"Незакрытые смены прошлых дней: {forgotten}"})
    payload["checks"].append({
        "label": "Смены прошлых дней",
        "value": f"{forgotten} открыто",
        "state": "warning" if forgotten else "ok",
    })
    payload["status"] = Status.WARNING if issues else Status.WORKING
    payload["errors"] = forgotten + int(stale)
    payload["issues"] = issues


def poll_restaurant_qr() -> dict:
    started_at = timezone.now()
    service = ensure_service(
        "restaurant_qr",
        name="Рестораны QR",
        endpoint="restaurant-qr",
        service_type=ServiceType.PARK_TABLE,
        unit="заходов",
        source_url=dashboard_base_url(),
        config={
            "mode": "amplitude_dashboard",
            "api_key_env": "AMPLITUDE_API_KEY",
            "secret_key_env": "AMPLITUDE_SECRET_KEY",
            "url_env": "AMPLITUDE_DASHBOARD_URL",
            "event_name": "qr_code_scanned",
            "group_property": "table_uuid",
            "park_map_env": "AMPLITUDE_PARK_MAP",
            "park_map": {},
            "period_days": 7,
        },
    )
    started_clock = monotonic()
    try:
        api_key = required_env("AMPLITUDE_API_KEY")
        secret_key = required_env("AMPLITUDE_SECRET_KEY")
        period = date_period(started_at, int(service.config.get("period_days", 7)))
        event_name = service.config.get("event_name", "qr_code_scanned")
        group_property = service.config.get("group_property", "table_uuid")
        event = {
            "event_type": event_name,
            "group_by": [{"type": "event", "value": group_property}],
        }
        request_params = {
            "e": json.dumps(event, separators=(",", ":")),
            "m": "totals",
            "start": period[0].strftime("%Y%m%d"),
            "end": period[-1].strftime("%Y%m%d"),
            "i": 1,
        }
        response, http_status = request_json(
            f"{dashboard_base_url().rstrip('/')}/events/segmentation",
            params=request_params,
            basic_auth=(api_key, secret_key),
            timeout=service.timeout_seconds,
        )
        city_response, _ = request_json(
            f"{dashboard_base_url().rstrip('/')}/events/segmentation",
            params=amplitude_segmentation_params(
                event_name,
                period,
                [
                    {"type": "user", "value": service.config.get("city_property", "city")},
                    {"type": "event", "value": group_property},
                ],
            ),
            basic_auth=(api_key, secret_key),
            timeout=service.timeout_seconds,
        )
        section_response, _ = request_json(
            f"{dashboard_base_url().rstrip('/')}/events/segmentation",
            params=amplitude_segmentation_params(
                event_name,
                period,
                [
                    {"type": "event", "value": service.config.get("section_property", "section_name")},
                    {"type": "event", "value": group_property},
                ],
            ),
            basic_auth=(api_key, secret_key),
            timeout=service.timeout_seconds,
        )
        inferred_map = infer_restaurant_park_map(city_response, section_response)
        manual_map = service.config.get("park_map") or json_env_map(
            service.config.get("park_map_env", "AMPLITUDE_PARK_MAP")
        )
        park_map = {**inferred_map, **manual_map}
        payload = build_restaurant_payload(
            response,
            period,
            group_property,
            park_map,
            started_at,
            mapping_summary={
                "automatic": len(inferred_map),
                "manual": len(manual_map),
            },
        )
        error = None
    except ExternalPollError as exc:
        http_status = exc.http_status
        request_params = {"period_days": service.config.get("period_days", 7)}
        payload = error_payload(service, exc, started_at)
        error = exc

    persist_poll(service, payload, started_at, elapsed_ms(started_clock), http_status, request_params, error)
    return payload


def poll_kso_park() -> dict:
    started_at = timezone.now()
    service = ensure_service(
        "kso_park",
        name="КСО Парк",
        endpoint="kso-park",
        service_type=ServiceType.PARK_TABLE,
        unit="пробитых чеков",
        source_url=os.environ.get("KSO_API_URL", KSO_DEFAULT_URL).strip() or KSO_DEFAULT_URL,
        config={
            "mode": "kso_api",
            "token_env": "KSO_API_TOKEN",
            "period_days": 7,
            "source": "kso",
            "max_pages": 40,
        },
    )
    started_clock = monotonic()
    try:
        token = required_env(service.config.get("token_env", "KSO_API_TOKEN"))
        period = date_period(started_at, int(service.config.get("period_days", 7)))
        orders, park_names, http_status, pages_read = fetch_recent_kso_orders(service, token, period[0])
        payload = build_kso_payload(orders, park_names, period, started_at)
        request_params = {"source": service.config.get("source", "kso"), "pages_read": pages_read}
        error = None
    except ExternalPollError as exc:
        http_status = exc.http_status
        request_params = {"source": service.config.get("source", "kso")}
        payload = error_payload(service, exc, started_at)
        error = exc

    persist_poll(service, payload, started_at, elapsed_ms(started_clock), http_status, request_params, error)
    return payload


def poll_access_control() -> dict:
    started_at = timezone.now()
    service = ensure_service(
        "access_control",
        name="Контроль СКУД",
        endpoint="access-control",
        service_type=ServiceType.PARK_TABLE,
        unit="вход/выход",
        source_url="",
        config={
            "mode": "skud_api",
            "health_path": ACCESS_CONTROL_HEALTH_PATH,
            "stats_path": ACCESS_CONTROL_STATS_PATH,
            "period_days": 7,
        },
    )
    started_clock = monotonic()
    period = date_period(started_at, int(service.config.get("period_days", 7)))
    servers = list(
        AccessControlServer.objects.filter(is_active=True)
        .select_related("park")
        .order_by("park__sort_order", "park__name")
    )
    results = []
    if servers:
        with ThreadPoolExecutor(max_workers=min(8, len(servers))) as executor:
            results = list(executor.map(lambda server: check_access_control_server(server, period), servers))

    for server, result in zip(servers, results):
        server.last_checked_at = started_at
        server.last_latency_ms = result["latency_ms"]
        server.last_state = InternetLineState.ONLINE if result["ok"] else InternetLineState.OFFLINE
        server.last_error = "" if result["ok"] else result["reason"][:255]
        fields = ["last_checked_at", "last_latency_ms", "last_state", "last_error", "updated_at"]
        if result["ok"]:
            server.last_success_at = started_at
            fields.append("last_success_at")
        server.save(update_fields=fields)

    payload = build_access_control_payload(results, period, started_at)
    request_params = {
        "period_from": period[0].isoformat(),
        "period_to": period[-1].isoformat(),
        "servers": [
            {"park": item["park"], "url": item["url"], "ok": item["ok"], "reason": item["reason"]}
            for item in results
        ],
    }
    persist_poll(service, payload, started_at, elapsed_ms(started_clock), None, request_params, None)
    return payload


def check_access_control_server(server, period) -> dict:
    """Health check, then 7 days of passes, for one park's СКУД server.

    Runs in a worker thread, so it must not touch the database; the park is
    preloaded with select_related.
    """
    base = server.base_url.rstrip("/")
    timeout = server.timeout_seconds
    result = {"park": server.park.name, "url": base, "ok": False, "reason": "", "latency_ms": None, "days": {}}
    path = ACCESS_CONTROL_HEALTH_PATH
    started = monotonic()
    try:
        health = access_control_get_json(f"{base}{path}", timeout)
        result["latency_ms"] = elapsed_ms(started)
        if not isinstance(health, dict) or str(health.get("status", "")).lower() != "ok":
            result["reason"] = f"{path} ответил без status ok"
            return result
        path = ACCESS_CONTROL_STATS_PATH
        query = urlencode({"period_from": period[0].isoformat(), "period_to": period[-1].isoformat()})
        stats = access_control_get_json(f"{base}{path}?{query}", timeout)
    except (OSError, ValueError) as exc:
        result["reason"] = access_control_failure_reason(exc, path, timeout)
        return result

    days = stats.get("days") if isinstance(stats, dict) else None
    if not isinstance(days, list):
        result["reason"] = f"{ACCESS_CONTROL_STATS_PATH} вернул неожиданный ответ"
        return result
    for item in days:
        if isinstance(item, dict) and item.get("date"):
            result["days"][str(item["date"])[:10]] = [number(item.get("entries")), number(item.get("exits"))]
    result["ok"] = True
    return result


def access_control_get_json(url, timeout):
    request = Request(url, headers={"Accept": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def access_control_failure_reason(exc, path, timeout) -> str:
    """A short, plain reason shown on the TV card and in the admin."""
    if isinstance(exc, HTTPError):
        return f"{path} ответил HTTP {exc.code}"
    cause = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(cause, TimeoutError) or "timed out" in str(cause):
        return f"Таймаут {path} ({timeout} с)"
    if isinstance(cause, ConnectionRefusedError):
        return f"Не достучаться до {path}: порт закрыт"
    if isinstance(cause, ConnectionResetError):
        return f"Не достучаться до {path}: соединение сброшено"
    if isinstance(cause, OSError) and cause.errno in {errno.EHOSTUNREACH, errno.ENETUNREACH}:
        return f"Не достучаться до {path}: нет маршрута до сервера"
    if isinstance(exc, ValueError):
        return f"{path} вернул не JSON"
    return f"Не достучаться до {path}"


def build_access_control_payload(results, period, checked_at):
    parks = {}
    for result in results:
        park = parks.setdefault(result["park"], {"reachable": 0, "reasons": [], "days": defaultdict(lambda: [0, 0])})
        if result["ok"]:
            park["reachable"] += 1
            for day, (entries, exits) in result["days"].items():
                park["days"][day][0] += entries
                park["days"][day][1] += exits
        else:
            park["reasons"].append(result["reason"])

    rows = []
    for name, park in parks.items():
        values = []
        states = {}
        for index, day in enumerate(period):
            if not park["reachable"]:
                # No numbers at all beats a misleading 0/0 for a silent server.
                values.append([None, None])
                states[index] = "no_data"
                continue
            pair = list(park["days"].get(day.isoformat(), [0, 0]))
            values.append(pair)
            states[index] = "ok" if any(pair) else "no_data"
        if park["reasons"]:
            states[len(period) - 1] = "down"
        rows.append({"park": name, "values": values, "states": states})

    def totals(indexes):
        entries = exits = 0
        for row in rows:
            for index in indexes:
                entries += row["values"][index][0] or 0
                exits += row["values"][index][1] or 0
        return {"in": entries, "out": exits}

    failed = [(name, park["reasons"]) for name, park in parks.items() if park["reasons"]]
    unreachable = [name for name, park in parks.items() if not park["reachable"]]
    if not results:
        status = Status.NO_DATA
        issues = [{"tone": "warn", "text": "Серверы СКУД не добавлены в админке"}]
    elif len(unreachable) == len(parks):
        status = Status.DOWN
        issues = [{"tone": "down", "text": f"{name}: {'; '.join(reasons)}"} for name, reasons in failed]
    elif failed:
        status = Status.WARNING
        issues = [{"tone": "down", "text": f"{name}: {'; '.join(reasons)}"} for name, reasons in failed]
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": f"СКУД отвечает в {len(parks)} парках"}]

    return park_payload(
        "access_control", "access-control", "Контроль СКУД", status, "вход/выход", rows,
        totals([len(period) - 1]), totals(range(len(period))), len(failed), issues, checked_at,
        summary={
            "servers_total": len(results),
            "servers_online": sum(1 for item in results if item["ok"]),
            "servers": [
                {
                    "park": item["park"],
                    "url": item["url"],
                    "ok": item["ok"],
                    "reason": item["reason"],
                    "latency_ms": item["latency_ms"],
                }
                for item in results
            ],
        },
    )


def poll_nps() -> dict:
    started_at = timezone.now()
    default_config = {
        "mode": "nps_statistics_by_park",
        "token_env": "NPS_API_TOKEN",
        "period_days": 7,
        "mailing_source": "whatsapp",
        "park_ids": NPS_PARK_IDS,
    }
    service = ensure_service(
        "nps",
        name="NPS рассылки",
        endpoint="nps",
        service_type=ServiceType.PARK_TABLE,
        unit="пришло/ответили",
        source_url=os.environ.get("NPS_API_URL", NPS_DEFAULT_URL).strip() or NPS_DEFAULT_URL,
        config=default_config,
    )
    merged_config = {**default_config, **service.config}
    merged_config["mode"] = default_config["mode"]
    # Saved ids win for the parks they already list, but parks added to
    # NPS_PARK_IDS later (Tashkent) still have to reach the stored config.
    merged_config["park_ids"] = {**NPS_PARK_IDS, **(service.config.get("park_ids") or {})}
    service_updates = []
    for field, value in (
        ("service_type", ServiceType.PARK_TABLE),
        ("unit", "пришло/ответили"),
        ("has_park_breakdown", True),
        ("config", merged_config),
    ):
        if getattr(service, field) != value:
            setattr(service, field, value)
            service_updates.append(field)
    if service_updates:
        service.save(update_fields=[*service_updates, "updated_at"])

    started_clock = monotonic()
    try:
        token = required_env(service.config.get("token_env", "NPS_API_TOKEN"))
        period = date_period(started_at, int(service.config.get("period_days", 7)))
        park_metrics, http_status = fetch_nps_park_metrics(
            service,
            token,
            period,
        )
        payload = build_nps_payload(park_metrics, period, started_at)
        request_params = {
            "date_from": period[0].isoformat(),
            "date_to": (period[-1] + timedelta(days=1)).isoformat(),
            "parks": len(park_metrics),
            "grouping": "park_id",
        }
        error = None
    except ExternalPollError as exc:
        http_status = exc.http_status
        request_params = {"period_days": service.config.get("period_days", 7)}
        payload = error_payload(service, exc, started_at)
        error = exc

    persist_poll(service, payload, started_at, elapsed_ms(started_clock), http_status, request_params, error)
    return payload


def poll_gis_reviews() -> dict:
    started_at = timezone.now()
    service = ensure_service(
        "gis_reviews",
        name="Отзывы 2ГИС",
        endpoint="gis-reviews",
        service_type=ServiceType.APP,
        unit="отзывов",
        source_url=BITRIX_REVIEWS_SOURCE_URL,
        config={
            "mode": "bitrix_reviews",
            "url_env": "2GIS_API",
            "category_id": 14,
            "period_days": 7,
            "max_pages": 40,
            "negative_rating_max": 3,
            "new_stage": "C14:NEW",
            "rating_field": "UF_CRM_1764681576366",
            "review_date_field": "UF_CRM_1764681627030",
            "organization_field": "UF_CRM_1764682170302",
        },
    )
    started_clock = monotonic()
    try:
        endpoint = required_env(service.config.get("url_env", "2GIS_API"))
        period = date_period(started_at, int(service.config.get("period_days", 7)))
        reviews, http_status, pages_read = fetch_bitrix_reviews(service, endpoint, period)
        payload = build_bitrix_reviews_payload(reviews, service, period, started_at)
        request_params = {
            "category_id": service.config.get("category_id", 14),
            "date_from": period[0].isoformat(),
            "date_to": period[-1].isoformat(),
            "pages_read": pages_read,
        }
        error = None
    except ExternalPollError as exc:
        http_status = exc.http_status
        request_params = {"period_days": service.config.get("period_days", 7)}
        payload = error_payload(service, exc, started_at)
        error = exc

    persist_poll(service, payload, started_at, elapsed_ms(started_clock), http_status, request_params, error)
    return payload


def poll_bigdata() -> dict:
    started_at = timezone.now()
    configured_url = os.environ.get("BIGDATA_API", BIGDATA_DEFAULT_URL).strip() or BIGDATA_DEFAULT_URL
    source_url = bigdata_order_url(configured_url)
    service = ensure_service(
        "bigdata",
        name="Big Data",
        endpoint="bigdata",
        service_type=ServiceType.APP,
        unit="заказов сегодня",
        source_url=source_url,
        config={
            "mode": "bigdata_orders",
            "token_env": "BIGDATA_API_TOKEN",
            "period_days": 7,
            "freshness_warning_hours": 48,
        },
    )
    if service.source_url != source_url:
        service.source_url = source_url
        service.save(update_fields=["source_url", "updated_at"])
    started_clock = monotonic()
    http_status = None
    try:
        token = required_env(service.config.get("token_env", "BIGDATA_API_TOKEN"))
        period = date_period(started_at, int(service.config.get("period_days", 7)))
        daily_counts = []
        latest_event_at = None
        request_latencies = []
        for day in period:
            request_started = monotonic()
            response, http_status = request_json(
                service.source_url,
                params={"c_created_date": day.isoformat(), "ordering": "-id", "page": 1},
                bearer_token=token,
                timeout=service.timeout_seconds,
            )
            request_latencies.append(elapsed_ms(request_started))
            rows = paginated_results(response, "BigData")
            daily_counts.append(number(response.get("count")))
            for row in rows[:20]:
                stamp = parse_timestamp(row.get("c_created") or row.get("time_create"))
                if stamp and (latest_event_at is None or stamp > latest_event_at):
                    latest_event_at = stamp
        payload = build_bigdata_payload(
            period,
            daily_counts,
            latest_event_at,
            round(sum(request_latencies) / len(request_latencies)) if request_latencies else 0,
            started_at,
            int(service.config.get("freshness_warning_hours", 48)),
        )
        request_params = {
            "date_from": period[0].isoformat(),
            "date_to": period[-1].isoformat(),
            "days": len(period),
        }
        error = None
    except ExternalPollError as exc:
        http_status = exc.http_status
        request_params = {"period_days": service.config.get("period_days", 7)}
        payload = error_payload(service, exc, started_at)
        error = exc

    persist_poll(service, payload, started_at, elapsed_ms(started_clock), http_status, request_params, error)
    return payload


def poll_mobile_app() -> dict:
    started_at = timezone.now()
    configured_url = (
        os.environ.get("MOBILKA_API", MOBILE_ANALYTICS_DEFAULT_URL).strip()
        or MOBILE_ANALYTICS_DEFAULT_URL
    )
    service = ensure_service(
        "mobile_app",
        name="Avatariya МП",
        endpoint="mobile-app-checks",
        service_type=ServiceType.APP,
        unit="чеков",
        source_url=mobile_analytics_url(configured_url),
        config={
            "mode": "mobile_analytics_and_orders",
            "token_env": "MOBILKA_API_TOKEN",
            "orders_token_env": "KSO_API_TOKEN",
            "orders_url_env": "KSO_API_URL",
            "period_days": 7,
            "source": "mobile_app",
            "max_pages": 40,
        },
    )
    started_clock = monotonic()
    period = date_period(started_at, int(service.config.get("period_days", 7)))
    analytics = {}
    orders = []
    park_names = {}
    component_errors = {}
    http_status = None
    pages_read = 0

    try:
        token = required_env(service.config.get("token_env", "MOBILKA_API_TOKEN"))
        analytics, http_status = fetch_mobile_analytics(service, token, period)
    except ExternalPollError as exc:
        component_errors["mobile_api"] = exc

    try:
        orders_token = required_env(service.config.get("orders_token_env", "KSO_API_TOKEN"))
        orders_url = (
            os.environ.get(service.config.get("orders_url_env", "KSO_API_URL"), KSO_DEFAULT_URL).strip()
            or KSO_DEFAULT_URL
        )
        orders, http_status, pages_read = fetch_recent_orders(
            orders_url,
            orders_token,
            service.config.get("source", "mobile_app"),
            period[0],
            timeout=service.timeout_seconds,
            max_pages=int(service.config.get("max_pages", 40)),
        )
        park_names = fetch_park_names(orders_url, orders_token, orders, timeout=service.timeout_seconds)
    except ExternalPollError as exc:
        component_errors["fiscalization"] = exc

    if len(component_errors) == 2:
        error = ExternalPollError(
            "API мобильного приложения и фискализация недоступны",
            code="MOBILE_ALL_COMPONENTS_DOWN",
            http_status=next(
                (item.http_status for item in component_errors.values() if item.http_status),
                None,
            ),
        )
        payload = error_payload(service, error, started_at)
        http_status = error.http_status
    else:
        payload = build_mobile_app_payload(
            orders,
            period,
            analytics,
            started_at,
            component_errors,
            park_names=park_names,
        )
        error = None

    request_params = {
        "analytics_period": {"from": period[0].isoformat(), "to": period[-1].isoformat()},
        "order_source": service.config.get("source", "mobile_app"),
        "order_pages_read": pages_read,
        "component_errors": sorted(component_errors),
    }
    persist_poll(service, payload, started_at, elapsed_ms(started_clock), http_status, request_params, error)
    return payload


def poll_mobile_kassa() -> dict:
    started_at = timezone.now()
    payment_api_url = (
        os.environ.get("MOBILE_KASSA_API", MOBILE_KASSA_DEFAULT_URL).strip()
        or MOBILE_KASSA_DEFAULT_URL
    )
    city_id = positive_int_env("MOBILE_KASSA_CITY_ID", MOBILE_KASSA_DEFAULT_CITY_ID)
    cash_register_id = positive_int_env(
        "MOBILE_KASSA_CASH_REGISTER_ID",
        MOBILE_KASSA_DEFAULT_CASH_REGISTER_ID,
    )
    bigdata_url = os.environ.get("BIGDATA_API", BIGDATA_DEFAULT_URL).strip() or BIGDATA_DEFAULT_URL
    service = ensure_service(
        "mobile_kassa",
        name="Мобильная касса",
        endpoint="mobile-app-kassa",
        service_type=ServiceType.APP,
        unit="чеков",
        source_url=payment_api_url,
        config={
            "mode": "mobile_kassa_payment_and_bigdata",
            "orders_token_env": "BIGDATA_API_TOKEN",
            "period_days": 7,
            "source": "mobile_app",
            "city_id": city_id,
            "cash_register_id": cash_register_id,
            "max_pages_per_day": 20,
        },
    )
    started_clock = monotonic()
    period = date_period(started_at, int(service.config.get("period_days", 7)))
    parks = []
    cash_register = {}
    orders = []
    pages_read = 0
    component_errors = {}
    http_status = None

    try:
        parks_response, http_status = request_json(
            service.source_url,
            params={"city_id": city_id},
            timeout=service.timeout_seconds,
        )
        parks = mobile_kassa_parks(parks_response)
    except ExternalPollError as exc:
        component_errors["payment_api"] = exc

    try:
        token = required_env(service.config.get("orders_token_env", "BIGDATA_API_TOKEN"))
        cash_register, http_status = request_json(
            bigdata_cash_register_url(bigdata_url, cash_register_id),
            bearer_token=token,
            timeout=service.timeout_seconds,
        )
        if not isinstance(cash_register, dict) or number(cash_register.get("id")) != cash_register_id:
            raise ExternalPollError(
                f"BigData не подтвердил кассу {cash_register_id}",
                code="MOBILE_KASSA_REGISTER_INVALID",
            )
        orders, http_status, pages_read = fetch_mobile_kassa_orders(
            bigdata_read_order_url(bigdata_url),
            token,
            service.config.get("source", "mobile_app"),
            cash_register_id,
            period,
            timeout=service.timeout_seconds,
            max_pages_per_day=int(service.config.get("max_pages_per_day", 20)),
        )
    except ExternalPollError as exc:
        component_errors["bigdata"] = exc

    if len(component_errors) == 2:
        error = ExternalPollError(
            "Payment API и BigData мобильной кассы недоступны",
            code="MOBILE_KASSA_ALL_COMPONENTS_DOWN",
            http_status=next(
                (item.http_status for item in component_errors.values() if item.http_status),
                None,
            ),
        )
        payload = error_payload(service, error, started_at)
        http_status = error.http_status
    else:
        payload = build_mobile_kassa_payload(
            orders,
            period,
            parks,
            cash_register,
            cash_register_id,
            started_at,
            component_errors,
        )
        error = next(iter(component_errors.values()), None)

    request_params = {
        "city_id": city_id,
        "cash_register_id": cash_register_id,
        "source": service.config.get("source", "mobile_app"),
        "date_from": period[0].isoformat(),
        "date_to": period[-1].isoformat(),
        "order_pages_read": pages_read,
        "component_errors": sorted(component_errors),
    }
    persist_poll(service, payload, started_at, elapsed_ms(started_clock), http_status, request_params, error)
    return payload


def poll_smsc() -> dict:
    started_at = timezone.now()
    service = ensure_service(
        "smsc",
        name="SMSC KZ / UZ",
        endpoint="smsc",
        service_type=ServiceType.APP,
        unit="из 2 шлюзов online",
        source_url=SMSC_KZ_BALANCE_URL,
        config={
            "mode": "smsc_health",
            "kz_login_env": "smsc_login_kz",
            "kz_password_env": "smsc_psw_kz",
            "uz_login_env": "UZ_SMS_LOGIN",
            "uz_password_env": "UZ_SMS_PASSWORD",
            "uz_base_url_env": "UZ_SMS_BASE_URL",
            "kz_low_balance": 5000,
        },
    )
    started_clock = monotonic()
    component_errors = {}
    kz_balance = None
    kz_currency = "KZT"
    kz_latency_ms = None
    uz_latency_ms = None
    http_status = None

    try:
        kz_login = required_env(service.config.get("kz_login_env", "smsc_login_kz"))
        kz_password = required_env(service.config.get("kz_password_env", "smsc_psw_kz"))
        request_started = monotonic()
        response, http_status = request_json(
            SMSC_KZ_BALANCE_URL,
            params={"login": kz_login, "psw": kz_password, "fmt": 3},
            timeout=service.timeout_seconds,
        )
        kz_latency_ms = elapsed_ms(request_started)
        if response.get("error") or response.get("error_code"):
            raise ExternalPollError(
                "SMSC.kz отклонил авторизацию",
                code="SMSC_KZ_AUTH_ERROR",
                http_status=http_status,
            )
        kz_balance = decimal_number(response.get("balance"))
        if kz_balance is None:
            raise ExternalPollError(
                "SMSC.kz не вернул баланс",
                code="SMSC_KZ_INVALID_BALANCE",
                http_status=http_status,
            )
        kz_currency = str(response.get("currency") or "KZT")
    except ExternalPollError as exc:
        component_errors["kz"] = exc

    try:
        uz_login = required_env(service.config.get("uz_login_env", "UZ_SMS_LOGIN"))
        uz_password = required_env(service.config.get("uz_password_env", "UZ_SMS_PASSWORD"))
        uz_base_url = required_env(service.config.get("uz_base_url_env", "UZ_SMS_BASE_URL"))
        http_status, uz_latency_ms = probe_http(
            smsc_uz_send_url(uz_base_url),
            basic_auth=(uz_login, uz_password),
            timeout=service.timeout_seconds,
        )
    except ExternalPollError as exc:
        component_errors["uz"] = exc

    if len(component_errors) == 2:
        error = ExternalPollError(
            "SMSC.kz и Play Mobile недоступны",
            code="SMSC_ALL_GATEWAYS_DOWN",
            http_status=next(
                (item.http_status for item in component_errors.values() if item.http_status),
                None,
            ),
        )
        payload = error_payload(service, error, started_at)
        http_status = error.http_status
    else:
        payload = build_smsc_payload(
            kz_balance,
            kz_currency,
            kz_latency_ms,
            uz_latency_ms,
            component_errors,
            started_at,
            float(service.config.get("kz_low_balance", 5000)),
        )
        error = None

    request_params = {
        "checks": ["kz_balance", "uz_read_only_get"],
        "component_errors": sorted(component_errors),
        "sms_sent": False,
    }
    persist_poll(service, payload, started_at, elapsed_ms(started_clock), http_status, request_params, error)
    return payload


def ensure_service(service_id, *, name, endpoint, service_type, unit, source_url, config) -> MonitoredService:
    defaults = {
        "name": name,
        "endpoint_slug": endpoint,
        "service_type": service_type,
        "unit": unit,
        "meta_label": "за 7 дней",
        "has_park_breakdown": service_type == ServiceType.PARK_TABLE,
        "is_active": True,
        "poll_interval_seconds": 300,
        "source_url": source_url,
        "timeout_seconds": 30,
        "config": config,
        "thresholds": {"retention_days": 30},
    }
    service, created = MonitoredService.objects.get_or_create(service_id=service_id, defaults=defaults)
    if created:
        return service
    if service.config.get("mode") == "mock" or service.source_url.startswith("https://example.local"):
        for field, value in defaults.items():
            setattr(service, field, value)
        service.save()
    return service


def amplitude_segmentation_params(event_name: str, period: list, group_by: list[dict]) -> dict:
    event = {"event_type": event_name, "group_by": group_by}
    return {
        "e": json.dumps(event, separators=(",", ":")),
        "m": "totals",
        "start": period[0].strftime("%Y%m%d"),
        "end": period[-1].strftime("%Y%m%d"),
        "i": 1,
        "limit": 1000,
    }


def amplitude_dimension_by_group(response: dict) -> dict[str, str]:
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("series"), list):
        raise ExternalPollError("Amplitude не вернул данные для привязки парков", code="AMPLITUDE_INVALID_PAYLOAD")
    candidates = defaultdict(lambda: defaultdict(int))
    for label, series in zip(data.get("seriesLabels", []), data["series"]):
        raw_label = str(label[-1] if isinstance(label, list) and label else label)
        dimensions = raw_label.rsplit("; ", 1)
        if len(dimensions) != 2:
            continue
        dimension, group_value = dimensions
        if dimension == "(none)" or group_value == "(none)":
            continue
        candidates[group_value][dimension] += sum(number(value) for value in series)
    return {
        group_value: max(values, key=lambda value: (values[value], value))
        for group_value, values in candidates.items()
        if values
    }


def infer_restaurant_park_map(city_response: dict, section_response: dict) -> dict[str, str]:
    cities = amplitude_dimension_by_group(city_response)
    sections = amplitude_dimension_by_group(section_response)
    city_parks = {
        "astana": "Astana Water World",
        "астана": "Astana Water World",
        "karaganda": "Karaganda Rock World",
        "караганда": "Karaganda Rock World",
        "taraz": "Taraz Ice World",
        "тараз": "Taraz Ice World",
        "shymkent": "Shymkent Ice World",
        "шымкент": "Shymkent Ice World",
    }
    section_parks = {
        "QR столы": "Almaty Magic Forest",
        "Экстрим зона": "Almaty Rock World",
        "Зал 2 этаж": "Almaty Rock World",
        "Зал 1 этаж": "Almaty Ice World",
        "1 этаж": "Almaty Ice World",
        "Зал": "Almaty Water World",
        "Зал 1 Этаж": "Shymkent Ice World",
        "Зал 2 Этаж": "Shymkent Ice World",
        "Зал 2й этаж": "Karaganda Rock World",
        "Самообслуживание КРГ": "Karaganda Rock World",
    }
    inferred = {}
    for group_value in set(cities) | set(sections):
        city = cities.get(group_value, "").casefold()
        park_name = next((name for value, name in city_parks.items() if value in city), None)
        if not park_name:
            park_name = section_parks.get(sections.get(group_value, ""))
        if park_name:
            inferred[group_value] = park_name
    return inferred


def build_restaurant_payload(
    response: dict,
    period: list,
    group_property: str,
    park_map: dict,
    checked_at,
    mapping_summary: dict | None = None,
) -> dict:
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, dict) or not isinstance(data.get("series"), list):
        raise ExternalPollError("Неожиданный ответ Amplitude Dashboard API", code="AMPLITUDE_INVALID_PAYLOAD")
    x_values = [str(value) for value in data.get("xValues", [])]
    indices = {value: index for index, value in enumerate(x_values)}
    park_map = {str(key): str(value) for key, value in park_map.items()}
    grouped = defaultdict(lambda: [0] * len(period))
    unmapped = set()

    for label, series in zip(data.get("seriesLabels", []), data["series"]):
        group_value = str(label[-1] if isinstance(label, list) and label else label)
        park_name = park_map.get(group_value)
        if not park_name:
            park_name = "Не сопоставлено"
            if any(number(value) for value in series):
                unmapped.add(group_value)
        for day_index, day in enumerate(period):
            source_index = indices.get(day.isoformat())
            if source_index is not None and source_index < len(series):
                grouped[park_name][day_index] += number(series[source_index])

    rows = []
    if park_map:
        ordered_names = list(dict.fromkeys(PARKS + sorted(set(park_map.values()) - set(PARKS))))
    else:
        ordered_names = ["Не сопоставлено"]
    if "Не сопоставлено" in grouped and "Не сопоставлено" not in ordered_names:
        ordered_names.append("Не сопоставлено")
    for park_name in ordered_names:
        values = grouped.get(park_name, [0] * len(period))
        states = {
            index: ("warn" if park_name == "Не сопоставлено" and value else "ok" if value else "no_data")
            for index, value in enumerate(values)
        }
        rows.append({"park": park_name, "values": values, "states": states})

    today = sum(row["values"][-1] for row in rows) if rows else 0
    week = sum(sum(row["values"]) for row in rows)
    if unmapped:
        status = Status.WARNING
        issues = [{"tone": "warn", "text": f"{len(unmapped)} {group_property} не сопоставлены с парками"}]
    elif week == 0:
        status = Status.NO_DATA
        issues = [{"tone": "warn", "text": "Amplitude не вернул QR-события за 7 дней"}]
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": "QR-события получены из Amplitude"}]
    return park_payload(
        "restaurant_qr", "restaurant-qr", "Рестораны QR", status, "заходов", rows,
        today, week, len(unmapped), issues, checked_at,
        summary={
            "event": "qr_code_scanned",
            "unmapped_groups": len(unmapped),
            "unmapped_values": sorted(unmapped),
            "park_mapping": mapping_summary or {},
        },
    )


def fetch_recent_kso_orders(service, token: str, period_from):
    source = service.config.get("source", "kso")
    orders, status, pages_read = fetch_recent_orders(
        service.source_url,
        token,
        source,
        period_from,
        timeout=service.timeout_seconds,
        max_pages=int(service.config.get("max_pages", 40)),
    )
    park_names = fetch_park_names(service.source_url, token, orders, timeout=service.timeout_seconds)
    return orders, park_names, status, pages_read


def fetch_park_names(source_url, token, orders, *, timeout) -> dict:
    park_ids = sorted({row.get("park") for row in orders if row.get("park") is not None})
    park_names = {}
    for park_id in park_ids:
        park, _ = request_json(
            f"{source_url.rsplit('/order/', 1)[0]}/park/{park_id}/",
            bearer_token=token,
            timeout=timeout,
        )
        park_names[park_id] = canonical_park_name(str(park.get("park_name") or park_id))
    return park_names


def fetch_recent_orders(source_url, token, source, period_from, *, timeout, max_pages):
    first, status = request_json(
        source_url,
        params={"source": source, "page": 1},
        bearer_token=token,
        timeout=timeout,
    )
    first_rows = paginated_results(first, "API заказов")
    count = number(first.get("count"))
    page_size = max(1, len(first_rows))
    last_page = max(1, math.ceil(count / page_size))
    orders = []
    pages_read = 0

    for page in range(last_page, max(0, last_page - max_pages), -1):
        body, status = request_json(
            source_url,
            params={"source": source, "page": page},
            bearer_token=token,
            timeout=timeout,
        )
        rows = paginated_results(body, "API заказов")
        pages_read += 1
        dated_rows = [
            (parse_timestamp(row.get("c_created") or row.get("time_create")), row)
            for row in rows
        ]
        dated_rows = [(stamp, row) for stamp, row in dated_rows if stamp]
        orders.extend(
            row
            for stamp, row in dated_rows
            if timezone.localtime(stamp).date() >= period_from
        )
        if dated_rows and min(timezone.localtime(stamp).date() for stamp, _ in dated_rows) < period_from:
            break
    else:
        if last_page > max_pages:
            raise ExternalPollError(
                f"Превышен лимит страниц заказов source={source}",
                code="ORDER_PAGE_LIMIT",
            )

    return orders, status, pages_read


def fetch_mobile_kassa_orders(
    source_url,
    token,
    source,
    cash_register_id,
    period,
    *,
    timeout,
    max_pages_per_day,
):
    orders = []
    pages_read = 0
    status = None
    for day in period:
        params = {
            "source": source,
            "c_created_date": day.isoformat(),
            "page": 1,
        }
        first, status = request_json(
            source_url,
            params=params,
            bearer_token=token,
            timeout=timeout,
        )
        first_rows = paginated_results(first, "BigData API заказов")
        page_size = max(1, len(first_rows))
        last_page = max(1, math.ceil(number(first.get("count")) / page_size))
        if last_page > max_pages_per_day:
            raise ExternalPollError(
                f"Превышен лимит страниц заказов за {day.isoformat()}",
                code="MOBILE_KASSA_PAGE_LIMIT",
            )

        pages_read += 1
        orders.extend(
            row for row in first_rows
            if order_cash_register_id(row) == cash_register_id
        )
        for page in range(2, last_page + 1):
            body, status = request_json(
                source_url,
                params={**params, "page": page},
                bearer_token=token,
                timeout=timeout,
            )
            pages_read += 1
            orders.extend(
                row for row in paginated_results(body, "BigData API заказов")
                if order_cash_register_id(row) == cash_register_id
            )

    return orders, status, pages_read


def order_cash_register_id(order):
    value = order.get("cash_register")
    if isinstance(value, dict):
        value = value.get("id")
    return number(value) if value is not None else None


def build_kso_payload(orders, park_names, period, checked_at):
    # Every order returned by the KSO API is a punched receipt. Production
    # orders all carry status=1, so the old filter that only counted status=2
    # reported zero receipts and a false "payments without a fiscal receipt"
    # warning. Rows are limited to the parks that actually have kiosks.
    counts = defaultdict(lambda: defaultdict(int))
    for order in orders:
        stamp = parse_timestamp(order.get("c_created") or order.get("time_create"))
        if not stamp:
            continue
        day = timezone.localtime(stamp).date()
        if day not in period:
            continue
        park_name = park_names.get(order.get("park"), str(order.get("park") or "Неизвестный парк"))
        counts[park_name][day] += 1

    observed = set(counts)
    names = [name for name in PARKS if name in observed] + sorted(observed - set(PARKS))
    rows = []
    for park_name in names:
        values = [counts[park_name][day] for day in period]
        rows.append({
            "park": park_name,
            "values": values,
            "states": {index: "ok" if value else "no_data" for index, value in enumerate(values)},
            "details": [
                {"date": day.isoformat(), "success": value, "failed": 0}
                for day, value in zip(period, values)
            ],
        })

    today_total = sum(row["values"][-1] for row in rows)
    week_total = sum(sum(row["values"]) for row in rows)
    if not rows:
        status = Status.NO_DATA
        issues = [{"tone": "warn", "text": "Нет KSO-заказов за 7 дней"}]
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": f"КСО пробивают чеки в {len(rows)} парках"}]
    return park_payload(
        "kso_park", "kso-park", "КСО Парк", status, "пробитых чеков", rows,
        today_total, week_total, 0, issues, checked_at,
        summary={"receipts_today": today_total, "receipts_week": week_total, "parks_with_kso": len(rows)},
    )


def fetch_nps_park_metrics(service, token, period):
    configured_ids = service.config.get("park_ids") or NPS_PARK_IDS
    park_ids = {
        park_name: number(configured_ids.get(park_name, park_id))
        for park_name, park_id in NPS_PARK_IDS.items()
    }

    def fetch_park(item):
        park_name, park_id = item
        daily = []
        status = None
        for day in period:
            data, status = request_json(
                service.source_url,
                params=nps_params(service, day, day + timedelta(days=1), park_id),
                bearer_token=token,
                timeout=service.timeout_seconds,
            )
            if not isinstance(data, dict):
                raise ExternalPollError(
                    "BigData NPS вернул неожиданный ответ",
                    code="NPS_INVALID_PAYLOAD",
                    http_status=status,
                )
            daily.append({
                "date": day.isoformat(),
                "sent": number(data.get("total_sent")),
                "responded": number(data.get("total_responded")),
                "failed": number(data.get("total_failed")),
                "response_rate": float(data.get("response_rate") or 0),
            })
        return park_name, daily, status

    with ThreadPoolExecutor(max_workers=len(park_ids)) as executor:
        fetched = list(executor.map(fetch_park, park_ids.items()))

    return (
        {park_name: daily for park_name, daily, _ in fetched},
        next((status for _, _, status in fetched if status is not None), None),
    )


def build_nps_payload(park_metrics: dict, period: list[date], checked_at) -> dict:
    rows = []
    today_sent = 0
    today_responded = 0
    week_sent = 0
    week_responded = 0
    today_failed = 0
    week_failed = 0

    for park_name in PARKS:
        daily_by_date = {
            item["date"]: item
            for item in park_metrics.get(park_name, [])
        }
        values = []
        states = {}
        details = []
        for index, day in enumerate(period):
            item = daily_by_date.get(day.isoformat(), {})
            sent = number(item.get("sent"))
            responded = number(item.get("responded"))
            failed = number(item.get("failed"))
            values.append([sent, responded])
            states[index] = "warn" if failed else "ok" if sent else "no_data"
            details.append({
                "date": day.isoformat(),
                "sent": sent,
                "responded": responded,
                "failed": failed,
                "response_rate": float(item.get("response_rate") or 0),
            })
            week_sent += sent
            week_responded += responded
            week_failed += failed
            if day == period[-1]:
                today_sent += sent
                today_responded += responded
                today_failed += failed
        rows.append({
            "park": park_name,
            "values": values,
            "states": states,
            "details": details,
        })

    if today_failed:
        status = Status.WARNING
        issues = [{"tone": "warn", "text": f"{today_failed} ошибок NPS-рассылки сегодня"}]
    elif week_sent == 0:
        status = Status.NO_DATA
        issues = [{"tone": "warn", "text": "Нет NPS-рассылок за 7 дней"}]
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": f"BigData: NPS получен по {len(rows)} паркам"}]

    return park_payload(
        "nps",
        "nps",
        "NPS рассылки",
        status,
        "пришло/ответили",
        rows,
        {"in": today_sent, "out": today_responded},
        {"in": week_sent, "out": week_responded},
        today_failed,
        issues,
        checked_at,
        summary={
            "today": {
                "sent": today_sent,
                "responded": today_responded,
                "failed": today_failed,
            },
            "week": {
                "sent": week_sent,
                "responded": week_responded,
                "failed": week_failed,
            },
            "parks": len(rows),
            "source": "BigData API",
        },
    )


def fetch_mobile_analytics(service, token: str, period: list[date]):
    common = {
        "created_after": period[0].isoformat(),
        "created_before": period[-1].isoformat(),
    }
    parks_response, http_status = request_json(
        service.source_url,
        params={"entity": "parks", "limit": 1000, "offset": 0},
        token_auth=token,
        timeout=service.timeout_seconds,
    )
    parks = analytics_rows(parks_response, "parks")
    active_parks = sum(1 for park in parks if park.get("is_active", True))

    active_achievements, http_status = analytics_count(
        service,
        token,
        "achievements",
        is_active="true",
    )
    completed_week, http_status = analytics_count(
        service,
        token,
        "user_achievements",
        status="completed",
        **common,
    )
    completed_today, http_status = analytics_count(
        service,
        token,
        "user_achievements",
        status="completed",
        created_after=period[-1].isoformat(),
        created_before=period[-1].isoformat(),
    )
    claimed_week, http_status = analytics_count(
        service,
        token,
        "claimed_rewards",
        is_claimed="true",
        **common,
    )
    claimed_today, http_status = analytics_count(
        service,
        token,
        "claimed_rewards",
        is_claimed="true",
        created_after=period[-1].isoformat(),
        created_before=period[-1].isoformat(),
    )
    return {
        "active_parks": active_parks,
        "parks_total": number(parks_response.get("count")) or len(parks),
        "active_achievements": active_achievements,
        "completed_today": completed_today,
        "completed_week": completed_week,
        "claimed_today": claimed_today,
        "claimed_week": claimed_week,
    }, http_status


def analytics_count(service, token, entity, **filters):
    response, http_status = request_json(
        service.source_url,
        params={"entity": entity, "limit": 1, "offset": 0, **filters},
        token_auth=token,
        timeout=service.timeout_seconds,
    )
    rows = analytics_rows(response, entity)
    return number(response.get("count")) if "count" in response else len(rows), http_status


def analytics_rows(response, entity):
    if not isinstance(response, dict) or response.get("entity") not in {None, entity}:
        raise ExternalPollError(
            f"Mobile API вернул неожиданный entity для {entity}",
            code="MOBILE_INVALID_ENTITY",
        )
    rows = response.get("data")
    if not isinstance(rows, list):
        raise ExternalPollError(
            f"Mobile API не вернул список {entity}",
            code="MOBILE_INVALID_PAYLOAD",
        )
    return rows


def build_bigdata_payload(
    period,
    daily_counts,
    latest_event_at,
    api_latency_ms,
    checked_at,
    freshness_warning_hours,
):
    today_count = daily_counts[-1] if daily_counts else 0
    week_count = sum(daily_counts)
    lag_seconds = None
    if latest_event_at:
        lag_seconds = max(0, int((checked_at - latest_event_at).total_seconds()))

    if week_count == 0:
        status = Status.NO_DATA
        issues = [{"tone": "warn", "text": "BigData API доступен, заказов за 7 дней нет"}]
    elif lag_seconds is not None and lag_seconds > freshness_warning_hours * 3600:
        status = Status.WARNING
        issues = [{"tone": "warn", "text": f"Последняя запись старше {freshness_warning_hours} ч"}]
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": "BigData API отвечает, данные заказов получены"}]

    freshness_value = human_duration(lag_seconds) if lag_seconds is not None else "нет событий"
    return {
        "service_id": "bigdata",
        "endpoint": "bigdata",
        "name": "Big Data",
        "status": status,
        "type": "app",
        "today": today_count,
        "unit": "заказов сегодня",
        "week": week_count,
        "metaLabel": "за 7 дней",
        "errors": 0,
        "updated": timezone.localtime(checked_at).strftime("%H:%M"),
        "stats": [
            {"label": "сегодня", "value": str(today_count)},
            {"label": "дней с данными", "value": str(sum(1 for value in daily_counts if value))},
            {"label": "latency API", "value": f"{api_latency_ms} мс", "tone": latency_tone(api_latency_ms)},
        ],
        "checks": [
            {"label": "BigData API", "value": "online", "state": "ok"},
            {
                "label": "Свежесть заказов",
                "value": freshness_value,
                "state": "warning" if status == Status.WARNING else "no_data" if latest_event_at is None else "ok",
            },
            {
                "label": "Данные за 7 дней",
                "value": str(week_count),
                "state": "ok" if week_count else "no_data",
            },
        ],
        "issues": issues,
        "summary": {
            "api_latency_ms": api_latency_ms,
            "latest_event_at": latest_event_at.isoformat() if latest_event_at else None,
            "data_lag_seconds": lag_seconds,
            "daily": [
                {"date": day.isoformat(), "orders": daily_counts[index]}
                for index, day in enumerate(period)
            ],
        },
    }


def build_mobile_app_payload(orders, period, analytics, checked_at, component_errors, park_names=None):
    # Every order the API returns for source=mobile_app is a punched receipt.
    # As with KSO, production orders carry status=1, so counting only status=2
    # showed zero receipts and a false "payments without a fiscal receipt"
    # warning. All orders in the period are counted now.
    #
    # Amounts are tracked per currency: Tashkent bills in soms, and adding them
    # to the tenge parks produced a total where 88% of the "tenge" was soms.
    park_names = park_names or {}
    metrics = defaultdict(lambda: defaultdict(lambda: {"receipts": 0, "amount": 0.0}))
    for order in orders:
        stamp = parse_timestamp(order.get("c_created") or order.get("time_create"))
        if not stamp:
            continue
        day = timezone.localtime(stamp).date()
        if day not in period:
            continue
        cell = metrics[day][park_currency(park_names.get(order.get("park"), ""))]
        cell["receipts"] += 1
        cell["amount"] += decimal_number(order.get("fact_sum")) or 0

    def totals(days, currency):
        return (
            sum(metrics[day][currency]["receipts"] for day in days),
            sum(metrics[day][currency]["amount"] for day in days),
        )

    kzt_today_count, kzt_today_amount = totals([period[-1]], "KZT")
    uzs_today_count, uzs_today_amount = totals([period[-1]], "UZS")
    kzt_week_count, kzt_week_amount = totals(period, "KZT")
    uzs_week_count, uzs_week_amount = totals(period, "UZS")
    receipts_today = kzt_today_count + uzs_today_count
    receipts_week = kzt_week_count + uzs_week_count
    average_today = kzt_today_amount / kzt_today_count if kzt_today_count else 0

    if component_errors:
        status = Status.WARNING
        failed_names = ", ".join(
            "Mobile API" if key == "mobile_api" else "фискализация"
            for key in component_errors
        )
        issues = [{"tone": "warn", "text": f"Недоступен компонент: {failed_names}"}]
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": "Mobile API и фискализация работают"}]

    analytics_online = "mobile_api" not in component_errors
    fiscal_online = "fiscalization" not in component_errors

    stats = [money_stat("сумма KZ", kzt_today_amount, tone="ok")]
    if uzs_week_count:
        stats.append(money_stat("сумма UZ", uzs_today_amount, "UZS"))
    else:
        stats.append(money_stat("средний чек", average_today))
    stats.append({
        "label": "награды сегодня",
        "value": str(analytics.get("claimed_today", 0)) if analytics_online else "—",
    })

    return {
        "service_id": "mobile_app",
        "endpoint": "mobile-app-checks",
        "name": "Avatariya МП",
        "status": status,
        "type": "app",
        "today": receipts_today,
        "unit": "чеков",
        "week": receipts_week,
        "metaLabel": "за 7 дней",
        "errors": len(component_errors),
        "updated": timezone.localtime(checked_at).strftime("%H:%M"),
        "stats": stats,
        "checks": [
            {
                "label": "Mobile API",
                "value": "online" if analytics_online else "offline",
                "state": "ok" if analytics_online else "down",
            },
            {
                "label": "Фискализация",
                "value": f"{receipts_today} сегодня" if fiscal_online else "offline",
                "state": "ok" if fiscal_online else "down",
            },
            {
                "label": "Активные парки",
                "value": str(analytics.get("active_parks", 0)) if analytics_online else "нет данных",
                "state": "ok" if analytics_online else "no_data",
            },
        ],
        "issues": issues,
        "summary": {
            "fiscalization": {
                "receipts_today": receipts_today,
                "receipts_week": receipts_week,
                "amount_today": {"KZT": round(kzt_today_amount, 2), "UZS": round(uzs_today_amount, 2)},
                "amount_week": {"KZT": round(kzt_week_amount, 2), "UZS": round(uzs_week_amount, 2)},
                "receipts_by_currency": {
                    "KZT": {"today": kzt_today_count, "week": kzt_week_count},
                    "UZS": {"today": uzs_today_count, "week": uzs_week_count},
                },
            },
            "achievements": analytics,
            "daily": [
                {
                    "date": day.isoformat(),
                    "receipts": metrics[day]["KZT"]["receipts"] + metrics[day]["UZS"]["receipts"],
                    "amount": {
                        "KZT": round(metrics[day]["KZT"]["amount"], 2),
                        "UZS": round(metrics[day]["UZS"]["amount"], 2),
                    },
                }
                for day in period
            ],
            "component_errors": sorted(component_errors),
        },
    }


def build_mobile_kassa_payload(
    orders,
    period,
    parks,
    cash_register,
    cash_register_id,
    checked_at,
    component_errors,
):
    metrics = defaultdict(lambda: {"successful": 0, "failed": 0, "amount": 0.0})
    for order in orders:
        stamp = parse_timestamp(order.get("c_created") or order.get("time_create"))
        if not stamp:
            continue
        day = timezone.localtime(stamp).date()
        if day not in period:
            continue
        status_value = str(order.get("status"))
        if status_value == "2":
            metrics[day]["successful"] += 1
            metrics[day]["amount"] += decimal_number(order.get("fact_sum")) or 0
        elif status_value == "1":
            metrics[day]["failed"] += 1

    today = metrics[period[-1]]
    successful_week = sum(metrics[day]["successful"] for day in period)
    failed_week = sum(metrics[day]["failed"] for day in period)
    amount_week = sum(metrics[day]["amount"] for day in period)
    total_today = today["successful"] + today["failed"]
    average_today = today["amount"] / today["successful"] if today["successful"] else 0
    error_count = today["failed"] + len(component_errors)
    payment_online = "payment_api" not in component_errors
    bigdata_online = "bigdata" not in component_errors

    park_id = number(cash_register.get("park")) if isinstance(cash_register, dict) else 0
    park_name = next(
        (
            str(park.get("name"))
            for park in parks
            if number(park.get("id")) == park_id and park.get("name")
        ),
        None,
    )

    if component_errors:
        status = Status.WARNING
        names = {
            "payment_api": "Payment API",
            "bigdata": "BigData",
        }
        error_text = "; ".join(
            f"{names[key]}: {component_errors[key]}"
            for key in component_errors
        )
        issues = [{"tone": "warn", "text": error_text}]
    elif today["failed"]:
        status = Status.WARNING
        issues = [{"tone": "warn", "text": f"{today['failed']} оплат без фискального чека сегодня"}]
    elif successful_week == 0:
        status = Status.NO_DATA
        issues = [{"tone": "warn", "text": f"За 7 дней чеков кассы {cash_register_id} нет"}]
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": "Payment API и фискализация работают"}]

    fiscal_state = (
        "down" if not bigdata_online
        else "warning" if today["failed"]
        else "ok" if total_today
        else "no_data"
    )
    return {
        "service_id": "mobile_kassa",
        "endpoint": "mobile-app-kassa",
        "name": "Мобильная касса",
        "status": status,
        "type": "app",
        "today": today["successful"],
        "unit": "чеков",
        "week": successful_week,
        "metaLabel": "за 7 дней",
        "errors": error_count,
        "updated": timezone.localtime(checked_at).strftime("%H:%M"),
        "stats": [
            money_stat("сумма сегодня", today["amount"], tone="ok" if today["amount"] else "")
            if bigdata_online
            else {"label": "сумма сегодня, ₸", "value": "—"},
            money_stat("средний чек", average_today)
            if bigdata_online
            else {"label": "средний чек, ₸", "value": "—"},
            {
                "label": "фискализация",
                "value": f"{today['successful']}/{total_today}" if bigdata_online else "—",
                "tone": "warn" if today["failed"] else "ok" if total_today else "",
            },
        ],
        "checks": [
            {
                "label": "Payment API",
                "value": "online" if payment_online else "offline",
                "state": "ok" if payment_online else "down",
            },
            {
                "label": "BigData",
                "value": "online" if bigdata_online else "offline",
                "state": "ok" if bigdata_online else "down",
            },
            {
                "label": "Фискализация",
                "value": f"{today['successful']}/{total_today}" if bigdata_online else "offline",
                "state": fiscal_state,
            },
        ],
        "issues": issues,
        "summary": {
            "cash_register_id": cash_register_id,
            "park": {"id": park_id or None, "name": park_name},
            "payment_api": {
                "online": payment_online,
                "parks_count": len(parks),
            },
            "component_errors": {
                key: {
                    "code": error.code,
                    "message": str(error),
                    "http_status": error.http_status,
                }
                for key, error in component_errors.items()
            },
            "fiscalization": {
                "successful_today": today["successful"],
                "failed_today": today["failed"],
                "successful_week": successful_week,
                "failed_week": failed_week,
                "amount_today": round(today["amount"], 2),
                "amount_week": round(amount_week, 2),
            },
            "daily": [
                {
                    "date": day.isoformat(),
                    "successful": metrics[day]["successful"],
                    "failed": metrics[day]["failed"],
                    "amount": round(metrics[day]["amount"], 2),
                }
                for day in period
            ],
        },
    }


def build_smsc_payload(
    kz_balance,
    kz_currency,
    kz_latency_ms,
    uz_latency_ms,
    component_errors,
    checked_at,
    low_balance,
):
    kz_online = "kz" not in component_errors
    uz_online = "uz" not in component_errors
    online_count = int(kz_online) + int(uz_online)
    low_balance_warning = kz_online and kz_balance < low_balance

    if component_errors:
        status = Status.WARNING
        failed = ", ".join(key.upper() for key in component_errors)
        issues = [{"tone": "warn", "text": f"Недоступен SMS-шлюз: {failed}"}]
    elif low_balance_warning:
        status = Status.WARNING
        issues = [{"tone": "warn", "text": f"Баланс SMSC.kz ниже {low_balance:.0f} {kz_currency}"}]
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": "Оба SMS-шлюза доступны без отправки SMS"}]

    balance_value = f"{format_plain_number(round(kz_balance))} {kz_currency}" if kz_online else "—"
    return {
        "service_id": "smsc",
        "endpoint": "smsc",
        "name": "SMSC KZ / UZ",
        "status": status,
        "type": "app",
        "today": online_count,
        "unit": "из 2 шлюзов online",
        "week": round(kz_balance or 0),
        "metaLabel": "баланс KZ",
        "errors": len(component_errors),
        "updated": timezone.localtime(checked_at).strftime("%H:%M"),
        "stats": [
            {
                "label": f"баланс KZ, {kz_currency}" if kz_online else "баланс KZ",
                "value": format_plain_number(round(kz_balance)) if kz_online else "—",
                "tone": "warn" if low_balance_warning else "ok",
            },
            {"label": "latency KZ", "value": f"{kz_latency_ms} мс" if kz_online else "offline"},
            {"label": "latency UZ", "value": f"{uz_latency_ms} мс" if uz_online else "offline"},
        ],
        "checks": [
            {
                "label": "SMSC.kz API",
                "value": "online" if kz_online else "offline",
                "state": "ok" if kz_online else "down",
            },
            {
                "label": "Баланс KZ",
                "value": balance_value,
                "state": "warning" if low_balance_warning else "ok" if kz_online else "no_data",
            },
            {
                "label": "Play Mobile UZ",
                "value": "online (GET)" if uz_online else "offline",
                "state": "ok" if uz_online else "down",
            },
        ],
        "issues": issues,
        "summary": {
            "kz": {
                "online": kz_online,
                "balance": round(kz_balance) if kz_online else None,
                "currency": kz_currency,
                "latency_ms": kz_latency_ms,
            },
            "uz": {
                "online": uz_online,
                "latency_ms": uz_latency_ms,
                "probe_method": "GET",
                "sms_sent": False,
            },
            "component_errors": sorted(component_errors),
        },
    }


def fetch_bitrix_reviews(service, endpoint: str, period: list[date]):
    rating_field = service.config.get("rating_field", "UF_CRM_1764681576366")
    review_date_field = service.config.get("review_date_field", "UF_CRM_1764681627030")
    organization_field = service.config.get("organization_field", "UF_CRM_1764682170302")
    select = [
        "ID",
        "STAGE_ID",
        "SOURCE_ID",
        "ORIGIN_ID",
        rating_field,
        review_date_field,
        organization_field,
        "DATE_CREATE",
        "DATE_MODIFY",
    ]
    filters = {
        "CATEGORY_ID": int(service.config.get("category_id", 14)),
        f">={review_date_field}": period[0].isoformat(),
        f"<={review_date_field}": period[-1].isoformat(),
        f"!{organization_field}": False,
    }
    rows = []
    start = 0
    pages_read = 0
    max_pages = int(service.config.get("max_pages", 40))
    http_status = None
    while pages_read < max_pages:
        body, http_status = request_json(
            endpoint,
            json_body={
                "select": select,
                "filter": filters,
                "order": {review_date_field: "ASC", "ID": "ASC"},
                "start": start,
            },
            timeout=max(30, service.timeout_seconds),
        )
        if body.get("error"):
            message = str(body.get("error_description") or body["error"])
            raise ExternalPollError(f"Bitrix24 API: {message}", code="BITRIX_API_ERROR", http_status=http_status)
        page = body.get("result")
        if not isinstance(page, list):
            raise ExternalPollError("Bitrix24 вернул неожиданный формат", code="BITRIX_INVALID_PAYLOAD")
        rows.extend(page)
        pages_read += 1
        if body.get("next") is None:
            return rows, http_status, pages_read
        start = body["next"]
    raise ExternalPollError(
        f"Bitrix24 превысил лимит {max_pages * 50} отзывов за период",
        code="BITRIX_PAGE_LIMIT",
        http_status=http_status,
    )


def build_bitrix_reviews_payload(reviews: list[dict], service, period: list[date], checked_at) -> dict:
    rating_field = service.config.get("rating_field", "UF_CRM_1764681576366")
    review_date_field = service.config.get("review_date_field", "UF_CRM_1764681627030")
    organization_field = service.config.get("organization_field", "UF_CRM_1764682170302")
    negative_max = float(service.config.get("negative_rating_max", 3))
    new_stage = service.config.get("new_stage", "C14:NEW")
    today = period[-1]
    aggregates = {
        "today": 0,
        "week": 0,
        "negative_today": 0,
        "negative_week": 0,
        "unprocessed_today": 0,
        "unprocessed_week": 0,
    }
    ratings = []
    sources = defaultdict(int)
    stages = defaultdict(int)
    parks = defaultdict(lambda: {"reviews": 0, "negative": 0, "rating_sum": 0.0, "rated": 0})
    unknown_organizations = set()
    latest_review_date = None

    for review in reviews:
        review_date = parse_bitrix_date(review.get(review_date_field))
        if not review_date or review_date not in period:
            continue
        aggregates["week"] += 1
        if review_date == today:
            aggregates["today"] += 1
        latest_review_date = max(latest_review_date, review_date) if latest_review_date else review_date

        rating = decimal_number(review.get(rating_field))
        is_negative = rating is not None and rating <= negative_max
        if rating is not None:
            ratings.append(rating)
        if is_negative:
            aggregates["negative_week"] += 1
            if review_date == today:
                aggregates["negative_today"] += 1

        stage = str(review.get("STAGE_ID") or "unknown")
        stages[stage] += 1
        if stage == new_stage:
            aggregates["unprocessed_week"] += 1
            if review_date == today:
                aggregates["unprocessed_today"] += 1

        organization_id = str(review.get(organization_field) or "").strip()
        source_id = str(review.get("SOURCE_ID") or "").strip()
        if organization_id in BITRIX_YANDEX_ORGANIZATIONS or source_id == "7":
            source = "yandex"
        elif organization_id in BITRIX_ORGANIZATION_PARKS or source_id in {"6", "UC_TEMO1A"}:
            source = "2gis"
        else:
            source = "unknown"
        sources[source] += 1

        park_name = BITRIX_ORGANIZATION_PARKS.get(organization_id)
        if not park_name:
            if organization_id:
                unknown_organizations.add(organization_id)
            continue
        park = parks[park_name]
        park["reviews"] += 1
        park["negative"] += int(is_negative)
        if rating is not None:
            park["rating_sum"] += rating
            park["rated"] += 1

    average_rating = sum(ratings) / len(ratings) if ratings else None
    park_summary = {}
    for park_name in PARKS:
        values = parks[park_name]
        park_summary[park_name] = {
            "reviews": values["reviews"],
            "negative": values["negative"],
            "average_rating": round(values["rating_sum"] / values["rated"], 2) if values["rated"] else None,
        }

    issues = []
    if unknown_organizations:
        issues.append({"tone": "warn", "text": f"{len(unknown_organizations)} организаций не сопоставлены с парками"})
    if aggregates["negative_today"]:
        issues.append({"tone": "warn", "text": f"{aggregates['negative_today']} негативных отзывов сегодня"})
    elif aggregates["unprocessed_today"]:
        issues.append({"tone": "warn", "text": f"{aggregates['unprocessed_today']} новых отзывов ждут обработки"})

    if aggregates["week"] == 0:
        status = Status.NO_DATA
        issues = [{"tone": "warn", "text": "Нет отзывов за 7 дней"}]
    elif issues:
        status = Status.WARNING
    else:
        status = Status.WORKING
        issues = [{"tone": "ok", "text": "Отзывы Bitrix24 обработаны"}]

    return {
        "service_id": "gis_reviews",
        "endpoint": "gis-reviews",
        "name": "Отзывы 2ГИС",
        "status": status,
        "type": "app",
        "today": aggregates["today"],
        "unit": "отзывов",
        "week": aggregates["week"],
        "metaLabel": "за 7 дней",
        "errors": aggregates["negative_today"],
        "updated": timezone.localtime(checked_at).strftime("%H:%M"),
        "stats": [
            {"label": "рейтинг (7д)", "value": f"{average_rating:.1f}" if average_rating is not None else "—",
             "tone": "ok" if average_rating is not None and average_rating >= 4 else "warn"},
            {"label": "негатив (7д)", "value": str(aggregates["negative_week"]),
             "tone": "warn" if aggregates["negative_week"] else "ok"},
            {"label": "не обработано", "value": str(aggregates["unprocessed_week"]),
             "tone": "warn" if aggregates["unprocessed_week"] else "ok"},
        ],
        "checks": [
            {"label": "Bitrix24 API", "value": "online", "state": "ok"},
            {"label": "2ГИС", "value": str(sources["2gis"]), "state": "ok" if sources["2gis"] else "no_data"},
            {"label": "Яндекс", "value": str(sources["yandex"]), "state": "ok" if sources["yandex"] else "no_data"},
        ],
        "issues": issues,
        "summary": {
            **aggregates,
            "average_rating": round(average_rating, 2) if average_rating is not None else None,
            "sources": dict(sources),
            "stages": dict(stages),
            "parks": park_summary,
            "unknown_organization_ids": sorted(unknown_organizations),
            "latest_review_date": latest_review_date.isoformat() if latest_review_date else None,
        },
    }


def park_payload(service_id, endpoint, name, status, unit, rows, today, week, errors, issues, checked_at, summary):
    return {
        "service_id": service_id,
        "endpoint": endpoint,
        "name": name,
        "status": status,
        "type": "park-table",
        "unit": unit,
        "today": today,
        "week": week,
        "errors": errors,
        "updated": timezone.localtime(checked_at).strftime("%H:%M"),
        "rows": rows,
        "issues": issues,
        "summary": summary,
    }


def error_payload(service, error: ExternalPollError, checked_at) -> dict:
    common = {
        "service_id": service.service_id,
        "endpoint": service.endpoint_slug,
        "name": service.name,
        "status": Status.NO_DATA if error.code.endswith("_ENV_MISSING") else Status.DOWN,
        "type": service.service_type,
        "today": 0,
        "unit": service.unit,
        "week": 0,
        "errors": 1,
        "updated": timezone.localtime(checked_at).strftime("%H:%M"),
        "issues": [{"tone": "down", "text": str(error)}],
        "summary": {},
    }
    if service.service_type == ServiceType.PARK_TABLE:
        common["rows"] = []
    elif service.service_id == "gis_reviews":
        common["stats"] = [
            {"label": "рейтинг (7д)", "value": "—"},
            {"label": "негатив (7д)", "value": "—"},
            {"label": "не обработано", "value": "—"},
        ]
        common["checks"] = [{"label": "Bitrix24 API", "value": "offline", "state": "down"}]
    elif service.service_id == "bigdata":
        common["stats"] = [
            {"label": "сегодня", "value": "—"},
            {"label": "дней с данными", "value": "—"},
            {"label": "latency API", "value": "—"},
        ]
        common["checks"] = [{"label": "BigData API", "value": "offline", "state": "down"}]
    elif service.service_id == "mobile_app":
        common["stats"] = [
            {"label": "сумма сегодня", "value": "—"},
            {"label": "средний чек", "value": "—"},
            {"label": "награды сегодня", "value": "—"},
        ]
        common["checks"] = [
            {"label": "Mobile API", "value": "offline", "state": "down"},
            {"label": "Фискализация", "value": "offline", "state": "down"},
        ]
    elif service.service_id == "mobile_kassa":
        common["stats"] = [
            {"label": "сумма сегодня", "value": "—"},
            {"label": "средний чек", "value": "—"},
            {"label": "фискализация", "value": "—"},
        ]
        common["checks"] = [
            {"label": "Payment API", "value": "offline", "state": "down"},
            {"label": "BigData", "value": "offline", "state": "down"},
            {"label": "Фискализация", "value": "offline", "state": "down"},
        ]
    elif service.service_id == "smsc":
        common["stats"] = [
            {"label": "баланс KZ", "value": "—"},
            {"label": "latency KZ", "value": "—"},
            {"label": "latency UZ", "value": "—"},
        ]
        common["checks"] = [
            {"label": "SMSC.kz API", "value": "offline", "state": "down"},
            {"label": "Play Mobile UZ", "value": "offline", "state": "down"},
        ]
    else:
        common["stats"] = [
            {"label": "отправлено", "value": "-"},
            {"label": "доставлено", "value": "-"},
            {"label": "ответили", "value": "-"},
        ]
        common["checks"] = [{"label": "BigData API", "value": "offline", "state": "down"}]
    return common


def persist_poll(service, payload, started_at, duration_ms, http_status, request_params, error):
    with transaction.atomic():
        ServiceSnapshot.objects.filter(service=service, snapshot_at__gt=started_at).update(
            snapshot_at=started_at - timedelta(seconds=1)
        )
        poll_log = ServicePollLog.objects.create(
            service=service,
            started_at=started_at,
            finished_at=timezone.now(),
            duration_ms=duration_ms,
            status=PollStatus.SUCCESS if payload["status"] == Status.WORKING else PollStatus.ERROR if payload["status"] == Status.DOWN else PollStatus.WARNING,
            triggered_by="external-services-poller",
            endpoint_url=service.source_url,
            http_status=http_status,
            request_payload=request_params,
            response_payload={"status": payload["status"], "summary": payload.get("summary", {})},
            error_code=error.code if error else "",
            error_message=str(error) if error else "",
            error_details={"issues": payload.get("issues", [])} if error else {},
        )
        snapshot = ServiceSnapshot.objects.create(
            service=service,
            business_date=timezone.localdate(started_at),
            snapshot_at=started_at,
            status=payload["status"],
            today_value={"value": payload.get("today", 0)},
            week_value={"value": payload.get("week", 0)},
            errors_count=payload.get("errors", 0),
            parks_count=len(payload.get("rows", [])),
            display_payload=payload,
            raw_payload={"source": service.config.get("mode"), "summary": payload.get("summary", {})},
        )
        create_child_metrics(snapshot, payload)
        sync_incident(service, snapshot, poll_log, payload, error)
        service.status = payload["status"]
        service.last_poll_at = started_at
        if payload["status"] == Status.WORKING:
            service.last_success_at = started_at
        else:
            service.last_error_at = started_at
        service.save(update_fields=["status", "last_poll_at", "last_success_at", "last_error_at", "updated_at"])
        # Old snapshots and logs are removed by prune_monitoring_history.


def create_child_metrics(snapshot, payload):
    if payload.get("type") == ServiceType.PARK_TABLE:
        for row in payload.get("rows", []):
            park = Park.objects.filter(name=row["park"]).first()
            if not park:
                continue
            values = []
            dates = date_period(snapshot.snapshot_at, len(row["values"]))
            for index, value in enumerate(row["values"]):
                values.append({"date": dates[index].isoformat(), "value": value, "status": row["states"].get(index, "ok")})
            ParkMetric.objects.create(
                snapshot=snapshot,
                park=park,
                status=normalize_row_status(row["states"].get(len(row["values"]) - 1, "no_data")),
                today_value={"value": row["values"][-1] if row["values"] else 0},
                values_7_days=values,
                errors_count=sum(1 for state in row["states"].values() if state in {"warn", "warning", "down"}),
                last_event_at=snapshot.snapshot_at,
                details={"source": snapshot.service.config.get("mode")},
            )
        return
    for index, check in enumerate(payload.get("checks", []), start=1):
        ComponentCheck.objects.create(
            snapshot=snapshot,
            key=f"external_{index}",
            label=check["label"],
            state={"ok": CheckState.OK, "warning": CheckState.WARNING, "warn": CheckState.WARNING,
                   "down": CheckState.DOWN, "no_data": CheckState.NO_DATA}[check["state"]],
            value=check.get("value", ""),
            details={},
        )


def sync_incident(service, snapshot, poll_log, payload, error):
    service.incidents.filter(error_code__startswith="MOCK_").exclude(
        status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED]
    ).update(status=IncidentStatus.RESOLVED, resolved_at=timezone.now())
    code = f"{service.service_id.upper()}_POLL"
    opened = service.incidents.filter(error_code=code).exclude(
        status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED]
    )
    if payload["status"] == Status.WORKING:
        opened.update(status=IncidentStatus.RESOLVED, resolved_at=timezone.now())
        return
    message = str(error) if error else payload.get("issues", [{}])[0].get("text", "Требуется проверка")
    values = {
        "snapshot": snapshot,
        "poll_log": poll_log,
        "severity": Severity.DOWN if payload["status"] == Status.DOWN else Severity.WARNING,
        "title": f"{service.name}: требуется проверка",
        "message": message,
        "error_details": {"summary": payload.get("summary", {})},
        "last_seen_at": snapshot.snapshot_at,
        "resolved_at": None,
    }
    incident = opened.first()
    if incident:
        for field, value in values.items():
            setattr(incident, field, value)
        incident.save()
    else:
        ServiceIncident.objects.create(
            service=service, error_code=code, status=IncidentStatus.OPEN,
            first_seen_at=snapshot.snapshot_at, **values,
        )


class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(
    url,
    *,
    params=None,
    bearer_token=None,
    token_auth=None,
    basic_auth=None,
    json_body=None,
    timeout=30,
    allow_redirects=True,
):
    if params:
        url = f"{url}{'&' if '?' in url else '?'}{urlencode(params)}"
    headers = {"Accept": "application/json"}
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    if token_auth:
        headers["Authorization"] = f"Token {token_auth}"
    if basic_auth:
        encoded = base64.b64encode(f"{basic_auth[0]}:{basic_auth[1]}".encode()).decode()
        headers["Authorization"] = f"Basic {encoded}"
    body = None
    if json_body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(json_body).encode("utf-8")
    request = Request(url, data=body, headers=headers)
    open_request = urlopen if allow_redirects else build_opener(RejectRedirect()).open
    try:
        with open_request(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
            return body, response.status
    except HTTPError as exc:
        raise ExternalPollError(f"API вернул HTTP {exc.code}", code="EXTERNAL_HTTP_ERROR", http_status=exc.code) from exc
    except URLError as exc:
        raise ExternalPollError(f"API недоступен: {exc.reason}", code="EXTERNAL_NETWORK_ERROR") from exc
    except TimeoutError as exc:
        raise ExternalPollError("Превышен таймаут API", code="EXTERNAL_TIMEOUT") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExternalPollError("API вернул некорректный JSON", code="EXTERNAL_INVALID_JSON") from exc


def probe_http(url, *, basic_auth=None, timeout=30):
    headers = {"Accept": "application/json"}
    if basic_auth:
        encoded = base64.b64encode(f"{basic_auth[0]}:{basic_auth[1]}".encode()).decode()
        headers["Authorization"] = f"Basic {encoded}"
    request = Request(url, headers=headers, method="GET")
    started = monotonic()
    try:
        with urlopen(request, timeout=timeout) as response:
            response.read(1024)
            return response.status, elapsed_ms(started)
    except HTTPError as exc:
        if exc.code in {400, 405, 415, 422}:
            return exc.code, elapsed_ms(started)
        message = "Play Mobile отклонил авторизацию" if exc.code in {401, 403} else f"API вернул HTTP {exc.code}"
        raise ExternalPollError(
            message,
            code="SMSC_UZ_HTTP_ERROR",
            http_status=exc.code,
        ) from exc
    except URLError as exc:
        raise ExternalPollError(
            f"Play Mobile недоступен: {exc.reason}",
            code="SMSC_UZ_NETWORK_ERROR",
        ) from exc
    except TimeoutError as exc:
        raise ExternalPollError(
            "Превышен таймаут Play Mobile",
            code="SMSC_UZ_TIMEOUT",
        ) from exc


def dashboard_base_url() -> str:
    return (
        os.environ.get("AMPLITUDE_DASHBOARD_URL")
        or os.environ.get("AMPLITUDE_EXPORT_URL")
        or AMPLITUDE_DEFAULT_URL
    ).strip().rstrip("/")


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        prefix = name.split("_", 1)[0]
        raise ExternalPollError(f"Не задана переменная окружения {name}", code=f"{prefix}_ENV_MISSING")
    return value


def positive_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ExternalPollError(
            f"{name} должен быть целым числом",
            code="MOBILE_KASSA_CONFIG_INVALID",
        ) from exc
    if value <= 0:
        raise ExternalPollError(
            f"{name} должен быть больше нуля",
            code="MOBILE_KASSA_CONFIG_INVALID",
        )
    return value


def json_env_map(name: str) -> dict[str, str]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ExternalPollError(f"{name} содержит некорректный JSON", code="AMPLITUDE_MAP_INVALID") from exc
    return {str(key): str(item) for key, item in value.items()} if isinstance(value, dict) else {}


def nps_params(service, date_from, date_to, park_id=None):
    params = {
        "mailing_source": service.config.get("mailing_source", "whatsapp"),
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
    }
    if park_id is not None:
        params["park_id"] = park_id
    return params


def bigdata_order_url(value: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ExternalPollError(
            "Некорректный URL интеграции",
            code="EXTERNAL_URL_INVALID",
        )
    if parsed.path.rstrip("/") not in {"", "/api/v1"}:
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", parsed.query, ""))
    return api_endpoint_url(value, "/api/v1/order/")


def bigdata_read_order_url(value: str) -> str:
    parsed = validated_url(value)
    path = parsed.path.rstrip("/")
    if path.endswith("/api/v1/order/read"):
        target_path = f"{path}/"
    elif path.endswith("/api/v1/order"):
        target_path = f"{path}/read/"
    else:
        target_path = "/api/v1/order/read/"
    return urlunparse((parsed.scheme, parsed.netloc, target_path, "", "", ""))


def bigdata_cash_register_url(value: str, cash_register_id: int) -> str:
    parsed = validated_url(value)
    return urlunparse((
        parsed.scheme,
        parsed.netloc,
        f"/api/v1/cash_register/{cash_register_id}/",
        "",
        "",
        "",
    ))


def mobile_analytics_url(value: str) -> str:
    return api_endpoint_url(value, "/api/achievements/analytics/")


def smsc_uz_send_url(value: str) -> str:
    return api_endpoint_url(value, "/send")


def api_endpoint_url(value: str, endpoint_path: str) -> str:
    parsed = validated_url(value)
    current_path = parsed.path.rstrip("/")
    endpoint = endpoint_path.rstrip("/")
    if current_path.endswith(endpoint):
        path = f"{current_path}/" if endpoint_path.endswith("/") else current_path
    elif current_path.endswith("/api/v1") and endpoint.startswith("/api/v1/"):
        path = f"{current_path}{endpoint[len('/api/v1'):]}"
        if endpoint_path.endswith("/"):
            path += "/"
    elif current_path:
        path = f"{current_path}{endpoint_path if endpoint_path.startswith('/') else '/' + endpoint_path}"
    else:
        path = endpoint_path
    return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))


def validated_url(value: str):
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ExternalPollError(
            "Некорректный URL интеграции",
            code="EXTERNAL_URL_INVALID",
        )
    return parsed


def mobile_kassa_parks(response) -> list[dict]:
    rows = response.get("data") if isinstance(response, dict) else None
    if not isinstance(rows, list):
        raise ExternalPollError(
            "Payment API не вернул список парков",
            code="MOBILE_KASSA_PAYMENT_INVALID",
        )
    return [
        {"id": number(row.get("id")), "name": str(row.get("name") or "")}
        for row in rows
        if isinstance(row, dict) and row.get("id") is not None
    ]


def paginated_results(response, source_name):
    if not isinstance(response, dict) or not isinstance(response.get("results"), list):
        raise ExternalPollError(
            f"{source_name} вернул неожиданный ответ",
            code="EXTERNAL_INVALID_PAYLOAD",
        )
    return response["results"]


def date_period(checked_at, days: int) -> list:
    end = timezone.localdate(checked_at)
    return [end - timedelta(days=index) for index in reversed(range(max(1, days)))]


def parse_timestamp(value) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed


def parse_bitrix_date(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def canonical_park_name(value: str) -> str:
    lowered = value.casefold()
    aliases = {
        "алматы волшебный лес": "Almaty Magic Forest",
        "алматы мир воды": "Almaty Water World",
        "алматы мир льда": "Almaty Ice World",
        "алматы мир скал": "Almaty Rock World",
    }
    return aliases.get(lowered, value)


def normalize_row_status(value):
    return {"ok": Status.WORKING, "warn": Status.WARNING, "warning": Status.WARNING,
            "down": Status.DOWN, "no_data": Status.NO_DATA}.get(value, Status.NO_DATA)


def number(value) -> int:
    try:
        return int(round(float(value or 0)))
    except (TypeError, ValueError):
        return 0


def decimal_number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def human_duration(seconds) -> str:
    if seconds is None:
        return "нет данных"
    if seconds < 60:
        return f"{seconds} сек"
    if seconds < 3600:
        return f"{round(seconds / 60)} мин"
    return f"{round(seconds / 3600, 1)} ч"


def money_stat(label: str, value, currency: str = "KZT", **extra) -> dict:
    """Stat tile for an amount.

    The tile is about 118px wide in design space, so values like
    "250 000 сум" were cut off with an ellipsis. The currency goes into the
    label instead, leaving the tile to show the number alone.
    """
    suffix = CURRENCY_SUFFIX.get(currency, currency)
    return {"label": f"{label}, {suffix}", "value": format_plain_number(round(float(value or 0))), **extra}


def format_money(value, currency: str = "KZT") -> str:
    suffix = CURRENCY_SUFFIX.get(currency, currency)
    return f"{round(float(value or 0)):,} {suffix}".replace(",", " ")


def park_currency(park_name: str) -> str:
    return "UZS" if park_name in UZS_PARKS else "KZT"


def format_plain_number(value) -> str:
    if value is None:
        return "—"
    number_value = float(value)
    decimals = 0 if number_value.is_integer() else 2
    return f"{number_value:,.{decimals}f}".replace(",", " ")


def latency_tone(value) -> str:
    return "warn" if value >= 2000 else "ok"


def elapsed_ms(started_clock) -> int:
    return round((monotonic() - started_clock) * 1000)
