# SMSC (SMS-шлюз) - требования к API мониторинга

**Сервис:** SMSC (`smsc`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает:

- количество отправленных и доставленных SMS за выбранный день;
- ошибки доставки;
- баланс счёта SMSC;
- состояние API SMSC и отчётов о доставке;
- динамику за последние 7 дней.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/smsc?date=2026-06-12&days=7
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
  "service": "smsc",
  "name": "SMSC",
  "status": "working",
  "updated_at": "2026-06-12T14:25:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "sent_today": 320,
    "sent_last_7_days": 2150,
    "delivered_today": 318,
    "delivery_errors_today": 2,
    "balance": 12400,
    "currency": "KZT",
    "errors_count": 2
  },
  "checks": {
    "smsc_api": {
      "state": "ok",
      "latency_ms": 210,
      "last_success_at": "2026-06-12T14:24:40+05:00"
    },
    "balance": {
      "state": "ok",
      "value": 12400,
      "low_threshold": 5000
    },
    "delivery_reports": {
      "state": "ok",
      "last_report_at": "2026-06-12T14:23:00+05:00"
    }
  },
  "days": [
    { "date": "2026-06-06", "sent": 290, "delivered": 288, "delivery_errors": 0 },
    { "date": "2026-06-07", "sent": 305, "delivered": 303, "delivery_errors": 1 },
    { "date": "2026-06-08", "sent": 330, "delivered": 329, "delivery_errors": 0 },
    { "date": "2026-06-09", "sent": 300, "delivered": 298, "delivery_errors": 0 },
    { "date": "2026-06-10", "sent": 315, "delivered": 313, "delivery_errors": 1 },
    { "date": "2026-06-11", "sent": 290, "delivered": 289, "delivery_errors": 0 },
    { "date": "2026-06-12", "sent": 320, "delivered": 318, "delivery_errors": 2 }
  ],
  "issues": []
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `smsc`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.sent_today` | integer | Отправлено SMS за `date`. |
| `totals.sent_last_7_days` | integer | Отправлено за 7 дней. |
| `totals.delivered_today` | integer | Доставлено за `date`. |
| `totals.delivery_errors_today` | integer | Ошибки доставки за `date`. |
| `totals.balance` | number | Баланс счёта. |
| `totals.currency` | string | Валюта баланса (`KZT`). |
| `checks.smsc_api.state` | string | `ok`, `warning`, `down`. |
| `checks.balance.state` | string | Состояние баланса (порог `low_threshold`). |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | API доступен, доставка идёт, баланс выше порога. |
| `warning` | Низкий баланс, рост ошибок доставки или задержка отчётов. |
| `down` | API SMSC недоступен или отправка остановлена. |
| `no_data` | За выбранный день рассылок не было, но API работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "SMSC_UNAVAILABLE",
    "message": "SMSC gateway is unavailable"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | SMSC временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Возвращать `warning`, если баланс ниже `low_threshold`.
- Не возвращать номера телефонов, тексты SMS и ПДн получателей.
- Если рассылок не было, возвращать нули и `status: "no_data"`.
