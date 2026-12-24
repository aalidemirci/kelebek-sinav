"""`GET /api/v1/dashboard/` — Genel Bakış ekranı; mantık `services_dashboard`'dadır."""

from __future__ import annotations

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.sinav import services_dashboard


class DashboardView(APIView):
    """Bekleyen işler, yaklaşan sınavlar ve okul sayıları (salt okunur)."""

    def get(self, request: Request) -> Response:
        return Response(services_dashboard.overview())
