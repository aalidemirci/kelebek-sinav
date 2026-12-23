"""Sınav muafiyeti (19.12.2026, kullanıcı kararları) — `services_exemption`.

Kararlar: kayıt gerekçesizdir (öğrenci + ders), kalıcıdır (bütün turlar, mazeret
dâhil), basılı bilgi YALNIZ idare özetindedir ve oturum ekranı SESSİZDİR. KVKK:
öğrenci bağı şifrelidir, satır katı silinir, serbest metin alanı yoktur.
Veriler uydurmadır.
"""

from __future__ import annotations

import io
from typing import Any

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.okul.models import Student
from apps.okul.services import persons
from apps.sinav import participants, services, services_exemption, services_individual
from apps.sinav.models import (
    ExamAttendanceRecord,
    ExamExemption,
    ExamSession,
    ParticipantType,
    SeatAssignment,
)
from apps.sinav.tests.oturum_yardim import ders, oturum, salon, sube
from apps.sinav.tests.test_booklets import PLAN_3X2_DOUBLE
from shared import crypto

pytestmark = pytest.mark.django_db

DIL = "Birinci Yabancı Dil"


def _pdf_text(pdf_bytes: bytes) -> str:
    pages = PdfReader(io.BytesIO(pdf_bytes)).pages
    return " ".join(" ".join(page.extract_text() or "" for page in pages).split())


def _taslak() -> tuple[ExamSession, Any, Any]:
    """9/A: 4 öğrenci yabancı dil (101-104), 10/A: 4 öğrenci fizik (201-204); taslak."""
    sube(9, "A", students=4, start_no=101)
    sube(10, "A", students=4, start_no=201)
    dil = ders(DIL, levels=[9, 10])
    fizik = ders("Fizik", levels=[10])
    session = oturum()
    services.add_session_course(
        session, course_id=dil.pk, participant_type=ParticipantType.LEVEL, level=9
    )
    services.add_session_course(
        session, course_id=fizik.pk, participant_type=ParticipantType.LEVEL, level=10
    )
    services.set_session_rooms(session, [{"room_id": salon("D-201", plan=PLAN_3X2_DOUBLE).pk}])
    return session, dil, fizik


def _pk(number: str) -> int:
    return int(Student.objects.get(student_number=number).pk)


def _katilimcilar(session: ExamSession) -> set[str]:
    return {p.student_number for p in participants.resolve_session(session).participants}


# ===========================================================================
# Model ve kayıt
# ===========================================================================


def test_modelde_yalniz_ogrenci_bagi_ve_ders_var() -> None:
    """KVKK md. 6: gerekçe/açıklama/tarih alanı EKLENMEZ — alan kümesi sabittir."""
    alanlar = {f.name for f in ExamExemption._meta.get_fields()}
    assert alanlar == {"id", "created_at", "updated_at", "deleted_at", "student_ref", "course"}
    assert str(ExamExemption(pk=3)) == "Sınav muafiyeti #3"


def test_ogrenci_bagi_veritabaninda_duz_metin_degil() -> None:
    """Parola açıkken bağ şifrelidir; düz FK olsaydı okul no ile eşlenirdi."""
    _session, dil, _ = _taslak()
    assert "student_ref" in {
        f.name for f in ExamExemption._meta.fields if isinstance(f, crypto.EncryptedCharField)
    }
    services_exemption.add_exemption("101", dil.pk)
    with connection.cursor() as cursor:
        cursor.execute("SELECT * FROM sinav_examexemption")
        sutunlar = [c[0] for c in cursor.description]
    assert "student_id" not in sutunlar


def test_ekle_listele_kaldir() -> None:
    _session, dil, fizik = _taslak()
    services_exemption.add_exemption(" 102 ", dil.pk)
    services_exemption.add_exemption("101", dil.pk)
    services_exemption.add_exemption("201", fizik.pk)

    liste = services_exemption.exemption_list()
    assert [(r["student_number"], r["course_name"]) for r in liste] == [
        ("101", DIL),
        ("102", DIL),
        ("201", "Fizik"),
    ]
    # Yanıt öğrenci pk'si taşımaz (kaldırma SATIR kimliğiyledir).
    assert "student_id" not in liste[0]

    services_exemption.remove_exemption(ExamExemption.objects.get(pk=liste[0]["id"]))
    assert len(services_exemption.exemption_list()) == 2
    # Katı silme: silinmişler dâhil yöneticide de iz yok.
    assert ExamExemption.all_objects.count() == 2


def test_ret_kapilari_ogrenci_adi_soylemez() -> None:
    _session, dil, fizik = _taslak()
    ogrenci = Student.objects.get(student_number="101")
    services_exemption.add_exemption("101", dil.pk)

    vakalar: list[tuple[str, int, str]] = [
        ("", dil.pk, "Okul numarası yazın"),
        ("999", dil.pk, "aktif öğrenci bulunamadı"),
        ("101", dil.pk, "zaten muaf"),
        ("101", fizik.pk, "sınıf düzeyinde okutulmuyor"),
        ("101", 987654, "Ders bulunamadı"),
    ]
    for numara, ders_id, beklenen in vakalar:
        with pytest.raises(ValidationError) as hata:
            services_exemption.add_exemption(numara, ders_id)
        metin = " ".join(hata.value.messages)
        assert beklenen in metin
        assert ogrenci.first_name not in metin and ogrenci.last_name not in metin


def test_sinavi_olmayan_derse_muafiyet_girilmez() -> None:
    from apps.dersler.models import CourseExamMode

    sube(9, "A", students=1, start_no=101)
    rehberlik = ders("Rehberlik", levels=[9], exam_mode=CourseExamMode.NONE)
    with pytest.raises(ValidationError, match="sınavı yok"):
        services_exemption.add_exemption("101", rehberlik.pk)
    assert rehberlik.pk not in {c["id"] for c in services_exemption.course_options()}


# ===========================================================================
# Katılımcı çözümü
# ===========================================================================


def test_muaf_ogrenci_katilimci_sayilmaz_ve_cozum_sessizdir() -> None:
    session, dil, _ = _taslak()
    once = participants.resolve_session(session)
    services_exemption.add_exemption("102", dil.pk)
    sonra = participants.resolve_session(session)

    assert _katilimcilar(session) == {"101", "103", "104", "201", "202", "203", "204"}
    assert [p.student_number for c in sonra.courses for p in c.exempt] == ["102"]
    # SESSİZ (kullanıcı kararı): muafiyet uyarı metni üretmez.
    assert sonra.warnings == once.warnings
    assert [c.warnings for c in sonra.courses] == [c.warnings for c in once.courses]


def test_muafiyet_yalniz_o_dersi_etkiler() -> None:
    session, _dil, fizik = _taslak()
    # 10. sınıf öğrencisi fizikten muaf; yabancı dil satırı (9. sınıf) etkilenmez.
    services_exemption.add_exemption("201", fizik.pk)
    assert _katilimcilar(session) == {"101", "102", "103", "104", "202", "203", "204"}


def test_sube_kapsaminda_da_duser() -> None:
    kayit = sube(9, "A", students=3, start_no=101)
    dil = ders(DIL, levels=[9])
    session = oturum()
    services.add_session_course(
        session,
        course_id=dil.pk,
        participant_type=ParticipantType.SECTIONS,
        section_ids=[kayit.pk],
    )
    services_exemption.add_exemption("103", dil.pk)
    assert _katilimcilar(session) == {"101", "102"}


def test_dagitimda_yer_almaz_ve_salon_evrakinda_izi_yok() -> None:
    session, dil, _ = _taslak()
    services_exemption.add_exemption("102", dil.pk)
    session, _sonuc, _rapor = services.distribute_session(session, seed=7)

    assert not SeatAssignment.objects.filter(session=session, student_id=_pk("102")).exists()
    assert SeatAssignment.objects.filter(session=session).exclude(student=None).count() == 7
    ogrenci = Student.objects.get(student_number="102")
    for code in ("r1", "r4", "r7", "r8"):
        metin = _pdf_text(services.render_session_report(session, code).content)
        assert "uaf" not in metin, code
        assert ogrenci.full_name not in metin, code
    # Dağıtım kaydı ve uyarıları da muafiyetten söz etmez (R8'e ve ekrana gider).
    session.refresh_from_db()
    assert "uaf" not in str(session.distribution_params)


def test_dagitimdan_sonra_girilen_muafiyet_yeniden_dagitim_ister() -> None:
    session, dil, _ = _taslak()
    session, _sonuc, _rapor = services.distribute_session(session, seed=7)
    services_exemption.add_exemption("102", dil.pk)

    sapma = participants.placement_drift(session, participants.resolve_session(session))
    assert sapma is not None and sapma.removed == 1 and sapma.added == 0
    assert "uaf" not in sapma.message()


def test_mazeret_sinavinda_da_katilimci_sayilmaz() -> None:
    """Kalıcı kayıt bütün turları kapsar: mazeret satırı da süzülür."""
    from apps.sinav import services_makeup
    from apps.sinav.models import ExcuseStatus

    session, dil, _ = _taslak()
    session, _sonuc, _rapor = services.distribute_session(session, seed=7)
    kayitlar = []
    for numara in ("101", "102"):
        koltuk = SeatAssignment.objects.get(session=session, student_id=_pk(numara))
        kayitlar.append(
            ExamAttendanceRecord.objects.create(
                session=session,
                room=koltuk.room,
                student_id=koltuk.student_id,
                student_number=numara,
                full_name=koltuk.full_name,
                class_label=koltuk.class_label,
                seat_no=koltuk.seat_no,
                excuse_status=ExcuseStatus.EXCUSED,
            )
        )
    mazeret = services_makeup.create_makeup_session(
        record_ids=[k.pk for k in kayitlar],
        name="Mazeret",
        exam_date=session.exam_date,
        start_time=session.start_time,
        duration_minutes=40,
    )
    assert _katilimcilar(mazeret) == {"101", "102"}
    services_exemption.add_exemption("102", dil.pk)
    assert _katilimcilar(mazeret) == {"101"}


# ===========================================================================
# İdare özeti
# ===========================================================================


def test_idare_ozeti_muaf_ogrenciyi_basar() -> None:
    session, dil, _ = _taslak()
    services_exemption.add_exemption("102", dil.pk)
    session, _sonuc, _rapor = services.distribute_session(session, seed=7)

    # Tedbirli/BEP'li öğrenci yokken de özet üretilir: bilgi yalnız buradadır.
    assert services_individual.summary_has_exempt(session) is True
    metin = _pdf_text(services_individual.render_iep_summary(session).content)
    assert "MUAFİYET NEDENİYLE BU SINAVA GİRMEYEN ÖĞRENCİLER" in metin
    assert "102" in metin and DIL in metin
    assert Student.objects.get(student_number="102").full_name in metin
    # Tedbir tablosu boşken başlığı basılmaz.
    assert "BEP KAPSAMINDAKİ ÖĞRENCİLER" not in metin


def test_sinava_oturmus_ogrenci_sonradan_muaf_olunca_ozete_girmez() -> None:
    session, dil, _ = _taslak()
    session, _sonuc, _rapor = services.distribute_session(session, seed=7)
    koltuk = SeatAssignment.objects.get(session=session, student_id=_pk("103"))
    ExamAttendanceRecord.objects.create(
        session=session,
        room=koltuk.room,
        student_id=koltuk.student_id,
        student_number="103",
        full_name=koltuk.full_name,
        class_label=koltuk.class_label,
        seat_no=koltuk.seat_no,
    )
    services_exemption.add_exemption("102", dil.pk)

    # 102 bu sınava girdi: "salona yerleştirilmemiştir" denemez.
    assert services_exemption.session_exempt_rows(session) == []
    assert services_individual.summary_has_exempt(session) is False
    # Yoklaması alınmış oturum yeniden dağıtılamaz; bant da bunu istemez.
    assert participants.placement_drift(session, participants.resolve_session(session)) is None


def test_idare_ozeti_muaf_yokken_bolumu_basmaz() -> None:
    session, _dil, _ = _taslak()
    services_individual.add_iep_student(_pk("101"))
    session, _sonuc, _rapor = services.distribute_session(session, seed=7)

    assert services_individual.summary_has_exempt(session) is False
    metin = _pdf_text(services_individual.render_iep_summary(session).content)
    assert "MUAFİYET" not in metin


# ===========================================================================
# Silme yolları (KVKK)
# ===========================================================================


def test_ayrilan_ogrencinin_muafiyeti_silinir() -> None:
    _session, dil, _ = _taslak()
    services_exemption.add_exemption("101", dil.pk)
    services_exemption.add_exemption("102", dil.pk)

    persons.delete_student(Student.objects.get(student_number="101"))
    assert ExamExemption.all_objects.count() == 1

    # Kancaya uğramadan pasifleşen öğrenci okumada temizlenir.
    Student.objects.filter(student_number="102").update(status="LEFT")
    assert services_exemption.exemption_list() == []
    assert ExamExemption.all_objects.count() == 0


def test_cozulemeyen_bag_atlanir_silinmez() -> None:
    _session, dil, _ = _taslak()
    ExamExemption.objects.create(student_ref="çözülemedi", course=dil)
    assert services_exemption.exemption_index() == {}
    assert services_exemption.purge_stale() == 0
    assert ExamExemption.all_objects.count() == 1


def test_tum_kayitlari_sil_muafiyetleri_de_siler() -> None:
    _session, dil, _ = _taslak()
    services_exemption.add_exemption("101", dil.pk)
    sonuc = services_individual.delete_all()
    assert sonuc["exemptions"] == 1
    assert ExamExemption.all_objects.count() == 0


# ===========================================================================
# API
# ===========================================================================


def test_api_listele_ekle_kaldir() -> None:
    _session, dil, _ = _taslak()
    client = APIClient()

    bos = client.get("/api/v1/exam-exemptions/").json()
    assert bos["results"] == [] and dil.pk in {c["id"] for c in bos["courses"]}

    ekle = client.post(
        "/api/v1/exam-exemptions/", {"student_number": "101", "course_id": dil.pk}, format="json"
    )
    assert ekle.status_code == 201, ekle.json()
    satir_id = ekle.json()["id"]

    tekrar = client.post(
        "/api/v1/exam-exemptions/", {"student_number": "101", "course_id": dil.pk}, format="json"
    )
    assert tekrar.status_code == 400
    assert "zaten muaf" in tekrar.json()["message"]

    eksik = client.post("/api/v1/exam-exemptions/", {"student_number": "101"}, format="json")
    assert eksik.status_code == 400

    satirlar = client.get("/api/v1/exam-exemptions/").json()["results"]
    assert [r["id"] for r in satirlar] == [satir_id]

    assert client.delete(f"/api/v1/exam-exemptions/{satir_id}/").status_code == 204
    assert client.delete(f"/api/v1/exam-exemptions/{satir_id}/").status_code == 404
    assert client.get("/api/v1/exam-exemptions/").json()["results"] == []


def test_api_oturum_paneli_yalniz_ozetin_indirilebildigini_soyler() -> None:
    """Oturum ekranı muafiyeti göstermez: yanıt sayı ya da kimlik taşımaz."""
    session, dil, _ = _taslak()
    services_exemption.add_exemption("102", dil.pk)
    client = APIClient()
    url = f"/api/v1/iep-students/session/?session={session.pk}"

    assert client.get(url).json() == {"rows": [], "summary_available": False}  # taslak
    services.distribute_session(session, seed=7)
    assert client.get(url).json() == {"rows": [], "summary_available": True}
