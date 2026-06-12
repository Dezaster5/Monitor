# КСО Парк - требования к API мониторинга

**Сервис:** КСО Парк (`kso_park`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает по 8 паркам:

- количество чеков/операций КСО за выбранный день;
- динамику по дням за последние 7 дней;
- успешные и ошибочные операции;
- состояние касс/терминалов КСО;
- ошибки фискализации, синхронизации и интеграции.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/kso-park?date=2026-06-12&days=7
Authorization: Bearer <api_token>
Accept: application/json
```

### JSON-представление параметров запроса

```json
{
  "date": "2026-06-12",
  "days": 7,
  "include_terminal_status": true
}
```

### Ответ `200 OK`

```json
{
  "service": "kso_park",
  "name": "КСО Парк",
  "status": "warning",
  "updated_at": "2026-06-12T14:20:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "checks_today": 320,
    "checks_last_7_days": 2140,
    "successful_today": 315,
    "errors_count": 5,
    "parks_count": 8
  },
  "parks": [
    {
      "park_id": "almaty_ice_world",
      "park_name": "Almaty Ice World",
      "status": "warning",
      "today": {
        "checks_count": 42,
        "successful_count": 40,
        "fiscal_errors": 1,
        "sync_errors": 1,
        "terminals_online": 5,
        "terminals_offline": 2,
        "last_check_at": "2026-06-12T14:18:00+05:00"
      },
      "last_7_days_total": 412,
      "days": [
        { "date": "2026-06-06", "checks_count": 61, "errors_count": 0 },
        { "date": "2026-06-07", "checks_count": 65, "errors_count": 0 },
        { "date": "2026-06-08", "checks_count": 62, "errors_count": 0 },
        { "date": "2026-06-09", "checks_count": 68, "errors_count": 0 },
        { "date": "2026-06-10", "checks_count": 44, "errors_count": 2 },
        { "date": "2026-06-11", "checks_count": 70, "errors_count": 0 },
        { "date": "2026-06-12", "checks_count": 42, "errors_count": 2 }
      ]
    }
  ],
  "issues": [
    {
      "level": "warning",
      "park_id": "almaty_ice_world",
      "message": "2 кассы на повторной синхронизации",
      "created_at": "2026-06-12T14:15:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `kso_park`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.checks_today` | integer | Все чеки за `date`. |
| `totals.checks_last_7_days` | integer | Все чеки за 7 дней. |
| `totals.successful_today` | integer | Успешные чеки за `date`. |
| `totals.errors_count` | integer | Ошибки за `date`. |
| `parks[].today.checks_count` | integer | Чеки по парку за `date`. |
| `parks[].today.fiscal_errors` | integer | Ошибки фискального ответа. |
| `parks[].today.sync_errors` | integer | Ошибки синхронизации. |
| `parks[].today.terminals_online` | integer | Работающие КСО/кассы. |
| `parks[].today.terminals_offline` | integer | Неработающие КСО/кассы. |
| `parks[].days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Все источники данных доступны, критичных ошибок нет. |
| `warning` | Есть ошибки синхронизации/фискализации или часть КСО offline. |
| `down` | Нет данных по сервису или интеграция полностью недоступна. |
| `no_data` | За выбранный день не было чеков, но API работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "KSO_SOURCE_UNAVAILABLE",
    "message": "KSO source is unavailable"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | Источник КСО временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Не добавлять персональные поля и ФИО.
- Для каждого парка возвращать 7 дневных значений, даже если значение равно `0`.
