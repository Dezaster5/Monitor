# Мобильное приложение Касса - требования к API мониторинга

**Сервис:** Мобильное приложение Касса (`mobile_kassa`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает:

- количество чеков, пробитых через мобильную кассу за выбранный день;
- сумму чеков и средний чек;
- успешную фискализацию и ошибки фискализации/печати;
- состояние смен (открыты/закрыты);
- состояние модуля фискализации, WebKassa API и платежей;
- динамику за последние 7 дней.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/mobile-app-kassa?date=2026-06-12&days=7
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
  "service": "mobile_kassa",
  "name": "Мобильное приложение Касса",
  "status": "working",
  "updated_at": "2026-06-12T14:26:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "checks_today": 156,
    "checks_last_7_days": 1080,
    "total_amount_today": 1404000,
    "average_check_today": 9000,
    "fiscalized_today": 155,
    "fiscal_errors_today": 1,
    "open_shifts": 6,
    "closed_shifts": 2,
    "errors_count": 1
  },
  "checks": {
    "fiscalization": {
      "state": "ok",
      "errors_count": 1,
      "last_error_at": "2026-06-12T11:40:00+05:00"
    },
    "webkassa_api": {
      "state": "ok",
      "last_success_at": "2026-06-12T14:25:30+05:00"
    },
    "payments": {
      "state": "ok",
      "last_success_at": "2026-06-12T14:25:50+05:00"
    }
  },
  "days": [
    { "date": "2026-06-06", "checks_count": 142, "total_amount": 1278000, "fiscal_errors": 0 },
    { "date": "2026-06-07", "checks_count": 150, "total_amount": 1350000, "fiscal_errors": 0 },
    { "date": "2026-06-08", "checks_count": 165, "total_amount": 1485000, "fiscal_errors": 0 },
    { "date": "2026-06-09", "checks_count": 148, "total_amount": 1332000, "fiscal_errors": 0 },
    { "date": "2026-06-10", "checks_count": 158, "total_amount": 1422000, "fiscal_errors": 0 },
    { "date": "2026-06-11", "checks_count": 161, "total_amount": 1449000, "fiscal_errors": 0 },
    { "date": "2026-06-12", "checks_count": 156, "total_amount": 1404000, "fiscal_errors": 1 }
  ],
  "issues": []
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `mobile_kassa`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.checks_today` | integer | Чеки через мобильную кассу за `date`. |
| `totals.checks_last_7_days` | integer | Чеки за 7 дней. |
| `totals.total_amount_today` | integer | Сумма чеков в тенге. |
| `totals.average_check_today` | integer | Средний чек в тенге. |
| `totals.fiscalized_today` | integer | Успешно фискализированные чеки. |
| `totals.fiscal_errors_today` | integer | Ошибки фискализации/печати. |
| `totals.open_shifts` | integer | Открытые смены касс. |
| `checks.fiscalization.state` | string | `ok`, `warning`, `down`. |
| `checks.webkassa_api.state` | string | Состояние интеграции с ОФД. |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Фискализация, WebKassa API и платежи работают штатно. |
| `warning` | Есть ошибки фискализации/печати, незакрытые смены или задержка ОФД. |
| `down` | Невозможно получить данные или касса не пробивает чеки. |
| `no_data` | За выбранный день чеков не было, но API работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "FISCALIZATION_UNAVAILABLE",
    "message": "Fiscalization module is unavailable"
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
- Суммы в тенге, целыми числами.
- Не возвращать персональные данные пользователей и кассиров.
- Если чеков не было, возвращать нули и `status: "no_data"`.
