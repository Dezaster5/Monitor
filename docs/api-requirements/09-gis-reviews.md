# Отзывы 2ГИС (жалобы) - требования к API мониторинга

**Сервис:** Отзывы 2ГИС (`gis_reviews`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 15 минут

## Что нужно отдавать

Дашборд показывает по 8 паркам (филиалам):

- количество новых отзывов за выбранный день;
- количество жалоб/негатива (оценка 1-3);
- средний рейтинг филиала;
- количество необработанных жалоб (без ответа);
- время последнего отзыва;
- состояние интеграции с 2ГИС и парсера;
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
GET /api/v1/monitoring/gis-reviews?date=2026-06-12&days=7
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
  "service": "gis_reviews",
  "name": "Отзывы 2ГИС",
  "status": "warning",
  "updated_at": "2026-06-12T14:15:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "reviews_today": 18,
    "reviews_last_7_days": 96,
    "complaints_today": 3,
    "unanswered_complaints": 2,
    "average_rating": 4.6,
    "last_review_at": "2026-06-12T14:10:00+05:00",
    "parks_count": 8
  },
  "checks": {
    "gis_api": {
      "state": "ok",
      "last_success_at": "2026-06-12T14:14:40+05:00"
    },
    "parser": {
      "state": "ok",
      "last_run_at": "2026-06-12T14:10:00+05:00"
    }
  },
  "parks": [
    {
      "park_id": "almaty_water_world",
      "park_name": "Almaty Water World",
      "status": "warning",
      "today": {
        "reviews_count": 4,
        "complaints_count": 2,
        "unanswered_complaints": 2,
        "average_rating": 4.2,
        "last_review_at": "2026-06-12T13:50:00+05:00"
      },
      "last_7_days_total": 22
    }
  ],
  "days": [
    { "date": "2026-06-06", "reviews": 12, "complaints": 1, "average_rating": 4.7 },
    { "date": "2026-06-07", "reviews": 14, "complaints": 0, "average_rating": 4.7 },
    { "date": "2026-06-08", "reviews": 16, "complaints": 1, "average_rating": 4.6 },
    { "date": "2026-06-09", "reviews": 11, "complaints": 0, "average_rating": 4.8 },
    { "date": "2026-06-10", "reviews": 13, "complaints": 1, "average_rating": 4.6 },
    { "date": "2026-06-11", "reviews": 12, "complaints": 0, "average_rating": 4.7 },
    { "date": "2026-06-12", "reviews": 18, "complaints": 3, "average_rating": 4.6 }
  ],
  "issues": [
    {
      "level": "warning",
      "park_id": "almaty_water_world",
      "message": "2 новые жалобы без ответа",
      "created_at": "2026-06-12T13:55:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `gis_reviews`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.reviews_today` | integer | Новые отзывы за `date`. |
| `totals.reviews_last_7_days` | integer | Отзывы за 7 дней. |
| `totals.complaints_today` | integer | Жалобы/негатив (оценка 1-3) за `date`. |
| `totals.unanswered_complaints` | integer | Необработанные жалобы. |
| `totals.average_rating` | number/null | Средний рейтинг 0-5. |
| `checks.gis_api.state` | string | Состояние интеграции с 2ГИС. |
| `checks.parser.state` | string | Состояние парсера отзывов. |
| `parks[].today.reviews_count` | integer | Отзывы по филиалу за `date`. |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Интеграция с 2ГИС работает, новых необработанных жалоб нет. |
| `warning` | Есть необработанные жалобы, падение рейтинга или задержка парсера. |
| `down` | API 2ГИС или парсер недоступны, данные не обновляются. |
| `no_data` | За выбранный день новых отзывов нет, но интеграция работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "GIS_SOURCE_UNAVAILABLE",
    "message": "2GIS source is unavailable"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | Источник 2ГИС временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Не возвращать тексты отзывов с ПДн, имена и контакты авторов.
- Рейтинг и счётчики жалоб — по филиалам, ID и названия стабильны.
- Если новых отзывов нет, возвращать нули и `status: "no_data"`.
