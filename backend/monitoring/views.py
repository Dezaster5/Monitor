from django.contrib.auth import authenticate, login, logout
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .repository import (
    dashboard_payload,
    get_service_by_endpoint,
    get_service_by_id,
    services_summary,
)


class LoginRateThrottle(AnonRateThrottle):
    scope = "login"


def session_payload(user):
    authenticated = bool(user and user.is_authenticated)
    return {"authenticated": authenticated, "username": user.get_username() if authenticated else None}


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def health_check(request):
    return Response({"status": "ok"})


@ensure_csrf_cookie
@api_view(["GET"])
@permission_classes([AllowAny])
def auth_session(request):
    # Also issues the csrftoken cookie that the login form has to send back.
    return Response(session_payload(request.user))


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def auth_login(request):
    # DRF skips CSRF checks for anonymous requests; enforce them here so another
    # site cannot silently sign a browser into an account of its choosing.
    SessionAuthentication().enforce_csrf(request._request)
    username = str(request.data.get("username", "")).strip()
    password = str(request.data.get("password", ""))
    user = authenticate(request._request, username=username, password=password)
    if user is None:
        return Response({"detail": "Неверный логин или пароль"}, status=status.HTTP_400_BAD_REQUEST)
    login(request._request, user)
    return Response(session_payload(user))


@api_view(["POST"])
@permission_classes([AllowAny])
def auth_logout(request):
    logout(request._request)
    return Response(session_payload(None))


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
