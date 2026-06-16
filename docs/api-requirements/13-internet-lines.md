# Линии провайдера интернета (ping) - требования к API мониторинга

**Сервис:** Линии провайдера интернета (`internet_lines`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждую 1 минуту

## Что нужно отдавать

Дашборд показывает по 8 паркам:

- доступность линии (up/down);
- пинг (latency, мс);
- потерю пакетов (%);
- аптайм за выбранный день;
- наличие и состояние резервного канала;
- время последнего разрыва;
- динамику за последние 7 дней.

Парки:

- `Almaty Rock World`
- `Almaty Ice World`
- `Almaty Water World`
- `Almaty Magic Forest`
- `Astana Water World`
- `Karaganda Rock World`
- `Taraz Ice World`
- `Shymkent Ice World`

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/internet-lines?date=2026-06-12&days=7
Authorization: Bearer <api_token>
Accept: application/json
```

### JSON-представление параметров запроса

```json
{
  "date": "2026-06-12",
  "days": 7,
  "include_parks": true
}
```

| Параметр | Тип | Обязательный | Описание |
|---|---:|---:|---|
| `date` | `YYYY-MM-DD` | нет | День, который считается "сегодня" в ответе. |
| `days` | integer | нет | Количество дней истории. Для ТВ-дашборда нужно `7`. |

### Ответ `200 OK`

```json
{
  "service": "internet_lines",
  "name": "Линии провайдера интернета",
  "status": "working",
  "updated_at": "2026-06-12T14:29:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "lines_total": 64,
    "lines_online": 63,
    "lines_offline": 1,
    "average_latency_ms": 24,
    "average_packet_loss": 0.2,
    "outages_today": 1,
    "errors_count": 1
  },
  "parks": [
    {
      "park_id": "astana_water_world",
      "park_name": "Astana Water World",
      "status": "warning",
      "today": {
        "state": "up",
        "latency_ms": 31,
        "packet_loss": 0.5,
        "uptime_percent": 99.7,
        "outages_count": 1,
        "last_outage_at": "2026-06-12T09:15:00+05:00",
        "backup_channel": "ok"
      },
      "days": [
        { "date": "2026-06-06", "uptime_percent": 100.0, "avg_latency_ms": 22, "outages": 0 },
        { "date": "2026-06-07", "uptime_percent": 100.0, "avg_latency_ms": 23, "outages": 0 },
        { "date": "2026-06-08", "uptime_percent": 99.9, "avg_latency_ms": 24, "outages": 0 },
        { "date": "2026-06-09", "uptime_percent": 100.0, "avg_latency_ms": 22, "outages": 0 },
        { "date": "2026-06-10", "uptime_percent": 99.8, "avg_latency_ms": 25, "outages": 1 },
        { "date": "2026-06-11", "uptime_percent": 100.0, "avg_latency_ms": 23, "outages": 0 },
        { "date": "2026-06-12", "uptime_percent": 99.7, "avg_latency_ms": 31, "outages": 1 }
      ]
    }
  ],
  "issues": [
    {
      "level": "warning",
      "park_id": "astana_water_world",
      "message": "1 кратковременный разрыв канала",
      "created_at": "2026-06-12T09:15:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `internet_lines`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.lines_total` | integer | Всего отслеживаемых линий. |
| `totals.lines_online` | integer | Линий online на момент опроса. |
| `totals.lines_offline` | integer | Линий offline. |
| `totals.average_latency_ms` | integer | Средний пинг по всем линиям. |
| `totals.average_packet_loss` | number | Средняя потеря пакетов, %. |
| `parks[].today.state` | string | `up` или `down`. |
| `parks[].today.latency_ms` | integer | Текущий пинг линии парка. |
| `parks[].today.packet_loss` | number | Потеря пакетов линии парка, %. |
| `parks[].today.uptime_percent` | number | Аптайм линии за `date`. |
| `parks[].today.backup_channel` | string | `ok`, `active`, `down`, `none`. |
| `parks[].days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Все линии online, latency и потери в пределах порогов. |
| `warning` | Высокий пинг/потери, кратковременные разрывы или работа на резервном канале. |
| `down` | Одна или несколько линий offline без резерва, нет связи. |
| `no_data` | Опрос не дал результата (нет свежих ping-данных). |

## 4. Ошибки API

```json
{
  "error": {
    "code": "PING_SOURCE_UNAVAILABLE",
    "message": "Ping monitoring source is unavailable"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | Источник мониторинга временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Опрос линий по ICMP/ping; пороги latency и packet_loss для статуса `warning` задаются настройками.
- Учитывать резервный канал: если основной down, а резерв up — статус `warning`, а не `down`.
- ID и названия парков/линий должны быть стабильными.
