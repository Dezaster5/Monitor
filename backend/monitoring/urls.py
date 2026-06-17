from django.urls import path

from . import views


urlpatterns = [
    path("health/", views.health_check, name="health_check"),
    path("monitoring/dashboard/", views.dashboard, name="dashboard"),
    path("monitoring/services/", views.service_list, name="service_list"),
    path("monitoring/services/<slug:service_id>/", views.service_detail_by_id, name="service_detail_by_id"),
    path("monitoring/<slug:endpoint>", views.service_detail_by_endpoint, name="service_detail_by_endpoint"),
    path("monitoring/<slug:endpoint>/", views.service_detail_by_endpoint, name="service_detail_by_endpoint_slash"),
]
