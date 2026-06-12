# Мобильное приложение - требования к API мониторинга

**Сервис:** Мобильное приложение (`mobile_app`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает:

- количество чеков через мобильное приложение;
- сумму чеков и средний чек;
- успешные оплаты и ошибки оплаты;
- состояние API заказов, платежей и push-событий;
- динамику за последние 7 дней.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/mobile-app-checks?date=2026-06-12&days=7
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

### Ответ `200 OK`

```json
{
  "service": "mobile_app",
  "name": "Мобильное приложение",
  "status": "working",
  "updated_at": "2026-06-12T14:24:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "checks_today": 210,
    "checks_last_7_days": 1480,
    "total_amount_today": 1890000,
    "average_check_today": 9000,
    "successful_payments_today": 208,
    "payment_errors_today": 2,
    "unique_users_today": 164,
    "errors_count": 2
  },
  "checks": {
    "orders_api": {
      "state": "ok",
      "last_success_at": "2026-06-12T14:23:50+05:00"
    },
    "payments": {
      "state": "warning",
      "errors_count": 2,
      "last_error_at": "2026-06-12T13:58:00+05:00"
    },
    "push_events": {
      "state": "ok",
      "last_event_at": "2026-06-12T14:21:00+05:00"
    }
  },
  "days": [
    { "date": "2026-06-06", "checks_count": 195, "total_amount": 1755000, "payment_errors": 0 },
    { "date": "2026-06-07", "checks_count": 205, "total_amount": 1845000, "payment_errors": 0 },
    { "date": "2026-06-08", "checks_count": 222, "total_amount": 1998000, "payment_errors": 0 },
    { "date": "2026-06-09", "checks_count": 200, "total_amount": 1800000, "payment_errors": 0 },
    { "date": "2026-06-10", "checks_count": 215, "total_amount": 1935000, "payment_errors": 0 },
    { "date": "2026-06-11", "checks_count": 233, "total_amount": 2097000, "payment_errors": 0 },
    { "date": "2026-06-12", "checks_count": 210, "total_amount": 1890000, "payment_errors": 2 }
  ],
  "issues": [
    {
      "level": "warning",
      "message": "2 ошибки оплаты за сегодня",
      "created_at": "2026-06-12T14:00:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `mobile_app`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.checks_today` | integer | Чеки через приложение за `date`. |
| `totals.checks_last_7_days` | integer | Чеки за 7 дней. |
| `totals.total_amount_today` | integer | Сумма чеков в тенге. |
| `totals.average_check_today` | integer | Средний чек в тенге. |
| `totals.successful_payments_today` | integer | Успешные оплаты. |
| `totals.payment_errors_today` | integer | Ошибки оплаты. |
| `totals.unique_users_today` | integer/null | Уникальные пользователи, если доступно. |
| `checks.orders_api.state` | string | `ok`, `warning`, `down`. |
| `checks.payments.state` | string | Состояние платежей. |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | API заказов и платежи работают штатно. |
| `warning` | Есть ошибки оплаты, задержка заказов или push-событий. |
| `down` | Невозможно получить данные по приложению. |
| `no_data` | За выбранный день чеков нет, но API работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "PAYMENT_PROVIDER_UNAVAILABLE",
    "message": "Payment provider is unavailable"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | Источник данных временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Не возвращать персональные данные пользователей.
- Не добавлять персональные поля, ФИО, должности или владельцев сервиса.
