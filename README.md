# AVATARIYA IT Monitoring Dashboard

Проект мониторинга IT-сервисов сети парков AVATARIYA.

Текущий этап: Django + React dashboard. Подключённые источники опрашиваются реальными poller-контейнерами, для остальных сервисов сохраняются mock-данные.

## Структура

```text
backend/   Django 5.2 + Django REST Framework, опрос источников и история
frontend/  React + Vite TV dashboard
docs/      требования к внешним API по сервисам
index.html автономный прототип экрана
```

Структура карточек и правила подключения источников описаны в [руководстве по разработке](docs/development.md).

## Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
export DJANGO_DEBUG=1  # без этого DEBUG выключен и обязателен DJANGO_SECRET_KEY
python -m pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate
python manage.py seed_monitoring_mock --reset
python manage.py createsuperuser
python manage.py runserver 0.0.0.0:8000
```

Основные endpoints:

```text
GET /api/v1/health/
GET /api/v1/auth/session/
POST /api/v1/auth/login/
POST /api/v1/auth/logout/
GET /api/v1/monitoring/dashboard/
GET /api/v1/monitoring/services/
GET /api/v1/monitoring/services/<service_id>/
GET /api/v1/monitoring/<service-endpoint>
```

Примеры сервисных endpoints:

```text
GET /api/v1/monitoring/restaurant-qr
GET /api/v1/monitoring/nps
GET /api/v1/monitoring/kso-park
GET /api/v1/monitoring/access-control
GET /api/v1/monitoring/bigdata
GET /api/v1/monitoring/avapass/
```

Дашборд и API мониторинга требуют сессию Django. Для учётной записи ТВ
достаточно обычного пользователя. IT Platform использует отдельное
[API чтения](docs/platform-read-api.md) с Bearer-токеном.

### Django Admin

Админка доступна по адресу:

```text
http://localhost:8000/admin/
```

Сейчас она используется как рабочая панель для настройки и диагностики:

- `Парки` - список парков и порядок вывода на TV;
- `Серверы СКУД` - привязка адресов к паркам, таймауты и причины ошибок;
- `Сервисы мониторинга` - название сервиса, endpoint, частота опроса, текущий статус, URL будущего источника и JSON-настройки интеграции;
- `История снимков` - состояние сервиса на конкретную дату/время, агрегаты за день/7 дней, исходный payload и payload для TV;
- `Метрики по паркам` - детализация по парку и дням для `Рестораны QR`, `КСО Парк`, `Контроль СКУД`;
- `Проверки компонентов` - детализация app-сервисов: API, очередь, доставка, задержки, SLA и т.д.;
- `Логи опросов` - история запросов к источникам с HTTP-статусом, временем ответа, request/response payload и текстом ошибки;
- `Инциденты` - открытые/закрытые проблемы с критичностью, привязкой к сервису/парку/снимку/логу и подробным `error_details`;
- `Правила статусов` - пороги, по которым позже можно автоматически считать `working / warning / down / no_data`.
- `Интернет-линии` - площадка, провайдер, IP-адрес, порядок вывода, частота и таймаут ping, порог задержки и последнее состояние;
- `История интернет-линий` - каждый результат ICMP-проверки с датой, задержкой, потерями пакетов и подробным текстом ошибки.

Для просмотра истории по датам в админке уже включены фильтры и календарная навигация (`date_hierarchy`) у снимков, логов и инцидентов.

## Docker

Для запуска всего проекта через Docker:

```bash
docker compose up --build
```

После запуска:

```text
Frontend: http://localhost:5173
Backend:  http://localhost:8000/api/v1/health/
Admin:    http://localhost:8000/admin/
Admin через frontend proxy: http://localhost:5173/admin/
```

В Docker frontend собирается как статический Vite build и отдается через Nginx. Запросы `/api/...` проксируются из frontend-контейнера в backend-контейнер, поэтому для TV-экрана не нужен отдельный внешний API URL.

На рабочем сервере хостовый Nginx принимает HTTPS для `monitor.avtch.io`.
Его конфигурация ограничивает вход до 10 запросов в минуту на IP и обращение к API до 5 запросов в секунду на IP с разрешёнными короткими всплесками. Django получает схему и адрес клиента через два прокси (`DJANGO_NUM_PROXIES=2`). Эти настройки задаются на сервере в конфигурации Nginx и Compose override.

Backend-контейнер при старте выполняет миграции и заполняет пустую базу mock-данными командой `seed_monitoring_mock --skip-if-services-exist`, чтобы dashboard и админка сразу были с демо-историей. При обычном рестарте контейнера админские правки не стираются.

Контейнер `internet-poller` раз в минуту проверяет активные интернет-линии. `external-services-poller` раз в 5 минут опрашивает AvaPass, Restaurant QR, KSO, СКУД, NPS, Bitrix24, BigData, Mobile App, мобильную кассу и SMSC KZ/UZ. Поллеры пишут историю в общую базу.

Static-файлы Django Admin отдаются backend-контейнером через WhiteNoise. При изменении static в backend нужно пересобрать контейнер или выполнить `collectstatic`.

Полезные команды:

```bash
docker compose down
docker compose logs -f backend
docker compose logs -f frontend
docker compose logs -f internet-poller
docker compose logs -f external-services-poller
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py seed_monitoring_mock --reset
docker compose exec backend python manage.py poll_internet_lines
docker compose exec external-services-poller python manage.py poll_external_services
```

### AvaPass API

`AvaPass` заменяет AvaTracker. Поллер проверяет `GET /django/api/health/` и получает агрегаты через `GET /django/api/v1/monitoring/stats/`. Для статистики укажите `AVAPASS_API_TOKEN` в корневом `.env` и пересоздайте поллер. Health-check доступен без токена.

```bash
docker compose up -d --no-deps --force-recreate external-services-poller
```

Карточка показывает регистрации за сегодня и вчера, активные паспорта, сотрудников на смене и количество записей, ожидающих синхронизации с BigData. Правила статусов описаны в [контракте AvaPass](docs/api-requirements/16-avapass.md).

### Внешние API

Секреты задаются в корневом `.env`; пример находится в `.env.example`. Токены и исходные ответы с персональными полями не сохраняются в monitoring DB.

- `Restaurant QR` использует Amplitude Dashboard REST API `events/segmentation`, событие `qr_code_scanned`, дневной интервал и группировку по `table_uuid`;
- `КСО Парк` считает заказы из `GET /api/v1/order/?source=kso` за период по паркам, где есть данные. Отдельный фильтр по статусу заказа не применяется.
- `NPS` получает из `GET /api/v1/nps_mailings/statistics/` дневные пары `пришло/ответили` по девяти паркам через `park_id`. NPS и Restaurant QR сменяются каждые 30 секунд.
- `СКУД` проверяет `/health/` и читает входы и выходы за семь дней из `/stats/passes/`. Адреса серверов настраиваются в админке.
- `Отзывы 2ГИС` читают воронку Bitrix24 `CATEGORY_ID=14`, учитывают только записи с ID организации карт и разделяют 2GIS и Яндекс;
- `Big Data` читает готовый endpoint из `BIGDATA_API`, считает заказы по дням и проверяет свежесть последней записи; исходные заказы и персональные поля не сохраняются;
- `Avatariya МП` объединяет аналитику достижений из `MOBILKA_API` с количеством заказов `source=mobile_app`. Суммы по Казахстану и Ташкенту учитываются раздельно в KZT и UZS.
- `Мобильная касса` проверяет публичный Payment API и агрегирует из BigData заказы `source=mobile_app` только для кассы `5000266`; параметр `cashregister` BigData не применяет, поэтому фильтрация выполняется по фактическому полю `cash_register` без сохранения сырых заказов;
- `SMSC.kz` проверяется через read-only запрос баланса, а Play Mobile UZ — только через `GET` к `/broker-api/send`; poller не формирует и не отправляет SMS;
- `Green API` и `SIP-телефония` отключены и больше не выводятся на TV.

Переменные для этих интеграций перечислены в `.env.example`. В логах и снимках сохраняются только агрегаты, HTTP-статусы и коды ошибок. Токены, пароли, номера телефонов, тексты SMS и полные ответы источников не сохраняются.

Bitrix24 webhook передается poller как `2GIS_API`. В monitoring DB сохраняются только агрегаты: оценка, стадия, источник и парк. Тексты отзывов, внешние ID отзывов и webhook не сохраняются. Негативом считаются оценки `1–3`, необработанными — сделки на стадии `C14:NEW`.

Poller автоматически связывает `table_uuid` с парком по Amplitude-свойствам `city` и `section_name`. JSON-карта нужна только для ручного переопределения:

```dotenv
AMPLITUDE_PARK_MAP={"table-uuid":"Almaty Rock World","another-table-uuid":"Almaty Ice World"}
```

Эту же карту можно указать без перезапуска контейнеров через `Admin -> Сервисы мониторинга -> Рестораны QR -> config`, добавив ключ `park_map`. Ручная карта имеет приоритет над автоматическим сопоставлением.

Если новый UUID не удалось определить, он попадает в строку `Не сопоставлено`, а сервис получает `warning`. Старое имя `AMPLITUDE_EXPORT_URL` временно поддерживается, но правильное имя для этой интеграции:

```dotenv
AMPLITUDE_DASHBOARD_URL=https://amplitude.com/api/2
```

## Интернет-линии

Начальная конфигурация включает 15 линий на восьми площадках. Исходный список находится в `backend/monitoring/internet_lines.py`.

На TV линии отображаются одной панелью, разбитой на площадки. Панель показывает число доступных линий, текущий процент, доступность за 24 часа, задержку и потери по каждой линии. Если одна резервная линия площадки недоступна, статус становится `warning`; если недоступны все линии площадки, статус становится `down`. Проблемная панель автоматически закрепляется умной ротацией.

Адреса и параметры ping можно менять в `Admin -> Интернет-линии`. Начальные записи создаются только при их отсутствии.

## Хранение истории

`history-pruner` каждый час чистит снимки, логи и проверки старше 14 дней и закрытые инциденты старше 90 дней. Последний снимок каждого сервиса сохраняется. Сроки задаются через `HISTORY_RETENTION_DAYS` и `INCIDENT_RETENTION_DAYS`.

Для работы опроса внешних API нужен доступ к DNS. На рабочем сервере `external-services-poller` использует резолверы Cloudflare и Quad9, заданные в серверном Compose override.

Выгрузка SMSC Казахстан описана в [инструкции по выгрузке](docs/smsc-kz-export.md). Результаты выгрузки исключены из Git.

## Frontend

```bash
cd frontend
npm install
npm run dev
```

По умолчанию frontend читает backend из:

```text
http://localhost:8000/api/v1
```

Если нужно изменить URL:

```bash
cp .env.example .env
# поменять VITE_API_BASE_URL
```

## Mock-данные

Mock-данные находятся в:

```text
backend/monitoring/mock_data.py
```

Эти данные используются для начального наполнения пустой базы. Подключённые поллеры записывают новые снимки по результатам проверки источников.

## TV-ротация

Frontend использует умную ротацию:

- таблицы парков листаются каждые 15 секунд, начиная с проблемных парков;
- QR и NPS сменяют друг друга каждые 30 секунд;
- проблемные app-сервисы закрепляются в нижнем ряду;
- здоровые app-сервисы ротируются в свободных слотах каждые 18 секунд.
