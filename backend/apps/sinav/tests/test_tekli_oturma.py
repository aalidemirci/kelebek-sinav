"""Tekli oturtma (Faz 3) ve salon düzeni önerisi testleri (29.12.2026 kullanıcı kararı).

"Tekli oturtma ana plan olsun, diğer daha iyi seçenek varsa o öneri olsun." Dağıtım boş
koltuğu olan salonda öğrencileri olabildiğince tek oturtur; aynı sınava girenleri daha uzak
tutan düzeni kendiliğinden uygulamaz, Yerleşim sekmesinde önerir. Veriler uydurmadır.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.okul.models import Student
from apps.sinav import engine, services, services_suggestion
from apps.sinav.models import (
    DeskType,
    ExamSession,
    ExamSessionRoom,
    ExamSessionStatus,
    LayoutMode,
    ParticipantType,
    RuleType,
    SeatAssignment,
    SeatStatus,
)
from apps.sinav.participants import Participant
from apps.sinav.tests.oturum_yardim import ders, oturum, salon, sube
from apps.sinav.tests.test_altin_kayit import _participant, _room

TOHUMLAR = range(1, 9)


def _katilimcilar(*mevcutlar: int, anahtar: str = "") -> list[Participant]:
    """Grup mevcutlarından öğrenciler; `anahtar` verilirse sırayla ("KE") dağıtılır."""
    from dataclasses import replace

    out: list[Participant] = []
    for g, mevcut in enumerate(mevcutlar):
        for _ in range(mevcut):
            p = _participant(len(out) + 1, f"{g + 1}:9", section="ABCDEFGH"[g])
            if anahtar:
                p = replace(p, separation_key=anahtar[len(out) % len(anahtar)])
            out.append(p)
    return out


def _siralar(placements: Iterable[engine.Placement]) -> dict[tuple[int, int, int], list[Any]]:
    out: dict[tuple[int, int, int], list[Any]] = {}
    for pl in placements:
        out.setdefault((pl.room_id, pl.seat.desk_row, pl.seat.desk_col), []).append(pl.participant)
    return out


def _tek(placements: Iterable[engine.Placement]) -> int:
    return sum(1 for kisiler in _siralar(placements).values() if len(kisiler) == 1)


def _ayni_sira(placements: Iterable[engine.Placement]) -> int:
    toplam = 0
    for kisiler in _siralar(placements).values():
        for k in Counter(p.conflict_group for p in kisiler).values():
            toplam += k * (k - 1) // 2
    return toplam


def _faz3_kapali(monkeypatch: pytest.MonkeyPatch) -> None:
    """2. sürümün planı: tekli oturtma aşaması atlanır."""
    monkeypatch.setattr(engine, "_solo_room", lambda *_a, **_k: None)


# ---------------------------------------------------------------------------
# Motor — Faz 3
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "mevcutlar", [(14, 7, 6, 6), (12, 12), (15, 15), (10, 10, 10), (12, 11, 11), (9, 9, 9, 9)]
)
@pytest.mark.parametrize("anahtar", ["", "KE"])
def test_tek_oturan_salonun_izin_verdigi_en_yuksek_sayidir(
    mevcutlar: tuple[int, ...], anahtar: str
) -> None:
    """20 ikili sırada n öğrenci: en çok 40 - n (n < 20 ise n) kişi tek oturabilir."""
    n = sum(mevcutlar)
    for seed in TOHUMLAR:
        sonuc = engine.distribute_butterfly(
            _katilimcilar(*mevcutlar, anahtar=anahtar), [_room(1, 5, 4)], seed=seed
        )
        assert _tek(sonuc.placements) == min(n, 40 - n)
        assert _ayni_sira(sonuc.placements) == 0
        koltuklar = {(p.seat.desk_row, p.seat.desk_col, p.seat.slot) for p in sonuc.placements}
        assert len(koltuklar) == n
        if anahtar:
            for kisiler in _siralar(sonuc.placements).values():
                assert len({p.separation_key for p in kisiler}) == 1


def test_uclu_sirada_ogrenciler_esit_yayilir() -> None:
    """Üçlü sırada 12 öğrenci / 9 sıra: bir sırada üç, ötekinde sıfır kişi kalmaz."""
    for seed in TOHUMLAR:
        sonuc = engine.distribute_butterfly(
            _katilimcilar(4, 4, 4), [_room(1, 3, 3, DeskType.TRIPLE)], seed=seed
        )
        doluluk = sorted(len(k) for k in _siralar(sonuc.placements).values())
        assert doluluk == [1] * 6 + [2] * 3


def test_tam_dolu_salonun_plani_onceki_surumle_ayni(monkeypatch: pytest.MonkeyPatch) -> None:
    kisiler, salonlar = _katilimcilar(14, 13, 13), [_room(1, 5, 4)]
    yeni = engine.distribute_butterfly(kisiler, salonlar, seed=7)
    _faz3_kapali(monkeypatch)
    assert yeni.placements == engine.distribute_butterfly(kisiler, salonlar, seed=7).placements


def test_asama_sonraki_salonun_akisini_kaydirmaz(monkeypatch: pytest.MonkeyPatch) -> None:
    """Faz 3'ün kendi alt-rng'si vardır: ikinci salonun arama girdisi değişmez."""
    gorulen: list[list[engine.Placement]] = []
    gercek = engine._solo_room

    def izle(room: Any, placements: list[engine.Placement], **kw: Any) -> None:
        gorulen.append(list(placements))
        if izle_acik:
            gercek(room, placements, **kw)

    monkeypatch.setattr(engine, "_solo_room", izle)
    kisiler, salonlar = _katilimcilar(20, 20, 20), [_room(1, 5, 4), _room(2, 5, 4)]
    izle_acik = True
    engine.distribute_butterfly(kisiler, salonlar, seed=3)
    izle_acik = False
    engine.distribute_butterfly(kisiler, salonlar, seed=3)
    assert gorulen[1] == gorulen[3]


def test_ayni_numara_ayni_plan() -> None:
    a, b = (
        engine.distribute_butterfly(_katilimcilar(12, 10, 8), [_room(1, 5, 4)], seed=11)
        for _ in range(2)
    )
    assert a.placements == b.placements


def test_sabit_ogrenci_yerinde_kalir_ve_sayima_girer() -> None:
    kisiler, oda = _katilimcilar(8, 8), _room(1, 5, 4)
    sabitler = [
        engine.Placement(participant=kisiler[0], room_id=1, seat=oda.seats[0]),
        engine.Placement(participant=kisiler[8], room_id=1, seat=oda.seats[1]),
    ]
    kalan = kisiler[1:8] + kisiler[9:]
    for seed in TOHUMLAR:
        sonuc = engine.distribute_butterfly(kalan, [oda], seed=seed, preplaced=sabitler)
        assert _tek([*sabitler, *sonuc.placements]) == len(kalan)


@pytest.mark.parametrize("mevcutlar", [(4, 4), (10, 10), (9, 8, 7)])
def test_kati_dagitimda_ihlal_artmaz(
    monkeypatch: pytest.MonkeyPatch, mevcutlar: tuple[int, ...]
) -> None:
    """Katı dağıtım: komşu sıra ihlali artmaz ve aynı sıra ihlaliyle takas edilmez."""

    def ihlal(sonuc: engine.DistributionResult, oda: engine.RoomSeats) -> tuple[int, int]:
        durum = engine._RoomState(oda, sonuc.placements, [], None)
        olcu = engine._measure(durum, strict=True).violations
        return olcu[1], olcu[2]

    oda = _room(1, 3, 2) if sum(mevcutlar) <= 12 else _room(1, 5, 4)
    kisiler = _katilimcilar(*mevcutlar)
    yeni = [engine.distribute_butterfly(kisiler, [oda], seed=s, strict=True) for s in TOHUMLAR]
    _faz3_kapali(monkeypatch)
    for seed, sonuc in zip(TOHUMLAR, yeni, strict=True):
        eski = engine.distribute_butterfly(kisiler, [oda], seed=seed, strict=True)
        assert ihlal(sonuc, oda) <= ihlal(eski, oda)
        assert ihlal(sonuc, oda)[0] == 0


# ---------------------------------------------------------------------------
# Motor — öneri
# ---------------------------------------------------------------------------
def _elle(oda: engine.RoomSeats, satirlar: list[str]) -> list[engine.Placement]:
    """Harf ızgarasından yerleşim: her harf bir sınav, nokta boş koltuk."""
    koltuk = {(s.desk_row, s.desk_col, s.slot): s for s in oda.seats}
    out: list[engine.Placement] = []
    for r, satir in enumerate(satirlar):
        for c, harf in enumerate(satir):
            if harf != ".":
                p = _participant(len(out) + 1, f"{ord(harf) - 64}:9")
                out.append(
                    engine.Placement(participant=p, room_id=1, seat=koltuk[(r, c // 2, c % 2)])
                )
    return out


def test_olcu_elle_sayimla_ayni() -> None:
    """Üç sıra, iki sütun: çiftler gözle sayılabilir."""
    oda = _room(1, 3, 2)
    olcu = engine._measure(
        engine._RoomState(oda, _elle(oda, ["AB.A", "A.B.", ".A.."]), [], None), strict=False
    )
    # Tek: (0,1)A · (1,0)A · (1,1)B · (2,0)A. Yan yana tek çift: (0,0) A-B.
    assert (olcu.alone, olcu.deskmate_pairs, olcu.violations) == (4, 1, (0, 0, 0))
    # En yakın: ön-arka A(0,0)-A(1,0), iç çapraz A(1,0)-A(2,0).
    assert olcu.closest_pairs == 2
    # Komşu sıralar: yukarıdakiler + A(0,0)-A(0,1) + A(1,0)-A(0,1) + B(0,0)-B(1,1).
    assert olcu.ring_pairs == 5


def test_eski_planda_tekli_oturma_onerilir(monkeypatch: pytest.MonkeyPatch) -> None:
    _faz3_kapali(monkeypatch)
    oda = _room(1, 5, 4)
    for seed in TOHUMLAR:
        eski = engine.distribute_butterfly(_katilimcilar(12, 12), [oda], seed=seed).placements
        oneri = engine.suggest_room(oda, eski, seed=seed)
        assert oneri is not None and oneri.kind == engine.SUGGEST_SOLO
        assert oneri.before.alone < oneri.after.alone == 16
        assert oneri.after.violations <= oneri.before.violations


def test_uzaklik_onerisi_yeni_planda_cikar_ve_sozunu_tutar() -> None:
    """Öneri uygulandığında sayılar söylenenle birebir aynıdır; en yakın komşu artmaz."""
    oda = _room(1, 5, 4)
    cikan = 0
    for seed in range(1, 25):
        plan = engine.distribute_butterfly(_katilimcilar(12, 12), [oda], seed=seed).placements
        oneri = engine.suggest_room(oda, plan, seed=seed)
        if oneri is None:
            continue
        cikan += 1
        assert oneri.kind == engine.SUGGEST_DISTANCE
        yeni = {p.participant.student_id: p for p in plan}
        yeni |= {p.participant.student_id: p for p in oneri.moves}
        olcu = engine._measure(engine._RoomState(oda, list(yeni.values()), [], None), strict=False)
        assert olcu == oneri.after
        assert oneri.after.ring_pairs <= 0.9 * oneri.before.ring_pairs
        assert oneri.after.closest_pairs <= oneri.before.closest_pairs
        assert oneri.after.violations == (0, 0, 0)
        assert oneri == engine.suggest_room(oda, plan, seed=seed)
    assert cikan >= 5


def test_en_yakin_komsuyu_cogaltan_duzen_onerilmez() -> None:
    """Dört sınavlı tam salon: toplam düşerken ön-arka ve çapraz çoğalıyorsa öneri yoktur."""
    oda = _room(1, 5, 4)
    for seed in range(1, 25):
        plan = engine.distribute_butterfly(_katilimcilar(10, 10, 10, 10), [oda], seed=seed)
        oneri = engine.suggest_room(oda, plan.placements, seed=seed)
        assert oneri is None or oneri.after.closest_pairs <= oneri.before.closest_pairs


def test_sabitler_oneride_yer_degistirmez_ve_koltugu_verilmez() -> None:
    oda = _room(1, 5, 4)
    plan = _elle(oda, ["ABAB....", "BABA....", "ABAB....", "........", "........"])
    sabit = [(p.seat, p.participant.conflict_group, "") for p in plan[:4]]
    oneri = engine.suggest_room(oda, plan[4:], seed=1, fixed=sabit)
    assert oneri is not None
    assert {p.participant.student_id for p in oneri.moves}.isdisjoint({1, 2, 3, 4})
    assert {p.seat for p in oneri.moves}.isdisjoint({s for s, _g, _k in sabit})


# ---------------------------------------------------------------------------
# Servis ve uç
# ---------------------------------------------------------------------------
PLAN_5X4: dict[str, Any] = {
    "grid": {"rows": 5, "cols": 4},
    "desks": [{"row": r, "col": c, "type": DeskType.DOUBLE} for r in range(5) for c in range(4)],
    "furniture": [],
}


def _oturum(*, cap: int | None = None, **kw: Any) -> ExamSession:
    """İki sınav, düzey başına 12 öğrenci, 40 koltuklu tek salon (taslak)."""
    sube(9, "A", students=12, start_no=101)
    sube(10, "A", students=12, start_no=201)
    ders_kaydi = ders("Coğrafya", levels=[9, 10])
    session = oturum(**kw)
    for level in (9, 10):
        services.add_session_course(
            session,
            course_id=ders_kaydi.pk,
            participant_type=ParticipantType.LEVEL,
            level=level,
        )
    satir: dict[str, Any] = {"room_id": salon("D-201", plan=PLAN_5X4).pk}
    if cap is not None:
        satir["capacity_override"] = cap
    services.set_session_rooms(session, [satir])
    return session


def _eski_dagitim(
    monkeypatch: pytest.MonkeyPatch, session: ExamSession, seed: int = 5
) -> tuple[ExamSession, int]:
    """Oturumu 2. sürümün planıyla dağıtır; (oturum, salon) döner."""
    with monkeypatch.context() as m:
        _faz3_kapali(m)
        services.distribute_session(session, seed=seed)
    return session, SeatAssignment.objects.filter(session=session)[0].room_id


def _tek_sayisi(session: ExamSession) -> int:
    sira = Counter(
        SeatAssignment.objects.filter(session=session).values_list("room", "desk_row", "desk_col")
    )
    return sum(1 for k in sira.values() if k == 1)


@pytest.mark.django_db
def test_dagitim_ogrencileri_tek_oturtur() -> None:
    session = _oturum()
    _, _, rapor = services.distribute_session(session, seed=5)
    assert rapor.is_valid
    assert _tek_sayisi(session) == 16


@pytest.mark.django_db
def test_oneri_uygulaninca_sayilar_soylenenle_aynidir(monkeypatch: pytest.MonkeyPatch) -> None:
    session, room = _eski_dagitim(monkeypatch, _oturum())
    oneri = services_suggestion.room_suggestion(session, room)
    assert oneri is not None and oneri.result.kind == engine.SUGGEST_SOLO
    onceki = {a.pk: a.updated_at for a in SeatAssignment.objects.filter(session=session)}

    sayi, rapor = services_suggestion.apply_room_suggestion(
        session, room_id=room, token=oneri.token
    )

    assert rapor.is_valid and sayi == len(oneri.moves)
    assert _tek_sayisi(session) == oneri.result.after.alone == 16
    assert rapor.first_ring_same_group_pairs == oneri.result.after.ring_pairs
    satirlar = list(SeatAssignment.objects.filter(session=session))
    assert len(satirlar) == 24
    plan = {
        (s.desk_row, s.desk_col, s.slot): s.seat_no for s in services.room_seats(satirlar[0].room)
    }
    tasinan = {row.pk for row, _s in oneri.moves}
    for a in satirlar:
        assert a.seat_no == plan[(a.desk_row, a.desk_col, a.slot)]
        assert (a.status == SeatStatus.MANUAL) == (a.pk in tasinan)
        # Kitapçık bayatlık damgası: yalnız taşınan satırda ilerler.
        assert (a.updated_at > onceki[a.pk]) == (a.pk in tasinan)


@pytest.mark.django_db
def test_sabit_ogrenci_ve_kapali_koltuklar_oneriye_girmez(monkeypatch: pytest.MonkeyPatch) -> None:
    """Kapasite sınırının ötesi, "tek başına" sırası ve sabit öğrenci dokunulmazdır."""
    session = _oturum(cap=34)
    ogrenci = Student.objects.order_by("pk")[0]
    room_pk = ExamSessionRoom.objects.get(session=session).room_id
    services.create_placement_rule(
        student_id=ogrenci.pk,
        rule_type=RuleType.FIXED_ROOM,
        target_room_id=room_pk,
        solo_desk=True,
    )
    _eski_dagitim(monkeypatch, session)
    sabit = SeatAssignment.objects.get(session=session, student=ogrenci)

    oneri = services_suggestion.room_suggestion(session, room_pk)
    assert oneri is not None
    assert {row.pk for row, _s in oneri.moves}.isdisjoint({sabit.pk})
    for _row, koltuk in oneri.moves:
        assert koltuk.seat_no <= 34
        assert (koltuk.desk_row, koltuk.desk_col) != (sabit.desk_row, sabit.desk_col)


@pytest.mark.django_db
def test_yerlesim_degistiyse_oneri_uygulanmaz(monkeypatch: pytest.MonkeyPatch) -> None:
    session, room = _eski_dagitim(monkeypatch, _oturum())
    oneri = services_suggestion.room_suggestion(session, room)
    assert oneri is not None
    a, b = SeatAssignment.objects.filter(session=session)[:2]
    services.swap_seats(session, assignment_a_id=a.pk, assignment_b_id=b.pk)
    with pytest.raises(ValidationError, match="değişmiş"):
        services_suggestion.apply_room_suggestion(session, room_id=room, token=oneri.token)


@pytest.mark.django_db
def test_onayli_ve_yoklamasi_alinmis_oturumda_uygulanmaz(monkeypatch: pytest.MonkeyPatch) -> None:
    session, room = _eski_dagitim(monkeypatch, _oturum())
    oneri = services_suggestion.room_suggestion(session, room)
    assert oneri is not None
    services.approve_session(session)
    assert services_suggestion.room_suggestion(session, room) is None
    with pytest.raises(ValidationError, match="onaylanmamış"):
        services_suggestion.apply_room_suggestion(session, room_id=room, token=oneri.token)
    services.mark_absent(
        session, seat_assignment_id=SeatAssignment.objects.filter(session=session)[0].pk
    )
    services.reopen_session(session)
    assert session.status == ExamSessionStatus.DISTRIBUTED
    assert services_suggestion.room_suggestion(session, room) is None
    with pytest.raises(ValidationError, match="yoklama"):
        services_suggestion.apply_room_suggestion(session, room_id=room, token=oneri.token)


@pytest.mark.django_db
def test_klasik_duzende_ve_yabanci_salonda_oneri_yok(monkeypatch: pytest.MonkeyPatch) -> None:
    session, room = _eski_dagitim(monkeypatch, _oturum())
    assert services_suggestion.room_suggestion(session, room + 999) is None
    session.layout_mode = LayoutMode.HOME_CLASSROOM
    assert services_suggestion.room_suggestion(session, room) is None


@pytest.mark.django_db
def test_api_oneri_kimliksizdir_ve_uygulanir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session, room = _eski_dagitim(monkeypatch, _oturum())
    api = APIClient()
    url = f"/api/v1/exam-sessions/{session.pk}/room-suggestion/"
    yanit = api.get(url, {"room": room})
    assert yanit.status_code == 200
    oneri = yanit.json()["suggestion"]
    assert set(oneri) == {"kind", "token", "before", "after", "moves"}
    assert set(oneri["moves"][0]) == {"from_seat_no", "to_seat_no"}
    metin = json.dumps(oneri, ensure_ascii=False)
    assert "SOYAD" not in metin and "student" not in metin

    assert api.get(url).status_code == 400
    assert api.post(url, {"room": room, "token": "yanlis"}, format="json").status_code == 400
    sonuc = api.post(url, {"room": room, "token": oneri["token"]}, format="json")
    assert sonuc.status_code == 200
    assert sonuc.json()["moved"] == len(oneri["moves"])
    assert sonuc.json()["report"]["is_valid"] is True


@pytest.mark.django_db
def test_uygulanan_onerinin_tersi_onerilmez() -> None:
    """Uzaklık önerisi tek oturanı azaltır; program ardından tersini önermemelidir."""
    session = _oturum()
    room = ExamSessionRoom.objects.get(session=session).room_id
    for seed in range(1, 40):
        services.distribute_session(session, seed=seed)
        oneri = services_suggestion.room_suggestion(session, room)
        if oneri is not None and oneri.result.after.alone < oneri.result.before.alone:
            break
    else:
        pytest.fail("tek oturanı azaltan uzaklık önerisi bulunamadı")
    services_suggestion.apply_room_suggestion(session, room_id=room, token=oneri.token)
    assert services_suggestion.room_suggestion(session, room) is None


@pytest.mark.django_db
def test_elle_duzenlenen_salona_oneri_yapilmaz(monkeypatch: pytest.MonkeyPatch) -> None:
    session, room = _eski_dagitim(monkeypatch, _oturum())
    assert services_suggestion.room_suggestion(session, room) is not None
    a, b = SeatAssignment.objects.filter(session=session)[:2]
    services.swap_seats(session, assignment_a_id=a.pk, assignment_b_id=b.pk)
    assert services_suggestion.room_suggestion(session, room) is None
