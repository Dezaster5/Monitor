# Рестораны QR - требования к API мониторинга

**Сервис:** Рестораны QR (`restaurant_qr`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает по 8 паркам:

- количество открытий ресторанного QR за выбранный день;
- динамику по дням за последние 7 дней;
- уникальных пользователей и повторные открытия, если это можно определить;
- время последнего QR-открытия;
- статус сервиса по каждому парку;
- ошибки открытия или обработки QR.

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
GET /api/v1/monitoring/restaurant-qr?date=2026-06-12&days=7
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
| `date` | `YYYY-MM-DD` | нет | День, который считается "сегодня" в ответе. Если не передан, брать текущую дату. |
| `days` | integer | нет | Количество дней истории. Для ТВ-дашборда нужно `7`. |

### Ответ `200 OK`

```json
{
  "service": "restaurant_qr",
  "name": "Рестораны QR",
  "status": "working",
  "updated_at": "2026-06-12T14:30:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "today": 245,
    "last_7_days": 1420,
    "parks_count": 8,
    "errors_count": 0
  },
  "parks": [
    {
      "park_id": "almaty_rock_world",
      "park_name": "Almaty Rock World",
      "status": "working",
      "today": {
        "qr_visits": 68,
        "unique_users": 54,
        "repeat_visits": 14,
        "errors_count": 0,
        "last_visit_at": "2026-06-12T14:20:00+05:00"
      },
      "last_7_days_total": 394,
      "days": [
        { "date": "2026-06-06", "qr_visits": 48, "errors_count": 0 },
        { "date": "2026-06-07", "qr_visits": 52, "errors_count": 0 },
        { "date": "2026-06-08", "qr_visits": 56, "errors_count": 0 },
        { "date": "2026-06-09", "qr_visits": 54, "errors_count": 0 },
        { "date": "2026-06-10", "qr_visits": 59, "errors_count": 0 },
        { "date": "2026-06-11", "qr_visits": 57, "errors_count": 0 },
        { "date": "2026-06-12", "qr_visits": 68, "errors_count": 0 }
      ]
    }
  ],
  "issues": []
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `restaurant_qr`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Когда данные актуализированы. Нужна таймзона `+05:00`. |
| `totals.today` | integer | Сумма `qr_visits` за `date` по всем паркам. |
| `totals.last_7_days` | integer | Сумма `qr_visits` за весь период по всем паркам. |
| `totals.errors_count` | integer | Количество ошибок QR за `date`. |
| `parks[].park_id` | string | Стабильный технический ID парка. |
| `parks[].park_name` | string | Название парка. |
| `parks[].status` | string | Статус QR по конкретному парку. |
| `parks[].today.qr_visits` | integer | QR-открытия за `date`. |
| `parks[].today.unique_users` | integer/null | Уникальные пользователи, если доступно. |
| `parks[].today.repeat_visits` | integer/null | Повторные открытия. |
| `parks[].today.last_visit_at` | ISO 8601/null | Последнее QR-открытие. |
| `parks[].days[]` | array | Ровно 7 дневных точек для таблицы на ТВ. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Данные получены, ошибок нет или они не влияют на отображение. |
| `warning` | Есть частичные ошибки, задержка данных или часть парков без свежих данных. |
| `down` | API/источник недоступен или сервис QR не работает. |
| `no_data` | Запрос успешный, но за день нет данных. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "INVALID_DATE",
    "message": "date must be in YYYY-MM-DD format"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры запроса. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка источника данных. |
| `503` | Источник временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Если данных нет, возвращать нули и `status: "no_data"`, а не HTTP-ошибку.
- ID и названия парков должны быть стабильными.
- Не добавлять персональные поля и ФИО в ответ.
