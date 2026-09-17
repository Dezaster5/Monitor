from django.db import models
from django.utils import timezone


class Status(models.TextChoices):
    WORKING = "working", "Работает"
    WARNING = "warning", "Внимание"
    DOWN = "down", "Сбой"
    NO_DATA = "no_data", "Нет данных"


class ServiceType(models.TextChoices):
    PARK_TABLE = "park-table", "Таблица по паркам"
    APP = "app", "Сервис / интеграция"


class CheckState(models.TextChoices):
    OK = "ok", "OK"
    WARNING = "warning", "Внимание"
    DOWN = "down", "Сбой"
    NO_DATA = "no_data", "Нет данных"


class PollStatus(models.TextChoices):
    SUCCESS = "success", "Успешно"
    WARNING = "warning", "С предупреждением"
    ERROR = "error", "Ошибка"
    TIMEOUT = "timeout", "Таймаут"


class IncidentStatus(models.TextChoices):
    OPEN = "open", "Открыт"
    ACKNOWLEDGED = "acknowledged", "Принят в работу"
    RESOLVED = "resolved", "Закрыт"
    IGNORED = "ignored", "Игнорируется"


class Severity(models.TextChoices):
    INFO = "info", "Инфо"
    WARNING = "warning", "Внимание"
    DOWN = "down", "Сбой"


class InternetLineState(models.TextChoices):
    ONLINE = "online", "Online"
    OFFLINE = "offline", "Offline"
    UNKNOWN = "unknown", "Не проверено"


class Park(models.Model):
    code = models.SlugField("Код парка", max_length=80, unique=True)
    name = models.CharField("Название", max_length=160)
    city = models.CharField("Город", max_length=80, blank=True)
    is_active = models.BooleanField("Активен", default=True)
    sort_order = models.PositiveSmallIntegerField("Порядок", default=100)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлен", auto_now=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "Парк"
        verbose_name_plural = "Парки"

    def __str__(self) -> str:
        return self.name


class InternetLine(models.Model):
    code = models.SlugField("Код линии", max_length=100, unique=True)
    location_code = models.SlugField("Код локации", max_length=80)
    location_name = models.CharField("Парк / офис", max_length=160)
    provider = models.CharField("Провайдер / канал", max_length=160)
    host = models.GenericIPAddressField("IP-адрес", protocol="both", unpack_ipv4=True)
    is_active = models.BooleanField("Активна", default=True)
    sort_order = models.PositiveSmallIntegerField("Порядок", default=100)
    ping_count = models.PositiveSmallIntegerField("Пакетов за проверку", default=3)
    timeout_seconds = models.PositiveSmallIntegerField("Таймаут пакета, сек", default=2)
    warning_latency_ms = models.PositiveSmallIntegerField("Warning при задержке, мс", default=100)
    last_state = models.CharField(
        "Последнее состояние",
        max_length=20,
        choices=InternetLineState.choices,
        default=InternetLineState.UNKNOWN,
    )
    last_checked_at = models.DateTimeField("Последняя проверка", null=True, blank=True)
    last_success_at = models.DateTimeField("Последний успешный ping", null=True, blank=True)
    last_latency_ms = models.DecimalField(
        "Последняя задержка, мс",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
    )
    last_packet_loss_percent = models.DecimalField(
        "Последняя потеря пакетов, %",
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    consecutive_failures = models.PositiveIntegerField("Ошибок подряд", default=0)
    last_error = models.TextField("Последняя ошибка", blank=True)
    created_at = models.DateTimeField("Создана", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлена", auto_now=True)

    class Meta:
        ordering = ["sort_order", "location_name", "provider"]
        indexes = [
            models.Index(fields=["location_code", "is_active"], name="mon_line_loc_active_idx"),
            models.Index(fields=["last_state", "last_checked_at"], name="mon_line_state_check_idx"),
        ]
        verbose_name = "Интернет-линия"
        verbose_name_plural = "Интернет-линии"

    def __str__(self) -> str:
        return f"{self.location_name} · {self.provider} · {self.host}"


class InternetLineProbe(models.Model):
    line = models.ForeignKey(
        InternetLine,
        verbose_name="Интернет-линия",
        related_name="probes",
        on_delete=models.CASCADE,
    )
    checked_at = models.DateTimeField("Время проверки", default=timezone.now, db_index=True)
    is_online = models.BooleanField("Online")
    latency_ms = models.DecimalField(
        "Средняя задержка, мс",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
    )
    packet_loss_percent = models.DecimalField(
        "Потеря пакетов, %",
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    error_message = models.TextField("Ошибка", blank=True)

    class Meta:
        ordering = ["-checked_at"]
        indexes = [
            models.Index(fields=["line", "-checked_at"], name="mon_probe_line_check_idx"),
            models.Index(fields=["is_online", "-checked_at"], name="mon_probe_online_check_idx"),
        ]
        verbose_name = "Проверка интернет-линии"
        verbose_name_plural = "История интернет-линий"

    def __str__(self) -> str:
        state = "online" if self.is_online else "offline"
        return f"{self.line} · {self.checked_at:%Y-%m-%d %H:%M} · {state}"


class MonitoredService(models.Model):
    service_id = models.SlugField("ID сервиса", max_length=80, unique=True)
    name = models.CharField("Название", max_length=160)
    endpoint_slug = models.SlugField("Endpoint slug", max_length=120, unique=True)
    service_type = models.CharField("Тип", max_length=20, choices=ServiceType.choices)
    unit = models.CharField("Единица", max_length=80, blank=True)
    meta_label = models.CharField("Подпись вторичной метрики", max_length=80, blank=True)
    has_park_breakdown = models.BooleanField("Есть разрез по паркам", default=False)
    is_active = models.BooleanField("Активен", default=True)
    status = models.CharField("Текущий статус", max_length=20, choices=Status.choices, default=Status.NO_DATA)
    poll_interval_seconds = models.PositiveIntegerField("Частота опроса, сек", default=300)
    source_url = models.URLField("URL источника", blank=True)
    timeout_seconds = models.PositiveSmallIntegerField("Таймаут, сек", default=5)
    last_success_at = models.DateTimeField("Последний успешный опрос", null=True, blank=True)
    last_poll_at = models.DateTimeField("Последний опрос", null=True, blank=True)
    last_error_at = models.DateTimeField("Последняя ошибка", null=True, blank=True)
    config = models.JSONField("Настройки интеграции", default=dict, blank=True)
    thresholds = models.JSONField("Пороги статусов", default=dict, blank=True)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлен", auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Сервис мониторинга"
        verbose_name_plural = "Сервисы мониторинга"

    def __str__(self) -> str:
        return self.name


class ServiceSnapshot(models.Model):
    service = models.ForeignKey(
        MonitoredService,
        verbose_name="Сервис",
        related_name="snapshots",
        on_delete=models.CASCADE,
    )
    business_date = models.DateField("Дата данных")
    snapshot_at = models.DateTimeField("Время снимка", default=timezone.now, db_index=True)
    status = models.CharField("Статус", max_length=20, choices=Status.choices)
    today_value = models.JSONField("Значение за день", default=dict, blank=True)
    week_value = models.JSONField("Значение за 7 дней", default=dict, blank=True)
    errors_count = models.PositiveIntegerField("Ошибок", default=0)
    parks_count = models.PositiveIntegerField("Парков", default=0)
    display_payload = models.JSONField("Payload для TV", default=dict, blank=True)
    raw_payload = models.JSONField("Сырой payload источника", default=dict, blank=True)
    created_at = models.DateTimeField("Создан", auto_now_add=True)

    class Meta:
        ordering = ["-snapshot_at"]
        indexes = [
            models.Index(fields=["service", "-snapshot_at"], name="monitoring__service_065372_idx"),
            models.Index(fields=["business_date", "status"], name="monitoring__busines_7e6b9c_idx"),
        ]
        verbose_name = "Исторический снимок"
        verbose_name_plural = "История снимков"

    def __str__(self) -> str:
        return f"{self.service.name} · {self.business_date} · {self.get_status_display()}"


class ParkMetric(models.Model):
    snapshot = models.ForeignKey(
        ServiceSnapshot,
        verbose_name="Снимок",
        related_name="park_metrics",
        on_delete=models.CASCADE,
    )
    park = models.ForeignKey(Park, verbose_name="Парк", related_name="metrics", on_delete=models.PROTECT)
    status = models.CharField("Статус", max_length=20, choices=Status.choices, default=Status.WORKING)
    today_value = models.JSONField("Значение за день", default=dict, blank=True)
    values_7_days = models.JSONField("Значения за 7 дней", default=list, blank=True)
    errors_count = models.PositiveIntegerField("Ошибок", default=0)
    last_event_at = models.DateTimeField("Последнее событие", null=True, blank=True)
    details = models.JSONField("Детали", default=dict, blank=True)

    class Meta:
        ordering = ["park__sort_order", "park__name"]
        unique_together = [["snapshot", "park"]]
        verbose_name = "Метрика по парку"
        verbose_name_plural = "Метрики по паркам"

    def __str__(self) -> str:
        return f"{self.snapshot.service.name} · {self.park.name}"


class ComponentCheck(models.Model):
    snapshot = models.ForeignKey(
        ServiceSnapshot,
        verbose_name="Снимок",
        related_name="component_checks",
        on_delete=models.CASCADE,
    )
    key = models.SlugField("Ключ", max_length=80)
    label = models.CharField("Название проверки", max_length=160)
    state = models.CharField("Состояние", max_length=20, choices=CheckState.choices)
    value = models.CharField("Значение", max_length=160, blank=True)
    details = models.JSONField("Детали", default=dict, blank=True)

    class Meta:
        ordering = ["label"]
        unique_together = [["snapshot", "key"]]
        verbose_name = "Проверка компонента"
        verbose_name_plural = "Проверки компонентов"

    def __str__(self) -> str:
        return f"{self.label}: {self.get_state_display()}"


class ServicePollLog(models.Model):
    service = models.ForeignKey(
        MonitoredService,
        verbose_name="Сервис",
        related_name="poll_logs",
        on_delete=models.CASCADE,
    )
    started_at = models.DateTimeField("Начало опроса", default=timezone.now, db_index=True)
    finished_at = models.DateTimeField("Конец опроса", null=True, blank=True)
    duration_ms = models.PositiveIntegerField("Длительность, мс", null=True, blank=True)
    status = models.CharField("Статус опроса", max_length=20, choices=PollStatus.choices)
    triggered_by = models.CharField("Источник запуска", max_length=40, default="scheduled")
    endpoint_url = models.CharField("URL / endpoint", max_length=500, blank=True)
    http_status = models.PositiveSmallIntegerField("HTTP статус", null=True, blank=True)
    request_payload = models.JSONField("Запрос", default=dict, blank=True)
    response_payload = models.JSONField("Ответ", default=dict, blank=True)
    error_code = models.CharField("Код ошибки", max_length=120, blank=True)
    error_message = models.TextField("Сообщение ошибки", blank=True)
    error_details = models.JSONField("Подробности ошибки", default=dict, blank=True)
    traceback = models.TextField("Traceback", blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [
            models.Index(fields=["service", "-started_at"], name="monitoring__service_7fa6b3_idx"),
            models.Index(fields=["status", "-started_at"], name="monitoring__status_d9bb7d_idx"),
        ]
        verbose_name = "Лог опроса"
        verbose_name_plural = "Логи опросов"

    def __str__(self) -> str:
        return f"{self.service.name} · {self.started_at:%Y-%m-%d %H:%M} · {self.get_status_display()}"


class ServiceIncident(models.Model):
    service = models.ForeignKey(
        MonitoredService,
        verbose_name="Сервис",
        related_name="incidents",
        on_delete=models.CASCADE,
    )
    park = models.ForeignKey(
        Park,
        verbose_name="Парк",
        related_name="incidents",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
    )
    snapshot = models.ForeignKey(
        ServiceSnapshot,
        verbose_name="Снимок",
        related_name="incidents",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    poll_log = models.ForeignKey(
        ServicePollLog,
        verbose_name="Лог опроса",
        related_name="incidents",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    severity = models.CharField("Критичность", max_length=20, choices=Severity.choices)
    status = models.CharField("Состояние", max_length=20, choices=IncidentStatus.choices, default=IncidentStatus.OPEN)
    title = models.CharField("Заголовок", max_length=220)
    message = models.TextField("Описание")
    error_code = models.CharField("Код ошибки", max_length=120, blank=True)
    error_details = models.JSONField("Подробная информация об ошибке", default=dict, blank=True)
    first_seen_at = models.DateTimeField("Первое обнаружение", default=timezone.now, db_index=True)
    last_seen_at = models.DateTimeField("Последнее обнаружение", default=timezone.now)
    resolved_at = models.DateTimeField("Закрыт", null=True, blank=True)
    comment = models.TextField("Комментарий", blank=True)

    class Meta:
        ordering = ["-last_seen_at"]
        indexes = [
            models.Index(fields=["service", "status", "-last_seen_at"], name="monitoring__service_23d66d_idx"),
            models.Index(fields=["severity", "status"], name="monitoring__severit_831bc3_idx"),
        ]
        verbose_name = "Инцидент"
        verbose_name_plural = "Инциденты"

    def __str__(self) -> str:
        return f"{self.service.name} · {self.title}"


class StatusRule(models.Model):
    service = models.ForeignKey(
        MonitoredService,
        verbose_name="Сервис",
        related_name="status_rules",
        on_delete=models.CASCADE,
    )
    name = models.CharField("Название правила", max_length=160)
    metric_key = models.CharField("Ключ метрики", max_length=120)
    operator = models.CharField("Оператор", max_length=20, default="gte")
    warning_value = models.FloatField("Порог warning", null=True, blank=True)
    down_value = models.FloatField("Порог down", null=True, blank=True)
    is_active = models.BooleanField("Активно", default=True)
    description = models.TextField("Описание", blank=True)

    class Meta:
        ordering = ["service__name", "name"]
        verbose_name = "Правило статуса"
        verbose_name_plural = "Правила статусов"

    def __str__(self) -> str:
        return f"{self.service.name} · {self.name}"


class AccessControlServer(models.Model):
    park = models.ForeignKey(
        Park,
        verbose_name="Парк",
        related_name="access_control_servers",
        on_delete=models.PROTECT,
    )
    base_url = models.URLField(
        "Адрес СКУД",
        max_length=300,
        help_text=(
            "Адрес сервера без пути, например http://87.255.198.245:8000. "
            "Опрашиваются /health/ и /stats/passes/."
        ),
    )
    is_active = models.BooleanField("Активен", default=True)
    timeout_seconds = models.PositiveSmallIntegerField("Таймаут, сек", default=8)
    last_state = models.CharField(
        "Последнее состояние",
        max_length=20,
        choices=InternetLineState.choices,
        default=InternetLineState.UNKNOWN,
    )
    last_checked_at = models.DateTimeField("Последняя проверка", null=True, blank=True)
    last_success_at = models.DateTimeField("Последний успешный ответ", null=True, blank=True)
    last_latency_ms = models.PositiveIntegerField("Ответ /health/, мс", null=True, blank=True)
    last_error = models.CharField("Причина ошибки", max_length=255, blank=True)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлен", auto_now=True)

    class Meta:
        ordering = ["park__sort_order", "park__name"]
        constraints = [
            models.UniqueConstraint(fields=["park", "base_url"], name="mon_skud_park_url_unique"),
        ]
        verbose_name = "Сервер СКУД"
        verbose_name_plural = "Серверы СКУД"

    def __str__(self) -> str:
        return f"{self.park.name} · {self.base_url}"

    def save(self, *args, **kwargs):
        # Accept a pasted endpoint URL too: the poller appends the paths itself.
        url = self.base_url.strip().rstrip("/")
        for suffix in ("/health", "/stats/passes"):
            if url.endswith(suffix):
                url = url[: -len(suffix)]
        self.base_url = url
        super().save(*args, **kwargs)
