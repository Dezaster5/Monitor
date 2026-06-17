# AVATARIYA IT Monitoring Dashboard

Проект мониторинга IT-сервисов сети парков AVATARIYA.

Текущий этап: Django + React scaffold с mock-данными. Реальные внешние API пока не подключены.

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

Backend-контейнер при старте выполняет миграции и заполняет пустую базу mock-данными командой `seed_monitoring_mock --skip-if-services-exist`, чтобы dashboard и админка сразу были с демо-историей. При обычном рестарте контейнера админские правки не стираются. Когда появятся реальные интеграции, этот шаг нужно заменить на периодические poller-задачи.

Static-файлы Django Admin отдаются backend-контейнером через WhiteNoise. При изменении static в backend нужно пересобрать контейнер или выполнить `collectstatic`.

Полезные команды:

```bash
docker compose down
docker compose logs -f backend
docker compose logs -f frontend
docker compose exec backend python manage.py createsuperuser
docker compose exec backend python manage.py seed_monitoring_mock --reset
```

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
