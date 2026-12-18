# AvaTracker - требования к API мониторинга

Опрос отключён. Документ сохранён для истории. В дашборде сервис заменён на [AvaPass](16-avapass.md).

**Сервис:** AvaTracker (`avatracker`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает:

- количество отметок сотрудников за выбранный день;
- количество уникальных сотрудников;
- входы/выходы, опоздания и пропуски;
- ошибки FaceID и геолокации;
- состояние журнала смен;
- динамику за последние 7 дней.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/avatracker?date=2026-06-12&days=7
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
  "service": "avatracker",
  "name": "AvaTracker",
  "status": "working",
  "updated_at": "2026-06-12T14:30:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "marks_today": 180,
    "marks_last_7_days": 1260,
    "unique_employees_today": 92,
    "check_in_count": 95,
    "check_out_count": 85,
    "late_count": 12,
    "missed_count": 3,
    "errors_count": 3
  },
  "checks": {
    "face_id": {
      "state": "warning",
      "errors_count": 1,
      "last_error_at": "2026-06-12T13:55:00+05:00"
    },
    "geolocation": {
      "state": "warning",
      "errors_count": 2,
      "last_error_at": "2026-06-12T14:02:00+05:00"
    },
    "shift_log": {
      "state": "ok",
      "last_sync_at": "2026-06-12T14:29:20+05:00"
    }
  },
  "days": [
    { "date": "2026-06-06", "marks_count": 170, "late_count": 9, "missed_count": 1, "errors_count": 1 },
    { "date": "2026-06-07", "marks_count": 185, "late_count": 11, "missed_count": 0, "errors_count": 0 },
    { "date": "2026-06-08", "marks_count": 180, "late_count": 10, "missed_count": 1, "errors_count": 0 },
    { "date": "2026-06-09", "marks_count": 160, "late_count": 8, "missed_count": 1, "errors_count": 1 },
    { "date": "2026-06-10", "marks_count": 190, "late_count": 13, "missed_count": 0, "errors_count": 0 },
    { "date": "2026-06-11", "marks_count": 195, "late_count": 12, "missed_count": 0, "errors_count": 0 },
    { "date": "2026-06-12", "marks_count": 180, "late_count": 12, "missed_count": 3, "errors_count": 3 }
  ],
  "issues": [
    {
      "level": "warning",
      "message": "FaceID и геолокация дали 3 ошибки за день",
      "created_at": "2026-06-12T14:05:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `avatracker`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.marks_today` | integer | Количество отметок за `date`. |
| `totals.marks_last_7_days` | integer | Количество отметок за 7 дней. |
| `totals.unique_employees_today` | integer | Уникальные сотрудники за день. |
| `totals.check_in_count` | integer | Отметки входа. |
| `totals.check_out_count` | integer | Отметки выхода. |
| `totals.late_count` | integer | Опоздания. |
| `totals.missed_count` | integer | Пропуски/неполные смены. |
| `totals.errors_count` | integer | Все ошибки AvaTracker за `date`. |
| `checks.face_id.errors_count` | integer | Ошибки FaceID. |
| `checks.geolocation.errors_count` | integer | Ошибки геолокации. |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Синхронизация работает, ошибки единичные или отсутствуют. |
| `warning` | Есть ошибки FaceID/геолокации, задержка синхронизации или всплеск пропусков. |
| `down` | AvaTracker API недоступен или нет свежих данных. |
| `no_data` | За выбранный день нет отметок, но API работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "AVATRACKER_SYNC_FAILED",
    "message": "Could not sync AvaTracker marks"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | AvaTracker временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Не возвращать ФИО сотрудников, телефоны и персональные данные.
- Не добавлять персональные поля, ФИО, должности или владельцев сервиса.
