# Web Kassa (ОФД) - требования к API мониторинга

**Сервис:** Web Kassa (`webkassa`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает по 8 паркам:

- количество фискализированных чеков за выбранный день;
- ошибки фискализации;
- количество офлайн-чеков в очереди (не отправленных в ОФД);
- состояние API WebKassa и токена/сессии;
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
GET /api/v1/monitoring/webkassa?date=2026-06-12&days=7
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
  "service": "webkassa",
  "name": "Web Kassa",
  "status": "warning",
  "updated_at": "2026-06-12T14:24:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "fiscalized_today": 612,
    "fiscalized_last_7_days": 4300,
    "successful_today": 609,
    "fiscal_errors_today": 3,
    "offline_queue": 3,
    "token_state": "active",
    "token_expires_at": "2026-06-12T20:00:00+05:00",
    "errors_count": 3,
    "parks_count": 8
  },
  "checks": {
    "webkassa_api": {
      "state": "ok",
      "last_success_at": "2026-06-12T14:23:40+05:00"
    },
    "token": {
      "state": "ok",
      "expires_at": "2026-06-12T20:00:00+05:00"
    },
    "offline_queue": {
      "state": "warning",
      "queue_size": 3,
      "oldest_queued_at": "2026-06-12T13:40:00+05:00"
    }
  },
  "parks": [
    {
      "park_id": "almaty_ice_world",
      "park_name": "Almaty Ice World",
      "status": "warning",
      "today": {
        "fiscalized_count": 78,
        "fiscal_errors": 2,
        "offline_queue": 2,
        "last_fiscal_at": "2026-06-12T14:20:00+05:00"
      },
      "last_7_days_total": 540
    }
  ],
  "days": [
    { "date": "2026-06-06", "fiscalized": 590, "fiscal_errors": 0 },
    { "date": "2026-06-07", "fiscalized": 620, "fiscal_errors": 1 },
    { "date": "2026-06-08", "fiscalized": 650, "fiscal_errors": 0 },
    { "date": "2026-06-09", "fiscalized": 600, "fiscal_errors": 0 },
    { "date": "2026-06-10", "fiscalized": 630, "fiscal_errors": 2 },
    { "date": "2026-06-11", "fiscalized": 598, "fiscal_errors": 0 },
    { "date": "2026-06-12", "fiscalized": 612, "fiscal_errors": 3 }
  ],
  "issues": [
    {
      "level": "warning",
      "park_id": "almaty_ice_world",
      "message": "3 чека в офлайн-очереди ОФД",
      "created_at": "2026-06-12T13:45:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `webkassa`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.fiscalized_today` | integer | Фискализировано чеков за `date`. |
| `totals.fiscalized_last_7_days` | integer | Фискализировано за 7 дней. |
| `totals.successful_today` | integer | Успешно отправлено в ОФД. |
| `totals.fiscal_errors_today` | integer | Ошибки фискализации за `date`. |
| `totals.offline_queue` | integer | Чеки в офлайн-очереди. |
| `totals.token_state` | string | `active`, `expiring`, `expired`. |
| `checks.token.expires_at` | ISO 8601 | Срок действия токена. |
| `parks[].today.fiscalized_count` | integer | Фискализировано по парку за `date`. |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | API доступен, токен активен, офлайн-очередь пуста. |
| `warning` | Есть ошибки фискализации, чеки в офлайн-очереди или токен скоро истекает. |
| `down` | API WebKassa недоступен или токен истёк, чеки не фискализируются. |
| `no_data` | За выбранный день чеков не было, но API работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "WEBKASSA_TOKEN_EXPIRED",
    "message": "WebKassa token is expired"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | WebKassa/ОФД временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Следить за сроком токена и размером офлайн-очереди.
- Не возвращать ПДн покупателей и содержимое чеков.
- Для каждого парка возвращать 7 дневных значений, даже если значение равно `0`.
