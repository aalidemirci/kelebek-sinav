"""F6 sınav takvimi testleri — OYS takvim çekirdeğinin KS kabulü.

Kapı (tasarım §12 F6): PENCERE HESABI senaryoları (ayın son Pazartesisi + 11
gün; dönem sınırına kırpma; tur 3 = son iki hafta) + ÖĞRENCİ-BAZLI GÜNLÜK
LİMİT senaryoları (3. sınav = uyarı, ≥4 = sert hata; kayıt verisi olmayan
ders seviyenin tamamı — konservatif düşüş, risk #4). Ek: durum makinesi +
damgalar (B12/risk #10), slot→oturum, havuz doldurma, tek A4 PDF + TASLAK
filigranı + TR duman. Ek (30.08.2026): hazırlayan makam ayrımı (üst makam
sınav gününe okul sınavı = uyarı), düzenlenebilir dipnot ve imza bloğunun
seçilen zümrelerden üretimi (B7 revizyonu). Ek (01.10.2026): tek A4 düzeni — tipik okulun
takvimi tek sayfaya sığar, sığmayan takvim gün bölünmeden ikinci sayfaya akar.
"""

from __future__ import annotations

import importlib
import io
import re
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from django.apps import apps as django_apps
from django.core.exceptions import ValidationError
from django.utils import timezone
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.dersler.models import CourseExamMode, CourseType
from apps.okul.models import (
    ClassSection,
    EducationModel,
    Personnel,
    SchoolConfig,
    SchoolTerm,
    Shift,
    SubjectDepartment,
)
from apps.okul.services import sections
from apps.okul.services import setup as setup_service
from apps.sinav import services as sinav_services
from apps.sinav import services_calendar as takvim
from apps.sinav.models import (
    ExamAuthority,
    ExamCalendar,
    ExamCalendarEntry,
    ExamCalendarStatus,
    ExamSession,
    ExamSessionStatus,
)
from apps.sinav.tests.oturum_yardim import aktif_yil, ders, donem, salon, sube

pytestmark = pytest.mark.django_db

TURKCE_DUMAN = "ĞÜŞİÖÇ ığüşiöç"


def _duz(metin: str) -> str:
    """PDF metnini tek boşluklu düz metne indirger (sarılan satır karşılaştırmayı bozmasın)."""
    return " ".join(metin.split())


def _guz(start: date = date(2026, 9, 8), end: date = date(2027, 1, 15)) -> SimpleNamespace:
    """Pencere hesabı için saf dönem nesnesi (DB gerekmez — duck typing)."""
    return SimpleNamespace(sequence=1, start_date=start, end_date=end)


def _bahar(start: date = date(2027, 2, 8), end: date = date(2027, 6, 30)) -> SimpleNamespace:
    return SimpleNamespace(sequence=2, start_date=start, end_date=end)


# ===========================================================================
# Pencere hesabı (F6 kapısı) — Ölçme ve Değ. Yön. md. 5/1-ç
# ===========================================================================


def test_statutory_window_guz_turlari() -> None:
    """1D1S Ekim, 1D2S Aralık — ayın son Pazartesisi + 11 gün."""
    # Ekim 2026'nın son Pazartesisi 26'sı; +11 gün = 6 Kasım.
    assert takvim.statutory_window(_guz(), 1) == (date(2026, 10, 26), date(2026, 11, 6))
    # Aralık 2026'nın son Pazartesisi 28'i; +11 gün = 8 Ocak 2027 (dönem içinde).
    assert takvim.statutory_window(_guz(), 2) == (date(2026, 12, 28), date(2027, 1, 8))


def test_statutory_window_bahar_turlari() -> None:
    """2D1S Mart, 2D2S Mayıs — yıl dönemin KENDİ yılından (start_date.year)."""
    assert takvim.statutory_window(_bahar(), 1) == (date(2027, 3, 29), date(2027, 4, 9))
    assert takvim.statutory_window(_bahar(), 2) == (date(2027, 5, 31), date(2027, 6, 11))


def test_statutory_window_donem_sonuna_kirpilir() -> None:
    """Pencere dönem bitişini aşarsa bitişe kırpılır."""
    guz = _guz(end=date(2027, 1, 4))  # 8 Ocak penceresinden önce biter
    start, end = takvim.statutory_window(guz, 2)
    assert start == date(2026, 12, 28) and end == date(2027, 1, 4)


def test_statutory_window_ters_cevrilirse_donem_basina_duser() -> None:
    """Kırpma pencereyi ters çevirirse başlangıç dönem başı + 11 gün olur."""
    kisa = _guz(start=date(2026, 9, 8), end=date(2026, 10, 20))  # Ekim penceresinden önce biter
    start, end = takvim.statutory_window(kisa, 1)
    assert start == date(2026, 9, 8)
    assert end == date(2026, 9, 19)  # start + 11 gün (dönem bitişinden küçük)


def test_statutory_window_tur3_son_iki_hafta() -> None:
    """Tur 3'ün statutory penceresi yok — dönemin son iki haftası (elle düzenlenir)."""
    guz = _guz()
    start, end = takvim.statutory_window(guz, 3)
    assert end == guz.end_date
    assert start == date(2027, 1, 2)  # end - 13 gün
    assert (end - start).days == 13


# ===========================================================================
# Ön tanımlı takvim üretimi + havuz
# ===========================================================================


def _iki_donem() -> tuple[SchoolTerm, SchoolTerm]:
    """Aktif yıl + güz (sequence 1) ve bahar (sequence 2) dönemleri."""
    yil = aktif_yil()
    guz = donem(yil, sequence=1)
    bahar: SchoolTerm | None = SchoolTerm.objects.filter(school_year=yil, sequence=2).first()
    if bahar is None:
        bahar = SchoolTerm.objects.create(
            school_year=yil,
            sequence=2,
            start_date=date(2027, 2, 8),
            end_date=date(2027, 6, 30),
        )
    return guz, bahar


def test_generate_default_calendars_idempotent() -> None:
    """2 dönem × 2 tur = 4 taslak takvim; ikinci çağrı hiçbir şey üretmez."""
    yil = aktif_yil()
    _iki_donem()
    created = takvim.generate_default_calendars(school_year_id=yil.pk)
    assert len(created) == 4
    assert {(c.semester.sequence, c.round) for c in created} == {
        (1, 1),
        (1, 2),
        (2, 1),
        (2, 2),
    }
    assert all(c.status == ExamCalendarStatus.DRAFT for c in created)
    assert all(c.description_text == takvim.DEFAULT_CALENDAR_DESCRIPTION for c in created)
    # Tur 3 hiç üretilmez; idempotentlik.
    assert takvim.generate_default_calendars(school_year_id=yil.pk) == []
    assert ExamCalendar.objects.count() == 4


def _takvim(round_: int = 1, semester: SchoolTerm | None = None) -> ExamCalendar:
    """Takvim kurucusu — pencere sabit, tur değişken (tohumlama testleri için)."""
    guz = semester or _iki_donem()[0]
    return takvim.create_exam_calendar(
        semester_id=guz.pk,
        round=round_,
        start_date=date(2026, 10, 26),
        end_date=date(2026, 11, 6),
    )


def test_fill_pool_katalogdan_ogrencili_seviyelerle() -> None:
    """Havuz = ZORUNLU+YAZILI katalog × (ders seviyeleri ∩ öğrencisi olan seviyeler)."""
    guz, _ = _iki_donem()
    sube(9, "A", students=2, start_no=101)  # yalnız 9. seviyede öğrenci var
    course = ders("Coğrafya", levels=[9, 10])
    # Takvim yaratılırken havuz zaten tohumlanır; buradaki çağrı tohumun
    # İDEMPOTENT olduğunu ve süzgecin aynı çifti verdiğini gösterir.
    calendar = _takvim(round_=1, semester=guz)
    result = takvim.fill_calendar_pool(calendar)
    labels = result["existed"]
    assert result["created"] == []
    assert any("Coğrafya" in etiket and "9. Sınıf" in etiket for etiket in labels)
    assert not any("10. Sınıf" in etiket for etiket in labels)  # 10'da öğrenci yok
    assert ExamCalendarEntry.objects.filter(calendar=calendar, course=course, level=9).exists()


def test_fill_pool_yalniz_zorunlu_ve_yazili_dersleri_ceker() -> None:
    """Seçmeli · uygulama sınavı · sınavsız dersler otomatik havuza GİRMEZ.

    Kullanıcı geri bildirimi (31.08.2026): tüm katalog basılınca idareci
    ~175 satırdan ~30'a inene dek tek tek siliyordu. Süzgeç artık
    (COMMON, WRITTEN) ikilisidir; kalanlar seçim diyaloğundan ya da elle
    ekleme formundan gelir.
    """
    guz, _ = _iki_donem()
    sube(9, "A", students=2, start_no=101)
    ders("Matematik", levels=[9])  # zorunlu + yazılı → havuza girer
    ders("Astronomi ve Uzay Bilimleri", levels=[9], course_type=CourseType.ELECTIVE)
    ders("Beden Eğitimi ve Spor", levels=[9], exam_mode=CourseExamMode.PRACTICE)
    ders("Rehberlik ve Yönlendirme", levels=[9], exam_mode=CourseExamMode.NONE)

    calendar = _takvim(round_=1, semester=guz)
    adlar = set(
        ExamCalendarEntry.objects.filter(calendar=calendar).values_list("course__name", flat=True)
    )
    assert adlar == {"Matematik"}


def test_takvim_yaratilinca_havuz_tohumlanir_tur3_bos_kalir() -> None:
    """Round 1/2 havuzu kendiliğinden dolar; round 3 (elle doldurulan) BOŞ kalır."""
    guz, bahar = _iki_donem()
    sube(9, "A", students=2, start_no=101)
    ders("Matematik", levels=[9])

    birinci = _takvim(round_=1, semester=guz)
    assert ExamCalendarEntry.objects.filter(calendar=birinci).count() == 1

    ucuncu = _takvim(round_=3, semester=guz)
    assert ExamCalendarEntry.objects.filter(calendar=ucuncu).count() == 0
    assert bahar.pk is not None


def test_tohumlama_hatasi_takvim_yaratmayi_dusurmez(monkeypatch: pytest.MonkeyPatch) -> None:
    """Havuz tohumlama bir KOLAYLIKTIR: patlarsa takvim yine yaratılır (hata yutulur)."""
    guz, _ = _iki_donem()
    sube(9, "A", students=2, start_no=101)
    ders("Matematik", levels=[9])

    def _patla(_calendar: ExamCalendar) -> dict[str, object]:
        raise ValidationError("tohumlama patladı")

    monkeypatch.setattr(takvim, "fill_calendar_pool", _patla)
    calendar = _takvim(round_=1, semester=guz)
    assert calendar.pk is not None and calendar.status == ExamCalendarStatus.DRAFT
    assert ExamCalendarEntry.objects.filter(calendar=calendar).count() == 0


def test_fill_pool_round3_reddedilir() -> None:
    guz, _ = _iki_donem()
    calendar = takvim.create_exam_calendar(
        semester_id=guz.pk, round=3, start_date=date(2027, 1, 2), end_date=date(2027, 1, 15)
    )
    with pytest.raises(ValidationError, match="elle doldurulur"):
        takvim.fill_calendar_pool(calendar)


# ===========================================================================
# Öğrenci-bazlı günlük limit (F6 kapısı) — ÖDY md. 5/1-k, YUSY md. 5/1-s esası
# ===========================================================================


def _havuzlu_takvim(course_count: int = 4) -> ExamCalendar:
    """9. seviyede öğrencili, `course_count` dersli taslak takvim."""
    guz, _ = _iki_donem()
    sube(9, "A", students=3, start_no=101)
    calendar = takvim.create_exam_calendar(
        semester_id=guz.pk, round=1, start_date=date(2026, 10, 26), end_date=date(2026, 11, 6)
    )
    for i in range(course_count):
        course = ders(f"Ders {i + 1}", levels=[9])
        takvim.add_calendar_entry(calendar=calendar, course_id=course.pk, level=9)
    return calendar


def test_gunluk_limit_uc_sinav_uyari_dort_sert_hata() -> None:
    """Aynı gün 3. sınav uyarı verir (yerleşir); 4. sınav SERT reddedilir.

    KS v1'de ders kayıt verisi yok → her ders 'seviyenin tamamını kapsar'
    sayılır (konservatif düşüş) ve yük o günkü ders sayısıdır.
    """
    calendar = _havuzlu_takvim(course_count=4)
    entries = list(ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"))
    gun = date(2026, 10, 27)

    r1 = takvim.place_entry(entries[0], on_date=gun, period_no=1)
    r2 = takvim.place_entry(entries[1], on_date=gun, period_no=2)
    assert r1.warnings == [] and r2.warnings == []

    r3 = takvim.place_entry(entries[2], on_date=gun, period_no=3)
    # Dayanak depoda metni bulunan düzenlemelerdir (kılavuzla aynı atıf).
    assert any("3. sınav" in w and "Yönetmeliği md. 5" in w for w in r3.warnings)
    entries[2].refresh_from_db()
    assert entries[2].placed_date == gun  # uyarıyla YERLEŞİR, engellenmez

    with pytest.raises(ValidationError, match="4 sınava"):
        takvim.place_entry(entries[3], on_date=gun, period_no=4)
    entries[3].refresh_from_db()
    assert entries[3].placed_date is None  # sert hata — yerleşmedi


def test_gunluk_limit_farkli_gunler_serbest() -> None:
    calendar = _havuzlu_takvim(course_count=4)
    entries = list(ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"))
    for i, entry in enumerate(entries):
        result = takvim.place_entry(entry, on_date=date(2026, 10, 26 + i), period_no=1)
        assert result.warnings == [] or all("3. sınav" not in w for w in result.warnings)


def test_calendar_validation_dort_sinav_hata_uretir() -> None:
    """Takvim geneli doğrulama: ≥4 sınavlık gün errors'a düşer (grid/onay bandı)."""
    calendar = _havuzlu_takvim(course_count=4)
    gun = date(2026, 10, 27)
    # place_entry 4.'yü engeller — doğrulamanın kendi başına yakaladığını görmek
    # için yerleşim ORM ile kurulur (bozuk veri senaryosu).
    for i, entry in enumerate(ExamCalendarEntry.objects.filter(calendar=calendar)):
        entry.placed_date = gun
        entry.period_no = i + 1
        entry.save(update_fields=["placed_date", "period_no"])
    validation = takvim.calendar_validation(calendar)
    assert any("4 sınav" in e and "üst sınır" in e for e in validation["errors"])


def test_hafta_sonu_ve_aralik_disi_uyarilari() -> None:
    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.filter(calendar=calendar).first()
    assert entry is not None
    cumartesi = date(2026, 10, 31)
    result = takvim.place_entry(entry, on_date=cumartesi, period_no=1)
    assert any("hafta sonu" in w for w in result.warnings)
    disari = takvim.place_entry(entry, on_date=date(2026, 11, 20), period_no=1)
    assert any("takvim aralığı dışında" in w for w in disari.warnings)
    with pytest.raises(ValidationError, match="listede tanımlı değil"):
        takvim.place_entry(entry, on_date=cumartesi, period_no=99)


# ===========================================================================
# Durum makinesi + damgalar (B12, risk #10)
# ===========================================================================


def test_onay_akisi_damgalari() -> None:
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, principal_name="Örnek MÜDÜR")
    calendar = _havuzlu_takvim(course_count=1)

    calendar = takvim.submit_calendar(calendar)
    assert calendar.status == ExamCalendarStatus.SUBMITTED
    assert calendar.submitted_at is not None

    calendar = takvim.approve_calendar(calendar)
    assert calendar.status == ExamCalendarStatus.APPROVED
    assert calendar.approved_by_name == "Örnek MÜDÜR"  # boş ad → müdür damgası
    assert calendar.approved_at is not None

    # Onaylı takvim düzenlenemez (taslak kilidi).
    with pytest.raises(ValidationError, match="taslak"):
        takvim.update_exam_calendar(calendar, name="Yeni Ad")

    # Yeniden açma damgaları SİLMEZ (tarihçe — OYS ile birebir).
    calendar = takvim.reopen_calendar(calendar)
    assert calendar.status == ExamCalendarStatus.DRAFT
    assert calendar.approved_by_name == "Örnek MÜDÜR" and calendar.approved_at is not None


# ===========================================================================
# Slot → oturum üretimi
# ===========================================================================


def _onayli_yerlesik_takvim() -> tuple[ExamCalendar, date]:
    """2 dersi aynı slota yerleşik ONAYLI takvim (9. seviye, şube derslikli).

    İki ders AYRIK şube kapsamlıdır (9/A ile 9/B): aynı gün + saate kapsamı
    kesişen iki sınav artık konamaz (aynı öğrenci iki sınava aynı anda giremez).
    Kelebek slotun birden çok ders taşıması bu kurguyla korunur — gerçek
    karşılığı "9/A Almanca, 9/B Fransızca aynı saatte".
    """
    calendar = _havuzlu_takvim(course_count=2)
    salon("9-A Dersliği")
    a = ClassSection.objects.get(class_level=9, class_section="A")
    b = sube(9, "B", students=2, start_no=201)
    gun = date(2026, 10, 27)
    for entry, kapsam in zip(
        ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"), (a, b), strict=True
    ):
        takvim.update_calendar_entry(entry, participant_type="SECTIONS", section_ids=[kapsam.pk])
        takvim.place_entry(entry, on_date=gun, period_no=1)
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)
    return calendar, gun


def test_create_session_from_slot() -> None:
    calendar, gun = _onayli_yerlesik_takvim()
    session = takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)

    assert session.status == ExamSessionStatus.DRAFT
    assert session.exam_date == gun
    assert session.start_time == time(8, 30)  # varsayılan ders saati listesi (B6)
    assert "1. Ders" in session.name and calendar.name in session.name
    assert session.courses.count() == 2
    assert set(session.courses.values_list("level", flat=True)) == {9}
    # Girdiler oturuma bağlandı; ikinci üretim reddedilir.
    assert ExamCalendarEntry.objects.filter(calendar=calendar, session=session).count() == 2
    with pytest.raises(ValidationError, match="zaten oturumlu"):
        takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)


def test_silinen_oturumun_girdisi_kilitli_kalmaz() -> None:
    """A4: slottan üretilen TASLAK oturum silinince girdi takvimde kilitlenmez.

    `session` FK'sı SET_NULL'dır ama soft-delete onu tetiklemez: `session_id` ölü
    oturumu göstermeye devam eder. Eskiden havuza alma ve silme yalnız
    `session_id is not None` baktığı için ikisi de 400 veriyor, ızgara ve liste
    ölü kimlikle "oturumlu" rozeti basıyordu.
    """
    calendar, gun = _onayli_yerlesik_takvim()
    session = takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)
    sinav_services.remove_exam_session(session)
    takvim.reopen_calendar(calendar)
    entry = ExamCalendarEntry.objects.filter(calendar=calendar).order_by("pk").first()
    assert entry is not None and entry.session_id == session.pk  # ölü bağ duruyor

    # Izgara ve liste ölü bağı "oturumsuz" gösterir.
    grid = takvim.calendar_grid(calendar)
    cells = [cell for group in grid["cells"].values() for cell in group]
    assert cells and all(cell["session_id"] is None for cell in cells)
    listed = APIClient().get(f"/api/v1/exam-calendars/{calendar.pk}/entries/")
    assert listed.status_code == 200
    assert all(row["session"] is None for row in listed.data["results"])

    # Havuza alma ölü bağı temizler; silme de artık mümkündür.
    entry = takvim.unplace_entry(entry)
    assert entry.session_id is None and entry.placed_date is None
    takvim.remove_calendar_entry(entry)
    assert not ExamCalendarEntry.objects.filter(pk=entry.pk).exists()


def test_create_session_yalniz_onayli_takvimden() -> None:
    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.filter(calendar=calendar).first()
    assert entry is not None
    gun = date(2026, 10, 27)
    takvim.place_entry(entry, on_date=gun, period_no=1)
    with pytest.raises(ValidationError, match="ONAYLANMIŞ"):
        takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)


def test_kelebek_degil_girdi_oturuma_girmez() -> None:
    calendar, gun = _onayli_yerlesik_takvim()
    takvim.reopen_calendar(calendar)
    kd_ders = ders("Beden Eğitimi", levels=[9])
    c = sube(9, "C", students=1, start_no=301)
    kd = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=kd_ders.pk,
        level=9,
        is_butterfly=False,
        participant_type="SECTIONS",
        section_ids=[c.pk],
    )
    takvim.place_entry(kd, on_date=gun, period_no=1)
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)

    session = takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)
    assert session.courses.count() == 2  # kelebek-değil hariç
    kd.refresh_from_db()
    assert kd.session_id is None


def test_uzun_takvim_adi_kirpilir() -> None:
    calendar, gun = _onayli_yerlesik_takvim()
    ExamCalendar.objects.filter(pk=calendar.pk).update(name="Ç" * 120)
    calendar.refresh_from_db()
    session = takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)
    assert len(session.name) <= 120
    assert "…" in session.name


# ===========================================================================
# Izgara + PDF (tek A4 sığdırma, TASLAK filigranı, TR duman)
# ===========================================================================


def test_calendar_grid_hucre_anahtari_sozlesmesi() -> None:
    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.filter(calendar=calendar).first()
    assert entry is not None
    gun = date(2026, 10, 27)
    takvim.place_entry(entry, on_date=gun, period_no=2)
    grid = takvim.calendar_grid(calendar)
    key = f"{gun.isoformat()}|2|9"  # "<iso_tarih>|<period_no>|<level>" — FE+PDF ortak
    assert key in grid["cells"] and grid["cells"][key][0]["entry_id"] == entry.pk
    assert grid["periods"][0] == {
        "no": 1,
        "name": "1. Ders",
        "start": "08:30",
        "is_exam_period": True,  # ayar boşken tüm saatler sınava açıktır
    }
    assert any(d["is_weekend"] for d in grid["days"])  # aralıkta hafta sonu işaretli


def test_takvim_pdf_yatay_taslak_filigrani_ve_tr_duman() -> None:
    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK,
        school_name=f"{TURKCE_DUMAN} Anadolu Lisesi",
        district="Beşiktaş",
        principal_name="Örnek MÜDÜR",
    )
    calendar = _havuzlu_takvim(course_count=2)
    gun = date(2026, 10, 27)
    for saat, entry in enumerate(
        ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"), start=1
    ):
        takvim.place_entry(entry, on_date=gun, period_no=saat)

    taslak_pdf = takvim.render_calendar_pdf(calendar)
    assert taslak_pdf.startswith(b"%PDF")
    reader = PdfReader(io.BytesIO(taslak_pdf))
    page = reader.pages[0]
    # Küçük takvim ilk (rahat, YATAY) düzene sığar: genişlik > yükseklik (~842×595 pt).
    assert float(page.mediabox.width) > float(page.mediabox.height)
    assert len(reader.pages) == 1
    # İmza şeridinde görev satırı dar hücrede SARAR — karşılaştırma satır
    # sonlarından bağımsız yapılır (test_reports emsali).
    text = _duz("\n".join(p.extract_text() or "" for p in reader.pages))
    assert "TASLAK" in text  # onaysız PDF filigranlı
    eksik = [h for h in TURKCE_DUMAN if h != " " and h not in text]
    assert not eksik, f"Takvim PDF'inde Türkçe glif kaybı: {eksik}"
    # Antet resmî yazışma usulüyle: kurum satırı TÜRKÇE büyük harf (tr_upper —
    # i→İ), birim satırı "<Okul Adı> Müdürlüğü" tek satır (18.09.2026).
    assert "BEŞİKTAŞ KAYMAKAMLIĞI" in text
    assert "Anadolu Lisesi Müdürlüğü" in text
    # Zümre kataloğu boş: ders başına boş imza ARTIK basılmaz (01.10.2026 kararı) —
    # yalnız düzenleyen ve okul müdürü imzalar.
    assert "Zümre Başkanı" not in text
    assert "Okul Zümre Başkanı" not in text  # mevzuatta olmayan, hiç dolmayan slot kalktı
    assert "Düzenleyen — Müdür Yardımcısı" in text
    assert "· 08:30" in text  # ders saatinin başlangıcı satır başlığında
    assert "…… / …… / 20……" in text  # onaysız takvimde boş tarih çizgisi

    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)
    onayli_pdf = takvim.render_calendar_pdf(calendar)
    onayli_text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(onayli_pdf)).pages)
    assert "TASLAK" not in onayli_text


# ===========================================================================
# Süreç takip
# ===========================================================================


def test_track_mark_ve_matris() -> None:
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, principal_name="Örnek MÜDÜR")
    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.filter(calendar=calendar).first()
    assert entry is not None
    item = takvim.create_track_item(name="Soru teslimi", description="CA + kitapçık")

    mark = takvim.set_track_mark(entry=entry, item=item, status="DONE", note="teslim alındı")
    assert mark is not None and mark.marked_by_name == "Örnek MÜDÜR"

    # note=None mevcut notu KORUR (OYS Tur 644 sözleşmesi).
    mark = takvim.set_track_mark(entry=entry, item=item, status="NOT_APPLICABLE")
    assert mark is not None and mark.note == "teslim alındı"

    matrix = takvim.track_matrix(calendar)
    assert [i["name"] for i in matrix["items"]] == ["Soru teslimi"]
    hucre = matrix["rows"][0]["cells"][0]
    assert hucre["status"] == "NOT_APPLICABLE" and hucre["marked_by_name"] == "Örnek MÜDÜR"

    # status=None işareti kaldırır (soft-delete).
    assert takvim.set_track_mark(entry=entry, item=item, status=None) is None
    matrix = takvim.track_matrix(calendar)
    assert matrix["rows"][0]["cells"][0]["status"] is None


# ===========================================================================
# API uçları (duman)
# ===========================================================================


def test_api_takvim_akisi() -> None:
    guz, _ = _iki_donem()
    sube(9, "A", students=2, start_no=101)
    client = APIClient()

    olustur = client.post(
        "/api/v1/exam-calendars/",
        {"semester": guz.pk, "round": 1, "start_date": "2026-10-26", "end_date": "2026-11-06"},
        format="json",
    )
    assert olustur.status_code == 201
    cal_id = olustur.data["id"]
    assert olustur.data["name"] == "1. Dönem 1. Sınav Takvimi"
    assert olustur.data["school_year_name"] == "2026-2027"

    # Ders takvimden SONRA yaratılır: takvim yaratılışında havuz zorunlu
    # derslerle kendiliğinden tohumlanıyor (bkz.
    # test_takvim_yaratilinca_havuz_tohumlanir_tur3_bos_kalir) — elle ekleme
    # yolu bu akışta ayrıca sınanmalı.
    course = ders("Coğrafya", levels=[9])
    ekle = client.post(
        f"/api/v1/exam-calendars/{cal_id}/entries/",
        {"course": course.pk, "level": 9},
        format="json",
    )
    assert ekle.status_code == 201
    assert ekle.data["participant_type"] == "LEVEL"
    assert ekle.data["participant_label"] == "Sınıf düzeyinin tamamı"
    entry_id = ekle.data["id"]
    listesi = client.get(f"/api/v1/exam-calendars/{cal_id}/entries/")
    assert listesi.status_code == 200 and len(listesi.data["results"]) == 1

    yerlestir = client.post(
        f"/api/v1/exam-calendar-entries/{entry_id}/place/",
        {"date": "2026-10-27", "period_no": 1},
        format="json",
    )
    assert yerlestir.status_code == 200 and yerlestir.data["warnings"] == []

    grid = client.get(f"/api/v1/exam-calendars/{cal_id}/grid/")
    assert grid.status_code == 200 and "2026-10-27|1|9" in grid.data["cells"]

    pdf = client.get(f"/api/v1/exam-calendars/{cal_id}/pdf/")
    assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"

    assert client.post(f"/api/v1/exam-calendars/{cal_id}/submit/").status_code == 200
    onay = client.post(f"/api/v1/exam-calendars/{cal_id}/approve/", {}, format="json")
    assert onay.status_code == 200 and onay.data["status"] == "APPROVED"

    uret = client.post(
        f"/api/v1/exam-calendars/{cal_id}/create-session/",
        {"date": "2026-10-27", "period_no": 1},
        format="json",
    )
    assert uret.status_code == 201 and uret.data["session_id"] > 0


# ===========================================================================
# Hazırlayan makam + dipnot + imza zümreleri (F6 eki)
# ===========================================================================


def test_hazirlayan_makam_varsayilan_okul_ve_gecersiz_deger_reddedilir() -> None:
    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.filter(calendar=calendar).first()
    assert entry is not None and entry.authority == ExamAuthority.SCHOOL

    with pytest.raises(ValidationError, match="hazırlayan makam"):
        takvim.update_calendar_entry(entry, authority="BELEDIYE")

    course = ders("İl Geneli Matematik", levels=[9])
    with pytest.raises(ValidationError, match="hazırlayan makam"):
        takvim.add_calendar_entry(
            calendar=calendar, course_id=course.pk, level=9, authority="BELEDIYE"
        )


def test_makam_izgara_hucresine_ve_uyariya_dusuyor() -> None:
    """Üst makam sınavı hücrede görünür; aynı güne okul sınavı UYARI üretir."""
    calendar = _havuzlu_takvim(course_count=2)
    entries = list(ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"))
    takvim.update_calendar_entry(entries[0], authority=ExamAuthority.MINISTRY)
    gun = date(2026, 10, 27)

    takvim.place_entry(entries[0], on_date=gun, period_no=1)
    grid = takvim.calendar_grid(calendar)
    assert grid["cells"][f"{gun.isoformat()}|1|9"][0]["authority"] == "MINISTRY"

    # Okul sınavı aynı güne konunca uyarı (YUSY md. 5) — yerleşir, engellenmez.
    sonuc = takvim.place_entry(entries[1], on_date=gun, period_no=2)
    assert any("üst makam" in w for w in sonuc.warnings)
    entries[1].refresh_from_db()
    assert entries[1].placed_date == gun
    # Aynı uyarı takvim doğrulamasının warnings kolunda da görünür.
    assert any("üst makam" in w for w in takvim.calendar_grid(calendar)["warnings"])


def test_dipnot_varsayilandan_kopyalanir_ve_duzenlenebilir() -> None:
    calendar = _havuzlu_takvim(course_count=1)
    assert calendar.footnote_text == takvim.DEFAULT_CALENDAR_FOOTNOTE
    assert "mazeret" in calendar.footnote_text and "kılavuz" in calendar.footnote_text

    takvim.update_exam_calendar(calendar, footnote_text="Kendi dipnotumuz.")
    calendar.refresh_from_db()
    assert calendar.footnote_text == "Kendi dipnotumuz."

    # Onaylı takvimde dipnot da kilitli (B12 — _ensure_draft tüm alanları kapsar).
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)
    with pytest.raises(ValidationError, match="taslak"):
        takvim.update_exam_calendar(calendar, footnote_text="Sonradan değişmez.")


def test_imza_blogu_secilen_zumrelerden_basilir() -> None:
    """Seçilen zümreler basılır; seçim yoksa KURULDAKİ zümrelerin tamamı (01.10.2026).

    Kullanıcı kararı ((a) seçeneği): B7'nin "modülsüz" yedek dalı — takvimdeki her
    dersten boş imza — kalktı; tipik okulda 26 imza yeri basıyor ("Psikoloji Zümre
    Başkanı" gibi gerçekte olmayan unvanlarla) ve takvimi tek A4'e sığdırmıyordu.
    Kurul dışına alınan zümre ("Kurulda" işaretsiz) yedek listeye girmez; katalog
    boşsa zümre imzası hiç basılmaz.
    """
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, principal_name="Örnek MÜDÜR")
    calendar = _havuzlu_takvim(course_count=1)

    def _pdf_metni() -> str:
        reader = PdfReader(io.BytesIO(takvim.render_calendar_pdf(calendar)))
        return _duz("\n".join(p.extract_text() or "" for p in reader.pages))

    # Katalog boş + seçim yok: dersten imza ÜRETİLMEZ; düzenleyen ve müdür kalır.
    bos = _pdf_metni()
    assert "Zümre Başkanı" not in bos
    assert "Düzenleyen — Müdür Yardımcısı" in bos and "Örnek MÜDÜR" in bos

    baskan = Personnel.objects.create(first_name="Ayşe", last_name="ÇELİK", branch="Coğrafya")
    sosyal = SubjectDepartment.objects.create(name="Sosyal Bilimler", head=baskan)
    SubjectDepartment.objects.create(name="Çevre Bilimleri")
    SubjectDepartment.objects.create(name="Rehberlik", is_board_member=False)

    # Seçim yok: kuruldaki zümrelerin TAMAMI, Türk alfabesi sırasıyla ('Ç' < 'S').
    yedek = takvim._calendar_signatures(calendar)
    assert [c["role"] for c in yedek["chairs"]] == [
        "Çevre Bilimleri Zümre Başkanı",
        "Sosyal Bilimler Zümre Başkanı",
    ]
    assert yedek["chairs"][1]["name"] == "Ayşe ÇELİK"
    metin = _pdf_metni()
    assert "Sosyal Bilimler Zümre Başkanı" in metin and "Ayşe ÇELİK" in metin
    assert "Rehberlik" not in metin  # kurul dışı zümre yedek listeye girmez
    assert "Ders 1 Zümre Başkanı" not in metin

    # Seçim varsa YALNIZ seçilenler.
    calendar.signatory_departments.set([sosyal])
    secili = takvim._calendar_signatures(calendar)
    assert secili["chairs"] == [{"name": "Ayşe ÇELİK", "role": "Sosyal Bilimler Zümre Başkanı"}]
    assert "Çevre Bilimleri" not in _pdf_metni()


def test_aralik_disindaki_sinav_pdften_dusmez_ve_uyari_kimlik_tasimaz() -> None:
    """Takvim aralığı daraltılınca dışarıda kalan sınav resmî evraktan SESSİZCE düşüyordu.

    01.10.2026: PDF o sınavı kendi tarihiyle basar; doğrulama uyarısı da iç kimlik
    ("Girdi #12") yerine ders ve düzeyi söyler (docs/sozluk.md).
    """
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, principal_name="Örnek MÜDÜR")
    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.filter(calendar=calendar).select_related("course").get()
    takvim.place_entry(entry, on_date=date(2026, 11, 6), period_no=2)
    takvim.update_exam_calendar(calendar, end_date=date(2026, 11, 3))  # sınav dışarıda kaldı

    uyarilar = takvim.calendar_validation(calendar)["warnings"]
    disari = [u for u in uyarilar if "takvim aralığı dışında" in u]
    assert disari, uyarilar
    assert "#" not in disari[0]
    assert entry.course.name in disari[0] and "06.11.2026" in disari[0]

    metin = _duz(
        "\n".join(
            p.extract_text() or ""
            for p in PdfReader(io.BytesIO(takvim.render_calendar_pdf(calendar))).pages
        )
    )
    assert "06.11.2026" in metin and entry.course.name in metin


def test_pdf_makam_etiketi_ve_dipnotu_basiyor() -> None:
    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK, school_name="Örnek Lisesi", principal_name="Örnek MÜDÜR"
    )
    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.filter(calendar=calendar).first()
    assert entry is not None
    takvim.update_calendar_entry(entry, authority=ExamAuthority.PROVINCIAL)
    takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=1)
    takvim.update_exam_calendar(calendar, footnote_text="Mazeret sınavları izleyen hafta yapılır.")

    reader = PdfReader(io.BytesIO(takvim.render_calendar_pdf(calendar)))
    metin = _duz("\n".join(p.extract_text() or "" for p in reader.pages))
    assert "İL MEM SINAVI" in metin
    assert "DİPNOT" in metin and "Mazeret sınavları izleyen hafta yapılır." in metin
    assert "2026-2027 EĞİTİM VE ÖĞRETİM YILI" in metin  # dönem üzerinden ders yılı


def test_api_makam_dipnot_ve_imza_zumresi_sozlesmesi() -> None:
    guz, _ = _iki_donem()
    sube(9, "A", students=2, start_no=101)
    zumre = SubjectDepartment.objects.create(name="Sosyal Bilimler")
    client = APIClient()

    olustur = client.post(
        "/api/v1/exam-calendars/",
        {"semester": guz.pk, "round": 1, "start_date": "2026-10-26", "end_date": "2026-11-06"},
        format="json",
    )
    cal_id = olustur.data["id"]
    assert olustur.data["footnote_text"] == takvim.DEFAULT_CALENDAR_FOOTNOTE

    # Ders takvimden sonra: otomatik tohumlama aynı çifti önceden eklemesin.
    course = ders("Coğrafya", levels=[9])
    ekle = client.post(
        f"/api/v1/exam-calendars/{cal_id}/entries/",
        {"course": course.pk, "level": 9, "authority": "DISTRICT"},
        format="json",
    )
    assert ekle.status_code == 201 and ekle.data["authority"] == "DISTRICT"

    guncelle = client.patch(
        f"/api/v1/exam-calendars/{cal_id}/",
        {"footnote_text": "Yeni dipnot.", "signatory_departments": [zumre.pk]},
        format="json",
    )
    assert guncelle.status_code == 200
    assert guncelle.data["footnote_text"] == "Yeni dipnot."
    assert guncelle.data["signatory_departments"] == [zumre.pk]
    assert guncelle.data["signatory_department_names"] == ["Sosyal Bilimler"]

    varsayilan = client.get("/api/v1/exam-calendars/default-footnote/")
    assert varsayilan.status_code == 200 and "mazeret" in varsayilan.data["text"]


def test_iki_ust_makam_sinavi_ayni_gunde_uyari_uretmez() -> None:
    """YUSY md. 5 yasağı OKUL–ÜST MAKAM çiftine ilişkin.

    İki Bakanlık/MEM sınavının aynı güne düşmesi maddenin konusu değildir —
    yerleştirme uyarısı ile doğrulama kolu bu noktada AYNI şeyi söylemelidir.
    """
    calendar = _havuzlu_takvim(course_count=2)
    entries = list(ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"))
    for entry in entries:
        takvim.update_calendar_entry(entry, authority=ExamAuthority.PROVINCIAL)
    gun = date(2026, 10, 27)

    takvim.place_entry(entries[0], on_date=gun, period_no=1)
    sonuc = takvim.place_entry(entries[1], on_date=gun, period_no=2)
    assert not any("üst makam" in w for w in sonuc.warnings)
    assert not any("üst makam" in w for w in takvim.calendar_grid(calendar)["warnings"])


def test_ayrilan_zumre_baskani_evrakta_basilmaz() -> None:
    """Personel silme SOFT'tur; ileri-FK süzgeç uygulamaz → ad elle elenir."""
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, principal_name="Örnek MÜDÜR")
    calendar = _havuzlu_takvim(course_count=1)
    baskan = Personnel.objects.create(first_name="Ayşe", last_name="ÇELİK")
    zumre = SubjectDepartment.objects.create(name="Sosyal Bilimler", head=baskan)
    calendar.signatory_departments.set([zumre])
    assert takvim._calendar_signatures(calendar)["chairs"][0]["name"] == "Ayşe ÇELİK"

    baskan.delete()  # okuldan ayrıldı (soft delete)
    imzalar = takvim._calendar_signatures(calendar)
    assert imzalar["chairs"] == [{"name": "", "role": "Sosyal Bilimler Zümre Başkanı"}]
    reader = PdfReader(io.BytesIO(takvim.render_calendar_pdf(calendar)))
    metin = _duz("\n".join(p.extract_text() or "" for p in reader.pages))
    assert "Sosyal Bilimler Zümre Başkanı" in metin and "Ayşe ÇELİK" not in metin


def test_cok_sayfali_takvim_gun_bolunmeden_akar() -> None:
    """Hiçbir düzene sığmayan takvim ikinci sayfaya GÜN BÖLÜNMEDEN akar.

    Tek A4 düzeninde (01.10.2026) tarih ve gün, günün ders saatlerini
    BİRLEŞTİREN hücrededir (rowspan) ve her gün kendi <tbody>'sidir. Grup
    sayfa sınırında bölünürse devam sayfasındaki ders saatleri tarih hücresi
    olmadan basılır — sınav resmî evrakta TARİHSİZ görünür (30.08.2026'da eski
    tek satırlık düzende ölçülen kusurun aynısı). `documents/base.html`in
    `.doc-table` kuralında bu koruma yoktur; kural bu yüzden şablondadır.

    Bölünmenin hangi güne denk geleceği sayfa aritmetiğine bağlı olduğundan
    koruma ŞABLON TARAMASIYLA da sabitlenir (`test_reports` emsali). Davranış
    tarafı: her sınav TAM BİR kez basılır ve devam sayfasında ilk sınavdan önce
    bir tarih vardır.
    """
    from pathlib import Path

    sablon = (Path(__file__).resolve().parents[3] / "templates/sinav/calendar_pdf.html").read_text(
        "utf-8"
    )
    for secici in (r"\.cal\s+tbody", r"\.cal\s+tr"):
        assert re.search(secici + r"\s*\{[^}]*break-inside:\s*avoid", sablon), (
            f"calendar_pdf.html'de `{secici} {{ break-inside: avoid }}` kuralı yok — "
            "uzun takvimde gün grubu sayfa sınırında bölünür."
        )

    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK, school_name="Örnek Lisesi", principal_name="Örnek MÜDÜR"
    )
    calendar = _havuzlu_takvim(course_count=0)
    for lvl in (10, 11, 12):
        sube(lvl, "A", students=1, start_no=lvl * 100)
    # Uzun ders adı dar sütunda üç satıra sarar — satırlar yükselir, tablo en
    # sıkı düzende de tek sayfayı aşar. Benzersiz belirteç TİRESİZDİR: tire
    # satır sonu fırsatıdır, sarılırsa metin aramasını bölerdi.
    belirtecler: list[str] = []
    for i in range(12):
        gun = date(2026, 10, 26) + timedelta(days=i)
        for lvl in (9, 10, 11, 12):
            for saat in (1, 2):
                belirtec = f"Deneme{i:02d}{lvl:02d}{saat}"
                belirtecler.append(belirtec)
                course = ders(
                    f"{belirtec} Uzun Adlı Sınav Dersi Sütunda Sarsın Diye Yazıldı",
                    levels=[lvl],
                )
                entry = takvim.add_calendar_entry(
                    calendar=calendar,
                    course_id=course.pk,
                    level=lvl,
                    authority=ExamAuthority.MINISTRY if saat == 1 else ExamAuthority.SCHOOL,
                )
                takvim.place_entry(entry, on_date=gun, period_no=saat)
    # İmza bloğu seçilen zümreden gelsin — yedek dal her ders için imza satırı basar.
    calendar.signatory_departments.set([SubjectDepartment.objects.create(name="Sosyal Bilimler")])

    sonuc = takvim.render_calendar_pdf_fitted(calendar)
    reader = PdfReader(io.BytesIO(sonuc.pdf))
    assert (
        sonuc.pages == len(reader.pages) >= 2
    ), "senaryo hiçbir düzene sığmamalı, aksi hâlde test bir şey ölçmez"
    metin = _duz("\n".join(p.extract_text() or "" for p in reader.pages))
    eksik = [b for b in belirtecler if metin.count(b) != 1]
    assert not eksik, f"Çok sayfalı takvimde bir kez basılmayan sınavlar: {eksik[:5]}"
    # Devam sayfalarında ilk sınavdan ÖNCE bir tarih basılmış olmalı (gün grubu
    # bölünmedi; bölünseydi sayfa tarihsiz ders saati satırıyla başlardı).
    tarih = re.compile(r"\d{2}\.\d{2}\.\d{4}")
    for sayfa_no, page in enumerate(reader.pages[1:], start=2):
        sayfa = _duz(page.extract_text() or "")
        ilk_sinav = sayfa.find("Deneme")
        if ilk_sinav < 0:
            continue  # tablo bitmiş (açıklama/imza sayfası)
        ilk_tarih = tarih.search(sayfa)
        assert ilk_tarih is not None and ilk_tarih.start() < ilk_sinav, (
            f"Sayfa {sayfa_no} tarihsiz bir ders saati satırıyla başlıyor (gün bölünmüş): "
            f"{sayfa[:160]!r}"
        )


#: Tipik bir Anadolu Lisesinin 1. dönem 1. sınavı (gerçek çizelge adlarıyla).
#: Düzey başına 11-15 yazılı sınav; 11-12. sınıfta seçmeliler. Sayfa bütçesi
#: testi GERÇEK uzunlukta adlarla koşar (`test_reports._GERCEK_DERSLER` emsali):
#: kısa fixture adları sarmayı gizler ve tek sayfa güvencesini boşa çıkarır.
_TIPIK_SINAVLAR: dict[int, tuple[str, ...]] = {
    9: (
        "Türk Dili ve Edebiyatı",
        "Tarih",
        "Sağlık Bilgisi ve Trafik Kültürü",
        "Matematik",
        "Kimya",
        "Fizik",
        "Din Kültürü ve Ahlak Bilgisi",
        "Coğrafya",
        "Biyoloji",
        "Birinci Yabancı Dil",
        "Bilişim Teknolojileri ve Yazılım",
        "Astronomi ve Uzay Bilimleri",
    ),
    10: (
        "Tarih",
        "Matematik",
        "Kimya",
        "Fizik",
        "Felsefe",
        "Din Kültürü ve Ahlak Bilgisi",
        "Coğrafya",
        "Biyoloji",
        "Türk Dili ve Edebiyatı",
        "Birinci Yabancı Dil",
        "Seçmeli İkinci Yabancı Dil",
    ),
    11: (
        "Seçmeli Fizik",
        "Seçmeli Coğrafya",
        "Seçmeli Biyoloji",
        "Psikoloji",
        "Mantık",
        "Türk Dili ve Edebiyatı",
        "Tarih",
        "Felsefe",
        "Din Kültürü ve Ahlak Bilgisi",
        "Birinci Yabancı Dil",
        "Seçmeli Türk Dili ve Edebiyatı",
        "Seçmeli Tarih",
        "Seçmeli Matematik",
        "Seçmeli Kimya",
        "Seçmeli İkinci Yabancı Dil",
    ),
    12: (
        "Seçmeli İkinci Yabancı Dil",
        "Seçmeli Fizik",
        "Seçmeli Coğrafya",
        "Seçmeli Biyoloji",
        "Psikoloji",
        "Çağdaş Türk ve Dünya Tarihi",
        "Türk Dili ve Edebiyatı",
        "T.C. İnkılap Tarihi ve Atatürkçülük",
        "Din Kültürü ve Ahlak Bilgisi",
        "Birinci Yabancı Dil",
        "Sosyoloji",
        "Seçmeli Türk Dili ve Edebiyatı",
        "Seçmeli Tarih",
        "Seçmeli Matematik",
        "Seçmeli Kimya",
    ),
}

#: On bir zümre — gerçek uzunlukta ad ve görev (imza şeridi iki satıra sarar).
_TIPIK_ZUMRELER: tuple[tuple[str, str, str], ...] = (
    ("Türk Dili ve Edebiyatı", "Ayşe", "KILIÇARSLAN"),
    ("Matematik", "Mehmet Emin", "ÇAĞLAYAN"),
    ("Fizik", "Zeynep", "ÖZTÜRKMEN"),
    ("Kimya", "Burak", "ŞAHİNOĞLU"),
    ("Biyoloji", "Elif Nur", "DEMİRCİOĞLU"),
    ("Tarih", "Mustafa", "AKGÜNDÜZ"),
    ("Coğrafya", "Gülşen", "YILDIRIMLI"),
    ("Felsefe", "Kemal", "ERDOĞDU"),
    ("Din Kültürü ve Ahlak Bilgisi", "Abdülkadir", "BÜYÜKKAYA"),
    ("Yabancı Diller", "Özge", "KARAOĞLU"),
    ("Bilişim Teknolojileri", "Serkan", "TUNÇBİLEK"),
)


def test_tipik_okulun_takvimi_tek_a4_sayfaya_sigar() -> None:
    """Kullanıcı isteği (01.10.2026): takvim "çok yer kaplıyordu"; tek A4 hedefi.

    Senaryo eski düzenin ÜÇ yatay sayfa bastığı tipik okuldur: dört düzey, iki
    hafta, 53 yazılı sınav (on beş tablo satırı), varsayılan sekiz maddelik
    açıklama + dipnot, on bir zümre başkanı + düzenleyen + UYGUNDUR. Dizim
    varyantlarından biri TEK sayfaya sığmalıdır; hangisinin seçildiği burada
    sabitlenmez (ölçüler `CalendarPdfFit`te ayarlanabilir kalsın).
    """
    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK,
        school_name="Örnek Anadolu Lisesi",
        district="Beşiktaş",
        principal_name="Hüseyin KARADAĞ",
    )
    calendar = _havuzlu_takvim(course_count=0)
    for lvl in (10, 11, 12):
        sube(lvl, "A", students=1, start_no=lvl * 100)
    # Takvim aralığının (26.10-06.11) on iş günü.
    gunler = [date(2026, 10, 26) + timedelta(days=g) for g in (0, 1, 2, 3, 4, 7, 8, 9, 10, 11)]
    for lvl, adlar in _TIPIK_SINAVLAR.items():
        for sira, ad in enumerate(adlar):
            course = ders(ad, levels=[9, 10, 11, 12])
            entry = takvim.add_calendar_entry(
                calendar=calendar,
                course_id=course.pk,
                level=lvl,
                # 10. sınıf Türk Dili ve Edebiyatı ülke geneli sınavdır (lejant da basılır).
                authority=ExamAuthority.MINISTRY
                if (lvl, ad) == (10, "Türk Dili ve Edebiyatı")
                else ExamAuthority.SCHOOL,
            )
            # İlk on sınav birer gün, kalanlar ilk günlerin 2. ders saatine.
            takvim.place_entry(entry, on_date=gunler[sira % 10], period_no=1 + sira // 10)
    zumreler = []
    for zumre, ad, soyad in _TIPIK_ZUMRELER:
        baskan = Personnel.objects.create(first_name=ad, last_name=soyad)
        zumreler.append(SubjectDepartment.objects.create(name=zumre, head=baskan))
    calendar.signatory_departments.set(zumreler)

    sonuc = takvim.render_calendar_pdf_fitted(calendar)

    assert sonuc.pages == 1, (
        f"tipik okulun takvimi {sonuc.pages} sayfa — tek A4 güvencesi bozuldu "
        f"(son denenen: {sonuc.fit.orientation} / {sonuc.fit.density})"
    )
    metin = _duz(PdfReader(io.BytesIO(sonuc.pdf)).pages[0].extract_text() or "")
    assert "Mehmet Emin ÇAĞLAYAN" in metin
    # pypdf "T"den sonra kerning boşluğu koyar ("T arihi") — T'siz sözcüklerle bakılır.
    assert "İnkılap" in metin and "Atatürkçülük" in metin
    assert "DİPNOT:" in metin and "UYGUNDUR" in metin


def test_aciklama_maddeleri_numara_ve_metin_olarak_ayrilir() -> None:
    """Numara yalnız dizgi için ayrılır (asılı girinti); boş satır düşer, metin aynen kalır."""
    maddeler = takvim._description_items(
        "1. Birinci madde.\n\n  2) İkinci madde metni.\nNumarasız not satırı\n10. Onuncu."
    )
    assert maddeler == [
        {"no": "1.", "text": "Birinci madde."},
        {"no": "2)", "text": "İkinci madde metni."},
        {"no": "", "text": "Numarasız not satırı"},
        {"no": "10.", "text": "Onuncu."},
    ]
    # Varsayılan metin sekiz numaralı maddedir; hiçbir madde kaybolmaz.
    varsayilan = takvim._description_items(takvim.DEFAULT_CALENDAR_DESCRIPTION)
    assert [m["no"] for m in varsayilan] == [f"{n}." for n in range(1, 9)]


def test_varsayilan_aciklama_konu_soru_dagilim_tablosunun_kaynagini_dogru_soyler() -> None:
    """ÖDY md. 5/1-f (14.11.2026): tabloyu Bakanlık yayımlar, yayımlamadığını il zümresi yapar."""
    ilk = str(takvim._description_items(takvim.DEFAULT_CALENDAR_DESCRIPTION)[0]["text"])
    assert "Bakanlıkça yayımlanan konu soru dağılım tablolarına" in ilk
    assert "il sınıf/alan zümrelerinin" in ilk
    assert "zümrelerce ilan edilen" not in ilk and "KSD" not in ilk


def test_imza_seridi_duzenleyeni_sona_koyar_ve_satirlari_tamamlar() -> None:
    zumre = [{"name": f"Ad {i}", "role": f"Zümre {i} Zümre Başkanı"} for i in range(5)]
    satirlar = takvim._sign_rows(zumre, "", 4)
    assert [len(s) for s in satirlar] == [4, 4]  # 5 zümre + düzenleyen = 6 → 4 + 2 (+2 boş)
    assert satirlar[1][1] == {"name": "", "role": "Düzenleyen — Müdür Yardımcısı"}
    assert satirlar[1][2:] == [None, None]
    # Zümre seçilmemiş ve takvimde ders yokken şerit yalnız düzenleyeni taşır.
    assert takvim._sign_rows([], "", 6) == [
        [{"name": "", "role": "Düzenleyen — Müdür Yardımcısı"}, None, None, None, None, None]
    ]


def test_ders_saati_sutunu_basilan_metne_gore_genisler() -> None:
    def gun(*etiketler: tuple[str, str]) -> list[dict[str, Any]]:
        return [
            {
                "period_cells": [
                    {"period": {"name": ad}, "time_label": saat} for ad, saat in etiketler
                ]
            }
        ]

    dar, dar_sarar = takvim._period_column(gun(("1. Ders", "")))
    saatli, saatli_sarar = takvim._period_column(gun(("1. Ders", "08:30"), ("10. Ders", "15:40")))
    vardiyali, vardiyali_sarar = takvim._period_column(
        gun(("3. Ders", "Sabah 10:10 / Öğleden sonra 15:00"))
    )
    assert float(dar) < float(saatli) < float(vardiyali) <= 10.5
    assert not dar_sarar and not saatli_sarar
    assert vardiyali_sarar  # vardiya adı tek satıra zorlanmaz, sütun sınırlı kalır


# ===========================================================================
# Katılımcı kapsamı + toplu ekleme + seçmeli seçim (31.08.2026 sadeleştirmesi)
# ===========================================================================


def _secmeli_takvim() -> tuple[ExamCalendar, int, int]:
    """9/A + 9/B şubeli takvim + bir SEÇMELİ yazılı ders → (takvim, ders_pk, 9/A pk)."""
    guz, _ = _iki_donem()
    a = sube(9, "A", students=2, start_no=101)
    sube(9, "B", students=3, start_no=201)
    calendar = _takvim(round_=1, semester=guz)
    secmeli = ders("Astronomi ve Uzay Bilimleri", levels=[9], course_type=CourseType.ELECTIVE)
    return calendar, secmeli.pk, a.pk


def test_sube_kapsami_kaydedilir_ve_baska_seviyenin_subesi_reddedilir() -> None:
    """SECTIONS kapsamı somut şube pk'leriyle yazılır; seviye dışı şube REDDEDİLİR."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    onbir = sube(11, "A", students=2, start_no=301)

    entry = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk, a_pk],  # yinelenen id sessizce teklenir
    )
    assert entry.participant_type == "SECTIONS" and entry.section_ids == [a_pk]

    # Başka seviyenin şubesi: Türkçe hata, girdi yazılmaz.
    baska = ders("Seçmeli Fizik", levels=[9], course_type=CourseType.ELECTIVE)
    with pytest.raises(ValidationError, match="düzeyinde değil"):
        takvim.add_calendar_entry(
            calendar=calendar,
            course_id=baska.pk,
            level=9,
            participant_type="SECTIONS",
            section_ids=[onbir.pk],
        )
    assert not ExamCalendarEntry.objects.filter(calendar=calendar, course=baska).exists()

    # Boş şube listesi de reddedilir (oturum tarafıyla aynı cümle).
    with pytest.raises(ValidationError, match="en az bir şube seçin"):
        takvim.add_calendar_entry(
            calendar=calendar,
            course_id=baska.pk,
            level=9,
            participant_type="SECTIONS",
            section_ids=[],
        )


def test_kapsam_guncellemesi_level_donusunde_sube_listesini_temizler() -> None:
    """Tip LEVEL'e döndürülünce eski şube seçimi kalıntı bırakmaz."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    entry = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk],
    )
    takvim.update_calendar_entry(entry, participant_type="LEVEL")
    entry.refresh_from_db()
    assert entry.participant_type == "LEVEL" and entry.section_ids == []

    with pytest.raises(ValidationError, match="Geçersiz katılımcı tipi"):
        takvim.update_calendar_entry(entry, participant_type="GROUPS")


def test_bulk_entries_idempotent_ve_reddedileni_raporlar() -> None:
    """Toplu ekleme: yeni → created, var olan → existed, geçersiz → skipped."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    ikinci = ders("Seçmeli Kimya", levels=[9], course_type=CourseType.ELECTIVE)
    onbir = sube(11, "A", students=2, start_no=301)

    sonuc = takvim.add_calendar_entries_bulk(
        calendar,
        [
            {
                "course_id": ders_pk,
                "level": 9,
                "participant_type": "SECTIONS",
                "section_ids": [a_pk],
            },
            {"course_id": ikinci.pk, "level": 9},
            # Ders 11. seviyede okutulmuyor → skipped (koşunun kalanı sürer).
            {
                "course_id": ikinci.pk,
                "level": 11,
                "participant_type": "SECTIONS",
                "section_ids": [onbir.pk],
            },
            {"level": 9},  # ders kimliği yok
        ],
    )
    assert len(sonuc["created"]) == 2
    assert sonuc["existed"] == []
    assert len(sonuc["skipped"]) == 2
    assert any("okutulmuyor" in s for s in sonuc["skipped"])
    assert any("ders ve seviye zorunlu" in s for s in sonuc["skipped"])

    # İdempotent: aynı kalemler ikinci koşuda existed'a düşer, hata üretmez.
    tekrar = takvim.add_calendar_entries_bulk(
        calendar,
        [
            {
                "course_id": ders_pk,
                "level": 9,
                "participant_type": "SECTIONS",
                "section_ids": [a_pk],
            },
            {"course_id": ikinci.pk, "level": 9},
        ],
    )
    assert tekrar["created"] == [] and len(tekrar["existed"]) == 2


def test_elective_options_in_pool_bayragi_ve_tr_siralama() -> None:
    """Seçmeli seçenekleri seviye bazlı gelir; havuzdaki ders işaretli, sıra TR."""
    guz, _ = _iki_donem()
    sube(9, "A", students=2, start_no=101)
    calendar = _takvim(round_=1, semester=guz)
    ders("Zooloji", levels=[9], course_type=CourseType.ELECTIVE)
    cince = ders("Çince", levels=[9], course_type=CourseType.ELECTIVE)
    ders("Sosyoloji", levels=[9], course_type=CourseType.ELECTIVE)
    ders("Matematik", levels=[9])  # ZORUNLU — seçmeli listesinde görünmemeli
    ders(
        "Görsel Sanatlar",
        levels=[9],
        course_type=CourseType.ELECTIVE,
        exam_mode=CourseExamMode.PRACTICE,
    )  # uygulama sınavı — seçmeli listesinde görünmemeli

    seviyeler = takvim.elective_pool_options(calendar)
    assert [s["value"] for s in seviyeler] == [9]
    assert seviyeler[0]["display_label"] == "9. Sınıf"
    adlar = [c["name"] for c in seviyeler[0]["courses"]]
    # TR alfabesi: Ç < S < Z (BINARY sırada 'Çince' Z'den sonraya düşerdi).
    assert adlar == ["Çince", "Sosyoloji", "Zooloji"]
    assert all(c["in_pool"] is False for c in seviyeler[0]["courses"])

    takvim.add_calendar_entry(calendar=calendar, course_id=cince.pk, level=9)
    guncel = takvim.elective_pool_options(calendar)[0]["courses"]
    assert [c["in_pool"] for c in guncel if c["name"] == "Çince"] == [True]


def test_create_session_from_slot_kapsami_tasir() -> None:
    """Havuzdaki şube kapsamı üretilen ExamSessionCourse'a AYNEN geçer."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    salon("9-A Dersliği")
    entry = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk],
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(entry, on_date=gun, period_no=1)
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)

    session = takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)
    sc = session.courses.get(course_id=ders_pk)
    assert sc.participant_type == "SECTIONS"
    assert sc.section_ids == [a_pk]
    assert sc.level == 9


def _kapsami_silinmis_onayli_takvim() -> tuple[ExamCalendar, date, ExamCalendarEntry, int]:
    """Onaylı takvim: aynı slotta sağlam bir ŞUBE girdisi + şubesi SİLİNMİŞ olan.

    İki girdinin kapsamı AYRIKTIR (9/B ile 9/A): kesişen kapsam aynı saate
    konamaz. Ölçülen davranış değişmedi — kapsamı silinen girdi atlanır,
    slottaki sağlam ders yine oturuma girer.
    """
    calendar, ders_pk, a_pk = _secmeli_takvim()
    salon("9-A Dersliği")
    b_pk = ClassSection.objects.get(class_level=9, class_section="B").pk
    seviye_dersi = ders("Matematik", levels=[9])
    seviye_girdisi = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=seviye_dersi.pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[b_pk],
    )
    sube_girdisi = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk],
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(seviye_girdisi, on_date=gun, period_no=1)
    takvim.place_entry(sube_girdisi, on_date=gun, period_no=1)
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)
    # Onaydan SONRA şube silinir (soft) — girdi artık düzenlenemez.
    sections.delete_class_section(ClassSection.objects.get(pk=a_pk))
    return calendar, gun, sube_girdisi, seviye_dersi.pk


def test_silinmis_sube_slotun_tamamini_kilitlemez() -> None:
    """Kapsamı silinmiş girdi ATLANIR; slottaki sağlam ders yine üretilir."""
    calendar, gun, sube_girdisi, seviye_ders_pk = _kapsami_silinmis_onayli_takvim()

    session = takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)

    assert [sc.course_id for sc in session.courses.all()] == [seviye_ders_pk]
    # Atlanan girdi oturuma BAĞLANMAZ: şube geri açılınca yeniden üretilebilir.
    sube_girdisi.refresh_from_db()
    assert sube_girdisi.session_id is None


def test_kapsami_tumuyle_silinmis_slotta_oksuz_oturum_kalmaz() -> None:
    """Tek girdi ve o da kapsamsızsa: Türkçe hata + geride ExamSession KALMAZ."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    salon("9-A Dersliği")
    entry = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk],
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(entry, on_date=gun, period_no=1)
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)
    sections.delete_class_section(ClassSection.objects.get(pk=a_pk))

    with pytest.raises(ValidationError, match="şube kapsamı silinmiş"):
        takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)
    assert ExamSession.objects.count() == 0
    entry.refresh_from_db()
    assert entry.session_id is None


def test_dogrulama_silinmis_kapsam_subesini_uyarir() -> None:
    """Kayıp şube sessizce düşmez: doğrulama kalıcı uyarı basar (önizleme 0 sayar)."""
    calendar, gun, sube_girdisi, _ = _kapsami_silinmis_onayli_takvim()

    uyarilar = takvim.calendar_validation(calendar)["warnings"]
    assert any("şube silinmiş" in u and "Astronomi ve Uzay Bilimleri" in u for u in uyarilar)
    # Uyarı ERRORS değildir — takvim bloklanmaz (idari düzeltme işi).
    assert takvim.calendar_validation(calendar)["errors"] == []
    assert takvim.entry_participant_preview(calendar)[sube_girdisi.pk]["student_count"] == 0


def test_katilimci_onizlemesi_sube_kapsamini_sayar() -> None:
    """SECTIONS girdide önizleme seçilen şubelerin öğrencisini sayar (seviyeyi DEĞİL)."""
    calendar, ders_pk, a_pk = _secmeli_takvim()  # 9/A: 2 öğrenci, 9/B: 3 öğrenci
    seviye_dersi = ders("Matematik", levels=[9])
    seviye_girdisi = takvim.add_calendar_entry(
        calendar=calendar, course_id=seviye_dersi.pk, level=9
    )
    sube_girdisi = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk],
    )

    onizleme = takvim.entry_participant_preview(calendar)
    assert onizleme[sube_girdisi.pk]["student_count"] == 2
    assert onizleme[sube_girdisi.pk]["whole"] is False
    assert onizleme[sube_girdisi.pk]["groups"] == ["9/A (2)"]
    # Seviye geneli girdi eski davranışta: seviyenin tamamı (2 + 3).
    assert onizleme[seviye_girdisi.pk]["student_count"] == 5
    assert onizleme[seviye_girdisi.pk]["whole"] is True


def test_izgara_hucresi_kapsam_etiketini_tasir() -> None:
    """Hücre ANAHTARI biçimi sabit; hücre sözlüğüne kapsam alanları eklendi (§3)."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    entry = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk],
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(entry, on_date=gun, period_no=1)

    grid = takvim.calendar_grid(calendar)
    hucre = grid["cells"][f"{gun.isoformat()}|1|9"][0]
    assert hucre["participant_type"] == "SECTIONS"
    assert hucre["section_ids"] == [a_pk]
    assert hucre["participant_label"] == "1 şube"
    assert [s["display_label"] for s in grid["levels"] if s["value"] == 9] == ["9. Sınıf"]


def test_api_toplu_ekleme_ve_secmeli_secenekleri() -> None:
    """Yeni uçlar: POST bulk-entries + GET elective-options (url_path çakışması yok)."""
    guz, _ = _iki_donem()
    a = sube(9, "A", students=2, start_no=101)
    client = APIClient()
    olustur = client.post(
        "/api/v1/exam-calendars/",
        {"semester": guz.pk, "round": 1, "start_date": "2026-10-26", "end_date": "2026-11-06"},
        format="json",
    )
    cal_id = olustur.data["id"]
    secmeli = ders("Çince", levels=[9], course_type=CourseType.ELECTIVE)

    secenekler = client.get(f"/api/v1/exam-calendars/{cal_id}/elective-options/")
    assert secenekler.status_code == 200
    assert secenekler.data["results"][0]["courses"][0]["name"] == "Çince"
    assert secenekler.data["results"][0]["courses"][0]["in_pool"] is False

    toplu = client.post(
        f"/api/v1/exam-calendars/{cal_id}/bulk-entries/",
        {
            "items": [
                {
                    "course_id": secmeli.pk,
                    "level": 9,
                    "participant_type": "SECTIONS",
                    "section_ids": [a.pk],
                }
            ]
        },
        format="json",
    )
    assert toplu.status_code == 200 and len(toplu.data["created"]) == 1

    listesi = client.get(f"/api/v1/exam-calendars/{cal_id}/entries/")
    satir = listesi.data["results"][0]
    assert satir["participant_type"] == "SECTIONS"
    assert satir["section_ids"] == [a.pk]
    assert satir["participant_label"] == "1 şube"

    # PATCH ile kapsam seviye geneline döner (şube listesi temizlenir).
    duzelt = client.patch(
        f"/api/v1/exam-calendar-entries/{satir['id']}/",
        {"participant_type": "LEVEL"},
        format="json",
    )
    assert duzelt.status_code == 200
    assert duzelt.data["participant_type"] == "LEVEL"
    assert duzelt.data["section_ids"] == []
    assert duzelt.data["participant_label"] == "Sınıf düzeyinin tamamı"

    # Boş liste ile SECTIONS reddi 400 (500 değil) — Türkçe mesaj servisten.
    hata = client.patch(
        f"/api/v1/exam-calendar-entries/{satir['id']}/",
        {"participant_type": "SECTIONS", "section_ids": []},
        format="json",
    )
    assert hata.status_code == 400


# ===========================================================================
# Otomatik yerleştirme + sabitleme + ders saati ayarı (03.09.2026, F6 eki-2)
# ===========================================================================

#: Tek koltuklu salon — kapasite aşımı senaryosu için (PLAN_8 taşmaz).
PLAN_1: dict[str, object] = {
    "grid": {"rows": 1, "cols": 1},
    "desks": [{"row": 0, "col": 0, "type": "SINGLE"}],
    "furniture": [],
}


def test_ayni_saate_kapsami_kesisen_iki_sinav_konamaz() -> None:
    """Aynı gün + saat + seviyede kapsam kesişimi SERT reddedilir (uyarı değil).

    Üç kanallı uyarı deseninin istisnasıdır: "zorunlu hâl takdiri" yorumu yok,
    öğrenci aynı anda iki salonda olamaz.
    """
    calendar = _havuzlu_takvim(course_count=2)
    birinci, ikinci = list(ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"))
    gun = date(2026, 10, 27)
    takvim.place_entry(birinci, on_date=gun, period_no=1)

    with pytest.raises(ValidationError, match="aynı anda giremez"):
        takvim.place_entry(ikinci, on_date=gun, period_no=1)

    takvim.place_entry(ikinci, on_date=gun, period_no=2)  # farklı saat serbest


def test_ayrik_sube_kapsamlari_ayni_saatte_yan_yana_durur() -> None:
    """9/A Almanca ile 9/B Fransızca aynı saatte yapılabilir (kapsam kesişmez)."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    b_pk = ClassSection.objects.get(class_level=9, class_section="B").pk
    ikinci_ders = ders("Fransızca", levels=[9], course_type=CourseType.ELECTIVE)
    a_girdisi = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk],
    )
    b_girdisi = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ikinci_ders.pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[b_pk],
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(a_girdisi, on_date=gun, period_no=1)
    takvim.place_entry(b_girdisi, on_date=gun, period_no=1)

    assert takvim.calendar_validation(calendar)["errors"] == []


def test_kapsam_sonradan_genisleyince_dogrulama_cakismayi_yakalar() -> None:
    """Yerleştirmeden SONRA kapsam kesişince çakışma doğrulamada görünür."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    b_pk = ClassSection.objects.get(class_level=9, class_section="B").pk
    ikinci_ders = ders("Fransızca", levels=[9], course_type=CourseType.ELECTIVE)
    a_girdisi = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ders_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[a_pk],
    )
    b_girdisi = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=ikinci_ders.pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[b_pk],
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(a_girdisi, on_date=gun, period_no=1)
    takvim.place_entry(b_girdisi, on_date=gun, period_no=1)
    takvim.update_calendar_entry(b_girdisi, section_ids=[a_pk, b_pk])

    hatalar = takvim.calendar_validation(calendar)["errors"]
    assert any("kapsamları kesişiyor" in h for h in hatalar)


# ===========================================================================
# Seçmeli ders öğrenci listesi (19.09.2026) — aynı şubede iki seçmeli aynı saatte
# ===========================================================================


def _din_secmelileri() -> tuple[ExamCalendar, int, list[int], int, int]:
    """9/A'da iki öğrenci; Kur'an-ı Kerim ve Peygamberimizin Hayatı (seçmeli, 9. sınıf)."""
    from apps.okul.models import Student

    calendar, _astro, a_pk = _secmeli_takvim()
    kk = ders("Kur'an-ı Kerim", levels=[9], course_type=CourseType.ELECTIVE)
    ph = ders("Peygamberimizin Hayatı", levels=[9], course_type=CourseType.ELECTIVE)
    ogr = list(
        Student.objects.filter(class_level=9, class_section="A")
        .order_by("student_number")
        .values_list("pk", flat=True)
    )
    return calendar, a_pk, ogr, kk.pk, ph.pk


def _liste(course_pk: int, section_pk: int, ids: list[int], *, kalan: int | None = None) -> None:
    from apps.dersler import services as ders_services

    ders_services.set_section_enrollment(
        course_id=course_pk,
        school_year_id=aktif_yil().pk,
        section_id=section_pk,
        student_ids=ids,
        complement_course_id=kalan,
    )


def _girdi(calendar: ExamCalendar, course_pk: int, section_pk: int) -> ExamCalendarEntry:
    return takvim.add_calendar_entry(
        calendar=calendar,
        course_id=course_pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[section_pk],
    )


def test_ayni_subede_ayrik_listeli_iki_secmeli_ayni_saate_konur() -> None:
    """9/A'nın bir grubu Kur'an-ı Kerim, kalanı Peygamberimizin Hayatı: aynı saat serbest."""
    calendar, a_pk, ogr, kk, ph = _din_secmelileri()
    _liste(kk, a_pk, ogr[:1], kalan=ph)
    g_kk, g_ph = _girdi(calendar, kk, a_pk), _girdi(calendar, ph, a_pk)
    gun = date(2026, 10, 27)

    takvim.place_entry(g_kk, on_date=gun, period_no=1)
    takvim.place_entry(g_ph, on_date=gun, period_no=1)

    assert takvim.calendar_validation(calendar)["errors"] == []
    # Izgara dipnotu listeyi sayar (şubenin tamamını değil).
    onizleme = takvim.entry_participant_preview(calendar)
    assert onizleme[g_kk.pk]["student_count"] == 1
    assert onizleme[g_ph.pk]["student_count"] == 1


def test_iki_dersi_birden_alan_ogrenci_ayni_saatte_sayiyla_reddedilir() -> None:
    calendar, a_pk, ogr, kk, ph = _din_secmelileri()
    _liste(kk, a_pk, ogr)
    _liste(ph, a_pk, ogr[1:])
    g_kk, g_ph = _girdi(calendar, kk, a_pk), _girdi(calendar, ph, a_pk)
    gun = date(2026, 10, 27)
    takvim.place_entry(g_kk, on_date=gun, period_no=1)

    # Metin "ortak" demez: MEB'de ortak sınav okul geneli sınavdır (docs/sozluk.md).
    with pytest.raises(ValidationError, match="1 öğrenci iki dersi de alıyor") as hata:
        takvim.place_entry(g_ph, on_date=gun, period_no=1)
    assert "ortak" not in str(hata.value)


def test_listesiz_sube_listeli_dersle_kesisir() -> None:
    """Listesiz şube 'şubenin tamamı'dır — öbür dersin listesini kapsar (ihtiyatlı)."""
    calendar, a_pk, ogr, kk, ph = _din_secmelileri()
    _liste(kk, a_pk, ogr[:1])
    g_kk, g_ph = _girdi(calendar, kk, a_pk), _girdi(calendar, ph, a_pk)
    gun = date(2026, 10, 27)
    takvim.place_entry(g_kk, on_date=gun, period_no=1)

    with pytest.raises(ValidationError, match="kapsamlar kesişiyor"):
        takvim.place_entry(g_ph, on_date=gun, period_no=1)


def test_liste_sonradan_kesisince_dogrulama_yakalar() -> None:
    """e-Okul yeniden aktarılıp listeler kesişirse yerleşik takvim hata verir."""
    calendar, a_pk, ogr, kk, ph = _din_secmelileri()
    _liste(kk, a_pk, ogr[:1], kalan=ph)
    g_kk, g_ph = _girdi(calendar, kk, a_pk), _girdi(calendar, ph, a_pk)
    gun = date(2026, 10, 27)
    takvim.place_entry(g_kk, on_date=gun, period_no=1)
    takvim.place_entry(g_ph, on_date=gun, period_no=1)

    _liste(kk, a_pk, ogr)  # artık iki öğrenci de Kur'an-ı Kerim'de, biri ikisinde birden

    hatalar = takvim.calendar_validation(calendar)["errors"]
    assert any("1 öğrenci iki dersi de alıyor" in h for h in hatalar)


def test_otomatik_yerlestirme_ayrik_listeleri_ayni_saate_koyabilir() -> None:
    """Tek sınav saatli takvimde iki seçmeli ancak aynı saate konarak yerleşir."""
    calendar, a_pk, ogr, kk, ph = _din_secmelileri()
    _liste(kk, a_pk, ogr[:1], kalan=ph)
    g_kk, g_ph = _girdi(calendar, kk, a_pk), _girdi(calendar, ph, a_pk)
    SchoolConfig.objects.update_or_create(
        pk=SchoolConfig.SINGLETON_PK, defaults={"exam_period_nos": [1]}
    )
    calendar.end_date = calendar.start_date  # tek gün × tek saat = tek slot
    calendar.save(update_fields=["end_date", "updated_at"])

    takvim.auto_place_entries(calendar)

    g_kk.refresh_from_db()
    g_ph.refresh_from_db()
    # 26.10.2026 pazartesidir: tek slot (o gün, 1. ders) — ikisi de oraya yerleşir.
    assert g_kk.placed_date == g_ph.placed_date == date(2026, 10, 26)
    assert g_kk.period_no == g_ph.period_no == 1


def test_gunluk_ders_saati_ayari_zil_cizelgesini_uzatir() -> None:
    """Meslek lisesinde gün 10 saat olabilir: varsayılan çizelge ayardan türer."""
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, daily_period_count=10)

    saatler = takvim.default_bell_schedule()

    assert len(saatler) == 10
    # İlk sekiz saat eski SABİT listeyle birebir aynı kalır (regresyon kilidi).
    assert saatler[0] == {"no": 1, "name": "1. Ders", "start": "08:30"}
    assert saatler[7] == {"no": 8, "name": "8. Ders", "start": "14:20"}
    assert saatler[9] == {"no": 10, "name": "10. Ders", "start": "16:00"}


def test_sinav_saatleri_ayari_otomatigi_baglar_elle_yerlestirmeyi_uyarir() -> None:
    """Ayar bağlayıcı DEĞİL: elle konabilir ama uyarır (YUSY md. 5 saati okula bırakır)."""
    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK, daily_period_count=8, exam_period_nos=[1, 2]
    )
    assert takvim.exam_period_numbers() == [1, 2]

    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.get(calendar=calendar)

    sonuc = takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=5)

    assert any("sınav saatleri arasında değil" in u for u in sonuc.warnings)


def test_otomatik_yerlestirme_havuzu_dagitir_ve_gunluk_esasi_korur() -> None:
    """FILL: havuz boşalır; hiçbir gün+seviyede ikiden fazla sınav olmaz (ÖDY md. 5/1-k)."""
    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK, daily_period_count=8, exam_period_nos=[1, 2]
    )
    calendar = _havuzlu_takvim(course_count=6)

    sonuc = takvim.auto_place_entries(calendar)

    assert len(sonuc.placed) == 6 and sonuc.skipped == []
    gunluk: dict[date, int] = {}
    for e in ExamCalendarEntry.objects.filter(calendar=calendar):
        assert e.placed_date is not None and e.placed_date.weekday() < 5  # hafta içi
        assert e.period_no in (1, 2)  # yalnız sınav saatleri
        assert e.is_pinned is False  # otomatik yerleşen SABİTLENMEZ
        gunluk[e.placed_date] = gunluk.get(e.placed_date, 0) + 1
    assert max(gunluk.values()) <= 2, f"günde ikiden fazla sınav: {gunluk}"


def test_otomatik_yerlestirme_deterministiktir() -> None:
    """Aynı havuz + aynı ayar → aynı dağıtım (motorun 'aynı seed' sözleşmesi)."""
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2])
    calendar = _havuzlu_takvim(course_count=5)

    birinci = takvim.auto_place_entries(calendar)
    for entry in ExamCalendarEntry.objects.filter(calendar=calendar):
        takvim.unplace_entry(entry)
    ikinci = takvim.auto_place_entries(calendar)

    def imza(sonuc: takvim.AutoPlaceResult) -> list[tuple[int, str, int]]:
        return sorted((p["entry_id"], p["date"], p["period_no"]) for p in sonuc.placed)

    assert imza(birinci) == imza(ikinci)


def test_otomatik_yerlestirme_sabitlenmis_girdiyi_oynatmaz() -> None:
    """REDISTRIBUTE: sabit yerinde kalır, sabitsiz havuza alınıp yeniden dağıtılır."""
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2])
    calendar = _havuzlu_takvim(course_count=3)
    sabit, gezici, _ucuncu = list(
        ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id")
    )
    sabit_gun = date(2026, 11, 6)
    takvim.place_entry(sabit, on_date=sabit_gun, period_no=2)  # ELLE → sabitlenir
    sabit.refresh_from_db()
    assert sabit.is_pinned is True
    takvim.place_entry(gezici, on_date=date(2026, 10, 27), period_no=1)
    takvim.set_entry_pinned(gezici, is_pinned=False)

    sonuc = takvim.auto_place_entries(calendar, mode=takvim.AUTO_MODE_REDISTRIBUTE)

    assert sonuc.cleared == 1  # yalnız sabitsiz yerleşik girdi havuza alındı
    sabit.refresh_from_db()
    assert (sabit.placed_date, sabit.period_no) == (sabit_gun, 2)
    assert not ExamCalendarEntry.objects.filter(
        calendar=calendar, placed_date__isnull=True
    ).exists()


def test_otomatik_yerlestirme_ust_makam_sinavini_atlar() -> None:
    """Üst makam sınavının tarihi kılavuzundadır — program kendiliğinden koymaz."""
    calendar = _havuzlu_takvim(course_count=2)
    ust, okul = list(ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"))
    takvim.update_calendar_entry(ust, authority=ExamAuthority.MINISTRY)

    sonuc = takvim.auto_place_entries(calendar)

    assert [s["entry_id"] for s in sonuc.skipped] == [ust.pk]
    assert "kılavuzunda" in sonuc.skipped[0]["reason"]
    assert [p["entry_id"] for p in sonuc.placed] == [okul.pk]


def test_otomatik_yerlestirme_ust_makam_gununden_kacinir() -> None:
    """Üst makam sınavı olan gün+seviyeye okul sınavı yazılmaz (YUSY md. 5)."""
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1])
    calendar = _havuzlu_takvim(course_count=2)
    ust, okul = list(ExamCalendarEntry.objects.filter(calendar=calendar).order_by("id"))
    takvim.update_calendar_entry(ust, authority=ExamAuthority.MINISTRY)
    ust_gun = date(2026, 10, 26)
    takvim.place_entry(ust, on_date=ust_gun, period_no=1)

    takvim.auto_place_entries(calendar)

    okul.refresh_from_db()
    assert okul.placed_date is not None and okul.placed_date != ust_gun


def test_havuza_donen_girdi_sabitlemesini_kaybeder() -> None:
    """Yerleşmemiş girdinin sabitlenecek slotu yok — bayrak düşer, yeniden konamaz."""
    calendar = _havuzlu_takvim(course_count=1)
    entry = ExamCalendarEntry.objects.get(calendar=calendar)
    takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=1)

    takvim.unplace_entry(entry)

    entry.refresh_from_db()
    assert entry.is_pinned is False
    with pytest.raises(ValidationError, match="Havuzdaki girdi sabitlenemez"):
        takvim.set_entry_pinned(entry, is_pinned=True)


def test_salon_kapasitesi_asimi_uyari_uretir() -> None:
    """Aynı saatteki mevcut aktif salon kapasitesini aşarsa UYARI (sert kısıt değil).

    Salon kataloğu eksik girilmiş okulda sert kısıt takvimi kurulamaz hâle
    getirirdi; kapasite 0 iken denetim hiç çalışmaz.
    """
    calendar = _havuzlu_takvim(course_count=1)  # 9/A: 3 öğrenci
    salon("Küçük Salon", plan=PLAN_1)  # 1 koltuk
    entry = ExamCalendarEntry.objects.get(calendar=calendar)

    sonuc = takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=1)

    assert any("salon kapasitesi" in u for u in sonuc.warnings)
    assert any("salon kapasitesi" in u for u in takvim.calendar_validation(calendar)["warnings"])


def test_dogrulama_metinleri_tarihi_gun_ay_yil_basar() -> None:
    """Takvim uyarı ve hatalarında ham ISO tarih ("2026-10-27") geçmez."""
    calendar = _havuzlu_takvim(course_count=4)
    salon("Küçük Salon", plan=PLAN_1)
    girdiler = list(ExamCalendarEntry.objects.filter(calendar=calendar).order_by("pk"))

    def metinler(sinav_sayisi: int) -> str:
        # Doğrudan yazım: `place_entry` aynı saati ve 4. sınavı reddeder; denetim
        # bunları kural öncesi kurulmuş takvimler için de bulur.
        for i, girdi in enumerate(girdiler[:sinav_sayisi]):
            ExamCalendarEntry.objects.filter(pk=girdi.pk).update(
                placed_date=date(2026, 10, 27),
                period_no=max(i, 1),
                authority=ExamAuthority.MINISTRY if i == 0 else ExamAuthority.SCHOOL,
            )
        sonuc = takvim.calendar_validation(calendar)
        return "\n".join(sonuc["errors"] + sonuc["warnings"])

    uc, dort = metinler(3), metinler(4)

    assert "27.10.2026 1. ders: aynı saatte" in uc  # salon kapasitesi
    assert "27.10.2026: aynı güne hem okul hem üst makam" in uc
    assert "27.10.2026: bir öğrenciye aynı gün 3 sınav" in uc
    assert "27.10.2026: bir öğrenciye aynı gün 4 sınav" in dort
    assert re.search(r"27\.10\.2026 1\. ders: .+ aynı saatte ve", dort)  # kapsam çakışması
    assert "2026-10-27" not in uc + dort


def test_api_otomatik_yerlestirme_ve_sabitleme_uclari() -> None:
    """Uç sözleşmesi: auto-place raporu + pin bayrağı ızgara hücresine yansır."""
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2])
    calendar = _havuzlu_takvim(course_count=2)
    client = APIClient()

    cevap = client.post(
        f"/api/v1/exam-calendars/{calendar.pk}/auto-place/", {"mode": "FILL"}, format="json"
    )
    assert cevap.status_code == 200
    assert len(cevap.data["placed"]) == 2 and cevap.data["skipped"] == []
    assert cevap.data["cleared"] == 0

    entry_id = cevap.data["placed"][0]["entry_id"]
    pin = client.post(
        f"/api/v1/exam-calendar-entries/{entry_id}/pin/", {"is_pinned": True}, format="json"
    )
    assert pin.status_code == 200 and pin.data["is_pinned"] is True

    grid = client.get(f"/api/v1/exam-calendars/{calendar.pk}/grid/")
    hucreler = [c for cells in grid.data["cells"].values() for c in cells]
    assert next(c["is_pinned"] for c in hucreler if c["entry_id"] == entry_id) is True
    assert grid.data["periods"][0]["is_exam_period"] is True
    assert grid.data["periods"][4]["is_exam_period"] is False  # 5. ders sınav saati değil


# ===========================================================================
# Kapsamın kaynağı ders havuzu (03.09.2026) — havuz doldurma + ön dolum + rozet
# ===========================================================================


def _kapsam_yaz(course_id: int, level: int, section_ids: list[int]) -> None:
    """Ders havuzunda şube kapsamı tanımlar (kapsamın TEK kaynağı)."""
    from apps.dersler import services as ders_services

    ders_services.set_course_sections(
        course_id=course_id,
        school_year_id=aktif_yil().pk,
        offerings=[{"level": level, "section_ids": section_ids}],
    )


def test_havuz_doldurma_subesi_tanimli_secmeliyi_kapsamiyla_ceker() -> None:
    """Şubesi girilmiş YAZILI seçmeli kendiliğinden havuza girer, kapsamı taşınır."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    _kapsam_yaz(ders_pk, 9, [a_pk])

    sonuc = takvim.fill_calendar_pool(calendar)

    girdi = ExamCalendarEntry.objects.get(calendar=calendar, course_id=ders_pk)
    assert girdi.participant_type == "SECTIONS"
    assert girdi.section_ids == [a_pk]
    assert any("Astronomi" in ad for ad in sonuc["created"])


def test_havuz_doldurma_subesiz_secmeliyi_gerekcesiyle_atlar() -> None:
    """Kapsamı girilmemiş seçmeli SESSİZCE düşmez — skipped'a nedeniyle yazılır."""
    calendar, ders_pk, _a_pk = _secmeli_takvim()

    sonuc = takvim.fill_calendar_pool(calendar)

    assert not ExamCalendarEntry.objects.filter(calendar=calendar, course_id=ders_pk).exists()
    assert any("şubeleri girilmemiş" in s for s in sonuc["skipped"])


def test_secmeli_secim_secenekleri_katalog_kapsamini_tasir() -> None:
    """Diyalog şube kutularını ders havuzundaki tanımdan DOLU getirir."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    _kapsam_yaz(ders_pk, 9, [a_pk])

    secenekler = takvim.elective_pool_options(calendar)

    dokuz = next(lv for lv in secenekler if lv["value"] == 9)
    ders_satiri = next(c for c in dokuz["courses"] if c["id"] == ders_pk)
    assert ders_satiri["default_section_ids"] == [a_pk]


def test_toplu_eklemede_kapsam_gonderilmezse_katalogdan_dolar() -> None:
    calendar, ders_pk, a_pk = _secmeli_takvim()
    _kapsam_yaz(ders_pk, 9, [a_pk])

    takvim.add_calendar_entries_bulk(calendar, [{"course_id": ders_pk, "level": 9}])

    girdi = ExamCalendarEntry.objects.get(calendar=calendar, course_id=ders_pk)
    assert (girdi.participant_type, girdi.section_ids) == ("SECTIONS", [a_pk])


def test_toplu_eklemede_gonderilen_kapsam_katalogu_ezer() -> None:
    """İstisna serbesttir: diyalogda seçilen kapsam katalog tanımından ÖNCE gelir."""
    calendar, ders_pk, a_pk = _secmeli_takvim()
    b_pk = ClassSection.objects.get(class_level=9, class_section="B").pk
    _kapsam_yaz(ders_pk, 9, [a_pk])

    takvim.add_calendar_entries_bulk(
        calendar,
        [
            {
                "course_id": ders_pk,
                "level": 9,
                "participant_type": "SECTIONS",
                "section_ids": [b_pk],
            }
        ],
    )

    girdi = ExamCalendarEntry.objects.get(calendar=calendar, course_id=ders_pk)
    assert girdi.section_ids == [b_pk]
    # Fark rozetle görünür kalır — kapsam sessizce ayrışmasın.
    assert takvim.entry_scope_differs_from_catalog(girdi) is True
    assert takvim.entries_differing_from_catalog(calendar) == {girdi.pk}


def test_katalogla_ayni_kapsam_rozet_uretmez() -> None:
    calendar, ders_pk, a_pk = _secmeli_takvim()
    _kapsam_yaz(ders_pk, 9, [a_pk])
    takvim.add_calendar_entries_bulk(calendar, [{"course_id": ders_pk, "level": 9}])

    girdi = ExamCalendarEntry.objects.get(calendar=calendar, course_id=ders_pk)
    assert takvim.entry_scope_differs_from_catalog(girdi) is False
    assert takvim.entries_differing_from_catalog(calendar) == set()


def test_katalogda_tanim_yoksa_rozet_cikmaz() -> None:
    """Karşılaştırılacak tanım yoksa fark da yoktur (zorunlu ders dâhil)."""
    calendar = _havuzlu_takvim(course_count=1)
    girdi = ExamCalendarEntry.objects.get(calendar=calendar)

    assert takvim.entry_scope_differs_from_catalog(girdi) is False


def test_api_havuz_listesi_katalog_farkini_bildirir() -> None:
    calendar, ders_pk, a_pk = _secmeli_takvim()
    b_pk = ClassSection.objects.get(class_level=9, class_section="B").pk
    _kapsam_yaz(ders_pk, 9, [a_pk])
    takvim.add_calendar_entries_bulk(
        calendar,
        [
            {
                "course_id": ders_pk,
                "level": 9,
                "participant_type": "SECTIONS",
                "section_ids": [b_pk],
            }
        ],
    )

    yanit = APIClient().get(f"/api/v1/exam-calendars/{calendar.pk}/entries/")

    assert yanit.status_code == 200
    satir = next(r for r in yanit.data["results"] if r["course"] == ders_pk)
    assert satir["scope_differs_from_catalog"] is True


# ===========================================================================
# Bakanlık ilanı — 2026-2027 ortak yazılı sınav haftaları (19.09.2026)
# Dayanak: MEB ÖDSHGM 10.09.2026 / E-26614336-480.99-168561496. VARSAYILANDIR,
# kısıt değil: takvim tarihleri her zaman düzenlenebilir.
# ===========================================================================


def test_varsayilan_pencere_bakanlik_ilanidir() -> None:
    """2026-2027'de ilan kural hesabından farklı: 1. dönem 1. yazılı 2-13 Kasım."""
    for donem_kaydi, tur, bas, bit in [
        (_guz(), 1, date(2026, 11, 2), date(2026, 11, 13)),
        (_guz(), 2, date(2027, 1, 4), date(2027, 1, 15)),
        (_bahar(), 1, date(2027, 3, 29), date(2027, 4, 9)),
        (_bahar(), 2, date(2027, 6, 7), date(2027, 6, 18)),
    ]:
        pencere = takvim.default_window(donem_kaydi, tur)
        assert pencere is not None
        assert (pencere.start, pencere.end) == (bas, bit)
        assert pencere.official and "10.09.2026" in pencere.source
    # Kural hesabı değişmedi — ilan onun ÖNÜNE geçer.
    assert takvim.statutory_window(_guz(), 1) == (date(2026, 10, 26), date(2026, 11, 6))


def test_ilan_olmayan_yilda_kural_hesabi_kullanilir() -> None:
    sonraki = SimpleNamespace(sequence=1, start_date=date(2027, 9, 13), end_date=date(2028, 1, 21))

    pencere = takvim.default_window(sonraki, 1)

    assert pencere is not None and not pencere.official
    assert (pencere.start, pencere.end) == takvim.statutory_window(sonraki, 1)
    assert "Yönetmeliği md. 5" in pencere.source
    # 3. sınavın ne ilanı ne kuralı var — tarihleri idareci girer.
    assert takvim.default_window(_guz(), 3) is None


def test_ilan_donem_sinirina_kirpilir_ortusmezse_kurala_duser() -> None:
    kirpilan = takvim.default_window(_guz(end=date(2026, 11, 10)), 1)
    assert kirpilan is not None and kirpilan.official
    assert (kirpilan.start, kirpilan.end) == (date(2026, 11, 2), date(2026, 11, 10))

    erken = _guz(end=date(2026, 10, 30))  # dönem ilandan önce bitiyor
    dusen = takvim.default_window(erken, 1)
    assert dusen is not None and not dusen.official
    assert (dusen.start, dusen.end) == takvim.statutory_window(erken, 1)


def test_on_tanimli_takvimler_bakanlik_haftalariyla_uretilir() -> None:
    yil = aktif_yil()
    _iki_donem()

    olusan = {
        (c.semester.sequence, c.round): (c.start_date, c.end_date)
        for c in takvim.generate_default_calendars(school_year_id=yil.pk)
    }

    assert olusan == {
        (1, 1): (date(2026, 11, 2), date(2026, 11, 13)),
        (1, 2): (date(2027, 1, 4), date(2027, 1, 15)),
        (2, 1): (date(2027, 3, 29), date(2027, 4, 9)),
        (2, 2): (date(2027, 6, 7), date(2027, 6, 18)),
    }


def test_api_varsayilan_pencere_ve_takvim_onerisi() -> None:
    guz, _ = _iki_donem()
    client = APIClient()
    url = "/api/v1/exam-calendars/default-window/"

    cevap = client.get(url, {"semester": guz.pk, "round": 1})
    assert cevap.status_code == 200
    assert cevap.data["window"]["start_date"] == "2026-11-02"
    assert cevap.data["window"]["end_date"] == "2026-11-13"
    assert cevap.data["window"]["official"] is True
    assert client.get(url, {"semester": guz.pk, "round": 3}).data == {"window": None}
    assert client.get(url, {"semester": 999999}).status_code == 400

    # Eski kuralla kurulmuş takvim: kayıt öneriyi taşır, tarihler DEĞİŞMEZ.
    calendar = _takvim(round_=1, semester=guz)
    detay = client.get(f"/api/v1/exam-calendars/{calendar.pk}/")
    assert detay.data["start_date"] == "2026-10-26"
    assert detay.data["default_window"]["start_date"] == "2026-11-02"


def test_otomatik_yerlestirme_son_gunden_baslar() -> None:
    """Bakanlık yazısı md. 7: okul geneli sınavlar haftaların son gününden başlanarak."""
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1])
    calendar = _havuzlu_takvim(course_count=2)  # 26.10-6.11: on iş günü

    takvim.auto_place_entries(calendar)

    gunler = sorted(
        e.placed_date for e in ExamCalendarEntry.objects.filter(calendar=calendar) if e.placed_date
    )
    assert gunler == [date(2026, 11, 5), date(2026, 11, 6)]


def test_otomatik_yerlestirme_son_gun_tercihi_kapatilabilir() -> None:
    """Tercih kapalıyken eski davranış: erken günden dengeli yayma."""
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1])
    calendar = _havuzlu_takvim(course_count=2)

    takvim.auto_place_entries(calendar, from_last_day=False)

    gunler = sorted(
        e.placed_date for e in ExamCalendarEntry.objects.filter(calendar=calendar) if e.placed_date
    )
    assert gunler == [date(2026, 10, 26), date(2026, 10, 27)]


def test_api_otomatik_yerlestirme_son_gun_bayragi() -> None:
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1])
    calendar = _havuzlu_takvim(course_count=1)
    client = APIClient()
    url = f"/api/v1/exam-calendars/{calendar.pk}/auto-place/"

    assert client.post(url, {"from_last_day": "evet"}, format="json").status_code == 400
    cevap = client.post(url, {"mode": "FILL", "from_last_day": False}, format="json")

    assert cevap.status_code == 200
    assert cevap.data["placed"][0]["date"] == "2026-10-26"


def _goc() -> Any:
    return importlib.import_module("apps.sinav.migrations.0013_resmi_sinav_haftalari")


def test_goc_dokunulmamis_taslagi_bakanlik_haftasina_ceker() -> None:
    guz, _ = _iki_donem()
    # 1. tur: eski kuralın tarihleri (26.10-6.11) — dokunulmamış.
    dokunulmamis = _takvim(round_=1, semester=guz)
    # 2. tur: idareci başlangıcı değiştirmiş (eski kural 28.12 derdi).
    elle = takvim.create_exam_calendar(
        semester_id=guz.pk, round=2, start_date=date(2026, 12, 21), end_date=date(2027, 1, 8)
    )

    _goc().uygula(django_apps, None)

    dokunulmamis.refresh_from_db()
    elle.refresh_from_db()
    assert (dokunulmamis.start_date, dokunulmamis.end_date) == (
        date(2026, 11, 2),
        date(2026, 11, 13),
    )
    assert (elle.start_date, elle.end_date) == (date(2026, 12, 21), date(2027, 1, 8))


def test_goc_yerlesik_sinavi_olan_takvime_dokunmaz() -> None:
    calendar = _havuzlu_takvim(course_count=1)  # 26.10-6.11 = eski kural
    entry = ExamCalendarEntry.objects.get(calendar=calendar)
    takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=1)

    _goc().uygula(django_apps, None)

    calendar.refresh_from_db()
    assert (calendar.start_date, calendar.end_date) == (date(2026, 10, 26), date(2026, 11, 6))


# ===========================================================================
# Bu yıl açılmayan seçmeli (19.09.2026): e-Okul raporunun tam kapsadığı düzeyde
# öğrencisi olmayan seçmeli takvim havuzu doldurmasında tek tek atlanmaz.
# ===========================================================================


def test_havuz_doldurma_acilmayan_secmeliyi_tek_ozet_satirla_bildirir() -> None:
    from apps.dersler.models import ElectiveReportSection

    guz, _ = _iki_donem()
    a = sube(9, "A", students=2, start_no=101)
    acik = ders("Kur'an-ı Kerim", levels=[9], course_type=CourseType.ELECTIVE)
    ders("Astronomi ve Uzay Bilimleri", levels=[9], course_type=CourseType.ELECTIVE)
    ders("Sanat Tarihi", levels=[9], course_type=CourseType.ELECTIVE)
    _kapsam_yaz(acik.pk, 9, [a.pk])
    # e-Okul raporu 9. sınıfın tek (öğrencili) şubesini kapsadı.
    ElectiveReportSection.objects.create(school_year=aktif_yil(), section=a)
    calendar = _takvim(round_=1, semester=guz)

    sonuc = takvim.fill_calendar_pool(calendar)

    tum = sonuc["created"] + sonuc["existed"]
    assert any("Kur'an-ı Kerim" in etiket for etiket in tum)
    assert not any("Astronomi" in s or "Sanat Tarihi" in s for s in sonuc["skipped"])
    assert any("2 seçmeli ders–sınıf düzeyi bu yıl açılmadı" in s for s in sonuc["skipped"])
    # Seçim penceresi açılmayanı işaretler (gizlemez — elle eklenebilir).
    secenekler = {
        c["name"]: c for lvl in takvim.elective_pool_options(calendar) for c in lvl["courses"]
    }
    assert secenekler["Sanat Tarihi"]["not_offered"] is True
    assert secenekler["Kur'an-ı Kerim"]["not_offered"] is False


# ===========================================================================
# Ülke geneli ortak yazılı sınavlar (19.09.2026) — Bakanlık takvimi, ÖDSHGM
# 10.09.2026 yazısının eki. Takvim gün verir, saat vermez: sınav resmî gününe
# okulun ilk sınav saatiyle SABİTLENİR, saati idareci düzeltir (kullanıcı kararı).
# ===========================================================================


def _bakanlik_takvimi(round_: int = 1, *, pencere: tuple[date, date] | None = None) -> ExamCalendar:
    """1. dönem takvimi; varsayılan pencere Bakanlığın 1. yazılı haftası (2-13 Kasım)."""
    guz, _ = _iki_donem()
    bas, bit = pencere or (date(2026, 11, 2), date(2026, 11, 13))
    return takvim.create_exam_calendar(
        semester_id=guz.pk, round=round_, start_date=bas, end_date=bit
    )


def test_ulke_geneli_takvim_verisi_resmi_ekle_birebir() -> None:
    from apps.sinav.official_windows import national_exams

    birinci = {(s.level, s.course_name, s.on_date) for s in national_exams(2026, 1, 1)}
    assert birinci == {
        (6, "Matematik", date(2026, 11, 11)),
        (10, "Türk Dili ve Edebiyatı", date(2026, 11, 12)),
    }
    lise = {
        (tur, s.level, s.course_name, s.on_date)
        for tur in ((1, 1), (1, 2), (2, 1), (2, 2))
        for s in national_exams(2026, *tur)
        if s.level >= 9
    }
    assert lise == {
        ((1, 1), 10, "Türk Dili ve Edebiyatı", date(2026, 11, 12)),
        ((1, 2), 9, "Matematik", date(2027, 1, 6)),
        ((2, 1), 9, "Türk Dili ve Edebiyatı", date(2027, 4, 7)),
        ((2, 2), 10, "Matematik", date(2027, 6, 9)),
    }
    assert national_exams(2027, 1, 1) == ()  # ilan yok → boş


def test_takvim_yaratilinca_bakanlik_sinavi_resmi_gunune_sabitlenir() -> None:
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2, 3])
    sube(10, "A", students=2, start_no=101)
    tde = ders("Türk Dili ve Edebiyatı", levels=[10])
    # OYSS takviminde OLMAYAN ders (Matematik 22.10.2026'dan beri OYSS'yle 5 Kasım'a
    # kendiliğinden yerleşir — test_oyss_takvim.py).
    okul_dersi = ders("Sağlık Bilgisi ve Trafik Kültürü", levels=[10])

    calendar = _bakanlik_takvimi()

    girdi = ExamCalendarEntry.objects.get(calendar=calendar, course=tde, level=10)
    assert girdi.authority == ExamAuthority.MINISTRY
    assert (girdi.placed_date, girdi.period_no) == (date(2026, 11, 12), 1)
    assert girdi.is_pinned is True
    assert "ders saati Bakanlığın uygulama esaslarıyla kesinleşir" in girdi.note
    # O turda Bakanlık takviminde olmayan ders okul sınavı olarak havuzda kalır.
    okul = ExamCalendarEntry.objects.get(calendar=calendar, course=okul_dersi, level=10)
    assert okul.authority == ExamAuthority.SCHOOL and okul.placed_date is None
    # Otomatik yerleştirme o günü 10. sınıfın okul sınavına kapatır (YUSY md. 5).
    takvim.auto_place_entries(calendar)
    okul.refresh_from_db()
    assert okul.placed_date is not None and okul.placed_date != date(2026, 11, 12)


def test_bakanlik_gunu_takvim_disindaysa_havuzda_isaretli_bekler() -> None:
    sube(10, "A", students=2, start_no=101)
    tde = ders("Türk Dili ve Edebiyatı", levels=[10])

    calendar = _bakanlik_takvimi(pencere=(date(2026, 10, 26), date(2026, 11, 6)))  # eski kural

    girdi = ExamCalendarEntry.objects.get(calendar=calendar, course=tde)
    assert girdi.authority == ExamAuthority.MINISTRY and girdi.placed_date is None
    sonuc = takvim.apply_national_exams(calendar)
    assert any("takvim aralığı dışında" in s for s in sonuc["skipped"])
    plan = takvim.national_exam_plan(calendar)
    assert [(p["course_name"], p["date"], p["status"]) for p in plan] == [
        ("Türk Dili ve Edebiyatı", "2026-11-12", "pending")
    ]


def test_bakanlik_sinavi_yeniden_uygulaninca_idarecinin_saatine_dokunmaz() -> None:
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2, 3])
    sube(10, "A", students=2, start_no=101)
    tde = ders("Türk Dili ve Edebiyatı", levels=[10])
    calendar = _bakanlik_takvimi()
    girdi = ExamCalendarEntry.objects.get(calendar=calendar, course=tde)
    takvim.place_entry(girdi, on_date=date(2026, 11, 12), period_no=3)  # saat belli oldu

    sonuc = takvim.apply_national_exams(calendar)

    girdi.refresh_from_db()
    assert girdi.period_no == 3
    assert sonuc["placed"] == [] and len(sonuc["unchanged"]) == 1
    assert takvim.national_exam_plan(calendar)[0]["status"] == "placed"


def test_bakanlik_sinavi_dolu_saati_atlar_ve_ayni_gunku_okul_sinavini_bildirir() -> None:
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2, 3])
    sube(10, "A", students=2, start_no=101)
    matematik = ders("Matematik", levels=[10])
    calendar = _bakanlik_takvimi()  # TDE henüz katalogda yok → uygulanacak bir şey yok
    okul = ExamCalendarEntry.objects.get(calendar=calendar, course=matematik)
    takvim.place_entry(okul, on_date=date(2026, 11, 12), period_no=1)
    ders("Türk Dili ve Edebiyatı", levels=[10])

    sonuc = takvim.apply_national_exams(calendar)

    assert len(sonuc["placed"]) == 1
    assert "2. ders saati" in sonuc["placed"][0]  # 1. saat okul sınavıyla dolu
    assert "okul sınavı da var" in sonuc["placed"][0]


def test_ders_havuzda_yoksa_nedeniyle_atlanir_ve_ortaokul_satiri_gelmez() -> None:
    sube(10, "A", students=2, start_no=101)
    calendar = _bakanlik_takvimi()

    plan = takvim.national_exam_plan(calendar)
    sonuc = takvim.apply_national_exams(calendar)

    # 6. sınıf Matematik bu okulun düzeyi değil; 10. sınıf TDE havuzda yok.
    assert [(p["level"], p["status"]) for p in plan] == [(10, "missing_course")]
    assert any("ders havuzunda" in s for s in sonuc["skipped"])


def test_api_bakanlik_sinavlari_plan_ve_uygulama() -> None:
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2])
    sube(10, "A", students=2, start_no=101)
    calendar = _bakanlik_takvimi()  # ders henüz yok
    ders("Türk Dili ve Edebiyatı", levels=[10])
    client = APIClient()
    url = f"/api/v1/exam-calendars/{calendar.pk}/national-exams/"

    oncesi = client.get(url)
    assert oncesi.status_code == 200
    assert oncesi.data["exams"][0]["status"] == "pending"
    assert "10.09.2026" in oncesi.data["exams"][0]["source"]

    cevap = client.post(url)
    assert cevap.status_code == 200
    assert cevap.data["result"]["placed"] == [
        "10. Sınıf Türk Dili ve Edebiyatı (12.11.2026): 1. ders saati"
    ]
    assert cevap.data["exams"][0]["status"] == "placed"

    takvim.submit_calendar(calendar)
    assert client.post(url).status_code == 400  # yalnız taslak


# --- Kılavuzda yayımlanan sınav saati (30.12.2026 kullanıcı kararı) ---------


def _saatli_takvim() -> tuple[ExamCalendar, ExamCalendarEntry]:
    """1. dönem 2. yazılı: 9. sınıf Matematik 06.01.2027 10.30-11.10 (Bakanlık kılavuzu)."""
    matematik = ders("Matematik", levels=[9])
    calendar = _bakanlik_takvimi(2, pencere=(date(2027, 1, 4), date(2027, 1, 15)))
    return calendar, ExamCalendarEntry.objects.get(calendar=calendar, course=matematik, level=9)


def test_yayimlanan_saat_kilavuzla_ayni_ve_oteki_turlarda_bos() -> None:
    from apps.sinav.official_windows import national_exams

    for sinav in national_exams(2026, 1, 2):
        assert sinav.hours == (time(10, 30), time(11, 10))
        assert sinav.afternoon_hours == (time(14, 30), time(15, 10))
        assert "25.12.2026" in sinav.hours_source
    for tur in ((1, 1), (2, 1), (2, 2)):
        assert all(s.hours is None for s in national_exams(2026, *tur))


def test_saati_yayimlanan_sinav_en_yakin_ders_saatine_konur() -> None:
    # Okulun sınav saatleri 1-2 olsa da resmî saat kazanır (3. ders 10:10, 4. ders 11:00).
    SchoolConfig.objects.create(pk=SchoolConfig.SINGLETON_PK, exam_period_nos=[1, 2])
    sube(9, "A", students=2, start_no=101)
    calendar, girdi = _saatli_takvim()

    assert girdi.authority == ExamAuthority.MINISTRY and girdi.is_pinned
    assert (girdi.placed_date, girdi.period_no) == (date(2027, 1, 6), 3)
    assert "10:30-11:10" in girdi.note
    satir = takvim.national_exam_plan(calendar)[0]
    assert (satir["status"], satir["official_time"]) == ("placed", "10:30-11:10")
    # İdareci resmî saatle çakışan öteki dersi yazabilir; program geri çekmez.
    takvim.place_entry(girdi, on_date=date(2027, 1, 6), period_no=4)
    assert takvim.apply_national_exams(calendar)["placed"] == []
    assert not any(
        "ülke geneli sınav" in u for u in takvim.calendar_validation(calendar)["warnings"]
    )


def test_eski_taslakta_yanlis_saat_uyarilir_ve_uygulayinca_duzelir() -> None:
    sube(9, "A", students=2, start_no=101)
    calendar, girdi = _saatli_takvim()
    takvim.place_entry(girdi, on_date=date(2027, 1, 6), period_no=1)
    ExamCalendarEntry.objects.filter(pk=girdi.pk).update(note=takvim.NATIONAL_EXAM_NOTE)

    assert takvim.national_exam_plan(calendar)[0]["status"] == "pending"
    uyari = next(
        u for u in takvim.calendar_validation(calendar)["warnings"] if "ülke geneli sınav" in u
    )
    assert "10:30-11:10" in uyari and "1. ders saati" in uyari

    sonuc = takvim.apply_national_exams(calendar)

    girdi.refresh_from_db()
    assert girdi.period_no == 3 and "10:30-11:10" in girdi.note
    assert sonuc["placed"] == [
        "9. Sınıf Matematik (06.01.2027): 3. ders saati (resmî saat 10:30-11:10)"
    ]


def test_resmi_saat_doluysa_baska_saate_kaydirilmaz() -> None:
    sube(9, "A", students=2, start_no=101)
    calendar, girdi = _saatli_takvim()
    takvim.unplace_entry(girdi)
    baska = takvim.add_calendar_entry(
        calendar=calendar, course_id=ders("Sağlık Bilgisi", levels=[9]).pk, level=9
    )
    takvim.place_entry(baska, on_date=date(2027, 1, 6), period_no=3)

    sonuc = takvim.apply_national_exams(calendar)

    girdi.refresh_from_db()
    assert girdi.placed_date is None and sonuc["placed"] == []
    assert "10:30-11:10" in sonuc["skipped"][0] and "başka güne taşıyıp" in sonuc["skipped"][0]


def test_resmi_saat_oturuma_ve_takvim_ciktisina_yazilir() -> None:
    s9 = sube(9, "A", students=2, start_no=101)
    salon("D-9A", linked_section_id=s9.pk)
    calendar, girdi = _saatli_takvim()
    metin = " ".join(
        p.extract_text() for p in PdfReader(io.BytesIO(takvim.render_calendar_pdf(calendar))).pages
    )
    assert "10:30-11:10" in " ".join(metin.split())

    ExamCalendar.objects.filter(pk=calendar.pk).update(status=ExamCalendarStatus.APPROVED)
    calendar.refresh_from_db()
    oturum = takvim.create_session_from_slot(calendar, on_date=date(2027, 1, 6), period_no=3)
    assert oturum.start_time == time(10, 30)  # zil saati 10:10 değil
    assert takvim.national_exam_plan(calendar)[0]["status"] == "placed"


def test_oglenci_grup_resmi_ogle_saatinde_girer() -> None:
    SchoolConfig.objects.create(
        pk=SchoolConfig.SINGLETON_PK,
        education_model=EducationModel.DUAL,
        afternoon_bell_schedule=[
            {"no": i, "name": f"{i}. Ders", "start": f"{12 + i:02d}:20"} for i in range(1, 7)
        ],
    )
    s9 = sube(9, "A", students=2, start_no=101)
    ClassSection.objects.filter(pk=s9.pk).update(shift=Shift.AFTERNOON)
    salon("D-9A", linked_section_id=s9.pk)
    calendar, girdi = _saatli_takvim()

    assert girdi.period_no == 2  # öğle çizelgesinde 14:20
    assert takvim.national_exam_plan(calendar)[0]["official_time"] == "Öğleden sonra 14:30-15:10"
    ExamCalendar.objects.filter(pk=calendar.pk).update(status=ExamCalendarStatus.APPROVED)
    calendar.refresh_from_db()
    oturum = takvim.create_session_from_slot(calendar, on_date=date(2027, 1, 6), period_no=2)
    assert oturum.start_time == time(14, 30)


# ===========================================================================
# Kelebek SIRA bütçesi (20.09.2026) — salon yeterliliği KOLTUKLA değil SIRAYLA
#
# Kullanıcının bildirdiği vaka: "10. sınıfların tamamının sınavı varken 9'larda
# sadece 3 şubenin sınavı olunca kelebek dağıtım için yeterli salon olmuyor."
# Kök neden: bir sıraya aynı sınavdan iki öğrenci oturamaz, yani her sıra her
# sınavdan en çok BİR öğrenci alır — ikili sırada koltuk ölçüsü ihtiyacı iki
# katı gösterir. Kullanılabilir salonlar o saatte SINAVI OLAN şubelerin
# derslikleridir (sınavı olmayan şube derstedir, dersliği boş değildir).
# ===========================================================================


def _ikili_plan(satir: int, sutun: int) -> dict[str, Any]:
    """satir x sutun ikili sıralı salon planı (kapasite = 2 x sıra sayısı)."""
    return {
        "grid": {"rows": satir + 1, "cols": sutun},
        "desks": [
            {"row": r, "col": c, "type": "DOUBLE"}
            for r in range(1, satir + 1)
            for c in range(sutun)
        ],
        "furniture": [{"kind": "TEACHER_DESK", "row": 0, "col": 0}],
    }


def _oyss_disi(uyarilar: list[str]) -> list[str]:
    """OYSS gün uyarısı bu senaryoların konusu değil: Coğrafya ve Tarih 2026-2027 1.
    yazılıda OYSS takvimindedir (10 ve 4 Kasım), senaryo onları 26-27 Ekim'e koyar —
    uyarı doğrudur ama sıra bütçesinin sessizliğini ölçen iddiayı bulandırır."""
    return [u for u in uyarilar if "OYSS uygulama takviminde" not in u]


def _sira_kurulumu() -> dict[str, Any]:
    """10. sınıfın tamamı (iki şube) + 9. sınıfın tek şubesi; her şubeye derslik.

    Şube başına 8 öğrenci, derslik başına 4 ikili sıra (8 koltuk). Koltuk her
    zaman TAM yeter (24 öğrenci / 24 koltuk); kelebek düzenini kıran şey sıra
    sayısıdır.
    """
    guz, _ = _iki_donem()
    subeler = {
        "10A": sube(10, "A", students=8, start_no=1001),
        "10B": sube(10, "B", students=8, start_no=1011),
        "9A": sube(9, "A", students=8, start_no=901),
    }
    salonlar = {ad: salon(f"D-{ad}", linked_section_id=s.pk) for ad, s in subeler.items()}
    calendar = takvim.create_exam_calendar(
        semester_id=guz.pk, round=1, start_date=date(2026, 10, 26), end_date=date(2026, 11, 6)
    )
    # Takvim yaratılırken havuz tohumlanır; senaryo girdilerini kendimiz kuralım.
    ExamCalendarEntry.objects.filter(calendar=calendar).delete()
    return {"calendar": calendar, "subeler": subeler, "salonlar": salonlar}


def test_sira_acigi_koltuk_tam_yeterken_de_uyarir() -> None:
    """24 öğrenci / 24 koltuk: koltuk tam yeter, sıra yetmez — uyarı SAYIYLA gelir."""
    kurulum = _sira_kurulumu()
    calendar = kurulum["calendar"]
    cografya = ders("Coğrafya", levels=[9, 10])
    tarih = ders("Tarih", levels=[9, 10])
    e10 = takvim.add_calendar_entry(calendar=calendar, course_id=cografya.pk, level=10)
    e9 = takvim.add_calendar_entry(calendar=calendar, course_id=tarih.pk, level=9)
    gun = date(2026, 10, 27)

    # Tek başına: 16 öğrenci, yalnız 10. sınıfın iki dersliği boşalır (8 sıra).
    tek = takvim.place_entry(e10, on_date=gun, period_no=1)
    assert any("8 öğrenci aynı sınavla yan yana" in u for u in tek.warnings)

    # 9. sınıf eklenince 9/A'nın dersliği de boşalır (12 sıra): açık 8'den 4'e iner.
    birlikte = takvim.place_entry(e9, on_date=gun, period_no=1)
    uyari = next(u for u in birlikte.warnings if "yan yana" in u)
    assert "24 öğrenci sınava giriyor" in uyari
    assert "12 sıra var" in uyari
    assert "en kalabalık sınav ise 16 öğrenci" in uyari
    assert "4 öğrenci aynı sınavla yan yana" in uyari
    # Uyarı İÇ KİMLİK taşımaz (CLAUDE.md §2): ne "id=" ne ders adı/öğrenci adı.
    assert "id=" not in uyari
    assert cografya.name not in uyari


def test_dengeli_mevcutta_sira_uyarisi_cikmaz() -> None:
    """10. sınıfın tamamı ↔ 9. sınıfın tamamı: iki seviyenin derslikleri birbirini karşılar."""
    kurulum = _sira_kurulumu()
    calendar = kurulum["calendar"]
    b_sube = sube(9, "B", students=8, start_no=911)
    salon("D-9B", linked_section_id=b_sube.pk)
    cografya = ders("Coğrafya", levels=[9, 10])
    tarih = ders("Tarih", levels=[9, 10])
    e10 = takvim.add_calendar_entry(calendar=calendar, course_id=cografya.pk, level=10)
    e9 = takvim.add_calendar_entry(calendar=calendar, course_id=tarih.pk, level=9)
    gun = date(2026, 10, 27)

    takvim.place_entry(e10, on_date=gun, period_no=1)
    sonuc = takvim.place_entry(e9, on_date=gun, period_no=1)

    assert not [u for u in sonuc.warnings if "yan yana" in u]
    assert _oyss_disi(takvim.calendar_validation(calendar)["warnings"]) == []


def test_otomatik_yerlestirme_sinavlari_mevcut_dengesine_gore_eslestirir() -> None:
    """Sıra açığı en çok AZALAN slot seçilir — günlere yayma tercihini yener.

    `from_last_day` kapalıyken eski ceza demeti (…, gun_toplam, saat) sınavları
    AYRI günlere dağıtırdı: 16 kişilik sınav tek başına 8 sıraya düşer (8 açık),
    8 kişilik sınav tek başına 4 sıraya düşer (4 açık) — toplam 12. Aynı slotta
    ise 12 sıra 24 öğrenciyi taşır ve açık 4'e iner. Yeni demetteki `kelebek`
    terimi slotun açığındaki DEĞİŞİMİ ölçtüğü için ikinci sınav birinciye
    katılmayı (Δ=0) ayrı güne gitmeye (Δ=+8) tercih eder.
    """
    kurulum = _sira_kurulumu()
    calendar = kurulum["calendar"]
    calendar.end_date = date(2026, 10, 27)  # iki hafta içi gün
    calendar.save(update_fields=["end_date", "updated_at"])
    SchoolConfig.objects.update_or_create(
        pk=SchoolConfig.SINGLETON_PK, defaults={"exam_period_nos": [1]}
    )  # gün başına tek sınav saati → toplam iki slot
    cografya = ders("Coğrafya", levels=[9, 10])
    tarih = ders("Tarih", levels=[9, 10])
    e10 = takvim.add_calendar_entry(calendar=calendar, course_id=cografya.pk, level=10)
    e9 = takvim.add_calendar_entry(calendar=calendar, course_id=tarih.pk, level=9)

    takvim.auto_place_entries(calendar, from_last_day=False)

    e10.refresh_from_db()
    e9.refresh_from_db()
    assert e10.placed_date is not None and e9.placed_date is not None
    assert e10.placed_date == e9.placed_date  # ayrı günlere DAĞITILMADI
    assert e10.period_no == e9.period_no


def test_slot_oturumu_yalniz_sinavi_olan_subenin_dersligini_secer() -> None:
    """Sınavı olmayan şube derstedir: dersliği ön seçime GİREMEZ (20.09.2026 kuralı).

    Eski davranış katılımcı SEVİYENİN tüm dersliklerini alıyordu; 9/B'nin sınavı
    olmadığı hâlde dersliği boş sayılıyor ve kelebek sıra bütçesi şişiyordu.
    """
    kurulum = _sira_kurulumu()
    calendar = kurulum["calendar"]
    b_sube = sube(9, "B", students=8, start_no=911)
    b_salon = salon("D-9B", linked_section_id=b_sube.pk)
    tarih = ders("Tarih", levels=[9, 10])
    entry = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=tarih.pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[kurulum["subeler"]["9A"].pk],  # yalnız 9/A sınava giriyor
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(entry, on_date=gun, period_no=1)
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)

    session = takvim.create_session_from_slot(calendar, on_date=gun, period_no=1)

    secili = set(session.rooms.values_list("room__name", flat=True))
    assert secili == {"D-9A"}
    assert b_salon.name not in secili


def test_calendar_validation_sira_acigini_bildirir() -> None:
    """Elle kurulmuş / kural öncesi takvimlerde açık kalıcı kanaldan da görünür."""
    kurulum = _sira_kurulumu()
    calendar = kurulum["calendar"]
    cografya = ders("Coğrafya", levels=[9, 10])
    e10 = takvim.add_calendar_entry(calendar=calendar, course_id=cografya.pk, level=10)
    takvim.place_entry(e10, on_date=date(2026, 10, 27), period_no=1)

    uyarilar = takvim.calendar_validation(calendar)["warnings"]

    assert any("8 öğrenci aynı sınavla yan yana" in u for u in uyarilar)
    assert any("27 Ekim 2026 Salı 1. derste" in u for u in uyarilar)


def test_kelebek_olmayan_sinav_sira_butcesine_girmez() -> None:
    """Kendi sınıfında yapılan sınav ne havuza öğrenci katar ne derslik boşaltır."""
    kurulum = _sira_kurulumu()
    calendar = kurulum["calendar"]
    cografya = ders("Coğrafya", levels=[9, 10])
    tarih = ders("Tarih", levels=[9, 10])
    e10 = takvim.add_calendar_entry(calendar=calendar, course_id=cografya.pk, level=10)
    e9 = takvim.add_calendar_entry(
        calendar=calendar, course_id=tarih.pk, level=9, is_butterfly=False
    )
    gun = date(2026, 10, 27)

    takvim.place_entry(e10, on_date=gun, period_no=1)
    sonuc = takvim.place_entry(e9, on_date=gun, period_no=1)

    # "Kelebek Değil" girdinin kendisi için uyarı üretilmez…
    assert not [u for u in sonuc.warnings if "yan yana" in u]
    # …ve 9/A'nın dersliğini boşaltmadığı için 10. sınıfın açığı 8'de kalır.
    uyarilar = takvim.calendar_validation(calendar)["warnings"]
    assert any("8 öğrenci aynı sınavla yan yana" in u for u in uyarilar)


def test_otomatik_yerlestirme_bayat_sira_uyarisi_basmaz() -> None:
    """Rapor SON durumu anlatır: dengi gelince kapanan açık uyarı olarak kalmaz.

    Yerleştirme sırası gereği 10. sınıf sınavı bir ara tek başına slotta durur ve
    o anda `place_entry` "8 öğrenci yan yana kalır" der. 9. sınıf aynı slota
    katılınca açık kapanır; eski davranışta bu bayat cümle raporda kalıyordu.
    """
    kurulum = _sira_kurulumu()
    calendar = kurulum["calendar"]
    b_sube = sube(9, "B", students=8, start_no=911)
    salon("D-9B", linked_section_id=b_sube.pk)  # 9. sınıf da iki şube → dengeli eş
    calendar.end_date = date(2026, 10, 27)
    calendar.save(update_fields=["end_date", "updated_at"])
    SchoolConfig.objects.update_or_create(
        pk=SchoolConfig.SINGLETON_PK, defaults={"exam_period_nos": [1]}
    )
    cografya = ders("Coğrafya", levels=[9, 10])
    tarih = ders("Tarih", levels=[9, 10])
    e10 = takvim.add_calendar_entry(calendar=calendar, course_id=cografya.pk, level=10)
    e9 = takvim.add_calendar_entry(calendar=calendar, course_id=tarih.pk, level=9)

    sonuc = takvim.auto_place_entries(calendar, from_last_day=False)

    e10.refresh_from_db()
    e9.refresh_from_db()
    assert e10.placed_date == e9.placed_date  # 16 ↔ 16: dengeli eşleşme
    assert not [u for u in sonuc.warnings if "yan yana" in u]
    assert _oyss_disi(takvim.calendar_validation(calendar)["warnings"]) == []


def test_otomatik_yerlestirme_cozulemeyen_acigi_gunuyle_bildirir() -> None:
    """Eşi olmayan sınavın açığı SUSTURULMAZ — tarihiyle ve sayısıyla raporlanır."""
    kurulum = _sira_kurulumu()
    calendar = kurulum["calendar"]
    calendar.end_date = date(2026, 10, 26)  # tek gün
    calendar.save(update_fields=["end_date", "updated_at"])
    SchoolConfig.objects.update_or_create(
        pk=SchoolConfig.SINGLETON_PK, defaults={"exam_period_nos": [1]}
    )
    cografya = ders("Coğrafya", levels=[9, 10])
    e10 = takvim.add_calendar_entry(calendar=calendar, course_id=cografya.pk, level=10)

    sonuc = takvim.auto_place_entries(calendar)

    e10.refresh_from_db()
    assert e10.placed_date == date(2026, 10, 26)
    uyari = next(u for u in sonuc.warnings if "yan yana" in u)
    assert uyari.startswith("26 Ekim 2026 Pazartesi 1. derste")
    assert "8 öğrenci aynı sınavla yan yana" in uyari


# ===========================================================================
# Ders saatinin ZAMANI: seçime bağlı basım + ikili eğitim vardiyası (20.09.2026)
# ===========================================================================


def _vardiya_takvimi(*, education_model: str = "FULL_DAY") -> tuple[ExamCalendar, dict[str, Any]]:
    """9. sınıfta iki şube, her birinin sınavı; ders saatleri 08:30'dan itibaren."""
    guz, _ = _iki_donem()
    subeler = {
        "9A": sube(9, "A", students=4, start_no=901),
        "9B": sube(9, "B", students=4, start_no=911),
    }
    SchoolConfig.objects.update_or_create(
        pk=SchoolConfig.SINGLETON_PK,
        defaults={
            "school_name": "Test Anadolu Lisesi",
            "education_model": education_model,
            "afternoon_bell_schedule": [
                {"no": i, "name": f"{i}. Ders", "start": f"{12 + i:02d}:00"} for i in range(1, 9)
            ],
        },
    )
    calendar = takvim.create_exam_calendar(
        semester_id=guz.pk, round=1, start_date=date(2026, 10, 26), end_date=date(2026, 11, 6)
    )
    ExamCalendarEntry.objects.filter(calendar=calendar).delete()
    return calendar, subeler


# Altbilgideki düzenleme anı (`print_stamp`): duvar saatine bağlıdır.
_DUZENLEME_DAMGASI = re.compile(r"Düzenleme: \d{2}\.\d{2}\.\d{4} \d{2}:\d{2}")


def _pdf_metni(calendar: ExamCalendar) -> str:
    """Takvim metni, altbilgi damgası HARİÇ.

    Saat iddiaları ızgaraya bakar: damga kalsaydı koşu anı ders saatine denk gelince
    "saat basılmadı" iddiası düşer, "saat basıldı" iddiası yanlış geçerdi. Damga
    bulunamazsa test düşer; biçim değişince süzgeç sessizce boşa dönmesin.
    """
    ham = takvim.render_calendar_pdf(calendar)
    metin = _duz("\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(ham)).pages))
    assert _DUZENLEME_DAMGASI.search(metin), "altbilgi düzenleme damgası bulunamadı"
    return _DUZENLEME_DAMGASI.sub("", metin)


def test_takvim_pdf_saatleri_secime_bagli_basar(monkeypatch: pytest.MonkeyPatch) -> None:
    """`print_period_times` kapalıyken evrakta yalnız ders saati ADI kalır."""
    # Saat bilerek ders saatine denk getirilir: altbilgi damgası "10:10" basar,
    # iddialar yine yalnız ızgaradaki saati görmelidir (06.11.2026 rastgele kırmızı).
    sabit_an = datetime(2026, 10, 27, 10, 10, tzinfo=ZoneInfo("Europe/Istanbul"))
    monkeypatch.setattr(timezone, "now", lambda: sabit_an)
    calendar, _ = _vardiya_takvimi()
    kurs = ders("Coğrafya", levels=[9])
    entry = takvim.add_calendar_entry(calendar=calendar, course_id=kurs.pk, level=9)
    takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=3)

    acik = _pdf_metni(calendar)
    assert "3. Ders" in acik and "10:10" in acik  # varsayılan: saatli (eski davranış)

    takvim.update_exam_calendar(calendar, print_period_times=False)
    kapali = _pdf_metni(calendar)
    assert "3. Ders" in kapali
    assert "10:10" not in kapali


def test_ikili_egitimde_saat_vardiyaya_gore_basilir() -> None:
    """Aynı ders saati sabah ve öğle grubunda FARKLI zamana denk gelir."""
    calendar, subeler = _vardiya_takvimi(education_model="DUAL")
    sections.assign_section_shift(section_ids=[subeler["9B"].pk], shift="AFTERNOON")
    kurs = ders("Coğrafya", levels=[9])
    entry = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=kurs.pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[subeler["9B"].pk],  # yalnız öğle grubunun sınavı
    )
    takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=3)

    metin = _pdf_metni(calendar)

    assert "Öğleden sonra 15:00" in metin  # öğle çizelgesinin 3. dersi
    assert "Sabah 10:10" not in metin  # sabah grubunun o saatte sınavı yok


def test_ikili_egitimde_iki_vardiya_varsa_iki_saat_de_basilir() -> None:
    """Satırda her iki grubun sınavı varsa tek saat yazmak yanıltıcı olurdu."""
    calendar, subeler = _vardiya_takvimi(education_model="DUAL")
    sections.assign_section_shift(section_ids=[subeler["9B"].pk], shift="AFTERNOON")
    cog = ders("Coğrafya", levels=[9])
    tar = ders("Tarih", levels=[9])
    e_sabah = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=cog.pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[subeler["9A"].pk],
    )
    e_ogle = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=tar.pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[subeler["9B"].pk],
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(e_sabah, on_date=gun, period_no=3)
    takvim.place_entry(e_ogle, on_date=gun, period_no=3)

    metin = _pdf_metni(calendar)

    assert "Sabah 10:10" in metin
    assert "Öğleden sonra 15:00" in metin


def test_tam_gun_okulda_vardiya_adi_basilmaz() -> None:
    """Tek oturumlu okulda "Sabah" sözcüğü evraka girmez — gereksiz gürültü."""
    calendar, _ = _vardiya_takvimi()
    kurs = ders("Coğrafya", levels=[9])
    entry = takvim.add_calendar_entry(calendar=calendar, course_id=kurs.pk, level=9)
    takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=3)

    metin = _pdf_metni(calendar)

    assert "10:10" in metin
    assert "Sabah" not in metin


def test_slot_oturumunun_saati_vardiyadan_gelir() -> None:
    """Öğle grubunun sınavından üretilen oturum ÖĞLE çizelgesinden saat alır."""
    calendar, subeler = _vardiya_takvimi(education_model="DUAL")
    sections.assign_section_shift(section_ids=[subeler["9B"].pk], shift="AFTERNOON")
    kurs = ders("Coğrafya", levels=[9])
    entry = takvim.add_calendar_entry(
        calendar=calendar,
        course_id=kurs.pk,
        level=9,
        participant_type="SECTIONS",
        section_ids=[subeler["9B"].pk],
    )
    gun = date(2026, 10, 27)
    takvim.place_entry(entry, on_date=gun, period_no=3)
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)

    session = takvim.create_session_from_slot(calendar, on_date=gun, period_no=3)

    assert session.start_time == time(15, 0)


def test_ayarlanan_ders_saatleri_takvime_yansir() -> None:
    """Ders saatleri artık ayarlanabilir: girilen çizelge evrakta görünür."""
    calendar, _ = _vardiya_takvimi()
    setup_service.update_school_config(
        fields={
            "bell_schedule": [
                {"no": 1, "name": "1. Ders", "start": "09:15"},
                {"no": 2, "name": "2. Ders", "start": "10:05"},
            ]
        }
    )
    kurs = ders("Coğrafya", levels=[9])
    entry = takvim.add_calendar_entry(calendar=calendar, course_id=kurs.pk, level=9)
    takvim.place_entry(entry, on_date=date(2026, 10, 27), period_no=2)

    metin = _pdf_metni(calendar)

    assert "10:05" in metin
    assert "09:20" not in metin  # varsayılan çizelgenin 2. dersi artık geçerli değil


# ===========================================================================
# Vardiya AYRIMI (21.09.2026) — oturtma birimi (gün, ders saati, VARDİYA)
#
# İlk sürümde vardiya yalnız basıma giriyordu; ölçüldüğünde iyimser olduğu
# görüldü: sabah grubunun gerçek sıra açığı, aynı ders saatine öğle grubunun
# sınavı konunca KAYBOLUYORDU (tasarım §2.5). Aşağıdaki testler o vakayı ve
# oturum üretiminin vardiya başına bölünmesini kilitler.
# ===========================================================================


def _vardiya_ayrimi_kurulumu() -> dict[str, Any]:
    """9. sınıf sabah, 11. sınıf öğleden sonra; şube başına 30 öğrenci / 16 sıra."""
    guz, _ = _iki_donem()
    subeler: dict[str, Any] = {}
    no = 5000
    for seviye in (9, 11):
        for harf in "AB":
            s = sube(seviye, harf, students=30, start_no=no)
            no += 40
            subeler[f"{seviye}{harf}"] = s
            salon(f"D-{seviye}{harf}", plan=_ikili_plan(8, 2), linked_section_id=s.pk)
    SchoolConfig.objects.update_or_create(
        pk=SchoolConfig.SINGLETON_PK,
        defaults={"education_model": "DUAL", "exam_period_nos": [1, 2, 3]},
    )
    sections.assign_section_shift(section_ids=[subeler["9A"].pk, subeler["9B"].pk], shift="MORNING")
    sections.assign_section_shift(
        section_ids=[subeler["11A"].pk, subeler["11B"].pk], shift="AFTERNOON"
    )
    calendar = takvim.create_exam_calendar(
        semester_id=guz.pk, round=1, start_date=date(2026, 10, 26), end_date=date(2026, 11, 6)
    )
    ExamCalendarEntry.objects.filter(calendar=calendar).delete()
    return {"calendar": calendar, "subeler": subeler}


def test_obur_vardiyanin_sinavi_siradaki_acigi_kapatmaz() -> None:
    """ÖLÇÜLEN KUSUR: öğle sınavı eklenince sabahın açığı kaybolmamalı.

    9. sınıf (sabah): 60 öğrenci, iki derslik = 32 sıra → 28 öğrenci yan yana.
    Aynı ders saatine 11. sınıfın (öğle) sınavı konsa bile bu değişmez —
    biri 10:10'da, öbürü öğle çizelgesinde sınava girer.
    """
    kurulum = _vardiya_ayrimi_kurulumu()
    calendar = kurulum["calendar"]
    cog = ders("Coğrafya", levels=[9, 10, 11])
    tar = ders("Tarih", levels=[9, 10, 11])
    gun = date(2026, 10, 27)

    e9 = takvim.add_calendar_entry(calendar=calendar, course_id=cog.pk, level=9)
    tek = takvim.place_entry(e9, on_date=gun, period_no=3)
    assert any("28 öğrenci aynı sınavla yan yana" in u for u in tek.warnings)

    e11 = takvim.add_calendar_entry(calendar=calendar, course_id=tar.pk, level=11)
    birlikte = takvim.place_entry(e11, on_date=gun, period_no=3)

    # Sabahın açığı DURUYOR ve hangi oturum olduğu söyleniyor.
    sabah = [u for u in birlikte.warnings if "sabah oturumunda" in u]
    assert sabah and "28 öğrenci aynı sınavla yan yana" in sabah[0]
    # Öğle oturumu da kendi hesabını taşır (o da 60 öğrenci / 32 sıra).
    ogle = [u for u in birlikte.warnings if "öğleden sonra oturumunda" in u]
    assert ogle and "28 öğrenci aynı sınavla yan yana" in ogle[0]
    # Takvim doğrulaması da iki oturumu ayrı ayrı bildirir.
    uyarilar = takvim.calendar_validation(calendar)["warnings"]
    assert len([u for u in uyarilar if "yan yana" in u]) == 2


def test_slottan_vardiya_basina_ayri_oturum_uretilir() -> None:
    """İkili eğitimde bir slot İKİ oturum verir: kendi saati, kendi derslikleri."""
    kurulum = _vardiya_ayrimi_kurulumu()
    calendar = kurulum["calendar"]
    SchoolConfig.objects.filter(pk=SchoolConfig.SINGLETON_PK).update(
        afternoon_bell_schedule=[
            {"no": i, "name": f"{i}. Ders", "start": f"{12 + i:02d}:00"} for i in range(1, 9)
        ]
    )
    cog = ders("Coğrafya", levels=[9, 10, 11])
    tar = ders("Tarih", levels=[9, 10, 11])
    gun = date(2026, 10, 27)
    takvim.place_entry(
        takvim.add_calendar_entry(calendar=calendar, course_id=cog.pk, level=9),
        on_date=gun,
        period_no=3,
    )
    takvim.place_entry(
        takvim.add_calendar_entry(calendar=calendar, course_id=tar.pk, level=11),
        on_date=gun,
        period_no=3,
    )
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)

    oturumlar = takvim.create_sessions_from_slot(calendar, on_date=gun, period_no=3)

    assert len(oturumlar) == 2
    sabah, ogle = oturumlar  # sıra: önce sabah
    assert sabah.start_time == time(10, 10) and ogle.start_time == time(15, 0)
    assert "(Sabah)" in sabah.name and "(Öğleden sonra)" in ogle.name
    # Her oturum YALNIZ kendi vardiyasının derslikleri ve dersleriyle kurulur.
    assert set(sabah.rooms.values_list("room__name", flat=True)) == {"D-9A", "D-9B"}
    assert set(ogle.rooms.values_list("room__name", flat=True)) == {"D-11A", "D-11B"}
    assert list(sabah.courses.values_list("level", flat=True)) == [9]
    assert list(ogle.courses.values_list("level", flat=True)) == [11]


def test_tam_gun_okulda_slot_tek_oturum_verir() -> None:
    """Tam günde davranış birebir eskisi: tek oturum, tek saat."""
    kurulum = _vardiya_ayrimi_kurulumu()
    calendar = kurulum["calendar"]
    SchoolConfig.objects.filter(pk=SchoolConfig.SINGLETON_PK).update(education_model="FULL_DAY")
    cog = ders("Coğrafya", levels=[9, 10, 11])
    tar = ders("Tarih", levels=[9, 10, 11])
    gun = date(2026, 10, 27)
    takvim.place_entry(
        takvim.add_calendar_entry(calendar=calendar, course_id=cog.pk, level=9),
        on_date=gun,
        period_no=3,
    )
    takvim.place_entry(
        takvim.add_calendar_entry(calendar=calendar, course_id=tar.pk, level=11),
        on_date=gun,
        period_no=3,
    )
    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)

    oturumlar = takvim.create_sessions_from_slot(calendar, on_date=gun, period_no=3)

    assert len(oturumlar) == 1
    assert "(Sabah)" not in oturumlar[0].name  # vardiya eki YOK
    assert set(oturumlar[0].rooms.values_list("room__name", flat=True)) == {
        "D-9A",
        "D-9B",
        "D-11A",
        "D-11B",
    }


def test_subeleri_iki_vardiyaya_yayilan_sinav_reddedilir() -> None:
    """Aynı soru kâğıdı iki farklı saatte kullanılamaz — bölmek yerine REDDEDİLİR."""
    kurulum = _vardiya_ayrimi_kurulumu()
    calendar = kurulum["calendar"]
    subeler = kurulum["subeler"]
    # 9/B öğleden sonraya alınırsa 9. sınıf iki oturuma yayılır.
    sections.assign_section_shift(section_ids=[subeler["9B"].pk], shift="AFTERNOON")
    cog = ders("Coğrafya", levels=[9, 10, 11])
    gun = date(2026, 10, 27)
    takvim.place_entry(
        takvim.add_calendar_entry(calendar=calendar, course_id=cog.pk, level=9),
        on_date=gun,
        period_no=3,
    )

    # Onaydan ÖNCE uyarı: idareci oturum üretirken sürprizle karşılaşmasın.
    uyarilar = takvim.calendar_validation(calendar)["warnings"]
    assert any("şubeleri sabah ve öğleden sonra oturumlarına yayılmış" in u for u in uyarilar)

    takvim.submit_calendar(calendar)
    takvim.approve_calendar(calendar)
    with pytest.raises(ValidationError, match="yayılmış"):
        takvim.create_sessions_from_slot(calendar, on_date=gun, period_no=3)
