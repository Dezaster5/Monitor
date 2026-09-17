import django.db.models.deletion
from django.db import migrations, models


# Park code -> СКУД base URL, as provided when the integration was set up.
# Further servers are added in the admin (Серверы СКУД).
INITIAL_SERVERS = [
    ("almaty_rock_world", "http://128.107.102.154:8000"),
    ("almaty_ice_world", "http://87.255.198.245:8000"),
    ("shymkent_ice_world", "http://2.135.236.58:8000"),
    ("karaganda_rock_world", "http://185.217.188.151:8000"),
    ("astana_water_world", "http://195.189.70.133:8000"),
    ("almaty_magic_forest", "http://194.31.135.29:8000"),
    ("almaty_water_world", "http://46.8.25.195:8000"),
]


def add_initial_servers(apps, schema_editor):
    Park = apps.get_model("monitoring", "Park")
    AccessControlServer = apps.get_model("monitoring", "AccessControlServer")
    for park_code, base_url in INITIAL_SERVERS:
        park = Park.objects.filter(code=park_code).first()
        if park:
            AccessControlServer.objects.get_or_create(park=park, base_url=base_url)


class Migration(migrations.Migration):
    dependencies = [
        ("monitoring", "0006_tashkent_park_and_internet_lines"),
    ]

    operations = [
        migrations.CreateModel(
            name="AccessControlServer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "base_url",
                    models.URLField(
                        help_text=(
                            "Адрес сервера без пути, например http://87.255.198.245:8000. "
                            "Опрашиваются /health/ и /stats/passes/."
                        ),
                        max_length=300,
                        verbose_name="Адрес СКУД",
                    ),
                ),
                ("is_active", models.BooleanField(default=True, verbose_name="Активен")),
                ("timeout_seconds", models.PositiveSmallIntegerField(default=8, verbose_name="Таймаут, сек")),
                (
                    "last_state",
                    models.CharField(
                        choices=[("online", "Online"), ("offline", "Offline"), ("unknown", "Не проверено")],
                        default="unknown",
                        max_length=20,
                        verbose_name="Последнее состояние",
                    ),
                ),
                ("last_checked_at", models.DateTimeField(blank=True, null=True, verbose_name="Последняя проверка")),
                (
                    "last_success_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="Последний успешный ответ"),
                ),
                ("last_latency_ms", models.PositiveIntegerField(blank=True, null=True, verbose_name="Ответ /health/, мс")),
                ("last_error", models.CharField(blank=True, max_length=255, verbose_name="Причина ошибки")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создан")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Обновлен")),
                (
                    "park",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="access_control_servers",
                        to="monitoring.park",
                        verbose_name="Парк",
                    ),
                ),
            ],
            options={
                "verbose_name": "Сервер СКУД",
                "verbose_name_plural": "Серверы СКУД",
                "ordering": ["park__sort_order", "park__name"],
                "constraints": [
                    models.UniqueConstraint(fields=("park", "base_url"), name="mon_skud_park_url_unique"),
                ],
            },
        ),
        migrations.RunPython(add_initial_servers, migrations.RunPython.noop),
    ]
