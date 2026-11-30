from django.apps import apps
from django.shortcuts import render
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.domain import EntryResult
from access.serializers import EntryCheckRequestSerializer, EntryCheckResponseSerializer


def _access_service():
    return apps.get_app_config("swd_django_demo").container.access_service()


class EntryCheckView(APIView):
    """POST /api/access/check: the turnstile's entry request (ADR 0005).

    No session and no CSRF token: a turnstile is a machine client. Every error answers DENIED (fail-closed).
    """
    authentication_classes: list = []
    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = EntryCheckRequestSerializer(data=request.data)
        if not serializer.is_valid():
            body = {"result": EntryResult.DENIED, "reason": "invalid request"}
            return Response(EntryCheckResponseSerializer(body).data, status=status.HTTP_400_BAD_REQUEST)
        decision = _access_service().check_entry(serializer.validated_data["ticket_number"])
        body = {"result": decision.result, "reason": decision.reason}
        return Response(EntryCheckResponseSerializer(body).data)


def simulator(request):
    """The HTML turnstile simulator: it calls the same endpoint as every other client (AGENTS.md)."""
    return render(request, "access/simulator.html")
