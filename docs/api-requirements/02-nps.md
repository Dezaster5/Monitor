# NPS-рассылки - требования к API мониторинга

**Сервис:** NPS рассылки (`nps`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает:

- сколько NPS-сообщений отправлено за выбранный день;
- сколько доставлено и сколько людей ответило;
- среднюю оценку и итоговый NPS Score;
- ошибки отправки;
- состояние `BigData API`, очереди отправки и CRM webhooks;
- динамику за последние 7 дней.

Формула NPS:

```text
NPS = % промоутеров (9-10) - % критиков (0-6)
Нейтральные оценки: 7-8
```

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/nps?date=2026-06-12&days=7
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
  "service": "nps",
  "name": "NPS рассылки",
  "status": "working",
  "updated_at": "2026-06-12T14:28:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "sent_today": 180,
    "sent_last_7_days": 970,
    "delivered_today": 176,
    "responses_today": 42,
    "errors_count": 2,
    "average_score": 8.6,
    "nps_score": 64
  },
  "checks": {
    "bigdata_api": {
      "state": "ok",
      "latency_ms": 180,
      "last_success_at": "2026-06-12T14:27:40+05:00"
    },
    "send_queue": {
      "state": "warning",
      "retry_count": 2,
      "oldest_retry_at": "2026-06-12T14:05:00+05:00"
    },
    "crm_webhooks": {
      "state": "ok",
      "last_event_at": "2026-06-12T14:26:10+05:00"
    }
  },
  "days": [
    { "date": "2026-06-06", "sent": 120, "delivered": 118, "responses": 31, "nps_score": 58, "errors_count": 0 },
    { "date": "2026-06-07", "sent": 130, "delivered": 127, "responses": 34, "nps_score": 60, "errors_count": 1 },
    { "date": "2026-06-08", "sent": 145, "delivered": 142, "responses": 38, "nps_score": 62, "errors_count": 0 },
    { "date": "2026-06-09", "sent": 125, "delivered": 122, "responses": 29, "nps_score": 59, "errors_count": 0 },
    { "date": "2026-06-10", "sent": 150, "delivered": 147, "responses": 37, "nps_score": 63, "errors_count": 0 },
    { "date": "2026-06-11", "sent": 120, "delivered": 118, "responses": 30, "nps_score": 61, "errors_count": 0 },
    { "date": "2026-06-12", "sent": 180, "delivered": 176, "responses": 42, "nps_score": 64, "errors_count": 2 }
  ],
  "issues": [
    {
      "level": "warning",
      "message": "2 события BigData находятся в повторной обработке",
      "created_at": "2026-06-12T14:20:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `nps`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.sent_today` | integer | Отправлено за `date`. |
| `totals.sent_last_7_days` | integer | Отправлено за период. |
| `totals.delivered_today` | integer | Доставлено за `date`. |
| `totals.responses_today` | integer | Количество полученных оценок. |
| `totals.errors_count` | integer | Ошибки отправки или обработки за `date`. |
| `totals.average_score` | number/null | Средняя оценка 0-10. |
| `totals.nps_score` | integer/null | NPS от `-100` до `100`. |
| `checks.bigdata_api.state` | string | `ok`, `warning`, `down`. |
| `checks.send_queue.retry_count` | integer | Сколько событий в повторной обработке. |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Отправка, BigData API и webhooks работают штатно. |
| `warning` | Есть retry, задержка BigData API, частичные ошибки доставки. |
| `down` | Невозможно получить данные или отправка полностью остановлена. |
| `no_data` | За выбранный день рассылок не было. |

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
| `400` | Неверный формат даты или параметров. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | BigData API или связанный источник недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Не использовать поля с ФИО, должностями или владельцами сервиса.
- Не возвращать персональные данные клиентов: телефоны, имена, комментарии и т.п.
- Если отправок не было, возвращать нули и `status: "no_data"`.
