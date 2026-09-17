from django.contrib import admin
from django.utils import timezone

from .models import (
    AccessControlServer,
    ComponentCheck,
    IncidentStatus,
    InternetLine,
    InternetLineProbe,
    MonitoredService,
    Park,
    ParkMetric,
    ServiceIncident,
    ServicePollLog,
    ServiceSnapshot,
    StatusRule,
)


admin.site.site_header = "AVATARIYA IT Monitoring"
admin.site.site_title = "IT Monitoring"
admin.site.index_title = "Панель мониторинга"


class ParkMetricInline(admin.TabularInline):
    model = ParkMetric
    extra = 0
    fields = ("park", "status", "today_value", "values_7_days", "errors_count", "last_event_at")
    readonly_fields = ("park", "status", "today_value", "values_7_days", "errors_count", "last_event_at")
    can_delete = False
    show_change_link = True


class ComponentCheckInline(admin.TabularInline):
    model = ComponentCheck
    extra = 0
    fields = ("label", "state", "value", "details")
    readonly_fields = ("label", "state", "value", "details")
    can_delete = False
    show_change_link = True


class StatusRuleInline(admin.TabularInline):
    model = StatusRule
    extra = 0
    fields = ("name", "metric_key", "operator", "warning_value", "down_value", "is_active")


@admin.register(Park)
class ParkAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "city", "is_active", "sort_order")
    list_filter = ("is_active", "city")
    search_fields = ("name", "code", "city")
    ordering = ("sort_order", "name")


@admin.register(InternetLine)
class InternetLineAdmin(admin.ModelAdmin):
    list_display = (
        "location_name",
        "provider",
        "host",
        "last_state",
        "last_latency_ms",
        "last_packet_loss_percent",
        "last_checked_at",
        "is_active",
    )
    list_filter = ("last_state", "is_active", "location_name")
    search_fields = ("location_name", "provider", "host", "code")
    list_editable = ("is_active",)
    ordering = ("sort_order", "location_name", "provider")
    readonly_fields = (
        "last_state",
        "last_checked_at",
        "last_success_at",
        "last_latency_ms",
        "last_packet_loss_percent",
        "consecutive_failures",
        "last_error",
        "created_at",
        "updated_at",
    )
    fieldsets = (
        ("Канал", {
            "fields": (
                "code",
                "location_code",
                "location_name",
                "provider",
                "host",
                "is_active",
                "sort_order",
            )
        }),
        ("Проверка", {
            "fields": ("ping_count", "timeout_seconds", "warning_latency_ms")
        }),
        ("Последний результат", {
            "fields": (
                "last_state",
                "last_checked_at",
                "last_success_at",
                "last_latency_ms",
                "last_packet_loss_percent",
                "consecutive_failures",
                "last_error",
            )
        }),
        ("Служебное", {
            "fields": ("created_at", "updated_at")
        }),
    )


@admin.register(InternetLineProbe)
class InternetLineProbeAdmin(admin.ModelAdmin):
    list_display = ("line", "checked_at", "is_online", "latency_ms", "packet_loss_percent")
    list_filter = ("is_online", "line__location_name", "line__provider")
    search_fields = ("line__location_name", "line__provider", "line__host", "error_message")
    date_hierarchy = "checked_at"
    readonly_fields = ("line", "checked_at", "is_online", "latency_ms", "packet_loss_percent", "error_message")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AccessControlServer)
class AccessControlServerAdmin(admin.ModelAdmin):
    list_display = (
        "park",
        "base_url",
        "last_state",
        "last_error",
        "last_latency_ms",
        "last_checked_at",
        "is_active",
    )
    list_filter = ("last_state", "is_active", "park")
    search_fields = ("park__name", "base_url", "last_error")
    list_editable = ("is_active",)
    list_select_related = ("park",)
    readonly_fields = (
        "last_state",
        "last_error",
        "last_latency_ms",
        "last_checked_at",
        "last_success_at",
        "created_at",
        "updated_at",
    )
    fieldsets = (
        ("Сервер", {
            "fields": ("park", "base_url", "is_active", "timeout_seconds"),
            "description": (
                "Опрос раз в 5 минут: /health/, затем /stats/passes/ за 7 дней. "
                "Новый сервер появится в карточке «Контроль СКУД» после ближайшего опроса."
            ),
        }),
        ("Последняя проверка", {
            "fields": ("last_state", "last_error", "last_latency_ms", "last_checked_at", "last_success_at")
        }),
        ("Служебное", {
            "fields": ("created_at", "updated_at")
        }),
    )


@admin.register(MonitoredService)
class MonitoredServiceAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "service_id",
        "endpoint_slug",
        "service_type",
        "status",
        "is_active",
        "poll_interval_seconds",
        "last_success_at",
        "last_error_at",
    )
    list_filter = ("status", "service_type", "is_active", "has_park_breakdown")
    search_fields = ("name", "service_id", "endpoint_slug", "source_url")
    readonly_fields = ("created_at", "updated_at", "last_success_at", "last_poll_at", "last_error_at")
    inlines = [StatusRuleInline]
    fieldsets = (
        ("Основное", {
            "fields": (
                "name",
                "service_id",
                "endpoint_slug",
                "service_type",
                "unit",
                "meta_label",
                "has_park_breakdown",
                "is_active",
                "status",
            )
        }),
        ("Опрос источника", {
            "fields": ("source_url", "poll_interval_seconds", "timeout_seconds", "config", "thresholds")
        }),
        ("Служебное", {
            "fields": ("last_success_at", "last_poll_at", "last_error_at", "created_at", "updated_at")
        }),
    )


@admin.register(ServiceSnapshot)
class ServiceSnapshotAdmin(admin.ModelAdmin):
    list_display = ("service", "business_date", "snapshot_at", "status", "errors_count", "parks_count")
    list_filter = ("status", "business_date", "service")
    search_fields = ("service__name", "service__service_id")
    date_hierarchy = "snapshot_at"
    readonly_fields = ("created_at",)
    inlines = [ParkMetricInline, ComponentCheckInline]
    fieldsets = (
        ("Снимок", {
            "fields": ("service", "business_date", "snapshot_at", "status", "errors_count", "parks_count")
        }),
        ("Агрегаты", {
            "fields": ("today_value", "week_value")
        }),
        ("Payload", {
            "classes": ("collapse",),
            "fields": ("display_payload", "raw_payload"),
        }),
        ("Служебное", {
            "fields": ("created_at",)
        }),
    )


@admin.register(ParkMetric)
class ParkMetricAdmin(admin.ModelAdmin):
    list_display = ("snapshot", "park", "status", "errors_count", "last_event_at")
    list_filter = ("status", "park", "snapshot__business_date", "snapshot__service")
    search_fields = ("park__name", "snapshot__service__name")
    date_hierarchy = "snapshot__snapshot_at"


@admin.register(ComponentCheck)
class ComponentCheckAdmin(admin.ModelAdmin):
    list_display = ("snapshot", "label", "state", "value")
    list_filter = ("state", "snapshot__business_date", "snapshot__service")
    search_fields = ("label", "key", "snapshot__service__name", "value")
    date_hierarchy = "snapshot__snapshot_at"


@admin.register(ServicePollLog)
class ServicePollLogAdmin(admin.ModelAdmin):
    list_display = ("service", "started_at", "status", "http_status", "duration_ms", "error_code")
    list_filter = ("status", "service", "http_status", "triggered_by")
    search_fields = ("service__name", "endpoint_url", "error_code", "error_message")
    date_hierarchy = "started_at"
    readonly_fields = ("started_at",)
    fieldsets = (
        ("Опрос", {
            "fields": (
                "service",
                "status",
                "triggered_by",
                "endpoint_url",
                "started_at",
                "finished_at",
                "duration_ms",
                "http_status",
            )
        }),
        ("Запрос / ответ", {
            "classes": ("collapse",),
            "fields": ("request_payload", "response_payload"),
        }),
        ("Ошибка", {
            "fields": ("error_code", "error_message", "error_details", "traceback"),
        }),
    )


@admin.action(description="Пометить выбранные инциденты закрытыми")
def mark_incidents_resolved(modeladmin, request, queryset):
    queryset.update(status=IncidentStatus.RESOLVED, resolved_at=timezone.now())


@admin.action(description="Принять выбранные инциденты в работу")
def acknowledge_incidents(modeladmin, request, queryset):
    queryset.update(status=IncidentStatus.ACKNOWLEDGED)


@admin.register(ServiceIncident)
class ServiceIncidentAdmin(admin.ModelAdmin):
    list_display = ("title", "service", "park", "severity", "status", "last_seen_at", "resolved_at")
    list_filter = ("severity", "status", "service", "park")
    search_fields = ("title", "message", "error_code", "service__name", "park__name")
    date_hierarchy = "last_seen_at"
    actions = [acknowledge_incidents, mark_incidents_resolved]
    fieldsets = (
        ("Инцидент", {
            "fields": (
                "service",
                "park",
                "severity",
                "status",
                "title",
                "message",
                "comment",
            )
        }),
        ("Ошибка", {
            "fields": ("error_code", "error_details")
        }),
        ("Связи", {
            "fields": ("snapshot", "poll_log")
        }),
        ("Время", {
            "fields": ("first_seen_at", "last_seen_at", "resolved_at")
        }),
    )


@admin.register(StatusRule)
class StatusRuleAdmin(admin.ModelAdmin):
    list_display = ("service", "name", "metric_key", "operator", "warning_value", "down_value", "is_active")
    list_filter = ("is_active", "service")
    search_fields = ("name", "metric_key", "service__name", "description")
