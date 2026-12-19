"""Sınav muafiyeti uçları (19.12.2026) — `services_exemption` üzerinde ince katman.

Yoldaki kimlik SATIR kimliğidir (opak); öğrenci okul numarası yalnız istek
GÖVDESİNDE gelir (Django 4xx yanıtını yoluyla günlüğe yazar — BEP uçlarının kuralı).
"""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers as drf_serializers
from rest_framework import viewsets
from rest_framework.request import Request
from rest_framework.response import Response

from apps.sinav import services_exemption
from apps.sinav.models import ExamExemption


class ExamExemptionViewSet(viewsets.ViewSet):
    """Sınav muafiyetleri — yalnız (öğrenci, ders); gerekçe/açıklama alanı YOKTUR."""

    def list(self, request: Request) -> Response:
        """`{"results": [...], "courses": [...]}` — satırlar + muafiyet girilebilecek dersler."""
        return Response(
            {
                "results": services_exemption.exemption_list(),
                "courses": services_exemption.course_options(),
            }
        )

    def create(self, request: Request) -> Response:
        """`{"student_number": "...", "course_id": n}` → 201 `{"id"}`."""
        number = request.data.get("student_number")
        course_id = request.data.get("course_id")
        if not isinstance(number, str):
            raise drf_serializers.ValidationError(["Okul numarası gerekli."])
        if isinstance(course_id, bool) or not isinstance(course_id, int | str):
            raise drf_serializers.ValidationError(["Ders seçin."])
        try:
            course_pk = int(course_id)
        except ValueError:
            raise drf_serializers.ValidationError(["Ders seçin."]) from None
        try:
            row = services_exemption.add_exemption(number, course_pk)
        except DjangoValidationError as exc:
            raise drf_serializers.ValidationError(exc.messages) from exc
        return Response({"id": row.pk}, status=201)

    def destroy(self, request: Request, pk: str | None = None) -> Response:
        row = ExamExemption.objects.filter(pk=pk).first() if str(pk).isdigit() else None
        if row is None:
            return Response({"message": "Kayıt bulunamadı."}, status=404)
        services_exemption.remove_exemption(row)
        return Response(status=204)
