"""Mükerrer ders birleştirme — sınav/takvim/kapsam referansları (A3, 18.09.2026).

Çakışma grubu anahtarı ders kimliğini taşır (`"<course_id>:<level>"`); eskiden
birleştirme `ExamSessionCourse.course`'u durum kapısı olmadan taşıyor,
`SeatAssignment.conflict_group` eski kimlikte kalıyor ve kitapçık üretimi her
öğrenci için "soru dosyası eksik" diyordu. Takvim girdileri ve seçmeli şube
kapsamları ise hiç taşınmıyor, silinmiş derse bakan yetim kayıt oluyordu.
"""

from __future__ import annotations

from datetime import date, time

import pytest
from django.core.exceptions import ValidationError

from apps.dersler import services
from apps.dersler.models import (
    Course,
    CourseEnrollment,
    CourseSectionOffering,
    CourseType,
    PendingElectiveChoice,
)
from apps.okul.models import ClassSection, SchoolConfig, Student
from apps.sinav import participants, services_calendar, services_exemption
from apps.sinav import services as sinav_services
from apps.sinav.models import (
    BookletRunStatus,
    ExamAttendanceRecord,
    ExamCalendarEntry,
    ExamSession,
    ExamSessionStatus,
    MakeupPlan,
    MakeupPlanItem,
    ParticipantType,
    SeatAssignment,
)
from apps.sinav.tests.oturum_yardim import aktif_yil, ders, donem, oturum, salon, sube

pytestmark = pytest.mark.django_db


def _dagitilmis(kopya: Course, *, canonical: Course | None = None) -> ExamSession:
    """Kopya dersle (istenirse kanonikle birlikte) dağıtılmış 9+10 oturumu."""
    sube(9, "A", students=3, start_no=101)
    sube(10, "A", students=3, start_no=201)
    session = oturum()
    sinav_services.add_session_course(
        session, course_id=kopya.pk, participant_type=ParticipantType.LEVEL, level=9
    )
    other = canonical or ders("Fizik", levels=[10])
    sinav_services.add_session_course(
        session, course_id=other.pk, participant_type=ParticipantType.LEVEL, level=10
    )
    sinav_services.set_session_rooms(session, [{"room_id": salon("D-201").pk}])
    session, _result, report = sinav_services.distribute_session(session, seed=5)
    assert report.is_valid
    return session


def test_dagitilmis_oturumda_grup_anahtari_da_tasinir() -> None:
    kopya = ders("Seçmeli Coğrafya", levels=[9])
    kanonik = ders("Coğrafya", levels=[9, 10])
    session = _dagitilmis(kopya)
    assert SeatAssignment.objects.filter(session=session, conflict_group=f"{kopya.pk}:9").exists()

    sonuc = services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    assert sonuc["exams"] == 1 and sonuc["dropped_exams"] == 0
    keys = set(
        SeatAssignment.objects.filter(session=session).values_list("conflict_group", flat=True)
    )
    assert f"{kanonik.pk}:9" in keys and not any(k.startswith(f"{kopya.pk}:") for k in keys)
    # Asıl belirti: kitapçık üretimi "soru dosyası eksik" demez — anahtarlar eşleşir.
    from apps.sinav.tests.test_booklets import _question_pdf

    for sc in session.courses.all():
        sinav_services.upload_question_document(sc, file_bytes=_question_pdf(1))
    run = sinav_services.request_booklet_run(session)
    assert run.status == BookletRunStatus.COMPLETED


def test_iki_ders_ayni_dagitilmis_oturumdaysa_reddedilir() -> None:
    kopya = ders("Seçmeli Coğrafya", levels=[9])
    kanonik = ders("Coğrafya", levels=[9, 10])
    session = _dagitilmis(kopya, canonical=kanonik)
    assert session.status == ExamSessionStatus.DISTRIBUTED

    with pytest.raises(ValidationError, match="aynı oturumda birlikte"):
        services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)
    # Ret hiçbir şeye dokunmaz: kopya canlı, yerleşim anahtarları yerinde.
    assert Course.objects.filter(pk=kopya.pk).exists()
    assert SeatAssignment.objects.filter(session=session, conflict_group=f"{kopya.pk}:9").exists()


def test_taslak_oturumda_cakisan_satir_duser_bayrak_kardese_uyar() -> None:
    kopya = ders("Seçmeli Coğrafya", levels=[9, 10])
    kanonik = ders("Coğrafya", levels=[9, 10])
    session = oturum()
    sinav_services.add_session_course(
        session,
        course_id=kanonik.pk,
        participant_type=ParticipantType.LEVEL,
        level=9,
        shared_booklet=True,
    )
    for level in (9, 10):
        sinav_services.add_session_course(
            session, course_id=kopya.pk, participant_type=ParticipantType.LEVEL, level=level
        )

    sonuc = services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    assert sonuc["exams"] == 1 and sonuc["dropped_exams"] == 1  # 9 çakıştı, 10 taşındı
    rows = list(session.courses.order_by("level"))
    assert [(r.course_id, r.level) for r in rows] == [(kanonik.pk, 9), (kanonik.pk, 10)]
    assert all(r.shared_booklet for r in rows), "taşınan satır kardeşin bayrağını almalı"


def test_takvim_girdisi_ve_secmeli_kapsami_tasinir() -> None:
    yil = aktif_yil()
    section = sube(11, "A")
    kopya = ders("Seçmeli Mantık", levels=[11], course_type=CourseType.ELECTIVE)
    kanonik = ders("Mantık", levels=[11], course_type=CourseType.ELECTIVE)
    services.set_course_sections(
        course_id=kopya.pk,
        school_year_id=yil.pk,
        offerings=[{"level": 11, "section_ids": [section.pk]}],
    )
    calendar = services_calendar.create_exam_calendar(
        semester_id=donem(yil).pk,
        round=3,  # 3. turda havuz tohumlanmaz — girdi elle eklenir
        start_date=date(2026, 11, 2),
        end_date=date(2026, 11, 13),
    )
    entry = services_calendar.add_calendar_entry(calendar=calendar, course_id=kopya.pk, level=11)

    sonuc = services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    assert sonuc["calendar_entries"] == 1 and sonuc["offerings"] == 1
    entry.refresh_from_db()
    assert entry.course_id == kanonik.pk
    offering = CourseSectionOffering.objects.get(course=kanonik, school_year=yil, level=11)
    assert offering.section_ids == [section.pk]
    assert not ExamCalendarEntry.objects.filter(course=kopya).exists()


# ---------------------------------------------------------------------------
# Öğrenciye bağlı kayıtlar (23.12.2026)
# ---------------------------------------------------------------------------


def _katilimcilar(session: ExamSession) -> set[str]:
    return {p.student_number for p in participants.resolve_session(session).participants}


def _listeli_secmeli(ad: str, section: ClassSection, *numaralar: str) -> Course:
    ders_ = ders(ad, levels=[9], course_type=CourseType.ELECTIVE)
    services.set_section_enrollment(
        course_id=ders_.pk,
        school_year_id=section.school_year_id,
        section_id=section.pk,
        student_ids=[Student.objects.get(student_number=n).pk for n in numaralar],
    )
    return ders_


def test_secmeli_ogrenci_listesi_tasinir() -> None:
    """Liste eski derste kalınca şube "listesiz" sayılıyor ve tamamı sınava giriyordu."""
    section = sube(9, "A", students=4, start_no=101)
    kopya = _listeli_secmeli("Seçmeli Mantık", section, "101", "102")
    kanonik = ders("Mantık", levels=[9], course_type=CourseType.ELECTIVE)
    session = oturum()
    sinav_services.add_session_course(
        session,
        course_id=kopya.pk,
        participant_type=ParticipantType.SECTIONS,
        section_ids=[section.pk],
    )
    ogrenci = Student.objects.get(student_number="104")
    PendingElectiveChoice.objects.create(
        student=ogrenci,
        school_year=section.school_year,
        section=section,
        previous_course_ids=[kopya.pk],
    )

    sonuc = services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    assert sonuc["enrollments"] == 2
    assert _katilimcilar(session) == {"101", "102"}
    assert PendingElectiveChoice.objects.get().previous_course_ids == [kanonik.pk]


def test_iki_listede_de_olan_ogrenci_tek_satira_iner() -> None:
    section = sube(9, "A", students=4, start_no=101)
    kopya = _listeli_secmeli("Seçmeli Mantık", section, "101", "102")
    kanonik = _listeli_secmeli("Mantık", section, "102", "103")

    services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    satirlar = CourseEnrollment.all_objects.all()
    assert {r.course_id for r in satirlar} == {kanonik.pk}
    assert sorted(r.student.student_number for r in satirlar) == ["101", "102", "103"]


@pytest.mark.parametrize("listeli_kopya", [True, False])
def test_biri_listeli_digeri_subenin_tamamiysa_reddedilir(listeli_kopya: bool) -> None:
    section = sube(9, "A", students=4, start_no=101)
    listeli = _listeli_secmeli("Seçmeli Mantık", section, "101")
    tamami = ders("Mantık", levels=[9], course_type=CourseType.ELECTIVE)
    services.set_course_sections(
        course_id=tamami.pk,
        school_year_id=section.school_year_id,
        offerings=[{"level": 9, "section_ids": [section.pk]}],
    )
    kopya, kanonik = (listeli, tamami) if listeli_kopya else (tamami, listeli)

    with pytest.raises(ValidationError, match="şubenin tamamıyla okutuluyor: 9/A"):
        services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)
    assert Course.objects.filter(pk=kopya.pk).exists()
    assert CourseEnrollment.objects.get().course_id == listeli.pk


def test_listeli_secmeli_zorunlu_derse_birlestirilmez() -> None:
    section = sube(9, "A", students=2, start_no=101)
    kopya = _listeli_secmeli("Seçmeli Coğrafya", section, "101")
    with pytest.raises(ValidationError, match="zorunlu ders"):
        services.consolidate_duplicate_course(
            duplicate=kopya, canonical=ders("Coğrafya", levels=[9])
        )


def test_sinav_muafiyeti_tasinir_ve_yinelenmez() -> None:
    sube(9, "A", students=3, start_no=101)
    kopya = ders("Yabancı Dil (Kopya)", levels=[9])
    kanonik = ders("Birinci Yabancı Dil", levels=[9])
    session = oturum()
    sinav_services.add_session_course(
        session, course_id=kopya.pk, participant_type=ParticipantType.LEVEL, level=9
    )
    services_exemption.add_exemption("101", kopya.pk)
    services_exemption.add_exemption("102", kopya.pk)
    services_exemption.add_exemption("102", kanonik.pk)

    services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    assert _katilimcilar(session) == {"103"}
    liste = services_exemption.exemption_list()
    assert [(r["student_number"], r["course_id"]) for r in liste] == [
        ("101", kanonik.pk),
        ("102", kanonik.pk),
    ]


def test_oyss_eslesmesi_asil_derse_doner() -> None:
    kopya = ders("Temel Matematik", levels=[9])
    kanonik = ders("Matematik", levels=[9])
    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK,
        oyss_settings={"single_period": 3, "courses": {"9:X": kopya.pk, "9:Y": 0}},
    )

    services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    assert SchoolConfig.load().oyss_settings == {
        "single_period": 3,
        "courses": {"9:X": kanonik.pk, "9:Y": 0},
    }


def _kalem(plan: MakeupPlan, course: Course, gun: int, **alanlar: object) -> MakeupPlanItem:
    kalem: MakeupPlanItem = MakeupPlanItem.objects.create(
        plan=plan,
        course=course,
        level=9,
        source_date=date(2026, 11, gun),
        source_time=time(10, 0),
        **alanlar,
    )
    return kalem


def _mazeret_plani() -> MakeupPlan:
    plan: MakeupPlan = MakeupPlan.objects.create(
        semester=donem(), name="Mazeret", start_date=date(2026, 11, 23), day_count=5
    )
    return plan


def test_mazeret_takvimi_sinavi_tasinir() -> None:
    kopya, kanonik = ders("Fizik (Kopya)", levels=[9]), ders("Fizik", levels=[9])
    kalem = _kalem(_mazeret_plani(), kopya, 4, placed_date=date(2026, 11, 23), period_no=2)

    services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    kalem.refresh_from_db()
    assert (kalem.course_id, kalem.period_no) == (kanonik.pk, 2)


def test_ayni_mazeret_takviminde_iki_kalem_birlesir_yerlesmisse_reddedilir() -> None:
    sube(9, "A", students=1, start_no=101)
    kopya, kanonik = ders("Fizik (Kopya)", levels=[9]), ders("Fizik", levels=[9])
    plan = _mazeret_plani()
    eski = _kalem(plan, kopya, 3, placed_date=date(2026, 11, 23), period_no=2)
    hedef = _kalem(plan, kanonik, 5)
    kayit = ExamAttendanceRecord.objects.create(
        session=oturum(),
        student=Student.objects.get(student_number="101"),
        student_number="101",
        full_name="AD SOYAD",
        class_label="9/A",
        room=salon("D-201"),
        seat_no=1,
        makeup_plan_item=eski,
    )

    with pytest.raises(ValidationError, match="aynı mazeret takviminde"):
        services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    eski.placed_date = eski.period_no = None
    eski.save()
    services.consolidate_duplicate_course(duplicate=kopya, canonical=kanonik)

    kayit.refresh_from_db()
    hedef.refresh_from_db()
    assert kayit.makeup_plan_item_id == hedef.pk
    assert hedef.source_date == date(2026, 11, 3)  # en erken asıl sınav
    assert list(MakeupPlanItem.objects.all()) == [hedef]
