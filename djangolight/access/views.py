import hmac

from django.apps import apps
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from access.services import EntryDecision
from core.domain import EntryResult
from access.serializers import EntryCheckRequestSerializer, EntryCheckResponseSerializer


EntryDecisionFallback = EntryDecision(EntryResult.DENIED, "system error")


def _device_allowed(request: Request) -> bool:
    """Turnstile devices authenticate with a shared token; without a configured token nobody is admitted."""
    expected = settings.ACCESS_DEVICE_TOKEN
    given = request.headers.get("X-Device-Token", "")
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


def _access_service():
    return apps.get_app_config("swd_django_demo").container.access_service()


class EntryCheckView(APIView):
    """POST /api/access/check: the turnstile's entry request (ADR 0005).

    No session and no CSRF token: a turnstile is a machine client. Every error answers DENIED (fail-closed).
    """
    authentication_classes: list = []
    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        if not _device_allowed(request):
            body = {"result": EntryResult.DENIED, "reason": "device not authorized"}
            return Response(EntryCheckResponseSerializer(body).data, status=status.HTTP_403_FORBIDDEN)
        serializer = EntryCheckRequestSerializer(data=request.data)
        if not serializer.is_valid():
            body = {"result": EntryResult.DENIED, "reason": "invalid request"}
            return Response(EntryCheckResponseSerializer(body).data, status=status.HTTP_400_BAD_REQUEST)
        try:
            decision = _access_service().check_entry(serializer.validated_data["ticket_number"])
        except Exception:
            # fail-closed (ADR 0008): even a broken container or service answers DENIED, never a 500
            decision = EntryDecisionFallback
        body = {"result": decision.result, "reason": decision.reason}
        return Response(EntryCheckResponseSerializer(body).data)


@login_required
def simulator(request):
    """The HTML turnstile simulator: it calls the same endpoint as every other client (AGENTS.md). Staff only."""
    if not request.user.is_staff:
        raise PermissionDenied
    return render(request, "access/simulator.html")
