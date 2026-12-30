"""Sınav takvimi iş mantığı — pencere/CRUD/onay/yerleştirme/doğrulama/grid (F6).

OYS `services_calendar.py`'den UYARLA (tasarım §11: "çekirdek aynen; onay
tek-kullanıcı; bildirim dalı silinir"). View katmanı yalnız bu modülü çağırır.
KS kesimleri:
- `_notify_calendar_event` + çağrıları KESİLDİ (B4 — snackbar yeter).
- Zümre imza köprüsü UYARLANDI (B7 revizyonu): zümre yapısı okul app'inde
  (`okul.SubjectDepartment`) ve takvim başına seçilir; seçim yoksa OYS'nin
  "modül yoksa" dalı (derslerden boş imza çizgileri) yedek yol olarak durur.
- Tatil/kapalı-gün uyarısı KESİLDİ (DD Holiday motoru ALMA) — hafta sonu
  uyarısı durur; `place_entry` imzası değişmedi.
- Zil çizelgesi köprüsü (B6 SADELEŞTİR): `SchoolConfig.bell_schedule` +
  `default_bell_schedule()` — öğe şekli OYS ile birebir {no, name, start};
  saatlerin HESABI `okul.bell` saf modülündedir (ders akışı → çizelge),
  ikili eğitimde vardiya çözümü `_shift_periods`;
  varsayılanın uzunluğu `SchoolConfig.daily_period_count` ayarındadır.
- `created_by`/`by_user` parametreleri düştü (B17); onay damgası ad-snapshot
  (`approved_by_name` + zaman — B12/risk #10, ExamSession emsali).
"""

from __future__ import annotations

import calendar as _calmod
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import TYPE_CHECKING, Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone

from apps.okul import selectors as okul_selectors
from apps.okul.models import (
    MAX_DAILY_PERIOD_COUNT,
    EducationModel,
    SchoolConfig,
    Shift,
)
from apps.sinav.models import (
    ExamAuthority,
    ExamCalendar,
    ExamCalendarEntry,
    ExamCalendarStatus,
    ExamKind,
    ExamSession,
    ExamTrackItem,
    ExamTrackMark,
    ExamTrackMarkStatus,
    ParticipantType,
)
from apps.sinav.official_windows import (
    NationalExam,
    OyssExam,
    OyssSchedule,
    national_exams,
    official_window,
    oyss_schedule,
)

if TYPE_CHECKING:
    from apps.dersler.selectors import EnrollmentIndex
    from apps.sinav.engine import ButterflyFit
    from apps.sinav.models import ExamRoom

# Varsayılan açıklama metni (PDF bunu basar; create sırasında kopyalanır).
# "AÇIKLAMALAR" başlığı metnin İÇİNDE DEĞİL: şablon bölüm başlığını kendisi basar
# (`calendar_pdf.html` section-title) — metne de yazılırsa başlık iki kez çıkardı.
DEFAULT_CALENDAR_DESCRIPTION = (
    "1. Ortak yazılı sınavların soruları, Bakanlıkça yayımlanan konu soru dağılım "
    "tablolarına; Bakanlıkça yayımlanmayan sınıf ve derslerde il sınıf/alan zümrelerinin "
    "oluşturduğu tablolara göre hazırlanır (MEB Ölçme ve Değerlendirme Yönetmeliği md. 5). "
    "Bu sınavlar okul genelinde ortak yapılır (Yazılı ve Uygulamalı Sınavlar Yönergesi "
    "md. 5).\n"
    "2. Ülke, il veya ilçe geneli ortak yazılı sınav yapılacağı duyurulan derslerde ve "
    "tarihlerde okul geneli ayrıca sınav yapılmaz; bu takvim gerektiğinde ilgili "
    "duyurulara göre güncellenir.\n"
    "3. Bir sınıfta bir günde yapılacak yazılı ve uygulamalı sınav sayısının ikiyi "
    "geçmemesi esastır; zorunlu hâllerde bir sınav daha yapılabilir (Ölçme ve "
    "Değerlendirme Yönetmeliği md. 5).\n"
    "4. Geçerli mazereti bulunan öğrencinin sınava katılmama gerekçesi, sınav tarihinden "
    "itibaren en geç 5 iş günü içinde velisi tarafından okul müdürlüğüne yazılı olarak "
    "bildirilir (Yazılı ve Uygulamalı Sınavlar Yönergesi md. 5). Mazereti kabul edilen "
    "öğrenciler, ilgili zümrenin belirleyeceği ve önceden duyurulan tarihte bir defaya "
    "mahsus mazeret sınavına alınır (Ortaöğretim Kurumları Yönetmeliği md. 48).\n"
    "5. Geçerli mazereti olmadan sınava ve mazeret sınavına katılmayan öğrencinin durumu "
    "puanla değerlendirilmez; puan hanesine 'G' yazılır ve bu hane aritmetik ortalamaya "
    "dâhil edilir (Yazılı ve Uygulamalı Sınavlar Yönergesi md. 6).\n"
    "6. Öğrenciler raporlu ve izinli oldukları günlerde sınava alınmaz (Ortaöğretim "
    "Kurumları Yönetmeliği md. 48).\n"
    "7. Sınav sonuçları, sınav tarihini takip eden 10 iş günü içinde öğrencilere duyurulur "
    "ve e-Okul sistemine işlenir (Ortaöğretim Kurumları Yönetmeliği md. 49).\n"
    "8. Sınav günü ve saatlerinde gerekli tedbirler okul müdürlüğünce alınır; takvimde "
    "zorunlu değişiklikler ilgili mevzuat çerçevesinde ayrıca duyurulur."
)

# Varsayılan dipnot — takvim tablosunun altına, açıklamalardan sonra basılır ve
# kullanıcı tarafından düzenlenebilir. AÇIKLAMALAR maddeleriyle çakışmasın diye
# yalnız MAZERET TAKVİMİNİ ve okul dışı makam sınavlarının saatini söyler.
# "İzleyen hafta" bir mevzuat hükmü DEĞİL, okul müdürlüğünün takdiridir
# (YUSY md. 5: okul geneli sınavların mazeret işlemleri okul müdürlüğünce
# yürütülür) — bu yüzden ona madde numarası bağlanmaz.
DEFAULT_CALENDAR_FOOTNOTE = (
    "Okulumuzda yapılan sınavların mazeret sınavları, bu sınav takvimini izleyen "
    "hafta içerisinde okul müdürlüğünce belirlenip duyurulan tarih ve saatlerde "
    "yapılır. Bakanlık ya da İl/İlçe Millî Eğitim Müdürlüğü tarafından yapılan "
    "sınavlar ile bunların mazeret sınavları, ilgili makamın kılavuzunda ilan "
    "edilen tarih ve saatlerde uygulanır (Yazılı ve Uygulamalı Sınavlar "
    "Yönergesi md. 5)."
)

# Dönem + tur → pencere başı ayı. ÖDY md. 5/1-ç'nin 14.11.2026'dan ÖNCEKİ metnidir: bugünkü
# bent ay saymaz, "Bakanlıkça belirlenen takvim" der. Tablo ilan girilmemiş yılın tahminidir.
# donem 1: R1 Ekim, R2 Aralık; donem 2: R1 Mart, R2 Mayıs. Yıl = semester.start_date.year.
_WINDOW_MONTH: dict[tuple[int, int], int] = {
    (1, 1): 10,
    (1, 2): 12,
    (2, 1): 3,
    (2, 2): 5,
}


def default_bell_schedule(period_count: int | None = None) -> list[dict[str, Any]]:
    """B6 — `SchoolConfig.bell_schedule` boşken kullanılan ders saati listesi.

    Öğe şekli OYS sözleşmesiyle birebir (no/name/start). `period_count`
    verilmezse okulun günlük ders saati sayısından (`daily_period_count`)
    türetilir; teneffüs uzunluğu modellenmez (başlangıçlar eşit aralıklıdır) —
    zili farklı çalan okul `bell_schedule`'ı elle doldurur.
    """
    count = (
        int(period_count)
        if period_count is not None
        else int(SchoolConfig.load().daily_period_count)
    )
    count = max(1, min(count, MAX_DAILY_PERIOD_COUNT))
    # Hesap TEK yerde (`okul.bell`): varsayılan akış 08:30'dan 40+10 dakikayla
    # ilerler ve eski sabit listeyle BİREBİR aynı çizelgeyi üretir.
    from apps.okul import bell

    return bell.periods_from_flow(bell.LessonFlow(lesson_count=count))


# --------------------------------------------------------------------------- #
# Statutory pencere + ön tanımlı takvim üretimi
# --------------------------------------------------------------------------- #


def _last_monday(year: int, month: int) -> date:
    """Verilen ay içindeki son Pazartesi."""
    last_day = _calmod.monthrange(year, month)[1]
    d = date(year, month, last_day)
    return d - timedelta(days=(d.weekday()))  # weekday() Pazartesi=0 → geriye kaydır


def _semester_donem(semester: Any) -> int:
    """Dönem sırası (1/2) — SchoolTerm.sequence; yoksa start_date ayına düşer."""
    seq = int(getattr(semester, "sequence", 0) or 0)
    if seq in (1, 2):
        return seq
    return 1 if semester.start_date.month >= 8 else 2


def statutory_window(semester: Any, round_: int) -> tuple[date, date]:
    """Dönem+tur için TAHMİNÎ sınav penceresi (ilanı girilmemiş yıllar).

    ÖDY md. 5/1-ç 14.11.2026'da değişti (RG 33430): sınav haftalarını artık Yönetmelik
    saymaz, Bakanlık belirler. Hesap eski hükmün kuralıdır, bağlayıcı değildir.

    Başlangıç = ilgili ayın son Pazartesisi, bitiş = +11 gün (sonraki hafta Cuma —
    'ay son haftası + ay ilk haftası'); dönem tarihlerine kırpılır. Tur 3 için
    statutory pencere yoktur → dönemin son iki haftası döner (elle düzenlenir).
    """
    donem = _semester_donem(semester)
    year = semester.start_date.year
    month = _WINDOW_MONTH.get((donem, round_))
    if month is None:
        # Tur 3 (il zümre kararı) — dönemin son iki haftası.
        end = semester.end_date
        return (max(semester.start_date, end - timedelta(days=13)), end)
    start = _last_monday(year, month)
    end = start + timedelta(days=11)
    # Dönem sınırlarına kırp.
    start = max(start, semester.start_date)
    end = min(end, semester.end_date)
    if start > end:
        start = semester.start_date
        end = min(semester.end_date, start + timedelta(days=11))
    return (start, end)


#: Tahminin kullanıcıya gösterilen açıklaması (ilan olmayan yıllar). Yürürlükteki hüküm
#: gibi SUNULMAZ: ÖDY md. 5/1-ç sınav haftalarını 14.11.2026'dan beri Bakanlığa bırakır.
_KURAL_KAYNAGI = (
    "“ayın son haftası” kuralıyla hesaplandı; bu kural 14.11.2026'da yürürlükten kalktı, "
    "bağlayıcı olan Bakanlıkça belirlenen takvimdir — Ölçme ve Değerlendirme Yönetmeliği md. 5"
)


@dataclass(frozen=True)
class DefaultWindow:
    """Yeni takvimin ön tarihleri + dayanağı — VARSAYILANDIR, kısıt değil."""

    start: date
    end: date
    source: str
    #: Bakanlığın o yıl için ilan ettiği hafta mı (False: programın tahmini).
    official: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "start_date": self.start.isoformat(),
            "end_date": self.end.isoformat(),
            "source": self.source,
            "official": self.official,
        }


def _school_year_start(semester: Any) -> int:
    """Dönemin ders yılının başladığı takvim yılı (2026-2027 → 2026)."""
    ders_yili = getattr(semester, "school_year", None)
    baslangic = getattr(ders_yili, "start_date", None)
    if baslangic is not None:
        return int(baslangic.year)
    yil = int(semester.start_date.year)
    return yil if _semester_donem(semester) == 1 else yil - 1


def default_window(semester: Any, round_: int) -> DefaultWindow | None:
    """Dönem + tur için ön tanımlı pencere: Bakanlık ilanı varsa o, yoksa tahmin.

    İlan dönem sınırlarına kırpılır; kırpma pencereyi boşaltırsa (dönem tarihleri
    ilanla örtüşmüyor) kural hesabına düşülür. 3. sınavın ilanı ve kuralı yoktur —
    None döner (tarihleri idareci girer).
    """
    if round_ not in (1, 2):
        return None
    donem = _semester_donem(semester)
    ilan = official_window(_school_year_start(semester), donem, round_)
    if ilan is not None:
        start = max(ilan.start, semester.start_date)
        end = min(ilan.end, semester.end_date)
        if start <= end:
            return DefaultWindow(start=start, end=end, source=ilan.source, official=True)
    start, end = statutory_window(semester, round_)
    return DefaultWindow(start=start, end=end, source=_KURAL_KAYNAGI, official=False)


def default_calendar_name(semester: Any, round_: int) -> str:
    donem = _semester_donem(semester)
    return f"{donem}. Dönem {round_}. Sınav Takvimi"


@transaction.atomic
def generate_default_calendars(*, school_year_id: int) -> list[ExamCalendar]:
    """Yılın dönemleri × 2 turu için ön tanımlı takvimleri üretir (idempotent).

    Tarihler `default_window`dan: Bakanlığın o yıl ilan ettiği haftalar, ilan
    yoksa programın tahmini. İkisi de VARSAYILANDIR — idareci düzenler.
    """
    semesters = list(okul_selectors.school_terms(school_year_id=school_year_id))
    created: list[ExamCalendar] = []
    for semester in semesters:
        for round_ in (1, 2):
            if ExamCalendar.objects.filter(semester=semester, round=round_).exists():
                continue
            pencere = default_window(semester, round_)
            if pencere is None:  # tur 1-2'nin penceresi daima vardır (mypy için)
                continue
            calendar = ExamCalendar.objects.create(
                semester=semester,
                round=round_,
                name=default_calendar_name(semester, round_),
                start_date=pencere.start,
                end_date=pencere.end,
                description_text=DEFAULT_CALENDAR_DESCRIPTION,
                footnote_text=DEFAULT_CALENDAR_FOOTNOTE,
            )
            # OYS D-P1: üretilen takvim havuzu DOLU gelir (yalnız round 1-2).
            # Tohumlama takvimi DÜŞÜREMEZ — `create_exam_calendar` ile aynı
            # sertlik: katalog boşsa/seviye eşleşmezse hata yutulur ve idareci
            # havuzu elle doldurur. İki yolun davranışı ayrışmamalı.
            _seed_pool(calendar)
            created.append(calendar)
    return created


def _seed_pool(calendar: ExamCalendar) -> None:
    """Yeni takvimin havuzunu ZORUNLU derslerle tohumlar (round 1-2; hata yutulur).

    Kendi savepoint'inde koşar: yutulan `ValidationError` dış işlemi kirletmez
    (Django atomic bloğunda yakalanan hata, savepoint geri alınmadan devam
    edilirse "broken transaction" üretirdi).
    """
    if calendar.round not in (1, 2):
        return
    try:
        with transaction.atomic():
            fill_calendar_pool(calendar)
    except ValidationError:
        # Tohumlama bir KOLAYLIKTIR; başarısızlığı takvim yaratmayı düşürmez.
        return
    # Bakanlığın ülke geneli sınavları havuzdaki karşılıklarını devralır ve resmî
    # gününe yerleşir (kullanıcı kararı 19.09.2026); ardından OYSS uygulama takvimi
    # okul geneli sınavları resmî gün + ders saatine koyar (22.10.2026). Sıra
    # bilinçli: ülke geneli sınav aynı (düzey, ders) OYSS satırını düşürür. Aynı
    # sertlik — her adım kendi savepoint'inde, hatası öbürünü düşürmez.
    for adim in (apply_national_exams, apply_oyss_schedule):
        try:
            with transaction.atomic():
                adim(calendar)
        except ValidationError:
            continue


# ---------------------------------------------------------------------------
# Ülke geneli ortak yazılı sınavlar (Bakanlık takvimi — 19.09.2026)
# ---------------------------------------------------------------------------
#: Saati henüz yayımlanmamış sınavın girdi notu (saatlisi: `_national_note`).
NATIONAL_EXAM_NOTE = (
    "Bakanlık ülke geneli ortak yazılı sınavı — ders saati Bakanlığın uygulama "
    "esaslarıyla kesinleşir."
)


def _name_key(value: str) -> str:
    """Ders adı eşleştirme anahtarı: Türkçe büyük harf, tek boşluk."""
    from apps.okul.normalize import tr_upper

    return " ".join(tr_upper(value).split())


#: Ortak yazılı sınavın süresi (dakika): bir ders saati resmî saatle ancak başlangıçları
#: arasında bundan az fark varsa çakışır.
_NATIONAL_MINUTES = 40


def _official_shift(shifts: set[str]) -> str:
    """Resmî saatin okunacağı vardiya; iki grup birden giriyorsa sabah (girdi tektir)."""
    if not shifts:
        return ""
    return Shift.MORNING if Shift.MORNING in shifts else Shift.AFTERNOON


def _official_hours(sinav: NationalExam, shift: str) -> tuple[time, time] | None:
    return sinav.afternoon_hours if shift == Shift.AFTERNOON else sinav.hours


def _official_periods(sinav: NationalExam, shift: str) -> list[int]:
    """Resmî saatle çakışan ders saatleri, EN YAKINI önce; saat yayımlanmadıysa boş.

    Kılavuz duvar saati verir (10.30), okulun zili başka zamanda çalabilir: varsayılan
    çizelgede 3. ders 10:10'da başlar. Sınav en yakın ders saatine konur, evraka ve
    oturuma RESMÎ saat yazılır.
    """
    saatler = _official_hours(sinav, shift)
    if saatler is None:
        return []
    hedef = saatler[0].hour * 60 + saatler[0].minute
    adaylar: list[tuple[int, int]] = []
    for p in _shift_periods(shift):
        no = int(p["no"])
        bas = _period_start_time(no, shift)
        if bas is None:
            continue
        fark = abs(bas.hour * 60 + bas.minute - hedef)
        if fark < _NATIONAL_MINUTES:
            adaylar.append((fark, no))
    return [no for _fark, no in sorted(adaylar)]


def _official_time_text(sinav: NationalExam, shifts: set[str]) -> str:
    """Basılacak saat ("10:30-11:10"); ikili eğitimde vardiya adıyla, yayımlanmadıysa boş."""
    parcalar: list[str] = []
    vardiyalar: list[str] = [s for s in (Shift.MORNING, Shift.AFTERNOON) if s in shifts]
    for shift in vardiyalar or [""]:
        saatler = _official_hours(sinav, shift)
        if saatler is None:
            continue
        metin = f"{saatler[0]:%H:%M}-{saatler[1]:%H:%M}"
        parcalar.append(f"{_SHIFT_LABELS[shift]} {metin}" if shift else metin)
    return " / ".join(parcalar)


def _national_note(sinav: NationalExam, shifts: set[str]) -> str:
    saat = _official_time_text(sinav, shifts)
    if not saat:
        return NATIONAL_EXAM_NOTE
    return f"Bakanlık ülke geneli ortak yazılı sınavı — sınav saati {saat} (Bakanlık kılavuzu)."


def _level_shifts(level: int) -> set[str]:
    """Sınıf düzeyindeki şubelerin vardiyaları (tam gün okulda boş küme)."""
    vardiyalar = _section_shifts()
    if not vardiyalar:
        return set()
    return {vardiyalar.get(sid, Shift.MORNING) for sid in _level_section_ids().get(level, [])}


def _at_official_time(entry: ExamCalendarEntry, sinav: NationalExam, shifts: set[str]) -> bool:
    """Girdi resmî gün VE saatte mi? Saati yayımlanmamış sınavda yalnız güne bakılır.

    Oturumu üretilmişse saat OTURUMUNKİDİR (evraka basılan odur); üretilmemişse ders
    saatinin resmî saatle çakışması yeter — hangi ders saatine yazılacağı idarecinindir.
    """
    if entry.authority != ExamAuthority.MINISTRY or entry.placed_date != sinav.on_date:
        return False
    shift = _official_shift(shifts)
    saatler = _official_hours(sinav, shift)
    if saatler is None:
        return True
    if has_live_session(entry) and entry.session is not None:
        return bool(entry.session.start_time == saatler[0])
    periods = _official_periods(sinav, shift)
    return not periods or entry.period_no in periods


def official_exam_times(
    entries: Iterable[ExamCalendarEntry],
) -> dict[int, tuple[time, str]]:
    """Girdi pk → (resmî başlama saati, basılacak metin) — yalnız resmî saatindekiler.

    Evrak, oturum üretimi ve Genel Bakış saati BURADAN alır: ders saatinin zil saati
    (10:10) ülke geneli sınavın saati (10:30) değildir. Girdi resmî saatle çakışmayan
    bir ders saatindeyse sözlükte yoktur (düzeltme çağrısı `calendar_validation`da).
    """
    adaylar = [
        e for e in entries if e.authority == ExamAuthority.MINISTRY and e.placed_date is not None
    ]
    if not adaylar:
        return {}
    vardiyalar = _section_shifts()
    duzey_subeleri = _level_section_ids() if vardiyalar else {}
    sonuc: dict[int, tuple[time, str]] = {}
    for entry in adaylar:
        yil, donem, tur = _oyss_key(entry.calendar)
        for sinav in national_exams(yil, donem, tur):
            if (
                sinav.level != entry.level
                or sinav.on_date != entry.placed_date
                or _name_key(sinav.course_name) != _name_key(entry.course.name)
            ):
                continue
            shifts = _entry_shifts(entry, section_shifts=vardiyalar, level_sections=duzey_subeleri)
            shift = _official_shift(shifts)
            saatler = _official_hours(sinav, shift)
            if saatler is not None and entry.period_no in _official_periods(sinav, shift):
                sonuc[entry.pk] = (saatler[0], _official_time_text(sinav, shifts))
    return sonuc


def _national_time_warnings(calendar: ExamCalendar) -> list[str]:
    """Saati yayımlanmış ülke geneli sınav başka gün ya da saatteyse uyarı (30.12.2026).

    UYARIDIR, ret değil — ama OYSS'den farklı olarak saat de söylenir: kılavuz sınavın
    belirtilen başlama ve bitiş saatlerinde yapılmasını ister (7. bölüm, ö).
    """
    uyarilar: list[str] = []
    for sinav, course_id in _national_plan_rows(calendar):
        shifts = _level_shifts(sinav.level)
        saat = _official_time_text(sinav, shifts)
        if course_id is None or not saat:
            continue
        entry = (
            ExamCalendarEntry.objects.filter(
                calendar=calendar,
                course_id=course_id,
                level=sinav.level,
                exam_kind=ExamKind.WRITTEN,
                authority=ExamAuthority.MINISTRY,
                placed_date__isnull=False,
            )
            .select_related("session", "calendar", "course")
            .first()
        )
        if entry is None or entry.placed_date is None or _at_official_time(entry, sinav, shifts):
            continue
        uyarilar.append(
            f"{entry.course.name} — {_level_display(entry.level)}: ülke geneli sınav "
            f"{sinav.on_date.strftime('%d.%m.%Y')} günü {saat} saatinde yapılır, takvimde "
            f"{entry.placed_date.strftime('%d.%m.%Y')} {entry.period_no}. ders saati "
            f"({sinav.hours_source})."
        )
    return uyarilar


def _national_plan_rows(calendar: ExamCalendar) -> list[tuple[NationalExam, int | None]]:
    """Takvimin dönem + turundaki ülke geneli sınavlar × havuzdaki ders karşılığı.

    Plan, okulun AKTİF ÖĞRENCİSİ olan sınıf düzeylerini kapsar (ortaokul
    satırları, 10. sınıfı olmayan okul dışarıda). Ders adayları havuz
    tohumlamasıyla aynı kaynaktan gelir (ZORUNLU + YAZILI, `taught_course_levels`);
    düzey okulda var ama ders havuzda adıyla bulunamazsa satır `None` ile döner
    ve rapor nedenini söyler — düzeyi derslerden türetmek eksik dersi gizlerdi.
    """
    from apps.dersler import selectors as ders_selectors
    from apps.dersler.models import CourseExamMode, CourseType

    semester = calendar.semester
    sinavlar = national_exams(
        _school_year_start(semester), _semester_donem(semester), int(calendar.round)
    )
    if not sinavlar:
        return []
    pairs = ders_selectors.taught_course_levels(
        semester.school_year_id,
        course_types=[CourseType.COMMON],
        exam_modes=[CourseExamMode.WRITTEN],
    )
    okul_duzeyleri = {
        level for level, count in okul_selectors.active_student_counts_by_level().items() if count
    }
    by_key = {(_name_key(pair.course_name), pair.level): pair.course_id for pair in pairs}
    return [
        (sinav, by_key.get((_name_key(sinav.course_name), sinav.level)))
        for sinav in sinavlar
        if sinav.level in okul_duzeyleri
    ]


def national_exam_plan(calendar: ExamCalendar) -> list[dict[str, Any]]:
    """Takvim sayfasının Bakanlık sınavı bandı: sınav, gün ve takvimdeki durumu.

    `status`: `placed` (Bakanlık sınavı olarak resmî gününde, saati yayımlandıysa o
    saatte) · `pending` (henüz uygulanmadı ya da günü/saati farklı) · `missing_course`
    (ders havuzda yok). `official_time` yayımlanan saattir, yoksa boştur.
    """
    satirlar = []
    for sinav, course_id in _national_plan_rows(calendar):
        shifts = _level_shifts(sinav.level)
        entry = (
            ExamCalendarEntry.objects.filter(
                calendar=calendar,
                course_id=course_id,
                level=sinav.level,
                exam_kind=ExamKind.WRITTEN,
            ).first()
            if course_id is not None
            else None
        )
        if course_id is None:
            durum = "missing_course"
        elif entry is not None and _at_official_time(entry, sinav, shifts):
            durum = "placed"
        else:
            durum = "pending"
        satirlar.append(
            {
                "level": sinav.level,
                "level_label": _level_display(sinav.level),
                "course_name": sinav.course_name,
                "date": sinav.on_date.isoformat(),
                # Gün adı sunucuda: FE'de ISO'dan gün türetmek saat dilimi tuzağıdır.
                "weekday_label": _TR_WEEKDAYS[sinav.on_date.weekday()],
                "source": sinav.source,
                "official_time": _official_time_text(sinav, shifts),
                "time_source": sinav.hours_source,
                "entry_date": entry.placed_date.isoformat()
                if entry is not None and entry.placed_date is not None
                else None,
                "course_id": course_id,
                "entry_id": entry.pk if entry is not None else None,
                "period_no": entry.period_no if entry is not None else None,
                "status": durum,
            }
        )
    return satirlar


@transaction.atomic
def apply_national_exams(calendar: ExamCalendar) -> dict[str, list[str]]:
    """Bakanlık sınavlarını takvime uygular — resmî gün ve saatine.

    Saati yayımlanan sınav resmî saate EN YAKIN ders saatine konur; o saat doluysa başka
    saate kaydırılmaz, nedeni rapora yazılır (yanlış saat sessizce basılmasın). Saati
    yayımlanmayan sınav okulun ilk uygun sınav saatine konur.

    Havuzdaki (ders, düzey, YAZILI) girdisi Bakanlık sınavına döner (o dersin o
    turdaki yazılısı ülke geneli sınavdır — Bakanlık yazısı md. 1), yoksa
    oluşturulur. Yerleştirme `place_entry` ile yapılır (tek kural motoru): okulun
    sınav saatleri sırayla denenir, sert çakışma olan saat atlanır. Girdi
    SABİTLENİR — "yeniden dağıt" kipi onu yerinden oynatmaz. Resmî gün takvim
    aralığı dışındaysa girdi yalnız Bakanlık sınavı olarak işaretlenir ve havuzda
    kalır (görünmeyen bir güne yerleştirilmez); nedeni rapora yazılır.
    İdempotent: zaten resmî gününde (ve yayımlandıysa saatinde) duran girdiye dokunulmaz.
    """
    _ensure_draft(calendar)
    placed: list[str] = []
    unchanged: list[str] = []
    skipped: list[str] = []
    for sinav, course_id in _national_plan_rows(calendar):
        gun = sinav.on_date.strftime("%d.%m.%Y")
        etiket = f"{_level_display(sinav.level)} {sinav.course_name} ({gun})"
        shifts = _level_shifts(sinav.level)
        resmi_saat = _official_time_text(sinav, shifts)
        not_metni = _national_note(sinav, shifts)
        if course_id is None:
            skipped.append(f"{etiket}: ders havuzunda bu adla ve sınıf düzeyinde ders yok")
            continue
        entry = ExamCalendarEntry.objects.filter(
            calendar=calendar, course_id=course_id, level=sinav.level, exam_kind=ExamKind.WRITTEN
        ).first()
        if entry is None:
            try:
                entry = add_calendar_entry(
                    calendar=calendar,
                    course_id=course_id,
                    level=sinav.level,
                    authority=ExamAuthority.MINISTRY,
                    note=not_metni,
                )
            except ValidationError as exc:
                skipped.append(f"{etiket}: {_validation_text(exc)}")
                continue
        if _at_official_time(entry, sinav, shifts):
            unchanged.append(etiket)
            continue
        if has_live_session(entry):
            if resmi_saat and entry.placed_date == sinav.on_date:
                skipped.append(
                    f"{etiket}: bu girdinin oturumu üretilmiş — oturumun başlangıç saatini "
                    f"resmî saate göre düzeltin ({resmi_saat})"
                )
                continue
            skipped.append(f"{etiket}: bu girdinin oturumu üretilmiş — önce oturumu kaldırın")
            continue
        entry.authority = ExamAuthority.MINISTRY
        if not entry.note.strip() or entry.note == NATIONAL_EXAM_NOTE:
            entry.note = not_metni
        entry.save(update_fields=["authority", "note", "updated_at"])
        if not (calendar.start_date <= sinav.on_date <= calendar.end_date):
            skipped.append(
                f"{etiket}: gün takvim aralığı dışında — Bakanlık sınavı olarak havuzda "
                "bekliyor; takvim tarihlerini Bakanlık haftasına çekip yeniden uygulayın"
            )
            continue
        saatler = _official_periods(sinav, _official_shift(shifts))[:1]
        resmi_ders_saati = bool(saatler)
        if not saatler:
            saatler = exam_period_numbers()
            saatler += [no for no in (int(p["no"]) for p in _bell_periods()) if no not in saatler]
        for saat in saatler:
            try:
                with transaction.atomic():
                    place_entry(entry, on_date=sinav.on_date, period_no=saat, pin=True)
            except ValidationError:
                continue
            ek = ""
            # YUSY md. 5: üst makam sınav gününde okul geneli ayrıca sınav yapılmaz.
            if (
                ExamCalendarEntry.objects.filter(
                    calendar=calendar,
                    level=sinav.level,
                    placed_date=sinav.on_date,
                    authority=ExamAuthority.SCHOOL,
                )
                .exclude(pk=entry.pk)
                .exists()
            ):
                ek = " — aynı gün bu sınıf düzeyinde okul sınavı da var, onu başka güne taşıyın"
            resmi = f" (resmî saat {resmi_saat})" if resmi_saat else ""
            placed.append(f"{etiket}: {saat}. ders saati{resmi}{ek}")
            break
        else:
            if resmi_ders_saati:
                skipped.append(
                    f"{etiket}: resmî saate ({resmi_saat}) denk gelen {saatler[0]}. ders "
                    "saatinde bu sınıf düzeyinin başka sınavı var — onu başka güne taşıyıp "
                    "yeniden uygulayın"
                )
            else:
                skipped.append(f"{etiket}: o gün boş ders saati bulunamadı — elle yerleştirin")
    return {"placed": placed, "unchanged": unchanged, "skipped": skipped}


# ---------------------------------------------------------------------------
# OYSS — okul geneli ortak yazılı sınav uygulama takvimi (22.10.2026)
# ---------------------------------------------------------------------------
#: Girdinin notu: gün Bakanlığın takviminden, saat okulun planlamasına açık.
OYSS_NOTE = (
    "OYSS okul geneli ortak yazılı sınavı — gün Bakanlığın uygulama takviminden; okul "
    "müdürlüğü ihtiyaç hâlinde başka ders saati planlayabilir."
)


@dataclass(frozen=True)
class _OyssRow:
    """OYSS takviminin okuldaki karşılığı: (sınav, sınıf düzeyi) + havuz dersi + ders saati."""

    exam: OyssExam
    level: int
    course_id: int | None
    #: Havuzdaki dersin adı ("Seçmeli Matematik", "Birinci Yabancı Dil"); eşleşmediyse boş.
    pool_course_name: str
    #: Eşleşen ders seçmeli mi — seçmeli girdi takvim havuzuna KAPSAMIYLA girer
    #: (`fill_calendar_pool`); kapsamı bilinmeden yaratılırsa sınıf düzeyinin tamamı
    #: sınava giriyor sanılırdı.
    elective: bool
    #: Takvimin bu satıra verdiği ders saati; eşleşmeyen satırda None.
    period_no: int | None


def _oyss_key(calendar: ExamCalendar) -> tuple[int, int, int]:
    """Takvimin (ders yılı başlangıç yılı, dönem, tur) anahtarı."""
    semester = calendar.semester
    return _school_year_start(semester), _semester_donem(semester), int(calendar.round)


def oyss_row_key(level: int, course_name: str) -> str:
    """OYSS ayarındaki ders eşleşmesinin anahtarı: "<düzey>:<AD ANAHTARI>".

    Anahtar Bakanlığın ders adından türer (takvime, tura ya da yıla bağlı değildir):
    okulun seçimi sonraki turlarda da geçerli kalır.
    """
    return f"{int(level)}:{_name_key(course_name)}"


@dataclass(frozen=True)
class _OyssPrefs:
    """Okulun OYSS ayarları (`SchoolConfig.oyss_settings`) — yalnız varsayılandan sapanlar."""

    #: Tek sınavlı günün ders saati; None = Bakanlık takviminin kuralı.
    single_period: int | None = None
    #: İki sınavlı günün ders saatleri (ilk, ikinci); None = Bakanlık takviminin kuralı.
    double_periods: tuple[int, int] | None = None
    #: `oyss_row_key` → havuz dersi kimliği; 0 = bu okulda OYSS uygulanmaz.
    courses: dict[str, int] = field(default_factory=dict)

    @property
    def customized(self) -> bool:
        return bool(self.single_period or self.double_periods or self.courses)


def _oyss_prefs() -> _OyssPrefs:
    """Kayıtlı ayarı HOŞGÖRÜYLE okur: bozuk ya da bayat değer varsayılana düşer.

    Ayar yazılırken doğrulanır (`save_oyss_settings`); buradaki süzgeç sonradan
    bayatlayan değer içindir — gün kısalınca artık olmayan ders saati yok sayılır,
    takvim olmayan bir saate kurulmaz.
    """
    raw = SchoolConfig.load().oyss_settings
    if not isinstance(raw, dict):
        return _OyssPrefs()
    saatler = {int(p["no"]) for p in _bell_periods()}

    def saat(value: Any) -> int | None:
        return value if isinstance(value, int) and value in saatler else None

    tek = saat(raw.get("single_period"))
    cift_ham = raw.get("double_periods")
    cift: tuple[int, int] | None = None
    if isinstance(cift_ham, list) and len(cift_ham) == 2:
        ilk, ikinci = saat(cift_ham[0]), saat(cift_ham[1])
        if ilk is not None and ikinci is not None and ilk != ikinci:
            cift = (ilk, ikinci)
    dersler_ham = raw.get("courses")
    dersler = (
        {
            str(key): int(value)
            for key, value in dersler_ham.items()
            if isinstance(value, int) and value >= 0
        }
        if isinstance(dersler_ham, dict)
        else {}
    )
    return _OyssPrefs(single_period=tek, double_periods=cift, courses=dersler)


def _oyss_period_rule(
    schedule: OyssSchedule, prefs: _OyssPrefs
) -> tuple[tuple[int, tuple[int, ...]], ...]:
    """Günlük sınav sayısı → ders saatleri: Bakanlık kuralı + okulun ayarı."""
    kural = dict(schedule.periods_by_count)
    if prefs.single_period is not None:
        kural[1] = (prefs.single_period,)
    if prefs.double_periods is not None:
        kural[2] = prefs.double_periods
    return tuple(sorted(kural.items()))


def _oyss_periods_for(
    schedule: OyssSchedule, prefs: _OyssPrefs, on_date: date, count: int
) -> tuple[int, ...]:
    """`OyssSchedule.periods_for`un ayarlı hâli. Güne özgü RESMÎ saat (10 Kasım)
    okul ayarından etkilenmez: o saat Bakanlığın o gün için söylediğidir."""
    if count == 1:
        for gun, saat in schedule.day_periods:
            if gun == on_date:
                return (saat,)
    return dict(_oyss_period_rule(schedule, prefs)).get(count, ())


@dataclass(frozen=True)
class _OyssCandidate:
    """OYSS takviminin okulda uygulanabilecek bir satırı — AYAR UYGULANMADAN."""

    exam: OyssExam
    level: int
    #: Kendiliğinden eşleşme: (ders, havuzdaki ad, seçmeli mi); yoksa None.
    default: tuple[int, str, bool] | None


def _oyss_candidates(
    calendar: ExamCalendar,
) -> tuple[OyssSchedule | None, list[_OyssCandidate], dict[int, dict[int, tuple[str, bool]]]]:
    """(takvim, aday satırlar, düzey → {ders: (ad, seçmeli mi)}).

    Üçüncü parça o düzeyde okutulan yazılı sınavlı derslerdir: okulun elle
    eşleştirebileceği seçenekler ve kayıtlı eşleşmenin hâlâ geçerli olup olmadığının
    ölçüsü. Kurallar `_oyss_plan_rows` belge dizgisindedir.
    """
    from apps.dersler import selectors as ders_selectors
    from apps.dersler.models import CourseExamMode, CourseType

    yil, donem, tur = _oyss_key(calendar)
    schedule = oyss_schedule(yil, donem, tur)
    if schedule is None:
        return None, [], {}
    okul_duzeyleri = {
        level for level, count in okul_selectors.active_student_counts_by_level().items() if count
    }
    ulke_geneli = {(s.level, _name_key(s.course_name)) for s in national_exams(yil, donem, tur)}
    haric = {(level, _name_key(ad)) for level, ad in schedule.excluded}
    yil_id = calendar.semester.school_year_id
    acilmayan = ders_selectors.elective_offer_status(yil_id).not_offered_pairs
    # (ad anahtarı, düzey) → (ders, havuzdaki ad, seçmeli mi); zorunlu ders önce gelir.
    havuz: dict[tuple[str, int], tuple[int, str, bool]] = {}
    duzey_dersleri: dict[int, dict[int, tuple[str, bool]]] = {}
    for secmeli, ders_turu in ((False, CourseType.COMMON), (True, CourseType.ELECTIVE)):
        for pair in ders_selectors.taught_course_levels(
            yil_id, course_types=[ders_turu], exam_modes=[CourseExamMode.WRITTEN]
        ):
            if secmeli and (pair.course_id, pair.level) in acilmayan:
                continue
            havuz.setdefault(
                (_name_key(pair.course_name), pair.level),
                (pair.course_id, pair.course_name, secmeli),
            )
            duzey_dersleri.setdefault(pair.level, {}).setdefault(
                pair.course_id, (pair.course_name, secmeli)
            )
    adaylar: list[_OyssCandidate] = []
    for exam in schedule.exams:
        anahtar = _name_key(exam.course_name)
        for level in exam.levels:
            if level not in okul_duzeyleri or (level, anahtar) in haric:
                continue
            if (level, anahtar) in ulke_geneli:
                continue
            eslesme = next(
                (
                    havuz[(_name_key(ad), level)]
                    for ad in (exam.course_name, *exam.pool_names)
                    if (_name_key(ad), level) in havuz
                ),
                None,
            )
            adaylar.append(_OyssCandidate(exam=exam, level=level, default=eslesme))
    return schedule, adaylar, duzey_dersleri


def _oyss_plan_rows(calendar: ExamCalendar) -> tuple[OyssSchedule | None, list[_OyssRow]]:
    """Takvimin dönem + turundaki OYSS sınavları × okulun ders havuzu × ders saati.

    Satırlar okulun AKTİF ÖĞRENCİSİ olan sınıf düzeylerinden kurulur
    (`_national_plan_rows` emsali); OYSS uygulanmayan çiftler (7. ve 11. sınıf
    İngilizce) ve aynı turun ülke geneli sınavı (10. sınıf TDE) düşer. Ders önce
    Bakanlığın adıyla, yoksa takvimin verdiği havuz adlarıyla aranır; bulunamazsa
    satır `course_id=None` ile kalır ve bantta TEK özet satırında görünür (Bakanlık
    tablosu dersleri düzey bloğuyla verir; 9. sınıfta Felsefe okutulmaz — satır
    satır "eksik" demek gürültü olurdu, hiç göstermemek sessiz düşme). e-Okul
    raporuna göre bu yıl AÇILMAYAN seçmeli de karşılıksız sayılır.

    Ders saati sınıf düzeyi + gün başına sayılır: o gün düzeyde EŞLEŞEN kaç OYSS
    sınavı varsa takvimin kuralı ona uygulanır (9. sınıfta Felsefe okutulmuyorsa 6
    Kasım'da Fizik tek sınavdır → 2. ders saati). Aynı gün iki sınavda tablo sırası
    belirleyicidir; belge sırayı söylemez, idareci saatleri takasla değiştirir.

    Okulun OYSS ayarı (19.12.2026, `_oyss_prefs`) üç yerde araya girer: "uygulanmaz"
    işaretli satır düşer, elle seçilen havuz dersi kendiliğinden eşleşmenin yerine
    geçer (ders o düzeyde artık okutulmuyorsa seçim yok sayılır) ve ders saati
    kuralı okulun saatleriyle okunur. Ayar boşken sonuç eskisiyle birebirdir.
    """
    from dataclasses import replace

    schedule, adaylar, duzey_dersleri = _oyss_candidates(calendar)
    if schedule is None:
        return None, []
    prefs = _oyss_prefs()

    def elle_secilen(aday: _OyssCandidate) -> int | None:
        secim = prefs.courses.get(oyss_row_key(aday.level, aday.exam.course_name))
        return secim if secim in duzey_dersleri.get(aday.level, {}) else None

    # Bir havuz dersi bir düzeyde TEK OYSS sınavına bağlanır; iki satır aynı girdiyi
    # paylaşsaydı her uygulama onu iki gün arasında taşırdı. Kayıt bunu reddeder;
    # sonradan doğan çakışmada (ders birleştirme, değişen havuz) elle seçim kazanır,
    # öteki satır karşılıksız kalır.
    elle = {(a.level, elle_secilen(a)) for a in adaylar}
    kullanilan: set[tuple[int, int]] = set()
    rows: list[_OyssRow] = []
    for aday in adaylar:
        eslesme = aday.default
        if prefs.courses.get(oyss_row_key(aday.level, aday.exam.course_name)) == 0:
            continue  # okul: bu sınav bizde OYSS ile yapılmıyor
        secim = elle_secilen(aday)
        if secim is not None:
            ad, secmeli_mi = duzey_dersleri[aday.level][secim]
            eslesme = (secim, ad, secmeli_mi)
        elif eslesme is not None and (aday.level, eslesme[0]) in elle:
            eslesme = None
        if eslesme is not None:
            if (aday.level, eslesme[0]) in kullanilan:
                eslesme = None
            else:
                kullanilan.add((aday.level, eslesme[0]))
        course_id, havuz_adi, secmeli = eslesme or (None, "", False)
        rows.append(
            _OyssRow(
                exam=aday.exam,
                level=aday.level,
                course_id=course_id,
                pool_course_name=havuz_adi,
                elective=secmeli,
                period_no=None,
            )
        )
    # Ders saati: düzey + gün başına eşleşen satırlar TABLO SIRASIYLA.
    gunluk: dict[tuple[int, date], list[int]] = {}
    for i, row in enumerate(rows):
        if row.course_id is not None:
            gunluk.setdefault((row.level, row.exam.on_date), []).append(i)
    for (_, gun), siralar in gunluk.items():
        saatler = _oyss_periods_for(schedule, prefs, gun, len(siralar))
        for sira, i in enumerate(siralar):
            if sira < len(saatler):
                rows[i] = replace(rows[i], period_no=saatler[sira])
    return schedule, rows


#: Ders saati kuralı cümlesindeki sayı adları ("günde tek sınav …, iki sınav …").
_SAYI_ADI = {1: "tek", 2: "iki", 3: "üç"}


def _saatler_metni(saatler: tuple[int, ...]) -> str:
    """(2,) → "2. ders saatinde"; (2, 4) → "2. ve 4. ders saatlerinde"."""
    adlar = [f"{no}." for no in saatler]
    if len(adlar) == 1:
        return f"{adlar[0]} ders saatinde"
    return f"{', '.join(adlar[:-1])} ve {adlar[-1]} ders saatlerinde"


def _oyss_info(schedule: OyssSchedule | None, rows: list[_OyssRow]) -> dict[str, Any] | None:
    """Bandın açıklama satırları — kural metni TEK yerde (ön yüz kopya kural yazmaz)."""
    if schedule is None:
        return None
    prefs = _oyss_prefs()
    kural = ", ".join(
        f"{_SAYI_ADI.get(adet, str(adet))} sınav {_saatler_metni(saatler)}"
        for adet, saatler in _oyss_period_rule(schedule, prefs)
    )
    notlar = [
        f"Günde {kural} uygulanır; süre {schedule.duration_minutes} dakikadır. Aynı gün iki "
        "sınavda Bakanlık tablosunda önce gelen ders önceki saate konur. Okul müdürlüğü "
        "ihtiyaç hâlinde başka ders saati planlayabilir — saati Yerleştirme sekmesinde "
        "değiştirebilirsiniz."
    ]
    for gun, saat in schedule.day_periods:
        notlar.append(
            f"{gun.strftime('%d.%m.%Y')} {_TR_WEEKDAYS[gun.weekday()]} günkü sınav "
            f"{saat}. ders saatinde uygulanabilir; program bu saati kullanır."
        )
    if prefs.customized:
        resmi = ", ".join(
            f"{_SAYI_ADI.get(adet, str(adet))} sınav {_saatler_metni(saatler)}"
            for adet, saatler in schedule.periods_by_count
        )
        notlar.append(
            "Bu liste okulunuzun OYSS ayarıyla kurulmuştur (ders saatleri ya da ders "
            f"eşleşmeleri değiştirilmiş). Bakanlık takviminin kuralı: günde {resmi}."
        )
    notlar.append(
        f"Mazeret sınavları {schedule.makeup_start.strftime('%d.%m.%Y')} – "
        f"{schedule.makeup_end.strftime('%d.%m.%Y')} arasında, okul müdürlüğünün "
        "planlamasıyla OYSS üzerinden yapılır."
    )
    # Havuzda başka adla eşleşen dersin notu (yabancı dil, 11. sınıf seçmelisi) —
    # yalnız o eşleşme gerçekten olduysa ve bir kez.
    notlar.extend(
        dict.fromkeys(
            row.exam.pool_note
            for row in rows
            if row.exam.pool_note
            and row.pool_course_name
            and _name_key(row.pool_course_name) != _name_key(row.exam.course_name)
        )
    )
    return {
        "source": schedule.source,
        "duration_minutes": schedule.duration_minutes,
        "makeup_start": schedule.makeup_start.isoformat(),
        "makeup_end": schedule.makeup_end.isoformat(),
        "notes": notlar,
        "customized": prefs.customized,
    }


def _oyss_plan_dicts(calendar: ExamCalendar, rows: list[_OyssRow]) -> list[dict[str, Any]]:
    """Bant satırları: sınav, gün, ders saati ve takvimdeki durumu (bkz. `oyss_plan`)."""
    ids = {row.course_id for row in rows if row.course_id is not None}
    girdiler = {
        (e.course_id, e.level): e
        for e in ExamCalendarEntry.objects.filter(
            calendar=calendar, exam_kind=ExamKind.WRITTEN, course_id__in=ids
        )
    }
    satirlar = []
    for row in rows:
        entry = girdiler.get((row.course_id, row.level)) if row.course_id is not None else None
        if row.course_id is None:
            durum = "missing_course"
        elif entry is None and row.elective:
            durum = "needs_pool"
        elif entry is not None and entry.placed_date == row.exam.on_date:
            durum = "placed"
        else:
            durum = "pending"
        satirlar.append(
            {
                "level": row.level,
                "level_label": _level_display(row.level),
                "course_name": row.exam.course_name,
                "pool_course_name": row.pool_course_name,
                "date": row.exam.on_date.isoformat(),
                # Gün adı sunucuda: FE'de ISO'dan gün türetmek saat dilimi tuzağıdır.
                "weekday_label": _TR_WEEKDAYS[row.exam.on_date.weekday()],
                "period_no": row.period_no,
                "course_id": row.course_id,
                "entry_id": entry.pk if entry is not None else None,
                "entry_date": (
                    entry.placed_date.isoformat()
                    if entry is not None and entry.placed_date is not None
                    else None
                ),
                "entry_period_no": entry.period_no if entry is not None else None,
                "status": durum,
            }
        )
    return satirlar


def oyss_plan(calendar: ExamCalendar) -> list[dict[str, Any]]:
    """Takvim sayfasının OYSS bandı: sınav, gün, ders saati ve takvimdeki durumu.

    `status`: `placed` (resmî gününde — saati idareci değiştirmiş olabilir) ·
    `pending` (uygulanmadı ya da başka günde) · `missing_course` (ders havuzunda o
    sınıf düzeyinde karşılığı yok — bant tek özet satırında gösterir) · `needs_pool`
    (seçmeli ders takvim havuzunda yok — şube kapsamı Ders Havuzu'nda girilince
    havuz doldurmasıyla girer).
    """
    _, rows = _oyss_plan_rows(calendar)
    return _oyss_plan_dicts(calendar, rows)


def oyss_band(calendar: ExamCalendar) -> dict[str, Any]:
    """Uç gövdesinin OYSS parçası: `{"oyss": satırlar, "oyss_info": bilgi | None}`.

    Satırlar TEK kez hesaplanır (plan birkaç sorgu koşar); bilgi o tur için takvim
    yayımlanmadıysa None'dır ve bant OYSS bölümünü hiç çizmez.
    """
    schedule, rows = _oyss_plan_rows(calendar)
    return {"oyss": _oyss_plan_dicts(calendar, rows), "oyss_info": _oyss_info(schedule, rows)}


def _oyss_period_candidates(row: _OyssRow, schedule: OyssSchedule) -> list[int]:
    """Denenecek ders saatleri: takvimin saati, öteki OYSS saatleri, okulun sınav saatleri, tümü."""
    oyss_saatleri = sorted(
        {no for _, saatler in _oyss_period_rule(schedule, _oyss_prefs()) for no in saatler}
        | {no for _, no in schedule.day_periods}
    )
    adaylar = [row.period_no] if row.period_no is not None else []
    adaylar += oyss_saatleri + exam_period_numbers() + [int(p["no"]) for p in _bell_periods()]
    return list(dict.fromkeys(adaylar))


def oyss_settings(calendar: ExamCalendar) -> dict[str, Any]:
    """OYSS ayarları penceresinin gövdesi (19.12.2026, kullanıcı kararı).

    Ayar OKULA aittir; satırlar ise takvimin dönem + turundaki OYSS sınavlarıdır
    (seçenekler o yılın ders havuzundan gelir). "Uygulanmaz" işaretli satır da
    listelenir — geri alınabilsin. `course_id`: None = kendiliğinden, 0 = uygulanmaz.
    O tur için takvim yayımlanmadıysa satır yoktur, ders saatleri yine düzenlenir.
    """
    from apps.okul.normalize import tr_sort_key

    schedule, adaylar, duzey_dersleri = _oyss_candidates(calendar)
    prefs = _oyss_prefs()
    varsayilan = dict(schedule.periods_by_count) if schedule is not None else {}
    v_tek = (varsayilan.get(1) or (2,))[0]
    v_cift = list(varsayilan.get(2) or (2, 4))
    satirlar = []
    for aday in adaylar:
        anahtar = oyss_row_key(aday.level, aday.exam.course_name)
        secenekler = duzey_dersleri.get(aday.level, {})
        secim = prefs.courses.get(anahtar)
        if secim is not None and secim != 0 and secim not in secenekler:
            secim = None  # bayat seçim: pencere de kendiliğindeni gösterir
        satirlar.append(
            {
                "key": anahtar,
                "level": aday.level,
                "level_label": _level_display(aday.level),
                "course_name": aday.exam.course_name,
                "default_course_id": aday.default[0] if aday.default else None,
                "default_course_name": aday.default[1] if aday.default else "",
                "course_id": secim,
                "options": [
                    {"id": course_id, "name": ad}
                    for course_id, (ad, _) in sorted(
                        secenekler.items(), key=lambda kv: tr_sort_key(kv[1][0])
                    )
                ],
            }
        )
    return {
        "single_period": prefs.single_period or v_tek,
        "double_periods": list(prefs.double_periods or v_cift),
        "default_single_period": v_tek,
        "default_double_periods": v_cift,
        "period_options": [int(p["no"]) for p in _bell_periods()],
        "rows": satirlar,
    }


@transaction.atomic
def save_oyss_settings(calendar: ExamCalendar, data: Any) -> dict[str, Any]:
    """OYSS ayarlarını doğrulayıp kaydeder; pencerenin güncel gövdesini döner.

    YALNIZ varsayılandan sapan değer saklanır: Bakanlık sonraki turda kuralı
    değiştirirse dokunmamış okul yeni kurala kendiliğinden geçer. Kayıt takvime
    DOKUNMAZ — yerleşmiş sınav yerinde kalır, idareci "Takvime uygula"ya basar
    (resmî gününde duran sınavın saati yine idarecinindir). Bu yüzden onaylı takvimde
    de kaydedilebilir: ayar okula aittir, takvime değil.
    """
    if not isinstance(data, dict):
        raise ValidationError("OYSS ayarları geçersiz.")
    mevcut = oyss_settings(calendar)
    saatler = set(mevcut["period_options"])

    def saat(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError("Ders saati tam sayı olmalı.")
        if value not in saatler:
            raise ValidationError(
                f"{value}. ders saati yok — okulun ders saatleri Ayarlar'daki çizelgeden gelir."
            )
        return int(value)

    tek = saat(data.get("single_period"))
    cift_ham = data.get("double_periods")
    if not isinstance(cift_ham, list) or len(cift_ham) != 2:
        raise ValidationError("İki sınavlı gün için iki ders saati seçin.")
    cift = [saat(cift_ham[0]), saat(cift_ham[1])]
    if cift[0] == cift[1]:
        raise ValidationError("İki sınavlı günde iki sınav aynı ders saatinde olamaz.")

    dersler_ham = data.get("courses") or {}
    if not isinstance(dersler_ham, dict):
        raise ValidationError("Ders eşleşmeleri geçersiz.")
    satirlar = {row["key"]: row for row in mevcut["rows"]}
    # Bu turun penceresinde görünmeyen kayıtlı seçimler (başka turun dersi) korunur.
    dersler = {k: v for k, v in _oyss_prefs().courses.items() if k not in satirlar}
    for anahtar, secim in dersler_ham.items():
        row = satirlar.get(str(anahtar))
        if row is None:
            raise ValidationError("OYSS takviminde böyle bir sınav yok.")
        if secim is None:
            continue
        if isinstance(secim, bool) or not isinstance(secim, int) or secim < 0:
            raise ValidationError("Ders eşleşmesi geçersiz.")
        if secim != 0 and secim not in {o["id"] for o in row["options"]}:
            raise ValidationError(
                f"{row['course_name']} — {row['level_label']}: seçilen ders o sınıf düzeyinde "
                "okutulan yazılı sınavlı bir ders değil."
            )
        if secim == row["default_course_id"]:
            continue  # kendiliğinden eşleşmeyle aynı — saklanmaz
        dersler[str(anahtar)] = secim

    bagli: dict[tuple[int, int], str] = {}
    for anahtar, row in satirlar.items():
        ders_id = dersler.get(anahtar, row["default_course_id"])
        if not ders_id:
            continue  # karşılıksız ya da "uygulanmaz"
        onceki = bagli.setdefault((row["level"], ders_id), row["course_name"])
        if onceki != row["course_name"]:
            raise ValidationError(
                f"{row['level_label']}: {onceki} ve {row['course_name']} sınavları aynı derse "
                "bağlanamaz. Birini başka bir derse bağlayın ya da “Bu okulda OYSS "
                "uygulanmaz” diye işaretleyin."
            )

    kayit: dict[str, Any] = {}
    if tek != mevcut["default_single_period"]:
        kayit["single_period"] = tek
    if cift != mevcut["default_double_periods"]:
        kayit["double_periods"] = cift
    if dersler:
        kayit["courses"] = dersler
    config = SchoolConfig.load()
    config.oyss_settings = kayit
    config.save(update_fields=["oyss_settings", "updated_at"])
    return oyss_settings(calendar)


@transaction.atomic
def apply_oyss_schedule(calendar: ExamCalendar) -> dict[str, list[str]]:
    """OYSS uygulama takvimini takvime uygular — resmî gününe, takvimin ders saatine.

    `apply_national_exams` deseni, üç farkla: girdi OKUL sınavı kalır (OYSS sınavı
    okul geneli ortak yazılı sınavdır — makam değişmez); saat takvimden gelir
    (dolu ya da tanımsızsa öteki OYSS saati, okulun sınav saatleri, sonra tüm ders
    saatleri denenir ve sapma rapora yazılır); seçmeli ders havuzda yoksa
    YARATILMAZ (kapsamı bilinmeden sınıf düzeyinin tamamı sınava giriyor sanılırdı).
    Yerleştirme `place_entry` ile (tek kural motoru) ve SABİTLENEREK yapılır.
    İdempotent: resmî gününde duran girdiye dokunulmaz — saati idarecinindir
    (takvim: "İhtiyaç hâlinde okul müdürlüğünün planlaması doğrultusunda farklı bir
    ders saatinde de sınav uygulaması yapılabilecektir").
    """
    _ensure_draft(calendar)
    placed: list[str] = []
    unchanged: list[str] = []
    skipped: list[str] = []
    schedule, rows = _oyss_plan_rows(calendar)
    if schedule is None:
        return {"placed": placed, "unchanged": unchanged, "skipped": skipped}
    karsiliksiz = 0
    for row in rows:
        gun = row.exam.on_date.strftime("%d.%m.%Y")
        etiket = (
            f"{_level_display(row.level)} {row.pool_course_name or row.exam.course_name} ({gun})"
        )
        if row.course_id is None:
            karsiliksiz += 1
            continue
        entry = ExamCalendarEntry.objects.filter(
            calendar=calendar, course_id=row.course_id, level=row.level, exam_kind=ExamKind.WRITTEN
        ).first()
        if entry is None:
            if row.elective:
                skipped.append(
                    f"{etiket}: seçmeli ders takvim havuzunda yok — Ders Havuzu ekranında "
                    "şubelerini girin, sonra havuzu doldurup yeniden uygulayın"
                )
                continue
            try:
                entry = add_calendar_entry(
                    calendar=calendar, course_id=row.course_id, level=row.level, note=OYSS_NOTE
                )
            except ValidationError as exc:
                skipped.append(f"{etiket}: {_validation_text(exc)}")
                continue
        if entry.placed_date == row.exam.on_date:
            unchanged.append(etiket)
            continue
        if has_live_session(entry):
            skipped.append(f"{etiket}: bu girdinin oturumu üretilmiş — önce oturumu kaldırın")
            continue
        if not (calendar.start_date <= row.exam.on_date <= calendar.end_date):
            skipped.append(
                f"{etiket}: gün takvim aralığı dışında — takvim tarihlerini Bakanlık "
                "haftasına çekip yeniden uygulayın"
            )
            continue
        for saat in _oyss_period_candidates(row, schedule):
            try:
                with transaction.atomic():
                    place_entry(entry, on_date=row.exam.on_date, period_no=saat, pin=True)
            except ValidationError:
                continue
            if not entry.note.strip():
                entry.note = OYSS_NOTE
                entry.save(update_fields=["note", "updated_at"])
            ek = ""
            if row.period_no is not None and saat != row.period_no:
                ek = f" — takvimdeki {row.period_no}. ders saati kullanılamadı"
            placed.append(f"{etiket}: {saat}. ders saati{ek}")
            break
        else:
            skipped.append(f"{etiket}: o gün boş ders saati bulunamadı — elle yerleştirin")
    if karsiliksiz:
        # Tek özet satırı: ayrıntı bantta listelenir (düzeyde okutulmayan ders olağandır).
        skipped.append(
            f"{karsiliksiz} OYSS sınavının ders havuzunda o sınıf düzeyinde karşılığı yok — "
            "ders o düzeyde okutulmuyorsa işlem gerekmez"
        )
    return {"placed": placed, "unchanged": unchanged, "skipped": skipped}


@transaction.atomic
def apply_ministry_schedules(calendar: ExamCalendar) -> dict[str, dict[str, list[str]]]:
    """Takvim sayfasının "Takvime uygula"sı: önce ülke geneli, sonra OYSS (tek işlem)."""
    return {"national": apply_national_exams(calendar), "oyss": apply_oyss_schedule(calendar)}


def _oyss_day_warnings(calendar: ExamCalendar) -> list[str]:
    """OYSS sınavı resmî gününden başka güne yerleştirilmişse uyarı (22.10.2026).

    UYARIDIR: takvim tarihi idarecinin kararıdır (sınav haftaları emsali) — mücbir
    sebepte yeni tarihi il millî eğitim müdürlüğü belirler (kılavuz Genel
    Açıklamalar d). Ders saati farkı uyarılmaz; saat okulun planlamasına açıktır.
    """
    schedule, rows = _oyss_plan_rows(calendar)
    if schedule is None:
        return []
    resmi = {(row.course_id, row.level): row for row in rows if row.course_id is not None}
    if not resmi:
        return []
    uyarilar: list[str] = []
    for entry in (
        ExamCalendarEntry.objects.filter(
            calendar=calendar,
            exam_kind=ExamKind.WRITTEN,
            placed_date__isnull=False,
            course_id__in={course_id for course_id, _ in resmi},
        )
        .select_related("course")
        .order_by("placed_date", "level", "pk")
    ):
        row = resmi.get((entry.course_id, entry.level))
        if row is None or entry.placed_date is None or entry.placed_date == row.exam.on_date:
            continue
        uyarilar.append(
            f"{entry.course.name} — {_level_display(entry.level)}: OYSS uygulama takviminde "
            f"sınav günü {row.exam.on_date.strftime('%d.%m.%Y')}, takvimde "
            f"{entry.placed_date.strftime('%d.%m.%Y')} — OYSS sınavları belirlenen günde "
            "yapılır (OYSS Uygulama Kılavuzu, Genel Açıklamalar d)."
        )
    return uyarilar


@transaction.atomic
def create_exam_calendar(
    *,
    semester_id: int,
    round: int,  # noqa: A002 — OYS API yüzeyi (gövde alanı adı)
    start_date: date,
    end_date: date,
    name: str | None = None,
) -> ExamCalendar:
    """Yeni sınav takvimi; 1. ve 2. turda havuz ZORUNLU derslerle tohumlanır.

    Kullanıcı geri bildirimi (31.08.2026): idareci takvimi yaratır yaratmaz
    zorunlu yazılı derslerin havuzda hazır olmasını bekliyor — tek tek ekleme
    "çok uzun sürüyor". Tohumlama `_seed_pool` ile ve HATA YUTULARAK yapılır:
    katalog boşsa ya da hiçbir seviye eşleşmiyorsa takvim yine yaratılır.
    3. turda tohumlama YOKTUR (havuzu elle doldurulur — `fill_calendar_pool`
    o turu zaten reddeder).
    """
    semester = okul_selectors.get_school_term(semester_id)
    if semester is None:
        raise ValidationError({"semester_id": "Dönem bulunamadı."})
    if round not in (1, 2, 3):
        raise ValidationError({"round": "Sınav turu 1-3 aralığında olmalı."})
    if start_date > end_date:
        raise ValidationError({"end_date": "Bitiş tarihi başlangıçtan önce olamaz."})
    if ExamCalendar.objects.filter(semester=semester, round=round).exists():
        raise ValidationError({"round": "Bu dönem ve tur için takvim zaten var."})
    created: ExamCalendar = ExamCalendar.objects.create(
        semester=semester,
        round=round,
        name=(name or default_calendar_name(semester, round)).strip(),
        start_date=start_date,
        end_date=end_date,
        description_text=DEFAULT_CALENDAR_DESCRIPTION,
        footnote_text=DEFAULT_CALENDAR_FOOTNOTE,
    )
    _seed_pool(created)
    return created


def _ensure_draft(calendar: ExamCalendar) -> None:
    if calendar.status != ExamCalendarStatus.DRAFT:
        raise ValidationError("Yalnız taslak durumundaki takvim düzenlenebilir.")


@transaction.atomic
def update_exam_calendar(
    calendar: ExamCalendar,
    *,
    name: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    description_text: str | None = None,
    footnote_text: str | None = None,
    print_period_times: bool | None = None,
) -> ExamCalendar:
    _ensure_draft(calendar)
    if name is not None:
        # Takvim adı PDF başlığına ve slottan üretilen oturumun adına basılır.
        # Oluşturma boş adı varsayılana düşürür; güncelleme eskiden boş adı
        # olduğu gibi yazıyordu (model `blank=False` iken).
        if not name.strip():
            raise ValidationError({"name": "Takvim adı boş olamaz."})
        calendar.name = name.strip()
    if start_date is not None:
        calendar.start_date = start_date
    if end_date is not None:
        calendar.end_date = end_date
    if calendar.start_date > calendar.end_date:
        raise ValidationError({"end_date": "Bitiş tarihi başlangıçtan önce olamaz."})
    if description_text is not None:
        calendar.description_text = description_text
    if footnote_text is not None:
        calendar.footnote_text = footnote_text
    if print_period_times is not None:
        calendar.print_period_times = bool(print_period_times)
    calendar.save()
    return calendar


def remove_exam_calendar(calendar: ExamCalendar) -> None:
    _ensure_draft(calendar)
    # OYS Tur 644: girdi-düzeyi koruma takvim silme yolunda atlatılamaz —
    # CANLI oturuma bağlı girdisi olan takvim topluca silinemez.
    bound_session_ids = ExamCalendarEntry.objects.filter(
        calendar=calendar, session__isnull=False
    ).values_list("session_id", flat=True)
    if ExamSession.objects.filter(pk__in=list(bound_session_ids)).exists():
        raise ValidationError(
            "Oturumu üretilmiş girdileri olan takvim silinemez — önce oturumları kaldırın."
        )
    calendar.delete()


# --------------------------------------------------------------------------- #
# Onay akışı — tek kullanıcı (B12): SUBMITTED tek tıkla geçilir; APPROVED
# kilidi ve damgalar KORUNUR (risk #10). Bildirim dalı KESİLDİ (B4).
# --------------------------------------------------------------------------- #


def submit_calendar(calendar: ExamCalendar) -> ExamCalendar:
    if calendar.status != ExamCalendarStatus.DRAFT:
        raise ValidationError("Yalnız taslak takvim onaya sunulabilir.")
    calendar.status = ExamCalendarStatus.SUBMITTED
    calendar.submitted_at = timezone.now()
    calendar.save(update_fields=["status", "submitted_at", "updated_at"])
    return calendar


def approve_calendar(calendar: ExamCalendar, *, approved_by_name: str = "") -> ExamCalendar:
    from apps.sinav.services import _default_stamp_name

    if calendar.status != ExamCalendarStatus.SUBMITTED:
        raise ValidationError("Yalnız onaya sunulmuş takvim onaylanabilir.")
    calendar.status = ExamCalendarStatus.APPROVED
    calendar.approved_by_name = " ".join((approved_by_name or "").split()) or _default_stamp_name()
    calendar.approved_at = timezone.now()
    calendar.save(update_fields=["status", "approved_by_name", "approved_at", "updated_at"])
    return calendar


def reopen_calendar(calendar: ExamCalendar) -> ExamCalendar:
    """SUBMITTED|APPROVED → DRAFT. Üretilmiş oturumlara DOKUNMAZ (kendi yaşam
    döngüsü); damgaları SİLMEZ (tarihçe — OYS ile birebir)."""
    if calendar.status == ExamCalendarStatus.DRAFT:
        raise ValidationError("Takvim zaten taslak durumunda.")
    calendar.status = ExamCalendarStatus.DRAFT
    calendar.save(update_fields=["status", "updated_at"])
    return calendar


# --------------------------------------------------------------------------- #
# Havuz + yerleştirme
# --------------------------------------------------------------------------- #


@dataclass
class PlacementResult:
    entry: ExamCalendarEntry
    warnings: list[str] = field(default_factory=list)


def _validate_entry_participants(
    *, level: int, participant_type: str, section_ids: list[int] | None
) -> tuple[str, list[int]]:
    """Takvim girdisinin katılımcı kapsamını doğrular → (tip, temiz şube listesi).

    Emsal `services._validate_participant_refs`, ama YÖN TERSTİR: oturum
    dersinde seviye şubelerden TÜRETİLİR; takvim girdisinde `level` zorunlu
    alandır ve `(takvim, ders, seviye, tür)` teklik anahtarının parçasıdır —
    bu yüzden seviye GİRDİ, şubeler ona karşı denetlenir. Mesaj kalıbı oturum
    tarafıyla aynı tutuldu (idareci aynı cümleyi iki ekranda görsün).

    Canlılık denetimi bedavadır: `get_class_section` soft-delete süzgeçli
    manager'dan okur, silinmiş şube `None` döner. Şube kimlikleri sıra
    korunarak teklenir (`dict.fromkeys` — oturum tarafındaki desen).
    KÜME KİMLİĞİ BURAYA GİRMEZ (CLAUDE.md §3): arayüz kümeyi somut pk
    listesine açar; kayda yalnız şube pk'leri yazılır.
    """
    from apps.dersler.services import level_label

    if participant_type == ParticipantType.MAKEUP:
        # Üçüncü tip takvimde YOK (CLAUDE.md §3); aksi hâlde aşağıdaki şube dalı
        # onu sessizce "Seçili şubeler"e çevirirdi.
        raise ValidationError(
            {
                "participant_type": "Takvimde katılımcılar sınıf düzeyi ya da şubelerdir; "
                "mazeretli öğrenciler yalnız mazeret sınavı oturumunda seçilir."
            }
        )
    if participant_type not in ParticipantType.values:
        raise ValidationError(
            {"participant_type": f"Geçersiz katılımcı tipi: {participant_type!r}."}
        )
    if participant_type == ParticipantType.LEVEL:
        # Seviye genelinde şube listesi ANLAMSIZDIR — sessizce temizlenir
        # (tip değiştirilince eski seçim artık kalmasın).
        return (ParticipantType.LEVEL, [])
    clean: list[int] = []
    for raw in section_ids or []:
        try:
            clean.append(int(raw))
        except (TypeError, ValueError):
            raise ValidationError({"section_ids": f"Geçersiz şube kimliği: {raw!r}."}) from None
    if not clean:
        raise ValidationError({"section_ids": "Şube bazlı atamada en az bir şube seçin."})
    for sid in clean:
        section = okul_selectors.get_class_section(sid)
        if section is None:
            raise ValidationError(
                {"section_ids": "Seçilen şubelerden biri bulunamadı (silinmiş olabilir)."}
            )
        if int(section.class_level) != int(level):
            raise ValidationError(
                {
                    "section_ids": f"'{section.class_label}' şubesi {level_label(level)} "
                    "düzeyinde değil; her sınıf düzeyi için ayrı girdi ekleyin."
                }
            )
    return (ParticipantType.SECTIONS, list(dict.fromkeys(clean)))


def participant_scope_label(participant_type: str, section_ids: list[int] | None) -> str:
    """Kapsam rozeti metni — ızgara hücresi, havuz tablosu ve API AYNI metni basar."""
    if participant_type == ParticipantType.SECTIONS:
        return f"{len(section_ids or [])} şube"
    return str(ParticipantType.LEVEL.label)


@transaction.atomic
def add_calendar_entry(
    *,
    calendar: ExamCalendar,
    course_id: int,
    level: int,
    exam_kind: str = ExamKind.WRITTEN,
    is_butterfly: bool = True,
    authority: str = ExamAuthority.SCHOOL,
    participant_type: str = ParticipantType.LEVEL,
    section_ids: list[int] | None = None,
    note: str = "",
) -> ExamCalendarEntry:
    _ensure_draft(calendar)
    if exam_kind not in ExamKind.values:
        raise ValidationError({"exam_kind": "Geçersiz sınav türü."})
    if authority not in ExamAuthority.values:
        raise ValidationError({"authority": "Geçersiz hazırlayan makam."})
    # OYS Tur 644: ders + seviye uyumu HAVUZA EKLENİRKEN doğrulanır — uyumsuzluk
    # onay SONRASI oturum üretiminde patlayıp slotun tamamını engelliyordu.
    from apps.dersler import selectors as ders_selectors
    from apps.dersler.services import level_label

    course = ders_selectors.get_course(course_id, active_only=True)
    if course is None:
        raise ValidationError({"course_id": "Ders bulunamadı (veya pasif)."})
    if level not in course.levels:
        raise ValidationError(
            {
                "level": f"'{course.name}' dersi {level_label(level)} düzeyinde "
                "okutulmuyor (Ders Havuzu tanımı)."
            }
        )
    # Kapsam doğrulaması ders+seviye uyumundan SONRA: "şube seviyede değil"
    # hatası ancak seviyenin kendisi geçerliyken anlamlıdır.
    ptype, sections = _validate_entry_participants(
        level=level, participant_type=participant_type, section_ids=section_ids
    )
    if ExamCalendarEntry.objects.filter(
        calendar=calendar, course_id=course_id, level=level, exam_kind=exam_kind
    ).exists():
        raise ValidationError({"course_id": "Bu ders + seviye + tür havuzda zaten var."})
    entry: ExamCalendarEntry = ExamCalendarEntry.objects.create(
        calendar=calendar,
        course_id=course_id,
        level=level,
        exam_kind=exam_kind,
        is_butterfly=is_butterfly,
        authority=authority,
        participant_type=ptype,
        section_ids=sections,
        note=note.strip(),
    )
    return entry


def _validation_text(exc: ValidationError) -> str:
    """ValidationError'dan tek satırlık Türkçe mesaj (skipped raporu için)."""
    if hasattr(exc, "message_dict"):
        messages = [m for values in exc.message_dict.values() for m in values]
    else:
        messages = list(exc.messages)
    return messages[0] if messages else "doğrulama hatası"


@transaction.atomic
def fill_calendar_pool(calendar: ExamCalendar) -> dict[str, Any]:
    """Havuzu ZORUNLU + YAZILI derslerle doldurur (OYS Tur 647 / ADR-0044 k. 12).

    KS sapması (B6/B8): OYS kaynağı canlı ders programıydı; KS'de kaynak
    `dersler.selectors.taught_course_levels` — aktif katalog × (ders seviyeleri
    ∩ okul seviyeleri ∩ öğrencisi olan seviyeler). İdempotent: var olan
    (ders, seviye, YAZILI) `existed`'a düşer; reddedilen çift SESSİZCE
    DÜŞÜRÜLMEZ — `skipped`'a nedeniyle yazılır. Round 3 havuzu ELLE doldurulur.

    SAPMA (31.08.2026 kullanıcı geri bildirimi): kaynak artık kataloğun
    TAMAMI DEĞİL, yalnız ZORUNLU (`CourseType.COMMON`) ve YAZILI
    (`CourseExamMode.WRITTEN`) derslerdir. Anadolu Lisesi kataloğunda 19 ortak
    + 45 seçmeli satır seviyelere açılınca ~175 havuz girdisi oluşuyor, idareci
    gerçekte sınav yapılacak ~30 tanesi kalana dek satırları tek tek siliyordu.
    Uygulama sınavı yapılan (Beden/Görsel/Müzik/Spor) ve sınavı olmayan
    (Rehberlik) dersler `exam_mode` sayesinde havuza hiç girmez. Kenar durumlar
    (uygulama sınavı, kelebek-değil, üst makam sınavı) elle ekleme formunda
    durur. Dönüş sözlüğünün ŞEKLİ DEĞİŞMEDİ.

    GENİŞLEME (03.09.2026): YAZILI seçmeli dersler artık ŞUBE KAPSAMI GİRİLMİŞSE
    kendiliğinden havuza girer (`dersler.selectors.course_section_map`) ve
    kapsam girdiye ön-dolar. 31.08.2026'da seçmeliler bilerek dışarıda
    bırakılmıştı: kimin aldığı bilinmediğinden ~175 satır oluşuyor ve idareci
    tek tek siliyordu. Bilgi artık ders havuzunda yaşıyor — "hangi şubeler
    alıyor" bir kez girilir, dört takvimde de kullanılır. Kapsamı GİRİLMEMİŞ
    seçmeli sessizce düşmez: `skipped`'a nedeniyle yazılır ve seçim diyaloğundan
    elle eklenebilir (`elective_pool_options` durmaya devam eder).
    """
    from apps.dersler import selectors as ders_selectors
    from apps.dersler import services as ders_services
    from apps.dersler.models import CourseExamMode, CourseType

    _ensure_draft(calendar)
    if calendar.round == 3:
        raise ValidationError(
            "3. sınav takviminin havuzu elle doldurulur — otomatik doldurma yalnız "
            "1. ve 2. ortak sınav takvimlerinde geçerlidir."
        )
    # Katalog damgası eşitse ucuz; sürümle gelen yeni çizelge dosyası ya da ayar
    # değişikliği ders listesi hiç açılmadan havuza yansısın (tasarım §7.2).
    ders_services.ensure_seeded()
    year_id = calendar.semester.school_year_id
    pairs = ders_selectors.taught_course_levels(
        year_id,
        course_types=[CourseType.COMMON],
        exam_modes=[CourseExamMode.WRITTEN],
    )
    # Şube kapsamı girilmiş YAZILI seçmeliler: kapsamıyla birlikte havuza girer.
    section_map = ders_selectors.course_section_map(year_id)
    elective_pairs = ders_selectors.taught_course_levels(
        year_id,
        course_types=[CourseType.ELECTIVE],
        exam_modes=[CourseExamMode.WRITTEN],
    )
    live_pairs = set(
        ExamCalendarEntry.objects.filter(calendar=calendar, exam_kind=ExamKind.WRITTEN).values_list(
            "course_id", "level"
        )
    )
    # e-Okul seçmeli raporuna göre bu yıl AÇILMAYAN seçmeliler (19.09.2026, kullanıcı
    # kararı): atlananlar listesine tek tek yazılmaz — tek özet satırı düşer, ayrıntı
    # Ders Havuzu'ndadır. Sessiz düşme değil: sayı ve nerede görüleceği söylenir.
    acilmayan = ders_selectors.elective_offer_status(year_id).not_offered_pairs
    acilmayan_sayisi = 0
    created: list[str] = []
    existed: list[str] = []
    skipped: list[str] = []
    adaylar = [(pair, False) for pair in pairs] + [(pair, True) for pair in elective_pairs]
    for pair, secmeli in adaylar:
        label = f"{pair.course_name} — {_level_display(pair.level)}"
        kapsam = section_map.get((pair.course_id, pair.level))
        if secmeli and (pair.course_id, pair.level) in acilmayan:
            acilmayan_sayisi += 1
            continue
        if secmeli and not kapsam:
            skipped.append(
                f"{label} (şubeleri girilmemiş — Ders Havuzu ekranında tanımlayın "
                "ya da seçmeli seçim penceresinden ekleyin)"
            )
            continue
        if (pair.course_id, pair.level) in live_pairs:
            existed.append(label)
            continue
        try:
            # add_calendar_entry iç içe atomic (savepoint) — tek çiftin reddi
            # koşunun kalanını geri almaz; varsayılanlar YAZILI + kelebek.
            add_calendar_entry(
                calendar=calendar,
                course_id=pair.course_id,
                level=pair.level,
                participant_type=(ParticipantType.SECTIONS if kapsam else ParticipantType.LEVEL),
                section_ids=(list(kapsam) if kapsam else None),
            )
        except ValidationError as exc:
            skipped.append(f"{label} ({_validation_text(exc)})")
            continue
        created.append(label)
    if acilmayan_sayisi:
        skipped.append(
            f"{acilmayan_sayisi} seçmeli ders–sınıf düzeyi bu yıl açılmadı (e-Okul seçmeli "
            "raporunda öğrencisi yok) — Ders Havuzu'nda ayrıca listelenir"
        )
    return {
        "created": created,
        "existed": existed,
        "skipped": skipped,
        "total_pairs": len(pairs) + len(elective_pairs),
    }


def _bulk_item_int(item: dict[str, Any], key: str) -> int | None:
    """Toplu ekleme kaleminden tam sayı alan (bozuksa None — kalem skipped'a düşer)."""
    try:
        return int(item[key])
    except (KeyError, TypeError, ValueError):
        return None


@transaction.atomic
def add_calendar_entries_bulk(
    calendar: ExamCalendar, items: list[dict[str, Any]]
) -> dict[str, list[str]]:
    """Havuza TOPLU girdi ekler (seçmeli ders seçim diyaloğunun tek çağrısı).

    Kalem şekli: `{"course_id", "level", "participant_type", "section_ids",
    "exam_kind", "is_butterfly", "authority"}` — `course_id` ve `level` dışı
    hepsi isteğe bağlıdır (varsayılanlar `add_calendar_entry` ile aynı).

    İdempotent: havuzda ZATEN OLAN (ders, seviye, tür) `existed`'a düşer, hata
    üretmez — diyalog yeniden kaydedilince kullanıcı hata görmemeli. Her kalem
    `add_calendar_entry`'nin İÇ İÇE ATOMIC'i (savepoint) içinde koşar: bir
    kalemin reddi koşunun kalanını geri almaz. Reddedilen kalem SESSİZCE
    DÜŞMEZ — `skipped`'a nedeniyle yazılır (`fill_calendar_pool` emsali) ve
    arayüz sonucu snackbar'da özetler.
    """
    from apps.dersler import selectors as ders_selectors

    _ensure_draft(calendar)
    # Kapsam gönderilmemiş kalem ders havuzundaki tanımdan ön-dolar (03.09.2026):
    # idareci "hangi şubeler alıyor"u bir kez Ders Havuzu ekranında girer, her
    # takvimde yeniden işaretlemez. Gönderilen kapsam KAZANIR — diyalogda tek
    # sınav için istisna yapılabilir.
    section_map = ders_selectors.course_section_map(calendar.semester.school_year_id)
    created: list[str] = []
    existed: list[str] = []
    skipped: list[str] = []
    for item in items:
        course_id = _bulk_item_int(item, "course_id")
        level = _bulk_item_int(item, "level")
        if course_id is None or level is None:
            skipped.append(f"{item!r} (ders ve seviye zorunlu)")
            continue
        exam_kind = str(item.get("exam_kind") or ExamKind.WRITTEN)
        course = ders_selectors.get_course(course_id, active_only=True)
        # Etiket ders adından gelir; ders yoksa kimlikle yazılır ki kullanıcı
        # hangi kalemin düştüğünü görebilsin.
        label = (
            f"{course.name} — {_level_display(level)}"
            if course is not None
            else f"Ders #{course_id} — {_level_display(level)}"
        )
        if ExamCalendarEntry.objects.filter(
            calendar=calendar, course_id=course_id, level=level, exam_kind=exam_kind
        ).exists():
            existed.append(label)
            continue
        kapsam = item.get("section_ids")
        ptype = item.get("participant_type")
        if not kapsam and not ptype:
            katalog = section_map.get((course_id, level))
            if katalog:
                kapsam, ptype = list(katalog), ParticipantType.SECTIONS
        try:
            add_calendar_entry(
                calendar=calendar,
                course_id=course_id,
                level=level,
                exam_kind=exam_kind,
                is_butterfly=bool(item.get("is_butterfly", True)),
                authority=str(item.get("authority") or ExamAuthority.SCHOOL),
                participant_type=str(ptype or ParticipantType.LEVEL),
                section_ids=kapsam,
                note=str(item.get("note") or ""),
            )
        except ValidationError as exc:
            skipped.append(f"{label} ({_validation_text(exc)})")
            continue
        created.append(label)
    return {"created": created, "existed": existed, "skipped": skipped}


def entry_scope_differs_from_catalog(entry: ExamCalendarEntry) -> bool:
    """Girdinin şube kapsamı, ders havuzundaki tanımdan farklı mı?

    Katalogda tanım YOKSA False döner: karşılaştırılacak bir şey yoktur
    (zorunlu ders, ya da şubesi henüz girilmemiş seçmeli). Rozet yalnız
    "tanım var ama bu takvimde bilerek değiştirilmiş" durumunu işaretler —
    idareci farkın farkında olsun, kapsam sessizce ayrışmasın.
    """
    from apps.dersler import selectors as ders_selectors

    katalog = ders_selectors.course_section_map(entry.calendar.semester.school_year_id).get(
        (entry.course_id, int(entry.level))
    )
    if not katalog:
        return False
    return set(katalog) != {int(sid) for sid in entry.section_ids or []}


def entries_differing_from_catalog(calendar: ExamCalendar) -> set[int]:
    """Kapsamı ders havuzu tanımından farklı girdilerin id kümesi (tek sorgu)."""
    from apps.dersler import selectors as ders_selectors

    section_map = ders_selectors.course_section_map(calendar.semester.school_year_id)
    if not section_map:
        return set()
    farkli: set[int] = set()
    for entry in ExamCalendarEntry.objects.filter(calendar=calendar):
        katalog = section_map.get((entry.course_id, int(entry.level)))
        if katalog and set(katalog) != {int(sid) for sid in entry.section_ids or []}:
            farkli.add(entry.pk)
    return farkli


def elective_pool_options(calendar: ExamCalendar) -> list[dict[str, Any]]:
    """Seviye bazında seçilebilir SEÇMELİ (yazılı) dersler + havuzda mı bilgisi.

    `fill_calendar_pool` artık yalnız zorunlu dersleri basıyor; seçmeli dersler
    bu listeden SEÇİLEREK eklenir. Kaynak yine `taught_course_levels` (aktif
    katalog × okulda öğrencisi olan seviyeler), yalnız `ELECTIVE` + `WRITTEN`
    süzgeciyle. `in_pool` o takvimde CANLI YAZILI girdi olup olmadığıdır —
    diyalog o dersi işaretli + kilitli gösterir.

    Ders adları TÜRK ALFABESİ sırasındadır: `taught_course_levels` DB'den
    `order_by("name")` ile gelir ve SQLite karşılaştırması BINARY'dir
    (Ç/Ğ/İ/Ö/Ş/Ü 'Z'den sonraya düşer) — sıralama bu yüzden Python'da
    (`exam_rooms_sorted` emsali). Seviye görünüm etiketi ızgarayla AYNI
    yardımcıdan (`_level_display`) gelir.
    """
    from apps.dersler import selectors as ders_selectors
    from apps.dersler import services as ders_services
    from apps.dersler.models import CourseExamMode, CourseType
    from apps.okul.normalize import tr_sort_key

    # Katalog damgası eşitse ucuz; sürümle gelen yeni çizelge dosyası ya da ayar
    # değişikliği ders listesi hiç açılmadan havuza yansısın (tasarım §7.2).
    ders_services.ensure_seeded()
    pairs = ders_selectors.taught_course_levels(
        calendar.semester.school_year_id,
        course_types=[CourseType.ELECTIVE],
        exam_modes=[CourseExamMode.WRITTEN],
    )
    live_pairs = set(
        ExamCalendarEntry.objects.filter(calendar=calendar, exam_kind=ExamKind.WRITTEN).values_list(
            "course_id", "level"
        )
    )
    # Ders havuzunda girilmiş kapsam diyaloğa ÖN SEÇİM olarak iner; idareci
    # yalnız istisna varsa dokunur (kaynak Ders Havuzu ekranıdır — 03.09.2026).
    section_map = ders_selectors.course_section_map(calendar.semester.school_year_id)
    # e-Okul raporuna göre bu yıl açılmayan (ders, düzey) — diyalog işaretler, gizlemez.
    acilmayan = ders_selectors.elective_offer_status(
        calendar.semester.school_year_id
    ).not_offered_pairs
    by_level: dict[int, list[dict[str, Any]]] = {}
    for pair in pairs:
        by_level.setdefault(pair.level, []).append(
            {
                "id": pair.course_id,
                "name": pair.course_name,
                "in_pool": (pair.course_id, pair.level) in live_pairs,
                "default_section_ids": list(section_map.get((pair.course_id, pair.level), [])),
                "not_offered": (pair.course_id, pair.level) in acilmayan,
            }
        )
    return [
        {
            "value": level,
            "display_label": _level_display(level),
            "courses": sorted(courses, key=lambda c: tr_sort_key(str(c["name"]))),
        }
        for level, courses in sorted(by_level.items())
    ]


@transaction.atomic
def update_calendar_entry(
    entry: ExamCalendarEntry,
    *,
    is_butterfly: bool | None = None,
    exam_kind: str | None = None,
    authority: str | None = None,
    participant_type: str | None = None,
    section_ids: list[int] | None = None,
    note: str | None = None,
) -> ExamCalendarEntry:
    _ensure_draft(entry.calendar)
    if is_butterfly is not None:
        entry.is_butterfly = is_butterfly
    if exam_kind is not None:
        if exam_kind not in ExamKind.values:
            raise ValidationError({"exam_kind": "Geçersiz sınav türü."})
        # OYS Tur 644: tür değişimi unique-alive çakışmasını önceden yakalar
        # (500 yerine 400).
        if (
            exam_kind != entry.exam_kind
            and ExamCalendarEntry.objects.filter(
                calendar_id=entry.calendar_id,
                course_id=entry.course_id,
                level=entry.level,
                exam_kind=exam_kind,
            )
            .exclude(pk=entry.pk)
            .exists()
        ):
            raise ValidationError({"exam_kind": "Bu ders + seviye + tür havuzda zaten var."})
        entry.exam_kind = exam_kind
    if authority is not None:
        if authority not in ExamAuthority.values:
            raise ValidationError({"authority": "Geçersiz hazırlayan makam."})
        entry.authority = authority
    # Kapsam ÇİFTİ birlikte doğrulanır: tip SECTIONS'a çevrilirken şube listesi
    # zorunlu olur, LEVEL'e dönerken eski liste temizlenir (services.py
    # `update_session_course`'un `fields.get(..., mevcut)` deseni).
    if participant_type is not None or section_ids is not None:
        entry.participant_type, entry.section_ids = _validate_entry_participants(
            level=entry.level,
            participant_type=(
                participant_type if participant_type is not None else entry.participant_type
            ),
            section_ids=(section_ids if section_ids is not None else list(entry.section_ids or [])),
        )
    if note is not None:
        entry.note = note.strip()
    entry.save()
    return entry


def has_live_session(entry: ExamCalendarEntry) -> bool:
    """Girdi CANLI bir oturuma bağlı mı? — tek doğruluk kaynağı (A4, 18.09.2026).

    `session` FK'sı `SET_NULL`'dır ama silme her yerde soft olduğundan SET_NULL
    hiç tetiklenmez: slottan üretilen taslak oturum silinince `session_id` ölü
    oturumu göstermeye devam eder. Yerleştirme/otomatik yerleştirme/oturum
    üretme bunu zaten denetliyordu; silme ve havuza alma denetlemediği için
    girdi ne silinebiliyor ne havuza alınabiliyordu (400) — takvimde kilitli
    kalıyordu.
    """
    return entry.session_id is not None and ExamSession.objects.filter(pk=entry.session_id).exists()


def live_session_ids(entries: Iterable[ExamCalendarEntry]) -> set[int]:
    """Girdilerin bağlı olduğu CANLI oturum kimlikleri — liste/ızgara için tek sorgu."""
    ids = [e.session_id for e in entries if e.session_id is not None]
    if not ids:
        return set()
    return set(ExamSession.objects.filter(pk__in=ids).values_list("pk", flat=True))


def remove_calendar_entry(entry: ExamCalendarEntry) -> None:
    _ensure_draft(entry.calendar)
    if has_live_session(entry):
        raise ValidationError("Oturumu üretilmiş girdi silinemez — önce oturumu kaldırın.")
    entry.delete()


def _bell_periods() -> list[dict[str, Any]]:
    """Ders saati listesi — SchoolConfig.bell_schedule; boşsa varsayılan (B6)."""
    config = SchoolConfig.load()
    raw = config.bell_schedule
    if isinstance(raw, list) and raw:
        return [dict(p) for p in raw]
    return default_bell_schedule(config.daily_period_count)


def _shift_periods(shift: str = "") -> list[dict[str, Any]]:
    """Bir VARDİYANIN ders saati listesi (ızgara ve PDF saatleri buradan).

    Tam gün okulda ya da öğleden sonra çizelgesi girilmemişse sabah çizelgesi
    döner — veri yokluğu boş saate değil, görünür varsayılana çevrilir.
    Öğleden sonra çizelgesi sabahınkinden KISA olabilir: eksik saat için zaman
    bilgisi yoktur, ad ("5. Ders") yine basılır.
    """
    config = SchoolConfig.load()
    sabah = _bell_periods()
    if shift != Shift.AFTERNOON or config.education_model != EducationModel.DUAL:
        return sabah
    raw = config.afternoon_bell_schedule
    if not (isinstance(raw, list) and raw):
        return sabah
    ogle = {int(p.get("no", 0)): dict(p) for p in raw}
    return [ogle.get(int(p["no"]), {**p, "start": ""}) for p in sabah]


def _section_shifts() -> dict[int, str]:
    """Şube pk → vardiya; tam gün okulda boş sözlük (hesap hiç çalışmaz)."""
    config = SchoolConfig.load()
    if config.education_model != EducationModel.DUAL:
        return {}
    return {int(s.pk): (s.shift or Shift.MORNING) for s in okul_selectors.class_sections()}


def _entry_shifts(
    entry: ExamCalendarEntry,
    *,
    section_shifts: dict[int, str],
    level_sections: dict[int, list[int]],
) -> set[str]:
    """Girdinin sınava giren şubelerinin vardiyaları (tam günde boş küme)."""
    if not section_shifts:
        return set()
    return {
        section_shifts.get(sid, Shift.MORNING) for sid in _entry_section_ids(entry, level_sections)
    }


#: Vardiya adları — evrak metni (iç kod kullanıcıya GÖSTERİLMEZ, docs/sozluk.md).
_SHIFT_LABELS: dict[str, str] = {Shift.MORNING: "Sabah", Shift.AFTERNOON: "Öğleden sonra"}

#: Uyarı/rapor sırası: önce sabah, sonra öğleden sonra (alfabetik sıra tersini verirdi).
_SHIFT_ORDER: dict[str, int] = {Shift.MORNING: 0, Shift.AFTERNOON: 1}


def _by_shift(fits: dict[str, ButterflyFit]) -> list[tuple[str, ButterflyFit]]:
    """Vardiya sözlüğünü GÜN SIRASINDA dolaşılabilir listeye çevirir."""
    return sorted(fits.items(), key=lambda kv: (_SHIFT_ORDER.get(kv[0], 9), kv[0]))


def _period_time_label(period: dict[str, Any], shifts: set[str], *, print_times: bool) -> str:
    """Evrakta ders saatinin yanına basılacak ZAMAN metni; basılmayacaksa boş.

    Tam gün okulda tek saat ("10:10"). İkili eğitimde aynı ders saati iki farklı
    zamana denk geldiği için vardiya ADIYLA basılır ("Sabah 10:10"); satırda iki
    vardiya birden varsa ikisi de yazılır — tek saat yazmak yanıltıcı olurdu.
    """
    if not print_times:
        return ""
    no = int(period["no"])
    if not shifts:
        return str(period.get("start") or "")
    parcalar: list[str] = []
    for shift in (Shift.MORNING, Shift.AFTERNOON):
        if shift not in shifts:
            continue
        satir = next((p for p in _shift_periods(shift) if int(p["no"]) == no), None)
        saat = str((satir or {}).get("start") or "")
        if saat:
            parcalar.append(f"{_SHIFT_LABELS[shift]} {saat}")
    return " / ".join(parcalar)


def exam_period_numbers() -> list[int]:
    """Sınav yapılabilecek ders saati no'ları (artan). Ayar boşsa TÜM saatler.

    Ayar (`SchoolConfig.exam_period_nos`) idari bir tercihtir: okul sınavlarını
    ilk derslere toplamak yaygındır ama mevzuat saat kısıtı koymaz — sınavlar
    "okul müdürlüğünce belirlenip duyurulan tarih ve saatlerde" yapılır (Yazılı
    ve Uygulamalı Sınavlar Yönergesi md. 5). Bu yüzden liste otomatik
    yerleştiriciyi BAĞLAR, elle yerleştirmeyi yalnız UYARIR.

    Zil çizelgesiyle kesiştirilir: ayarda kalmış ama artık var olmayan saat
    (gün kısaldı, çizelge elle değişti) sınav saati sayılmaz.
    """
    all_nos = [int(p["no"]) for p in _bell_periods()]
    raw = SchoolConfig.load().exam_period_nos
    if not isinstance(raw, list) or not raw:
        return all_nos
    allowed: set[int] = set()
    for value in raw:
        try:
            allowed.add(int(value))
        except (TypeError, ValueError):
            continue
    kesisim = [no for no in all_nos if no in allowed]
    # Kesişim boşsa ayar fiilen kullanılamaz durumdadır; "hiç saat yok" demek
    # takvimi kilitler — TÜM saatlere düşmek güvenli taraftır (uyarı kanalı
    # `calendar_validation`da).
    return kesisim or all_nos


def _external_authority_clash(entry: ExamCalendarEntry, on_date: date) -> bool:
    """Aynı gün+seviyede OKUL sınavı ile ÜST MAKAM sınavı yan yana mı düşüyor?

    İki yön de uyarı üretir: okul sınavı üst makam gününe konursa da, üst makam
    sınavı okul sınavı olan güne konursa da (YUSY md. 5 aynı yasağı anlatır).
    Yasağın konusu OKUL–ÜST MAKAM çiftidir: aynı güne iki üst makam sınavı
    düşmesi bu maddenin kapsamında DEĞİLDİR, uyarı üretmez (aksi hâlde
    `calendar_validation` kolu ile çelişirdi — orada koşul "kümede hem SCHOOL
    hem başka makam var").
    """
    same_day = ExamCalendarEntry.objects.filter(
        calendar=entry.calendar, level=entry.level, placed_date=on_date
    ).exclude(pk=entry.pk)
    if entry.authority == ExamAuthority.SCHOOL:
        return same_day.exclude(authority=ExamAuthority.SCHOOL).exists()
    return same_day.filter(authority=ExamAuthority.SCHOOL).exists()


def _calendar_enrollment_index(calendar: ExamCalendar) -> EnrollmentIndex:
    """Takvimin ders yılındaki seçmeli ders öğrenci listeleri (tek sorgu)."""
    from apps.dersler import selectors as ders_selectors

    return ders_selectors.enrollment_index(calendar.semester.school_year_id)


def _scope_overlaps(
    a: ExamCalendarEntry, b: ExamCalendarEntry, index: EnrollmentIndex | None = None
) -> bool:
    """İki girdinin ÖĞRENCİ kapsamı kesişiyor mu?

    Seviye farklıysa kesişmez (şube seviyeye aittir). En az biri seviye geneli
    (LEVEL) ise kesişir. İkisi de şube kapsamlıysa şube pk kümeleri kesişimine
    bakılır — 9/A'nın Almancası ile 9/B'nin Fransızcası AYNI SAATE konabilir,
    ikisi de 9/A'yı içeriyorsa konamaz.

    Seçmeli ders öğrenci listesi (19.09.2026, `dersler.CourseEnrollment`)
    ortak şubede soruyu ÖĞRENCİYE indirir: 9/A'nın bir grubu Kur'an-ı Kerim,
    kalanı Peygamberimizin Hayatı alıyorsa iki sınav AYNI SAATE konabilir —
    iki liste ayrık olduğu sürece. Listesiz şube "şubenin tamamı"dır ve
    öbür dersin o şubedeki her öğrencisini kapsar (kesişir). `index` verilmezse
    eski davranış (şube kesişimi yeter).

    Bu, `_daily_exam_load`un GEVŞETİLMESİ DEĞİLDİR (ADR-0044 karar 13, risk #4):
    orada soru "öğrenci o gün kaç sınava girer" ve ders kaydı bilinmediği için
    kapsam ihtiyatlı okunur; burada soru "aynı ANDA iki salonda olabilir mi" ve
    cevabı kapsam kesişimi kesin verir — kesişmeyen iki şube aynı öğrenciyi
    paylaşamaz.
    """
    if int(a.level) != int(b.level):
        return False
    if (
        a.participant_type != ParticipantType.SECTIONS
        or b.participant_type != ParticipantType.SECTIONS
    ):
        return True
    ortak = {int(x) for x in a.section_ids or []} & {int(x) for x in b.section_ids or []}
    if not ortak or index is None:
        return bool(ortak)
    for sid in ortak:
        liste_a = index.members(a.course_id, sid)
        liste_b = index.members(b.course_id, sid)
        if liste_a is None or liste_b is None:
            return True  # en az biri şubenin tamamı → öbürünün listesini kapsar
        if liste_a & liste_b:
            return True
    return False


def _shared_student_count(
    a: ExamCalendarEntry, b: ExamCalendarEntry, index: EnrollmentIndex
) -> int | None:
    """İki şube kapsamlı girdinin listelerle BİLİNEN ortak öğrenci sayısı (yoksa None)."""
    if (
        a.participant_type != ParticipantType.SECTIONS
        or b.participant_type != ParticipantType.SECTIONS
    ):
        return None
    toplam = 0
    for sid in {int(x) for x in a.section_ids or []} & {int(x) for x in b.section_ids or []}:
        liste_a = index.members(a.course_id, sid)
        liste_b = index.members(b.course_id, sid)
        if liste_a is None or liste_b is None:
            return None
        toplam += len(liste_a & liste_b)
    return toplam or None


def _slot_clash(
    entry: ExamCalendarEntry,
    on_date: date,
    period_no: int,
    index: EnrollmentIndex | None = None,
) -> ExamCalendarEntry | None:
    """Aynı gün + saatte kapsamı kesişen başka girdi (varsa ilki)."""
    rakipler: QuerySet[ExamCalendarEntry] = (
        ExamCalendarEntry.objects.filter(
            calendar=entry.calendar, level=entry.level, placed_date=on_date, period_no=period_no
        )
        .exclude(pk=entry.pk)
        .select_related("course")
    )
    for rakip in rakipler:
        if _scope_overlaps(entry, rakip, index):
            return rakip
    return None


def _entry_student_count(
    entry: ExamCalendarEntry,
    roster_counts: dict[int, int],
    index: EnrollmentIndex | None = None,
) -> int:
    """Girdinin sınava girecek öğrenci sayısı — kapsam bazlı, yalnız SAYIM.

    Şube kapsamlı girdide şube sayımları toplanır; seviye genelinde seviyenin
    aktif mevcudu. Seçmeli dersin şubesinde öğrenci listesi varsa o şube
    listedeki (hâlâ şubede olan) öğrenci kadar sayılır; listesiz şube tamamıyla
    (salon planlamasında ihtiyatlı taraf).
    """
    sections = _section_scope_groups(entry, index)
    if sections is not None:
        return sum(n for _, n in sections)
    return int(roster_counts.get(int(entry.level), 0))


def _total_room_capacity() -> int:
    """Aktif salonların toplam koltuk kapasitesi (plan JSON'undan hesaplanır)."""
    from apps.sinav import selectors as sinav_selectors
    from apps.sinav import services as sinav_services

    return sum(sinav_services.room_capacity(room) for room in sinav_selectors.exam_rooms())


# --------------------------------------------------------------------------- #
# Kelebek SIRA bütçesi (20.09.2026)
#
# Salon yeterliliği bu programda uzun süre KOLTUKLA ölçüldü; kelebek düzeninin
# sert kısıtı ise SIRADADIR: bir sıraya aynı sınavdan iki öğrenci oturamaz, yani
# her sıra her sınavdan en çok bir öğrenci alır. İkili sıralarda bu, koltuk
# ölçüsünün ihtiyacı iki katı göstermesi demektir.
#
# Kullanılabilir salonlar o saatte SINAVI OLAN şubelerin dersliklerdir
# (kullanıcı kuralı): sınavı olmayan şube derstedir, dersliği boş değildir.
# Şubeye bağlanmamış salon (konferans salonu, laboratuvar) her saat serbesttir.
# Sonuç, şube dersliği o şubeyi tam aldığında şu basit kurala iner: hiçbir sınav,
# o saatte sınava girenlerin YARISINI geçemez.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _DeskPool:
    """Sıra ölçüsü histogramları: şube dersliği başına + şubesiz (serbest) salonlar."""

    by_section: dict[int, dict[int, int]]
    free: dict[int, int]


def _merge_sizes(target: dict[int, int], extra: dict[int, int]) -> None:
    for olcu, adet in extra.items():
        target[olcu] = target.get(olcu, 0) + adet


def _room_desk_sizes(room: ExamRoom) -> dict[int, int]:
    """Salonun sıra ölçüsü histogramı: {sıra koltuğu: kaç sıra}; bozuk plan {} döner.

    Bozuk plan burada HATA DEĞİLDİR: bu hesap bir uyarı kanalıdır, tek bir
    salonun bozuk JSON'u takvimi kullanılamaz hâle getirmemeli (kapasite
    denetimindeki "kapasite 0 ise atla" ihtiyatıyla aynı çizgi).
    """
    from apps.sinav import layout

    try:
        plan = layout.validate_layout_plan(room.layout_plan)
    except ValidationError:
        return {}
    sizes: dict[int, int] = {}
    for desk in plan.active_desks:
        sizes[desk.seat_count] = sizes.get(desk.seat_count, 0) + 1
    return sizes


def _desk_pool() -> _DeskPool:
    """Aktif salonların sıra ölçülerini şube dersliği / serbest diye ayırır.

    `linked_section` İLERİ FK'dır: şube soft-silinse de erişimde geri gelir
    (CLAUDE.md — soft-delete ileri-FK'da süzmez), bu yüzden `deleted_at` ELLE
    denetlenir; silinmiş şubenin dersliği serbest salon sayılır.
    """
    from apps.sinav import selectors as sinav_selectors

    by_section: dict[int, dict[int, int]] = {}
    free: dict[int, int] = {}
    for room in sinav_selectors.exam_rooms():
        sizes = _room_desk_sizes(room)
        if not sizes:
            continue
        section = room.linked_section
        if section is not None and section.deleted_at is None:
            _merge_sizes(by_section.setdefault(int(section.pk), {}), sizes)
        else:
            _merge_sizes(free, sizes)
    return _DeskPool(by_section=by_section, free=free)


def _level_section_ids() -> dict[int, list[int]]:
    """Seviye → canlı şube pk'leri (SEVİYE kapsamlı girdinin şube karşılığı)."""
    out: dict[int, list[int]] = {}
    for section in okul_selectors.class_sections():
        out.setdefault(int(section.class_level), []).append(int(section.pk))
    return out


def _entry_section_ids(entry: ExamCalendarEntry, level_sections: dict[int, list[int]]) -> list[int]:
    """Girdinin sınava giren şubeleri — dersliği o saatte boşalan şubeler."""
    if entry.participant_type == ParticipantType.SECTIONS:
        canli, _kayip = _live_section_ids(entry)
        return canli
    return level_sections.get(int(entry.level), [])


@dataclass(frozen=True)
class _SectionIndex:
    """Şube pk → mevcut + (seviye, şube harfi). İKİ sorgu, N+1 YOK.

    Vardiya ayrımı öğrenciyi şube şube saymayı gerektirir: bir sınav seviyenin
    tamamını kapsasa bile o seviyenin şubeleri iki oturuma yayılmış olabilir.
    Yalnız `education_model = DUAL` iken kurulur — tam gün okulda seviye toplamı
    (`roster_counts`) yeter ve bu sorgular hiç koşmaz.
    """

    counts: dict[int, int]
    keys: dict[int, tuple[int, str]]


_EMPTY_SECTION_INDEX = _SectionIndex(counts={}, keys={})


def _section_index() -> _SectionIndex:
    """Şube sayımları + anahtarları (toplu COUNT + tek şube sorgusu)."""
    from django.db.models import Count

    from apps.okul.models import Student, StudentStatus

    sayim: dict[tuple[int, str], int] = {}
    rows = (
        Student.objects.filter(status=StudentStatus.ACTIVE)
        .values("class_level", "class_section")
        .annotate(adet=Count("pk"))
    )
    for row in rows:
        sayim[(int(row["class_level"]), str(row["class_section"]))] = int(row["adet"])
    counts: dict[int, int] = {}
    keys: dict[int, tuple[int, str]] = {}
    for section in okul_selectors.class_sections():
        anahtar = (int(section.class_level), str(section.class_section))
        counts[int(section.pk)] = sayim.get(anahtar, 0)
        keys[int(section.pk)] = anahtar
    return _SectionIndex(counts=counts, keys=keys)


def _entry_section_counts(
    entry: ExamCalendarEntry,
    *,
    level_sections: dict[int, list[int]],
    sections: _SectionIndex,
    index: EnrollmentIndex | None = None,
) -> dict[int, int]:
    """Girdinin şube başına öğrenci sayısı ({şube pk: sayı}).

    Seçmeli ders öğrenci listesi YALNIZ şube kapsamlı girdide uygulanır (LEVEL
    satırı listeyi uygulamaz — `participants` sözleşmesi); listesiz şube
    tamamıyla sayılır. Şube bilgisi DİZİNDEN okunur: otomatik yerleştirici bunu
    aday × slot kadar çağırır, şube başına sorgu N+1 olurdu.
    """
    out: dict[int, int] = {}
    sections_scoped = entry.participant_type == ParticipantType.SECTIONS
    for sid in _entry_section_ids(entry, level_sections):
        sayi = sections.counts.get(sid, 0)
        anahtar = sections.keys.get(sid)
        if sections_scoped and index is not None and anahtar is not None:
            uyeler = index.members(entry.course_id, sid)
            if uyeler is not None:
                sayi = _listed_student_count(uyeler, anahtar[0], anahtar[1])
        out[sid] = sayi
    return out


def _butterfly_fits(
    entries: Iterable[ExamCalendarEntry],
    *,
    pool: _DeskPool,
    level_sections: dict[int, list[int]],
    roster_counts: dict[int, int],
    section_shifts: dict[int, str],
    sections: _SectionIndex | None = None,
    index: EnrollmentIndex | None = None,
) -> dict[str, ButterflyFit]:
    """Slotun kelebek sıra bütçesi — VARDİYA BAŞINA (tam günde tek anahtar "").

    Oturtma birimi `(gün, ders saati, vardiya)`dır: ikili eğitimde aynı ders
    saatindeki iki sınav farklı ZAMANDA yapılır, birbirinin yanına oturamaz ve
    birbirinin dersliğini kullanamaz. Tek sepette toplamak açığı GİZLİYORDU
    (20.09.2026 ölçümü, tasarım §2.5).

    Yalnız KELEBEK girdiler sayılır: "Kelebek Değil" sınav kendi sınıfında
    yapılır — ne öğrencisi havuza girer ne dersliği boşalır.

    Çakışma grubu anahtarı takvimde `(ders, seviye)`dir: aynı dersin aynı
    seviyedeki iki ayrı şube girdisi (ör. Almanca 9/A-9/B ile Almanca 9/C)
    motorda TEK gruptur, burada da toplanır. `shared_booklet` oturum niteliği
    olduğu için takvim aşamasında bilinmez — aynı dersin farklı seviyeleri ayrı
    grup sayılır (motorun varsayılanı).
    """
    from apps.sinav import engine

    kelebekler = [e for e in entries if e.is_butterfly]

    if not section_shifts:
        # TAM GÜN — tek sepet. Hesap vardiya ayrımından ÖNCEKİYLE birebir aynı
        # kalır (seviye toplamı kullanılır, şube şube sayım hiç koşmaz).
        gruplar: dict[tuple[int, int], int] = {}
        subeler: set[int] = set()
        for entry in kelebekler:
            anahtar = (int(entry.course_id), int(entry.level))
            gruplar[anahtar] = gruplar.get(anahtar, 0) + _entry_student_count(
                entry, roster_counts, index
            )
            subeler.update(_entry_section_ids(entry, level_sections))
        olculer = dict(pool.free)
        for sid in subeler:
            _merge_sizes(olculer, pool.by_section.get(sid, {}))
        return {"": engine.butterfly_fit(gruplar.values(), olculer)}

    dizin = sections if sections is not None else _section_index()
    vardiya_gruplari: dict[str, dict[tuple[int, int], int]] = {}
    vardiya_subeleri: dict[str, set[int]] = {}
    for entry in kelebekler:
        anahtar = (int(entry.course_id), int(entry.level))
        for sid, sayi in _entry_section_counts(
            entry, level_sections=level_sections, sections=dizin, index=index
        ).items():
            vardiya = section_shifts.get(sid, Shift.MORNING)
            gruplar_v = vardiya_gruplari.setdefault(vardiya, {})
            gruplar_v[anahtar] = gruplar_v.get(anahtar, 0) + sayi
            vardiya_subeleri.setdefault(vardiya, set()).add(sid)

    out: dict[str, ButterflyFit] = {}
    for vardiya, gruplar_v in vardiya_gruplari.items():
        # Şubesiz (serbest) salon her oturumda boştur: iki vardiyaya da girer.
        olculer_v = dict(pool.free)
        for sid in vardiya_subeleri.get(vardiya, set()):
            _merge_sizes(olculer_v, pool.by_section.get(sid, {}))
        out[vardiya] = engine.butterfly_fit(gruplar_v.values(), olculer_v)
    return out


def _butterfly_warning(fit: ButterflyFit, *, prefix: str = "Bu saatte", shift: str = "") -> str:
    """Sıra açığının idareci dilindeki karşılığı (kimlik/ad yok, yalnız sayı).

    `shift` ikili eğitimde hangi oturumun anlatıldığını söyler; tam günde boştur
    ve cümle eskisiyle birebir aynı kalır.
    """
    oturum = f" {_SHIFT_LABELS[shift].lower()} oturumunda" if shift in _SHIFT_LABELS else ""
    return (
        f"{prefix}{oturum} {fit.students} öğrenci sınava giriyor; sınavı olan şubelerin "
        f"dersliklerinde {fit.desks} sıra var. Kelebek düzeninde bir sıraya aynı sınavdan "
        f"iki öğrenci oturamaz, en kalabalık sınav ise {fit.largest_group} öğrenci — "
        f"{fit.deficit} öğrenci aynı sınavla yan yana oturmak zorunda kalır. Aynı saate "
        "yakın mevcutlu başka bir sınav koyun ya da bu sınavı bölün."
    )


def _slot_student_total(
    calendar: ExamCalendar,
    on_date: date,
    period_no: int,
    *,
    roster_counts: dict[int, int],
    extra: ExamCalendarEntry | None = None,
    index: EnrollmentIndex | None = None,
) -> int:
    """Bir slotta aynı anda sınava girecek toplam öğrenci (tüm seviyeler)."""
    yerlesik = ExamCalendarEntry.objects.filter(
        calendar=calendar, placed_date=on_date, period_no=period_no
    )
    if extra is not None:
        yerlesik = yerlesik.exclude(pk=extra.pk)
    toplam = sum(_entry_student_count(other, roster_counts, index) for other in yerlesik)
    if extra is not None:
        toplam += _entry_student_count(extra, roster_counts, index)
    return toplam


@transaction.atomic
def place_entry(
    entry: ExamCalendarEntry,
    *,
    on_date: date,
    period_no: int,
    pin: bool = True,
    report_butterfly: bool = True,
) -> PlacementResult:
    """Girdiyi ızgaraya yerleştirir (tarih + ders saati). Doğrulama + uyarılar.

    KS kesimi: resmî/idari tatil uyarısı yok (kapalı-gün kaynağı taşınmadı);
    hafta sonu uyarısı durur.

    `report_butterfly=False` yalnız otomatik yerleştirme içindir: kelebek sıra
    uyarısı slotun O ANKİ hâlini anlatır ve sonraki sınav aynı slota katılınca
    BAYATLAR (tek başına 84 açık veren sınav, dengi yanına gelince 0'a iner).
    Otomatik yerleştirici bu yüzden uyarıyı bastırır ve koşu bitince SON
    durumdan yeniden üretir. Kural motoru değişmez — yalnız raporlama anı kayar.
    """
    _ensure_draft(entry.calendar)
    # OYS Tur 644: CANLI oturuma bağlı girdi başka slota TAŞINAMAZ — aksi hâlde
    # takvim ile üretilmiş oturum sessizce ayrışır. (Bağlı oturumu soft-silinmiş
    # girdi taşınabilir — create_session_from_slot aday mantığıyla tutarlı.)
    if has_live_session(entry):
        raise ValidationError("Oturumu üretilmiş girdi taşınamaz — önce oturumu kaldırın.")
    warnings: list[str] = []

    periods = _bell_periods()
    valid_period_nos = {int(p["no"]) for p in periods}
    if valid_period_nos and period_no not in valid_period_nos:
        raise ValidationError({"period_no": "Ders saati listede tanımlı değil."})

    # Aynı anda iki salonda bulunulamaz: kapsamı kesişen iki sınav aynı gün +
    # saate KONAMAZ. Bu, üç kanallı uyarı deseninin istisnasıdır — "zorunlu hâl
    # takdiri" diye bir yorumu yok, fiziksel imkânsızlık. Seçmeli ders öğrenci
    # listeleri ortak şubede soruyu öğrenciye indirir (`_scope_overlaps`).
    kayit_index = _calendar_enrollment_index(entry.calendar)
    clash = _slot_clash(entry, on_date, period_no, kayit_index)
    if clash is not None:
        # "Ortak" MEB'de okul geneli sınavdır (docs/sozluk.md) — burada kullanılmaz.
        iki_dersli = _shared_student_count(entry, clash, kayit_index)
        neden = f"{iki_dersli} öğrenci iki dersi de alıyor" if iki_dersli else "kapsamlar kesişiyor"
        raise ValidationError(
            {
                "period_no": f"Bu gün ve saatte {_level_display(entry.level)} için "
                f"{clash.course.name} sınavı var; {neden} — aynı "
                "öğrenci iki sınava aynı anda giremez."
            }
        )

    if not (entry.calendar.start_date <= on_date <= entry.calendar.end_date):
        warnings.append("Seçilen tarih takvim aralığı dışında.")

    if on_date.weekday() >= 5:
        warnings.append("Seçilen tarih hafta sonuna denk geliyor.")

    # Sınav saati ayarı BAĞLAYICI DEĞİL (mevzuat saat kısıtı koymaz — YUSY
    # md. 5 saati okul müdürlüğüne bırakır); otomatik yerleştiriciyi bağlar,
    # elle yerleştirmede yalnız hatırlatır.
    izinli_saatler = exam_period_numbers()
    if period_no not in izinli_saatler:
        warnings.append(
            f"{period_no}. ders saati okulun sınav saatleri arasında değil "
            "(Ayarlar → Ders saatleri)."
        )

    # YUSY md. 5: ülke/il/ilçe geneli ortak yazılı sınavların yapılacağı
    # tarihlerde başka sınav yapılmaz. Sert kısıt DEĞİL (zorunlu hâl takdiri
    # okul müdürlüğünün) — üç kanallı uyarı desenine uyar.
    if _external_authority_clash(entry, on_date):
        warnings.append(
            "Bu gün ve sınıf düzeyinde Bakanlık/İl MEM/İlçe MEM sınavı var — üst makam "
            "sınavlarının yapılacağı tarihlerde okul geneli ayrıca sınav yapılmaz "
            "(Yazılı ve Uygulamalı Sınavlar Yönergesi md. 5)."
        )

    # Günlük sınav yükü ÖĞRENCİ bazlı (OYS Tur 648, ADR-0044 karar 13): kural
    # öğrencinin gireceği sınav sayısıdır (ÖDY md. 5/1-k "bir sınıfta bir günde
    # ikiyi geçmemesi" esası).
    same_day_courses = list(
        ExamCalendarEntry.objects.filter(
            calendar=entry.calendar, level=entry.level, placed_date=on_date
        )
        .exclude(pk=entry.pk)
        .values_list("course_id", flat=True)
    )
    max_load, affected = _daily_exam_load(
        entry.calendar, entry.level, on_date, [*same_day_courses, entry.course_id]
    )
    if max_load == 3:
        detail = f" ({affected} öğrenci üç sınava giriyor)" if affected else ""
        warnings.append(
            f"Bu sınıf düzeyinde aynı gün 3. sınav{detail} — günde ikiyi geçmemesi "
            "esastır; zorunlu hâl takdiri okul müdürlüğünündür (MEB Ölçme ve "
            "Değerlendirme Yönetmeliği md. 5, Yazılı ve Uygulamalı Sınavlar Yönergesi md. 5)."
        )
    elif max_load >= 4:
        raise ValidationError(
            {
                "on_date": "Yerleştirilemez: en az bir öğrenci aynı gün 4 sınava "
                "girmiş olurdu; zorunlu hâlde de günde en çok üç sınav yapılabilir (MEB "
                "Ölçme ve Değerlendirme Yönetmeliği md. 5)."
            }
        )

    # Salon kapasitesi UYARIDIR: salon kataloğu eksik girilmiş okulda sert
    # kısıt takvimi hiç kurulamaz hâle getirirdi. Kapasite 0 ise (salon henüz
    # tanımlanmamış) denetim atlanır — "0 koltuk" bir bilgi değil, veri yokluğu.
    kapasite = _total_room_capacity()
    if kapasite > 0:
        mevcut = _slot_student_total(
            entry.calendar,
            on_date,
            period_no,
            roster_counts=okul_selectors.active_student_counts_by_level(),
            extra=entry,
            index=kayit_index,
        )
        if mevcut > kapasite:
            warnings.append(
                f"Bu saatte sınava girecek öğrenci sayısı {mevcut}, aktif salon "
                f"kapasitesi {kapasite} — sınav ikiye bölünmeli ya da salon eklenmeli."
            )

    # Kelebek SIRA bütçesi — yukarıdaki koltuk denetiminden AYRI bir sorudur
    # (bölüm başlığındaki gerekçe). Koltuk "herkes oturabiliyor mu", sıra "kimse
    # kendi sınavının yanına düşmeden oturabiliyor mu" diye sorar; ikincisi
    # ikili sırada iki kat salon ister. UYARIDIR: "zorunlu hâl" takdiri okul
    # müdürlüğünündür ve idareci sınavı bölmeyi de seçebilir.
    if entry.is_butterfly and report_butterfly:
        slot_komsulari = list(
            ExamCalendarEntry.objects.filter(
                calendar=entry.calendar, placed_date=on_date, period_no=period_no
            ).exclude(pk=entry.pk)
        )
        uyumlar = _butterfly_fits(
            [*slot_komsulari, entry],
            pool=_desk_pool(),
            level_sections=_level_section_ids(),
            roster_counts=okul_selectors.active_student_counts_by_level(),
            section_shifts=_section_shifts(),
            index=kayit_index,
        )
        # Sıra 0 ise salon kataloğu henüz girilmemiştir: veri yokluğu uyarıya
        # dönüşmez (kapasite denetimindeki "kapasite 0 ise atla" ile aynı ihtiyat).
        for vardiya, uyum in _by_shift(uyumlar):
            if uyum.desks > 0 and uyum.deficit > 0:
                warnings.append(_butterfly_warning(uyum, shift=vardiya))

    entry.placed_date = on_date
    entry.period_no = period_no
    entry.is_pinned = bool(pin)
    entry.save(update_fields=["placed_date", "period_no", "is_pinned", "updated_at"])
    return PlacementResult(entry=entry, warnings=warnings)


@transaction.atomic
def unplace_entry(entry: ExamCalendarEntry) -> ExamCalendarEntry:
    _ensure_draft(entry.calendar)
    if has_live_session(entry):
        raise ValidationError("Oturumu üretilmiş girdi havuza geri alınamaz.")
    # Ölü oturum bağı burada temizlenir: havuza dönen girdi yeniden yerleşip
    # yeniden oturum üretecektir, eski kimliği taşımasın.
    entry.session = None
    entry.placed_date = None
    entry.period_no = None
    # Havuza dönen girdinin sabitlenecek slotu yoktur; bayrak burada düşmezse
    # sonraki otomatik yerleştirme girdiyi "sabit" sanıp hiç yerleştirmezdi.
    entry.is_pinned = False
    entry.save(update_fields=["session", "placed_date", "period_no", "is_pinned", "updated_at"])
    return entry


@transaction.atomic
def set_entry_pinned(entry: ExamCalendarEntry, *, is_pinned: bool) -> ExamCalendarEntry:
    """Girdinin sabitleme bayrağını değiştirir (ızgaradaki kilit düğmesi).

    Yalnız YERLEŞTİRİLMİŞ girdi sabitlenebilir: havuzdaki girdinin korunacak
    bir slotu yok, sabitlenmesi otomatik yerleştiriciyi sessizce engellerdi.
    """
    _ensure_draft(entry.calendar)
    if is_pinned and entry.placed_date is None:
        raise ValidationError("Havuzdaki girdi sabitlenemez — önce ızgaraya yerleştirin.")
    entry.is_pinned = bool(is_pinned)
    entry.save(update_fields=["is_pinned", "updated_at"])
    return entry


# --------------------------------------------------------------------------- #
# Otomatik yerleştirme (03.09.2026 — F6 eki-2)
# --------------------------------------------------------------------------- #

#: Kipler: yalnız havuzda bekleyenleri dağıt / sabitler hariç yeniden dağıt.
AUTO_MODE_FILL = "FILL"
AUTO_MODE_REDISTRIBUTE = "REDISTRIBUTE"
AUTO_MODES: tuple[str, ...] = (AUTO_MODE_FILL, AUTO_MODE_REDISTRIBUTE)


@dataclass
class AutoPlaceResult:
    """Otomatik yerleştirme raporu — yerleşenler, atlananlar, uyarılar."""

    placed: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    cleared: int = 0


def _auto_candidate_slots(calendar: ExamCalendar) -> list[tuple[date, int]]:
    """Otomatik yerleştirmenin kullanabileceği (gün, ders saati) çiftleri.

    Hafta sonu ELENİR (sınavlar ders yılı içinde, okul gününde yapılır); saatler
    `exam_period_numbers()` ayarından gelir. Sıra deterministiktir: gün, sonra
    ders saati.
    """
    saatler = exam_period_numbers()
    gunler: list[date] = []
    cur = calendar.start_date
    while cur <= calendar.end_date:
        if cur.weekday() < 5:
            gunler.append(cur)
        cur += timedelta(days=1)
    return [(gun, saat) for gun in gunler for saat in saatler]


@transaction.atomic
def auto_place_entries(
    calendar: ExamCalendar, *, mode: str = AUTO_MODE_FILL, from_last_day: bool = True
) -> AutoPlaceResult:
    """Havuzda bekleyen sınavları ızgaraya dağıtır (mevzuat kuralları korunarak).

    `from_last_day` (varsayılan AÇIK, 19.09.2026): Bakanlığın 10.09.2026 tarihli
    yazısı md. 7 — okul geneli sınav tarihleri "sınav uygulama haftalarının son
    gününden başlanarak" planlanır. Tercih sıralamasında GEÇ gün, gün toplamından
    önce gelir: her sınıf düzeyi sınavlarını pencerenin sonundan geriye doğru
    alır, erken günler ancak gerekirse kullanılır. Kapalıyken eski davranış
    (günlere dengeli yayma, erken gün önce). Bir TERCİHTİR — elle yerleştirme ve
    `place_entry` kuralları değişmez.

    KURAL MOTORU TEK: her yerleştirme `place_entry` üzerinden yapılır — bu
    fonksiyon yalnız SIRA ve TERCİH üretir, kendi mevzuat kopyasını tutmaz.
    Skorlama yaklaşıktır, kararı veren `place_entry`dir; reddedilen slot atlanır
    ve sıradaki denenir (`place_entry` kendi savepoint'inde koştuğu için
    yakalanan hata dış işlemi kirletmez — `_seed_pool` emsali).

    Kipler: `FILL` yalnız havuzda bekleyenleri dağıtır, ızgaradakine dokunmaz.
    `REDISTRIBUTE` sabitlenmemiş (ve oturumu üretilmemiş) yerleşik girdileri
    havuza alıp baştan dağıtır — sabitlenenler yerinde kalır.

    OTOMATİK YERLEŞTİRİLMEYENLER: üst makam (Bakanlık/İl/İlçe MEM) sınavlarının
    tarih ve saati ilgili makamın kılavuzundadır (Yazılı ve Uygulamalı Sınavlar
    Yönergesi md. 5) — program bunları kendiliğinden bir güne koymaz, raporda
    gerekçesiyle listeler.
    """
    from apps.okul.normalize import tr_sort_key

    _ensure_draft(calendar)
    if mode not in AUTO_MODES:
        raise ValidationError({"mode": f"Geçersiz kip: {mode!r}."})

    result = AutoPlaceResult()

    if mode == AUTO_MODE_REDISTRIBUTE:
        for yerlesik in ExamCalendarEntry.objects.filter(
            calendar=calendar, placed_date__isnull=False, is_pinned=False
        ):
            if has_live_session(yerlesik):
                continue  # oturumu üretilmiş girdi taşınamaz (OYS Tur 644)
            yerlesik.placed_date = None
            yerlesik.period_no = None
            yerlesik.save(update_fields=["placed_date", "period_no", "updated_at"])
            result.cleared += 1

    slotlar = _auto_candidate_slots(calendar)
    if not slotlar:
        raise ValidationError(
            "Takvim aralığında hafta içi gün ya da tanımlı sınav saati yok — "
            "tarih aralığını veya Ayarlar → Ders saatleri seçimini gözden geçirin."
        )

    adaylar = list(
        ExamCalendarEntry.objects.filter(
            calendar=calendar, placed_date__isnull=True
        ).select_related("course")
    )
    for aday in list(adaylar):
        if aday.authority != ExamAuthority.SCHOOL:
            adaylar.remove(aday)
            result.skipped.append(
                {
                    "entry_id": aday.pk,
                    "course_name": aday.course.name,
                    "level": aday.level,
                    "reason": "Üst makam sınavı — tarih ve saati ilgili makamın "
                    "kılavuzunda ilan edilir (Yazılı ve Uygulamalı Sınavlar Yönergesi md. 5); "
                    "elle yerleştirin.",
                }
            )
    if not adaylar:
        return result

    # --- Bellek içi durum (skorlama için; doğrulama yine place_entry'de) ---
    roster_counts = okul_selectors.active_student_counts_by_level()
    kapasite = _total_room_capacity()
    # Seçmeli ders öğrenci listeleri BİR KEZ yüklenir (her aday × slot denemesi
    # `_scope_overlaps` çağırır); `place_entry` kendi dizinini ayrıca kurar.
    kayit_index = _calendar_enrollment_index(calendar)
    mevcut_onbellek: dict[int, int] = {}

    def mevcut_of(entry: ExamCalendarEntry) -> int:
        if entry.pk not in mevcut_onbellek:
            mevcut_onbellek[entry.pk] = _entry_student_count(entry, roster_counts, kayit_index)
        return mevcut_onbellek[entry.pk]

    # Kelebek sıra bütçesi için değişmeyen girdiler BİR KEZ okunur (aday × slot
    # kadar sorulacak); slot başına sonuç önbelleğe alınır, slot değişince düşer.
    sira_havuzu = _desk_pool()
    seviye_subeleri = _level_section_ids()
    uyum_onbellek: dict[tuple[date, int], dict[str, ButterflyFit]] = {}
    vardiyalar = _section_shifts()
    # Şube başına sayım YALNIZ ikili eğitimde gerekir (ve orada bir kez okunur).
    sube_dizini = _section_index() if vardiyalar else _EMPTY_SECTION_INDEX

    slot_girdileri: dict[tuple[date, int], list[ExamCalendarEntry]] = {}
    gun_seviye_yuk: dict[tuple[date, int], int] = {}
    gun_toplam: dict[date, int] = {}
    slot_mevcut: dict[tuple[date, int], int] = {}
    ust_makam_gunleri: set[tuple[date, int]] = set()

    def durumu_isle(entry: ExamCalendarEntry) -> None:
        if entry.placed_date is None or entry.period_no is None:
            return
        anahtar = (entry.placed_date, int(entry.period_no))
        slot_girdileri.setdefault(anahtar, []).append(entry)
        uyum_onbellek.pop(anahtar, None)  # slot değişti, sıra bütçesi bayatladı
        gun_seviye_yuk[(entry.placed_date, int(entry.level))] = (
            gun_seviye_yuk.get((entry.placed_date, int(entry.level)), 0) + 1
        )
        gun_toplam[entry.placed_date] = gun_toplam.get(entry.placed_date, 0) + 1
        slot_mevcut[anahtar] = slot_mevcut.get(anahtar, 0) + mevcut_of(entry)
        if entry.authority != ExamAuthority.SCHOOL:
            ust_makam_gunleri.add((entry.placed_date, int(entry.level)))

    for yerlesik in ExamCalendarEntry.objects.filter(
        calendar=calendar, placed_date__isnull=False
    ).select_related("course"):
        durumu_isle(yerlesik)

    def slot_uyumu(
        anahtar: tuple[date, int], aday: ExamCalendarEntry | None
    ) -> dict[str, ButterflyFit]:
        """Slotun VARDİYA BAŞINA sıra bütçesi; `aday` verilirse eklenmiş gibi."""
        girdiler = slot_girdileri.get(anahtar, [])
        if aday is None:
            if anahtar not in uyum_onbellek:
                uyum_onbellek[anahtar] = _butterfly_fits(
                    girdiler,
                    pool=sira_havuzu,
                    level_sections=seviye_subeleri,
                    roster_counts=roster_counts,
                    section_shifts=vardiyalar,
                    sections=sube_dizini,
                    index=kayit_index,
                )
            return uyum_onbellek[anahtar]
        return _butterfly_fits(
            [*girdiler, aday],
            pool=sira_havuzu,
            level_sections=seviye_subeleri,
            roster_counts=roster_counts,
            section_shifts=vardiyalar,
            sections=sube_dizini,
            index=kayit_index,
        )

    def toplam_acik(uyumlar: dict[str, ButterflyFit]) -> int:
        """Slotun TÜM oturumlarındaki açığın toplamı (ikili eğitimde iki sepet)."""
        return sum(u.deficit for u in uyumlar.values())

    def kelebek_farki(anahtar: tuple[date, int], aday: ExamCalendarEntry) -> int:
        """Adayın slota katılmasının sıra açığına etkisi (eksi = iyileştiriyor)."""
        # "Kelebek Değil" girdi kendi sınıfında yapılır: ne havuza öğrenci
        # katar ne derslik boşaltır. Salon kataloğu boşsa (sıra yok) denetim
        # hiç çalışmaz — veri yokluğu tercih üretmez.
        salon_var = bool(sira_havuzu.by_section or sira_havuzu.free)
        if not aday.is_butterfly or not salon_var:
            return 0
        return toplam_acik(slot_uyumu(anahtar, aday)) - toplam_acik(slot_uyumu(anahtar, None))

    # --- Sıra: en yüklü seviye ilk seçimi yapar (en-kısıtlı-önce) ---
    seviye_yuku: dict[int, int] = {}
    for aday in adaylar:
        seviye_yuku[int(aday.level)] = seviye_yuku.get(int(aday.level), 0) + 1
    adaylar.sort(
        key=lambda e: (
            -seviye_yuku[int(e.level)],
            int(e.level),
            0 if e.participant_type == ParticipantType.LEVEL else 1,
            tr_sort_key(str(e.course.name)),
            e.pk,
        )
    )

    for aday in adaylar:
        aday_mevcut = mevcut_of(aday)
        puanli: list[tuple[tuple[int, ...], int, date, int]] = []
        for slot_sira, (gun, saat) in enumerate(slotlar):
            seviye_gun = (gun, int(aday.level))
            # SERT ELEME — kapsamı kesişen sınav aynı saatte olamaz.
            if any(
                _scope_overlaps(aday, other, kayit_index)
                for other in slot_girdileri.get((gun, saat), ())
            ):
                continue
            # SERT ELEME — üst makam sınavı olan gün+seviye (YUSY md. 5).
            if seviye_gun in ust_makam_gunleri:
                continue
            gunluk = gun_seviye_yuk.get(seviye_gun, 0)
            if gunluk >= 3:
                continue  # 4. sınav sert sınırı (ÖDY md. 5/1-k) — place_entry de reddeder
            asim = int(kapasite > 0 and slot_mevcut.get((gun, saat), 0) + aday_mevcut > kapasite)
            kelebek = kelebek_farki((gun, saat), aday)
            # Leksikografik ceza demeti (motor `_pair_penalty` deseni): önce
            # mevzuat esası (günde 2), sonra salon gerçekliği, sonra kelebek sıra
            # bütçesi, sonra düzeyin o günkü yükü; "son günden başla" açıksa GEÇ
            # gün (yazı md. 7), sonra günlere yayma, erken ders saati; en sonda
            # slot sırası.
            #
            # `kelebek` slotun sıra AÇIĞINDAKİ DEĞİŞİMDİR, açığın kendisi değil —
            # ve eksi olabilir. Mutlak açık yanlış kararı verirdi: 180 kişilik
            # sınavın yanına 90 kişilik sınav koymak o slotun açığını 90'dan 45'e
            # düşürür ama boş bir slota koymak da 45 açık ÜRETİR; ikisi de "45"
            # görünür. Değişim bakınca birincisi -45, ikincisi +45 olur ve
            # yerleştirici sınavları MEVCUT DENGESİNE göre eşleştirir (10. sınıfın
            # tamamı ↔ 9. sınıfın tamamı). Toplam ihlali azaltan yön budur.
            gec_gun = -gun.toordinal() if from_last_day else 0
            puan = (
                int(gunluk >= 2),
                asim,
                kelebek,
                gunluk,
                gec_gun,
                gun_toplam.get(gun, 0),
                saat,
            )
            puanli.append((puan, slot_sira, gun, saat))
        puanli.sort(key=lambda t: (t[0], t[1]))

        yerlesti = False
        for _puan, _slot_sira, gun, saat in puanli:
            try:
                yerlestirme = place_entry(
                    aday, on_date=gun, period_no=saat, pin=False, report_butterfly=False
                )
            except ValidationError:
                continue
            durumu_isle(yerlestirme.entry)
            result.placed.append(
                {
                    "entry_id": aday.pk,
                    "course_name": aday.course.name,
                    "level": aday.level,
                    "date": gun.isoformat(),
                    "period_no": saat,
                }
            )
            result.warnings.extend(yerlestirme.warnings)
            yerlesti = True
            break
        if not yerlesti:
            result.skipped.append(
                {
                    "entry_id": aday.pk,
                    "course_name": aday.course.name,
                    "level": aday.level,
                    "reason": "Kurallara uyan boş slot kalmadı — takvim aralığını "
                    "genişletin, sınav saati ekleyin ya da elle yerleştirin.",
                }
            )

    # Kelebek sıra uyarıları SON durumdan üretilir (yerleştirme anındakiler
    # bastırıldı): bir sınav tek başınayken açık verir, dengi aynı slota gelince
    # açık kapanır — rapor ancak koşu bittiğinde doğruyu söyleyebilir.
    for anahtar in sorted(slot_girdileri):
        gun, saat = anahtar
        for vardiya, uyum in _by_shift(slot_uyumu(anahtar, None)):
            if uyum.desks > 0 and uyum.deficit > 0:
                result.warnings.append(
                    _butterfly_warning(
                        uyum, prefix=f"{_tr_date(gun)} {saat}. derste", shift=vardiya
                    )
                )

    # Aynı uyarı onlarca girdiden gelebilir; sıra korunarak teklenir.
    result.warnings = list(dict.fromkeys(result.warnings))
    return result


# --------------------------------------------------------------------------- #
# Slot → kelebek oturum üretimi (OYS D4)
# --------------------------------------------------------------------------- #


def _period_start_time(period_no: int, shift: str = "") -> time | None:
    """Ders saati listesinden başlangıç ('SS:DD' → time); yoksa None.

    İkili eğitimde `shift` oturumun vardiyasıdır: aynı ders saati sabah ve öğle
    gruplarında FARKLI zamanda başlar, oturumun saati de ona göre yazılır.
    """
    for p in _shift_periods(shift):
        if int(p["no"]) == period_no:
            raw = str(p.get("start", "")).strip()
            if raw:
                parts = raw.split(":")
                return time(int(parts[0]), int(parts[1]))
    return None


def _live_section_ids(entry: ExamCalendarEntry) -> tuple[list[int], list[int]]:
    """Girdinin şube kapsamını canlı/kayıp diye ayırır → (canlı pk'ler, kayıp pk'ler).

    `section_ids` bir JSON listesidir; şube soft-silinince ne FK koruması ne de
    kayda yansıyan bir temizlik vardır (CLAUDE.md: soft-delete ileri-FK'da
    süzmez). `get_class_section` soft-delete süzgeçli manager'dan okur, silinmiş
    şube `None` döner — kayıp pk'ler ÇAĞIRANA bildirilir, sessizce yutulmaz.
    """
    canli: list[int] = []
    kayip: list[int] = []
    for raw in entry.section_ids or []:
        sid = int(raw)
        if okul_selectors.get_class_section(sid) is None:
            kayip.append(sid)
        else:
            canli.append(sid)
    return canli, kayip


@transaction.atomic
def create_sessions_from_slot(
    calendar: ExamCalendar, *, on_date: date, period_no: int
) -> list[Any]:
    """Onaylı takvim slotundan TASLAK kelebek ExamSession üretir — VARDİYA BAŞINA.

    Adaylar = o slottaki is_butterfly=True girdilerden `session` bağı boş VEYA
    bağlı oturumu soft-silinmiş olanlar (yeniden üretilebilir). 'Kelebek Değil'
    girdiler DAHİL EDİLMEZ.

    Oturtma birimi `(gün, ders saati, vardiya)`dır (tasarım §2.5): ikili eğitimde
    aynı ders saatindeki sabah ve öğle sınavları farklı ZAMANDA yapılır, aynı
    salonları kullanamaz ve birbirinin yanına oturamaz — bu yüzden AYRI oturum
    olurlar, her biri kendi çizelgesinden saat ve kendi şubelerinin dersliklerini
    alır. Tam gün okulda tek oturum üretilir ve davranış eskisiyle birebir aynıdır.
    """
    from apps.sinav import selectors, services

    if calendar.status != ExamCalendarStatus.APPROVED:
        raise ValidationError("Oturum yalnız ONAYLANMIŞ takvimden üretilebilir.")

    slot_entries = list(
        selectors.entries_for_slot(calendar.pk, on_date, period_no).filter(is_butterfly=True)
    )
    # Bağı boş VEYA soft-silinmiş oturuma bağlı olanlar (yeniden üretim).
    candidates = [e for e in slot_entries if not has_live_session(e)]
    if not candidates:
        raise ValidationError(
            "Bu slotta oturum üretilecek (kelebek) girdi yok — hepsi zaten oturumlu."
        )

    # Kapsamı SİLİNMİŞ şubeye bakan girdi slotu KİLİTLEMEZ (31.08.2026 denetimi).
    # Şube pk'si JSON listede durur; şube soft-silinince FK koruması diye bir şey
    # yoktur ve onaylı takvimde girdi artık düzenlenemez (`_ensure_draft`) —
    # eskiden `add_session_course` "Şube bulunamadı (id=…)" atıp SLOTUN TAMAMINI
    # üretilemez yapıyordu (OYS Tur 644'ün kapattığı hata sınıfının onay sonrası
    # nüksü). Emsal `participants._resolve_sections` / `services._remap_sections`:
    # kayıp şube ATLANIR, kalanla devam edilir. Kapsamı tümüyle silinmiş girdi
    # oturuma alınmaz ve oturuma BAĞLANMAZ (şube geri açılınca yeniden üretilir);
    # sessiz düşmesin diye `calendar_validation` bunu kalıcı uyarı olarak basar.
    usable: list[tuple[ExamCalendarEntry, list[int] | None]] = []
    kapsamsiz: list[str] = []
    for entry in candidates:
        if entry.participant_type != ParticipantType.SECTIONS:
            usable.append((entry, None))
            continue
        canli, _kayip = _live_section_ids(entry)
        if not canli:
            kapsamsiz.append(f"{entry.course.name} — {_level_display(entry.level)}")
            continue
        usable.append((entry, canli))
    if not usable:
        raise ValidationError(
            "Bu slottaki girdilerin şube kapsamı silinmiş şubelere bakıyor "
            f"({', '.join(kapsamsiz)}) — şubeyi yeniden tanımlayın ya da takvimi "
            "taslağa alıp kapsamı düzeltin."
        )

    seviye_subeleri = _level_section_ids()
    vardiyalar = _section_shifts()

    # Girdileri VARDİYAYA böl. Bir girdinin şubeleri iki oturuma yayılmışsa o
    # sınav iki farklı saatte yapılacak demektir: aynı soru kâğıdı sabah ve
    # öğleden sonra kullanılamaz (ilk grup ikinciye söyler). Bölmek yerine
    # REDDEDİLİR — idareci ya sınavı iki ayrı girdiye ayırır (şube kapsamıyla)
    # ya da iki grubun birlikte olduğu bir saate alır.
    vardiya_girdileri: dict[str, list[tuple[ExamCalendarEntry, list[int] | None]]] = {}
    vardiya_subeleri: dict[str, set[int]] = {}
    yayilan: list[str] = []
    for entry, sections in usable:
        sids = (
            [int(x) for x in sections]
            if sections is not None
            else seviye_subeleri.get(int(entry.level), [])
        )
        kumeler: dict[str, list[int]] = {}
        for sid in sids:
            kumeler.setdefault(vardiyalar.get(sid, ""), []).append(sid)
        if len(kumeler) > 1:
            yayilan.append(f"{entry.course.name} — {_level_display(entry.level)}")
            continue
        vardiya = next(iter(kumeler), "")
        vardiya_girdileri.setdefault(vardiya, []).append((entry, sections))
        vardiya_subeleri.setdefault(vardiya, set()).update(sids)
    if yayilan:
        raise ValidationError(
            f"Şu sınavın şubeleri sabah ve öğleden sonra oturumlarına yayılmış: "
            f"{', '.join(yayilan)}. Aynı ders saati iki grupta farklı zamana denk "
            "geldiği için tek oturum üretilemez — sınavı şube kapsamıyla iki ayrı "
            "girdiye ayırın ya da iki grubun da okulda olduğu bir saate alın."
        )

    max_len = int(ExamSession._meta.get_field("name").max_length or 120)
    # Ülke geneli sınavın saati zilden değil Bakanlık kılavuzundan gelir; aynı oturumdaki
    # öteki sınavlar da onunla aynı anda başlar.
    resmi_saatler = official_exam_times(e for e, _ in usable)
    sessions: list[Any] = []
    for vardiya, girdiler in sorted(
        vardiya_girdileri.items(), key=lambda kv: (_SHIFT_ORDER.get(kv[0], 9), kv[0])
    ):
        resmi = [resmi_saatler[e.pk][0] for e, _ in girdiler if e.pk in resmi_saatler]
        start_time = resmi[0] if resmi else _period_start_time(period_no, vardiya) or time(8, 0)
        # OYS Tur 644: birleşik ad model sınırını aşarsa takvim-adı parçası kırpılır.
        oturum_eki = f" ({_SHIFT_LABELS[vardiya]})" if vardiya in _SHIFT_LABELS else ""
        suffix = f" — {_tr_date(on_date)} {period_no}. Ders{oturum_eki}"
        base_name = calendar.name
        if len(base_name) + len(suffix) > max_len:
            base_name = base_name[: max_len - len(suffix) - 1].rstrip() + "…"
        session = services.create_exam_session(
            name=f"{base_name}{suffix}",
            exam_date=on_date,
            start_time=start_time,
            term_id=calendar.semester_id,
        )
        for entry, sections in girdiler:
            # Katılımcı KAPSAMI takvimden oturuma AYNEN taşınır (eskiden "LEVEL"
            # sabitti): seçmeli ders havuzda şube şube seçilmişse üretilen oturum
            # dersi de yalnız o şubeleri kapsar, yoksa idareci aynı seçimi her slot
            # üretiminde yeniden yapardı. `sections` LEVEL kapsamda None'dır —
            # `add_session_course` o dalda zaten [] yazar.
            services.add_session_course(
                session,
                course_id=entry.course_id,
                participant_type=entry.participant_type,
                level=entry.level,
                section_ids=sections,
            )

        # Salon ön seçimi: SINAVA GİREN şubelerin derslikleri (20.09.2026 kullanıcı
        # kuralı). Sınavı olmayan şube o saatte derstedir — dersliği boş değildir ve
        # ön seçime giremez. Eski davranış katılımcı SEVİYELERİN tüm dersliklerini
        # alıyordu (31.08.2026); o kararın gerekçesi "aynı slotta seviye geneli başka
        # bir ders varsa onun salonları düşmesin" idi ve bu sürümde kapsam
        # BİRLEŞİMİYLE korunuyor: o oturumdaki her girdinin şubeleri toplanır.
        # İkili eğitimde birleşim VARDİYA İÇİNDEDİR: öbür oturumun derslikleri o
        # saatte doludur.
        rooms = selectors.rooms_for_sections(vardiya_subeleri.get(vardiya, set()))
        if rooms:
            services.set_session_rooms(session, [{"room_id": r.pk} for r in rooms])

        # Girdileri oturuma bağla (kapsamı silinmiş girdi BAĞLANMAZ — düzeltilince
        # aynı slottan yeniden üretilebilsin).
        ExamCalendarEntry.objects.filter(pk__in=[e.pk for e, _ in girdiler]).update(session=session)
        sessions.append(session)
    return sessions


def create_session_from_slot(calendar: ExamCalendar, *, on_date: date, period_no: int) -> Any:
    """Slottan TEK oturum üretir — `create_sessions_from_slot`un ilk oturumu.

    İkili eğitimde slot iki oturum üretebilir; tek oturum bekleyen eski çağıranlar
    (ve tam gün okulun tamamı) için ilk oturum döner.
    """
    return create_sessions_from_slot(calendar, on_date=on_date, period_no=period_no)[0]


# --------------------------------------------------------------------------- #
# Doğrulama + ızgara + katılımcı önizleme
# --------------------------------------------------------------------------- #


def calendar_validation(calendar: ExamCalendar) -> dict[str, list[str]]:
    """Takvim geneli doğrulama — errors (bloklayıcı) + warnings (uyarı)."""
    errors: list[str] = []
    warnings: list[str] = []
    periods = _bell_periods()
    valid_period_nos = {int(p["no"]) for p in periods}

    # Kapsamı silinmiş şubeye bakan girdi: yerleştirilmiş olsun ya da olmasın
    # uyarılır. Kaynağı önizleme DEĞİL doğrulamadır, çünkü önizlemenin uyarı
    # kanalı yok — `_section_scope_groups` kayıp şubeyi atlayıp sayıyı sessizce
    # küçültür, idareci "0 öğrenci"yi ancak burada görebilir. Onay SONRASI
    # silinen şube oturum üretiminden düşürüldüğü için (bkz.
    # `create_session_from_slot`) tek görünür iz bu satırdır.
    for entry in ExamCalendarEntry.objects.filter(
        calendar=calendar, participant_type=ParticipantType.SECTIONS
    ).select_related("course"):
        _, kayip = _live_section_ids(entry)
        if kayip:
            warnings.append(
                f"{entry.course.name} — {_level_display(entry.level)}: kapsamdaki "
                f"{len(kayip)} şube silinmiş; "
                "kapsamı düzeltin, o şubeler sınava alınmaz."
            )

    placed = ExamCalendarEntry.objects.filter(
        calendar=calendar, placed_date__isnull=False
    ).select_related("course")
    # Seviye + gün başına ders listesi (öğrenci-bazlı yük için).
    per_day: dict[tuple[int, date], list[int]] = {}
    # Seviye + gün başına makam kümesi (YUSY md. 5 — üst makam günü çakışması).
    authorities_per_day: dict[tuple[int, date], set[str]] = {}
    # Slot başına girdiler (aynı anda iki salonda olma + salon kapasitesi).
    per_slot: dict[tuple[date, int], list[ExamCalendarEntry]] = {}
    for e in placed:
        # Metin idareci dilindedir: iç kimlik ("Girdi #12") yazılmaz, sınav ders ve
        # düzeyiyle anılır (docs/sozluk.md; 01.10.2026).
        etiket = f"{e.course.name} — {_level_display(e.level)}"
        if valid_period_nos and e.period_no not in valid_period_nos:
            errors.append(
                f"{etiket}: yerleştirildiği {e.period_no}. ders saati okulun ders saatleri "
                "listesinde yok (Ayarlar → Ders saatleri)."
            )
        if e.placed_date is not None and not (
            calendar.start_date <= e.placed_date <= calendar.end_date
        ):
            # Takvim PDF'i bu sınavı yine BASAR (`_pdf_day_rows`) — resmî evrakta
            # sessizce kaybolmasın; uyarı tarihi düzeltmeyi hatırlatır.
            warnings.append(
                f"{etiket}: sınav tarihi ({e.placed_date.strftime('%d.%m.%Y')}) takvim "
                "aralığı dışında; PDF'e bu tarihle basılır — tarihi ya da takvim "
                "aralığını düzeltin."
            )
        if e.placed_date is not None:
            per_day.setdefault((e.level, e.placed_date), []).append(e.course_id)
            authorities_per_day.setdefault((e.level, e.placed_date), set()).add(e.authority)
            if e.period_no is not None:
                per_slot.setdefault((e.placed_date, int(e.period_no)), []).append(e)

    # Aynı anda iki sınav: `place_entry` bunu artık reddeder, ama denetim BURADA
    # da durur — kural konmadan önce kurulmuş takvimlerde (ve şube kapsamı
    # sonradan genişletilen girdilerde) çakışma sessiz kalmasın. Öğrenci listesi
    # yerleştirmeden SONRA değişirse (e-Okul yeniden aktarıldı) iki seçmeli
    # artık kesişebilir — bu denetim onu da yakalar.
    kayit_index = _calendar_enrollment_index(calendar)
    for (gun, saat), slot_girdileri in sorted(per_slot.items()):
        for i, birinci in enumerate(slot_girdileri):
            for ikinci in slot_girdileri[i + 1 :]:
                if _scope_overlaps(birinci, ikinci, kayit_index):
                    iki_dersli = _shared_student_count(birinci, ikinci, kayit_index)
                    neden = (
                        f"{iki_dersli} öğrenci iki dersi de alıyor"
                        if iki_dersli
                        else "kapsamları kesişiyor"
                    )
                    errors.append(
                        f"{_level_display(birinci.level)} {gun.strftime('%d.%m.%Y')} {saat}. ders: "
                        f"{birinci.course.name} ile {ikinci.course.name} aynı saatte "
                        f"ve {neden} — aynı öğrenci iki sınava giremez."
                    )

    kapasite = _total_room_capacity()
    roster_counts = okul_selectors.active_student_counts_by_level()
    if kapasite > 0:
        for (gun, saat), slot_girdileri in sorted(per_slot.items()):
            mevcut = sum(
                _entry_student_count(e, roster_counts, kayit_index) for e in slot_girdileri
            )
            if mevcut > kapasite:
                warnings.append(
                    f"{gun.strftime('%d.%m.%Y')} {saat}. ders: aynı saatte {mevcut} öğrenci sınava giriyor, "
                    f"aktif salon kapasitesi {kapasite}."
                )

    # Kelebek sıra bütçesi: kural konmadan önce kurulmuş takvimler, elle
    # yerleştirilmiş slotlar ve sonradan değişen şube/öğrenci listeleri için
    # kalıcı kanal (aynı-saat çakışmasındaki desen).
    sira_havuzu = _desk_pool()
    if sira_havuzu.by_section or sira_havuzu.free:
        seviye_subeleri = _level_section_ids()
        vardiyalar = _section_shifts()
        sube_dizini = _section_index() if vardiyalar else _EMPTY_SECTION_INDEX
        for (gun, saat), slot_girdileri in sorted(per_slot.items()):
            uyumlar = _butterfly_fits(
                slot_girdileri,
                pool=sira_havuzu,
                level_sections=seviye_subeleri,
                roster_counts=roster_counts,
                section_shifts=vardiyalar,
                sections=sube_dizini,
                index=kayit_index,
            )
            for vardiya, uyum in _by_shift(uyumlar):
                if uyum.desks > 0 and uyum.deficit > 0:
                    warnings.append(
                        _butterfly_warning(
                            uyum, prefix=f"{_tr_date(gun)} {saat}. derste", shift=vardiya
                        )
                    )

        # Şubeleri iki oturuma yayılmış sınav: o slottan oturum ÜRETİLEMEZ (aynı
        # soru kâğıdı sabah ve öğleden sonra kullanılamaz). Onay öncesinde
        # görünsün — `create_sessions_from_slot` bunu reddediyor ve idareci
        # hatayı ancak oturum üretirken görürdü.
        for entry in placed:
            if not entry.is_butterfly:
                continue
            kumeler = {
                vardiyalar.get(sid, "") for sid in _entry_section_ids(entry, seviye_subeleri)
            }
            if len(kumeler) > 1:
                warnings.append(
                    f"{entry.course.name} — {_level_display(entry.level)}: şubeleri sabah "
                    "ve öğleden sonra oturumlarına yayılmış; aynı ders saati iki grupta "
                    "farklı zamana denk geldiği için bu sınavdan oturum üretilemez. Şube "
                    "kapsamıyla iki ayrı girdiye ayırın."
                )
    for (level, day), makamlar in sorted(
        authorities_per_day.items(), key=lambda kv: (kv[0][1], kv[0][0])
    ):
        if ExamAuthority.SCHOOL in makamlar and len(makamlar) > 1:
            warnings.append(
                f"{_level_display(level)} {day.strftime('%d.%m.%Y')}: aynı güne hem okul hem üst makam "
                "sınavı yerleştirilmiş — üst makam sınav günlerinde okul geneli "
                "ayrıca sınav yapılmaz (Yazılı ve Uygulamalı Sınavlar Yönergesi md. 5)."
            )
    for (level, day), course_ids in per_day.items():
        max_load, affected = _daily_exam_load(calendar, level, day, course_ids)
        if max_load == 3:
            detail = f" ({affected} öğrenci)" if affected else ""
            warnings.append(
                f"{_level_display(level)} {day.strftime('%d.%m.%Y')}: bir öğrenciye aynı gün 3 sınav"
                f"{detail} — mevzuat esası 2."
            )
        elif max_load >= 4:
            errors.append(
                f"{_level_display(level)} {day.strftime('%d.%m.%Y')}: bir öğrenciye aynı gün {max_load} sınav "
                "— üst sınır aşıldı."
            )
    warnings.extend(_national_time_warnings(calendar))
    warnings.extend(_oyss_day_warnings(calendar))
    warnings.extend(_extra_time_warnings(calendar, list(placed)))
    return {"errors": errors, "warnings": warnings}


def _extra_time_warnings(calendar: ExamCalendar, placed: list[ExamCalendarEntry]) -> list[str]:
    """Ek süreli öğrenci ARDIŞIK iki ders saatinde sınava giriyor mu (07.10.2026)?

    Kalıcı sınav tedbirindeki ek süre ilk sınavı teneffüse ve ikinci sınavın
    başlangıcına taşır. Takvim girdisinde sınav süresi yoktur (süre oturumda
    verilir), bu yüzden kural yaklaşık ve İHTİYATLIDIR: ek süreli öğrencinin aynı
    gün n. ve n+1. ders saatinde sınavı varsa uyarılır. Kapsam katılımcı kuralının
    aynısıdır: sınıf düzeyinin tamamı, ya da öğrencinin şubesi kapsamda ve dersin
    o şubede öğrenci listesi varsa öğrenci listede. Metin yalnız SAYI söyler (ek
    süre tedbiri özel nitelikli veriye işaret eder — öğrenci kimliği yazılmaz).
    """
    from apps.okul.models import ClassSection, Student, StudentStatus
    from apps.sinav import services_individual

    ek_sure = services_individual.extra_minutes_map()
    if not ek_sure or not placed:
        return []
    ogrenciler = list(
        Student.objects.filter(pk__in=list(ek_sure), status=StudentStatus.ACTIVE).values_list(
            "pk", "class_level", "class_section"
        )
    )
    sube_pk = {
        (int(s.class_level), s.class_section): int(s.pk)
        for s in ClassSection.objects.filter(school_year_id=calendar.semester.school_year_id)
    }
    index = _calendar_enrollment_index(calendar)
    gun_saat: dict[tuple[date, int], list[ExamCalendarEntry]] = {}
    for entry in placed:
        if entry.placed_date is not None and entry.period_no is not None:
            gun_saat.setdefault((entry.placed_date, int(entry.level)), []).append(entry)

    sayac: dict[tuple[date, int, int], int] = {}
    for student_id, seviye, harf in ogrenciler:
        if seviye is None:
            continue
        sube = sube_pk.get((int(seviye), harf))
        for (gun, duzey), girdiler in gun_saat.items():
            if duzey != int(seviye):
                continue
            saatler = sorted(
                {
                    int(e.period_no)
                    for e in girdiler
                    if e.period_no is not None and _student_in_entry(e, student_id, sube, index)
                }
            )
            for onceki, sonraki in zip(saatler, saatler[1:], strict=False):
                if sonraki == onceki + 1:
                    anahtar = (gun, duzey, onceki)
                    sayac[anahtar] = sayac.get(anahtar, 0) + 1
    return [
        f"{_level_display(duzey)} {gun.strftime('%d.%m.%Y')}: ek süreli {n} öğrenci "
        f"{saat}. ve {saat + 1}. ders saatindeki iki sınava da giriyor; ek süre teneffüse "
        "taşar, ikinci sınava geç başlayabilir."
        for (gun, duzey, saat), n in sorted(sayac.items())
    ]


def _student_in_entry(
    entry: ExamCalendarEntry, student_id: int, section_pk: int | None, index: EnrollmentIndex
) -> bool:
    """Öğrenci bu takvim girdisinin sınavına girer mi — katılımcı kuralının takvim ayağı."""
    if entry.participant_type != ParticipantType.SECTIONS:
        return True
    if section_pk is None or section_pk not in {int(x) for x in entry.section_ids or []}:
        return False
    uyeler = index.members(entry.course_id, section_pk)
    return uyeler is None or student_id in uyeler


def _level_display(level: int) -> str:
    """Seviye görüntü metni: '9. Sınıf' / 'Hazırlık' — TEK KAYNAK.

    Havuz etiketleri, doğrulama uyarıları, seçmeli seçim listesi ve ızgara
    sütun başlığı AYNI metni basmak zorundadır. `level_label` zaten
    "9. Sınıf"/"Hazırlık" üretiyor; buradaki eski `f"{label}. sınıf"` dalı ÖLÜ
    KODDU (label hiçbir zaman salt rakam değil) ve `calendar_grid` aynı sonucu
    AYRI bir inline ifadeyle türetiyordu — iki kaynak sürüklenmesin diye ikisi
    de buraya bağlandı (çıktı birebir aynı kaldı).
    """
    from apps.dersler.services import level_label

    return level_label(level)


def _daily_exam_load(
    calendar: ExamCalendar, level: int, on_date: date, course_ids: list[int]
) -> tuple[int, int]:
    """Aynı gün + seviyedeki derslerde ÖĞRENCİ başına en yüksek sınav yükü.

    Dönüş (max_yuk, etkilenen): etkilenen = en yüksek yüke ulaşan öğrenci sayısı.
    KAYIT VERİSİ OLMAYAN ders seviyenin TAMAMINI kapsar sayılır (konservatif —
    ADR-0044 karar 13; risk #4: GEVŞETİLEMEZ). Kayıt verisi 19.09.2026'dan beri
    seçmeli ders öğrenci listesidir: `course_level_student_ids` yalnız dersin
    bütün kapsam şubelerinde liste varken küme döner, aksi hâlde boş (bilinmiyor)
    → o ders herkesin yüküne eklenir; algoritma OYS ile birebir korunur.

    DEĞİŞMEZ — takvim girdisine ŞUBE KAPSAMI (`section_ids`) gelmesi bu hesabı
    GEVŞETMEZ: kapsam verisi "hangi şubeler sınava girer"i söyler, "hangi
    ÖĞRENCİ o derse kayıtlı"yı değil. Seçmeli dersin kapsamı 9/A ile 9/B olsa
    bile o şubelerdeki her öğrencinin dersi seçtiği bilinmez; yükü şube
    kesişimine indirmek, aynı gün üç sınava giren öğrenciyi görünmez kılardı.
    Ders kayıt verisinin girdiği yer `course_level_student_ids`'tir (tam liste
    kuralı orada) — burası değil (ADR-0044 karar 13, risk #4).
    """
    from apps.dersler import selectors as ders_selectors

    if not course_ids:
        return (0, 0)
    full_cover = 0  # kayıt verisi olmayan dersler — herkesin yüküne eklenir
    counts: dict[int, int] = {}
    for course_id in course_ids:
        ids = ders_selectors.course_level_student_ids(
            course_id=course_id,
            level=level,
            school_year_id=calendar.semester.school_year_id,
            on_date=on_date,
        )
        if not ids:
            full_cover += 1
            continue
        for sid in ids:
            counts[sid] = counts.get(sid, 0) + 1
    if not counts:
        return (full_cover, 0)  # hiç kayıt verisi yok → ders sayısı = ortak yük
    max_specific = max(counts.values())
    affected = sum(1 for v in counts.values() if v == max_specific)
    return (max_specific + full_cover, affected)


def _section_student_count(class_level: int, class_section: str) -> int:
    """Şubedeki AKTİF öğrenci SAYISI — okul köprüsü üzerinden, yalnız COUNT.

    `student_list` arama verilmediğinde QuerySet döndürür; `.count()` saf bir
    SQL COUNT'tur, roster belleğe alınmaz (veri minimizasyonu — şifreli ad
    alanları hiç çözülmez). `list` dalı yalnız arama sürümü içindir, buraya
    düşmez; mypy için yine de karşılanır.
    """
    rows = okul_selectors.student_list(
        class_level=class_level, class_section=class_section, only_active=True
    )
    return rows.count() if isinstance(rows, QuerySet) else len(rows)


def _listed_student_count(members: frozenset[int], class_level: int, class_section: str) -> int:
    """Listedeki öğrencilerden HÂLÂ o şubede ve aktif olanların SAYISI (yalnız COUNT)."""
    from apps.okul.models import Student, StudentStatus

    return int(
        Student.objects.filter(
            pk__in=members,
            status=StudentStatus.ACTIVE,
            class_level=class_level,
            class_section=class_section,
        ).count()
    )


def _section_scope_groups(
    entry: ExamCalendarEntry, index: EnrollmentIndex | None = None
) -> list[tuple[str, int]] | None:
    """ŞUBE kapsamlı girdinin (etiket, sayı) kırılımı; kapsam yoksa None.

    Kapsam girdinin KENDİ şube listesinde durur — önizleme onu sayar. Şubede
    seçmeli dersin öğrenci listesi varsa (`index`) o şube listedeki, hâlâ
    şubede olan öğrenci kadar sayılır; listesiz şube tamamıyla. Silinmiş/
    bulunamayan şube atlanır: `get_class_section` soft-delete süzgeçlidir ve
    önizlemenin uyarı kanalı yoktur (dipnot sayıyı gösterir).
    """
    if entry.participant_type != ParticipantType.SECTIONS or not entry.section_ids:
        return None
    groups: list[tuple[str, int]] = []
    for sid in entry.section_ids:
        section = okul_selectors.get_class_section(int(sid))
        if section is None:
            continue
        uyeler = index.members(entry.course_id, int(section.pk)) if index is not None else None
        sayi = (
            _listed_student_count(uyeler, section.class_level, section.class_section)
            if uyeler is not None
            else _section_student_count(section.class_level, section.class_section)
        )
        groups.append((section.class_label, sayi))
    return groups


def entry_participant_preview(calendar: ExamCalendar) -> dict[int, dict[str, Any]]:
    """entry_id → {student_count, groups:[label], whole} (ızgara dipnotu)."""
    from apps.dersler import selectors as ders_selectors

    on_date = calendar.start_date
    kayit_index = _calendar_enrollment_index(calendar)
    result: dict[int, dict[str, Any]] = {}
    for entry in ExamCalendarEntry.objects.filter(calendar=calendar).select_related("course"):
        sections = _section_scope_groups(entry, kayit_index)
        if sections is not None:
            # ŞUBE kapsamı: sayım girdinin şube listesinden gelir; `whole`
            # False'tur — "seviyenin tamamı" DEĞİL, seçilen şubelerdir.
            result[entry.pk] = {
                "student_count": sum(n for _, n in sections),
                "whole": False,
                "groups": [f"{label} ({n})" for label, n in sections],
            }
            continue
        groups = ders_selectors.course_level_coverage(
            course_id=entry.course_id,
            level=entry.level,
            school_year_id=calendar.semester.school_year_id,
            on_date=on_date,
        )
        total = sum(g.student_count for g in groups)
        whole = len(groups) == 1 and groups[0].whole_sections
        result[entry.pk] = {
            "student_count": total,
            "whole": whole,
            "groups": [g.label for g in groups],
        }
    return result


def _level_options() -> list[dict[str, Any]]:
    return [
        {"value": int(o["value"]), "label": str(o["label"])} for o in okul_selectors.grade_levels()
    ]


def calendar_grid(calendar: ExamCalendar) -> dict[str, Any]:
    """FE + PDF ortak ızgara: seviyeler × günler × hücreler + havuz + doğrulama."""
    periods = _bell_periods()
    period_by_no = {int(p["no"]): p for p in periods}
    sinav_saatleri = set(exam_period_numbers())

    # Seviye sütunları: seçilebilir seviyeler ∪ girdi seviyeleri.
    entries = list(ExamCalendarEntry.objects.filter(calendar=calendar).select_related("course"))
    entry_levels = {e.level for e in entries}
    level_opts = _level_options()
    known = {o["value"] for o in level_opts}
    for lvl in sorted(entry_levels - known):
        level_opts.append({"value": lvl, "label": str(lvl)})
    # Sayım-only selector (veri minimizasyonu — roster PII çekmez).
    roster_counts = okul_selectors.active_student_counts_by_level()
    levels = [
        {
            "value": o["value"],
            "label": o["label"],
            # Sütun başlığı için hazır görüntü etiketi — havuz etiketleriyle
            # AYNI yardımcıdan ("9. Sınıf" / "Hazırlık"); ayrı inline ifade
            # iki kaynağın sürüklenmesine yol açıyordu.
            "display_label": _level_display(int(o["value"])),
            "student_count": roster_counts.get(o["value"], 0),
        }
        for o in level_opts
    ]

    # Günler = aralık içindeki tüm günler (hafta sonu işaretli).
    days: list[dict[str, Any]] = []
    cur = calendar.start_date
    while cur <= calendar.end_date:
        days.append(
            {
                "date": cur.isoformat(),
                "is_weekend": cur.weekday() >= 5,
                "weekday": cur.weekday(),
            }
        )
        cur += timedelta(days=1)

    # Soft-silinmiş oturum bağı "oturumlu" rozeti basmasın (A4): canlı oturum
    # kimlikleri tek sorguda toplanır, ölü bağ hücrede None görünür.
    live_ids = live_session_ids(entries)
    resmi_saatler = official_exam_times(entries)

    cells: dict[str, list[dict[str, Any]]] = {}
    unplaced: list[dict[str, Any]] = []
    for e in entries:
        cell = {
            "entry_id": e.pk,
            "course_id": e.course_id,
            "course_name": e.course.name,
            "level": e.level,
            "exam_kind": e.exam_kind,
            "is_butterfly": e.is_butterfly,
            "authority": e.authority,
            # Ülke geneli sınavın kılavuzdaki saati; yoksa boş (ders saatinin zili ayrıdır).
            "official_time": resmi_saatler[e.pk][1] if e.pk in resmi_saatler else "",
            # Hücre anahtarı biçimi SABİTTİR (CLAUDE.md §3); sözlüğe alan
            # EKLENEBİLİR — havuz tablosu ve ızgara kapsamı buradan okur.
            "participant_type": e.participant_type,
            "section_ids": list(e.section_ids or []),
            "participant_label": participant_scope_label(e.participant_type, e.section_ids),
            "session_id": e.session_id if e.session_id in live_ids else None,
            "note": e.note,
            # Sabitleme ızgara çipinde kilit ikonudur; otomatik yerleştirme
            # bu bayraklı girdileri yerinden oynatmaz.
            "is_pinned": e.is_pinned,
        }
        if e.placed_date is not None and e.period_no is not None:
            key = f"{e.placed_date.isoformat()}|{e.period_no}|{e.level}"
            cells.setdefault(key, []).append(cell)
        else:
            unplaced.append(cell)

    validation = calendar_validation(calendar)
    return {
        "calendar": {
            "id": calendar.pk,
            "name": calendar.name,
            "status": calendar.status,
            "start_date": calendar.start_date.isoformat(),
            "end_date": calendar.end_date.isoformat(),
        },
        "levels": levels,
        "periods": [
            {
                "no": int(p["no"]),
                "name": str(p.get("name", p["no"])),
                "start": p.get("start", ""),
                # Sınav saati ayarı ızgarada da görünür: dışındaki satırlar
                # soluk çizilir, otomatik yerleştirici oraya hiç bakmaz.
                "is_exam_period": int(p["no"]) in sinav_saatleri,
            }
            for p in periods
        ],
        "period_by_no": {str(k): v for k, v in period_by_no.items()},
        "days": days,
        "cells": cells,
        "unplaced": unplaced,
        "errors": validation["errors"],
        "warnings": validation["warnings"],
    }


# --------------------------------------------------------------------------- #
# Resmî PDF — imza bloğu takvime seçilen zümrelerden (B7 revizyonu)
# --------------------------------------------------------------------------- #

# Türkçe ay adları (WeasyPrint locale bağımsız — |date filtresi TR locale tuzağı).
_TR_MONTHS = (
    "",
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
)
_TR_WEEKDAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def _tr_date(d: date) -> str:
    return f"{d.day} {_TR_MONTHS[d.month]} {d.year} {_TR_WEEKDAYS[d.weekday()]}"


def _chair_name(department: Any) -> str:
    """Zümre başkanının adı; kayıt SİLİNMİŞSE boş (evrakta görev + "Ad Soyad / İmza").

    `head` ileri-FK erişimi `_base_manager` üzerinden (ve burada `select_related`
    JOIN'iyle) çözülür — ikisi de soft-delete süzgeci UYGULAMAZ. Personel silme
    soft-delete olduğundan (`services/persons.py`) `on_delete=PROTECT` hiç
    tetiklenmez; süzgeç bu yüzden burada elle konur, yoksa okuldan ayrılmış
    öğretmen resmî takvimde imzacı görünürdü.
    """
    head = department.head
    if head is None or head.deleted_at is not None:
        return ""
    return str(head.get_full_name())


def department_chairs(departments: Iterable[Any] | None = None) -> list[dict[str, str]]:
    """Zümreler → imza hücreleri `{"name", "role"}`, zümre adının Türk alfabesi sırasıyla.

    `departments` verilmezse okul zümre başkanları KURULUNDAKİ zümrelerin tamamı
    (Ayarlar → Zümreler, "Kurulda" işaretli) kullanılır — takvime zümre
    seçilmemişse ve mazeret sınav takviminde (seçim alanı yok) imza listesi
    budur. Başkanı olmayan ya da başkanı okuldan ayrılmış zümrede ad boş kalır
    (evrakta görev kalın, altında "Ad Soyad / İmza").
    """
    from apps.okul.normalize import tr_sort_key

    if departments is None:
        secilen = okul_selectors.subject_departments_sorted(board_only=True)
    else:
        secilen = sorted(departments, key=lambda d: tr_sort_key(d.name))
    return [{"name": _chair_name(d), "role": f"{d.name} Zümre Başkanı"} for d in secilen]


def _calendar_signatures(calendar: ExamCalendar) -> dict[str, Any]:
    """İmza bloğu: takvime SEÇİLEN zümreler; seçim yoksa kuruldaki zümrelerin tamamı.

    B7 revizyonu: OYS'de zümre modülü kuruluysa gerçek başkan adları basılırdı;
    KS'de zümre yapısı Ayarlar'da tanımlanır (`okul.SubjectDepartment`) ve
    takvim başına seçilir — seçilen zümrenin başkanı varsa adı basılır.

    01.10.2026 kullanıcı kararı: seçim YOKSA OYS'nin "modülsüz" yedek dalı
    (takvimdeki her dersten boş imza çizgisi) artık kullanılmaz. O dal tipik
    okulda 26 imza yeri basıyordu — "Psikoloji Zümre Başkanı", "Seçmeli Fizik
    Zümre Başkanı" gibi gerçekte olmayan unvanlarla — ve takvimi hiçbir düzende
    tek A4'e sığdırmıyordu. Yerine okul zümre başkanları kurulundaki zümrelerin
    tamamı basılır (`department_chairs`); zümreler öğretmen branşlarından
    üretildiği için (20.09.2026) katalog çoğu okulda doludur. Katalog BOŞSA zümre
    imzası basılmaz: yalnız düzenleyen müdür yardımcısı ve okul müdürü imzalar.

    Başkan adı ŞİFRELİ alandan çözülür → sıralama DB'de değil, zümre adına göre
    Python'da (Türk alfabesi). Sözleşme: `{"chairs": [{"name", "role"}],
    "school_chair_name": str}` — şablon bu iki anahtarı tüketir.
    """
    departments = list(calendar.signatory_departments.select_related("head").all())
    return {
        "chairs": department_chairs(departments or None),
        "school_chair_name": "",
    }


def _pdf_day_rows(grid: dict[str, Any], calendar: ExamCalendar) -> list[dict[str, Any]]:
    """PDF gün satırları: sınav içeren her gün — HAFTA SONU DAHİL (OYS Tur 644).

    place_entry hafta sonuna yalnız UYARIYLA izin verir; hafta sonu atlansa
    yerleştirilmiş girdi resmî çıktıdan sessizce kaybolurdu. Boş günler
    (hafta sonu dahil) zaten satır üretmez.

    `time_label` satırın ZAMAN metnidir ve BURADA hesaplanır — şablon iş kuralı
    tutmaz. Takvimin `print_period_times` ayarı kapalıysa boştur (yalnız "3.
    Ders" basılır); ikili eğitimde o satırda sınavı olan şubelerin vardiyalarına
    göre bir ya da iki saat taşır.

    HİÇBİR SINAV SESSİZCE KAYBOLMAZ (01.10.2026): ızgara yalnız takvim aralığının
    günlerini ve çizelgedeki ders saatlerini taşır. Aralık sonradan daraltılırsa
    ya da ders saati çizelgeden çıkarılırsa o sınav eskiden resmî evraktan
    düşüyordu (yalnız doğrulama uyarısı kalıyordu). Artık hücre anahtarından
    bulunan bu günler ve saatler de basılır; düzeltme çağrısı
    `calendar_validation`dadır.
    """
    section_shifts = _section_shifts()
    level_sections = _level_section_ids() if section_shifts else {}
    entries_by_id: dict[int, ExamCalendarEntry] = (
        {e.pk: e for e in ExamCalendarEntry.objects.filter(calendar=calendar)}
        if section_shifts
        else {}
    )
    print_times = bool(calendar.print_period_times)

    gunler = {str(day["date"]) for day in grid["days"]}
    saatler = {int(p["no"]) for p in grid["periods"]}
    ek_saatler: set[int] = set()
    for anahtar in grid["cells"]:
        gun_iso, saat_no, _duzey = anahtar.split("|")
        gunler.add(gun_iso)
        if int(saat_no) not in saatler:
            ek_saatler.add(int(saat_no))
    periods = sorted(
        [*grid["periods"], *({"no": n, "name": f"{n}. Ders", "start": ""} for n in ek_saatler)],
        key=lambda p: int(p["no"]),
    )

    day_rows: list[dict[str, Any]] = []
    for gun_iso in sorted(gunler):
        d = date.fromisoformat(gun_iso)
        period_cells: list[dict[str, Any]] = []
        for p in periods:
            slot_cells = []
            for level in grid["levels"]:
                key = f"{gun_iso}|{p['no']}|{level['value']}"
                slot_cells.append(grid["cells"].get(key, []))
            if any(slot_cells):
                shifts: set[str] = set()
                for hucreler in slot_cells:
                    for hucre in hucreler:
                        entry = entries_by_id.get(int(hucre["entry_id"]))
                        if entry is not None:
                            shifts |= _entry_shifts(
                                entry,
                                section_shifts=section_shifts,
                                level_sections=level_sections,
                            )
                period_cells.append(
                    {
                        "period": p,
                        "level_cells": slot_cells,
                        "time_label": _period_time_label(p, shifts, print_times=print_times),
                    }
                )
        if period_cells:
            day_rows.append(
                {
                    "label": _tr_date(d),
                    # Kompakt tablo (01.10.2026): tarih gg.aa.yyyy, gün adı ayrı
                    # sütunda — ikisi de günün satırlarını BİRLEŞTİREN hücrededir.
                    "date": d.strftime("%d.%m.%Y"),
                    "weekday": _TR_WEEKDAYS[d.weekday()],
                    "period_cells": period_cells,
                }
            )
    return day_rows


#: Açıklama satırının madde numarası ("1." / "2)") — asılı girinti için ayrılır.
_ITEM_NO = re.compile(r"^\s*(\d{1,2}[.)])\s+(.*\S)\s*$")


def _description_items(text: str) -> list[dict[str, str]]:
    """Açıklama metnini maddelere böler: `{"no": "1.", "text": "…"}`; boş satır düşer.

    Metin idarecinin serbest girdisidir ve numarayı İÇİNDE taşır; numara yalnız
    dizgi için ayrılır (sarılan satır numaranın altına değil metnin hizasına
    girer). Numarasız satır `no` boş bir paragraf olarak kalır — içerik
    değişmez, yalnız biçimlenir.
    """
    items: list[dict[str, str]] = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        match = _ITEM_NO.match(line)
        if match:
            items.append({"no": match.group(1), "text": match.group(2)})
        else:
            items.append({"no": "", "text": line.strip()})
    return items


@dataclass(frozen=True)
class CalendarPdfFit:
    """Takvim PDF'inin bir dizim varyantı: sayfa yönü + sıklık (01.10.2026).

    Kullanıcı isteği: "çıktı çok yer kaplıyor; mümkünse dikey ya da yatay TEK
    A4'e sığsın". Sığıp sığmadığı tahminle değil GERÇEK DİZİMLE ölçülür
    (`shared.pdf.html_to_pdf_fit`): varyantlar `CALENDAR_PDF_FITS` sırasıyla
    denenir, tek sayfaya sığan ilki basılır; hiçbiri sığmazsa en az sayfalı olan
    basılır ve tablo, gün bölünmeden (gün grubu tek parça) ikinci sayfaya akar.

    SIRA okunurluk tercihidir: önce punto, sonra yön — küçük takvim rahat puntoda
    yatay kalır (Tur 644 kararı), büyüyen takvim önce aynı puntoda dikeye, sonra
    sıkı puntoya iner. Alt sınır bilinçlidir: tablo 7,2 pt'nin, açıklama 6,4
    pt'nin altına inmez (evrak dipnotlarının 6,2-6,8 pt bandı) — daha büyük
    takvim okunmaz hâle gelmektense iki sayfaya akar.

    Değerler WeasyPrint dizimiyle ÖLÇÜLEREK seçildi (gerçek Anadolu Lisesi
    çizelgesiyle dört sentetik okul: 8, 24 ve 38 şube, bir de üç haftalık takvim
    — eski düzende hepsi üç sayfaydı); şablon iş kuralı tutmaz, ölçüler buradan
    `<head>`e basılır (gövdedeki stil yok sayılır — CLAUDE.md §2).
    """

    orientation: str  # "landscape" | "portrait"
    density: str  # teşhis ve test etiketi: "rahat" | "sıkı" | "en sıkı"
    margin_cm: tuple[float, float, float, float]  # üst, sağ, alt, sol
    letterhead_pt: tuple[float, float, float]  # T.C. · kurum · birim
    title_pt: float
    table_pt: float
    cell_pad_pt: tuple[float, float]  # dikey, yatay
    notes_pt: float
    sign_space_pt: float
    sign_name_pt: float
    gap_pt: float

    @property
    def chair_columns(self) -> int:
        """İmza şeridinde satır başına zümre başkanı (onay sütunu hariç)."""
        return 6 if self.orientation == "landscape" else 4

    def as_context(self) -> dict[str, Any]:
        """Şablona hazır METİN değerler — sayı yerelleştirmesi CSS'i bozmasın.

        Django kayan noktalı sayıyı TR yerelinde virgülle basar ("8,4pt" geçersiz
        CSS'tir); değerler bu yüzden burada noktalı metne çevrilir (`|unlocalize`
        deseninin Python tarafı).
        """

        def n(value: float) -> str:
            return f"{value:g}"

        return {
            "orientation": self.orientation,
            "margin": " ".join(f"{n(v)}cm" for v in self.margin_cm),
            "lh_tc": n(self.letterhead_pt[0]),
            "lh_authority": n(self.letterhead_pt[1]),
            "lh_unit": n(self.letterhead_pt[2]),
            "title": n(self.title_pt),
            "subtitle": n(round(self.title_pt * 0.72, 1)),
            "table": n(self.table_pt),
            "head": n(round(self.table_pt * 0.92, 1)),
            "pad_v": n(self.cell_pad_pt[0]),
            "pad_h": n(self.cell_pad_pt[1]),
            "notes": n(self.notes_pt),
            "sign_space": n(self.sign_space_pt),
            "sign_name": n(self.sign_name_pt),
            "sign_role": n(round(self.sign_name_pt - 1, 1)),
            "gap": n(self.gap_pt),
        }


def _fit(orientation: str, density: str) -> CalendarPdfFit:
    """Sıklık kademesinin ölçüleri; yön yalnız sayfa boyutu ve imza sütunlarıdır."""
    if density == "rahat":
        return CalendarPdfFit(
            orientation=orientation,
            density=density,
            margin_cm=(1.1, 1.3, 1.2, 1.3),
            letterhead_pt=(9.5, 10, 11.5),
            title_pt=11.5,
            table_pt=8.6,
            cell_pad_pt=(2.8, 4.5),
            notes_pt=7.4,
            sign_space_pt=24,
            sign_name_pt=8,
            gap_pt=8,
        )
    if density == "sıkı":
        return CalendarPdfFit(
            orientation=orientation,
            density=density,
            margin_cm=(0.9, 1.1, 1.1, 1.1),
            letterhead_pt=(8.5, 9, 10.5),
            title_pt=10.5,
            table_pt=7.9,
            cell_pad_pt=(1.9, 3.5),
            notes_pt=6.9,
            sign_space_pt=19,
            sign_name_pt=7.5,
            gap_pt=6,
        )
    return CalendarPdfFit(
        orientation=orientation,
        density="en sıkı",
        margin_cm=(0.8, 1.0, 1.0, 1.0),
        letterhead_pt=(8, 8.5, 10),
        title_pt=10,
        table_pt=7.2,
        cell_pad_pt=(1.2, 3),
        notes_pt=6.4,
        sign_space_pt=15,
        sign_name_pt=7,
        gap_pt=4,
    )


#: Deneme sırası — okunurluk tercihi (bkz. `CalendarPdfFit`).
CALENDAR_PDF_FITS: tuple[CalendarPdfFit, ...] = tuple(
    _fit(orientation, density)
    for density in ("rahat", "sıkı", "en sıkı")
    for orientation in ("landscape", "portrait")
)


def _calendar_pdf_context(calendar: ExamCalendar) -> dict[str, Any]:
    """Takvim PDF'inin VERİ bağlamı — dizim varyantından bağımsız, bir kez kurulur."""
    from shared.letterhead import letterhead_context
    from shared.text import tr_upper

    config = SchoolConfig.load()
    grid = calendar_grid(calendar)
    day_rows = _pdf_day_rows(grid, calendar)
    signatures = _calendar_signatures(calendar)
    has_external = any(
        hucre["authority"] != ExamAuthority.SCHOOL
        for gun in day_rows
        for pc in gun["period_cells"]
        for hucreler in pc["level_cells"]
        for hucre in hucreler
    )
    return {
        **letterhead_context(
            school_name=config.school_name,
            unit="Okul Müdürlüğü",
            district=config.district,
            principal_name=config.principal_name,
        ),
        "calendar": calendar,
        "calendar_title": tr_upper(calendar.name),
        "levels": grid["levels"],
        "day_rows": day_rows,
        # Lejant yalnız tabloda okul dışı makam sınavı varsa basılır (yer kazancı).
        "has_external": has_external,
        "description_items": _description_items(calendar.description_text),
        # Dipnot açıklamaların SONUNDA, ilk satırı "DİPNOT:" etiketli paragraflardır.
        "footnote_lines": [ln.strip() for ln in calendar.footnote_text.split("\n") if ln.strip()],
        "chairs": signatures["chairs"],
        "school_chair_name": signatures["school_chair_name"],
        "principal_name": config.principal_name,
        "is_draft": calendar.status != ExamCalendarStatus.APPROVED,
        # Sol alt altbilgi (documents/base.html, 01.10.2026): hangi çıktının güncel
        # olduğu ayırt edilsin. Yerel saat — UTC'den türetilmez.
        "print_stamp": timezone.localtime().strftime("%d.%m.%Y %H:%M"),
        # Onay tarihi UYGUNDUR bloğuna basılır (belgede hiçbir tarih yoktu); onaysız
        # takvimde elle doldurulacak boş tarih çizgisi kalır. Yerel tarih — UTC değil.
        "approved_on": (
            timezone.localtime(calendar.approved_at).strftime("%d.%m.%Y")
            if calendar.status == ExamCalendarStatus.APPROVED and calendar.approved_at
            else ""
        ),
    }


#: İmza şeridinin son hücresi. Eski etiket "Okul Zümre Başkanı" idi: mevzuatta
#: böyle bir unvan yok ve alan KS'de hiç dolmuyordu. Takvimi düzenleyen müdür
#: yardımcısıdır; bağlam anahtarı (`school_chair_name`) sözleşme gereği korunur.
_EDITOR_ROLE = "Düzenleyen — Müdür Yardımcısı"


def _sign_rows(
    chairs: list[dict[str, str]], school_chair_name: str, columns: int
) -> list[list[dict[str, str] | None]]:
    """İmza şeridi: zümre başkanları + düzenleyen, `columns`'lık satırlara dizili.

    Son satır boş hücreyle tamamlanır — sütunlar bütün satırlarda hizalı kalır.
    Okul müdürü (UYGUNDUR) bu hücrelere girmez: şeridin en sağ sütununu ortak
    parça kendisi ekler (print/_imza_seridi.html — takvim ve mazeret takvimi).
    """
    cells = [*chairs, {"name": school_chair_name, "role": _EDITOR_ROLE}]
    rows: list[list[dict[str, str] | None]] = []
    for start in range(0, len(cells), columns):
        row: list[dict[str, str] | None] = list(cells[start : start + columns])
        row.extend([None] * (columns - len(row)))
        rows.append(row)
    return rows


def _period_column(day_rows: list[dict[str, Any]]) -> tuple[str, bool]:
    """Ders saati sütununun genişliği (em) ve metnin sarıp sarmayacağı.

    Genişlik basılan en uzun metinden türer: saat basılmıyorsa "1. Ders" kadar,
    tek saatte "1. Ders · 08:30" kadar. İkili eğitimde vardiya adı ("Öğleden
    sonra 15:00") tek satıra sığdırılmaz — sütun sınırlı kalır, metin sarar.
    """
    longest = max(
        (
            len(str(pc["period"]["name"])) + (len(pc["time_label"]) + 3 if pc["time_label"] else 0)
            for day in day_rows
            for pc in day["period_cells"]
        ),
        default=7,
    )
    wraps = longest > 17
    width = min(max(0.56 * longest + 1.3, 5.6), 10.5)
    return f"{width:.1f}", wraps


def _render_calendar_html(context: dict[str, Any], fit: CalendarPdfFit) -> str:
    """Bir dizim varyantının HTML'i — veri bağlamı + o varyantın ölçüleri."""
    from django.template.loader import render_to_string

    period_width, period_wraps = _period_column(context["day_rows"])
    return render_to_string(
        "sinav/calendar_pdf.html",
        {
            **context,
            "fit": fit.as_context(),
            "sign_rows": _sign_rows(
                context["chairs"], context["school_chair_name"], fit.chair_columns
            ),
            "period_width": period_width,
            "period_wraps": period_wraps,
            # UYGUNDUR sütunu: yatayda dar pay yeter, dikeyde şerit 4 sütundur.
            "approve_width": "17" if fit.orientation == "landscape" else "24",
        },
    )


@dataclass(frozen=True)
class CalendarPdf:
    """Basılan takvim PDF'i ve hangi dizim varyantıyla basıldığı (teşhis + test)."""

    pdf: bytes
    fit: CalendarPdfFit
    pages: int


def render_calendar_pdf_fitted(calendar: ExamCalendar) -> CalendarPdf:
    """Resmî sınav takvimi PDF'i — tek A4'e sığan ilk dizim varyantıyla.

    Varyantlar `CALENDAR_PDF_FITS` sırasıyla denenir (bkz. `CalendarPdfFit`).
    Veri bağlamı bir kez kurulur, yalnız dizim ölçüleri değişir; şablon yalnız
    gereken varyant için işlenir.
    """
    from shared.pdf import html_to_pdf_fit

    context = _calendar_pdf_context(calendar)
    # Eşzamanlı basım kilidi — `shared.pdf` (19.09.2026 çöküş tanısı); bütün
    # denemeler aynı kilidin altındadır.
    sonuc = html_to_pdf_fit(
        (_render_calendar_html(context, fit) for fit in CALENDAR_PDF_FITS), max_pages=1
    )
    return CalendarPdf(pdf=sonuc.pdf, fit=CALENDAR_PDF_FITS[sonuc.variant], pages=sonuc.pages)


def render_calendar_pdf(calendar: ExamCalendar) -> bytes:
    """Resmî sınav takvimi PDF'i (WeasyPrint — documents/base.html; tek A4 hedefi)."""
    return render_calendar_pdf_fitted(calendar).pdf


# --------------------------------------------------------------------------- #
# Süreç takip kalemleri + matris
# --------------------------------------------------------------------------- #


@transaction.atomic
def create_track_item(
    *, name: str, description: str = "", order: int | None = None
) -> ExamTrackItem:
    name = name.strip()
    if not name:
        raise ValidationError({"name": "Kalem adı boş olamaz."})
    if ExamTrackItem.objects.filter(name=name).exists():
        raise ValidationError({"name": "Bu adla canlı bir kalem zaten var."})
    if order is None:
        last = ExamTrackItem.objects.order_by("-order").values_list("order", flat=True).first()
        order = (last or 0) + 10
    created: ExamTrackItem = ExamTrackItem.objects.create(
        name=name, description=description.strip(), order=order
    )
    return created


@transaction.atomic
def update_track_item(
    item: ExamTrackItem,
    *,
    name: str | None = None,
    description: str | None = None,
    is_active: bool | None = None,
) -> ExamTrackItem:
    if name is not None:
        name = name.strip()
        if not name:
            raise ValidationError({"name": "Kalem adı boş olamaz."})
        if ExamTrackItem.objects.filter(name=name).exclude(pk=item.pk).exists():
            raise ValidationError({"name": "Bu adla canlı bir kalem zaten var."})
        item.name = name
    if description is not None:
        item.description = description.strip()
    if is_active is not None:
        item.is_active = is_active
    item.save()
    return item


@transaction.atomic
def set_track_mark(
    *,
    entry: ExamCalendarEntry,
    item: ExamTrackItem,
    status: str | None,
    note: str | None = None,
    marked_by_name: str = "",
) -> ExamTrackMark | None:
    """İşaret upsert'i; status None → işareti kaldır (soft-delete).

    `note=None` → mevcut not KORUNUR (OYS Tur 644: FE durum döngüsü note
    göndermez; koşulsuz ezme kayıtlı notu siliyordu). Temizlemek için `note=""`.
    İşaretleyen ad-snapshot'ı boşsa yapılandırmadaki müdür adı basılır.
    """
    from apps.sinav.services import _default_stamp_name

    current: ExamTrackMark | None = ExamTrackMark.objects.filter(entry=entry, item=item).first()
    if status is None:
        if current is not None:
            current.delete()
        return None
    if status not in ExamTrackMarkStatus.values:
        raise ValidationError({"status": "Geçersiz durum."})
    stamp = " ".join((marked_by_name or "").split()) or _default_stamp_name()
    if current is None:
        created: ExamTrackMark = ExamTrackMark.objects.create(
            entry=entry,
            item=item,
            status=status,
            note=(note or "").strip(),
            marked_by_name=stamp,
            marked_at=timezone.now(),
        )
        return created
    current.status = status
    if note is not None:
        current.note = note.strip()
    current.marked_by_name = stamp
    current.marked_at = timezone.now()
    current.save(update_fields=["status", "note", "marked_by_name", "marked_at", "updated_at"])
    return current


def track_matrix(
    calendar: ExamCalendar, *, restrict_course_ids: set[int] | None = None
) -> dict[str, Any]:
    """Süreç takip matrisi: satır=girdi (ders+seviye), sütun=aktif kalem, hücre=işaret."""
    items = list(ExamTrackItem.objects.filter(is_active=True).order_by("order", "id"))
    entries = list(
        ExamCalendarEntry.objects.filter(calendar=calendar)
        .select_related("course")
        .order_by("course__name", "level", "exam_kind")
    )
    if restrict_course_ids is not None:
        entries = [e for e in entries if e.course_id in restrict_course_ids]
    entry_ids = [e.pk for e in entries]
    marks = ExamTrackMark.objects.filter(
        entry_id__in=entry_ids, item__is_active=True, item__deleted_at__isnull=True
    ).only("entry_id", "item_id", "status", "note", "marked_by_name", "marked_at")
    cell_map: dict[tuple[int, int], dict[str, Any]] = {}
    for m in marks:
        cell_map[(m.entry_id, m.item_id)] = {
            "item_id": m.item_id,
            "status": m.status,
            "note": m.note,
            "marked_by_name": m.marked_by_name,
            "marked_at": m.marked_at.isoformat(),
        }
    rows = [
        {
            "entry_id": e.pk,
            "course_name": e.course.name,
            "level": e.level,
            "exam_kind": e.exam_kind,
            "cells": [cell_map.get((e.pk, i.pk), {"item_id": i.pk, "status": None}) for i in items],
        }
        for e in entries
    ]
    return {
        "items": [
            {"id": i.pk, "name": i.name, "description": i.description, "order": i.order}
            for i in items
        ],
        "rows": rows,
    }
