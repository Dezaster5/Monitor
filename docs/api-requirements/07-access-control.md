# Контроль СКУД - требования к API мониторинга

**Сервис:** Контроль СКУД (`access_control`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает по 8 паркам:

- количество входов и выходов через турникеты;
- формат отображения на ТВ: `вход/выход`, например `320/319`;
- динамику входов/выходов за последние 7 дней;
- состояние контроллеров входа и выхода;
- количество турникетов online/offline;
- ошибки доступа и последний проход.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/access-control?date=2026-06-12&days=7
Authorization: Bearer <api_token>
Accept: application/json
```

### JSON-представление параметров запроса

```json
{
  "date": "2026-06-12",
  "days": 7,
  "include_controller_status": true
}
```

### Ответ `200 OK`

```json
{
  "service": "access_control",
  "name": "Контроль СКУД",
  "status": "warning",
  "updated_at": "2026-06-12T14:28:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "entries_today": 1240,
    "exits_today": 1231,
    "entries_last_7_days": 8200,
    "exits_last_7_days": 8154,
    "unique_visitors_today": 1120,
    "turnstiles_online": 63,
    "turnstiles_offline": 1,
    "access_errors_today": 5,
    "parks_count": 8
  },
  "parks": [
    {
      "park_id": "almaty_water_world",
      "park_name": "Almaty Water World",
      "status": "warning",
      "today": {
        "entries_count": 410,
        "exits_count": 402,
        "unique_visitors": 386,
        "turnstiles_online": 7,
        "turnstiles_offline": 1,
        "access_errors": 3,
        "last_pass_at": "2026-06-12T14:26:00+05:00"
      },
      "controllers": {
        "entry": {
          "state": "ok",
          "last_seen_at": "2026-06-12T14:27:30+05:00"
        },
        "exit": {
          "state": "warning",
          "last_seen_at": "2026-06-12T14:19:10+05:00",
          "message": "1 турникет offline"
        }
      },
      "last_7_days_total": {
        "entries": 2874,
        "exits": 2847
      },
      "days": [
        { "date": "2026-06-06", "entries": 380, "exits": 377, "access_errors": 0 },
        { "date": "2026-06-07", "entries": 402, "exits": 399, "access_errors": 0 },
        { "date": "2026-06-08", "entries": 410, "exits": 406, "access_errors": 0 },
        { "date": "2026-06-09", "entries": 424, "exits": 421, "access_errors": 0 },
        { "date": "2026-06-10", "entries": 418, "exits": 416, "access_errors": 1 },
        { "date": "2026-06-11", "entries": 430, "exits": 426, "access_errors": 1 },
        { "date": "2026-06-12", "entries": 410, "exits": 402, "access_errors": 3 }
      ]
    }
  ],
  "issues": [
    {
      "level": "warning",
      "park_id": "almaty_water_world",
      "message": "1 турникет offline, входы идут через соседнюю группу",
      "created_at": "2026-06-12T14:18:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `access_control`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.entries_today` | integer | Все входы за `date`. |
| `totals.exits_today` | integer | Все выходы за `date`. |
| `totals.entries_last_7_days` | integer | Все входы за период. |
| `totals.exits_last_7_days` | integer | Все выходы за период. |
| `totals.access_errors_today` | integer | Ошибки/отказы доступа за день. |
| `parks[].today.entries_count` | integer | Входы по парку за `date`. |
| `parks[].today.exits_count` | integer | Выходы по парку за `date`. |
| `parks[].controllers.entry.state` | string | Контроллер входа: `ok`, `warning`, `down`. |
| `parks[].controllers.exit.state` | string | Контроллер выхода: `ok`, `warning`, `down`. |
| `parks[].days[]` | array | Ровно 7 дневных точек с `entries` и `exits`. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Контроллеры входа/выхода online, данные свежие. |
| `warning` | Есть offline-турникеты, отказы доступа или задержка одного контроллера. |
| `down` | Нет связи со СКУД или данные не обновляются. |
| `no_data` | За выбранный день проходов нет, но API работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "ACCESS_CONTROL_UNAVAILABLE",
    "message": "Access control source is unavailable"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | Источник СКУД временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Для ТВ важны обе цифры: входы и выходы. Не отдавать только общий total.
- Не возвращать ФИО посетителей, номера карт, телефоны и другие персональные данные.
- Не добавлять персональные поля, ФИО, должности или владельцев сервиса.
