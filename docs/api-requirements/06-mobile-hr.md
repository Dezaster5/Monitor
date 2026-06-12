# Мобильное приложение HR - требования к API мониторинга

**Сервис:** Мобильное приложение HR (`hr_mobile_app`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждые 5 минут

## Что нужно отдавать

Дашборд показывает:

- количество регистраций за выбранный день;
- активных пользователей;
- ошибки входа и регистрации;
- состояние авторизации, регистрации и профилей;
- динамику за последние 7 дней.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/hr-mobile-app?date=2026-06-12&days=7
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
  "service": "hr_mobile_app",
  "name": "Мобильное приложение HR",
  "status": "warning",
  "updated_at": "2026-06-12T14:22:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "registrations_today": 35,
    "registrations_last_7_days": 210,
    "active_users_today": 180,
    "active_users_last_7_days": 740,
    "login_errors_today": 4,
    "registration_errors_today": 2,
    "errors_count": 6,
    "last_activity_at": "2026-06-12T14:22:00+05:00"
  },
  "checks": {
    "auth": {
      "state": "warning",
      "errors_count": 4,
      "last_error_at": "2026-06-12T14:10:00+05:00"
    },
    "registration": {
      "state": "warning",
      "errors_count": 2,
      "last_error_at": "2026-06-12T13:50:00+05:00"
    },
    "profiles": {
      "state": "ok",
      "last_success_at": "2026-06-12T14:21:40+05:00"
    }
  },
  "days": [
    { "date": "2026-06-06", "registrations": 28, "active_users": 150, "login_errors": 1, "registration_errors": 0 },
    { "date": "2026-06-07", "registrations": 32, "active_users": 162, "login_errors": 0, "registration_errors": 0 },
    { "date": "2026-06-08", "registrations": 30, "active_users": 168, "login_errors": 0, "registration_errors": 1 },
    { "date": "2026-06-09", "registrations": 25, "active_users": 155, "login_errors": 2, "registration_errors": 0 },
    { "date": "2026-06-10", "registrations": 38, "active_users": 174, "login_errors": 0, "registration_errors": 0 },
    { "date": "2026-06-11", "registrations": 22, "active_users": 171, "login_errors": 0, "registration_errors": 0 },
    { "date": "2026-06-12", "registrations": 35, "active_users": 180, "login_errors": 4, "registration_errors": 2 }
  ],
  "issues": [
    {
      "level": "warning",
      "message": "6 ошибок входа и регистрации за сегодня",
      "created_at": "2026-06-12T14:12:00+05:00"
    }
  ]
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `hr_mobile_app`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.registrations_today` | integer | Регистрации за `date`. |
| `totals.registrations_last_7_days` | integer | Регистрации за 7 дней. |
| `totals.active_users_today` | integer | Активные пользователи за день. |
| `totals.active_users_last_7_days` | integer | Активные пользователи за 7 дней. |
| `totals.login_errors_today` | integer | Ошибки входа. |
| `totals.registration_errors_today` | integer | Ошибки регистрации. |
| `totals.errors_count` | integer | Все ошибки сервиса за `date`. |
| `totals.last_activity_at` | ISO 8601/null | Последняя активность. |
| `checks.auth.state` | string | Состояние авторизации. |
| `checks.registration.state` | string | Состояние регистрации. |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Авторизация, регистрация и профили работают штатно. |
| `warning` | Есть ошибки входа/регистрации или задержка данных. |
| `down` | API HR-приложения недоступен. |
| `no_data` | За выбранный день нет активности, но API работает. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "HR_AUTH_CHECK_FAILED",
    "message": "Could not check HR auth status"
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
- Не возвращать ФИО сотрудников, телефоны, email и другие персональные данные.
- Не добавлять персональные поля, ФИО, должности или владельцев сервиса.
