"""sinav servisleri — salon (F2) + oturum (F3) + evrak (F4) + kitapçık (F5) + gözetmen (F7).

OYS `sinav_islemleri/services.py`'den UYARLA (tasarım §11): `created_by`/User
damgaları düşer (tek kullanıcı — ad-snapshot + zaman kalır), core köprüleri
yerel `apps.okul`/`apps.dersler` selector'larına bağlanır (fonksiyon imzaları
korunur — köprü uyarlaması risk #2). Gözetmen ELLE atanır (F7; oto-atama
alınmadı — TB4), takvim mantığı `services_calendar.py`'dedir (F6); GROUPS
katılımcı tipi alınmadı (TB7).
"""

from __future__ import annotations

import copy
import logging
import math
import random
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import timedelta
from types import EllipsisType
from typing import Any

from django.core.exceptions import ValidationError
from django.core.files.storage import Storage
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.dersler import selectors as ders_selectors
from apps.dersler import services as ders_services
from apps.okul import normalize as okul_normalize
from apps.okul import selectors as okul_selectors
from apps.okul.models import (
    ClassSection,
    Personnel,
    ProximityMode,
    SchoolConfig,
    SectionSpreadMode,
    SeparationMode,
)
from apps.sinav import (
    booklet,
    engine,
    layout,
    oyss_paper,
    participants,
    question_pdf,
    reports,
    services_individual,
    validator,
)
from apps.sinav.models import (
    BookletRun,
    BookletRunStatus,
    ExamAttendanceRecord,
    ExamRoom,
    ExamRoomGroup,
    ExamSession,
    ExamSessionCourse,
    ExamSessionRoom,
    ExamSessionStatus,
    ExamSessionType,
    ExcuseStatus,
    ExemptionReason,
    LayoutMode,
    NumberingScheme,
    ParticipantType,
    PlacementRule,
    ProctorAssignment,
    ProctorExemption,
    ProctorRole,
    QuestionDocument,
    RuleReason,
    RuleScope,
    RuleType,
    ScoreMode,
    SeatAssignment,
    SeatPreference,
    SeatStatus,
)

logger = logging.getLogger("kelebek_sinav.sinav")


def _normalize_room_name(name: str) -> str:
    """Salon adındaki kenar/iç fazla boşlukları temizle."""
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise ValidationError("Salon adı boş olamaz.")
    return cleaned


def _resolve_linked_section(section_id: int | None) -> ClassSection | None:
    """Bağlı şubeyi okul köprüsünden çözer (model importu şube kataloğuna)."""
    if section_id is None:
        return None
    section = okul_selectors.get_class_section(section_id)
    if section is None:
        raise ValidationError("Bağlı şube bulunamadı.")
    return section


def _resolve_room_group(group_id: int | None) -> ExamRoomGroup | None:
    """Küme pk'sini nesneye çevirir; bilinmeyen pk Türkçe 400 üretir."""
    if group_id is None:
        return None
    group: ExamRoomGroup | None = ExamRoomGroup.objects.filter(pk=group_id).first()
    if group is None:
        raise ValidationError("Derslik kümesi bulunamadı.")
    return group


@transaction.atomic
def create_exam_room(
    *,
    name: str,
    layout_plan: dict[str, Any] | None = None,
    numbering_scheme: str | None = None,
    block: str = "",
    group_id: int | None = None,
    linked_section_id: int | None = None,
) -> ExamRoom:
    """Yeni salon oluşturur; plan verilmezse boş varsayılan plan kullanılır.

    Plan şeması burada (servis katmanında) doğrulanır — geçersiz plan Türkçe
    mesajlı ``ValidationError`` fırlatır, kayıt yazılmaz.
    """
    cleaned = _normalize_room_name(name)
    if ExamRoom.objects.filter(name=cleaned).exists():
        raise ValidationError(f"'{cleaned}' adlı salon zaten kayıtlı.")
    plan_raw: dict[str, Any] = (
        copy.deepcopy(layout.DEFAULT_LAYOUT_PLAN) if layout_plan is None else layout_plan
    )
    layout.validate_layout_plan(plan_raw)
    room: ExamRoom = ExamRoom.objects.create(
        name=cleaned,
        block=(block or "").strip(),
        group=_resolve_room_group(group_id),
        linked_section=_resolve_linked_section(linked_section_id),
        layout_plan=plan_raw,
        numbering_scheme=numbering_scheme or ExamRoom._meta.get_field("numbering_scheme").default,
    )
    return room


def update_exam_room(
    room: ExamRoom,
    *,
    name: str | None = None,
    layout_plan: dict[str, Any] | None = None,
    numbering_scheme: str | None = None,
    block: str | None = None,
    group_id: int | None | EllipsisType = ...,
    linked_section_id: int | None | EllipsisType = ...,
    is_active: bool | None = None,
) -> ExamRoom:
    """Salon alanlarını günceller (kısmi). Plan değişiyorsa şema yeniden doğrulanır.

    `linked_section_id=...` ve `group_id=...` sentinelleri "değiştirme" demektir;
    None geçirilirse eşleme/küme açıkça kaldırılır.
    """
    if name is not None:
        cleaned = _normalize_room_name(name)
        if ExamRoom.objects.exclude(pk=room.pk).filter(name=cleaned).exists():
            raise ValidationError(f"'{cleaned}' adlı salon zaten kayıtlı.")
        room.name = cleaned
    if layout_plan is not None:
        layout.validate_layout_plan(layout_plan)
        room.layout_plan = layout_plan
    if numbering_scheme is not None:
        room.numbering_scheme = numbering_scheme
    if block is not None:
        room.block = block.strip()
    if not isinstance(group_id, EllipsisType):
        room.group = _resolve_room_group(group_id)
    if not isinstance(linked_section_id, EllipsisType):
        room.linked_section = _resolve_linked_section(linked_section_id)
    if is_active is not None:
        room.is_active = is_active
    room.save()
    return room


def room_seats(room: ExamRoom) -> list[layout.Seat]:
    """Salonun numaralandırılmış koltukları (plan + düzenden türetilir).

    Editör önizlemesi, kroki (R1) ve dağıtım motoru aynı listeden okur.
    """
    plan = layout.validate_layout_plan(room.layout_plan)
    return layout.numbered_seats(plan, room.numbering_scheme)


def room_capacity(room: ExamRoom) -> int:
    """Salon kapasitesi — plandaki aktif sıra koltuklarının toplamı."""
    return layout.validate_layout_plan(room.layout_plan).capacity


def preview_room_seats(
    layout_plan: object, numbering_scheme: str | None = None
) -> tuple[int, list[layout.Seat]]:
    """KAYDEDİLMEMİŞ planın kapasite + numara önizlemesi (salon editörü).

    Numaralandırma iş kuralı backend'de kalır (frontend'de business logic yok);
    editör her plan değişiminde bu fonksiyonun ucunu çağırır, hiçbir şey
    kaydedilmez. Geçersiz plan Türkçe ``ValidationError``.
    """
    plan = layout.validate_layout_plan(layout_plan)
    scheme = numbering_scheme or NumberingScheme.S_PATTERN
    return plan.capacity, layout.numbered_seats(plan, scheme)


def _plan_dimension(value: object, label: str, default: int, hi: int) -> int:
    """Sorgu dizesinden gelen ölçüyü tam sayıya çevirir (boş → varsayılan)."""
    if value is None or value == "":
        return default
    try:
        number = int(str(value))
    except (TypeError, ValueError):
        raise ValidationError(f"{label} tam sayı olmalı.") from None
    if not 1 <= number <= hi:
        raise ValidationError(f"{label} 1-{hi} aralığında olmalı.")
    return number


def default_room_plan(desk_rows: object = None, cols: object = None) -> tuple[dict[str, Any], int]:
    """Varsayılan salon şablonu + kapasitesi (yeni salon ve editör düğmesi).

    Şablonun TEK doğruluk kaynağı `layout.default_section_plan`'dır; frontend
    kendi kopyasını üretmez (`preview_room_seats` emsali — iş kuralı backend'de).
    Ölçü verilmezse 5 sıra × 4 sütun ikili = 40 koltuk; editör açık salonun
    kendi ızgara ölçüsünü göndererek şablonu o ölçüde uygular.
    """
    rows = _plan_dimension(desk_rows, "Sıra satırı", 5, layout.MAX_GRID_ROWS - 1)
    columns = _plan_dimension(cols, "Sıra sütunu", 4, layout.MAX_GRID_COLS)
    plan_raw = layout.default_section_plan(desk_rows=rows, cols=columns)
    return plan_raw, layout.validate_layout_plan(plan_raw).capacity


@transaction.atomic
def apply_default_plan_to_rooms(room_ids: list[int]) -> dict[str, list[str]]:
    """Seçili salonlara varsayılan şablonu TOPLUCA uygular (02.09.2026).

    Gerekçe: bu tarihten önce üretilmiş derslikler ESKİ şablondadır (kapı
    sol-ön, öğretmen masası SAĞ-ön) ve numaraları sağdan başlar; salon başına
    editörden düzeltmek onlarca tıklamadır.

    Şablon her salonun KENDİ ızgara ölçüsünde kurulur — satır sayısı şube
    mevcuduna göre büyümüş olabilir (`generate_section_rooms`) — böylece
    kapasite korunur; değişen yalnız ön cephe (masa sola gelir, kapı düşer) ve
    ona bağlı numaralandırma yönüdür. Planı okunamayan salon (boş/bozuk JSON)
    varsayılan 5×4 ölçüsüne düşer: şablona en çok ihtiyacı olan kayıt tek
    hatayla tüm toplu işi düşürmesin.

    YERLEŞİMİ YAPILMIŞ salon ATLANIR: `SeatAssignment` koltuğu (desk_row,
    desk_col, slot) + `seat_no` ile saklar ve koordinatı plandan yeniden
    türetir; numaralandırma yönü değişince basılmış evrakla salonun güncel
    planı çelişir. Aynı değişiklik editörden tek tek yapılabilir (bilinçli
    karar) — toplu iş körlemesine yapamaz.

    Dönüş {updated, unchanged, skipped_in_use}: TR sıralı salon adı listeleri
    (kullanıcıya gösterilir — DB sırası SQLite'ta BINARY'dir).
    """
    result: dict[str, list[str]] = {"updated": [], "unchanged": [], "skipped_in_use": []}
    if not room_ids:
        return result

    rooms = list(ExamRoom.objects.filter(pk__in=room_ids))
    # Varsayılan manager soft-silinmişi süzer: iptal edilmiş yerleşim engel değil.
    in_use = set(
        SeatAssignment.objects.filter(room_id__in=[room.pk for room in rooms])
        .values_list("room_id", flat=True)
        .distinct()
    )

    for room in rooms:
        if room.pk in in_use:
            result["skipped_in_use"].append(room.name)
            continue
        try:
            current = layout.validate_layout_plan(room.layout_plan)
            desk_rows, cols = max(1, current.rows - 1), current.cols  # satır 0 = ön cephe bandı
        except ValidationError:
            desk_rows, cols = 5, 4
        template = layout.default_section_plan(desk_rows=desk_rows, cols=cols)
        if room.layout_plan == template:
            result["unchanged"].append(room.name)
            continue
        update_exam_room(room, layout_plan=template)
        result["updated"].append(room.name)

    return {key: sorted(names, key=okul_normalize.tr_sort_key) for key, names in result.items()}


def section_room_name(class_level: int, class_section: str, labels: dict[int, str]) -> str:
    """Şube derslik salon adı: 'Hazırlık/A Dersliği' veya '9/A Dersliği'.

    Büyütme `tr_upper` iledir — çıplak ``.upper()`` Türkçe metinde 'i'yi 'I'
    yapar ve '10/i' şubesini var olmayan '10/I' dersliğine bağlardı (CLAUDE.md
    §2 Türkçe büyük harf tuzağı).
    """
    label = labels.get(class_level, str(class_level))
    return f"{label}/{okul_normalize.tr_upper(class_section.strip())} Dersliği"


def _level_labels() -> dict[int, str]:
    """Seviye → görüntü etiketi sözlüğü (okul açık servis arayüzünden)."""
    return {int(o["value"]): str(o["label"]) for o in okul_selectors.grade_levels()}


# --------------------------------------------------------------------------- #
# Salon kümeleri (seçim kolaylığı — ikili eğitimde salon listesi kalabalıklaşır)
# --------------------------------------------------------------------------- #


@transaction.atomic
def create_room_group(**fields: Any) -> ExamRoomGroup:
    group: ExamRoomGroup = ExamRoomGroup.objects.create(**fields)
    return group


@transaction.atomic
def update_room_group(group: ExamRoomGroup, **fields: Any) -> ExamRoomGroup:
    """Yalnız DEĞİŞEN alanları yazar; `updated_at` elle eklenir (auto_now tuzağı)."""
    changed = [name for name, value in fields.items() if getattr(group, name) != value]
    if changed:
        for name in changed:
            setattr(group, name, fields[name])
        group.save(update_fields=[*changed, "updated_at"])
    return group


@transaction.atomic
def delete_room_group(group: ExamRoomGroup) -> None:
    """Kümeyi soft-siler. Üye salonlar SET_NULL ile kümesiz kalır, SİLİNMEZ."""
    group.rooms.update(group=None)
    group.delete()  # soft delete (BaseModel)


@transaction.atomic
def assign_room_group(*, room_ids: list[int], group_id: int | None) -> int:
    """Verilen salonları kümeye alır (`group_id=None` → kümeden çıkarır).

    Toplu iştir: `generate_section_rooms` ikili eğitimde onlarca derslik üretir;
    bunları "Sabah"/"Öğle" kümelerine tek tek atamak asıl şikâyetin kaynağıdır.
    Dönüş etkilenen satır sayısı; bilinmeyen pk sessizce düşer.
    """
    if group_id is not None and not ExamRoomGroup.objects.filter(pk=group_id).exists():
        raise ValidationError("Derslik kümesi bulunamadı.")
    if not room_ids:
        return 0
    return int(ExamRoom.objects.filter(pk__in=room_ids).update(group_id=group_id))


def generate_section_rooms() -> dict[str, Any]:
    """Aktif yılın her şubesi için `linked_section`'lı ExamRoom üretir (idempotent).

    Varsayılan plan `layout.default_section_plan` (öğretmen masası sol-ön,
    kapısız, ikili sıralar 4 sütun). Öğrenci sayısı 40'ı aşarsa satır sayısı
    büyür (`max(5, ceil(n/8))`) — sabit 40 koltuk taşan şubede kapasite hatasını
    önler. Öğrencisiz şube DE salon alır (katalog tek doğruluk kaynağı).

    İdempotens iki katmanlı: (a) `linked_section`'a bağlı canlı salon varsa atla
    (yeniden adlandırılanı da yakalar); (b) ad çakışması → 'skipped'. `orphan_rooms`
    = soft-silinmiş şubeye bağlı canlı+aktif salonlar (kullanıcıya pasifleştirme
    önerisi). Dönüş: {created, skipped, orphan_rooms, sections_total}.
    """
    labels = _level_labels()
    created: list[str] = []
    skipped: list[str] = []
    # TÜRK ALFABESİ sırasında üretilir: salon listeleri yer yer oluşturma
    # sırasına (room_id) düşüyor ve DB sıralaması (SQLite BINARY) Türkçe harfli
    # şubeleri 'Z'den sonraya atıyordu — 10/İ dersliği panellerin sonunda kalırdı.
    sections = okul_selectors.class_sections_sorted()

    linked_section_ids = set(
        ExamRoom.objects.filter(linked_section__isnull=False).values_list(
            "linked_section_id", flat=True
        )
    )

    for section in sections:
        room_name = section_room_name(section.class_level, section.class_section, labels)
        if section.pk in linked_section_ids:
            # Bu şubeye bağlı salon zaten var (yeniden adlandırılmış olsa da) → atla+raporla.
            skipped.append(room_name)
            continue
        roster = list(
            okul_selectors.student_list(
                class_level=section.class_level,
                class_section=section.class_section,
                only_active=True,
            )
        )
        desk_rows = max(5, math.ceil(len(roster) / 8)) if roster else 5
        if ExamRoom.objects.filter(name=_normalize_room_name(room_name)).exists():
            skipped.append(room_name)
            continue
        create_exam_room(
            name=room_name,
            layout_plan=layout.default_section_plan(desk_rows=desk_rows),
            linked_section_id=section.pk,
        )
        created.append(room_name)

    # Ölü şubeye bağlı canlı+aktif salonlar (öneri listesi — otomatik pasifleme yok).
    orphan_rooms = list(
        ExamRoom.objects.filter(
            is_active=True,
            linked_section__isnull=False,
            linked_section__deleted_at__isnull=False,
        ).values_list("name", flat=True)
    )

    return {
        "created": created,
        "skipped": skipped,
        "orphan_rooms": orphan_rooms,
        "sections_total": len(sections),
    }


# ===========================================================================
# F3 — Oturum akışı (OYS T4-T6, T9, T11, Tur 245 kesiti)
# ===========================================================================


#: Kullanıcıya görünen "shared_booklet" eki. "Ortak kitapçık" DEĞİL: MEB
#: dilinde "ortak sınav/ortak yazılı" okul geneli aynı seviyede yapılan sınavdır;
#: idareci o anlamı okuyup her ortak sınavda kutuyu işaretledi (18.09.2026 TDE
#: 9/10 vakası). Bayrağın gerçek anlamı "dersin oturumdaki TÜM seviyeleri aynı
#: soru kitapçığını çözer" olduğundan ek bunu söyler.
SHARED_BOOKLET_SUFFIX = "tüm seviyeler aynı kitapçık"


def session_course_label(course_name: str, level: int | None, *, shared_booklet: bool) -> str:
    """Oturum dersi görünüm etiketi: "Matematik — 9. Sınıf" (+ aynı kitapçık eki)."""
    base = course_name if level is None else f"{course_name} — {ders_services.level_label(level)}"
    return f"{base} ({SHARED_BOOKLET_SUFFIX})" if shared_booklet else base


def conflict_group_labels(keys: set[str] | frozenset[str]) -> dict[str, str]:
    """Çakışma grubu anahtarlarını insan-okur etikete çözer (motor sözleşmesi §3).

    "12:9" → "Matematik — 9. Sınıf", "12:*" → "Matematik — Tüm seviyeler (aynı kitapçık)".
    R8 doğrulama raporu ve seating ucu aynı kaynaktan beslenir.
    """
    course_names = ders_selectors.course_names_by_ids({int(key.split(":")[0]) for key in keys})
    labels: dict[str, str] = {}
    for key in keys:
        cid_raw, level = key.split(":", 1)
        name = course_names.get(int(cid_raw), f"Ders {cid_raw}")
        labels[key] = (
            f"{name} — Tüm seviyeler (aynı kitapçık)"
            if level == "*"
            else f"{name} — {ders_services.level_label(int(level))}"
        )
    return labels


# ---------------------------------------------------------------------------
# Sınav oturumu — yalnız TASLAK düzenlenebilir
# ---------------------------------------------------------------------------
def _ensure_no_attendance(session: ExamSession, action: str) -> None:
    """Yoklaması alınmış oturumun yerleşimi değiştirilemez (A7, 18.09.2026).

    Yoklama sınavdan SONRA alınır; o andan itibaren yerleşim sınavın yapıldığı
    düzenin kaydıdır. Eskiden "onayı geri al → yeniden dağıt" yoklama kayıtlarını
    eski salon/koltuk snapshot'ıyla canlı bırakıyor, aynı öğrenci yeni yerleşimde
    "zaten işaretli" diye yeniden işaretlenemiyordu. Kayıtları sessizce silmek
    yerine işlem reddedilir: idareci gerçekten istiyorsa önce kayıtları kaldırır.
    """
    count = ExamAttendanceRecord.objects.filter(session=session).count()
    if count:
        raise ValidationError(
            f"Bu oturumda {count} yoklama kaydı var; yoklaması alınmış oturum {action}. "
            "Yerleşim sınavın yapıldığı düzenin kaydıdır — gerçekten değiştirmek "
            "gerekiyorsa önce Yoklama sekmesinden kayıtları kaldırın."
        )


def _ensure_draft(session: ExamSession) -> None:
    if not session.is_draft:
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; yalnız taslak düzenlenebilir."
        )


def _resolve_term(term_id: int) -> Any:
    """Dönemi okul köprüsünden çözer (OYS core.get_semester karşılığı)."""
    term = okul_selectors.get_school_term(term_id)
    if term is None:
        raise ValidationError("Dönem bulunamadı.")
    return term


def _default_stamp_name() -> str:
    """Beyan/onay damgalarının varsayılan adı — kurulumdaki müdür adı (B12).

    Tek kullanıcılı uygulamada login yok; basılı evrakın resmî değeri damga
    adına dayanır. Ad verilmezse kurum yapılandırmasındaki müdür adı basılır.
    """
    return SchoolConfig.load().principal_name


@transaction.atomic
def create_exam_session(
    *,
    name: str,
    exam_date: Any,
    start_time: Any,
    duration_minutes: int = 40,
    term_id: int,
    session_type: str = ExamSessionType.SCHOOL,
    layout_mode: str = LayoutMode.BUTTERFLY,
    proctors_enabled: bool = False,
    separation_mode: str | None = None,
    section_spread: str | None = None,
    proximity_mode: str | None = None,
) -> ExamSession:
    """Yeni TASLAK oturum oluşturur (Adım 1).

    `separation_mode`, `section_spread` ve `proximity_mode` verilmezse OKUL VARSAYILANI
    uygulanır (K2 kullanıcı kararı; şube dağılımı 25.10.2026'da, yakınlık önceliği
    06.11.2026'da aynı düzene katıldı): ihtiyacı olan okul ayarı bir kez yapar, her
    oturumda seçmez.
    """
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise ValidationError("Oturum adı boş olamaz.")
    if separation_mode is None or section_spread is None or proximity_mode is None:
        config = SchoolConfig.load()
        if separation_mode is None:
            separation_mode = config.default_separation_mode
        if section_spread is None:
            section_spread = config.default_section_spread
        if proximity_mode is None:
            proximity_mode = config.default_proximity_mode
    session: ExamSession = ExamSession.objects.create(
        name=cleaned,
        exam_date=exam_date,
        start_time=start_time,
        duration_minutes=duration_minutes,
        semester=_resolve_term(term_id),
        session_type=session_type,
        layout_mode=layout_mode,
        proctors_enabled=proctors_enabled,
        separation_mode=separation_mode,
        section_spread=section_spread,
        proximity_mode=proximity_mode,
    )
    return session


def update_exam_session(session: ExamSession, **fields: Any) -> ExamSession:
    """Taslak oturumun üst bilgilerini günceller (kısmi).

    Durum/onay alanları buradan DEĞİŞTİRİLEMEZ (durum makinesi servisleri).
    """
    _ensure_draft(session)
    allowed = {
        "name",
        "exam_date",
        "start_time",
        "duration_minutes",
        "session_type",
        "layout_mode",
        "proctors_enabled",
        "separation_mode",
        "section_spread",
        "proximity_mode",
    }
    unknown = set(fields) - allowed - {"term_id"}
    if unknown:
        raise ValidationError(f"Bu alanlar güncellenemez: {', '.join(sorted(unknown))}.")
    if "name" in fields:
        cleaned = " ".join((fields["name"] or "").split())
        if not cleaned:
            raise ValidationError("Oturum adı boş olamaz.")
        fields["name"] = cleaned
    if "term_id" in fields:
        term = _resolve_term(fields.pop("term_id"))
        # Mazeret sınavı girilmeyen sınavın döneminde yapılır (OKY md. 48/1 "dönemi
        # aşamaz"); formun değişmeden geri gönderdiği aynı dönem serbesttir.
        if session.is_makeup and term.pk != session.semester_id:
            raise ValidationError(
                "Mazeret sınavının dönemi değiştirilemez; mazeret sınavı girilmeyen sınavın "
                "döneminde yapılır."
            )
        session.semester = term
    for key, value in fields.items():
        setattr(session, key, value)
    session.save()
    return session


@transaction.atomic
def remove_exam_session(session: ExamSession) -> None:
    """Taslak oturumu kaldırır (soft-delete) — bağlı tanım satırlarıyla birlikte.

    Ders/salon satırlarının yanında OTURUM KAPSAMLI yerleştirme kuralları ve
    gözetmenlik muafiyetleri de kapatılır (A13): eskiden canlı kalıyor, kural ve
    muafiyet listeleri silinmiş oturumun kimliğini gösteriyordu. Kalıcı
    (PERMANENT) kayıtlara dokunulmaz. İşlem atomiktir — yarıda kesilirse satırların
    bir kısmı silinmiş kalmaz.
    """
    _ensure_draft(session)
    now = timezone.now()
    ExamSessionCourse.objects.filter(session=session).update(deleted_at=now)
    ExamSessionRoom.objects.filter(session=session).update(deleted_at=now)
    PlacementRule.objects.filter(session=session).update(deleted_at=now)
    ProctorExemption.objects.filter(session=session).update(deleted_at=now)
    # Bireysel soru dosyaları KATI silinir (satır + dosya): özel nitelikli veriye
    # işaret eden kayıt silinmiş oturumun altında artık bırakmaz.
    services_individual.purge_session(session)
    session.delete()


def confirm_transfer_check(session: ExamSession, *, confirmed_by_name: str = "") -> ExamSession:
    """Adım 0 beyanı: 'nakil gelen/giden güncellemeleri yapıldı' — kim/ne zaman.

    B10: veri sorgusu yok, kullanıcı beyanı esastır (YUSY md. 5/1-v). Ad
    verilmezse kurulumdaki müdür adı damgalanır.
    """
    _ensure_draft(session)
    session.transfer_check_confirmed_by_name = (
        " ".join((confirmed_by_name or "").split()) or _default_stamp_name()
    )
    session.transfer_check_confirmed_at = timezone.now()
    session.save(
        update_fields=[
            "transfer_check_confirmed_by_name",
            "transfer_check_confirmed_at",
            "updated_at",
        ]
    )
    return session


def term_options() -> list[dict[str, Any]]:
    """Sihirbaz Adım 1 dönem seçici: aktif ders yılının dönemleri (okul köprüsü).

    PII içermez (id + etiket). Aktif yıl tanımlı değilse boş liste.
    """
    year = okul_selectors.active_school_year()
    if year is None:
        return []
    return [
        {"id": term.pk, "label": str(term)}
        for term in okul_selectors.school_terms(school_year_id=year.pk)
    ]


def pre_check_summary() -> dict[str, Any]:
    """Adım 0 verisi: seviye bazlı aktif öğrenci sayıları + son öğrenci aktarımı.

    OYS'deki e-Okul nakil hareket sorgusu KS'de YOK (B10 — çevrimdışı, beyan
    esaslı); onun yerine listenin tazeliği gösterilir. PII içermez.
    """
    last_import = okul_selectors.last_student_import()
    return {
        "active_students_by_level": okul_selectors.active_student_counts_by_level(),
        "last_student_import": (
            {
                "file_name": last_import.file_name,
                "finished_at": (
                    last_import.finished_at.isoformat() if last_import.finished_at else None
                ),
            }
            if last_import is not None
            else None
        ),
    }


# --- Oturum dersleri -------------------------------------------------------
def _validate_participant_refs(
    *,
    participant_type: str,
    level: int | None,
    section_ids: list[int],
) -> tuple[int, list[int]]:
    """Katılımcı referanslarını doğrular; satırın TEK seviyesini döndürür (Tur 241).

    LEVEL tipinde seviye açıkça verilir; SECTIONS tipinde seçilen şubelerin
    class_level'ından türetilir — karışık seviye reddedilir (bir oturum dersi
    tek seviyeye bağlıdır). GROUPS tipi alınmadı (TB7).
    """
    if participant_type == ParticipantType.LEVEL:
        if level is None:
            raise ValidationError("Katılımcılar sınıf düzeyinin tamamıysa sınıf düzeyini seçin.")
        return ders_services.normalize_levels([level])[0], []
    if participant_type == ParticipantType.SECTIONS:
        if not section_ids:
            raise ValidationError("Şube bazlı atamada en az bir şube seçin.")
        seen_levels: set[int] = set()
        for sid in section_ids:
            # JSON alanı tip denetimsizdir: `["abc"]` ham `int()` ile 500 veriyordu (A14).
            if isinstance(sid, bool) or not isinstance(sid, int):
                raise ValidationError("Şube seçimi geçersiz; şubeleri listeden seçin.")
            section = okul_selectors.get_class_section(sid)
            if section is None:
                raise ValidationError("Seçilen şubelerden biri bulunamadı (silinmiş olabilir).")
            seen_levels.add(int(section.class_level))
        if len(seen_levels) > 1:
            raise ValidationError(
                "Bir oturum dersi tek seviyeye bağlıdır; seçilen şubeler farklı "
                "seviyelerde. Her seviye için ayrı satır ekleyin."
            )
        return seen_levels.pop(), list(dict.fromkeys(section_ids))
    if participant_type == ParticipantType.MAKEUP:
        raise ValidationError(MAKEUP_ROW_MANUAL_MESSAGE)
    raise ValidationError(f"Geçersiz katılımcı tipi: {participant_type!r}.")


#: Mazeret satırı yalnız `services_makeup.create_makeup_session`dan doğar (19.09.2026).
MAKEUP_ROW_MANUAL_MESSAGE = (
    "Mazeretli öğrenci satırı elle eklenmez ya da değiştirilmez; mazeret sınavını "
    "Mazeret Takibi ekranından oluşturun."
)


def _sync_shared_booklet(
    session: ExamSession, course: Any, shared_booklet: bool, *, exclude_pk: int | None = None
) -> None:
    """Bayrağı dersin oturumdaki TÜM kardeş satırlarına yazar (K7 senkronu).

    `shared_booklet` satırın değil, dersin oturum içindeki niteliğidir ("bu
    dersin seviyeleri aynı kitapçığı mı çözüyor"); kardeşler daima aynı değeri
    taşır. 18.09.2026'ya kadar uyuşmazlık REDDEDİLİYORDU: idareci ilk satırda
    yanlışlıkla işaretlediği bayrağı ikinci satırda da işaretlemek zorunda
    kalıyor, sonra soru dosyası yükleyemiyordu (TDE 9/10 vakası). Artık açıkça
    verilen değer kazanır ve kardeşlere yayılır; verilmeyen değer kardeşten
    miras alınır (`add_session_course`).
    """
    siblings = ExamSessionCourse.objects.filter(session=session, course=course)
    if exclude_pk is not None:
        siblings = siblings.exclude(pk=exclude_pk)
    siblings.exclude(shared_booklet=shared_booklet).update(
        shared_booklet=shared_booklet, updated_at=timezone.now()
    )


def _inherited_shared_booklet(session: ExamSession, course: Any) -> bool:
    """Kardeş satır varsa onun bayrağı, yoksa False (tek seviyeli dersin eki yok)."""
    sibling = (
        ExamSessionCourse.objects.filter(session=session, course=course).order_by("id").first()
    )
    return bool(sibling.shared_booklet) if sibling is not None else False


@transaction.atomic
def add_session_course(
    session: ExamSession,
    *,
    course_id: int,
    participant_type: str,
    level: int | None = None,
    section_ids: list[int] | None = None,
    duration_minutes: int | None = None,
    shared_booklet: bool | None = None,
) -> ExamSessionCourse:
    """Taslak oturuma TEK seviyeli ders + katılımcı tanımı ekler (Tur 241).

    `shared_booklet` None ise kardeş satırdan miras alınır (yoksa False);
    açıkça verilirse dersin tüm kardeş satırlarına yayılır (`_sync_shared_booklet`).
    Mazeret sınavı oturumuna ders ELLE eklenmez — dersleri ve öğrencileri Mazeret
    Takibi ekranı getirir (plan kopyalama da bu kapıdan geçer).
    """
    _ensure_draft(session)
    if session.is_makeup:
        raise ValidationError(MAKEUP_ROW_MANUAL_MESSAGE)
    course = ders_selectors.get_course(course_id, active_only=True)
    if course is None:
        raise ValidationError("Ders havuzunda bulunamadı (veya pasif).")
    lv, sec = _validate_participant_refs(
        participant_type=participant_type,
        level=level,
        section_ids=section_ids or [],
    )
    if lv not in course.levels:
        raise ValidationError(
            f"'{course.name}' dersi {ders_services.level_label(lv)} düzeyinde "
            "okutulmuyor (Ders Havuzu tanımı)."
        )
    if ExamSessionCourse.objects.filter(session=session, course=course, level=lv).exists():
        raise ValidationError(
            f"'{session_course_label(course.name, lv, shared_booklet=False)}' "
            "bu oturuma zaten ekli."
        )
    if shared_booklet is None:
        shared = _inherited_shared_booklet(session, course)
    else:
        shared = bool(shared_booklet)
        _sync_shared_booklet(session, course, shared)
    row: ExamSessionCourse = ExamSessionCourse.objects.create(
        session=session,
        course=course,
        participant_type=participant_type,
        level=lv,
        section_ids=sec,
        duration_minutes=duration_minutes,
        shared_booklet=shared,
    )
    return row


@transaction.atomic
def update_session_course(sc: ExamSessionCourse, **fields: Any) -> ExamSessionCourse:
    """Oturum dersinin seviye/katılımcı tanımını günceller (taslakta).

    Mazeret satırında kapsam bağlı yoklama kayıtlarıdır ve değişmez; yalnız
    dersin oturum içi nitelikleri (süre, "aynı kitapçık" bayrağı) açıktır.
    """
    _ensure_draft(sc.session)
    if sc.participant_type == ParticipantType.MAKEUP:
        if set(fields) - {"duration_minutes", "shared_booklet"}:
            raise ValidationError(MAKEUP_ROW_MANUAL_MESSAGE)
        if "shared_booklet" in fields:
            sc.shared_booklet = bool(fields["shared_booklet"])
            _sync_shared_booklet(sc.session, sc.course, sc.shared_booklet, exclude_pk=sc.pk)
        if "duration_minutes" in fields:
            sc.duration_minutes = fields["duration_minutes"]
        sc.save(update_fields=["duration_minutes", "shared_booklet", "updated_at"])
        return sc
    participant_type = fields.get("participant_type", sc.participant_type)
    lv, sec = _validate_participant_refs(
        participant_type=participant_type,
        level=fields.get("level", sc.level),
        section_ids=fields.get("section_ids", sc.section_ids) or [],
    )
    if lv not in sc.course.levels:
        raise ValidationError(
            f"'{sc.course.name}' dersi {ders_services.level_label(lv)} düzeyinde "
            "okutulmuyor (Ders Havuzu tanımı)."
        )
    duplicate = ExamSessionCourse.objects.filter(
        session=sc.session, course=sc.course, level=lv
    ).exclude(pk=sc.pk)
    if duplicate.exists():
        raise ValidationError(
            f"'{session_course_label(sc.course.name, lv, shared_booklet=False)}' "
            "bu oturuma zaten ekli."
        )
    shared = bool(fields.get("shared_booklet", sc.shared_booklet))
    if "shared_booklet" in fields:
        # Bayrak dersin niteliğidir: tek satırdan değiştirilse de kardeşlere yayılır.
        _sync_shared_booklet(sc.session, sc.course, shared, exclude_pk=sc.pk)
    sc.participant_type = participant_type
    sc.level = lv
    sc.section_ids = sec
    if "duration_minutes" in fields:
        sc.duration_minutes = fields["duration_minutes"]
    sc.shared_booklet = shared
    sc.save()
    return sc


def remove_session_course(sc: ExamSessionCourse) -> None:
    """Dersi taslak oturumdan çıkarır (soft-delete — tarihsel iz)."""
    _ensure_draft(sc.session)
    sc.delete()


# --- Oturum salonları ------------------------------------------------------
@transaction.atomic
def set_session_rooms(
    session: ExamSession,
    room_entries: list[dict[str, Any]],
) -> list[ExamSessionRoom]:
    """Oturumun salon listesini verilen kümeye eşitler (replace semantiği).

    `room_entries`: [{"room_id": 3, "capacity_override": 24?}, ...] — sıra,
    liste sırasından gelir. Pasif/yinelenen salon reddedilir; çıkarılanlar
    soft-delete edilir.
    """
    _ensure_draft(session)
    seen: set[int] = set()
    resolved: list[tuple[ExamRoom, int | None]] = []
    for entry in room_entries:
        room_id = entry.get("room_id")
        if not isinstance(room_id, int):
            raise ValidationError("Her satırda sayısal room_id zorunludur.")
        room = ExamRoom.objects.filter(pk=room_id, is_active=True).first()
        if room_id in seen:
            ad = f"'{room.name}' salonu" if room is not None else "Bir salon"
            raise ValidationError(f"{ad} listede iki kez geçiyor.")
        seen.add(room_id)
        if room is None:
            raise ValidationError(
                "Seçilen salonlardan biri bulunamadı ya da pasif; salon listesini yenileyin."
            )
        resolved.append((room, entry.get("capacity_override")))

    ExamSessionRoom.objects.filter(session=session).exclude(
        room_id__in=[room.pk for room, _ in resolved]
    ).update(deleted_at=timezone.now())

    rows: list[ExamSessionRoom] = []
    for order, (room, cap) in enumerate(resolved):
        # Soft-silinmiş satırı diriltme deseni: all_objects + deleted_at=None anahtarı.
        row, _created = ExamSessionRoom.all_objects.update_or_create(
            session=session,
            room=room,
            deleted_at=None,
            defaults={"order": order, "capacity_override": cap},
        )
        rows.append(row)
    return rows


@transaction.atomic
def copy_session_plan(
    target: ExamSession,
    *,
    source_id: int,
    courses: bool = True,
    rooms: bool = True,
) -> dict[str, Any]:
    """Başka bir oturumun ders+şube ve salon planını TASLAK hedefe kopyalar.

    Kullanıcı isteği (31.08.2026): "katılacak sınıf ve kullanılacak derslik
    bilgilerini kopyalayarak üzerinde değişiklik de yapılabilerek tanımlama".
    Kopya sihirbazın ÜSTÜNE gelir; hedef var olan taslaktır, yeni oturum
    ÜRETİLMEZ (oturum yaratma diyaloğu ad/tarih/dönemi zaten alıyor — ikinci
    bir yaratma yolu iki doğruluk kaynağı olurdu).

    "Katılacak sınıf" verisi fiziksel olarak `ExamSessionCourse` içindedir
    (`participant_type` + `level` + `section_ids`); `section_ids` yazan başka
    tablo yoktur. Bu yüzden şubeleri derslerden AYIRARAK kopyalamak teknik
    olarak mümkün değildir — `courses=True` şubeleri de getirir.

    KOPYALANMAYANLAR (bilinçli): durum, seed/`distribution_params`, yerleşim,
    yoklama, gözetmen görevlendirmesi, onay ve nakil beyanı damgaları, tarih ve
    saat. Bunlar oturuma özgüdür; taşınmaları arşiv evrakını yanlışlardı.

    Şube eşlemesi YILLAR ARASI yeniden çözülür: kaynak şube hedef oturumun
    ders yılında (seviye, şube harfi) ile aranır; bulunamazsa o şube atlanır ve
    uyarıya düşer (eski yılın şube pk'sini taşımak sessiz yanlış üretirdi).

    İdempotent: var olan ders/salon `skipped`'a düşer, çakışma patlatmaz.
    """
    _ensure_draft(target)
    source = ExamSession.objects.filter(pk=source_id).first()
    if source is None:
        raise ValidationError("Kaynak oturum bulunamadı.")
    if source.pk == target.pk:
        raise ValidationError("Oturum kendinden kopyalanamaz.")
    if not courses and not rooms:
        raise ValidationError("Kopyalanacak en az bir bölüm seçin.")

    report: dict[str, Any] = {
        "courses_created": [],
        "courses_skipped": [],
        "rooms_created": [],
        "rooms_skipped": [],
        "warnings": [],
    }

    if courses:
        target_year_id = target.semester.school_year_id
        for sc in ExamSessionCourse.objects.filter(session=source).select_related("course"):
            etiket = session_course_label(sc.course.name, sc.level, shared_booklet=False)
            section_ids = list(sc.section_ids or [])
            if sc.participant_type == ParticipantType.SECTIONS:
                section_ids, eksik = _remap_sections(section_ids, school_year_id=target_year_id)
                for etiket_eksik in eksik:
                    report["warnings"].append(
                        f"{etiket}: '{etiket_eksik}' şubesi hedef ders yılında yok, atlandı."
                    )
                if not section_ids:
                    report["courses_skipped"].append(f"{etiket} (hedef yılda eşleşen şube kalmadı)")
                    continue
            try:
                add_session_course(
                    target,
                    course_id=sc.course_id,
                    participant_type=sc.participant_type,
                    level=sc.level,
                    section_ids=section_ids,
                    duration_minutes=sc.duration_minutes,
                    shared_booklet=sc.shared_booklet,
                )
            except ValidationError as exc:
                report["courses_skipped"].append(f"{etiket} ({_first_message(exc)})")
            else:
                report["courses_created"].append(etiket)

    if rooms:
        mevcut = set(
            ExamSessionRoom.objects.filter(session=target).values_list("room_id", flat=True)
        )
        entries: list[dict[str, Any]] = [
            {"room_id": r.room_id, "capacity_override": r.capacity_override}
            for r in ExamSessionRoom.objects.filter(session=target).order_by("order")
        ]
        for sr in (
            ExamSessionRoom.objects.filter(session=source).select_related("room").order_by("order")
        ):
            if sr.room_id in mevcut:
                report["rooms_skipped"].append(f"{sr.room.name} (zaten ekli)")
                continue
            if not sr.room.is_active:
                report["rooms_skipped"].append(f"{sr.room.name} (pasif salon)")
                continue
            entries.append({"room_id": sr.room_id, "capacity_override": sr.capacity_override})
            report["rooms_created"].append(sr.room.name)
        if report["rooms_created"]:
            set_session_rooms(target, entries)

    return report


def _remap_sections(section_ids: list[int], *, school_year_id: int) -> tuple[list[int], list[str]]:
    """Kaynak şube pk'lerini hedef ders yılının şubelerine çevirir.

    Eşleşme (seviye, şube harfi) üzerindendir; şube harfi katlanmaz — '10/I' ile
    '10/İ' AYRI şubelerdir (okul/normalize sözleşmesi). Dönüş: (çözülen pk'ler,
    eşleşmeyen şube etiketleri).
    """
    resolved: list[int] = []
    missing: list[str] = []
    for sid in section_ids:
        source_section = okul_selectors.get_class_section(int(sid))
        if source_section is None:
            missing.append("silinmiş bir şube")
            continue
        if source_section.school_year_id == school_year_id:
            resolved.append(source_section.pk)
            continue
        eslesen = ClassSection.objects.filter(
            school_year_id=school_year_id,
            class_level=source_section.class_level,
            class_section=source_section.class_section,
        ).first()
        if eslesen is None:
            missing.append(source_section.class_label)
        else:
            resolved.append(eslesen.pk)
    return list(dict.fromkeys(resolved)), missing


def _first_message(exc: ValidationError) -> str:
    """ValidationError'dan tek satırlık Türkçe mesaj (rapor satırı için)."""
    messages = list(exc.messages)
    return messages[0] if messages else "doğrulama hatası"


# ---------------------------------------------------------------------------
# Dağıtım — kelebek motoru + klasik düzen + bağımsız doğrulama
# ---------------------------------------------------------------------------
def _room_seats_for(
    room: ExamRoom, *, cap: int | None = None, blocked: set[tuple[int, int, int]] | None = None
) -> engine.RoomSeats:
    """Salonun rota-sıralı koltukları + ODAK noktası.

    Kapasite sınırı rota BAŞINDAN uygulanır (`seats[:cap]` kuyruğu keser —
    semantik korunur). `blocked` "tek başına" oturan öğrencinin kardeş
    koltuklarıdır: motora hiç verilmez, böylece kota matematiği kendiliğinden
    doğrulanır ve sahte SeatAssignment yazılmaz.

    `focus` planın referans hücresidir (öğretmen masası → tahta → (0,0)).
    `layout.reference_cell` (satır, sütun) döner; motorun ekseni (x=sütun,
    y=satır) olduğu için ÇEVRİLİR.
    """
    seats = room_seats(room)
    if blocked:
        seats = [s for s in seats if (s.desk_row, s.desk_col, s.slot) not in blocked]
    if cap is not None:
        seats = seats[:cap]
    ref_row, ref_col = layout.reference_cell(layout.validate_layout_plan(room.layout_plan))
    return engine.RoomSeats(
        room_id=room.pk,
        seats=tuple(seats),
        focus=(float(ref_col), float(ref_row)),
        label=room.name,
    )


def _session_room_seats(session: ExamSession) -> list[engine.RoomSeats]:
    rows = (
        ExamSessionRoom.objects.filter(session=session)
        .select_related("room")
        .order_by("order", "id")
    )
    return [_room_seats_for(row.room, cap=row.capacity_override) for row in rows]


def _preview_room_seats(
    session: ExamSession, room_ids: Iterable[int] | None
) -> list[engine.RoomSeats]:
    """Sihirbaz göstergelerinin salonları: seçim verilmezse oturumun kayıtlı salonları."""
    if room_ids is None:
        return _session_room_seats(session)
    secili = sorted({int(rid) for rid in room_ids})
    # Sıra DB sırası olabilir; histogram sıradan bağımsızdır.
    return [_room_seats_for(room) for room in ExamRoom.objects.filter(pk__in=secili)]


def butterfly_fit_message(fit: engine.ButterflyFit) -> str:
    """Sıra açığının idareci dilindeki karşılığı; açık yoksa boş dizge.

    Kimlik/ad taşımaz, yalnız SAYI söyler (CLAUDE.md §2 — uyarı metninde öğrenci
    adı ve iç kimlik geçmez).
    """
    if fit.fits:
        return ""
    return (
        f"Seçili salonlarda {fit.desks} sıra var; en kalabalık sınav {fit.largest_group} "
        f"öğrenci. Kelebek düzeninde bir sıraya aynı sınavdan iki öğrenci oturamaz — "
        f"{fit.deficit} öğrenci aynı sınavla yan yana oturmak zorunda kalır. Salon ekleyin "
        "ya da bu saate yakın mevcutlu başka bir sınav koyun."
    )


def session_butterfly_fit(
    session: ExamSession, *, room_ids: Iterable[int] | None = None
) -> engine.ButterflyFit:
    """Oturumun kelebek SIRA bütçesi (sihirbaz 3. adım göstergesi + dağıtım öncesi).

    Salon yeterliliği koltukla ölçülemez: bir sıraya aynı sınavdan iki öğrenci
    oturamaz, yani her sıra her sınavdan en çok BİR öğrenci alır. İkili sıralı
    bir derslikte 30 koltuk, tek bir sınavın 15 öğrencisini taşır.

    `room_ids` verilmezse oturumun KAYITLI salonları (kapasite sınırı uygulanmış)
    kullanılır; sihirbaz henüz kaydetmediği seçimi göndererek canlı önizleme alır.
    Kural motoru TEK: hesap `engine.butterfly_fit`tedir, burada yalnız girdi
    toplanır (ön yüzde iş kuralı kopyası tutulmaz).
    """
    resolution = participants.resolve_session(session)
    gruplar: dict[str, int] = {}
    for katilimci in resolution.participants:
        gruplar[katilimci.conflict_group] = gruplar.get(katilimci.conflict_group, 0) + 1
    rooms = _preview_room_seats(session, room_ids)
    return engine.butterfly_fit(gruplar.values(), engine.desk_sizes(rooms))


def session_separation_gap(session: ExamSession, *, room_ids: Iterable[int] | None = None) -> int:
    """ "Aynı sıraya oturtma" kuralı için seçili salonlarda EKSİK sıra sayısı (sihirbaz).

    Dağıtım ÖNCESİ uyarıdır: bütün sıraları ikili, tam dolu ve jokersiz salonda kız ve erkek
    sayısı tekse bir sıra karışık kalır, motor bunu çözemez ve ihlal kabulle de geçilmez.
    Tekli sıra varsa bölüşümü `separation_desk_gap` arar. Yalnız kip "aynı sıra" iken
    hesaplanır; bilinmeyen cinsiyetli öğrenci joker olduğu için sayıma girmez. Sonuç
    yalnız eksik SIRA sayısıdır: kız/erkek sayıları bu fonksiyondan çıkmaz, hiçbir kayda
    (`distribution_params`, evrak) yazılmaz (`test_ayrisma.py` kuralı).

    Yerleştirme kuralları hesaba girer: sabit öğrencinin sırası kendi anahtarına kilitlidir,
    motorun gördüğü sıra bütçesi budur. Kural bozuksa (hedef salon pasif gibi) burada
    ret üretilmez, onu dağıtım söyler: önizleme sabit öğrencisiz hesaba düşer.
    """
    if effective_separation_mode(session) != SeparationMode.DESK:
        return 0
    havuz, _joker = _with_separation_keys(participants.resolve_session(session).participants)
    salonlar = sorted(_preview_room_seats(session, room_ids), key=lambda room: room.room_id)
    try:
        sabitler, salonlar, _uyarilar = _resolve_rule_pins(session, havuz, salonlar)
    except ValidationError:
        sabitler = []
    sabit_kimlikler = {pl.participant.student_id for pl in sabitler}
    sayilar: dict[str, int] = {}
    for katilimci in havuz:
        if katilimci.separation_key and katilimci.student_id not in sabit_kimlikler:
            sayilar[katilimci.separation_key] = sayilar.get(katilimci.separation_key, 0) + 1
    koltuklar = engine.occupants_by_room(sabitler)
    olculer = engine.desk_sizes(salonlar, koltuklar)
    kilitler = engine.separation_locks(salonlar, koltuklar)
    anahtarlar = sorted(set(sayilar) | set(kilitler))
    if len(anahtarlar) != 2:
        return engine.separation_desk_gap(sayilar.values(), olculer)
    return engine.separation_desk_gap(
        [sayilar.get(anahtar, 0) for anahtar in anahtarlar],
        olculer,
        (kilitler.get(anahtarlar[0], {}), kilitler.get(anahtarlar[1], {})),
    )


def separation_gap_message(extra_desks: int) -> str:
    """Eksik sıranın idareci dilindeki karşılığı; eksik yoksa boş dizge (yalnız SAYI söyler)."""
    if extra_desks <= 0:
        return ""
    return (
        "Kız/erkek ayrışması (“Aynı sıraya oturtma”) seçili salonlarda tam sağlanamaz: kuralın "
        f"tutması için en az {extra_desks} sıra daha gerekir, yani boş koltuk kalacak biçimde "
        "salon eklenmelidir. Bu kural ihlali kabulle de onaylanamaz."
    )


def _room_names(room_ids: Iterable[int]) -> dict[int, str]:
    """Salon kimliği → adı (silinmiş salon dahil — ihlal metni adla konuşur)."""
    return dict(ExamRoom.all_objects.filter(pk__in=set(room_ids)).values_list("pk", "name"))


def _placed_from(placements: list[engine.Placement]) -> list[validator.PlacedStudent]:
    """Motor çıktısını bağımsız doğrulayıcı girdisine çevirir.

    Etiketler (salon adı, sıra konumu, ders adı, okul no) yalnız İHLAL METNİ
    içindir — denetim kimlik ve koordinattan yapılır (`validator.PlacedStudent`).
    """
    room_names = _room_names(pl.room_id for pl in placements)
    group_labels = conflict_group_labels({pl.participant.conflict_group for pl in placements})
    return [
        validator.PlacedStudent(
            student_id=pl.participant.student_id,
            conflict_group=pl.participant.conflict_group,
            room_id=pl.room_id,
            desk_row=pl.seat.desk_row,
            desk_col=pl.seat.desk_col,
            slot=pl.seat.slot,
            x=pl.seat.x,
            y=pl.seat.y,
            # K1: aynı-şube komşuluk metriği şube etiketiyle ölçülür.
            section_label=f"{pl.participant.class_level}/{pl.participant.class_section}",
            room_label=room_names.get(pl.room_id, ""),
            desk_label=layout.desk_position_label(pl.seat.desk_row, pl.seat.desk_col),
            group_label=group_labels.get(pl.participant.conflict_group, ""),
            student_number=pl.participant.student_number,
            separation_key=pl.participant.separation_key,
        )
        for pl in placements
    ]


#: Ayrışma anahtarının karşılığı — YALNIZ "Ayrı salonlar" kapasite reddinde kullanılır:
#: o metin ekranda kalır, kalıcı değildir ve kişi değil SAYI söyler. Evrağa giden
#: hiçbir metne (ihlal satırı, kayıtlı uyarı) bu sözcükler yazılmaz.
SEPARATION_CAPACITY_WORDS = {"K": "kız", "E": "erkek"}

#: Cinsiyeti bilinmeyen öğrenci uyarısının sonu. Uyarı dağıtım sonucunda görünür ve
#: kayıtta kalır, R8'e BASILMAZ (R8'e kuraldan yalnız adı girer): rapor bu sonla ayıklar.
#: Kalıcı görünürlüğü `distribution_params["separation_unknown"]` sayısı sağlar —
#: Yerleşim sekmesi onu okur (arayüz kayıtlı uyarı listesini okumaz).
UNKNOWN_GENDER_WARNING_TAIL = "kuralı onlara uygulanmadı. e-Okul sınıf listesini yeniden aktarın."


def effective_separation_mode(session: ExamSession) -> str:
    """Oturumda GERÇEKTEN uygulanacak ayrışma kipi.

    Klasik düzende (kendi dersliğinde) kural UYGULANMAZ — K6 kullanıcı kararı:
    öğrenciler kendi şubelerinde okul no sırasıyla oturur. Ayar açık kalsa bile
    etkin kip NONE'dır; arayüz bunu ayrıca söyler.
    """
    if session.layout_mode != LayoutMode.BUTTERFLY:
        return SeparationMode.NONE
    return session.separation_mode or SeparationMode.NONE


def effective_section_spread(session: ExamSession) -> str:
    """Oturumda GERÇEKTEN uygulanacak şube dağılımı (25.10.2026).

    Yalnız kelebek düzeninde anlamlıdır: klasik düzende şube zaten kendi
    dersliğindedir, etkin değer "bir arada"dır (ayrışma kuralının K6 deseni).
    """
    if session.layout_mode != LayoutMode.BUTTERFLY:
        return SectionSpreadMode.TOGETHER
    return session.section_spread or SectionSpreadMode.TOGETHER


def effective_proximity_mode(session: ExamSession, *, strict: bool) -> str:
    """Bu dağıtımda GERÇEKTEN uygulanacak yakınlık önceliği (06.11.2026).

    Klasik düzende arama yoktur; katı dağıtımda bütün komşu sıralar zaten yasaktır,
    ağırlığı daraltmanın anlamı kalmaz (kullanıcı kararı). `strict` dağıtım anında
    seçildiği için oturum alanından okunmaz, buraya verilir.
    """
    if session.layout_mode != LayoutMode.BUTTERFLY or strict:
        return ProximityMode.STANDARD
    return session.proximity_mode or ProximityMode.STANDARD


def _with_separation_keys(
    pool: list[participants.Participant],
) -> tuple[list[participants.Participant], int]:
    """Katılımcılara ayrışma anahtarını yazar; (yeni havuz, joker sayısı) döner.

    Anahtarı SERVİS üretir (motor cinsiyet bilmez — tasarım §"Ayrışma
    anahtarı"). Cinsiyeti bilinmeyen öğrenci JOKER olur: kurala girmez,
    dağıtımı durdurmaz (K4 kullanıcı kararı), yalnız sayısı uyarıya yazılır.
    """
    cinsiyetler = okul_selectors.student_genders([p.student_id for p in pool])
    yeni = [replace(p, separation_key=cinsiyetler.get(p.student_id, "")) for p in pool]
    return yeni, sum(1 for p in yeni if not p.separation_key)


def _allocate_rooms_by_separation(
    pool: list[participants.Participant],
    rooms: list[engine.RoomSeats],
    preplaced: list[engine.Placement],
) -> dict[str, list[engine.RoomSeats]]:
    """AYRI SALON kipi: salonları ayrışma anahtarlarına bölüştürür (deterministik).

    Bölüşüm sırası: (1) kuralla sabitlenmiş öğrencinin bulunduğu salon o
    öğrencinin anahtarına AYRILIR (pin kazanır — K5; salonda iki anahtar birden
    pinliyse salon serbest kalır ve ihlali doğrulayıcı yazar), (2) kalan
    salonlar, açığı en büyük bölüme sırayla verilir (eşitlikte anahtar sırası).
    Rastgelelik yok: aynı girdi → aynı bölüşüm.

    Kapasite yetmezse Türkçe `ValidationError` — hangi bölüme kaç koltuk
    gerektiğini SAYIYLA söyler (kimlik yok).
    """
    ihtiyac: dict[str, int] = {}
    for p in pool:
        if p.separation_key:
            ihtiyac[p.separation_key] = ihtiyac.get(p.separation_key, 0) + 1
    if len(ihtiyac) < 2:
        # Tek anahtar (ya da hiç): bölüşecek bir şey yok, salonların tamamı ona kalır.
        anahtar = next(iter(ihtiyac), "")
        return {anahtar: list(rooms)} if anahtar else {}

    zorunlu: dict[int, str] = {}
    pinli_anahtarlar: dict[int, set[str]] = {}
    for pl in preplaced:
        if pl.participant.separation_key:
            pinli_anahtarlar.setdefault(pl.room_id, set()).add(pl.participant.separation_key)
    for room_id, anahtarlar in pinli_anahtarlar.items():
        if len(anahtarlar) == 1:
            zorunlu[room_id] = next(iter(anahtarlar))

    bolumler: dict[str, list[engine.RoomSeats]] = {k: [] for k in sorted(ihtiyac)}
    kalan = dict(ihtiyac)
    serbest: list[engine.RoomSeats] = []
    for room in rooms:
        pinli_anahtar = zorunlu.get(room.room_id)
        if pinli_anahtar is not None and pinli_anahtar in bolumler:
            bolumler[pinli_anahtar].append(room)
            kalan[pinli_anahtar] -= len(room.seats)
        else:
            serbest.append(room)

    for room in serbest:
        # Açığı en büyük bölüm alır; eşitlikte anahtar sırası (deterministik).
        hedef = max(sorted(bolumler), key=lambda k: kalan[k])
        bolumler[hedef].append(room)
        kalan[hedef] -= len(room.seats)

    yetmeyen = {k: v for k, v in kalan.items() if v > 0}
    if yetmeyen:
        eksik = "; ".join(
            f"{SEPARATION_CAPACITY_WORDS.get(k, k)} öğrenciler için {v} koltuk"
            for k, v in sorted(yetmeyen.items())
        )
        raise ValidationError(
            f"Ayrı salon kuralı uygulanamıyor: {eksik} eksik kalıyor. Salon ekleyin ya da "
            "kuralı “Aynı sıraya oturtma” yapın."
        )
    return bolumler


def _distribute_separate_rooms(
    pool: list[participants.Participant],
    rooms: list[engine.RoomSeats],
    *,
    seed: int,
    strict: bool,
    preplaced: list[engine.Placement],
    previous: engine.PrevSeats,
    group_labels: dict[str, str],
    spread_sections: bool = False,
    narrow_ring: bool = False,
) -> engine.DistributionResult:
    """AYRI SALON kipi: her bölüm kendi salonlarında AYRI dağıtılır, sonuç birleşir.

    Alt seed'ler ana seed'den TÜRETİLİR (`seed + bölüm sırası`) — "aynı seed →
    aynı dağıtım" sözleşmesi korunur. Jokerler (anahtarı boş) kapasitesi en
    boş bölüme eklenir (K4); tek anahtar varsa kip fiilen devre dışıdır ve
    dağıtım olağan yolundan geçer. Şube dağılımı ve yakınlık önceliği her bölümün
    İÇİNDE uygulanır.
    `group_labels` uyarı metnindeki grup anahtarını ders adına çevirir (bu yol
    eskiden etiket geçirmiyor, uyarıda ham anahtar basılıyordu).
    """
    bolumler = _allocate_rooms_by_separation(pool, rooms, preplaced)
    if len(bolumler) < 2:
        return engine.distribute_butterfly(
            pool,
            rooms,
            seed=seed,
            strict=strict,
            preplaced=preplaced,
            previous_seats=previous,
            group_labels=group_labels,
            spread_sections=spread_sections,
            narrow_ring=narrow_ring,
        )

    havuzlar: dict[str, list[participants.Participant]] = {k: [] for k in bolumler}
    jokerler: list[participants.Participant] = []
    for p in pool:
        if p.separation_key in havuzlar:
            havuzlar[p.separation_key].append(p)
        else:
            jokerler.append(p)
    bos_kapasite = {
        k: sum(len(r.seats) for r in odalar) - len(havuzlar[k]) for k, odalar in bolumler.items()
    }
    for joker in sorted(jokerler, key=lambda p: p.student_id):
        hedef = max(sorted(bos_kapasite), key=lambda k: bos_kapasite[k])
        havuzlar[hedef].append(joker)
        bos_kapasite[hedef] -= 1

    birlesik = engine.DistributionResult(seed=seed)
    for sira, anahtar in enumerate(sorted(bolumler)):
        odalar = bolumler[anahtar]
        oda_kimlikleri = {r.room_id for r in odalar}
        bolum_pinleri = [pl for pl in preplaced if pl.room_id in oda_kimlikleri]
        parca = engine.distribute_butterfly(
            havuzlar[anahtar],
            odalar,
            seed=seed + sira,
            strict=strict,
            preplaced=bolum_pinleri,
            previous_seats=previous,
            group_labels=group_labels,
            spread_sections=spread_sections,
            narrow_ring=narrow_ring,
        )
        birlesik.placements.extend(parca.placements)
        birlesik.warnings.extend(parca.warnings)
        birlesik.checkerboard = birlesik.checkerboard or parca.checkerboard
    return birlesik


@transaction.atomic
def distribute_session(
    session: ExamSession,
    *,
    seed: int | None = None,
    strict: bool = False,
) -> tuple[ExamSession, engine.DistributionResult, validator.SeatingReport]:
    """Oturumu dağıtır: motoru çalıştırır, SeatAssignment snapshot'larını yazar.

    - Sert çakışma (öğrenci iki derste) varsa reddedilir.
    - Önceki canlı yerleşim soft-delete edilir ('Yeniden Dağıt' = yeni seed).
    - Durum TASLAK/DAĞITILDI iken çalışır; ONAYLANDI/ARŞİV kilitli.
    - Dönen rapor BAĞIMSIZ doğrulayıcıdan gelir (motor çıktısı sıfırdan denetlenir).
    """
    if session.status not in (ExamSessionStatus.DRAFT, ExamSessionStatus.DISTRIBUTED):
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; yeniden dağıtılamaz."
        )
    _ensure_no_attendance(session, "yeniden dağıtılamaz")

    resolution = participants.resolve_session(session)
    if resolution.has_blocking_conflicts:
        raise ValidationError(
            f"Dağıtım engellendi: {len(resolution.duplicate_students)} öğrenci aynı "
            "oturumda birden çok derse düşüyor. Katılımcı önizlemesinden düzeltin."
        )
    # Seçmeli ders seçimi bekleyen öğrenci (07.10.2026, kullanıcı kararı: UYARI
    # değil ENGEL) — öğrenci bölünmüş dersin sınavından sessizce düşmesin.
    if resolution.has_pending_choices:
        raise ValidationError(f"Dağıtım engellendi: {resolution.pending_choices_message()}")
    pool = resolution.participants

    # Kız/erkek ayrışması: anahtarları SERVİS üretir (motor cinsiyet bilmez).
    separation = effective_separation_mode(session)
    bilinmeyen_cinsiyet = 0
    if separation != SeparationMode.NONE:
        pool, bilinmeyen_cinsiyet = _with_separation_keys(pool)
    # Şube dağılımı (25.10.2026): yalnız motorun Faz 0'ını değiştirir; kip DAĞITIM
    # ANINDAKİ değeriyle `distribution_params`a yazılır (R8 adını basar).
    spread = effective_section_spread(session)
    # Yakınlık önceliği (06.11.2026): aynı düzen; katı dağıtım seçildiyse kayıt da kapalıdır.
    yakinlik = effective_proximity_mode(session, strict=strict)

    if seed is None:
        seed = random.randrange(1, 1_000_000)  # noqa: S311 — kripto değil; dağıtım seed'i

    pinned_ids: set[int] = set()
    if session.layout_mode == LayoutMode.HOME_CLASSROOM:
        section_map: dict[str, engine.RoomSeats] = {}
        mapped_rooms = ExamRoom.objects.filter(
            is_active=True, linked_section__isnull=False
        ).select_related("linked_section")
        for room in mapped_rooms:
            assert room.linked_section is not None
            # Motor anahtarı "seviye/şube" biçimidir (Hazırlıkta "0/A" — class_label
            # "Hz/A" DEĞİL; engine.distribute_home_classroom sözleşmesi).
            key = f"{room.linked_section.class_level}/{room.linked_section.class_section}"
            section_map[key] = _room_seats_for(room)
        try:
            result = engine.distribute_home_classroom(pool, section_map)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        # Kurallar klasik düzende uygulanmaz — öğrenci zaten kendi dersliğinde.
        if _effective_rules(session, [p.student_id for p in pool]):
            result.warnings.append(
                "Yerleştirme kuralları “Kendi dersliğinde” düzeninde uygulanmaz: her öğrenci "
                "kendi şube dersliğinde oturur."
            )
    else:
        # Kimlik sırası: salon seçim sırası plana sızmasın. Motor kendi listesini de dizer;
        # kural pinleri ("Ön sıra") ve "Ayrı salonlar" bölüşümü motordan önce koşar.
        rooms = sorted(_session_room_seats(session), key=lambda room: room.room_id)
        if not rooms:
            raise ValidationError("Oturuma salon eklenmemiş; önce salon seçin (Adım 3).")
        # Kural pinleri koltuğa bağlanır; motor onları taşıyamaz.
        preplaced, butterfly_rooms, pin_warnings = _resolve_rule_pins(session, pool, rooms)
        pinned_ids = {pl.participant.student_id for pl in preplaced}
        free_pool = [p for p in pool if p.student_id not in pinned_ids]
        previous = _previous_seats_map(session, [p.student_id for p in free_pool])
        etiketler = conflict_group_labels({p.conflict_group for p in pool})
        dagit = spread == SectionSpreadMode.SPREAD
        daralt = yakinlik == ProximityMode.CLOSEST
        try:
            if separation == SeparationMode.ROOM:
                result = _distribute_separate_rooms(
                    free_pool,
                    butterfly_rooms,
                    seed=seed,
                    strict=strict,
                    preplaced=preplaced,
                    previous=previous,
                    group_labels=etiketler,
                    spread_sections=dagit,
                    narrow_ring=daralt,
                )
            else:
                result = engine.distribute_butterfly(
                    free_pool,
                    butterfly_rooms,
                    seed=seed,
                    strict=strict,
                    preplaced=preplaced,
                    previous_seats=previous,
                    group_labels=etiketler,
                    spread_sections=dagit,
                    narrow_ring=daralt,
                )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        result.placements = [*preplaced, *result.placements]
        result.warnings.extend(pin_warnings)

    # Kalıcı sınav tedbirleri (07.10.2026): okuyucu/yazıcı desteği ve ek süre
    # yerleşimi DEĞİŞTİRMEZ — idareci uyarılır (yalnız SAYI, kimlik yok). Bu
    # uyarılar `distribution_params`a YAZILMAZ: oradakiler R8'e basılır ve R8
    # "Tümünü indir" paketindedir; tedbir bilgisi yalnız idare özetinde basılır
    # (kullanıcı kararı). Ekrandaki dağıtım yanıtına aşağıda eklenir.
    from apps.sinav import services_individual

    tedbir_uyarilari = services_individual.distribution_warnings(
        session, [p.student_id for p in pool], result.placements
    )

    if bilinmeyen_cinsiyet:
        # K4: joker öğrenci kurala girmez; sessiz kalmaz — sayı KİMLİKSİZDİR.
        result.warnings.append(
            f"{bilinmeyen_cinsiyet} öğrencinin cinsiyet bilgisi yok; kız/erkek ayrışması "
            f"{UNKNOWN_GENDER_WARNING_TAIL}"
        )

    report = validator.validate_seating(
        _placed_from(result.placements),
        strict=strict,
        # Klasik düzende (kendi dersliğinde) tüm şube aynı gruptur; bitişik
        # oturma beklenen durumdur — yalnız bütünlük denetlenir (K3).
        enforce_group_separation=session.layout_mode == LayoutMode.BUTTERFLY,
        separation=separation,
    )

    # Önceki canlı yerleşimi kapat, yenisini yaz (SNAPSHOT deseni).
    SeatAssignment.objects.filter(session=session).update(deleted_at=timezone.now())
    # F7: yeniden dağıtımda salon kümesi değişebilir — görevlendirmeler
    # sıfırlanır (OYS T9b); muafiyetlere DOKUNULMAZ.
    stale_proctors = ProctorAssignment.objects.filter(session=session)
    if stale_proctors.exists():
        stale_proctors.update(deleted_at=timezone.now())
        result.warnings.append(
            "Gözetmen görevlendirmeleri yeni dağıtım nedeniyle sıfırlandı; yeniden atayın."
        )
    SeatAssignment.objects.bulk_create(
        SeatAssignment(
            session=session,
            student_id=pl.participant.student_id,
            full_name=pl.participant.full_name,
            student_number=pl.participant.student_number,
            class_label=f"{pl.participant.class_level}/{pl.participant.class_section}",
            room_id=pl.room_id,
            desk_row=pl.seat.desk_row,
            desk_col=pl.seat.desk_col,
            slot=pl.seat.slot,
            seat_no=pl.seat.seat_no,
            status=(
                SeatStatus.PINNED if pl.participant.student_id in pinned_ids else SeatStatus.NORMAL
            ),
            conflict_group=pl.participant.conflict_group,
            separation_key=pl.participant.separation_key,
        )
        for pl in result.placements
    )

    # K1: salon doluluk farkı gözlemi — yalnız kelebek (klasikte doluluk şubenin
    # kendisidir). Uyarı distribution_params.warnings ile kalıcılaşır.
    if session.layout_mode == LayoutMode.BUTTERFLY:
        gap_warning = _occupancy_gap_warning(room_occupancy(session))
        if gap_warning is not None:
            result.warnings.append(gap_warning)

    # Şube→salon yoğunlaşma metriği — PII yok (etiket+sayı).
    section_rooms: dict[str, set[int]] = {}
    for pl in result.placements:
        label = f"{pl.participant.class_level}/{pl.participant.class_section}"
        section_rooms.setdefault(label, set()).add(pl.room_id)
    rooms_per_section = {label: len(room_ids) for label, room_ids in section_rooms.items()}

    session.status = ExamSessionStatus.DISTRIBUTED
    session.distribution_params = {
        "seed": result.seed,
        # Aynı numaranın aynı yerleşimi verdiği birim (R8 basar): motor değişince eski
        # evrak bu alandan tanınır. Alanı olmayan kayıt eski sürümle yapılmıştır.
        "engine_version": engine.ENGINE_VERSION,
        "strict": strict,
        "checkerboard": result.checkerboard,
        "layout_mode": session.layout_mode,
        # R8 kuralın ADINI buradan basar; arşiv oturumun kipi canlı ayara bağlı kalmaz.
        "separation_mode": separation,
        # Kurala girmeyen (cinsiyeti bilinmeyen) öğrenci SAYISI — kimliksiz. Yerleşim
        # sekmesi gösterir, R8 basmaz.
        "separation_unknown": bilinmeyen_cinsiyet,
        "section_spread": spread,
        "proximity_mode": yakinlik,
        "placed": len(result.placements),
        "pinned": len(pinned_ids),
        "rooms_per_section": {
            "max": max(rooms_per_section.values(), default=0),
            "avg": (
                round(sum(rooms_per_section.values()) / len(rooms_per_section), 2)
                if rooms_per_section
                else 0
            ),
            "sections": dict(sorted(rooms_per_section.items())),
        },
        "warnings": list(result.warnings),
    }
    session.save(update_fields=["status", "distribution_params", "updated_at"])
    result.warnings.extend(tedbir_uyarilari)
    return session, result, report


@transaction.atomic
def swap_seats(
    session: ExamSession,
    *,
    assignment_a_id: int,
    assignment_b_id: int,
) -> tuple[list[SeatAssignment], validator.SeatingReport]:
    """İki öğrencinin koltuğunu takas eder (önizleme — elle düzeltme).

    Yalnız DAĞITILDI durumda (onaylı/arşiv kilitli); her iki satır da bu
    oturumun CANLI yerleşimi olmalı. Takas sonrası iki satır da MANUAL
    işaretlenir ve BAĞIMSIZ doğrulayıcı raporu döner — UI sert ihlali anında
    kırmızı gösterir. Hata mesajları adsızdır (KVKK).
    """
    if session.status != ExamSessionStatus.DISTRIBUTED:
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; takas yalnız dağıtılmış "
            "(henüz onaylanmamış) oturumda yapılabilir."
        )
    if assignment_a_id == assignment_b_id:
        raise ValidationError("Takas için iki FARKLI koltuk seçin.")
    rows = list(
        SeatAssignment.objects.filter(
            session=session, pk__in=(assignment_a_id, assignment_b_id)
        ).select_for_update()
    )
    if len(rows) != 2:
        raise ValidationError("Takas satırı bulunamadı (bu oturumun canlı yerleşimi değil).")
    a, b = rows
    # Kuralla sabitlenmiş koltuk (engel durumu, BEP, sağlık…) takasla SESSİZCE
    # bozulmaz (A12): eskiden satır uyarısız MANUAL'a dönüyor, kural fiilen
    # deliniyordu. Yer değişecekse önce kural değiştirilir ya da kaldırılır.
    pinned = [row for row in (a, b) if row.status == SeatStatus.PINNED]
    if pinned:
        numbers = ", ".join(sorted(row.student_number for row in pinned))
        raise ValidationError(
            f"Okul No {numbers} yerleştirme kuralıyla sabitlenmiş; takas edilemez. "
            "Yeri değiştirmek için Yerleştirme Kuralları sekmesinden kuralı düzenleyin."
        )
    a_seat = (a.room_id, a.desk_row, a.desk_col, a.slot, a.seat_no)
    b_seat = (b.room_id, b.desk_row, b.desk_col, b.slot, b.seat_no)
    # Koltuk tekilliği (session, room, seat_no) kısmi unique'e takılmasın diye
    # üç aşamada yaz: önce A'yı geçici koltuğa al, sonra B→A koltuğu, sonra A→B.
    a.room_id, a.desk_row, a.desk_col, a.slot, a.seat_no = (
        b_seat[0],
        b_seat[1],
        b_seat[2],
        b_seat[3],
        0,
    )
    a.status = SeatStatus.MANUAL
    a.save(
        update_fields=["room", "desk_row", "desk_col", "slot", "seat_no", "status", "updated_at"]
    )
    b.room_id, b.desk_row, b.desk_col, b.slot, b.seat_no = a_seat
    b.status = SeatStatus.MANUAL
    b.save(
        update_fields=["room", "desk_row", "desk_col", "slot", "seat_no", "status", "updated_at"]
    )
    a.seat_no = b_seat[4]
    a.save(update_fields=["seat_no", "updated_at"])
    return [a, b], seating_report(session)


@transaction.atomic
def move_seat(
    session: ExamSession,
    *,
    assignment_id: int,
    room_id: int,
    desk_row: int,
    desk_col: int,
    slot: int,
) -> tuple[SeatAssignment, validator.SeatingReport]:
    """Bir öğrenciyi BOŞ koltuğa taşır (sürükle-bırak — elle düzeltme).

    `swap_seats`in kardeşidir ve aynı kapılardan geçer (yalnız DAĞITILDI
    durumda, kuralla sabitlenmiş koltuk taşınmaz, satır bu oturumun CANLI
    yerleşimi olmalı, sonuçta BAĞIMSIZ doğrulayıcı raporu döner). Ayrıldığı
    nokta hedefin BOŞ olmasıdır: iki dolu koltuk söz konusuysa çağıran
    `swap_seats` kullanır — burada hedef doluysa açık ret verilir.

    Hedef koltuk numarası (`seat_no`) salon planından YENİDEN türetilir
    (`room_seats`): numaralandırma düzeni salonun kendi ayarıdır, taşınan
    satırın eski numarası hedefe taşınmaz. Salonlar arası taşıma serbesttir
    (hedef, oturumun salonlarından biri olmak kaydıyla). Hata mesajları
    adsızdır (KVKK).

    Dağıtımın koltuk havuzundan ÇIKARDIĞI koltuklara elle de girilemez —
    aksi hâlde idarecinin kendi koyduğu kısıt sessizce delinirdi: kapasite
    sınırının ötesi (`capacity_override`) ve "tek başına otursun" kuralıyla
    boşaltılmış kardeş koltuklar reddedilir.
    """
    if session.status != ExamSessionStatus.DISTRIBUTED:
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; koltuk değişikliği yalnız "
            "dağıtılmış (henüz onaylanmamış) oturumda yapılabilir."
        )
    row = (
        SeatAssignment.objects.filter(session=session, pk=assignment_id).select_for_update().first()
    )
    if row is None:
        raise ValidationError("Taşınacak satır bulunamadı (bu oturumun canlı yerleşimi değil).")
    # Kuralla sabitlenmiş koltuk takasla olduğu gibi TAŞIMAYLA da bozulmaz (A12).
    if row.status == SeatStatus.PINNED:
        raise ValidationError(
            f"Okul No {row.student_number} yerleştirme kuralıyla sabitlenmiş; yeri "
            "değiştirilemez. Yeri değiştirmek için Yerleştirme Kuralları sekmesinden "
            "kuralı düzenleyin."
        )

    session_room = (
        ExamSessionRoom.objects.filter(session=session, room_id=room_id)
        .select_related("room")
        .first()
    )
    if session_room is None:
        raise ValidationError("Seçilen salon bu oturumun salonlarından değil.")
    room = session_room.room

    seat = next(
        (
            s
            for s in room_seats(room)
            if (s.desk_row, s.desk_col, s.slot) == (desk_row, desk_col, slot)
        ),
        None,
    )
    if seat is None:
        raise ValidationError(
            f"Seçilen koltuk “{room.name}” salonunun planında yok; plan dağıtımdan sonra "
            "değişmiş olabilir. Yeniden dağıtın."
        )
    if (row.room_id, row.desk_row, row.desk_col, row.slot) == (room_id, desk_row, desk_col, slot):
        raise ValidationError("Öğrenci zaten bu koltukta.")

    # Kapasite sınırı dağıtımda rota BAŞINDAN uygulanır (`_room_seats_for`:
    # `seats[:cap]`), yani sınırın ötesindeki koltuklar motora hiç verilmez.
    # Elle taşıma da o pencerenin dışına çıkamaz — yoksa idarecinin kendi
    # koyduğu sınır sessizce delinirdi.
    cap = session_room.capacity_override
    if cap is not None and seat.seat_no > cap:
        raise ValidationError(
            f"Seçilen koltuk bu oturumda kullanılmıyor: “{room.name}” salonu için kapasite "
            f"sınırı {cap} koltuk. Sınırı oturumun salon seçiminden değiştirebilirsiniz."
        )

    dolu = (
        SeatAssignment.objects.filter(session=session, room_id=room_id, seat_no=seat.seat_no)
        .exclude(pk=row.pk)
        .exists()
    )
    if dolu:
        raise ValidationError("Seçilen koltukta başka bir öğrenci var; iki öğrenciyi takas edin.")

    # "Tek başına otursun" kuralının TAŞIMA ayağı (A12 deseninin kardeşi):
    # o öğrencinin sıra arkadaşı koltukları dağıtımda motora hiç verilmediği
    # için BOŞ durur — oraya elle öğrenci konursa kural sessizce delinir.
    sira_arkadaslari = list(
        SeatAssignment.objects.filter(
            session=session, room_id=room_id, desk_row=seat.desk_row, desk_col=seat.desk_col
        )
        .exclude(pk=row.pk)
        .exclude(student_id=None)
    )
    if sira_arkadaslari:
        kurallar = _effective_rules(
            session, [a.student_id for a in sira_arkadaslari if a.student_id]
        )
        yalniz = [
            a
            for a in sira_arkadaslari
            if (kural := kurallar.get(a.student_id)) is not None and kural.solo_desk
        ]
        if yalniz:
            ilk = yalniz[0]
            ipucu = (
                _rule_fix_hint(kurallar[ilk.student_id])
                if ilk.student_id is not None
                else "Yerleştirme Kuralları sekmesinden kuralı düzeltin."
            )
            raise ValidationError(
                f"Bu sıra Okul No {ilk.student_number} için tek başına ayrılmıştır; "
                f"yanına başka öğrenci oturtulamaz. {ipucu}"
            )

    row.room_id = room_id
    row.desk_row = seat.desk_row
    row.desk_col = seat.desk_col
    row.slot = seat.slot
    row.seat_no = seat.seat_no
    row.status = SeatStatus.MANUAL
    # `save()` (QuerySet.update DEĞİL) — kitapçık bayatlık damgası updated_at'ten
    # okunur (CLAUDE.md §3: yerleşime dokunan işlem damgayı İLERLETMELİDİR).
    row.save(
        update_fields=["room", "desk_row", "desk_col", "slot", "seat_no", "status", "updated_at"]
    )
    return row, seating_report(session)


#: Doluluk farkı uyarı eşiği (yüzde puan) — K1 gözlemlenebilirlik.
_OCCUPANCY_GAP_THRESHOLD = 20.0


def _rooms_in_session_order(
    session: ExamSession, placed_room_ids: Iterable[int]
) -> list[tuple[ExamRoom, ExamSessionRoom | None]]:
    """Oturumun salon sırası: ekrandaki salon listeleri bu tek kaynaktan dizilir.

    Oturum salonları kendi sırasıyla gelir. Klasik düzende yerleşim salonları oturum salon
    listesinde olmayabilir; onlar ad sırasıyla eklenir. Sıralama Python'da: DB (SQLite
    BINARY) 'Ç/Ğ/İ/Ö/Ş/Ü'yü 'Z'den sonraya atar ve şube dersliklerinin adı Türkçe harf
    taşır (reports.room_name_sort_key).
    """
    rows = list(
        ExamSessionRoom.objects.filter(session=session)
        .select_related("room")
        .order_by("order", "id")
    )
    known = {row.room_id for row in rows}
    extra_ids = [room_id for room_id in placed_room_ids if room_id not in known]
    extras = sorted(
        ExamRoom.objects.filter(pk__in=extra_ids), key=lambda r: reports.room_name_sort_key(r.name)
    )
    return [(row.room, row) for row in rows] + [(room, None) for room in extras]


def room_occupancy(session: ExamSession) -> list[dict[str, Any]]:
    """Salon doluluk özeti (K1): kapasite (override uygulanmış) + yerleşen + yüzde.

    Oturum salonları sıralı döner; klasik düzende (ExamSessionRoom satırı yok)
    yerleşimde geçen derslikler ad sırasıyla eklenir. PII yok (salon adı + sayı).
    """
    counts: dict[int, int] = {}
    for room_id in SeatAssignment.objects.filter(session=session).values_list("room_id", flat=True):
        counts[room_id] = counts.get(room_id, 0) + 1

    result: list[dict[str, Any]] = []
    for room, row in _rooms_in_session_order(session, counts):
        if row is not None:
            capacity = len(_room_seats_for(room, cap=row.capacity_override).seats)
        else:
            capacity = len(room_seats(room))
        placed_count = counts.get(room.pk, 0)
        result.append(
            {
                "room_id": room.pk,
                "room_name": room.name,
                "capacity": capacity,
                "placed": placed_count,
                "percent": round(100 * placed_count / capacity, 1) if capacity else 0.0,
            }
        )
    return result


def _front_desk_map(desks: Iterable[tuple[int, int]]) -> dict[tuple[int, int], tuple[int, int]]:
    """Her sıranın önündeki sıra: aynı sütunda plandaki bir önceki sıra (saf fn)."""
    sutunlar: dict[int, set[int]] = {}
    for satir, sutun in desks:
        sutunlar.setdefault(sutun, set()).add(satir)
    onler: dict[tuple[int, int], tuple[int, int]] = {}
    for sutun, satirlar in sutunlar.items():
        sirali = sorted(satirlar)
        for on, arka in zip(sirali, sirali[1:], strict=False):
            onler[(arka, sutun)] = (on, sutun)
    return onler


def _front_same_percent(
    seats: Iterable[tuple[int, int, str]], desks: Iterable[tuple[int, int]] | None = None
) -> float | None:
    """Bir salonda önündeki sırada aynı sınava giren biri olan öğrencilerin yüzdesi (saf fn).

    Girdi `(desk_row, desk_col, conflict_group)`. Ön sıra aynı sütunda plandaki bir önceki
    sıradır (`desks`): plana konmamış boş satır atlanır, yoksa koridor bırakılmış salonda
    tek sınav bile %0 görünürdü. Planda olup boş kalan sıra ise öndedir, üstünden atlanmaz.
    Plan verilmezse (silinmiş salon) bir satır öndeki sıra alınır. İlk dolu satırdaki ve
    sütununun ilk sırasındaki öğrencinin önünde kimse yoktur, paydaya girmez; payda boşsa
    sonuç `None`.
    """
    koltuklar = list(seats)
    if not koltuklar:
        return None
    siralar: dict[tuple[int, int], set[str]] = {}
    for satir, sutun, grup in koltuklar:
        siralar.setdefault((satir, sutun), set()).add(grup)
    ilk_satir = min(satir for satir, _sutun, _grup in koltuklar)
    onler = None if desks is None else _front_desk_map(desks)
    arkadakiler = [
        (grup, (satir - 1, sutun) if onler is None else onler.get((satir, sutun)))
        for satir, sutun, grup in koltuklar
        if satir > ilk_satir
    ]
    onu_olanlar = [(grup, on) for grup, on in arkadakiler if on is not None]
    if not onu_olanlar:
        return None
    ayni = sum(1 for grup, on in onu_olanlar if grup in siralar.get(on, ()))
    return round(100 * ayni / len(onu_olanlar), 1)


def room_exam_mix(session: ExamSession) -> list[dict[str, Any]]:
    """Salon başına sınav çeşidi ve önünde aynı sınav olan öğrenci oranı (yalnız ekran).

    Yerleşimin geometrisini anlatır, başka bir şey söylemez: kopya ölçülmedi. Yalnız okur,
    kayıt yazmaz; evraka ve `distribution_params`a girmez (`room_occupancy` R8'e gittiği
    için ayrı işlevdir). Öğrenci kimliği taşımaz.
    """
    salonlar: dict[int, list[tuple[int, int, str]]] = {}
    for room_id, satir, sutun, grup in SeatAssignment.objects.filter(session=session).values_list(
        "room_id", "desk_row", "desk_col", "conflict_group"
    ):
        salonlar.setdefault(room_id, []).append((satir, sutun, grup))
    # Doluluk çipleriyle aynı ekranda durur: iki liste aynı sırada okunur. Sıra listesinde
    # olmayan salon (silinmiş, klasik düzen) satırını yitirmez, sona düşer.
    sirali_salonlar = [room for room, _row in _rooms_in_session_order(session, salonlar)]
    sira = {room.pk: index for index, room in enumerate(sirali_salonlar)}
    planlar = {
        room.pk: {(koltuk.desk_row, koltuk.desk_col) for koltuk in room_seats(room)}
        for room in sirali_salonlar
    }
    return [
        {
            "room_id": room_id,
            "exam_count": len({grup for _satir, _sutun, grup in koltuklar}),
            "front_same_percent": _front_same_percent(koltuklar, planlar.get(room_id)),
        }
        for room_id, koltuklar in sorted(
            salonlar.items(), key=lambda salon: (sira.get(salon[0], len(sira)), salon[0])
        )
    ]


def _occupancy_gap_warning(occupancy: list[dict[str, Any]]) -> str | None:
    """En dolu ↔ en boş salon farkı eşiği aşarsa Türkçe uyarı (K1; saf fn).

    Motor kapasite-oransal kota kullandığından fark normalde küçüktür; büyük
    fark tipik olarak elle capacity_override / kural pinleri kaynaklıdır.
    """
    percents = [float(o["percent"]) for o in occupancy if int(o["capacity"]) > 0]
    if len(percents) < 2:
        return None
    gap = max(percents) - min(percents)
    if gap <= _OCCUPANCY_GAP_THRESHOLD:
        return None
    return (
        f"Salon doluluk farkı yüksek (en dolu %{max(percents):.0f}, en boş "
        f"%{min(percents):.0f}): dengeli dağıtım için salon kapasite sınırıyla "
        "(capacity_override) dolulukları yaklaştırabilirsiniz."
    )


def seating_report(session: ExamSession) -> validator.SeatingReport:
    """Kayıtlı yerleşimi bağımsız doğrulayıcıdan geçirir (R8 metrikleri).

    Koordinatlar salon planlarından yeniden türetilir — DB'de tutulmaz.
    """
    assignments = list(SeatAssignment.objects.filter(session=session).select_related("room"))
    group_labels = conflict_group_labels({a.conflict_group for a in assignments})
    seat_maps: dict[int, dict[tuple[int, int, int], Any]] = {}
    placed: list[validator.PlacedStudent] = []
    for a in assignments:
        if a.room_id not in seat_maps:
            seat_maps[a.room_id] = {(s.desk_row, s.desk_col, s.slot): s for s in room_seats(a.room)}
        seat = seat_maps[a.room_id].get((a.desk_row, a.desk_col, a.slot))
        if seat is None:
            # Plan dağıtımdan sonra değişmiş — metrik üretilemez; ihlal olarak raporla.
            # Kabulle geçilemez: yerleşim kaydı salonun bugünkü planıyla çelişir.
            report = validator.SeatingReport()
            report.add_blocking(
                f"“{a.room.name}” salonunun planı dağıtımdan sonra değişmiş; yeniden dağıtın."
            )
            return report
        placed.append(
            validator.PlacedStudent(
                student_id=a.student_id,
                conflict_group=a.conflict_group,
                room_id=a.room_id,
                desk_row=a.desk_row,
                desk_col=a.desk_col,
                slot=a.slot,
                x=seat.x,
                y=seat.y,
                section_label=a.class_label,  # K1: snapshot'taki "9/A" etiketi
                room_label=a.room.name,
                desk_label=layout.desk_position_label(a.desk_row, a.desk_col),
                group_label=group_labels.get(a.conflict_group, ""),
                student_number=a.student_number,
                # SNAPSHOT: arşiv oturumun yeniden doğrulaması canlı öğrenci
                # verisine (cinsiyet sonradan düzeltilebilir) bağlı kalmaz.
                separation_key=a.separation_key,
            )
        )
    strict = bool(session.distribution_params.get("strict", False))
    # Kip DAĞITIM ANINDAKİ değerdir: ayar sonradan değişse de basılmış evrakla
    # tutarlı kalır (küme/kapsam snapshot'larıyla aynı gerekçe).
    separation = str(session.distribution_params.get("separation_mode") or SeparationMode.NONE)
    return validator.validate_seating(
        placed,
        strict=strict,
        enforce_group_separation=session.layout_mode == LayoutMode.BUTTERFLY,
        separation=separation,
    )


# ---------------------------------------------------------------------------
# Onay / kilit / arşiv (onaylı oturum değiştirilemez)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ApprovalCheck:
    """Onay kapısının TEK hesabı — onay ucu ve onay penceresi aynı sonucu görür.

    31.10.2026 kullanıcı kararı (eski kural "onay yalnız ihlal=0" — OYS'den, "sessiz
    onay olmasın" gerekçesiyle): kelebek komşuluğu ihlali, düzey ya da ders mevcutları
    karışmaya elverişsizken kaçınılmazdır; idare UYARILIR ve isterse açık kabulle
    onaylar. Kabulle de geçilemeyenler `blocking_message` taşır: yerleşimde koltuğu
    olmayan katılımcı, kayıt bütünlüğü hatası, kız/erkek ayrışması ihlali (K3).
    Metinler yalnız SAYI söyler (KVKK).
    """

    violations: tuple[str, ...] = ()
    blocking_message: str = ""

    @property
    def needs_acceptance(self) -> bool:
        return bool(self.violations) and not self.blocking_message


def _unplaced_count(session: ExamSession) -> int:
    """Yerleşimde koltuğu OLMAYAN güncel katılımcı sayısı (onay kapısı).

    Kapasite yetmezse motor dağıtımı reddeder; koltuksuz katılımcı pratikte
    katılımcılar dağıtımdan SONRA değişince doğar (`placement_drift.added`). Motorun
    "koltuk bulamadı" dalı savunmadır (04.11.2026 ölçümü: 6000 rastgele senaryoda
    tetiklenmedi); tetiklense de burada sayılır — ölçüt nedeni değil, "katılımcı ama
    koltuğu yok" olmasıdır. Yoklaması alınmış oturumda sayılmaz: yerleşim sınavın
    yapıldığı düzenin kaydıdır ve yeniden dağıtılamaz — kapı orada onayı kalıcı
    olarak kilitlerdi.
    """
    if ExamAttendanceRecord.objects.filter(session=session).exists():
        return 0
    drift = participants.placement_drift(session, participants.resolve_session(session))
    return drift.added if drift is not None else 0


def approval_check(session: ExamSession) -> ApprovalCheck:
    """Oturum onaylanabilir mi, onay ihlal KABULÜ ister mi? (salt okur)."""
    if session.status != ExamSessionStatus.DISTRIBUTED:
        return ApprovalCheck(
            blocking_message=(
                f"Oturum '{session.get_status_display()}' durumunda; yalnız dağıtılmış oturum "
                "onaylanabilir."
            )
        )
    report = seating_report(session)
    violations = tuple(report.hard_violations)
    if report.blocking_violations:
        return ApprovalCheck(
            violations=violations,
            blocking_message=(
                f"Oturum onaylanamaz: yerleşimde onayla kabul edilemeyen "
                f"{len(report.blocking_violations)} ihlal var (kız/erkek ayrışması ya da "
                "bozuk yerleşim kaydı). Oturumu yeniden dağıtın; kız/erkek ayrışması "
                "sağlanamıyorsa salon ekleyin ya da kuralı değiştirin."
            ),
        )
    unplaced = _unplaced_count(session)
    if unplaced:
        return ApprovalCheck(
            violations=violations,
            blocking_message=(
                f"Oturum onaylanamaz: {unplaced} öğrenci yerleşimde yok (katılımcılar "
                "dağıtımdan sonra değişti). Oturumu yeniden dağıtın."
            ),
        )
    return ApprovalCheck(violations=violations)


@transaction.atomic
def approve_session(
    session: ExamSession, *, approved_by_name: str = "", accept_violations: bool = False
) -> ExamSession:
    """Oturumu onaylar (DAĞITILDI → ONAYLANDI) — kapı `approval_check`.

    İhlalsiz yerleşim doğrudan onaylanır. Kural ihlali varsa onay ancak
    `accept_violations=True` ile verilir ve ihlal SAYISI `approved_violation_count`a
    yazılır (R8 "idarenin kararıyla onaylanmıştır" basar). Onay damgası ad + zaman
    (B12); ad verilmezse kurulumdaki müdür adı basılır.
    """
    check = approval_check(session)
    if check.blocking_message:
        raise ValidationError(check.blocking_message)
    if check.violations and not accept_violations:
        raise ValidationError(
            f"Yerleşimde {len(check.violations)} kural ihlali var. Yeniden dağıtım ihlali "
            "gidermiyorsa onay penceresinde ihlalleri kabul ederek onaylayabilirsiniz "
            "(ayrıntı Yerleşim sekmesinde ve Dağıtım Doğrulama Raporu'nda)."
        )
    session.status = ExamSessionStatus.APPROVED
    session.approved_by_name = " ".join((approved_by_name or "").split()) or _default_stamp_name()
    session.approved_at = timezone.now()
    session.approved_violation_count = len(check.violations)
    session.save(
        update_fields=[
            "status",
            "approved_by_name",
            "approved_at",
            "approved_violation_count",
            "updated_at",
        ]
    )
    return session


@transaction.atomic
def reopen_session(session: ExamSession) -> ExamSession:
    """Onayı geri alır (ONAYLANDI → DAĞITILDI) — yanlış onay telafisi.

    Onay damgaları temizlenir. Arşivlenmiş oturum geri açılamaz (salt-okunur).
    """
    if session.status != ExamSessionStatus.APPROVED:
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; yalnız onaylı oturum "
            "yeniden açılabilir."
        )
    session.status = ExamSessionStatus.DISTRIBUTED
    session.approved_by_name = ""
    session.approved_at = None
    session.approved_violation_count = 0
    session.save(
        update_fields=[
            "status",
            "approved_by_name",
            "approved_at",
            "approved_violation_count",
            "updated_at",
        ]
    )
    return session


@transaction.atomic
def revert_session_to_draft(session: ExamSession) -> ExamSession:
    """Dağıtımı geri alır (DAĞITILDI → TASLAK) — ders/salon tanımını düzeltme yolu.

    Dağıtımdan sonra fark edilen tanım hatası (yanlış seviye, eksik şube,
    yanlışlıkla işaretlenmiş "aynı kitapçık" bayrağı) sihirbaza dönmeden
    düzeltilemezdi; tek çare oturumu baştan kurmaktı (18.09.2026 TDE 9/10
    vakası). Temizlik `distribute_session`in yeniden dağıtımdakiyle aynıdır:
    canlı yerleşim ve gözetmen görevlendirmeleri soft-delete edilir,
    dağıtım parametreleri sıfırlanır. Ders/salon satırları, yerleştirme
    kuralları, muafiyetler, soru dosyaları ve kitapçık koşuları KORUNUR
    (koşular tarihsel izdir; yeni dağıtımda yeniden üretilir). Onaylı oturum
    önce `reopen_session` ile açılır; arşiv geri dönüşsüzdür.
    """
    if session.status != ExamSessionStatus.DISTRIBUTED:
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; yalnız dağıtılmış oturum "
            "taslağa alınabilir."
        )
    _ensure_no_attendance(session, "taslağa alınamaz")
    now = timezone.now()
    SeatAssignment.objects.filter(session=session).update(deleted_at=now)
    ProctorAssignment.objects.filter(session=session).update(deleted_at=now)
    session.status = ExamSessionStatus.DRAFT
    session.distribution_params = {}
    session.save(update_fields=["status", "distribution_params", "updated_at"])
    return session


@transaction.atomic
def archive_session(session: ExamSession) -> ExamSession:
    """Oturumu arşivler (ONAYLANDI → ARŞİV) — geri dönüşsüz, salt-okunur.

    Arşivden evrak yeniden basılabilir; düzenleme/dağıtım/geri açma kapalıdır.
    """
    if session.status != ExamSessionStatus.APPROVED:
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; yalnız onaylı oturum "
            "arşivlenebilir."
        )
    session.status = ExamSessionStatus.ARCHIVED
    session.save(update_fields=["status", "updated_at"])
    return session


# ---------------------------------------------------------------------------
# Yerleştirme kuralları (KVKK sıkı: gerekçe YALNIZ kategori)
# ---------------------------------------------------------------------------
def create_placement_rule(
    *,
    student_id: int,
    rule_type: str,
    reason_category: str = RuleReason.OTHER,
    scope: str = RuleScope.PERMANENT,
    session: ExamSession | None = None,
    target_room_id: int | None = None,
    target_desk_row: int | None = None,
    target_desk_col: int | None = None,
    target_slot: int | None = None,
    seat_preference: str = SeatPreference.NONE,
    solo_desk: bool = False,
) -> PlacementRule:
    """Sabit yerleştirme kuralı oluşturur (gerekçe YALNIZ kategori — KVKK md. 6).

    BELIRLI_KOLTUK tipi salon + koordinat üçlüsü ister; koordinat salonun
    planında DOĞRULANIR (dağıtım anında değil, kural kaydedilirken hata verir).
    `seat_preference`/`solo_desk` koltuk seçilmeyen kurallarda salonun hangi
    ucundan ve tek başına mı verileceğini söyler.
    """
    if okul_selectors.get_student(student_id) is None:
        raise ValidationError("Öğrenci bulunamadı.")
    if scope == RuleScope.SESSION and session is None:
        raise ValidationError("Oturum kapsamı için oturum seçin.")
    if scope == RuleScope.PERMANENT:
        session = None
    # Kilit: onaylı/arşiv oturuma kural eklenemez (yerleşim değiştirilemez).
    if session is not None and session.status not in (
        ExamSessionStatus.DRAFT,
        ExamSessionStatus.DISTRIBUTED,
    ):
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; kural eklenemez "
            "(onaylı/arşivlenmiş oturum değiştirilemez)."
        )

    target_room: ExamRoom | None = None
    koordinat = (target_desk_row, target_desk_col, target_slot)
    if rule_type in (RuleType.FIXED_ROOM, RuleType.SEPARATE_ROOM, RuleType.FIXED_SEAT):
        if target_room_id is None:
            raise ValidationError("Bu kural tipi için hedef salon zorunludur.")
        target_room = ExamRoom.objects.filter(pk=target_room_id, is_active=True).first()
        if target_room is None:
            raise ValidationError("Hedef salon bulunamadı (veya pasif).")
    elif target_room_id is not None:
        raise ValidationError("Bu kural tipi hedef salon almaz.")

    if rule_type == RuleType.FIXED_SEAT:
        if any(v is None for v in koordinat):
            raise ValidationError("Belirli koltuk kuralında koltuk seçin.")
        assert target_room is not None
        if not any((s.desk_row, s.desk_col, s.slot) == koordinat for s in room_seats(target_room)):
            raise ValidationError("Seçilen koltuk salonun planında yok.")
    elif any(v is not None for v in koordinat):
        raise ValidationError("Koltuk koordinatı yalnız 'Belirli koltuk' kuralında verilir.")
    if seat_preference not in SeatPreference.values:
        raise ValidationError("Geçersiz koltuk tercihi.")

    qs = PlacementRule.objects.filter(student_id=student_id, session=session)
    if qs.exists():
        raise ValidationError("Bu öğrenci için bu kapsamda zaten canlı bir kural var.")

    rule: PlacementRule = PlacementRule.objects.create(
        student_id=student_id,
        scope=scope,
        session=session,
        rule_type=rule_type,
        target_room=target_room,
        target_desk_row=target_desk_row,
        target_desk_col=target_desk_col,
        target_slot=target_slot,
        seat_preference=seat_preference,
        solo_desk=solo_desk,
        reason_category=reason_category,
    )
    return rule


def remove_placement_rule(rule: PlacementRule) -> None:
    """Kuralı kaldırır (soft-delete)."""
    rule.delete()


def _effective_rules(session: ExamSession, student_ids: list[int]) -> dict[int, PlacementRule]:
    """Öğrenci başına geçerli kural: OTURUM kapsamı KALICI'yı ezer.

    En altta kalıcı SINAV TEDBİRİNİN yer ayağı durur (07.10.2026 —
    `services_individual.accommodation_rules`, kayıtsız kural): kuralı olmayan
    tedbirli öğrenci her oturumda tedbiriyle yerleşir. Tek kural motoru budur;
    dağıtım, "tek başına" koltuk kapısı (`move_seat`) ve klasik düzen uyarısı
    aynı sözlüğü okur.
    """
    from apps.sinav import services_individual

    rules = PlacementRule.objects.filter(
        Q(session=session) | Q(session__isnull=True),
        student_id__in=student_ids,
    ).select_related("target_room")
    chosen: dict[int, PlacementRule] = {}
    for rule in rules:
        current = chosen.get(rule.student_id)
        if current is None or (current.session_id is None and rule.session_id is not None):
            chosen[rule.student_id] = rule
    for student_id, rule in services_individual.accommodation_rules(student_ids).items():
        chosen.setdefault(student_id, rule)
    return chosen


def _rule_fix_hint(rule: PlacementRule) -> str:
    """Kural hatasında idareciyi kuralın KAYNAĞINA yönlendiren ek (ekran adı)."""
    from apps.sinav import services_individual

    if services_individual.is_accommodation_rule(rule):
        return "Kişiler → BEP ve tedbirler ekranından öğrencinin tedbirini düzeltin."
    return "Yerleştirme Kuralları sekmesinden kuralı düzeltin."


def _previous_seats_map(session: ExamSession, student_ids: list[int]) -> engine.PrevSeats:
    """Öğrencinin en son BAŞKA oturumdaki sırası (önceki oturum farklılığı)."""
    prev: engine.PrevSeats = {}
    rows = (
        SeatAssignment.objects.filter(student_id__in=student_ids)
        .exclude(session=session)
        .order_by("student_id", "-created_at")
        .values_list("student_id", "room_id", "desk_row", "desk_col")
    )
    for student_id, room_id, desk_row, desk_col in rows:
        if student_id not in prev:
            prev[student_id] = (room_id, desk_row, desk_col)
    return prev


def _resolve_rule_pins(
    session: ExamSession,
    pool: list[participants.Participant],
    session_rooms_list: list[engine.RoomSeats],
) -> tuple[list[engine.Placement], list[engine.RoomSeats], list[str]]:
    """Kural pinlerini koltuklara bağlar (deterministik — öğrenci id sıralı).

    Döner: (pinli yerleşimler, kelebeğe kalan salonlar, uyarılar). AYRI_SALON
    hedefi kelebek salon listesinden çıkarılır (salon o öğrenciye ayrılır).
    """
    by_student = {p.student_id: p for p in pool}
    rules = _effective_rules(session, list(by_student))
    if not rules:
        return [], session_rooms_list, []

    warnings: list[str] = []
    rooms_cache: dict[int, engine.RoomSeats] = {r.room_id: r for r in session_rooms_list}
    taken: dict[int, set[tuple[int, int, int]]] = {}
    # "Tek başına" oturan öğrencinin KARDEŞ koltukları: motora hiç verilmez.
    blocked: dict[int, set[tuple[int, int, int]]] = {}

    def _room_seats_by_id(room_id: int, rule: PlacementRule) -> engine.RoomSeats:
        if room_id not in rooms_cache:
            room = ExamRoom.objects.filter(pk=room_id, is_active=True).first()
            if room is None:
                raise ValidationError(
                    "Bir yerleştirme kuralının hedef salonu bulunamadı ya da pasif; "
                    f"{_rule_fix_hint(rule)}"
                )
            rooms_cache[room_id] = _room_seats_for(room)
        return rooms_cache[room_id]

    def _row_order(rs: engine.RoomSeats) -> list[int]:
        """Sıra satırları ODAĞA uzaklığına göre: ilk = ön (öğretmen masası)."""
        ref_row = rs.focus[1]
        return sorted({s.desk_row for s in rs.seats}, key=lambda r: (abs(r - ref_row), r))

    def _block_siblings(rs: engine.RoomSeats, seat: Any, keys: set[Any]) -> None:
        """Sıradaki KARDEŞ koltukları kapatır — "tek başına" oturma kuralı.

        Kardeşler hem `taken`e (başka pin almasın) hem `blocked`a (motor hiç
        görmesin) yazılır. Sahte SeatAssignment ASLA yazılmaz: student FK'sı ve
        ad/no/şube snapshot deseni buna izin vermez.
        """
        kardesler = blocked.setdefault(rs.room_id, set())
        secili = (seat.desk_row, seat.desk_col, seat.slot)
        for other in rs.seats:
            other_key = (other.desk_row, other.desk_col, other.slot)
            if (
                other.desk_row == seat.desk_row
                and other.desk_col == seat.desk_col
                and other_key != secili
            ):
                keys.add(other_key)
                kardesler.add(other_key)

    def _take_seat(
        rs: engine.RoomSeats,
        *,
        preference: str = SeatPreference.NONE,
        solo: bool = False,
    ) -> Any:
        """Kurala uygun ilk BOŞ koltuğu ayırır; `solo` ise sırayı tamamen kapatır.

        Ön/arka ODAK noktasına göredir (`_row_order`) — mobilyasız planda ön =
        en küçük `desk_row`, yani eski `front_only` davranışıyla birebir aynı.
        """
        keys = taken.setdefault(rs.room_id, set())
        rows = _row_order(rs)
        if preference == SeatPreference.FRONT:
            izinli = {rows[0]} if rows else set()
        elif preference == SeatPreference.BACK:
            izinli = {rows[-1]} if rows else set()
        else:
            izinli = set(rows)
        for seat in rs.seats:
            key = (seat.desk_row, seat.desk_col, seat.slot)
            if key in keys or seat.desk_row not in izinli:
                continue
            keys.add(key)
            if solo:
                _block_siblings(rs, seat, keys)
            return seat
        return None

    def _take_exact_seat(rs: engine.RoomSeats, rule: PlacementRule, *, solo: bool) -> Any:
        """BELIRLI_KOLTUK: koordinat üçlüsüyle birebir koltuk (deterministik)."""
        keys = taken.setdefault(rs.room_id, set())
        row, col, slot = rule.target_desk_row, rule.target_desk_col, rule.target_slot
        if row is None or col is None or slot is None:
            # Serializer üçlüyü zorunlu kılar; servisten doğrudan yazılmış eksik kural
            # 500 yerine anlaşılır ret alır.
            raise ValidationError(
                "“Belirli koltuk” kuralında koltuk seçilmemiş; kuralı Kurallar "
                "sekmesinden güncelleyin."
            )
        hedef = (row, col, slot)
        for seat in rs.seats:
            key = (seat.desk_row, seat.desk_col, seat.slot)
            if key != hedef:
                continue
            if key in keys:
                raise ValidationError(
                    "Seçilen koltuk başka bir yerleştirme kuralına verilmiş "
                    f"({_pin_room_text(rs)}, {layout.desk_position_label(hedef[0], hedef[1])})."
                )
            keys.add(key)
            if solo:
                _block_siblings(rs, seat, keys)
            return seat
        raise ValidationError(
            f"Seçilen koltuk salonun planında yok ({_pin_room_text(rs)}, "
            f"{layout.desk_position_label(hedef[0], hedef[1])}, {hedef[2] + 1}. koltuk). "
            "Salon planı kuraldan sonra değişmiş olabilir; kuralı Kurallar sekmesinden güncelleyin."
        )

    preplaced: list[engine.Placement] = []
    separate_room_ids: set[int] = set()

    for student_id in sorted(rules):
        rule = rules[student_id]
        p = by_student[student_id]
        seat = None
        rs: engine.RoomSeats | None = None
        if rule.rule_type == RuleType.HOME_CLASSROOM:
            room = (
                ExamRoom.objects.filter(
                    is_active=True,
                    linked_section__class_level=p.class_level,
                    linked_section__class_section=p.class_section,
                )
                .order_by("id")
                .first()
            )
            if room is None:
                raise ValidationError(
                    f"“Kendi dersliğinde” kuralı: {p.class_level}/{p.class_section} şubesinin "
                    "dersliği tanımlı değil (Salonlar ekranında salonun “Bağlı şube” alanı)."
                )
            rs = _room_seats_by_id(room.pk, rule)
            seat = _take_seat(rs, preference=rule.seat_preference, solo=rule.solo_desk)
        elif rule.rule_type == RuleType.FIXED_SEAT:
            assert rule.target_room_id is not None  # serializer'da doğrulandı
            rs = _room_seats_by_id(rule.target_room_id, rule)
            seat = _take_exact_seat(rs, rule, solo=rule.solo_desk)
        elif rule.rule_type in (RuleType.FIXED_ROOM, RuleType.SEPARATE_ROOM):
            if rule.target_room_id is None:
                # Servis ve serileştirici salonu zorunlu kılar; bozuk kayıt 500 değil ret alır.
                raise ValidationError(
                    f"Bir yerleştirme kuralında salon seçilmemiş; {_rule_fix_hint(rule)}"
                )
            rs = _room_seats_by_id(rule.target_room_id, rule)
            if rule.rule_type == RuleType.SEPARATE_ROOM:
                separate_room_ids.add(rs.room_id)
            seat = _take_seat(rs, preference=rule.seat_preference, solo=rule.solo_desk)
        else:  # FRONT_ROW — oturum salonlarından ön sırada ilk boş koltuk
            for candidate in session_rooms_list:
                seat = _take_seat(candidate, preference=SeatPreference.FRONT, solo=rule.solo_desk)
                if seat is not None:
                    rs = candidate
                    break
            if seat is None:
                raise ValidationError(
                    "“Ön sıra” kuralı için oturum salonlarında boş ön sıra koltuğu kalmadı."
                )
        if seat is None:
            assert rs is not None
            raise ValidationError(
                f"Yerleştirme kuralı için salonda boş koltuk kalmadı ({_pin_room_text(rs)})."
            )
        assert rs is not None
        preplaced.append(engine.Placement(participant=p, room_id=rs.room_id, seat=seat))

    butterfly_rooms = [
        _without_blocked(r, blocked.get(r.room_id, set()))
        for r in session_rooms_list
        if r.room_id not in separate_room_ids
    ]
    removed = {r.room_id for r in session_rooms_list} & separate_room_ids
    for room_id in sorted(removed):
        warnings.append(
            f"{_pin_room_text(rooms_cache[room_id])} “Ayrı salon” kuralıyla ayrıldı; "
            "kelebek dağıtımına katılmadı."
        )
    bloke_sayisi = sum(len(v) for v in blocked.values())
    if bloke_sayisi:
        warnings.append(
            f"Tek başına oturma kuralı {bloke_sayisi} koltuğu kapattı; "
            "salon kapasitesi o kadar azaldı."
        )
    return preplaced, butterfly_rooms, warnings


def _pin_room_text(rs: engine.RoomSeats) -> str:
    """Kural hata/uyarı metnindeki salon adı (kimlik DEĞİL — docs/sozluk.md)."""
    return f"“{rs.label}”" if rs.label else "salon"


def _without_blocked(
    rs: engine.RoomSeats, blocked_keys: set[tuple[int, int, int]]
) -> engine.RoomSeats:
    """Bloke koltukları motor girdisinden düşer (focus ve ad KORUNUR)."""
    if not blocked_keys:
        return rs
    return engine.RoomSeats(
        room_id=rs.room_id,
        seats=tuple(s for s in rs.seats if (s.desk_row, s.desk_col, s.slot) not in blocked_keys),
        focus=rs.focus,
        label=rs.label,
    )


# ---------------------------------------------------------------------------
# Yoklama — sınava girmeyen öğrenci takibi (Tur 245)
# ---------------------------------------------------------------------------
def _ensure_attendance_open(session: ExamSession) -> None:
    """Yoklama yalnız ONAYLI/ARŞİV oturumda işlenir (yerleşim kesin olmalı)."""
    if session.status not in (ExamSessionStatus.APPROVED, ExamSessionStatus.ARCHIVED):
        raise ValidationError(
            f"Oturum '{ExamSessionStatus(session.status).label}' durumunda; "
            "yoklama yalnız onaylanmış oturumda işlenir."
        )
    if session.anonymized_at is not None:
        # F27 (F8'de gelir): snapshot'lar anonim — yeni kişisel kayıt açılamaz.
        raise ValidationError("Oturum arşiv saklama süresi sonunda anonimleştirilmiş.")


@transaction.atomic
def mark_absent(
    session: ExamSession,
    *,
    seat_assignment_id: int,
    excuse_status: str = ExcuseStatus.PENDING,
    note: str = "",
) -> ExamAttendanceRecord:
    """Öğrenciyi sınava GİRMEDİ olarak işaretler (snapshot assignment'tan).

    Referans noktası SeatAssignment'tır — oturumun fiili listesi odur;
    katılımcı yeniden çözülmez. Hata mesajları ad içermez (okul no — KVKK).
    """
    _ensure_attendance_open(session)
    assignment = SeatAssignment.objects.filter(pk=seat_assignment_id, session=session).first()
    if assignment is None:
        raise ValidationError("Yerleşim kaydı bu oturumda bulunamadı.")
    if ExamAttendanceRecord.objects.filter(session=session, student=assignment.student).exists():
        raise ValidationError(
            f"Okul No {assignment.student_number} bu oturumda zaten girmedi olarak işaretli."
        )
    if excuse_status not in ExcuseStatus.values:
        raise ValidationError(f"Geçersiz mazeret durumu: {excuse_status!r}.")
    record: ExamAttendanceRecord = ExamAttendanceRecord.objects.create(
        session=session,
        student=assignment.student,
        full_name=assignment.full_name,
        student_number=assignment.student_number,
        class_label=assignment.class_label,
        room=assignment.room,
        seat_no=assignment.seat_no,
        excuse_status=excuse_status,
        note=note.strip(),
    )
    return record


def update_attendance_record(record: ExamAttendanceRecord, **fields: Any) -> ExamAttendanceRecord:
    """Mazeret durumu/notu günceller — ARŞİVDE DE açık (belge sonradan gelir).

    Anonim oturumda KAPALI: F27 notu sildikten sonra buradan yeniden kişisel
    bağlam yazılabilseydi geri dönüşsüzlük delinirdi (OYS'de bilinen açık).
    """
    if record.session.anonymized_at is not None:
        raise ValidationError("Oturum arşiv saklama süresi sonunda anonimleştirilmiş.")
    if "excuse_status" in fields:
        status = fields["excuse_status"]
        if status not in ExcuseStatus.values:
            raise ValidationError(f"Geçersiz mazeret durumu: {status!r}.")
        record.excuse_status = status
    if "note" in fields:
        record.note = str(fields["note"] or "").strip()
    record.save(update_fields=["excuse_status", "note", "updated_at"])
    return record


def unmark_absent(record: ExamAttendanceRecord) -> None:
    """Yanlış işaretleme telafisi — soft-delete (iz kalır). Anonim oturumda kapalı."""
    if record.session.anonymized_at is not None:
        raise ValidationError("Oturum arşiv saklama süresi sonunda anonimleştirilmiş.")
    record.delete()


# ===========================================================================
# F27 (F8) — arşiv saklama süresi + anonimleştirme (KVKK veri minimizasyonu;
# OYS Tur 246'dan UYARLA — Celery beat yerine açılışta aday + onaylı tetik, K14)
# ===========================================================================

#: Arşiv oturum snapshot'larının saklama süresi — SINAV TARİHİNDEN itibaren
#: 2 ders yılı (≈730 gün; OYS Tur 246 kullanıcı kararı). Eksen `exam_date`tir:
#: `archived_at` alanı OYS'de de yoktur, arşivlenme zamanı tutulmaz.
EXAM_ARCHIVE_RETENTION_DAYS = 730

#: Anonim satır işareti (OYS ile birebir aynı em-dash; serializer ve evrak
#: bu değeri olduğu gibi basar — rapor zinciri kırılmaz).
ANONYMIZED_MARK = "—"


@transaction.atomic
def anonymize_exam_session(session: ExamSession) -> dict[str, int]:
    """ARŞİV oturumun kişisel verili snapshot'larını anonimleştirir (F27).

    Geri dönüşsüz: ad/no "—" olur, öğrenci/öğretmen FK'ları koparılır, yoklama
    notu (belge no/tarih) silinir; sayısal düzen (koltuk/salon/çakışma grubu/
    sınıf etiketi) İSTATİSTİK arşivi olarak korunur — evrak yeniden basımı
    KIRILMAZ (F8 kapısı). Soft-silinmiş satırlar DAHİL (`all_objects` — KVKK
    tam minimizasyon). Oturum-kapsamlı yerleştirme kurallarının öğrenci bağı da
    koparılır (kategori KVKK md. 6'ya işaret eder; öznesiz kategori kişisel veri
    değildir).

    KS eki (OYS `kvkk_media_scope.PURGE_PENDING`de beyan edilen açık kalemin
    kapanışı): kitapçık ZIP'leri başlıklarında ad/no taşır, soru PDF'lerinin
    saklanması sınav güvenliği gereği istenmez — iki modelin dosyaları silinir,
    satırlar (durum/manifest/sayım) kalır. Bireysel soru dosyaları (20.09.2026)
    satırıyla birlikte KATI silinir — satır öğrenci bağından ibarettir.
    """
    if session.status != ExamSessionStatus.ARCHIVED:
        raise ValidationError("Yalnız ARŞİV oturum anonimleştirilebilir.")
    if session.anonymized_at is not None:
        raise ValidationError("Oturum zaten anonimleştirilmiş.")

    # Dosya silme diske çıkar; işlem geri sarılırsa dosya da yerinde kalsın
    # diye storage çağrıları COMMIT SONRASINA ertelenir.
    files: list[tuple[Storage, str]] = []
    for field in (
        *(run.file for run in BookletRun.all_objects.filter(session=session)),
        *(doc.file for doc in QuestionDocument.all_objects.filter(session_course__session=session)),
    ):
        if field and field.name:
            files.append((field.storage, field.name))
    counts = {
        # Ayrışma anahtarı da BOŞALIR: anonim arşivde kuralın yeniden
        # doğrulanması gerekmez, R8 sayıları `distribution_params`ta durur.
        "seat_assignments": SeatAssignment.all_objects.filter(session=session).update(
            full_name=ANONYMIZED_MARK,
            student_number=ANONYMIZED_MARK,
            student=None,
            separation_key="",
        ),
        "attendance_records": ExamAttendanceRecord.all_objects.filter(session=session).update(
            full_name=ANONYMIZED_MARK, student_number=ANONYMIZED_MARK, note="", student=None
        ),
        "proctor_assignments": ProctorAssignment.all_objects.filter(session=session).update(
            teacher_name=ANONYMIZED_MARK, teacher=None
        ),
        "placement_rules": PlacementRule.all_objects.filter(session=session).update(student=None),
        # Bireysel soru dosyası satırının TEK içeriği öğrenci bağıdır: bağı koparmak
        # yerine satır + dosya KATI silinir (dosya silme yine commit sonrasına kalır).
        "individual_questions": services_individual.purge_session(session),
        "deleted_files": len(files),
    }
    BookletRun.all_objects.filter(session=session).update(file="")
    QuestionDocument.all_objects.filter(session_course__session=session).update(file="")
    session.anonymized_at = timezone.now()
    session.save(update_fields=["anonymized_at", "updated_at"])

    def _delete_files() -> None:
        for storage, name in files:
            if storage.exists(name):
                storage.delete(name)

    transaction.on_commit(_delete_files)
    return counts


def expired_archive_candidates(
    *, retention_days: int = EXAM_ARCHIVE_RETENTION_DAYS
) -> list[ExamSession]:
    """Saklama süresi dolan (ve henüz anonimleşmemiş) ARŞİV oturumları listeler.

    Açılışta FE bu listeyle kullanıcıyı uyarır (K14); tetik ayrı ve onaylıdır.
    """
    cutoff = timezone.localdate() - timedelta(days=retention_days)
    return list(
        ExamSession.objects.filter(
            status=ExamSessionStatus.ARCHIVED, anonymized_at__isnull=True, exam_date__lt=cutoff
        ).order_by("exam_date")
    )


def anonymize_expired_exam_archives(
    *,
    session_ids: list[int] | None = None,
    retention_days: int = EXAM_ARCHIVE_RETENTION_DAYS,
) -> list[int]:
    """Süresi dolan ARŞİV oturumları anonimleştirir; işlenen id'leri döndürür.

    `session_ids` verilirse YALNIZ o oturumlar işlenir ve her biri aday listesinde
    olmak ZORUNDADIR — aday olmayan bir id tüm isteği düşürür (risk #9: onay
    diyaloğu + aday listesi olmadan tetik yok). Verilmezse tüm adaylar işlenir.
    """
    candidates = expired_archive_candidates(retention_days=retention_days)
    if session_ids is not None:
        by_id = {session.pk: session for session in candidates}
        unknown = [pk for pk in session_ids if pk not in by_id]
        if unknown:
            raise ValidationError(
                "Seçilen oturumlardan bazıları anonimleştirme adayı değil "
                f"(id: {', '.join(str(pk) for pk in sorted(unknown))}). Listeyi yenileyin."
            )
        candidates = [by_id[pk] for pk in session_ids]
    done: list[int] = []
    for session in candidates:
        counts = anonymize_exam_session(session)
        # KVKK: günlükte oturum adı/sayılar var, öğrenci adı asla.
        logger.info("Oturum %s anonimleştirildi: %s", session.pk, counts)
        done.append(session.pk)
    return done


# ===========================================================================
# F4 — sınav evrakı (rapor tasarım sistemi + R1-R5 + R7-R9; tasarım §9)
# ===========================================================================

#: Geçerli rapor kodları (URL parçası; R10 = kitapçık, F5'te ayrı uç).
#: 30.08.2026 sadeleştirmesi: r2/r2k/r3/r9 KALDIRILDI — salon evrakı tek belgede
#: birleşti (reports.py modül açıklaması). Kalan kodlar korundu.
REPORT_CODES: tuple[str, ...] = ("r1", "r4", "r5", "r6", "r7", "r8")

#: Salon filtresi yalnız salon bazlı çıktılarda anlamlı.
_ROOM_SCOPED_CODES: frozenset[str] = frozenset({"r1", "r7"})

#: Evrak üretimine açık oturum durumları (ARŞİV dahil — yeniden basım).
_REPORTABLE_STATUSES: tuple[str, ...] = (
    ExamSessionStatus.DISTRIBUTED,
    ExamSessionStatus.APPROVED,
    ExamSessionStatus.ARCHIVED,
)

_PDF_MIME = "application/pdf"
_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass(frozen=True)
class ReportFile:
    """Üretilmiş tek evrak — uç bunu indirme yanıtına çevirir."""

    filename: str
    content_type: str
    content: bytes


def _report_header(session: ExamSession) -> reports.ReportHeader:
    """Ortak üst bant — okul adı yerel yapılandırmadan (OYS core köprüsü yerine)."""
    return reports.ReportHeader(
        school_name=SchoolConfig.load().school_name,
        year_label=session.semester.school_year.name,
        semester_label=session.semester.name,
        exam_name=session.name,
        exam_date=session.exam_date.strftime("%d.%m.%Y"),
        start_time=session.start_time.strftime("%H:%M"),
        generated_at=timezone.localtime().strftime("%d.%m.%Y %H:%M"),
        duration_label=_session_duration_label(session),
    )


def _group_durations(session: ExamSession) -> dict[str, int]:
    """Çakışma grubu anahtarı → sınav süresi (dk): ders bazlı süre oturum süresini ezer."""
    durations: dict[str, int] = {}
    for sc in ExamSessionCourse.objects.filter(session=session):
        if sc.level is None and not sc.shared_booklet:
            continue  # bozuk satır; anahtarı üretilemez
        key = _session_course_group_key(sc)
        durations.setdefault(key, int(sc.duration_minutes or session.duration_minutes))
    return durations


def _session_duration_label(session: ExamSession) -> str:
    """Üst bant süre künyesi: tek süre "40 dk"; dersler farklıysa "derse göre 40-60 dk"."""
    values = set(_group_durations(session).values()) or {int(session.duration_minutes)}
    if len(values) == 1:
        return reports.duration_label(next(iter(values)))
    return f"derse göre {min(values)}-{max(values)} dk"


def render_room_layout_pdf(room: ExamRoom) -> ReportFile:
    """Oturumdan bağımsız BOŞ salon yerleşim planı.

    Sınav öncesi dersliğin fiziken hazırlanması için kapıya asılır: sıra
    dizilimi + koltuk numaraları + demirbaş; ÖĞRENCİ VERİSİ İÇERMEZ (kişisel
    veri yok). build_room_kroki R1'in fotoğraflı planıyla aynı grid kimliğini
    kullanır ve yalnız koltuk numarasını basar (satırlara bakmaz).
    """
    plan = layout.validate_layout_plan(room.layout_plan)
    sheet = reports.RoomSheet(
        room_name=room.name,
        block=room.block,
        plan=plan,
        numbering_scheme=room.numbering_scheme,
        rows=(),
    )
    context: dict[str, object] = {
        # base.html @page footer'ı header.* okur — üç anahtar da zorunlu
        # (exam_name boş string = sağ alt slot boş kalır).
        "header": {
            "school_name": SchoolConfig.load().school_name,
            "generated_at": timezone.localtime().strftime("%d.%m.%Y %H:%M"),
            "exam_name": "",
        },
        "room": reports.build_room_kroki(sheet, box_height_px=reports.KROKI_BOX_LAYOUT_PX),
    }
    return ReportFile(
        filename=f"salon_yerlesim_plani_{room.pk}.pdf",
        content_type=_PDF_MIME,
        content=reports.render_pdf("sinav/reports/room_layout.html", context),
    )


def _seat_rows(session: ExamSession, *, room_id: int | None = None) -> list[reports.SeatRow]:
    """Yerleşim snapshot'larını saf rapor satırlarına çevirir (ders adı çözülü)."""
    qs = (
        SeatAssignment.objects.filter(session=session)
        .select_related("room")
        .order_by("room__name", "seat_no")
    )
    if room_id is not None:
        qs = qs.filter(room_id=room_id)
    assignments = list(qs)
    course_names = _seat_course_names({a.conflict_group for a in assignments})
    plain_names: dict[int, str] = ders_selectors.course_names_by_ids(
        {int(a.conflict_group.split(":", 1)[0]) for a in assignments}
    )
    durations = _group_durations(session)
    return [
        reports.SeatRow(
            full_name=a.full_name,
            student_number=a.student_number,
            class_label=a.class_label,
            room_name=a.room.name,
            seat_no=a.seat_no,
            desk_row=a.desk_row,
            desk_col=a.desk_col,
            slot=a.slot,
            course_name=course_names.get(a.conflict_group, ""),
            status=a.status,
            duration_minutes=durations.get(a.conflict_group),
            course_plain=plain_names.get(int(a.conflict_group.split(":", 1)[0]), ""),
            student_id=a.student_id,
        )
        for a in assignments
    ]


def _seat_course_names(group_keys: set[str]) -> dict[str, str]:
    """Çakışma grubu anahtarı → evrakta basılacak ders adı.

    Yalın ders adı yeter (sayfa bütçesi ölçümleri yalın ada göre — tasarım §9);
    ama AYNI ders oturumda birden çok seviyedeyse (Coğrafya 9 + Coğrafya 10 aynı
    salonda) ad seviyeyle ayrışır. Aksi hâlde R1/R4/R7 iki kitapçık grubunu
    "Coğrafya (40)" diye BİRLEŞTİRİR ve gözetmen hangi öğrencinin hangi kitapçığı
    alacağını göremez (18.09.2026 evrak bulgusu). "Aynı kitapçık" grubunda
    ("<id>:*") seviye anahtarda yoktur ve zaten tek kitapçık dağıtılır.
    """
    course_ids = {int(key.split(":", 1)[0]) for key in group_keys}
    names: dict[int, str] = ders_selectors.course_names_by_ids(course_ids)
    levels_by_course: dict[int, set[str]] = {}
    for key in group_keys:
        cid_raw, level = key.split(":", 1)
        levels_by_course.setdefault(int(cid_raw), set()).add(level)
    labels: dict[str, str] = {}
    for key in group_keys:
        cid_raw, level = key.split(":", 1)
        cid = int(cid_raw)
        name = names.get(cid, "")
        if name and level != participants.SHARED_LEVEL_KEY and len(levels_by_course[cid]) > 1:
            name = session_course_label(name, int(level), shared_booklet=False)
        labels[key] = name
    return labels


def _room_sheets(
    session: ExamSession, rows: list[reports.SeatRow], *, room_id: int | None = None
) -> list[reports.RoomSheet]:
    """R1 kroki girdileri — YERLEŞİM ALMIŞ salonlar, ada göre.

    Kaynak `ExamSessionRoom` DEĞİL `SeatAssignment`'tır (18.09.2026 bulgusu A1):
    klasik düzende (kendi dersliğinde) oturumun salon listesi BOŞTUR ve kural
    pini öğrenciyi oturum listesinde olmayan bir salona koyabilir — ikisinde de
    salon evrakı basılmalıdır; eskiden o salonlar için kroki + yoklama hiç
    üretilmiyordu. `room_occupancy` aynı kaynağı kullanır. Silinmiş salon da
    girer: arşivden yeniden basım, salon sonradan kaldırılsa bile kırılmaz.
    """
    sheets: list[reports.RoomSheet] = []
    for room in _seated_rooms(session, include_deleted=True):
        if room_id is not None and room.pk != room_id:
            continue
        room_rows = tuple(r for r in rows if r.room_name == room.name)
        if not room_rows:
            continue
        sheets.append(
            reports.RoomSheet(
                room_name=room.name,
                block=room.block,
                plan=layout.validate_layout_plan(room.layout_plan),
                numbering_scheme=room.numbering_scheme,
                rows=room_rows,
            )
        )
    return sheets


def render_session_report(
    session: ExamSession, code: str, *, room_id: int | None = None
) -> ReportFile:
    """Oturum evrakını üretir (R1/R4-R8; senkron — çıktılar küçük).

    Ön koşul: dağıtım yapılmış olmalı (DAĞITILDI/ONAYLANDI/ARŞİV — arşivden
    yeniden basım açık). Hata metinlerinde öğrenci adı ASLA (KVKK kuralı).
    """
    if code not in REPORT_CODES:
        raise ValidationError("Bilinmeyen rapor kodu.")
    if session.status not in _REPORTABLE_STATUSES:
        raise ValidationError("Önce dağıtım yapın — sınav evrakı yerleşimden üretilir.")
    if code == "r6":
        if not session.proctors_enabled:
            raise ValidationError("Gözetmen modülü bu oturumda kapalı (K2); R6 üretilemez.")
        if not ProctorAssignment.objects.filter(session=session).exists():
            raise ValidationError("Görevlendirme yapılmamış; önce gözetmen atayın.")
    if room_id is not None:
        if code not in _ROOM_SCOPED_CODES:
            raise ValidationError(
                "Salon filtresi yalnız salon bazlı evrakta (R1 salon evrakı / R7 tutanak) geçerli."
            )
        # Denetim yerleşimden: klasik düzende ve oturum listesi dışına pinlenen
        # kuralda salon `ExamSessionRoom`'da yoktur ama evrakı basılmalıdır (A1).
        if not SeatAssignment.objects.filter(session=session, room_id=room_id).exists():
            raise ValidationError("Bu salonda bu oturuma ait yerleşim yok.")

    rows = _seat_rows(session, room_id=room_id)
    if not rows:
        raise ValidationError("Oturumda yerleşim yok.")

    header = _report_header(session)
    title, stem = reports.REPORT_TITLES[code]
    if code == "r5":
        return ReportFile(
            filename=f"{stem}_oturum_{session.pk}.xlsx",
            content_type=_XLSX_MIME,
            content=reports.build_r5_workbook(header, rows),
        )

    context: dict[str, object] = {"header": header, "title": title}
    if code == "r1":
        # Birleşik salon evrakı: fotoğraflı oturma planı + yoklama/imza (yaprak 1),
        # künye + gözetmen işlemleri + sayım + teslim (yaprak 2) — 19.09.2026.
        from apps.okul.services import photos as photo_service

        template = "r1_salon_evraki.html"
        context["sheets"] = reports.build_room_documents(
            _room_sheets(session, rows, room_id=room_id),
            proctor_names=_proctor_names_by_room(session),
            photos=photo_service.photo_data_uris(
                {r.student_id for r in rows if r.student_id is not None}
            ),
        )
    elif code == "r4":
        template = "r4_announcement.html"
        context["sheets"] = reports.build_announcements(rows)
    elif code == "r6":
        from shared.letterhead import letterhead_context

        template = "r6_assignment.html"
        context["duty"] = reports.build_assignment_context(_proctor_rows(session))
        # Görevlendirme ve tebliğ resmî yazışmadır: okul adı bandı yerine T.C. /
        # kurum / birim anteti; UYGUNDUR bloğu müdürün adını basar (01.10.2026).
        config = SchoolConfig.load()
        context["letterhead"] = letterhead_context(
            school_name=config.school_name,
            district=config.district,
            principal_name=config.principal_name,
        )
    elif code == "r7":
        template = "r7_tutanak.html"
        context["sheets"] = reports.build_tutanak_sheets(
            rows, proctor_names=_proctor_names_by_room(session)
        )
    else:  # r8
        template = "r8_validation.html"
        context["report"] = _validation_report_context(session, rows)
        # Onay bloğu (UYGUNDUR) müdürün adını basar; boşsa "Ad Soyad / İmza".
        context["principal_name"] = SchoolConfig.load().principal_name

    return ReportFile(
        filename=f"{stem}_oturum_{session.pk}.pdf",
        content_type=_PDF_MIME,
        content=reports.render_pdf(f"sinav/reports/{template}", context),
    )


def _proctor_rows(session: ExamSession) -> list[reports.ProctorRow]:
    """Görevlendirme snapshot'larını saf R6 satırlarına çevirir (booklet deseni)."""
    return [
        reports.ProctorRow(
            teacher_name=a.teacher_name,
            role=a.role,
            role_label=a.get_role_display(),
            room_name=a.room.name if a.room is not None else "",
        )
        for a in ProctorAssignment.objects.filter(session=session).select_related("room")
    ]


def _proctor_names_by_room(session: ExamSession) -> dict[str, str]:
    """Salon adı → görevli ad(lar)ı — salon evrakı (R1) künyesi ve tutanak (R7) için.

    Salon başına tek gözetmen beklenir (Tur 235 sonrası); join mekanik olarak
    çok-adlı eski kayıtları da kaldırır. Gözetmen modülü kapalıysa boş döner —
    R9 elle yazım modunda kalır (K2). Sıralama düz alanlarda (salon adı/rol);
    ad şifreli — ada dayalı ORM sıralaması yazılmaz (TB3).
    """
    if not session.proctors_enabled:
        return {}
    names: dict[str, list[str]] = {}
    rows = (
        ProctorAssignment.objects.filter(session=session, room__isnull=False)
        .select_related("room")
        .order_by("room__name", "role", "id")
    )
    for assignment in rows:
        assert assignment.room is not None  # filtre garantisi
        names.setdefault(assignment.room.name, []).append(assignment.teacher_name)
    return {room: ", ".join(people) for room, people in names.items()}


def _validation_report_context(
    session: ExamSession, rows: list[reports.SeatRow]
) -> dict[str, object]:
    """R8 bağlamı: bağımsız doğrulayıcı + dağıtım parametreleri (ders adlı)."""
    report = seating_report(session)
    params = dict(session.distribution_params)
    # Çakışma grubu anahtarları ortak yardımcıyla etikete çözülür.
    group_labels = conflict_group_labels(set(report.min_same_group_distance))
    proximity = str(params.get("proximity_mode") or ProximityMode.STANDARD)
    return reports.build_validation_context(
        is_valid=report.is_valid,
        hard_violations=report.hard_violations,
        acceptable=report.acceptable,
        # Onay anının kalıcı kaydı (yeniden açmada sıfırlanır) — R8 hükmü buna göre.
        accepted_violations=session.approved_violation_count,
        first_ring_pairs=report.first_ring_same_group_pairs,
        min_distances=report.min_same_group_distance,
        proximity_score=report.proximity_score,
        cross_section_pairs=report.cross_group_same_section_first_ring_pairs,
        occupancy=room_occupancy(session),
        params={
            **params,
            "layout_mode_label": LayoutMode(session.layout_mode).label,
            # "Kendi dersliğinde" düzeninde karıştırma yoktur: motor numarayı hep 0
            # yazar, katı dağıtım ve dönüşümlü oturma da uygulanmaz. Şablon bu
            # satırları yalnız kelebek düzeninde basar (anlamsız "0" basılmasın).
            "shuffled": session.layout_mode == LayoutMode.BUTTERFLY,
            "seed": params.get("seed", "—"),
            # Alanı olmayan eski dağıtımda satır basılmaz (şablon boş değeri atlar).
            "engine_version": params.get("engine_version") or "",
            "strict": bool(params.get("strict", False)),
            "checkerboard": bool(params.get("checkerboard", False)),
            "placed": params.get("placed", len(rows)),
            "pinned": params.get("pinned", 0),
            # Kız/erkek ayrışması: R8'e YALNIZ kuralın adı girer (ihlaller zaten
            # ihlal listesinde). Cinsiyet, sayım ya da öğrenci işareti BASILMAZ.
            "separation_label": SeparationMode(
                str(params.get("separation_mode") or SeparationMode.NONE)
            ).label,
            # Şube dağılımı (25.10.2026): kipin ADI. Anahtarı olmayan eski dağıtım
            # "bir arada" yapılmıştır (kip yokken motorun tek davranışı buydu).
            "section_spread_label": SectionSpreadMode(
                str(params.get("section_spread") or SectionSpreadMode.TOGETHER)
            ).label,
            # Yakınlık önceliği (06.11.2026): kipin ADI. Anahtarı olmayan eski dağıtım
            # bütün komşu sıralarla yapılmıştır (kip yokken motorun tek davranışı).
            "proximity_label": ProximityMode(proximity).label,
            "proximity_closest": proximity == ProximityMode.CLOSEST,
        },
        group_labels=group_labels,
        # Motorun sıra başına çakışma satırı basılmaz: ihlalin dağıtım anındaki
        # kopyasıdır (güncel hâli üstteki listede; elle düzeltmeden sonra bayatlar) ve bu
        # bölümün başlığı "kural ihlali değildir" der. Cinsiyeti bilinmeyen öğrenci uyarısı
        # da basılmaz: R8'e kız/erkek kuralından yalnız adı girer. Kayıttaki uyarı silinmez;
        # sayı Yerleşim sekmesinde görünür.
        warnings=[
            str(w)
            for w in params.get("warnings", [])
            if not str(w).endswith(
                (
                    engine.DESK_CONFLICT_WARNING_TAIL,
                    engine.LEGACY_DESK_CONFLICT_WARNING_TAIL,
                    UNKNOWN_GENDER_WARNING_TAIL,
                )
            )
        ],
    )


def render_session_reports_zip(session: ExamSession) -> ReportFile:
    """Tüm evrakı tek ZIP'te üretir (Evrak paneli "tümünü indir").

    R10 kitapçıkları HARİÇ — onlar F5'te kendi ZIP'inde. R6 yalnız gözetmen
    modülü açık + görevlendirme varken pakete girer (K2 — koşulu sağlamayan
    r6 sessizce dışarıda kalır, hata değil).
    """
    r6_available = (
        session.proctors_enabled and ProctorAssignment.objects.filter(session=session).exists()
    )
    codes = [code for code in REPORT_CODES if code != "r6" or r6_available]
    files = [
        (rf.filename, rf.content) for rf in (render_session_report(session, code) for code in codes)
    ]
    return ReportFile(
        filename=f"sinav_evraki_oturum_{session.pk}.zip",
        content_type="application/zip",
        content=reports.reports_zip(files),
    )


# ===========================================================================
# F5 — soru dosyası + kitapçık üretimi (R10; OYS T7'den UYARLA, senkron)
# ===========================================================================


def upload_question_document(
    sc: ExamSessionCourse,
    *,
    file_bytes: bytes,
    score_mode: str = ScoreMode.SINGLE_BOX,
    question_count: int | None = None,
) -> QuestionDocument:
    """Oturum dersine soru PDF'i yükler; mevcut canlı dosya kapatılır (iz kalır).

    Doğrulama: PDF magic bytes + boyut + sayfa sayısı (pypdf açabilmeli) +
    her sayfa A4 DİKEY ±6pt (`question_pdf.validate_question_pdf`). Oturum
    ONAYLANDI/ARŞİV ise yükleme reddedilir.
    """
    import hashlib

    from django.core.files.base import ContentFile

    if sc.session.status in (ExamSessionStatus.APPROVED, ExamSessionStatus.ARCHIVED):
        raise ValidationError("Onaylı/arşiv oturumda soru dosyası değiştirilemez.")
    if sc.shared_booklet:
        # K7 aynı kitapçık: dersin tüm seviyeleri tek dosya kullanır — kardeş
        # satırda canlı dosya varsa ikinci yükleme reddedilir. Arayüz bu
        # satırları tek satırda birleştirir (SorularPaneli); mesaj yine de
        # çıkış yolunu söyler (taslağa al → işareti kaldır).
        sibling_doc = (
            QuestionDocument.objects.filter(
                session_course__session=sc.session,
                session_course__course=sc.course,
                session_course__deleted_at__isnull=True,
            )
            .exclude(session_course=sc)
            .select_related("session_course")
            .first()
        )
        if sibling_doc is not None:
            carrier_level = sibling_doc.session_course.level
            carrier_label = (
                ders_services.level_label(carrier_level) if carrier_level is not None else "diğer"
            )
            raise ValidationError(
                f"'{sc.course.name}' dersi bu oturumda '{SHARED_BOOKLET_SUFFIX}' olarak "
                f"işaretli: tek soru dosyası yeter ve dosya {carrier_label} satırında zaten "
                "yüklü. Seviyeler farklı sorular çözecekse oturumu taslağa alıp Ders ve "
                "Katılımcılar adımında bu işareti kaldırın, sonra yeniden dağıtın."
            )
    # PDF imzası + boyut + A4 dikey denetimi bireysel soru dosyasıyla ORTAKTIR.
    page_count = question_pdf.validate_question_pdf(
        file_bytes, score_mode=score_mode, question_count=question_count
    )
    paper_format = question_pdf.paper_format(file_bytes)

    with transaction.atomic():
        _retire_question_documents(sc)
        doc = QuestionDocument(
            session_course=sc,
            page_count=page_count,
            sha256=hashlib.sha256(file_bytes).hexdigest(),
            score_mode=score_mode,
            question_count=question_count if score_mode == ScoreMode.QUESTION_TABLE else None,
            paper_format=paper_format,
        )
        doc.file.save(f"soru_{sc.pk}.pdf", ContentFile(file_bytes), save=False)
        doc.save()
    return doc


def _retire_question_documents(sc: ExamSessionCourse) -> int:
    """Satırın canlı soru dosyalarını kapatır: satır soft-delete (iz kalır), DOSYA silinir.

    Sınav öncesi gizlilik (A6, 18.09.2026): eskiden değiştirilen/kaldırılan her
    soru PDF'i `MEDIA_ROOT`'ta kalıyordu — dosya yalnız arşiv anonimleştirmesinde
    siliniyordu. İz (sayfa sayısı, sha256, zaman damgası) satırda durur; içerik
    durmaz. Silme `transaction.on_commit`e ertelenir: işlem geri sarılırsa dosya
    yerinde kalır (anonimleştirme deseni). Çağıran `transaction.atomic` içindedir.
    """
    docs = list(QuestionDocument.objects.filter(session_course=sc))
    files: list[tuple[Storage, str]] = [
        (doc.file.storage, doc.file.name) for doc in docs if doc.file and doc.file.name
    ]
    if not docs:
        return 0
    QuestionDocument.objects.filter(pk__in=[doc.pk for doc in docs]).update(
        deleted_at=timezone.now(), file=""
    )

    def _delete_files() -> None:
        for storage, name in files:
            if storage.exists(name):
                storage.delete(name)

    transaction.on_commit(_delete_files)
    return len(docs)


@transaction.atomic
def remove_question_document(sc: ExamSessionCourse) -> bool:
    """Oturum dersinin soru dosyasını kaldırır — yükleme ile AYNI durum kapısı.

    Eskiden view `doc.delete()`'i doğrudan çağırıyordu: onaylı/arşiv oturumda
    yükleme reddedilirken silme serbestti ve silinen dosya kitapçık yeniden
    basımını düşürüyordu (A6). Dosya yoksa False döner (idempotent DELETE).
    """
    if sc.session.status in (ExamSessionStatus.APPROVED, ExamSessionStatus.ARCHIVED):
        raise ValidationError("Onaylı/arşiv oturumda soru dosyası değiştirilemez.")
    return _retire_question_documents(sc) > 0


def _session_info(session: ExamSession) -> booklet.SessionInfo:
    """Başlık üst bloğu — okul/il/ilçe yerel yapılandırmadan (core köprüsü yerine)."""
    config = SchoolConfig.load()
    return booklet.SessionInfo(
        school_name=config.school_name,
        year_label=session.semester.school_year.name,
        semester_label=session.semester.name,
        exam_name=session.name,
        exam_date=session.exam_date.strftime("%d.%m.%Y"),
        district=config.district,
        province=config.province,
    )


def _session_course_group_key(sc: ExamSessionCourse) -> str:
    """Satırın çakışma grubu anahtarı — participants ile tek doğruluk kaynağı."""
    if sc.shared_booklet:
        # Ortak kitapçıkta seviye anahtara girmez ("<course_id>:*").
        return participants.conflict_group_key(sc.course_id, 0, shared_booklet=True)
    if sc.level is None:
        # Servis katmanı seviyeyi ekleme anında zorunlu kılar — None bozuk satırdır.
        raise ValidationError("Oturum dersinin seviyesi eksik; dersi çıkarıp yeniden ekleyin.")
    return participants.conflict_group_key(sc.course_id, sc.level)


def _course_docs(session: ExamSession) -> dict[str, booklet.CourseDoc]:
    """Oturum derslerinin soru dosyaları: çakışma grubu anahtarı → CourseDoc.

    OYS Tur 241 (talep 9b): anahtar course_id DEĞİL grup anahtarıdır — aynı
    dersin 9. ve 10. sınıf satırları FARKLI soru dosyası taşır; eski anahtar
    seviyeleri sessizce ezerdi.
    """
    docs: dict[str, booklet.CourseDoc] = {}
    rows = QuestionDocument.objects.filter(
        session_course__session=session, session_course__deleted_at__isnull=True
    ).select_related("session_course__course")
    for qd in rows:
        sc = qd.session_course
        key = _session_course_group_key(sc)
        with qd.file.open("rb") as fh:
            pdf_bytes = fh.read()
        docs[key] = booklet.CourseDoc(
            group_key=key,
            course_name=_band_course_name(sc),
            pdf_bytes=pdf_bytes,
            score_mode=qd.score_mode,
            question_count=qd.question_count,
            # Biçim dosyadan yeniden tanınır (22.10.2026): `paper_format` yalnız gösterimdir.
            oyss_paper=oyss_paper.detect(pdf_bytes),
        )
    return docs


def _band_course_name(sc: ExamSessionCourse) -> str:
    """Kitapçık bandındaki ders adı — ders dosyası ve bireysel dosya AYNI kaynaktan.

    Tek yardımcı bilinçli: bireysel soru dosyasının bandı öğrencinin grubundaki
    öteki kitapçıklarla HARFİ HARFİNE aynı adı taşımalıdır (ayrıştıran işaret yok).
    """
    return session_course_label(sc.course.name, sc.level, shared_booklet=sc.shared_booklet)


def _band_course_names(session: ExamSession) -> dict[str, str]:
    """Çakışma grubu anahtarı → bant ders adı (soru dosyası yüklenmemiş gruplar DAHİL)."""
    names: dict[str, str] = {}
    for sc in ExamSessionCourse.objects.filter(session=session).select_related("course"):
        if sc.level is None and not sc.shared_booklet:
            continue  # bozuk satır; anahtarı üretilemez
        names.setdefault(_session_course_group_key(sc), _band_course_name(sc))
    return names


def _individual_docs(
    session: ExamSession, assignments: Iterable[SeatAssignment]
) -> tuple[dict[int, str], dict[str, booklet.CourseDoc]]:
    """Bireysel soru dosyaları: (öğrenci pk → doküman anahtarı, anahtar → CourseDoc).

    Öğrencinin çakışma grubu DEĞİŞMEZ; yalnız kitapçığının basılacağı doküman
    değişir. Bant adı grubun adıdır, isimsiz yedek döngüsüne girmez (`backup=False`).
    Dosyası henüz yüklenmemiş seçim burada ATLANIR — `request_booklet_run` onu
    üretimden önce reddeder.
    """
    rows = services_individual.booklet_rows(session)
    if not rows:
        return {}, {}
    names = _band_course_names(session)
    keys: dict[int, str] = {}
    docs: dict[str, booklet.CourseDoc] = {}
    for a in assignments:
        student_id = a.student_id
        row = rows.get(student_id) if student_id is not None else None
        if student_id is None or row is None or not row.file:
            continue
        key = services_individual.document_key(a.conflict_group, row)
        with row.file.open("rb") as fh:
            pdf_bytes = fh.read()
        keys[student_id] = key
        docs[key] = booklet.CourseDoc(
            group_key=key,
            course_name=names.get(a.conflict_group, ""),
            pdf_bytes=pdf_bytes,
            score_mode=row.score_mode,
            question_count=row.question_count,
            backup=False,
            oyss_paper=oyss_paper.detect(pdf_bytes),
        )
    return keys, docs


def _course_docs_keys(session: ExamSession) -> set[str]:
    """Yüklü soru dosyalarının grup anahtarları (PDF içeriği OKUNMADAN)."""
    rows = QuestionDocument.objects.filter(
        session_course__session=session, session_course__deleted_at__isnull=True
    ).select_related("session_course")
    return {_session_course_group_key(qd.session_course) for qd in rows}


def request_booklet_run(session: ExamSession, *, backup_copies: int = 0) -> BookletRun:
    """Kitapçık koşusu oluşturur ve SENKRON üretir (Celery yok — B3).

    Ön koşullar: oturum DAĞITILDI/ONAYLANDI/ARŞİV (arşivden yeniden basım) +
    her katılımcı dersin soru dosyası yüklü (eksikler DERS ADIYLA listelenir —
    öğrenci adı asla). Üretim hatası koşuyu FAILED + PII'siz error_message ile
    kapatır (OYS Celery görev gövdesinin senkron karşılığı); koşu kaydı her
    durumda döner — geçmiş izlenebilir kalır.
    """
    if session.status not in (
        ExamSessionStatus.DISTRIBUTED,
        ExamSessionStatus.APPROVED,
        ExamSessionStatus.ARCHIVED,
    ):
        raise ValidationError("Önce dağıtım yapın — kitapçık yerleşim sırasına göre üretilir.")
    if session.anonymized_at is not None:
        # F27 dosya adımı soru PDF'lerini sildi; adsız snapshot'la kitapçık
        # üretmek hem anlamsız hem ham dosya hatasıyla çökerdi.
        raise ValidationError(
            "Oturum arşiv saklama süresi sonunda anonimleştirilmiş; kitapçık üretilemez."
        )
    assignments = SeatAssignment.objects.filter(session=session)
    if not assignments.exists():
        raise ValidationError("Oturumda yerleşim yok.")

    # Bireysel soru dosyası SEÇİLMİŞ ama yüklenmemişse üretim reddedilir: sessizce
    # dersin kitapçığına düşmek bu özelliğin önlemek istediği hatadır. Metinde
    # öğrenci kimliği YOKTUR (sayı yeter; kim olduğu panelde görünür — KVKK md. 6).
    placed = list(assignments.values_list("student_id", "conflict_group"))
    individual = services_individual.booklet_rows(session)
    placed_ids = {student_id for student_id, _ in placed}
    pending = sum(1 for sid, row in individual.items() if sid in placed_ids and not row.file)
    if pending:
        raise ValidationError(
            f"Bireysel soru dosyası seçilen {pending} öğrencinin dosyası yüklenmemiş. "
            "Sorular sekmesindeki “BEP kapsamındaki öğrenciler” bölümünden dosyayı "
            "yükleyin ya da seçimi kaldırın."
        )

    # Eksik kontrolü grup anahtarı bazında — seviye başına ayrı dosya. Kitapçığı
    # bireysel dosyadan basılacak öğrenci, grubunun dosyasını GEREKTİRMEZ (tek
    # öğrencili mazeret oturumunda ders dosyası hiç yüklenmeyebilir).
    needed_groups = {group for student_id, group in placed if student_id not in individual}
    have = set(_course_docs_keys(session))
    missing = needed_groups - have
    if missing:
        labels = sorted(conflict_group_labels(missing).values())
        raise ValidationError("Soru dosyası eksik dersler: " + ", ".join(labels) + ".")

    run: BookletRun = BookletRun.objects.create(session=session, backup_copies=backup_copies)
    run.status = BookletRunStatus.IN_PROGRESS
    run.save(update_fields=["status", "updated_at"])
    try:
        generate_booklets_for_run(run)
    except Exception as exc:  # üretim hatası koşuya yazılır (PII'siz)
        run.status = BookletRunStatus.FAILED
        run.error_message = f"{type(exc).__name__}: {exc}"[:2000]
        run.save(update_fields=["status", "error_message", "updated_at"])
    return run


def generate_booklets_for_run(run: BookletRun) -> BookletRun:
    """Koşunun asıl üretimi (OYS Celery görev gövdesi; testlerde doğrudan çağrılır).

    Salon bazlı paketler: yerleşim `seat_no` sırasında (kelebek → oturma
    sırası; klasik → okul no sırası — yerleşim zaten o sırada üretildi).
    """
    from django.core.files.base import ContentFile

    session = run.session
    docs = _course_docs(session)
    info = _session_info(session)

    assignments = list(
        SeatAssignment.objects.filter(session=session)
        .select_related("room")
        .order_by("room_id", "seat_no")
    )
    # Bireysel soru dosyası: öğrencinin kitapçığı kendi dokümanından basılır; sıra,
    # bant ve ders adı ötekilerle AYNIDIR (ayrıştıran işaret yok — CLAUDE.md §3).
    individual_keys, individual_docs = _individual_docs(session, assignments)
    docs.update(individual_docs)
    by_room: dict[int, tuple[str, list[booklet.BookletSpec]]] = {}
    for a in assignments:
        name, specs = by_room.setdefault(a.room_id, (a.room.name, []))
        specs.append(
            booklet.BookletSpec(
                full_name=a.full_name,
                class_label=a.class_label,
                student_number=a.student_number,
                group_key=(
                    individual_keys.get(a.student_id, a.conflict_group)
                    if a.student_id is not None
                    else a.conflict_group
                ),
            )
        )

    packages = [
        booklet.build_room_package(name, specs, docs, info, backup_copies=run.backup_copies)
        for name, specs in by_room.values()
    ]
    zip_bytes = booklet.package_zip(packages)

    run.manifest = {
        "rooms": [
            {
                "room_name": pkg.room_name,
                "booklets": pkg.booklet_count,
                "pages": pkg.page_count,
                "missing_groups": pkg.missing_groups,
            }
            for pkg in packages
        ],
        "total_booklets": sum(p.booklet_count for p in packages),
        "total_pages": sum(p.page_count for p in packages),
        # Yalnız SAYI (oturum geneli): idareci bireysel dosyaların bu üretime
        # girdiğini görür; salon kırılımı ve kimlik BİLİNÇLE yok.
        "individual_booklets": len(individual_keys),
    }
    run.file.save(
        f"kitapcik_oturum_{session.pk}_kosu_{run.pk}.zip", ContentFile(zip_bytes), save=False
    )
    run.status = BookletRunStatus.COMPLETED
    run.completed_at = timezone.now()
    run.save()
    return run


# ===========================================================================
# F7 — gözetmen görevlendirme (OYS T9b'den UYARLA; U2: ELLE atama)
# Oto-atama ALINMADI (TB4): OYS'de havuz ders programı + devamsızlık
# köprülerine dayanıyordu (B5/B6) — o kaynaklar KS'de yok, aynı yanlış-seçim
# sorunu geri gelirdi. Adil-yük sayacı da onunla gitti.
# ===========================================================================


def _ensure_proctors_editable(session: ExamSession) -> None:
    """Görevlendirme yalnız gözetmen modülü açık + DAĞITILDI oturumda düzenlenir.

    Taslakta salonlar kesin değildir (klasik düzende salonlar yerleşimden
    gelir); onaylı/arşiv oturumda evrak kilitlidir (T9 emsali).
    """
    if not session.proctors_enabled:
        raise ValidationError("Gözetmen modülü bu oturumda kapalı (K2) — oturum ayarlarından açın.")
    if session.status != ExamSessionStatus.DISTRIBUTED:
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; görevlendirme yalnız "
            "dağıtılmış (henüz onaylanmamış) oturumda düzenlenebilir."
        )


def _resolve_active_personnel(teacher_id: int) -> Personnel:
    """Aktif personeli çözer (OYS core köprüsü yerine yerel tablo — B9)."""
    teacher: Personnel | None = Personnel.objects.filter(pk=teacher_id, is_active=True).first()
    if teacher is None:
        raise ValidationError("Seçilen öğretmen bulunamadı ya da pasif; listeyi yenileyin.")
    return teacher


def create_proctor_exemption(
    *,
    teacher_id: int,
    scope: str = RuleScope.PERMANENT,
    session: ExamSession | None = None,
    reason_category: str = ExemptionReason.OTHER,
) -> ProctorExemption:
    """Gözetmenlik muafiyeti oluşturur (gerekçe YALNIZ kategori — KVKK).

    PlacementRule emsali: kapsam SESSION ise oturum zorunlu; onaylı/arşiv
    oturuma muafiyet eklenemez; öğretmen başına kapsamda tek canlı kayıt.
    """
    teacher = _resolve_active_personnel(teacher_id)
    if scope == RuleScope.SESSION and session is None:
        raise ValidationError("Oturum kapsamı için oturum seçin.")
    if scope == RuleScope.PERMANENT:
        session = None
    if session is not None and session.status not in (
        ExamSessionStatus.DRAFT,
        ExamSessionStatus.DISTRIBUTED,
    ):
        raise ValidationError(
            f"Oturum '{session.get_status_display()}' durumunda; muafiyet eklenemez "
            "(onaylı/arşivlenmiş oturum değiştirilemez)."
        )
    if ProctorExemption.objects.filter(teacher=teacher, session=session).exists():
        raise ValidationError("Bu öğretmen için bu kapsamda zaten canlı bir muafiyet var.")
    exemption: ProctorExemption = ProctorExemption.objects.create(
        teacher=teacher,
        scope=scope,
        session=session,
        reason_category=reason_category,
    )
    return exemption


def remove_proctor_exemption(exemption: ProctorExemption) -> None:
    """Muafiyeti kaldırır (soft-delete — tarihsel iz)."""
    exemption.delete()


def _exempt_teacher_ids(session: ExamSession) -> set[int]:
    """Oturum için geçerli muafiyetler: oturuma özel + kalıcı."""
    return set(
        ProctorExemption.objects.filter(Q(session=session) | Q(session__isnull=True)).values_list(
            "teacher_id", flat=True
        )
    )


def _busy_teacher_ids(session: ExamSession) -> set[int]:
    """Aynı tarihte zaman penceresi çakışan BAŞKA oturumda görevli öğretmenler.

    Pencere oturum süresinden hesaplanır (ders bazlı süre farkları yok
    sayılır — pencere oturumun varsayılan süresidir).
    """
    from datetime import datetime, timedelta

    def _window(s: ExamSession) -> tuple[datetime, datetime]:
        start = datetime.combine(s.exam_date, s.start_time)
        return start, start + timedelta(minutes=s.duration_minutes)

    start, end = _window(session)
    busy: set[int] = set()
    rows = (
        ProctorAssignment.objects.filter(session__exam_date=session.exam_date)
        .exclude(session=session)
        .select_related("session")
    )
    for row in rows:
        other_start, other_end = _window(row.session)
        if start < other_end and other_start < end:
            if row.teacher_id is not None:
                busy.add(row.teacher_id)
    return busy


def _seated_rooms(session: ExamSession, *, include_deleted: bool = False) -> list[ExamRoom]:
    """Yerleşim almış salonlar (ada göre) — klasikte ExamSessionRoom satırı yoktur.

    `include_deleted`: evrak basımı silinmiş salonu da ister (arşivden yeniden
    basım); gözetmen ataması gibi CANLI işlemler istemez.
    """
    room_ids = (
        SeatAssignment.objects.filter(session=session).values_list("room_id", flat=True).distinct()
    )
    manager = ExamRoom.all_objects if include_deleted else ExamRoom.objects
    return sorted(
        manager.filter(pk__in=list(room_ids)),
        key=lambda r: reports.room_name_sort_key(r.name),
    )


@transaction.atomic
def assign_proctor(
    session: ExamSession,
    *,
    teacher_id: int,
    role: str = ProctorRole.PROCTOR,
    room_id: int | None = None,
) -> ProctorAssignment:
    """Elle görevlendirme (U2 — tek akış; oto-öneri yok).

    Kendi-şube kuralı elle atamada UYGULANMAZ (idare bilinçli ezebilir);
    muafiyet ve aynı-tarih çakışması her zaman serttir.
    """
    _ensure_proctors_editable(session)
    teacher = _resolve_active_personnel(teacher_id)
    if teacher.pk in _exempt_teacher_ids(session):
        raise ValidationError("Bu öğretmen gözetmenlikten muaf; önce muafiyeti kaldırın.")
    if teacher.pk in _busy_teacher_ids(session):
        raise ValidationError(
            "Bu öğretmen aynı tarihte zaman penceresi çakışan başka oturumda görevli."
        )
    if ProctorAssignment.objects.filter(session=session, teacher=teacher).exists():
        raise ValidationError("Bu öğretmen bu oturumda zaten görevli.")

    room: ExamRoom | None = None
    if role == ProctorRole.RESERVE:
        if room_id is not None:
            raise ValidationError("Yedek görevli salona bağlanmaz (salon boş bırakılır).")
    else:
        if room_id is None:
            raise ValidationError("Bu görev için salon seçin.")
        room = next((r for r in _seated_rooms(session) if r.pk == room_id), None)
        if room is None:
            raise ValidationError("Salon bu oturumun yerleşiminde kullanılmıyor.")
        # Tur 235: salon başına TAM 1 gözetmen (DB kısıtı
        # uq_proctor_session_room_proctor_alive garanti; burada dostça hata).
        if ProctorAssignment.objects.filter(
            session=session, room=room, role=ProctorRole.PROCTOR
        ).exists():
            raise ValidationError("Bu salonda zaten bir gözetmen var.")

    assignment: ProctorAssignment = ProctorAssignment.objects.create(
        session=session,
        room=room,
        teacher=teacher,
        teacher_name=teacher.get_full_name(),
        role=role,
    )
    return assignment


def remove_proctor_assignment(assignment: ProctorAssignment) -> None:
    """Görevlendirmeyi kaldırır (soft-delete) — yalnız düzenlenebilir durumda."""
    _ensure_proctors_editable(assignment.session)
    assignment.delete()


def acknowledge_proctor(assignment: ProctorAssignment) -> ProctorAssignment:
    """Tebliğ-tebellüğ işler (mevzuat: imza karşılığı tebliğin sistem izi).

    Onaydan sonra da işlenebilir (tebliğ genelde müdür onayını izler);
    arşivde kapalı. Tek kullanıcıda elle işaret (B12 emsali).
    """
    if assignment.session.status not in (
        ExamSessionStatus.DISTRIBUTED,
        ExamSessionStatus.APPROVED,
    ):
        raise ValidationError("Tebellüğ yalnız dağıtılmış veya onaylı oturumda işlenebilir.")
    if assignment.acknowledged:
        raise ValidationError("Bu görevlendirme zaten tebellüğ edilmiş.")
    assignment.acknowledged = True
    assignment.acknowledged_at = timezone.now()
    assignment.save(update_fields=["acknowledged", "acknowledged_at", "updated_at"])
    return assignment


def proctor_candidates(session: ExamSession) -> list[dict[str, Any]]:
    """Atama ekranı verisi: aktif personel havuzu + uygunluk bayrakları.

    KS sadeleşmesi (TB4): OYS'deki ders-programı/devamsızlık bayrakları ve
    adil-yük sayacı ALINMADI — havuz = aktif personel; uygunluk = − muaf −
    aynı-pencere-görevli − bu-oturumda-görevli. Sıralama TR-katlamalı Python
    tarafında (ad şifreli — TB3).
    """
    exempt = _exempt_teacher_ids(session)
    busy = _busy_teacher_ids(session)
    assigned = set(
        ProctorAssignment.objects.filter(session=session).values_list("teacher_id", flat=True)
    )
    return [
        {
            "teacher_id": t.pk,
            "teacher_name": t.get_full_name(),
            "is_exempt": t.pk in exempt,
            "is_busy": t.pk in busy,
            "is_assigned": t.pk in assigned,
        }
        for t in okul_selectors.personnel_sorted(only_active=True)
    ]
