# AVATARIYA IT Monitoring Dashboard

Проект мониторинга IT-сервисов сети парков AVATARIYA.

Текущий этап: Django + React dashboard. Подключённые источники опрашиваются реальными poller-контейнерами, для остальных сервисов сохраняются mock-данные.

## Структура

```text
backend/   Django 5.2 + Django REST Framework, mock API
frontend/  React + Vite TV dashboard
docs/      требования к внешним API по сервисам
index.html текущий статический прототип экрана
```

## Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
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
```

### Django Admin

Админка доступна по адресу:

```text
http://localhost:8000/admin/
```

Сейчас она используется как рабочая панель для настройки и диагностики:

- `Парки` - список 8 парков и порядок вывода на TV;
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

Backend-контейнер при старте выполняет миграции и заполняет пустую базу mock-данными командой `seed_monitoring_mock --skip-if-services-exist`, чтобы dashboard и админка сразу были с демо-историей. При обычном рестарте контейнера админские правки не стираются.

Отдельный контейнер `internet-poller` раз в минуту проверяет активные интернет-линии. `avatracker-poller` и `external-services-poller` раз в 5 минут получают реальные агрегаты AvaTracker, Restaurant QR, KSO, NPS, Bitrix24, BigData, Mobile App и SMSC KZ/UZ. Все poller-контейнеры пишут историю в общую базу, не меняя контракт React dashboard.

Static-файлы Django Admin отдаются backend-контейнером через WhiteNoise. При изменении static в backend нужно пересобрать контейнер или выполнить `collectstatic`.

Полезные команды:

```bash
docker compose down
docker compose logs -f backend
docker compose logs -f frontend
docker compose logs -f internet-poller
docker compose logs -f avatracker-poller
docker compose logs -f external-services-poller
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py seed_monitoring_mock --reset
docker compose exec backend python manage.py poll_internet_lines
docker compose exec backend python manage.py poll_external_services
```

### AvaTracker API

`AvaTracker` опрашивается отдельным контейнером раз в 5 минут через `GET /api/v1/employee-identification/organization-period/` за последние 7 дней. В dashboard и историю мониторинга попадают только агрегаты: количество отметок, входов/выходов, активных сотрудников, площадок и свежесть последней отметки. ФИО, ИИН, телефоны и полный ответ API не сохраняются.

Токен не хранится в репозитории или Django Admin. Перед запуском Docker задайте его только в окружении:

```bash
export AVATRACKER_API_TOKEN='your-token'
docker compose up --build
```

Для разового опроса:

```bash
docker compose exec -e AVATRACKER_API_TOKEN="$AVATRACKER_API_TOKEN" backend python manage.py poll_avatracker
```

### Внешние API

Секреты задаются в корневом `.env`; пример находится в `.env.example`. Токены и исходные ответы с персональными полями не сохраняются в monitoring DB.

- `Restaurant QR` использует Amplitude Dashboard REST API `events/segmentation`, событие `qr_code_scanned`, дневной интервал и группировку по `table_uuid`;
- `KSO Парк` читает последние страницы `GET /api/v1/order/?source=kso`: `status=2` считается пробитым чеком, `status=1` - оплатой без фискального чека;
- `NPS` получает из `GET /api/v1/nps_mailings/statistics/` дневные пары `пришло/ответили` по восьми паркам через фильтр `park_id`; NPS и Restaurant QR занимают один слот и сменяются каждые 30 секунд;
- `Отзывы 2ГИС` читают воронку Bitrix24 `CATEGORY_ID=14`, учитывают только записи с ID организации карт и разделяют 2GIS и Яндекс;
- `Big Data` читает готовый endpoint из `BIGDATA_API`, считает заказы по дням и проверяет свежесть последней записи; исходные заказы и персональные поля не сохраняются;
- `Avatariya МП` объединяет аналитику достижений из `MOBILKA_API` с заказами `source=mobile_app`; `status=2` считается успешной фискализацией, `status=1` — оплатой без фискального чека;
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

Начальная конфигурация включает семь линий в четырех площадках:

| Площадка | Провайдер | IP |
|---|---|---|
| Water world Almaty | MEGATEL-NET | `46.8.25.195` |
| Winter world Almaty | BAZIS-TELECOM | `89.107.99.103` |
| Winter world Almaty | NLS | `87.255.198.245` |
| Water world Astana | Канал 1 | `195.189.70.133` |
| Water world Astana | Канал 2 | `45.8.119.9` |
| Magic forest Almaty | KazNetCom | `194.31.135.29` |
| Magic forest Almaty | NLS | `79.143.23.229` |

На TV линии отображаются одной панелью, разбитой на площадки. Панель показывает число доступных линий, текущий процент, доступность за 24 часа, задержку и потери по каждой линии. Если одна резервная линия площадки недоступна, статус становится `warning`; если недоступны все линии площадки, статус становится `down`. Проблемная панель автоматически закрепляется умной ротацией.

Адреса и параметры ping можно менять в `Admin -> Интернет-линии`. Начальные записи создаются только при их отсутствии, поэтому ручные изменения не перезаписываются после перезапуска. История хранится 30 дней; срок меняется в `thresholds.retention_days` сервиса `internet_lines`.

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

Когда появятся реальные API, лучше заменить mock-слой на сервисы-интеграции, сохранив внешний контракт `/api/v1/monitoring/dashboard/` для React.

## TV-ротация

Frontend использует умную ротацию:

- проблемные парки внутри табличных сервисов закрепляются на экране;
- здоровые парки листаются в оставшихся слотах каждые 30 секунд;
- проблемные app-сервисы закрепляются в нижнем ряду;
- здоровые app-сервисы ротируются в свободных слотах каждые 18 секунд.
