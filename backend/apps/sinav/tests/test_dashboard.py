"""Genel Bakış ucu testleri (24.12.2026): bekleyen işler, yaklaşan sınavlar, okul sayıları.

Panel kural yazmaz, toplar; buradaki testler satırın NE ZAMAN çıktığını, sınavın iki kez
yazılmadığını ve yanıtın öğrenci kimliği taşımadığını kilitler.
"""

from __future__ import annotations

import json
from datetime import date, time
from typing import Any

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.dersler.models import CourseType, PendingElectiveChoice
from apps.dersler.services import set_course_sections, set_section_enrollment
from apps.okul.models import Student
from apps.sinav import services, services_dashboard
from apps.sinav import services_calendar as takvim
from apps.sinav import services_makeup_plan as plans
from apps.sinav.models import (
    ExamCalendar,
    ExamCalendarStatus,
    ExamSession,
    ExcuseStatus,
    SeatAssignment,
)
from apps.sinav.tests.oturum_yardim import (
    dagitilmis_oturum,
    ders,
    donem,
    oturum,
    salon,
    sube,
)

pytestmark = pytest.mark.django_db

BUGUN = date(2026, 11, 9)


@pytest.fixture(autouse=True)
def _bugun(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(timezone, "localdate", lambda: BUGUN)


def _isler(kind: str | None = None) -> list[dict[str, Any]]:
    tasks = services_dashboard.overview()["tasks"]
    return [t for t in tasks if kind is None or t["kind"] == kind]


def _takvim(**kwargs: Any) -> ExamCalendar:
    params: dict[str, Any] = {
        "semester_id": donem().pk,
        "round": 1,
        "start_date": date(2026, 11, 2),
        "end_date": date(2026, 11, 13),
    }
    return takvim.create_exam_calendar(**{**params, **kwargs})


def _girmedi(session: ExamSession, durum: str = ExcuseStatus.PENDING, sira: int = 0) -> None:
    koltuk = SeatAssignment.objects.filter(session=session).order_by("pk")[sira]
    services.mark_absent(session, seat_assignment_id=koltuk.pk, excuse_status=durum)


# ---------------------------------------------------------------------------
# İlk kurulum
# ---------------------------------------------------------------------------
def test_bos_kurulumda_ilk_adimlar_gorunur() -> None:
    yanit = APIClient().get("/api/v1/dashboard/")
    assert yanit.status_code == 200
    veri = yanit.json()
    assert [t["kind"] for t in veri["tasks"]] == ["setup_year", "setup_students", "setup_rooms"]
    assert veri["upcoming"] == []
    assert veri["semester_label"] == ""
    assert veri["counts"] == {"students": 0, "sections": 0, "personnel": 0, "rooms": 0}


def test_verisi_girilmis_okulda_siradaki_adim_takvimdir() -> None:
    donem()
    sube(9, "A", students=2)
    salon("D-201")
    assert [t["kind"] for t in _isler()] == ["setup_calendar"]


def test_is_kalmayinca_liste_bostur() -> None:
    sube(9, "A", students=2)
    salon("D-201")
    takvim_ = _takvim()
    ExamCalendar.objects.filter(pk=takvim_.pk).update(status=ExamCalendarStatus.APPROVED)
    assert _isler() == []


# ---------------------------------------------------------------------------
# Mazeret
# ---------------------------------------------------------------------------
def test_mazeret_satirlari_suresi_gecen_bekleyen_ve_alinmayani_ayirir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = services.approve_session(dagitilmis_oturum(exam_date=date(2026, 11, 9)))
    _girmedi(session)
    _girmedi(session, ExcuseStatus.EXCUSED, sira=1)
    assert _isler("absence_pending")[0]["title"].startswith("1 mazeret kaydı")
    assert _isler("absence_overdue") == []
    assert _isler("makeup_waiting")[0]["title"].startswith("1 mazeretli kayıt")

    monkeypatch.setattr(timezone, "localdate", lambda: date(2026, 11, 17))
    assert _isler("absence_pending") == []
    # Süresi geçen iş listenin başındadır (kurulum adımı kalmamışsa).
    isler = [t for t in _isler() if t["tone"] != "setup"]
    assert isler[0]["kind"] == "absence_overdue"


def test_mazeret_takvimi_taslakken_ve_oturumsuzken_is_uretir() -> None:
    session = services.approve_session(dagitilmis_oturum(exam_date=date(2026, 11, 6)))
    _girmedi(session, ExcuseStatus.EXCUSED)
    plan = plans.create_plan(
        semester_id=donem().pk,
        name="Kasım Mazeret Takvimi",
        start_date=date(2026, 11, 16),
        day_count=2,
    )
    assert _isler("makeup_plan_draft")[0]["title"] == "Kasım Mazeret Takvimi onaylanmadı"
    assert _isler("makeup_waiting") == []  # takvime alınan kayıt ayrıca iş sayılmaz

    plan = plans.approve_plan(plan)
    assert "1 sınav saatinin" in _isler("makeup_plan_sessions")[0]["title"]
    gun = next(g for g in services_dashboard.overview()["upcoming"] if g["date"] >= "2026-11-16")
    assert gun["items"][0]["kind"] == "makeup_plan"

    plans.create_sessions(plan)
    assert _isler("makeup_plan_sessions") == []
    turler = [i["kind"] for g in services_dashboard.overview()["upcoming"] for i in g["items"]]
    assert turler == ["session"]  # aynı sınav iki kez yazılmaz


# ---------------------------------------------------------------------------
# Oturum
# ---------------------------------------------------------------------------
def test_oturum_isleri_durumuna_ve_tarihine_gore() -> None:
    taslak = oturum(name="Fizik Oturumu", exam_date=date(2026, 11, 10))
    dagitilmis = dagitilmis_oturum(name="Coğrafya Oturumu", exam_date=date(2026, 11, 11))
    gecmis = oturum(name="Eski Oturum", exam_date=date(2026, 11, 6))
    assert _isler("session_draft")[0]["title"] == "Fizik Oturumu dağıtılmadı"
    assert _isler("session_draft")[0]["target_id"] == taslak.pk
    assert "10.11.2026" in _isler("session_draft")[0]["detail"]
    assert _isler("session_distributed")[0]["target_id"] == dagitilmis.pk
    assert _isler("session_past")[0]["target_id"] == gecmis.pk

    services.approve_session(dagitilmis)
    assert _isler("session_distributed") == []


def test_cok_sayida_taslak_oturum_ozetlenir() -> None:
    for gun in range(10, 15):
        oturum(name=f"Oturum {gun}", exam_date=date(2026, 11, gun))
    for gun in (5, 6):
        oturum(name=f"Eski {gun}", exam_date=date(2026, 11, gun))
    assert [t["title"] for t in _isler("session_draft")] == [
        f"Oturum {g} dağıtılmadı" for g in (10, 11, 12)
    ]
    assert _isler("session_more")[0]["title"] == "2 oturum daha dağıtılmadı"
    gecmis = _isler("session_past")
    assert len(gecmis) == 1
    assert gecmis[0]["target_id"] is None


# ---------------------------------------------------------------------------
# Takvim ve Bakanlık sınavları
# ---------------------------------------------------------------------------
def test_subesi_girilmemis_secmeli_oyss_sinavi_is_uretir() -> None:
    s11 = sube(11, "A", students=2)
    kimya = ders("Seçmeli Kimya", levels=[11], course_type=CourseType.ELECTIVE)
    # 2. yazılı: Kimya 07.01.2027 — bugünden sonra.
    cal = _takvim(round=2, start_date=date(2026, 12, 28), end_date=date(2027, 1, 8))
    is_ = _isler("elective_sections")
    assert is_[0]["title"] == "11. sınıf Seçmeli Kimya için şube girilmedi"

    set_course_sections(
        course_id=kimya.pk,
        school_year_id=donem().school_year_id,
        offerings=[{"level": 11, "section_ids": [s11.pk]}],
    )
    # Şube girildi ama takvim havuzuna alınmadı: iş artık takvim sayfasındadır.
    assert _isler("elective_sections") == []
    assert _isler("ministry_pending")[0]["target_id"] == cal.pk


def test_bitmis_takvim_is_sayilmaz_ve_onaya_sunulan_ayri_yazilir() -> None:
    sube(9, "A", students=2)
    cal = _takvim()
    assert _isler("calendar_draft")[0]["badge"] == "Taslak"
    ExamCalendar.objects.filter(pk=cal.pk).update(status=ExamCalendarStatus.SUBMITTED)
    assert _isler("calendar_draft")[0]["badge"] == "Onay bekliyor"
    ExamCalendar.objects.filter(pk=cal.pk).update(end_date=date(2026, 11, 6))
    assert _isler("calendar_draft") == []


def test_onayli_takvimde_oturumu_olmayan_yakin_sinav_sayilir() -> None:
    sube(9, "A", students=2)
    ders("Müzik", levels=[9])
    cal = _takvim()
    girdi = cal.entries.get(course__name="Müzik")
    takvim.place_entry(girdi, on_date=date(2026, 11, 12), period_no=3)
    ExamCalendar.objects.filter(pk=cal.pk).update(status=ExamCalendarStatus.APPROVED)
    cal.refresh_from_db()
    assert "1 sınavın oturumu" in _isler("calendar_sessions")[0]["title"]
    gun = services_dashboard.overview()["upcoming"][0]
    assert (gun["date"], gun["weekday_label"], gun["days_left"]) == ("2026-11-12", "Perşembe", 3)
    assert gun["items"][0]["title"] == "3. Ders"
    assert gun["items"][0]["courses"] == ["Müzik — 9. Sınıf"]
    assert gun["items"][0]["status_label"] == "Oturum yok"

    session = takvim.create_session_from_slot(cal, on_date=date(2026, 11, 12), period_no=3)
    assert _isler("calendar_sessions") == []
    (satir,) = services_dashboard.overview()["upcoming"][0]["items"]
    assert (satir["kind"], satir["target_id"]) == ("session", session.pk)

    # Silinen oturumun girdisi yeniden oturumsuz sayılır (soft-delete SET_NULL'ı tetiklemez).
    session.delete()
    assert len(_isler("calendar_sessions")) == 1


def test_kelebek_disi_sinav_icin_oturum_istenmez() -> None:
    sube(9, "A", students=2)
    ders("Müzik", levels=[9])
    cal = _takvim()
    girdi = cal.entries.get(course__name="Müzik")
    takvim.place_entry(girdi, on_date=date(2026, 11, 12), period_no=3)
    takvim.update_calendar_entry(girdi, is_butterfly=False)
    ExamCalendar.objects.filter(pk=cal.pk).update(status=ExamCalendarStatus.APPROVED)
    assert _isler("calendar_sessions") == []
    (satir,) = services_dashboard.overview()["upcoming"][0]["items"]
    assert satir["status_label"] == "Kendi sınıfında"


# ---------------------------------------------------------------------------
# Yaklaşan sınavlar
# ---------------------------------------------------------------------------
def test_yaklasan_sinavlar_bugunden_baslar_saat_sirasindadir_ve_sinirlidir() -> None:
    oturum(name="Dün", exam_date=date(2026, 11, 8))
    oturum(name="Bugün öğle", exam_date=BUGUN, start_time=time(13, 0))
    oturum(name="Bugün sabah", exam_date=BUGUN, start_time=time(9, 0))
    for gun in range(10, 17):
        oturum(name=f"Oturum {gun}", exam_date=date(2026, 11, gun))
    veri = services_dashboard.overview()
    assert [i["title"] for i in veri["upcoming"][0]["items"]] == ["Bugün sabah", "Bugün öğle"]
    assert veri["upcoming"][0]["days_left"] == 0
    assert len(veri["upcoming"]) == services_dashboard.UPCOMING_DAYS
    assert veri["upcoming_more_days"] == 5


# ---------------------------------------------------------------------------
# Ders satırı ve KVKK
# ---------------------------------------------------------------------------
def test_ayni_dersin_duzeyleri_tek_satirda_birlesir() -> None:
    satirlar = services_dashboard._course_lines(
        [("Fizik", 10), ("Fizik", 9), ("Tarih", 11), ("Fizik", 11), ("Kimya", None), ("Müzik", 0)]
    )
    assert satirlar == [
        "Fizik — 9., 10. ve 11. Sınıf",
        "Tarih — 11. Sınıf",
        "Kimya",
        "Müzik — Hazırlık",
    ]


def test_yanitta_ogrenci_adi_ve_numarasi_yok() -> None:
    session = services.approve_session(dagitilmis_oturum(exam_date=date(2026, 11, 9)))
    _girmedi(session)
    d = sube(10, "D", students=2, start_no=40177)
    ogr = list(Student.objects.filter(class_level=10, class_section="D"))
    ast = ders("Astronomi", levels=[10], course_type=CourseType.ELECTIVE)
    yil = donem().school_year_id
    set_section_enrollment(
        course_id=ast.pk, school_year_id=yil, section_id=d.pk, student_ids=[ogr[0].pk]
    )
    PendingElectiveChoice.objects.create(student=ogr[1], school_year_id=yil, section=d)

    yanit = APIClient().get("/api/v1/dashboard/")
    metin = json.dumps(yanit.json(), ensure_ascii=False)
    assert "1 öğrencinin seçmeli ders seçimi bekliyor" in metin
    assert "1 mazeret kaydı" in metin
    for s in Student.objects.all():
        assert s.last_name not in metin
        assert f'"{s.student_number}"' not in metin
    assert "40177" not in metin
    assert "40178" not in metin


def test_kayit_yazmaz(django_assert_max_num_queries: Any) -> None:
    dagitilmis_oturum(exam_date=date(2026, 11, 12))
    _takvim()
    once = ExamCalendar.objects.get().updated_at
    with django_assert_max_num_queries(120) as sorgular:
        services_dashboard.overview()
    assert not [
        q["sql"] for q in sorgular.captured_queries if q["sql"].split()[0] in {"INSERT", "UPDATE"}
    ]
    assert ExamCalendar.objects.get().updated_at == once
