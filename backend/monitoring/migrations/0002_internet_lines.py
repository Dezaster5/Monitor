import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("monitoring", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="InternetLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.SlugField(max_length=100, unique=True, verbose_name="Код линии")),
                ("location_code", models.SlugField(max_length=80, verbose_name="Код локации")),
                ("location_name", models.CharField(max_length=160, verbose_name="Парк / офис")),
                ("provider", models.CharField(max_length=160, verbose_name="Провайдер / канал")),
                ("host", models.GenericIPAddressField(unpack_ipv4=True, verbose_name="IP-адрес")),
                ("is_active", models.BooleanField(default=True, verbose_name="Активна")),
                ("sort_order", models.PositiveSmallIntegerField(default=100, verbose_name="Порядок")),
                ("ping_count", models.PositiveSmallIntegerField(default=3, verbose_name="Пакетов за проверку")),
                ("timeout_seconds", models.PositiveSmallIntegerField(default=2, verbose_name="Таймаут пакета, сек")),
                ("warning_latency_ms", models.PositiveSmallIntegerField(default=100, verbose_name="Warning при задержке, мс")),
                ("last_state", models.CharField(choices=[("online", "Online"), ("offline", "Offline"), ("unknown", "Не проверено")], default="unknown", max_length=20, verbose_name="Последнее состояние")),
                ("last_checked_at", models.DateTimeField(blank=True, null=True, verbose_name="Последняя проверка")),
                ("last_success_at", models.DateTimeField(blank=True, null=True, verbose_name="Последний успешный ping")),
                ("last_latency_ms", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Последняя задержка, мс")),
                ("last_packet_loss_percent", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, verbose_name="Последняя потеря пакетов, %")),
                ("consecutive_failures", models.PositiveIntegerField(default=0, verbose_name="Ошибок подряд")),
                ("last_error", models.TextField(blank=True, verbose_name="Последняя ошибка")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создана")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Обновлена")),
            ],
            options={
                "verbose_name": "Интернет-линия",
                "verbose_name_plural": "Интернет-линии",
                "ordering": ["sort_order", "location_name", "provider"],
            },
        ),
        migrations.CreateModel(
            name="InternetLineProbe",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("checked_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now, verbose_name="Время проверки")),
                ("is_online", models.BooleanField(verbose_name="Online")),
                ("latency_ms", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True, verbose_name="Средняя задержка, мс")),
                ("packet_loss_percent", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, verbose_name="Потеря пакетов, %")),
                ("error_message", models.TextField(blank=True, verbose_name="Ошибка")),
                ("line", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="probes", to="monitoring.internetline", verbose_name="Интернет-линия")),
            ],
            options={
                "verbose_name": "Проверка интернет-линии",
                "verbose_name_plural": "История интернет-линий",
                "ordering": ["-checked_at"],
            },
        ),
        migrations.AddIndex(
            model_name="internetline",
            index=models.Index(fields=["location_code", "is_active"], name="mon_line_loc_active_idx"),
        ),
        migrations.AddIndex(
            model_name="internetline",
            index=models.Index(fields=["last_state", "last_checked_at"], name="mon_line_state_check_idx"),
        ),
        migrations.AddIndex(
            model_name="internetlineprobe",
            index=models.Index(fields=["line", "-checked_at"], name="mon_probe_line_check_idx"),
        ),
        migrations.AddIndex(
            model_name="internetlineprobe",
            index=models.Index(fields=["is_online", "-checked_at"], name="mon_probe_online_check_idx"),
        ),
    ]
