# Green API (WhatsApp) - требования к API мониторинга

**Сервис:** Green API (`green_api`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает:

- количество отправленных и доставленных WhatsApp-сообщений за выбранный день;
- ошибки отправки;
- размер очереди на отправку;
- состояние инстанса (авторизован / не авторизован);
- состояние webhooks;
- динамику за последние 7 дней.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/green-api?date=2026-06-12&days=7
Authorization: Bearer <api_token>
Accept: application/json
```

### JSON-представление параметров запроса

```json
{
  "date": "2026-06-12",
  "days": 7,
  "include_checks": true
}
```

| Параметр | Тип | Обязательный | Описание |
|---|---:|---:|---|
| `date` | `YYYY-MM-DD` | нет | День, который считается "сегодня" в ответе. |
| `days` | integer | нет | Количество дней истории. Для ТВ-дашборда нужно `7`. |

### Ответ `200 OK`

```json
{
  "service": "green_api",
  "name": "Green API",
  "status": "working",
  "updated_at": "2026-06-12T14:27:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "sent_today": 540,
    "sent_last_7_days": 3800,
    "delivered_today": 536,
    "send_errors_today": 4,
    "queue_size": 12,
    "errors_count": 4
  },
  "checks": {
    "instance_state": {
      "state": "ok",
      "authorized": true,
      "last_check_at": "2026-06-12T14:26:50+05:00"
    },
    "send_queue": {
      "state": "warning",
      "queue_size": 12,
      "oldest_queued_at": "2026-06-12T14:18:00+05:00"
    },
    "webhooks": {
      "state": "ok",
      "last_event_at": "2026-06-12T14:26:30+05:00"
    }
  },
  "days": [
    { "date": "2026-06-06", "sent": 480, "delivered": 477, "send_errors": 1 },
    { "date": "2026-06-07", "sent": 520, "delivered": 516, "send_errors": 2 },
    { "date": "2026-06-08", "sent": 560, "delivered": 558, "send_errors": 0 },
    { "date": "2026-06-09", "sent": 500, "delivered": 496, "send_errors": 1 },
    { "date": "2026-06-10", "sent": 600, "delivered": 595, "send_errors": 3 },
    { "date": "2026-06-11", "sent": 600, "delivered": 597, "send_errors": 0 },
    { "date": "2026-06-12", "sent": 540, "delivered": 536, "send_errors": 4 }
  ],
  "issues": [
    {
      "level": "warning",
      "message": "12 сообщений в очереди отправки",
      "created_at": "2026-06-12T14:20:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `green_api`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.sent_today` | integer | Отправлено за `date`. |
| `totals.sent_last_7_days` | integer | Отправлено за 7 дней. |
| `totals.delivered_today` | integer | Доставлено за `date`. |
| `totals.send_errors_today` | integer | Ошибки отправки за `date`. |
| `totals.queue_size` | integer | Текущий размер очереди. |
| `checks.instance_state.authorized` | boolean | Авторизован ли инстанс. |
| `checks.send_queue.queue_size` | integer | Размер очереди отправки. |
| `checks.webhooks.state` | string | `ok`, `warning`, `down`. |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Инстанс авторизован, очередь в норме, webhooks работают. |
| `warning` | Растёт очередь, есть ошибки отправки или задержка webhooks. |
| `down` | Инстанс не авторизован или Green API недоступен. |
| `no_data` | За выбранный день рассылок не было, но инстанс активен. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "INSTANCE_NOT_AUTHORIZED",
    "message": "Green API instance is not authorized"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | Green API временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Следить за состоянием инстанса и квотой отправки.
- Не возвращать тексты сообщений, номера телефонов и ПДн получателей.
- Если рассылок не было, возвращать нули и `status: "no_data"`.
