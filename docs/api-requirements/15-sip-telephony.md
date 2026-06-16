# SIP-телефония - требования к API мониторинга

**Сервис:** SIP-телефония (`sip_telephony`)
**Потребитель данных:** IT Monitoring Dashboard
**Частота опроса:** каждую 1 минуту

## Что нужно отдавать

Дашборд показывает:

- количество звонков за выбранный день (входящие/исходящие);
- пропущенные звонки;
- количество активных каналов;
- состояние регистрации SIP-аккаунтов и транка;
- качество связи (MOS / jitter);
- динамику за последние 7 дней.

## 1. Основной endpoint

### HTTP-запрос

```http
GET /api/v1/monitoring/sip-telephony?date=2026-06-12&days=7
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
  "service": "sip_telephony",
  "name": "SIP-телефония",
  "status": "working",
  "updated_at": "2026-06-12T14:29:00+05:00",
  "period": {
    "date": "2026-06-12",
    "date_from": "2026-06-06",
    "date_to": "2026-06-12",
    "days": 7
  },
  "totals": {
    "calls_today": 248,
    "calls_last_7_days": 1640,
    "inbound_today": 150,
    "outbound_today": 98,
    "missed_today": 12,
    "active_channels": 18,
    "channels_total": 30,
    "errors_count": 0
  },
  "checks": {
    "sip_registration": {
      "state": "ok",
      "registered_accounts": 24,
      "accounts_total": 24,
      "last_check_at": "2026-06-12T14:28:50+05:00"
    },
    "trunk": {
      "state": "ok",
      "last_seen_at": "2026-06-12T14:28:40+05:00"
    },
    "channels": {
      "state": "ok",
      "active": 18,
      "total": 30
    },
    "quality": {
      "state": "ok",
      "mos": 4.2,
      "jitter_ms": 12
    }
  },
  "days": [
    { "date": "2026-06-06", "calls": 220, "inbound": 134, "outbound": 86, "missed": 9 },
    { "date": "2026-06-07", "calls": 235, "inbound": 142, "outbound": 93, "missed": 10 },
    { "date": "2026-06-08", "calls": 260, "inbound": 158, "outbound": 102, "missed": 14 },
    { "date": "2026-06-09", "calls": 210, "inbound": 128, "outbound": 82, "missed": 8 },
    { "date": "2026-06-10", "calls": 245, "inbound": 149, "outbound": 96, "missed": 11 },
    { "date": "2026-06-11", "calls": 222, "inbound": 135, "outbound": 87, "missed": 9 },
    { "date": "2026-06-12", "calls": 248, "inbound": 150, "outbound": 98, "missed": 12 }
  ],
  "issues": []
}
```

## 2. Обязательные поля ответа

| Поле | Тип | Описание |
|---|---|---|
| `service` | string | Всегда `sip_telephony`. |
| `status` | string | `working`, `warning`, `down`, `no_data`. |
| `updated_at` | ISO 8601 | Время актуализации данных. |
| `totals.calls_today` | integer | Все звонки за `date`. |
| `totals.calls_last_7_days` | integer | Звонки за 7 дней. |
| `totals.inbound_today` | integer | Входящие за `date`. |
| `totals.outbound_today` | integer | Исходящие за `date`. |
| `totals.missed_today` | integer | Пропущенные за `date`. |
| `totals.active_channels` | integer | Активные каналы на момент опроса. |
| `checks.sip_registration.registered_accounts` | integer | Зарегистрированные SIP-аккаунты. |
| `checks.trunk.state` | string | Состояние транка: `ok`, `warning`, `down`. |
| `checks.quality.mos` | number/null | MOS (1.0-5.0). |
| `days[]` | array | Ровно 7 дневных точек. |

## 3. Правила статусов

| Статус | Когда возвращать |
|---|---|
| `working` | Транк и аккаунты зарегистрированы, качество в норме. |
| `warning` | Падение MOS/рост jitter, часть аккаунтов не зарегистрирована или всплеск пропущенных. |
| `down` | Транк не зарегистрирован или АТС недоступна, звонки не проходят. |
| `no_data` | За выбранный день звонков не было, но регистрация активна. |

## 4. Ошибки API

```json
{
  "error": {
    "code": "SIP_TRUNK_UNREGISTERED",
    "message": "SIP trunk is not registered"
  }
}
```

| HTTP | Когда |
|---:|---|
| `400` | Неверные параметры. |
| `401` | Нет или неверный токен. |
| `500` | Внутренняя ошибка. |
| `503` | АТС/источник временно недоступен. |

## 5. Технические требования

- Формат ответа: JSON UTF-8.
- Время ответа: до 5 секунд.
- Следить за регистрацией транка и аккаунтов, а также за качеством (MOS/jitter).
- Не возвращать номера абонентов, записи разговоров и ПДн.
- Если звонков не было, возвращать нули и `status: "no_data"`.
