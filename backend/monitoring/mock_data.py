from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


TZ = ZoneInfo("Asia/Qyzylorda")

PARKS = [
    "Almaty Rock World",
    "Almaty Ice World",
    "Almaty Water World",
    "Almaty Magic Forest",
    "Astana Water World",
    "Karaganda Rock World",
    "Taraz Ice World",
    "Shymkent Ice World",
    "Tashkent Rock World",
]

DASHBOARD_SERVICES = [
    {
        "service_id": "restaurant_qr",
        "endpoint": "restaurant-qr",
        "name": "Рестораны QR",
        "status": "working",
        "type": "park-table",
        "unit": "заходов",
        "updated": "14:30",
        "errors": 0,
        "rows": [
            {"park": "Almaty Rock World", "values": [48, 52, 56, 54, 59, 57, 68]},
            {"park": "Almaty Ice World", "values": [39, 42, 46, 44, 47, 49, 54]},
            {"park": "Almaty Water World", "values": [61, 64, 66, 65, 67, 70, 82]},
            {"park": "Almaty Magic Forest", "values": [30, 32, 34, 33, 32, 28, 41]},
            {"park": "Astana Water World", "values": [51, 53, 55, 56, 58, 61, 57]},
            {"park": "Karaganda Rock World", "values": [44, 45, 46, 48, 50, 47, 49]},
            {"park": "Taraz Ice World", "values": [31, 33, 34, 35, 36, 37, 36]},
            {"park": "Shymkent Ice World", "values": [39, 41, 42, 43, 45, 46, 44]},
        ],
        "issues": [{"tone": "ok", "text": "QR открывается во всех парках"}],
    },
    {
        "service_id": "kso_park",
        "endpoint": "kso-park",
        "name": "КСО Парк",
        "status": "warning",
        "type": "park-table",
        "unit": "чеков",
        "updated": "14:20",
        "errors": 5,
        "rows": [
            {"park": "Almaty Rock World", "values": [74, 76, 82, 80, 76, 84, 86]},
            {"park": "Almaty Ice World", "values": [61, 65, 62, 68, 44, 70, 42], "states": {4: "warn", 6: "warn"}},
            {"park": "Almaty Water World", "values": [88, 91, 94, 100, 98, 104, 103], "states": {6: "warn"}},
            {"park": "Almaty Magic Forest", "values": [63, 64, 64, 70, 82, 60, 89]},
            {"park": "Astana Water World", "values": [66, 68, 70, 72, 80, 81, 73]},
            {"park": "Karaganda Rock World", "values": [58, 61, 63, 64, 68, 71, 67]},
            {"park": "Taraz Ice World", "values": [43, 45, 48, 52, 56, 58, 55]},
            {"park": "Shymkent Ice World", "values": [49, 52, 55, 58, 61, 64, 61]},
        ],
        "issues": [
            {"tone": "warn", "text": "Ice World: 2 кассы на повторной синхронизации"},
            {"tone": "warn", "text": "Water World: 3 ошибки фискального ответа"},
        ],
    },
    {
        "service_id": "access_control",
        "endpoint": "access-control",
        "name": "Контроль СКУД",
        "status": "warning",
        "type": "park-table",
        "unit": "вход/выход",
        "updated": "14:28",
        "errors": 5,
        "rows": [
            {"park": "Almaty Rock World", "values": [[320, 318], [335, 333], [342, 340], [350, 349], [360, 358], [368, 367], [380, 379]]},
            {"park": "Almaty Ice World", "values": [[270, 269], [278, 276], [286, 284], [296, 295], [302, 301], [306, 304], [304, 302]]},
            {"park": "Almaty Water World", "values": [[380, 377], [402, 399], [410, 406], [424, 421], [418, 416], [430, 426], [410, 402]], "states": {6: "down"}},
            {"park": "Almaty Magic Forest", "values": [[120, 118], [110, 109], [112, 110], [110, 109], [125, 124], [106, 105], [146, 145]]},
            {"park": "Astana Water World", "values": [[240, 238], [252, 251], [260, 258], [266, 264], [275, 274], [281, 279], [289, 288]]},
            {"park": "Karaganda Rock World", "values": [[210, 208], [218, 216], [225, 223], [232, 231], [240, 238], [246, 244], [251, 250]]},
            {"park": "Taraz Ice World", "values": [[150, 148], [154, 153], [160, 159], [166, 164], [170, 169], [173, 172], [176, 175]]},
            {"park": "Shymkent Ice World", "values": [[195, 193], [200, 199], [207, 205], [214, 212], [218, 217], [220, 219], [222, 221]]},
        ],
        "issues": [
            {"tone": "down", "text": "Water World: 1 турникет offline"},
            {"tone": "warn", "text": "5 отказов доступа за день"},
        ],
    },
    {
        "service_id": "nps",
        "endpoint": "nps",
        "name": "NPS рассылки",
        "status": "working",
        "type": "park-table",
        "unit": "пришло/ответили",
        "updated": "14:28",
        "errors": 0,
        "rows": [
            {"park": "Almaty Rock World", "values": [[38, 11], [42, 13], [40, 12], [45, 14], [41, 12], [44, 14], [48, 15]]},
            {"park": "Almaty Ice World", "values": [[27, 8], [29, 9], [31, 10], [28, 9], [30, 9], [32, 10], [34, 11]]},
            {"park": "Almaty Water World", "values": [[39, 14], [41, 15], [43, 16], [40, 14], [45, 17], [42, 15], [46, 17]]},
            {"park": "Almaty Magic Forest", "values": [[48, 18], [50, 19], [52, 20], [49, 18], [53, 20], [51, 19], [55, 21]]},
            {"park": "Astana Water World", "values": [[36, 11], [38, 12], [37, 12], [40, 13], [39, 12], [41, 13], [43, 14]]},
            {"park": "Karaganda Rock World", "values": [[33, 12], [35, 13], [34, 12], [36, 13], [37, 14], [35, 13], [39, 14]]},
            {"park": "Taraz Ice World", "values": [[15, 0], [17, 0], [16, 0], [18, 0], [17, 0], [19, 0], [20, 0]]},
            {"park": "Shymkent Ice World", "values": [[34, 7], [36, 7], [35, 7], [37, 8], [38, 8], [36, 7], [40, 8]]},
        ],
        "issues": [{"tone": "ok", "text": "BigData: NPS получен по 8 паркам"}],
    },
    {
        "service_id": "avatracker",
        "endpoint": "avatracker",
        "name": "AvaTracker",
        "status": "working",
        "type": "app",
        "today": 180,
        "unit": "отметок",
        "week": 1260,
        "errors": 3,
        "updated": "14:30",
        "stats": [
            {"label": "сотрудники", "value": "92"},
            {"label": "опоздания", "value": "12", "tone": "warn"},
            {"label": "пропуски", "value": "3", "tone": "warn"},
        ],
        "checks": [
            {"label": "FaceID", "value": "1 ошибка", "state": "warn"},
            {"label": "Геолокация", "value": "2 ошибки", "state": "warn"},
            {"label": "Журнал смен", "value": "online", "state": "ok"},
        ],
    },
    {
        "service_id": "mobile_app",
        "endpoint": "mobile-app-checks",
        "name": "Avatariya МП",
        "status": "working",
        "type": "app",
        "today": 210,
        "unit": "чеков",
        "week": 1480,
        "errors": 2,
        "updated": "14:24",
        "stats": [
            {"label": "сумма чеков", "value": "1.89M"},
            {"label": "средний чек", "value": "9000"},
            {"label": "оплаты", "value": "208/210", "tone": "ok"},
        ],
        "checks": [
            {"label": "API заказов", "value": "online", "state": "ok"},
            {"label": "Платежи", "value": "2 ошибки", "state": "warn"},
            {"label": "Push-события", "value": "online", "state": "ok"},
        ],
    },
    {
        "service_id": "hr_mobile_app",
        "endpoint": "hr-mobile-app",
        "name": "HR Tech",
        "status": "warning",
        "type": "app",
        "today": 35,
        "unit": "регистраций",
        "week": 210,
        "errors": 6,
        "updated": "14:22",
        "stats": [
            {"label": "активность", "value": "180"},
            {"label": "ошибки входа", "value": "4", "tone": "warn"},
            {"label": "ошибки регистрации", "value": "2", "tone": "warn"},
        ],
        "checks": [
            {"label": "Авторизация", "value": "warning", "state": "warn"},
            {"label": "Регистрация", "value": "2 ошибки", "state": "warn"},
            {"label": "Профили", "value": "online", "state": "ok"},
        ],
    },
    {
        "service_id": "mobile_kassa",
        "endpoint": "mobile-app-kassa",
        "name": "Мобильное приложение Касса",
        "status": "working",
        "type": "app",
        "today": 156,
        "unit": "чеков",
        "week": 1080,
        "errors": 1,
        "updated": "14:26",
        "stats": [
            {"label": "сумма чеков", "value": "1.4M"},
            {"label": "средний чек", "value": "9000"},
            {"label": "фискализация", "value": "155/156", "tone": "ok"},
        ],
        "checks": [
            {"label": "Фискализация", "value": "online", "state": "ok"},
            {"label": "WebKassa API", "value": "online", "state": "ok"},
            {"label": "Платежи", "value": "online", "state": "ok"},
        ],
    },
    {
        "service_id": "gis_reviews",
        "endpoint": "gis-reviews",
        "name": "Отзывы 2ГИС",
        "status": "warning",
        "type": "app",
        "today": 18,
        "unit": "отзывов",
        "week": 96,
        "errors": 0,
        "updated": "14:15",
        "stats": [
            {"label": "рейтинг", "value": "4.6", "tone": "ok"},
            {"label": "жалобы", "value": "3", "tone": "warn"},
            {"label": "не обработано", "value": "2", "tone": "warn"},
        ],
        "checks": [
            {"label": "2ГИС API", "value": "online", "state": "ok"},
            {"label": "Парсер", "value": "online", "state": "ok"},
            {"label": "Последний отзыв", "value": "5 мин", "state": "ok"},
        ],
    },
    {
        "service_id": "smsc",
        "endpoint": "smsc",
        "name": "SMSC",
        "status": "working",
        "type": "app",
        "today": 320,
        "unit": "SMS",
        "week": 2150,
        "errors": 2,
        "updated": "14:25",
        "stats": [
            {"label": "доставлено", "value": "318", "tone": "ok"},
            {"label": "баланс", "value": "12 400 ₸"},
            {"label": "ошибки", "value": "2", "tone": "warn"},
        ],
        "checks": [
            {"label": "SMSC API", "value": "online", "state": "ok"},
            {"label": "Баланс", "value": "норма", "state": "ok"},
            {"label": "Отчёты доставки", "value": "online", "state": "ok"},
        ],
    },
    {
        "service_id": "webkassa",
        "endpoint": "webkassa",
        "name": "Web Kassa",
        "status": "warning",
        "type": "app",
        "today": 612,
        "unit": "чеков",
        "week": 4300,
        "errors": 3,
        "updated": "14:24",
        "stats": [
            {"label": "успешно", "value": "609", "tone": "ok"},
            {"label": "офлайн-очередь", "value": "3", "tone": "warn"},
            {"label": "токен", "value": "активен", "tone": "ok"},
        ],
        "checks": [
            {"label": "WebKassa API", "value": "online", "state": "ok"},
            {"label": "Токен", "value": "активен", "state": "ok"},
            {"label": "Офлайн-очередь", "value": "3 чека", "state": "warn"},
        ],
    },
    {
        "service_id": "internet_lines",
        "endpoint": "internet-lines",
        "name": "Линии провайдеров",
        "status": "warning",
        "type": "app",
        "static": True,
        "today": 7,
        "unit": "из 7 линий online",
        "metaLabel": "доступность 24ч",
        "week": 96.5,
        "errors": 0,
        "updated": "14:31",
        "summary": {
            "online_lines": 7,
            "total_lines": 7,
            "online_percent": 100,
            "availability_24h": 96.5,
            "online_locations": 4,
            "total_locations": 4,
        },
        "stats": [
            {"label": "линии online", "value": "7/7", "tone": "ok"},
            {"label": "локации работают", "value": "4/4", "tone": "ok"},
            {"label": "доступность 24ч", "value": "96.50%", "tone": "warn"},
        ],
        "checks": [
            {"label": "Water world Almaty", "value": "1/1 online", "state": "ok"},
            {"label": "Winter world Almaty", "value": "2/2 online", "state": "ok"},
            {"label": "Water world Astana", "value": "2/2 online", "state": "ok"},
            {"label": "Magic forest Almaty", "value": "2/2 online", "state": "warn"},
        ],
        "locations": [
            {
                "code": "almaty-vm",
                "name": "Water world Almaty",
                "status": "working",
                "online_lines": 1,
                "total_lines": 1,
                "availability_24h": 100,
                "lines": [
                    {"code": "almaty-vm-megatel", "provider": "MEGATEL-NET", "host": "46.8.25.195", "status": "working", "state": "online", "latency_ms": 4.1, "packet_loss_percent": 0, "availability_24h": 100, "history": [True, True, True, True, True, True]},
                ],
            },
            {
                "code": "almaty-zm",
                "name": "Winter world Almaty",
                "status": "working",
                "online_lines": 2,
                "total_lines": 2,
                "availability_24h": 99.9,
                "lines": [
                    {"code": "almaty-zm-bazis", "provider": "BAZIS-TELECOM", "host": "89.107.99.103", "status": "working", "state": "online", "latency_ms": 5.7, "packet_loss_percent": 0, "availability_24h": 99.86, "history": [True, True, True, True, True, True]},
                    {"code": "almaty-zm-nls", "provider": "NLS", "host": "87.255.198.245", "status": "working", "state": "online", "latency_ms": 3.6, "packet_loss_percent": 0, "availability_24h": 99.93, "history": [True, True, True, True, True, True]},
                ],
            },
            {
                "code": "astana",
                "name": "Water world Astana",
                "status": "working",
                "online_lines": 2,
                "total_lines": 2,
                "availability_24h": 100,
                "lines": [
                    {"code": "astana-line-1", "provider": "Канал 1", "host": "195.189.70.133", "status": "working", "state": "online", "latency_ms": 19.2, "packet_loss_percent": 0, "availability_24h": 100, "history": [True, True, True, True, True, True]},
                    {"code": "astana-line-2", "provider": "Канал 2", "host": "45.8.119.9", "status": "working", "state": "online", "latency_ms": 19.8, "packet_loss_percent": 0, "availability_24h": 100, "history": [True, True, True, True, True, True]},
                ],
            },
            {
                "code": "duman",
                "name": "Magic forest Almaty",
                "status": "warning",
                "online_lines": 2,
                "total_lines": 2,
                "availability_24h": 87.85,
                "lines": [
                    {"code": "duman-kaznetcom", "provider": "KazNetCom", "host": "194.31.135.29", "status": "warning", "state": "online", "latency_ms": 3.8, "packet_loss_percent": 0, "availability_24h": 82.85, "history": [True, True, False, True, True, True]},
                    {"code": "duman-nls", "provider": "NLS", "host": "79.143.23.229", "status": "warning", "state": "online", "latency_ms": 4.7, "packet_loss_percent": 0, "availability_24h": 92.85, "history": [True, True, True, False, True, True]},
                ],
            },
        ],
        "issues": [
            {"tone": "warn", "text": "Magic forest Almaty: доступность каналов за период ниже 99%"},
        ],
    },
    {
        "service_id": "bigdata",
        "endpoint": "bigdata",
        "name": "Big Data",
        "status": "working",
        "type": "app",
        "today": 42000,
        "unit": "событий",
        "week": 295000,
        "errors": 1,
        "updated": "14:28",
        "stats": [
            {"label": "лаг данных", "value": "2 мин", "tone": "ok"},
            {"label": "ETL jobs", "value": "8/8", "tone": "ok"},
            {"label": "latency", "value": "180 мс", "tone": "ok"},
        ],
        "checks": [
            {"label": "API", "value": "online", "state": "ok"},
            {"label": "ETL пайплайны", "value": "online", "state": "ok"},
            {"label": "Свежесть данных", "value": "2 мин", "state": "ok"},
        ],
    },
]

EVENTS = [
    {"lvl": "warning", "svc": "КСО Парк · Almaty Ice World", "txt": "2 кассы ждут повторную синхронизацию"},
    {"lvl": "down", "svc": "Контроль СКУД · Almaty Water World", "txt": "1 турникет offline, входы идут через соседнюю группу"},
    {"lvl": "warning", "svc": "HR Tech", "txt": "6 ошибок входа и регистрации за сегодня"},
    {"lvl": "warning", "svc": "NPS рассылки", "txt": "2 события BigData находятся в повторной обработке"},
    {"lvl": "warning", "svc": "AvaTracker", "txt": "FaceID и геолокация дали 3 ошибки за день"},
    {"lvl": "warning", "svc": "Web Kassa", "txt": "3 чека в офлайн-очереди ОФД"},
    {"lvl": "warning", "svc": "Линии провайдеров · Water world Astana", "txt": "1 кратковременный разрыв канала"},
    {"lvl": "warning", "svc": "Отзывы 2ГИС", "txt": "2 новые жалобы без ответа"},
]


def now() -> datetime:
    return datetime.now(TZ)


def date_range(days: int = 7) -> list[str]:
    today = now().date()
    return [(today - timedelta(days=days - 1 - index)).isoformat() for index in range(days)]


def updated_at(time_value: str) -> str:
    hour, minute = [int(part) for part in time_value.split(":")]
    current = now()
    candidate = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate > current:
        candidate = current - timedelta(minutes=1)
    return candidate.isoformat()


def is_pair(value) -> bool:
    return isinstance(value, list)


def total_cells(values):
    if any(is_pair(value) for value in values):
        total = {"in": 0, "out": 0}
        for value in values:
            left, right = value if is_pair(value) else [value, value]
            total["in"] += left
            total["out"] += right
        return total
    return sum(values)


def service_today(service):
    if service["type"] == "park-table":
        return total_cells([row["values"][-1] for row in service["rows"]])
    return service["today"]


def service_week(service):
    if service["type"] == "park-table":
        return total_cells([value for row in service["rows"] for value in row["values"]])
    return service["week"]


def park_id(name: str) -> str:
    return name.lower().replace(" ", "_")


def row_state(row: dict, index: int) -> str:
    return row.get("states", {}).get(index, "working")


def period(days: int = 7) -> dict:
    dates = date_range(days)
    return {
        "date": dates[-1],
        "date_from": dates[0],
        "date_to": dates[-1],
        "days": days,
    }


def generated_days(total_today: int, total_week: int) -> list[dict]:
    dates = date_range()
    remaining = max(0, total_week - total_today)
    base = remaining // 6 if remaining else total_today
    values = [max(0, base + ((index % 3) - 1) * max(1, base // 12)) for index in range(6)]
    values.append(total_today)
    return [{"date": date, "value": value} for date, value in zip(dates, values)]


def services() -> list[dict]:
    return deepcopy(DASHBOARD_SERVICES)


def get_service_by_id(service_id: str) -> dict | None:
    return next((service for service in services() if service["service_id"] == service_id), None)


def get_service_by_endpoint(endpoint: str) -> dict | None:
    return next((service for service in services() if service["endpoint"] == endpoint), None)


def dashboard_payload() -> dict:
    service_items = services()
    counts = {
        "working": sum(1 for service in service_items if service["status"] == "working"),
        "warning": sum(1 for service in service_items if service["status"] == "warning"),
        "down": sum(1 for service in service_items if service["status"] == "down"),
        "no_data": sum(1 for service in service_items if service["status"] == "no_data"),
    }
    return {
        "generated_at": now().isoformat(),
        "date_labels": date_range(),
        "refresh_interval_seconds": 45,
        "park_rotation_seconds": 30,
        "app_rotation_seconds": 18,
        "counts": counts,
        "services": service_items,
        "events": deepcopy(EVENTS),
    }


def services_summary() -> list[dict]:
    return [
        {
            "service_id": service["service_id"],
            "endpoint": f"/api/v1/monitoring/{service['endpoint']}",
            "name": service["name"],
            "status": service["status"],
            "type": service["type"],
            "updated_at": updated_at(service["updated"]),
        }
        for service in services()
    ]


def service_payload(service: dict) -> dict:
    base = {
        "service": service["service_id"],
        "name": service["name"],
        "status": service["status"],
        "updated_at": updated_at(service["updated"]),
        "endpoint": f"/api/v1/monitoring/{service['endpoint']}",
        "period": period(),
        "display": deepcopy(service),
    }

    if service["type"] == "park-table":
        today_total = service_today(service)
        week_total = service_week(service)
        if service["service_id"] == "access_control":
            base["totals"] = {
                "entries_today": today_total["in"],
                "exits_today": today_total["out"],
                "entries_last_7_days": week_total["in"],
                "exits_last_7_days": week_total["out"],
                "parks_count": len(service["rows"]),
                "errors_count": service.get("errors", 0),
            }
        else:
            base["totals"] = {
                "today": today_total,
                "last_7_days": week_total,
                "parks_count": len(service["rows"]),
                "errors_count": service.get("errors", 0),
            }
        base["parks"] = [_park_payload(row) for row in service["rows"]]
        base["issues"] = deepcopy(service.get("issues", []))
        return base

    base["totals"] = {
        "today": service["today"],
        "last_7_days": service["week"],
        "errors_count": service.get("errors", 0),
    }
    base["stats"] = deepcopy(service.get("stats", []))
    base["checks"] = deepcopy(service.get("checks", []))
    base["days"] = generated_days(service["today"], service["week"])
    base["issues"] = [
        event for event in deepcopy(EVENTS) if event["svc"].startswith(service["name"])
    ]
    return base


def _park_payload(row: dict) -> dict:
    dates = date_range()
    current = row["values"][-1]
    is_access = is_pair(current)
    days = []
    for index, (date, value) in enumerate(zip(dates, row["values"])):
        day = {"date": date, "status": row_state(row, index)}
        if is_access:
            day["entries"] = value[0]
            day["exits"] = value[1]
        else:
            day["value"] = value
        days.append(day)

    today = {
        "status": row_state(row, len(row["values"]) - 1),
        "last_event_at": now().replace(minute=max(0, now().minute - 5), second=0, microsecond=0).isoformat(),
    }
    if is_access:
        today.update({"entries": current[0], "exits": current[1]})
    else:
        today.update({"value": current})

    return {
        "park_id": park_id(row["park"]),
        "park_name": row["park"],
        "status": today["status"],
        "today": today,
        "last_7_days_total": total_cells(row["values"]),
        "days": days,
    }
