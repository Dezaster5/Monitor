from django.urls import path

from . import views
from . import platform_api


urlpatterns = [
    path("platform-monitor/dashboard/", platform_api.dashboard, name="platform_monitor_dashboard"),
    path("platform-monitor/logs/", platform_api.logs, name="platform_monitor_logs"),
    path("platform-monitor/catalog/<slug:resource>/", platform_api.catalog, name="platform_monitor_catalog"),
    path("health/", views.health_check, name="health_check"),
    path("auth/session/", views.auth_session, name="auth_session"),
    path("auth/login/", views.auth_login, name="auth_login"),
    path("auth/logout/", views.auth_logout, name="auth_logout"),
    path("monitoring/dashboard/", views.dashboard, name="dashboard"),
    path("monitoring/services/", views.service_list, name="service_list"),
    path("monitoring/services/<slug:service_id>/", views.service_detail_by_id, name="service_detail_by_id"),
    path("monitoring/<slug:endpoint>", views.service_detail_by_endpoint, name="service_detail_by_endpoint"),
    path("monitoring/<slug:endpoint>/", views.service_detail_by_endpoint, name="service_detail_by_endpoint_slash"),
]
