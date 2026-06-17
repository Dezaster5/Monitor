from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

from .repository import (
    dashboard_payload,
    get_service_by_endpoint,
    get_service_by_id,
    services_summary,
)


@api_view(["GET"])
def health_check(request):
    return Response({"status": "ok"})


@api_view(["GET"])
def dashboard(request):
    return Response(dashboard_payload())


@api_view(["GET"])
def service_list(request):
    return Response({"services": services_summary()})


@api_view(["GET"])
def service_detail_by_id(request, service_id: str):
    payload = get_service_by_id(service_id)
    if not payload:
        return Response({"detail": "Service not found"}, status=status.HTTP_404_NOT_FOUND)
    return Response(payload)


@api_view(["GET"])
def service_detail_by_endpoint(request, endpoint: str):
    payload = get_service_by_endpoint(endpoint)
    if not payload:
        return Response({"detail": "Service not found"}, status=status.HTTP_404_NOT_FOUND)
    return Response(payload)
