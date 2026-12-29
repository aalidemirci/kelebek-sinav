"""Salon düzeni önerisi (29.12.2026, kullanıcı kararı; tasarım §2.4 eki).

Dağıtım öğrencileri olabildiğince TEK oturtur (`engine._solo_room`). Aynı sınava girenleri
daha uzak tutan başka bir düzen varsa program onu kendiliğinden uygulamaz, Yerleşim
sekmesinde sayılarıyla ÖNERİR; kararı idareci verir. Eski sürümle dağıtılmış plana da
"daha çok öğrenci tek oturabilir" önerisi böyle çıkar.

Kural tutmaz: hesap motorundur (`engine.suggest_room`), denetim bağımsız doğrulayıcınındır.
Sonuç SAKLANMAZ; her istekte kayıtlı yerleşimden aynı girdiyle yeniden hesaplanır. Arayüz
gördüğü önerinin damgasını (`token`) geri gönderir: arada yerleşim değiştiyse uygulanmaz.
Öneri evraka, R8'e ve `distribution_params`a girmez; öğrenci adı ya da numarası taşımaz.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.okul.models import ProximityMode
from apps.sinav import engine, layout, services, validator
from apps.sinav.models import (
    ExamAttendanceRecord,
    ExamSession,
    ExamSessionRoom,
    ExamSessionStatus,
    LayoutMode,
    SeatAssignment,
    SeatStatus,
)
from apps.sinav.participants import Participant

STALE_SUGGESTION_MESSAGE = (
    "Yerleşim bu öneri hazırlandıktan sonra değişmiş; öneriyi yenileyip yeniden deneyin."
)


@dataclass(frozen=True)
class SessionSuggestion:
    """Bir salonun önerisi: motor sonucu + taşınacak satırlar + damga."""

    result: engine.RoomSuggestion
    moves: list[tuple[SeatAssignment, layout.Seat]]
    token: str


def _participant(row: SeatAssignment) -> Participant:
    """Yerleşim satırından motor girdisi; şube ve ders adı hesaba girmediği için boştur."""
    assert row.student_id is not None
    return Participant(
        student_id=row.student_id,
        full_name="",
        student_number="",
        class_level=0,
        class_section="",
        course_id=0,
        course_name="",
        conflict_group=row.conflict_group,
        separation_key=row.separation_key,
    )


def _token(rows: list[SeatAssignment], moves: list[tuple[SeatAssignment, layout.Seat]]) -> str:
    """Salonun şimdiki yerleşimi ile önerilen koltukların özeti."""
    parts = [f"{r.pk}:{r.desk_row},{r.desk_col},{r.slot}:{r.status}" for r in rows]
    parts += [f"{r.pk}>{s.desk_row},{s.desk_col},{s.slot}" for r, s in moves]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:24]


def room_suggestion(session: ExamSession, room_id: int) -> SessionSuggestion | None:
    """Salonun kayıtlı yerleşimi için öneri; yoksa ya da hesaplanamıyorsa `None`.

    Elle düzenlenmiş salona öneri YAPILMAZ: idareci düzeni bilerek kurdu. Uygulanan öneri de
    satırları "elle" işaretler; bu kural olmasa program uzaklık önerisinin ardından hemen
    tersini (daha çok tek oturan) önerir, idareciyi ileri geri götürürdü (ekranda görüldü).
    Yerleştirme kuralıyla sabitlenen öğrenci yerinde kalır. Dağıtımın koltuk havuzundan çıkardığı koltuklar burada da
    verilmez: kapasite sınırının ötesi ve "tek başına otursun" sıraları (`move_seat` kapıları).
    """
    if session.status != ExamSessionStatus.DISTRIBUTED:
        return None
    if session.layout_mode != LayoutMode.BUTTERFLY:
        return None
    if ExamAttendanceRecord.objects.filter(session=session).exists():
        return None  # yerleşim artık sınavın yapıldığı düzenin kaydıdır
    session_room = (
        ExamSessionRoom.objects.filter(session=session, room_id=room_id)
        .select_related("room")
        .first()
    )
    if session_room is None:
        return None
    rows = list(SeatAssignment.objects.filter(session=session, room_id=room_id).order_by("pk"))
    if any(row.status == SeatStatus.MANUAL for row in rows):
        return None
    student_ids = [row.student_id for row in rows if row.student_id is not None]
    if not student_ids:
        return None

    # Numara ve satır eşlemesi TAM plandan: sınırın ötesinde kalmış koltuk da tanınır.
    plan = {(s.desk_row, s.desk_col, s.slot): s for s in services.room_seats(session_room.room)}
    where = {row.pk: (row.desk_row, row.desk_col, row.slot) for row in rows}
    if any(key not in plan for key in where.values()):
        return None  # plan dağıtımdan sonra değişmiş; doğrulayıcı zaten söylüyor

    rules = services._effective_rules(session, student_ids)
    alone = {
        (row.desk_row, row.desk_col)
        for row in rows
        if row.student_id is not None
        and (rule := rules.get(row.student_id)) is not None
        and rule.solo_desk
    }
    taken = set(where.values())
    room = services._room_seats_for(session_room.room, cap=session_room.capacity_override)
    seats = tuple(
        s
        for s in room.seats
        if (s.desk_row, s.desk_col) not in alone or (s.desk_row, s.desk_col, s.slot) in taken
    )
    room = engine.RoomSeats(room_id=room.room_id, seats=seats, focus=room.focus, label=room.label)
    usable = {(s.desk_row, s.desk_col, s.slot) for s in seats}

    movable = [
        row
        for row in rows
        if row.status == SeatStatus.NORMAL
        and row.student_id is not None
        and where[row.pk] in usable
        and (row.desk_row, row.desk_col) not in alone
    ]
    movable_ids = {row.pk for row in movable}
    fixed: list[engine.Occupant] = [
        (plan[where[row.pk]], row.conflict_group, row.separation_key)
        for row in rows
        if row.pk not in movable_ids
    ]
    params = session.distribution_params
    result = engine.suggest_room(
        room,
        [
            engine.Placement(
                participant=_participant(row), room_id=room_id, seat=plan[where[row.pk]]
            )
            for row in movable
        ],
        seed=int(params.get("seed") or 0),
        strict=bool(params.get("strict", False)),
        fixed=fixed,
        prev_seats=services._previous_seats_map(session, student_ids),
        narrow=params.get("proximity_mode") == ProximityMode.CLOSEST,
    )
    if result is None or not result.moves:
        return None
    by_student = {row.student_id: row for row in movable}
    moves = [(by_student[m.participant.student_id], m.seat) for m in result.moves]
    return SessionSuggestion(result=result, moves=moves, token=_token(rows, moves))


def _measure_payload(measure: engine.RoomMeasure) -> dict[str, int]:
    return {
        "alone": measure.alone,
        "closest_pairs": measure.closest_pairs,
        "ring_pairs": measure.ring_pairs,
    }


def suggestion_payload(suggestion: SessionSuggestion | None) -> dict[str, Any] | None:
    """API sözlüğü: sayılar ve koltuk numaraları; öğrenci kimliği taşımaz."""
    if suggestion is None:
        return None
    return {
        "kind": suggestion.result.kind,
        "token": suggestion.token,
        "before": _measure_payload(suggestion.result.before),
        "after": _measure_payload(suggestion.result.after),
        "moves": sorted(
            (
                {"from_seat_no": row.seat_no, "to_seat_no": seat.seat_no}
                for row, seat in suggestion.moves
            ),
            key=lambda move: move["from_seat_no"],
        ),
    }


@transaction.atomic
def apply_room_suggestion(
    session: ExamSession, *, room_id: int, token: str
) -> tuple[int, validator.SeatingReport]:
    """Görülen öneriyi uygular; (yeri değişen öğrenci sayısı, doğrulayıcı raporu) döner."""
    if session.status != ExamSessionStatus.DISTRIBUTED:
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; öneri yalnız dağıtılmış "
            "(henüz onaylanmamış) oturumda uygulanabilir."
        )
    services._ensure_no_attendance(session, "yeniden düzenlenemez")
    # Satırlar kilitlenir, öneri kilit altında YENİDEN hesaplanır: istemciden koltuk alınmaz.
    list(
        SeatAssignment.objects.filter(session=session, room_id=room_id)
        .select_for_update()
        .values_list("pk", flat=True)
    )
    suggestion = room_suggestion(session, room_id)
    if suggestion is None or suggestion.token != token:
        raise ValidationError(STALE_SUGGESTION_MESSAGE)
    # Koltuk tekilliği kısmi unique'tir: önce herkes salonda olmayan geçici numaraya çıkar.
    # `save()` (QuerySet.update DEĞİL): kitapçık bayatlık damgası updated_at'ten okunur.
    top = max(
        SeatAssignment.objects.filter(session=session, room_id=room_id).values_list(
            "seat_no", flat=True
        )
    )
    for offset, (row, _seat) in enumerate(suggestion.moves, start=1):
        row.seat_no = top + offset
        row.save(update_fields=["seat_no", "updated_at"])
    for row, seat in suggestion.moves:
        row.desk_row, row.desk_col, row.slot = seat.desk_row, seat.desk_col, seat.slot
        row.seat_no = seat.seat_no
        row.status = SeatStatus.MANUAL
        row.save(update_fields=["desk_row", "desk_col", "slot", "seat_no", "status", "updated_at"])
    return len(suggestion.moves), services.seating_report(session)
