# Big Data - требования к API мониторинга

**Сервис:** Big Data (`bigdata`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает:

- статус ETL/пайплайнов;
- задержку обновления данных (lag / свежесть данных);
- объём загруженных событий за выбранный день;
- ошибки загрузки;
- latency API;
- динамику за последние 7 дней.

> Big Data также является источником для сервиса NPS (`bigdata_api`).

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/bigdata?date=2026-06-12&days=7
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
  "service": "bigdata",
  "name": "Big Data",
  "status": "working",
  "updated_at": "2026-06-12T14:28:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "events_today": 42000,
    "events_last_7_days": 295000,
    "data_lag_seconds": 120,
    "load_errors_today": 1,
    "api_latency_ms": 180,
    "errors_count": 1
  },
  "checks": {
    "api": {
      "state": "ok",
      "latency_ms": 180,
      "last_success_at": "2026-06-12T14:27:50+05:00"
    },
    "etl_jobs": {
      "state": "ok",
      "jobs_total": 8,
      "jobs_ok": 8,
      "jobs_failed": 0
    },
    "freshness": {
      "state": "ok",
      "data_lag_seconds": 120,
      "last_loaded_at": "2026-06-12T14:26:00+05:00"
    }
  },
  "days": [
    { "date": "2026-06-06", "events": 38000, "load_errors": 0, "max_lag_seconds": 90 },
    { "date": "2026-06-07", "events": 41000, "load_errors": 0, "max_lag_seconds": 110 },
    { "date": "2026-06-08", "events": 44000, "load_errors": 1, "max_lag_seconds": 240 },
    { "date": "2026-06-09", "events": 39000, "load_errors": 0, "max_lag_seconds": 95 },
    { "date": "2026-06-10", "events": 45000, "load_errors": 0, "max_lag_seconds": 100 },
    { "date": "2026-06-11", "events": 46000, "load_errors": 0, "max_lag_seconds": 85 },
    { "date": "2026-06-12", "events": 42000, "load_errors": 1, "max_lag_seconds": 120 }
  ],
  "issues": []
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `bigdata`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.events_today` | integer | Загружено событий за `date`. |
| `totals.events_last_7_days` | integer | Загружено за 7 дней. |
| `totals.data_lag_seconds` | integer | Текущая задержка данных в секундах. |
| `totals.load_errors_today` | integer | Ошибки загрузки за `date`. |
| `totals.api_latency_ms` | integer | Время ответа API. |
| `checks.etl_jobs.jobs_failed` | integer | Упавшие ETL-задачи. |
| `checks.freshness.data_lag_seconds` | integer | Свежесть данных (lag). |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | API доступен, ETL отрабатывает, данные свежие. |
| `warning` | Растёт lag, есть упавшие ETL-задачи или ошибки загрузки. |
| `down` | API недоступен или пайплайны остановлены, данные не обновляются. |
| `no_data` | Запрос успешен, но за день нет загруженных событий. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "BIGDATA_TIMEOUT",
    "message": "BigData API did not respond within timeout"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | BigData API временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Следить за свежестью данных (data freshness) и состоянием ETL.
- Не возвращать сырые персональные данные из источников.
- Если событий не было, возвращать нули и `status: "no_data"`.
