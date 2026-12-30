"""Genel Bakış ekranının verisi (24.12.2026) — YALNIZ OKUR, hiçbir kayıt yazmaz.

İki soru yanıtlanır: "sizi bekleyen iş var mı" ve "sıradaki sınavlar neler". Kural
burada YAZILMAZ; her satır ilgili modülün kendi hesabından gelir (mazeret süresi
`services_makeup`, Bakanlık/OYSS durumu `services_calendar`, seçim bekleyenler
`dersler.selectors`). Panel yalnız toplar, sayar ve sıraya dizer.

KVKK: satırlar SAYI söyler; öğrenci adı, okul numarası ya da kimliği taşımaz. BEP,
sınav tedbiri, sınav muafiyeti ve cinsiyetle ilgili hiçbir iş buraya eklenmez — panel
herkesin göz ucuyla gördüğü ilk ekrandır.

Bağlantı adresi üretilmez: `kind` + `target_id` döner, sayfayı arayüz seçer.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from django.utils import timezone

from apps.dersler import selectors as ders_selectors
from apps.okul import selectors as okul_selectors
from apps.sinav import selectors, services_makeup, services_makeup_plan
from apps.sinav import services_calendar as takvim
from apps.sinav.models import (
    ExamCalendar,
    ExamCalendarEntry,
    ExamCalendarStatus,
    ExamSession,
    ExamSessionStatus,
    MakeupPlan,
    MakeupPlanItem,
    MakeupPlanStatus,
)

#: "Yaklaşan sınavlar" bölümünde gösterilen SINAVLI gün sayısı.
UPCOMING_DAYS = 3
#: Onaylı takvimde oturumu oluşturulmamış sınavın iş sayıldığı süre (gün).
SESSION_HORIZON_DAYS = 14
#: Aynı türden en çok bu kadar oturum tek tek yazılır, kalanı tek satırda sayılır.
MAX_SESSION_ROWS = 3

_OPEN_SESSION = (ExamSessionStatus.DRAFT, ExamSessionStatus.DISTRIBUTED)


def _tr(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def _task(
    kind: str,
    tone: str,
    badge: str,
    title: str,
    detail: str,
    *,
    target_id: int | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "tone": tone,
        "badge": badge,
        "title": title,
        "detail": detail,
        "target_id": target_id,
    }


def _names(items: list[str], limit: int = 3) -> str:
    """["a", "b", "c", "d"] → "a, b, c ve 1 ders daha"."""
    if len(items) <= limit:
        return ", ".join(items)
    return f"{', '.join(items[:limit])} ve {len(items) - limit} ders daha"


def _course_text(name: str, level: int) -> str:
    """Cümle içi ders adı: "11. sınıf Seçmeli Kimya"."""
    from apps.dersler.text import level_label

    return f"{level_label(level).replace('Sınıf', 'sınıf')} {name}"


# ---------------------------------------------------------------------------
# Bekleyen işler
# ---------------------------------------------------------------------------
def _setup_tasks(counts: dict[str, int], semester_id: int | None) -> list[dict[str, Any]]:
    """İlk kurulumda sıradaki adımlar — verisi girilmiş okulda hiç satır üretmez."""
    tasks = []
    if semester_id is None:
        tasks.append(
            _task(
                "setup_year",
                "setup",
                "İlk adım",
                "Aktif ders yılı ya da dönemi tanımlı değil",
                "Takvim ve oturumlar döneme bağlıdır.",
            )
        )
    if counts["students"] == 0:
        tasks.append(
            _task(
                "setup_students",
                "setup",
                "İlk adım",
                "Öğrenci listesi henüz aktarılmadı",
                "e-Okul sınıf listesini Kişiler ekranından yükleyin; şubeler de oluşur.",
            )
        )
    if counts["rooms"] == 0:
        tasks.append(
            _task(
                "setup_rooms",
                "setup",
                "İlk adım",
                "Sınav salonu tanımlı değil",
                "Şube derslikleri Sınav Salonları ekranında tek tıkla oluşturulur.",
            )
        )
    if (
        semester_id is not None
        and counts["students"]
        and not ExamCalendar.objects.filter(semester_id=semester_id).exists()
    ):
        tasks.append(
            _task(
                "setup_calendar",
                "setup",
                "Sıradaki adım",
                "Bu dönem için sınav takvimi yok",
                "Bakanlığın sınav haftaları yeni takvimde hazır gelir.",
            )
        )
    return tasks


def _absence_tasks(semester_id: int) -> list[dict[str, Any]]:
    rows = services_makeup.absence_rows(semester_id)
    ozet = services_makeup.absence_summary(rows)
    geciken = ozet["overdue"]
    bekleyen = ozet["pending"] - geciken
    alinmayan = sum(1 for r in rows if r["can_makeup"])
    tasks = []
    if geciken:
        tasks.append(
            _task(
                "absence_overdue",
                "urgent",
                "Süresi geçti",
                f"{geciken} mazeret kararı bekliyor",
                f"Sınavın üstünden {services_makeup.NOTICE_BUSINESS_DAYS} iş günü geçti.",
            )
        )
    if bekleyen:
        tasks.append(
            _task(
                "absence_pending",
                "warning",
                "Karar bekliyor",
                f"{bekleyen} mazeret kaydı için karar verilmedi",
                f"Bildirim süresi {services_makeup.NOTICE_BUSINESS_DAYS} iş günüdür.",
            )
        )
    if alinmayan:
        tasks.append(
            _task(
                "makeup_waiting",
                "warning",
                "Sınav bekliyor",
                f"{alinmayan} mazeretli kayıt mazeret sınavına alınmadı",
                "Mazeret sınavı aynı dönem içinde yapılır.",
            )
        )
    return tasks


def _makeup_plan_tasks(semester_id: int) -> list[dict[str, Any]]:
    tasks = []
    for plan in MakeupPlan.objects.filter(semester_id=semester_id).order_by("start_date", "pk"):
        if plan.status == MakeupPlanStatus.DRAFT:
            tasks.append(
                _task(
                    "makeup_plan_draft",
                    "draft",
                    "Taslak",
                    f"{plan.name} onaylanmadı",
                    "Oturumlar onaylı mazeret takviminden oluşturulur.",
                    target_id=plan.pk,
                )
            )
        elif acik := len(_open_plan_slots(plan)):
            tasks.append(
                _task(
                    "makeup_plan_sessions",
                    "warning",
                    "Eksik",
                    f"{plan.name}: {acik} sınav saatinin oturumu oluşturulmadı",
                    "Oturumlar mazeret takviminden tek seferde oluşturulur.",
                    target_id=plan.pk,
                )
            )
    return tasks


def _open_plan_slots(plan: MakeupPlan) -> dict[tuple[date, int], list[MakeupPlanItem]]:
    """Mazeret takviminin bugünden sonraki, oturumu oluşturulmamış sınav saatleri.

    Mazeretli öğrencisi kalmamış kalem sayılmaz: `create_sessions` da onu atlar.
    """
    bugun = timezone.localdate()
    items = [
        i
        for i in services_makeup_plan._live_items(plan)
        if i.placed_date is not None and i.period_no is not None and i.placed_date >= bugun
    ]
    kayitlar = services_makeup_plan._item_records(items)
    slots: dict[tuple[date, int], list[MakeupPlanItem]] = {}
    for item in items:
        if services_makeup_plan.live_item_session(item) is None and kayitlar[item.pk]:
            assert item.placed_date is not None and item.period_no is not None
            slots.setdefault((item.placed_date, int(item.period_no)), []).append(item)
    return slots


def _choice_task(school_year_id: int) -> list[dict[str, Any]]:
    sayi = len(ders_selectors.pending_elective_choices(school_year_id))
    if not sayi:
        return []
    return [
        _task(
            "elective_choices",
            "warning",
            "Eksik",
            f"{sayi} öğrencinin seçmeli ders seçimi bekliyor",
            "Seçim yapılmadan bu şubelerin bölünmüş derslerini içeren oturumlar dağıtılamaz.",
        )
    ]


def _session_tasks(semester_id: int) -> list[dict[str, Any]]:
    bugun = timezone.localdate()
    acik = list(
        ExamSession.objects.filter(semester_id=semester_id, status__in=_OPEN_SESSION).order_by(
            "exam_date", "start_time", "pk"
        )
    )
    tasks = []
    gecmis = [s for s in acik if s.exam_date < bugun]
    if gecmis:
        tek = gecmis[0] if len(gecmis) == 1 else None
        tasks.append(
            _task(
                "session_past",
                "warning",
                "Tarihi geçti",
                f"{tek.name} onaylanmadı"
                if tek
                else f"{len(gecmis)} oturum onaylanmadan tarihi geçti",
                "Yoklama yalnız onaylı oturumda alınır; yapılmayacaksa oturumu silin.",
                target_id=tek.pk if tek else None,
            )
        )
    for durum, kind, badge, eksik, detay in (
        (
            ExamSessionStatus.DRAFT,
            "session_draft",
            "Taslak",
            "dağıtılmadı",
            "Dersler ve salonlar hazırsa dağıtın.",
        ),
        (
            ExamSessionStatus.DISTRIBUTED,
            "session_distributed",
            "Onay bekliyor",
            "onaylanmadı",
            "Yerleşimi denetleyip onaylayın.",
        ),
    ):
        siradakiler = [s for s in acik if s.exam_date >= bugun and s.status == durum]
        for s in siradakiler[:MAX_SESSION_ROWS]:
            tasks.append(
                _task(
                    kind,
                    "draft",
                    badge,
                    f"{s.name} {eksik}",
                    f"Sınav tarihi {_tr(s.exam_date)}. {detay}",
                    target_id=s.pk,
                )
            )
        kalan = len(siradakiler) - MAX_SESSION_ROWS
        if kalan > 0:
            tasks.append(
                _task(
                    "session_more",
                    "draft",
                    badge,
                    f"{kalan} oturum daha {eksik}",
                    "Tarihleri ileride.",
                )
            )
    return tasks


def _calendar_tasks(calendars: Iterable[ExamCalendar], school_year_id: int) -> list[dict[str, Any]]:
    """Takvimin eksikleri — bitiş tarihi geçmiş takvim artık iş değildir."""
    bugun = timezone.localdate()
    kapsam = ders_selectors.course_section_map(school_year_id)
    tasks = []
    for calendar in calendars:
        if calendar.end_date < bugun:
            continue
        if calendar.status == ExamCalendarStatus.APPROVED:
            eksik = _entries_without_session(calendar)
            if eksik:
                tasks.append(
                    _task(
                        "calendar_sessions",
                        "warning",
                        "Eksik",
                        f"{calendar.name}: {eksik} sınavın oturumu oluşturulmadı",
                        f"Önümüzdeki {SESSION_HORIZON_DAYS} günün sınavları sayıldı.",
                        target_id=calendar.pk,
                    )
                )
            continue
        if calendar.status == ExamCalendarStatus.DRAFT:
            tasks.extend(_ministry_tasks(calendar, kapsam))
        sunuldu = calendar.status == ExamCalendarStatus.SUBMITTED
        tasks.append(
            _task(
                "calendar_draft",
                "draft",
                "Onay bekliyor" if sunuldu else "Taslak",
                f"{calendar.name} onaylanmadı",
                f"Takvim {_tr(calendar.start_date)} günü başlıyor."
                if calendar.start_date > bugun
                else f"Takvim {_tr(calendar.start_date)} günü başladı.",
                target_id=calendar.pk,
            )
        )
    return tasks


def _ministry_tasks(
    calendar: ExamCalendar, scope: dict[tuple[int, int], list[int]]
) -> list[dict[str, Any]]:
    """Bakanlığın gün verdiği, takvimde yerini almamış sınavlar (tarihi geçen sayılmaz)."""
    bugun = timezone.localdate().isoformat()
    oyss = [r for r in takvim.oyss_plan(calendar) if r["date"] >= bugun]
    ulke = [r for r in takvim.national_exam_plan(calendar) if r["date"] >= bugun]
    havuzda_yok = [r for r in oyss if r["status"] == "needs_pool"]
    subesiz = [
        _course_text(r["pool_course_name"], r["level"])
        for r in havuzda_yok
        if not scope.get((r["course_id"], r["level"]))
    ]
    bekleyen = sum(1 for r in [*ulke, *oyss] if r["status"] == "pending")
    # Şubesi girilmiş ama takvim havuzuna alınmamış seçmeli: iş takvim sayfasındadır.
    bekleyen += len(havuzda_yok) - len(subesiz)
    tasks = []
    if subesiz:
        tasks.append(
            _task(
                "elective_sections",
                "warning",
                "Eksik",
                f"{_names(subesiz)} için şube girilmedi",
                "Şubesi girilmeyen seçmeli dersin OYSS sınavı takvime yerleşmez. Dersi "
                "okutmuyorsanız takvimdeki OYSS ayarlarından kapatın.",
            )
        )
    if bekleyen:
        tasks.append(
            _task(
                "ministry_pending",
                "warning",
                "Eksik",
                f"{calendar.name}: {bekleyen} sınav Bakanlığın gün ya da saatinde değil",
                "Takvim sayfasındaki Bakanlık bölümünden uygulayabilirsiniz.",
                target_id=calendar.pk,
            )
        )
    return tasks


def _entries_without_session(calendar: ExamCalendar) -> int:
    """Yakın tarihli KELEBEK sınavlarından oturumu olmayanlar.

    Kelebek dışı girdiden oturum üretilmez (`create_sessions_from_slot`), sayılmaz.
    """
    bugun = timezone.localdate()
    entries = [
        e
        for e in selectors.calendar_entries(calendar.pk, placed=True).filter(is_butterfly=True)
        if e.placed_date is not None
        and bugun <= e.placed_date <= bugun + timedelta(days=SESSION_HORIZON_DAYS)
    ]
    canli = takvim.live_session_ids(entries)
    return sum(1 for e in entries if e.session_id not in canli)


# ---------------------------------------------------------------------------
# Yaklaşan sınavlar
# ---------------------------------------------------------------------------
def _course_lines(pairs: Iterable[tuple[str, int | None]]) -> list[str]:
    """Aynı dersin düzeylerini birleştirir: "Fizik — 9. ve 10. Sınıf"."""
    from apps.dersler.text import level_label

    duzeyler: dict[str, set[int]] = {}
    for ad, level in pairs:
        duzeyler.setdefault(ad, set())
        if level is not None:
            duzeyler[ad].add(level)
    satirlar = []
    for ad, levels in duzeyler.items():
        etiketler = [level_label(level) for level in sorted(levels)]
        kisa = [e.removesuffix(" Sınıf") for e in etiketler[:-1]]
        if kisa:
            satirlar.append(f"{ad} — {', '.join(kisa)} ve {etiketler[-1]}")
        else:
            satirlar.append(" — ".join([ad, *etiketler]))
    return satirlar


def _slot_status(calendar: ExamCalendar, slot: list[ExamCalendarEntry]) -> str:
    if calendar.status != ExamCalendarStatus.APPROVED:
        return "Takvim taslak"
    # Kelebek dışı sınav kendi sınıfında yapılır; ondan oturum beklenmez.
    return "Oturum yok" if any(e.is_butterfly for e in slot) else "Kendi sınıfında"


def _upcoming(
    calendars: list[ExamCalendar], semester_ids: list[int]
) -> tuple[list[dict[str, Any]], int]:
    """(ilk sınavlı günler, kalan gün sayısı).

    Oturumu olan sınavda tarih ve saat OTURUMUNDUR (sonradan değiştirilebilir); takvim
    girdisi yalnız canlı oturumu yoksa kendi satırıyla görünür — sınav iki kez yazılmaz.
    """

    bugun = timezone.localdate()
    gunler: dict[date, list[tuple[tuple[Any, ...], dict[str, Any]]]] = {}

    sessions = (
        selectors.exam_sessions()
        .filter(semester_id__in=semester_ids, exam_date__gte=bugun)
        .exclude(status=ExamSessionStatus.ARCHIVED)
    )
    for s in sessions:
        dersler = _course_lines((sc.course.name, sc.level) for sc in s.courses.all())
        saat = s.start_time.strftime("%H:%M")
        gunler.setdefault(s.exam_date, []).append(
            (
                (saat, 0, s.pk),
                {
                    "kind": "session",
                    "target_id": s.pk,
                    "time_label": saat,
                    "title": s.name,
                    "courses": dersler,
                    "status": s.status,
                    "status_label": s.get_status_display(),
                    "is_makeup": s.is_makeup,
                },
            )
        )

    vardiyalar = takvim._section_shifts()
    duzey_subeleri = takvim._level_section_ids() if vardiyalar else {}
    saatler = {int(p["no"]): p for p in takvim._bell_periods()}
    for calendar in calendars:
        entries = [
            e
            for e in selectors.calendar_entries_sorted(calendar.pk, placed=True)
            if e.placed_date is not None and e.placed_date >= bugun
        ]
        canli = takvim.live_session_ids(entries)
        resmi_saatler = takvim.official_exam_times(entries)
        slotlar: dict[tuple[date, int], list[ExamCalendarEntry]] = {}
        for e in entries:
            if e.session_id not in canli and e.period_no is not None:
                assert e.placed_date is not None
                slotlar.setdefault((e.placed_date, int(e.period_no)), []).append(e)
        for (gun, no), slot in slotlar.items():
            period = saatler.get(no, {"no": no})
            vardiya: set[str] = set()
            for e in slot:
                vardiya |= takvim._entry_shifts(
                    e, section_shifts=vardiyalar, level_sections=duzey_subeleri
                )
            gunler.setdefault(gun, []).append(
                (
                    (str(period.get("start") or "99"), 1, no),
                    {
                        "kind": "calendar",
                        "target_id": calendar.pk,
                        # Ülke geneli sınavda zil saati değil Bakanlığın saati yazılır.
                        "time_label": next(
                            (resmi_saatler[e.pk][1] for e in slot if e.pk in resmi_saatler),
                            takvim._period_time_label(period, vardiya, print_times=True),
                        ),
                        "title": str(period.get("name") or f"{no}. Ders"),
                        "courses": _course_lines((e.course.name, e.level) for e in slot),
                        "status": calendar.status,
                        "status_label": _slot_status(calendar, slot),
                        "is_makeup": False,
                    },
                )
            )
    for plan in MakeupPlan.objects.filter(semester_id__in=semester_ids):
        for (gun, no), items in _open_plan_slots(plan).items():
            period = saatler.get(no, {"no": no})
            gunler.setdefault(gun, []).append(
                (
                    (str(period.get("start") or "99"), 2, no),
                    {
                        "kind": "makeup_plan",
                        "target_id": plan.pk,
                        "time_label": str(period.get("start") or ""),
                        "title": str(period.get("name") or f"{no}. Ders"),
                        "courses": _course_lines((i.course.name, i.level) for i in items),
                        "status": plan.status,
                        "status_label": "Takvim taslak"
                        if plan.status == MakeupPlanStatus.DRAFT
                        else "Oturum yok",
                        "is_makeup": True,
                    },
                )
            )
    sirali = sorted(gunler)
    return [
        {
            "date": gun.isoformat(),
            "weekday_label": takvim._TR_WEEKDAYS[gun.weekday()],
            "days_left": (gun - bugun).days,
            "items": [satir for _, satir in sorted(gunler[gun], key=lambda x: x[0])],
        }
        for gun in sirali[:UPCOMING_DAYS]
    ], max(0, len(sirali) - UPCOMING_DAYS)


_TONE_ORDER = {"setup": 0, "urgent": 1, "warning": 2, "draft": 3}


def overview() -> dict[str, Any]:
    """Genel Bakış'ın bütün verisi (tek istek)."""
    counts = {
        "students": sum(okul_selectors.active_student_counts_by_level().values()),
        "sections": okul_selectors.class_sections().count(),
        "personnel": okul_selectors.setup_status()["personnel_count"],
        "rooms": selectors.exam_rooms().count(),
    }
    yil = okul_selectors.active_school_year()
    donemler = services_makeup.semester_options()
    donem = next((d for d in donemler if d["default"]), None)
    tasks = _setup_tasks(counts, donem["id"] if donem else None)
    upcoming: list[dict[str, Any]] = []
    kalan = 0
    if yil is not None and donem is not None:
        calendars = list(selectors.exam_calendars(school_year_id=yil.pk).order_by("start_date"))
        tasks += _absence_tasks(donem["id"])
        tasks += _choice_task(yil.pk)
        tasks += _session_tasks(donem["id"])
        tasks += _calendar_tasks(calendars, yil.pk)
        tasks += _makeup_plan_tasks(donem["id"])
        upcoming, kalan = _upcoming(calendars, [d["id"] for d in donemler])
    # Kararlı sıralama: aynı önemdeki işler yukarıdaki sırada kalır.
    tasks.sort(key=lambda t: _TONE_ORDER[t["tone"]])
    return {
        "semester_label": donem["label"] if donem else "",
        "tasks": tasks,
        "upcoming": upcoming,
        "upcoming_more_days": kalan,
        "counts": counts,
    }
