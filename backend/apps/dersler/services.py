"""Ders havuzu iş mantığı — katalog tohumu, elle ekleme, takma adlar, birleştirme.

OYS `ders_yapisi.services`'ten KELEBEK KESİTİ (tasarım §7 + §11):
- `ensure_meb_catalog` + `ensure_course_aliases`: idempotent tembel tohum —
  katalog listesi ilk kez açıldığında koşar; veri dosyası yoksa SESSİZCE atlar.
  Çevrimdışı güncelleme yolu = uygulama sürümüyle gelen yeni md dosyası (K5).
- `import_course_rows`: ada göre idempotent upsert; **`is_active` bilinçle
  korunur** — idarenin pasifleştirdiği ders import'la sessizce geri açılmaz.
  `exam_mode` bu korumanın DIŞINDADIR (çizelge verisidir; gerekçe fonksiyon
  docstring'inde).
- `consolidate_duplicate_course`: takma adlar + sınav dersleri + takvim
  girdileri + seçmeli şube kapsamları kanoniğe taşınır; yerleşimi olan oturumun
  çakışma grubu anahtarları aynı işlemde yeniden yazılır (A3, 18.09.2026).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.dersler import text
from apps.dersler.models import (
    VALID_COURSE_LEVELS,
    Course,
    CourseAlias,
    CourseEnrollment,
    CourseExamMode,
    CourseSectionOffering,
    CourseSource,
    CourseType,
)


@dataclass(frozen=True)
class CourseRow:
    """Çizelge dosyasından ayrıştırılmış tek ders satırı.

    `exam_mode` VARSAYILANLI ve SON alandır: çizelgenin 4. sütunu isteğe
    bağlıdır (3 sütunlu dosyalar bozulmadan okunmalı) ve mevcut konumsal
    çağrılar kırılmamalıdır.
    """

    name: str
    levels: tuple[int, ...]
    course_type: str  # CourseType değeri
    exam_mode: str = CourseExamMode.WRITTEN  # CourseExamMode değeri


@dataclass
class CatalogImportResult:
    """`import_course_rows` / `sync_catalog` özeti.

    `restored`: çizelge dışı (pasif + `catalog_excluded`) iken çizelgeye geri
    girip yeniden açılan; `excluded`: yürürlükteki çizelgede artık bulunmayıp
    pasifleşen MEB dersi. İkisi de yalnız senkronda dolar.
    """

    created: int = 0
    updated: int = 0
    unchanged: int = 0
    restored: int = 0
    excluded: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def normalize_levels(levels: object) -> list[int]:
    """Seviye listesini doğrula ve normalize et (tekrarsız, artan sıralı).

    Geçersiz girdi Türkçe mesajlı ``ValidationError`` fırlatır. 0 = Hazırlık.
    Doğrulama TÜM okul türlerinin birleşim kümesine karşıdır (models notu).
    """
    if not isinstance(levels, list | tuple) or not levels:
        raise ValidationError("Seviyeler boş olamaz; en az bir sınıf düzeyi verin (örn. [9]).")
    normalized: set[int] = set()
    for item in levels:
        if isinstance(item, bool) or not isinstance(item, int):
            raise ValidationError(f"Geçersiz seviye değeri: {item!r}. Tam sayı bekleniyor.")
        if item not in VALID_COURSE_LEVELS:
            raise ValidationError(
                f"Geçersiz seviye: {item}. Geçerli düzeyler: Hazırlık (0), 9, 10, 11, 12."
            )
        normalized.add(item)
    return sorted(normalized)


#: Sınıf düzeyi etiketi — tanım `text.level_label`'dadır; bu ad içe aktaranlar
#: (`ders_services.level_label`) kırılmasın diye burada da dışa açıktır.
level_label = text.level_label


@transaction.atomic
def create_course(
    *,
    name: str,
    levels: list[int],
    course_type: str = CourseType.COMMON,
    exam_mode: str = CourseExamMode.WRITTEN,
    source: str = CourseSource.MANUAL,
    is_active: bool = True,
) -> Course:
    """Havuza yeni ders ekle. Aynı adla canlı kayıt varsa Türkçe hata.

    `is_active` serializer alanları arasında olduğundan burada da KABUL EDİLİR:
    view `validated_data`'nın tamamını kwargs olarak açar (views.py), imza
    eksik kalırsa gövdesinde `is_active` gönderen POST 500 verirdi.
    """
    cleaned = text.normalize_course_name(name)
    if Course.objects.filter(name=cleaned).exists():
        raise ValidationError(f"'{cleaned}' adlı ders zaten havuzda var.")
    course: Course = Course.objects.create(
        name=cleaned,
        levels=normalize_levels(levels),
        course_type=course_type,
        exam_mode=exam_mode,
        source=source,
        is_active=is_active,
    )
    return course


@transaction.atomic
def update_course(
    course: Course,
    *,
    name: str | None = None,
    levels: list[int] | None = None,
    course_type: str | None = None,
    exam_mode: str | None = None,
    is_active: bool | None = None,
) -> Course:
    """Ders alanlarını güncelle (kısmi). `source` elle değiştirilemez."""
    if name is not None:
        cleaned = text.normalize_course_name(name)
        # Çizelge dersi ADIYLA eşleşir (`sync_catalog`): adı değişen MEB dersi sonraki
        # eşitlemede "çizelge dışı" sayılıp pasifleşir, asıl adla YENİ bir kayıt açılır
        # ve oturum/takvim girdileri pasif kayda bağlı kalırdı (A15). Düzenleme formu
        # adı her kayıtta gönderdiğinden yalnız GERÇEK değişiklik reddedilir.
        if cleaned != course.name and course.source == CourseSource.MEB_CATALOG:
            raise ValidationError(
                f"'{course.name}' MEB ders çizelgesinden gelir; adı değiştirilemez (çizelge "
                "eşitlemesi dersi adıyla tanır). Okulunuzda farklı adla anılıyorsa e-Okul "
                "aktarımının tanıması için takma ad ekleyin."
            )
        if Course.objects.exclude(pk=course.pk).filter(name=cleaned).exists():
            raise ValidationError(f"'{cleaned}' adlı ders zaten havuzda var.")
        course.name = cleaned
    if levels is not None:
        course.levels = normalize_levels(levels)
    if course_type is not None:
        course.course_type = course_type
    if exam_mode is not None:
        course.exam_mode = exam_mode
    if is_active is not None:
        course.is_active = is_active
    course.save()
    return course


def import_course_rows(rows: list[CourseRow]) -> CatalogImportResult:
    """Çizelge satırlarını kataloğa idempotent uygula.

    Eşleştirme canlı kayıtta **ders adına göre**: yoksa oluşturulur
    (`source=MEB_CATALOG`); varsa seviye/tür/sınav biçimi farkı güncellenir
    (elle girilmiş aynı adlı ders MEB kaydına dönüştürülür — MEB kaynağı
    kazanır); fark yoksa dokunulmaz. `is_active` bilinçle korunur. Hatalı
    satırlar `errors`'ta.

    `exam_mode` bilerek `is_active` gibi DEĞİL, `levels`/`course_type` gibi
    davranır: sınav biçimi ÇİZELGE VERİSİDİR (dersin uygulamalı olup olmaması
    MEB çizelgesinin kararıdır), `is_active` ise idari karardır. Çizelgede
    'UYGULAMA' yazan ama DB'de 'WRITTEN' duran bir ders karşılaştırmaya
    girmezse `unchanged` sayılır ve hiç düzelmezdi.
    """
    result = CatalogImportResult()
    with transaction.atomic():
        for row in rows:
            try:
                cleaned = text.normalize_course_name(row.name)
                levels = normalize_levels(list(row.levels))
            except ValidationError as exc:
                result.errors.append(f"{row.name!r}: {'; '.join(exc.messages)}")
                continue
            existing = Course.objects.filter(name=cleaned).first()
            if existing is None:
                Course.objects.create(
                    name=cleaned,
                    levels=levels,
                    course_type=row.course_type,
                    exam_mode=row.exam_mode,
                    source=CourseSource.MEB_CATALOG,
                )
                result.created += 1
                continue
            # Çizelge dışı kaldığı için senkronun pasifleştirdiği ders çizelgeye
            # geri girdi: yalnız BU bayraklı kayıt yeniden açılır (idarecinin
            # elle pasifleştirdiği ders bayraksızdır, dokunulmaz — K5).
            restored = existing.catalog_excluded
            if restored:
                existing.is_active = True
                existing.catalog_excluded = False
                result.restored += 1
            if (
                not restored
                and existing.levels == levels
                and existing.course_type == row.course_type
                and existing.exam_mode == row.exam_mode
                and existing.source == CourseSource.MEB_CATALOG
            ):
                result.unchanged += 1
                continue
            existing.levels = levels
            existing.course_type = row.course_type
            existing.exam_mode = row.exam_mode
            existing.source = CourseSource.MEB_CATALOG
            existing.save()
            if not restored:
                result.updated += 1
    return result


def catalog_year() -> int:
    """Katalog senkronunun ders yılı (ilk yıl): aktif ders yılı, yoksa bugünün yılı.

    Eylül ve sonrası yeni ders yılını başlatır (kurulumun 2. adımından önce
    ders yılı henüz yoktur; ilk senkron takvimden türetir, yıl aktifleşince
    damga değişir ve senkron yenilenir). Yerel tarih (`localdate`) — UTC'den
    yerel tarih türetme yasağı (CLAUDE.md §2).
    """
    from apps.okul import selectors as okul_selectors

    active = okul_selectors.active_school_year()
    if active is not None:
        return int(active.start_date.year)
    today = timezone.localdate()
    return today.year if today.month >= 9 else today.year - 1


def _current_plan(
    *,
    root: str | None = None,
    school_type: str | None = None,
    has_prep: bool | None = None,
    overrides: dict[str, Any] | None = None,
) -> Any:
    """Okulun yapılandırmasından çözülmüş çizelge planı (`catalog.CatalogPlan`).

    `school_type`/`has_prep`/`overrides` verilirse KAYITLI yapılandırma yerine
    onlar kullanılır (önizleme: kurulum/ayar ekranı henüz kaydedilmemiş seçimin
    planını gösterir). Seviye kümesi de önizlenen türden türetilir.
    """
    from apps.dersler import catalog
    from apps.okul.models import SchoolConfig, grade_levels_for

    config = SchoolConfig.load()
    tur = config.school_type if school_type is None else school_type
    prep = config.has_prep_class if has_prep is None else has_prep
    atamalar = config.level_programs if overrides is None else overrides
    return catalog.resolve_plan(
        school_type=tur,
        has_prep=prep,
        levels=grade_levels_for(tur, has_prep_class=prep),
        year=catalog_year(),
        overrides=atamalar,
        root=root,
    )


def sync_catalog(*, plan: Any) -> CatalogImportResult:
    """Kataloğu okulun etkin çizelge satırlarına çeker (idempotent).

    1. Etkin satırlar ada göre upsert edilir (`import_course_rows` — MEB kazanır,
       `is_active` korunur, çizelge dışı bayraklı kayıt geri açılır).
    2. Aktif MEB dersi etkin satırlarda YOKSA pasifleşir ve `catalog_excluded`
       işaretlenir — okul türü/hazırlık/ders yılı değişince eski çizelgenin
       dersleri havuzda kalmasın. Elle (MANUAL) dersler ve idarecinin
       pasifleştirdikleri dokunulmaz.
    3. Okulun türü için HİÇ program dosyası yoksa (TB2: veri sonraki sürümde)
       hiçbir kayda dokunulmaz — "veri yok" sessiz silmeye dönüşmez.
    """
    from apps.dersler import catalog as catalog_mod

    rows = plan.rows()
    result = CatalogImportResult()
    result.warnings = list(plan.warnings)
    candidates = catalog_mod.candidates_for(
        plan.programs, school_type=plan.school_type, has_prep=plan.has_prep
    )
    explicit = any(p.explicit for p in plan.plans.values())
    if not candidates and not explicit:
        result.warnings.append(
            "Bu okul türü için çizelge verisi bu sürümde yok; havuz elle doldurulur."
        )
        return result
    imported = import_course_rows(rows)
    result.created, result.updated, result.unchanged, result.restored = (
        imported.created,
        imported.updated,
        imported.unchanged,
        imported.restored,
    )
    result.errors = imported.errors
    names = {text.normalize_course_name(r.name) for r in rows}
    with transaction.atomic():
        stale = Course.objects.filter(source=CourseSource.MEB_CATALOG, is_active=True).exclude(
            name__in=names
        )
        result.excluded = stale.update(
            is_active=False, catalog_excluded=True, updated_at=timezone.now()
        )
    return result


def ensure_catalog_synced(
    *, root: str | None = None, force: bool = False
) -> CatalogImportResult | None:
    """Katalog damgası değiştiyse senkronu koşar; aynıysa None döner (ucuz yol).

    Damga = okul türü + hazırlık + seviyeler + seviye atamaları + ders yılı +
    program dosyalarının içerik özetleri. Böylece (a) ilk kurulum, (b) ayar
    değişikliği, (c) ders yılı devri ve (d) uygulama sürümüyle gelen yeni/
    değişmiş çizelge dosyası (K5) aynı yoldan kataloğa iner — eski "MEB kaydı
    varsa dosyayı okuma" erken dönüşü ve veri göçü ihtiyacı kalktı.
    Program dosyası hiç yoksa SESSİZCE atlar (TB2 — elle ekleme yolu açık).
    """
    from apps.okul.models import SchoolConfig

    plan = _current_plan(root=root)
    if not plan.programs:
        return None
    config = SchoolConfig.load()
    if not force and config.pk is not None and config.catalog_stamp == plan.stamp:
        return None
    result = sync_catalog(plan=plan)
    with transaction.atomic():
        row, _created = SchoolConfig.objects.get_or_create(pk=SchoolConfig.SINGLETON_PK)
        row.catalog_stamp = plan.stamp
        row.save(update_fields=["catalog_stamp", "updated_at"])
    return result


def ensure_meb_catalog(*, path: str | None = None) -> CatalogImportResult:
    """Geriye dönük giriş: verilen kök/dosyadan kataloğu senkronlar (damga ile idempotent)."""
    return ensure_catalog_synced(root=path) or CatalogImportResult()


def catalog_status(
    *,
    root: str | None = None,
    school_type: str | None = None,
    has_prep: bool | None = None,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ders havuzu ekranının "yürürlükteki çizelge" paneli + ayar matrisinin verisi.

    Önizleme parametreleri verilirse (`school_type`/`has_prep`/`overrides`) plan
    kaydedilmemiş seçime göre çözülür; `synced` o durumda anlamsızdır (False).
    """
    from apps.dersler import catalog as catalog_mod
    from apps.okul.models import SchoolConfig, SchoolType

    config = SchoolConfig.load()
    preview = school_type is not None or has_prep is not None or overrides is not None
    plan = _current_plan(root=root, school_type=school_type, has_prep=has_prep, overrides=overrides)
    defaults = catalog_mod.default_assignment(
        plan.programs,
        school_type=plan.school_type,
        has_prep=plan.has_prep,
        levels=plan.levels,
        year=plan.year,
    )
    programs_out = [
        {
            "key": p.key,
            "name": p.name,
            "school_type": p.school_type,
            "school_type_label": p.school_type_label,
            "has_prep": p.has_prep,
            "department": p.department,
            "source": p.source,
            "start_year": p.start_year,
            "phased": p.phased,
            "default_included": p.default_included,
            "course_count": len(p.rows),
        }
        for p in sorted(plan.programs.values(), key=lambda p: (p.school_type, p.key))
    ]
    levels_out: list[dict[str, Any]] = []
    for level in plan.levels:
        lp = plan.plans[level]
        roles: dict[str, list[str]] = {}
        for key in lp.common_from:
            roles.setdefault(key, []).append("ortak")
        for key in lp.elective_from:
            roles.setdefault(key, []).append("seçmeli")
        levels_out.append(
            {
                "level": level,
                "label": level_label(level),
                "explicit": lp.explicit,
                "programs": [
                    {
                        "key": key,
                        "name": plan.programs[key].name if key in plan.programs else key,
                        "source": plan.programs[key].source if key in plan.programs else "",
                        "role": "+".join(role_list),
                    }
                    for key, role_list in roles.items()
                ],
                "default_program_keys": list(defaults[level].program_keys),
                "warnings": list(lp.warnings),
            }
        )
    try:
        type_label = str(SchoolType(plan.school_type).label)
    except ValueError:
        type_label = plan.school_type
    explicit_levels = [lp.level for lp in plan.plans.values() if lp.explicit]
    return {
        "year": plan.year,
        "year_label": f"{plan.year}-{plan.year + 1}",
        "school_type": plan.school_type,
        "school_type_label": type_label,
        "has_prep_class": plan.has_prep,
        "transitional": plan.transitional,
        "custom": bool(explicit_levels),
        "synced": (not preview and config.pk is not None and config.catalog_stamp == plan.stamp),
        "data_available": bool(
            catalog_mod.candidates_for(
                plan.programs, school_type=plan.school_type, has_prep=plan.has_prep
            )
        ),
        "warnings": list(plan.warnings),
        "levels": levels_out,
        "programs": programs_out,
        "school_types": catalog_mod.school_type_options(plan.programs),
    }


def school_type_options(*, root: str | None = None) -> list[dict[str, Any]]:
    """Kurulum/ayar seçicisi: okul türleri + bu sürümde çizelge verisi var mı."""
    from apps.dersler import catalog as catalog_mod

    return catalog_mod.school_type_options(catalog_mod.load_programs(root))


def learn_course_alias(
    *,
    name: str,
    course: Course,
    source: str = CourseAlias.Source.OPERATOR,
) -> CourseAlias | None:
    """Takma ad öğren (idempotent). None = yazılmadı.

    Kurallar: ÖZ-ALIAS yazılmaz; aynı anahtara mevcut kayıt varsa OPERATOR
    günceller (operatör kararı üstündür), SEED asla ezmez; aynı derse işaret
    eden mevcut kayıt aynen döner.
    """
    key = text.course_match_key(name)
    if not key or key == text.course_match_key(course.name):
        return None  # boş ya da öz-alias
    display = " ".join(name.split())[:200]
    existing: CourseAlias | None = CourseAlias.objects.filter(alias_key=key).first()
    if existing is None:
        alias: CourseAlias = CourseAlias.objects.create(
            alias_key=key,
            display_name=display,
            course=course,
            source=source,
        )
        return alias
    if existing.course_id == course.pk:
        return existing  # idempotent — aynı hedef
    if source == CourseAlias.Source.OPERATOR:
        existing.course = course
        existing.source = CourseAlias.Source.OPERATOR
        existing.display_name = display
        existing.save(update_fields=["course", "source", "display_name", "updated_at"])
        return existing
    return None  # SEED mevcut kaydı ezmez


def ensure_course_aliases(*, path: str | None = None) -> int:
    """Seed takma adlarını eksikse yükler (satır-bazlı idempotent; OYS Tur 653 dersi).

    Kanonik ad katalogda bulunamazsa satır SESSİZCE atlanır (dosya yoksa da).
    YENİ yazılan SEED kaydı sayısını döner; SEED hiçbir mevcut alias'ı ezmez.
    """
    from pathlib import Path

    from apps.dersler import selectors
    from apps.dersler.catalog_parser import parse_alias_table

    file = Path(path if path is not None else settings.COURSE_ALIAS_FILE)
    if not file.is_file():
        return 0
    existing_seed_pks: set[int] = set(
        CourseAlias.objects.filter(source=CourseAlias.Source.SEED).values_list("pk", flat=True)
    )
    created: set[int] = set()
    parsed = parse_alias_table(file.read_text(encoding="utf-8"), source_name=file.name)
    for alias_name, canonical in parsed.rows:
        course = selectors.meb_course_by_normalized_name(canonical) or (
            selectors.course_by_normalized_name(canonical)
        )
        if course is None or not course.is_active:
            continue  # kanonik ad katalogda yok — satır atlanır
        alias = learn_course_alias(name=alias_name, course=course, source=CourseAlias.Source.SEED)
        if (
            alias is not None
            and alias.source == CourseAlias.Source.SEED
            and alias.pk not in existing_seed_pks
        ):
            created.add(alias.pk)
    return len(created)


def ensure_seeded() -> None:
    """Tembel tohum girişi — katalog listesi/havuz doldurma öncesi çağrılır (K5).

    Damga eşitse maliyet birkaç dosya özetidir; farklıysa katalog okulun
    yürürlükteki çizelgesine çekilir ve takma adlar tamamlanır.
    """
    ensure_catalog_synced()
    ensure_course_aliases()


@transaction.atomic
def consolidate_duplicate_course(*, duplicate: Course, canonical: Course) -> dict[str, int]:
    """Mükerrer dersi kanonik derse birleştirir — referansları taşır.

    - Takma adlar kanoniğe taşınır.
    - Sınav dersleri (`ExamSessionCourse`), takvim girdileri ve seçmeli şube
      kapsamları kanoniğe taşınır (`_move_course_references`). Soft-delete FK
      korumasını tetiklemediğinden taşınmayan her referans silinmiş derse bakan
      yetim kayıt olurdu.
    - **Yerleşimi olan oturum bozulmaz (A3, 18.09.2026):** çakışma grubu anahtarı
      ders kimliğini taşır (`"<course_id>:<level>"`); ders taşınırken
      `SeatAssignment.conflict_group` de aynı işlemde yeniden yazılır, yoksa
      kitapçık üretimi her öğrenci için "soru dosyası eksik" derdi. İki ders aynı
      dağıtılmış oturumda birlikte yer alıyorsa birleştirme REDDEDİLİR — iki ayrı
      kitapçık grubu tek gruba çökerdi.
    - **Öğrenciye bağlı kayıtlar da taşınır (23.12.2026):** seçmeli öğrenci listesi,
      sınav muafiyeti, mazeret takvimi sınavı, bekleyen seçimin önerileri ve OYSS ders
      eşleşmesi. Listesi eski derste kalan seçmeli "listesiz" sayılır ve şubenin
      TAMAMI sınava girerdi. Aynı şubede bir ders listeli, öbürü listesizse
      ("şubenin tamamı") doğru küme bilinemez: birleştirme REDDEDİLİR.
    - Kanonik `levels`, kopyanınkiyle BİRLEŞTİRİLİR (seviye kaybı yok).
    - Kopya adı → kanonik için CourseAlias öğrenilir (sonraki importlar tekrar
      mükerrer üretmez); kopya soft-delete edilir.
    """
    if duplicate.pk == canonical.pk:
        raise ValidationError("Kaynak ve hedef ders aynı olamaz.")
    if canonical.deleted_at is not None:
        raise ValidationError("Hedef ders silinmiş olamaz.")
    if duplicate.deleted_at is not None:
        raise ValidationError("Kaynak ders zaten silinmiş.")

    now = timezone.now()
    moved = _move_course_references(duplicate=duplicate, canonical=canonical)
    moved_aliases = CourseAlias.objects.filter(course=duplicate).update(
        course=canonical, updated_at=now
    )

    canon_levels = sorted(int(lvl) for lvl in (canonical.levels or []))
    merged = sorted({*canon_levels, *(int(lvl) for lvl in (duplicate.levels or []))})
    if merged != canon_levels:
        canonical.levels = merged
        canonical.save(update_fields=["levels", "updated_at"])

    learn_course_alias(name=duplicate.name, course=canonical)
    duplicate.delete()

    return {"aliases": moved_aliases, **moved}


def _move_course_references(*, duplicate: Course, canonical: Course) -> dict[str, int]:
    """Kopya derse bakan sınav/takvim/kapsam kayıtlarını kanoniğe taşır.

    ÖNCE denetler, SONRA yazar: reddedilecek bir durum varsa hiçbir kayda
    dokunulmaz (çağıran `transaction.atomic` olsa da mesaj ilk satırda dursun).
    Sınav modelleri fonksiyon içinden alınır — `apps.sinav` bu modülü import
    eder, modül düzeyi import döngü kurardı.
    """
    from apps.sinav.models import (
        ExamAttendanceRecord,
        ExamCalendarEntry,
        ExamSessionCourse,
        ExamSessionStatus,
        MakeupPlanItem,
        SeatAssignment,
    )
    from apps.sinav.services_exemption import move_course

    _ensure_lists_mergeable(duplicate=duplicate, canonical=canonical)
    session_rows = list(
        ExamSessionCourse.objects.filter(course=duplicate).select_related("session")
    )
    canonical_sessions = set(
        ExamSessionCourse.objects.filter(course=canonical).values_list("session_id", flat=True)
    )
    for sc in session_rows:
        if sc.session.status != ExamSessionStatus.DRAFT and sc.session_id in canonical_sessions:
            raise ValidationError(
                f"'{duplicate.name}' ve '{canonical.name}' aynı oturumda birlikte yer alıyor "
                f"('{sc.session.name}', {sc.session.get_status_display()}); birleştirme iki "
                "ayrı kitapçık grubunu tek gruba çökertirdi. Önce o oturumu taslağa alıp "
                "mükerrer dersi çıkarın."
            )
    entries = list(ExamCalendarEntry.objects.filter(course=duplicate))
    for entry in entries:
        clash = _calendar_entry_clash(entry, canonical)
        if clash and (entry.placed_date is not None or entry.session_id is not None):
            raise ValidationError(
                f"'{duplicate.name}' ve '{canonical.name}' aynı sınav takviminde aynı sınıf "
                "düzeyi ve türle yer alıyor ve mükerrer girdi yerleştirilmiş; önce takvimde "
                "mükerrer girdiyi havuza alıp silin."
            )

    plan_items: list[tuple[MakeupPlanItem, MakeupPlanItem | None]] = []
    for item in MakeupPlanItem.objects.filter(course=duplicate).select_related("plan", "session"):
        target_item = (
            MakeupPlanItem.objects.filter(plan_id=item.plan_id, course=canonical, level=item.level)
            .select_related("session")
            .first()
        )
        if target_item is not None:
            _ensure_plan_items_mergeable(item, target_item, duplicate, canonical)
        plan_items.append((item, target_item))

    moved_exams = dropped_exams = 0
    for sc in session_rows:
        clash = ExamSessionCourse.objects.filter(
            session_id=sc.session_id, course=canonical, level=sc.level
        ).exists()
        if clash:  # yalnız TASLAK oturumda mümkün (yukarıdaki denetim)
            sc.delete()
            dropped_exams += 1
            continue
        sibling = (
            ExamSessionCourse.objects.filter(session_id=sc.session_id, course=canonical)
            .order_by("id")
            .first()
        )
        sc.course = canonical
        if sibling is not None:
            # `shared_booklet` dersin oturum içi niteliğidir — kardeşle senkron kalır.
            sc.shared_booklet = sibling.shared_booklet
        sc.save(update_fields=["course", "shared_booklet", "updated_at"])
        moved_exams += 1
        # Yerleşim snapshot'larındaki grup anahtarı ("<id>:<seviye>" / "<id>:*").
        prefix = f"{duplicate.pk}:"
        keys = (
            SeatAssignment.all_objects.filter(
                session_id=sc.session_id, conflict_group__startswith=prefix
            )
            .values_list("conflict_group", flat=True)
            .distinct()
        )
        for key in list(keys):
            SeatAssignment.all_objects.filter(session_id=sc.session_id, conflict_group=key).update(
                conflict_group=f"{canonical.pk}:{key.split(':', 1)[1]}"
            )

    moved_entries = dropped_entries = 0
    for entry in entries:
        if _calendar_entry_clash(entry, canonical):
            entry.delete()  # yerleşmemiş ve oturumsuz (yukarıdaki denetim)
            dropped_entries += 1
        else:
            entry.course = canonical
            entry.save(update_fields=["course", "updated_at"])
            moved_entries += 1

    moved_offerings = 0
    for offering in CourseSectionOffering.objects.filter(course=duplicate):
        target = CourseSectionOffering.objects.filter(
            course=canonical, school_year_id=offering.school_year_id, level=offering.level
        ).first()
        if target is None:
            offering.course = canonical
            offering.save(update_fields=["course", "updated_at"])
        else:
            merged_ids = list(
                dict.fromkeys([*(target.section_ids or []), *(offering.section_ids or [])])
            )
            target.section_ids = merged_ids
            target.save(update_fields=["section_ids", "updated_at"])
            offering.delete()
        moved_offerings += 1

    for item, target_item in plan_items:
        if target_item is None:
            item.course = canonical
            item.save(update_fields=["course", "updated_at"])
            continue
        ExamAttendanceRecord.objects.filter(makeup_plan_item=item).update(
            makeup_plan_item=target_item, updated_at=timezone.now()
        )
        # Sıra anahtarı kalemin EN ERKEN asıl sınavıdır (`services_makeup_plan`).
        target_item.source_date, target_item.source_time = min(
            (target_item.source_date, target_item.source_time),
            (item.source_date, item.source_time),
        )
        target_item.external = target_item.external or item.external
        target_item.save(update_fields=["source_date", "source_time", "external", "updated_at"])
        item.delete()

    moved_enrollments = _move_enrollments(duplicate=duplicate, canonical=canonical)
    moved_exemptions = move_course(duplicate_id=duplicate.pk, canonical_id=canonical.pk)
    _move_oyss_choice(duplicate=duplicate, canonical=canonical)

    return {
        "exams": moved_exams,
        "dropped_exams": dropped_exams,
        "calendar_entries": moved_entries,
        "dropped_calendar_entries": dropped_entries,
        "offerings": moved_offerings,
        "enrollments": moved_enrollments,
        "exemptions": moved_exemptions,
        "makeup_plan_items": len(plan_items),
    }


def _scoped_section_ids(course: Course) -> set[int]:
    """Dersin şube şube okutulduğu/sınandığı şubeler: ders havuzu, oturum ve takvim kapsamı.

    Arşivlenmiş oturum sayılmaz (geçmişin kaydı). "Sınıf düzeyinin tamamı" satırı
    öğrenci listesini zaten uygulamadığı için sorulmaz.
    """
    from apps.sinav.models import ExamCalendarEntry, ExamSessionCourse, ExamSessionStatus

    listeler = [
        *CourseSectionOffering.objects.filter(course=course).values_list("section_ids", flat=True),
        *ExamSessionCourse.objects.filter(course=course, session__deleted_at__isnull=True)
        .exclude(session__status=ExamSessionStatus.ARCHIVED)
        .values_list("section_ids", flat=True),
        *ExamCalendarEntry.objects.filter(
            course=course, calendar__deleted_at__isnull=True
        ).values_list("section_ids", flat=True),
    ]
    return {int(pk) for ids in listeler for pk in ids or []}


def _ensure_lists_mergeable(*, duplicate: Course, canonical: Course) -> None:
    """Öğrenci listeleri tek listeye inebiliyor mu? İnemiyorsa gerekçesiyle reddeder.

    Yalnız aktif ders yılına bakılır: eski yılın listesi artık düzenlenemez ve sınav
    üretmez, reddetmek birleştirmeyi kalıcı kilitlerdi. Metin öğrenci adı içermez.
    """
    from apps.dersler import selectors as ders_selectors
    from apps.okul import selectors as okul_selectors
    from apps.okul.models import ClassSection

    year = okul_selectors.active_school_year()
    if year is None:
        return
    index = ders_selectors.enrollment_index(int(year.pk), course_ids=[duplicate.pk, canonical.pk])
    kopya = {section for course, section in index.lists if course == duplicate.pk}
    asil = {section for course, section in index.lists if course == canonical.pk}
    if kopya and canonical.course_type != CourseType.ELECTIVE:
        raise ValidationError(
            f"'{duplicate.name}' dersinin öğrenci listesi var, '{canonical.name}' ise zorunlu "
            "ders: birleştirilirse liste düzenlenemez hâle gelir. Aynı ders oldukları kesinse "
            "önce Ders Havuzu'nda öğrenci listesini kaldırın."
        )
    celisen = (kopya & (_scoped_section_ids(canonical) - asil)) | (
        asil & (_scoped_section_ids(duplicate) - kopya)
    )
    if celisen:
        etiketler = ", ".join(
            s.class_label
            for s in ClassSection.objects.filter(pk__in=celisen).order_by(
                "class_level", "class_section"
            )
        )
        raise ValidationError(
            f"'{duplicate.name}' ve '{canonical.name}' derslerinden biri şu şubelerde öğrenci "
            f"listesiyle, diğeri şubenin tamamıyla okutuluyor: {etiketler}. Hangi öğrencilerin "
            "sınava gireceği belirsiz kalırdı; önce Ders Havuzu'nda iki derste de öğrenci "
            "listesi girin ya da listeyi kaldırın."
        )


def _ensure_plan_items_mergeable(
    item: Any, target: Any, duplicate: Course, canonical: Course
) -> None:
    """Aynı mazeret takviminde iki ders de varsa yalnız serbest kopya birleşebilir."""
    from apps.sinav.models import MakeupPlanStatus
    from apps.sinav.services_makeup_plan import live_item_session

    if (
        item.plan.status != MakeupPlanStatus.DRAFT
        or item.placed_date is not None
        or live_item_session(item) is not None
        or live_item_session(target) is not None
    ):
        raise ValidationError(
            f"'{duplicate.name}' ve '{canonical.name}' aynı mazeret takviminde aynı sınıf "
            "düzeyiyle yer alıyor. Önce mazeret takvimini taslağa alıp mükerrer dersin "
            "sınavını yerinden kaldırın; oturumu üretilmişse önce o oturumu silin."
        )


def _move_enrollments(*, duplicate: Course, canonical: Course) -> int:
    """Seçmeli öğrenci listeleri + bekleyen seçimin önerileri; taşınan satır sayısı.

    Aynı yıl iki listede de olan öğrencinin kopya satırı KATI silinir (teklik
    (ders, yıl, öğrenci)'dir ve liste geçmiş değil güncel durumdur).
    """
    from apps.dersler.models import PendingElectiveChoice

    kayitli = set(
        CourseEnrollment.objects.filter(course=canonical).values_list(
            "school_year_id", "student_id"
        )
    )
    tasinan = 0
    for row in CourseEnrollment.objects.filter(course=duplicate):
        if (row.school_year_id, row.student_id) in kayitli:
            row.hard_delete()
            continue
        row.course = canonical
        row.save(update_fields=["course", "updated_at"])
        tasinan += 1
    for bekleyen in PendingElectiveChoice.objects.all():
        onceki = [int(x) for x in bekleyen.previous_course_ids or []]
        if duplicate.pk in onceki:
            bekleyen.previous_course_ids = sorted(
                {canonical.pk if x == duplicate.pk else x for x in onceki}
            )
            bekleyen.save(update_fields=["previous_course_ids", "updated_at"])
    return tasinan


def _move_oyss_choice(*, duplicate: Course, canonical: Course) -> None:
    """Okulun OYSS ayarında kopyaya bağlanmış sınavı asıl derse bağlar."""
    from apps.okul.models import SchoolConfig

    config = SchoolConfig.load()
    ayar = config.oyss_settings if isinstance(config.oyss_settings, dict) else {}
    secimler = ayar.get("courses")
    if not isinstance(secimler, dict) or duplicate.pk not in secimler.values():
        return
    config.oyss_settings = {
        **ayar,
        "courses": {k: canonical.pk if v == duplicate.pk else v for k, v in secimler.items()},
    }
    config.save(update_fields=["oyss_settings", "updated_at"])


def _calendar_entry_clash(entry: Any, canonical: Course) -> bool:
    """Kanonik ders aynı takvimde aynı (sınıf düzeyi, tür) ile zaten var mı?"""
    from apps.sinav.models import ExamCalendarEntry

    return bool(
        ExamCalendarEntry.objects.filter(
            calendar_id=entry.calendar_id,
            course=canonical,
            level=entry.level,
            exam_kind=entry.exam_kind,
        ).exists()
    )


# --------------------------------------------------------------------------- #
# Seçmeli ders şube kapsamı (03.09.2026) — takvim kapsamının KAYNAĞI
# --------------------------------------------------------------------------- #


def course_section_offerings(*, course_id: int, school_year_id: int) -> dict[int, list[int]]:
    """Tek dersin seviye → CANLI şube listesi eşlemesi (yoksa boş sözlük)."""
    from apps.dersler import selectors as ders_selectors

    return {
        level: sections
        for (cid, level), sections in ders_selectors.course_section_map(school_year_id).items()
        if cid == course_id
    }


@transaction.atomic
def set_course_sections(
    *, course_id: int, school_year_id: int, offerings: list[dict[str, Any]]
) -> dict[int, list[int]]:
    """Dersin şube kapsamını TAMAMEN değiştirir (PUT semantiği) → yeni eşleme.

    `offerings` öğesi `{"level": 9, "section_ids": [1, 2]}`. Gönderilmeyen
    seviyenin kaydı SİLİNİR: diyalog dersin bütün seviyelerini birlikte
    gösterir, kısmi güncelleme "kaldırdım ama gitmedi" şaşkınlığı üretirdi.
    Boş `section_ids` de kaydı siler ("tanımsız" ile "boş" aynı sonuca çıkar;
    ikisi de havuz doldurmada atlanır).

    Kapsam YALNIZ seçmeli derste anlamlıdır: zorunlu ders seviyenin tamamında
    okutulur ve takvim havuzuna seviye geneli (LEVEL) girer.

    Şube denetimi takvim tarafıyla AYNI kalıptadır
    (`services_calendar._validate_entry_participants`): şube canlı olmalı, o
    ders yılına ve verilen seviyeye ait olmalı. Küme kimliği yazılmaz —
    arayüz kümeyi somut şube listesine açar (CLAUDE.md §3).
    """
    from apps.okul.models import ClassSection, SchoolYear

    course = Course.objects.filter(pk=course_id).first()
    if course is None:
        raise ValidationError({"course": "Ders bulunamadı."})
    if course.course_type != CourseType.ELECTIVE:
        raise ValidationError(
            {
                "course": "Şube kapsamı yalnız seçmeli derslerde tanımlanır — zorunlu ders "
                "seviyenin tamamında okutulur."
            }
        )
    if not SchoolYear.objects.filter(pk=school_year_id).exists():
        raise ValidationError({"school_year": "Ders yılı bulunamadı."})

    temiz: dict[int, list[int]] = {}
    for item in offerings:
        try:
            level = int(item["level"])
        except (KeyError, TypeError, ValueError):
            raise ValidationError({"level": f"Geçersiz seviye: {item.get('level')!r}."}) from None
        ids: list[int] = []
        for raw in item.get("section_ids") or []:
            try:
                ids.append(int(raw))
            except (TypeError, ValueError):
                raise ValidationError({"section_ids": f"Geçersiz şube kimliği: {raw!r}."}) from None
        # Sıra korunarak teklenir (oturum/takvim tarafındaki `dict.fromkeys` deseni).
        ids = list(dict.fromkeys(ids))
        for sid in ids:
            section = ClassSection.objects.filter(pk=sid, school_year_id=school_year_id).first()
            if section is None:
                raise ValidationError(
                    {"section_ids": "Seçilen şubelerden biri bulunamadı (silinmiş olabilir)."}
                )
            if int(section.class_level) != level:
                raise ValidationError(
                    {
                        "section_ids": f"{section.class_label} şubesi {level}. seviyeye ait "
                        "değil — kapsam seviye seviye tanımlanır."
                    }
                )
        if ids:
            temiz[level] = ids

    CourseSectionOffering.objects.filter(course=course, school_year_id=school_year_id).delete()
    for level, ids in temiz.items():
        CourseSectionOffering.objects.create(
            course=course, school_year_id=school_year_id, level=level, section_ids=ids
        )
    # Kapsamdan çıkan şubenin öğrenci listesi de düşer (19.09.2026): liste
    # "şubenin hangi öğrencileri"dir, şube dersi almıyorsa anlamı kalmaz ve
    # artık satır şube yeniden eklenince eski listeyi sessizce geri getirirdi.
    kalan_subeler = {sid for ids in temiz.values() for sid in ids}
    CourseEnrollment.all_objects.get_queryset().filter(
        course=course, school_year_id=school_year_id
    ).exclude(section_id__in=kalan_subeler).hard_delete()
    return dict(sorted(temiz.items()))


# --------------------------------------------------------------------------- #
# Seçmeli ders öğrenci listesi (19.09.2026) — `CourseEnrollment`
# --------------------------------------------------------------------------- #


def _elective_course(course_id: int, *, field: str = "course") -> Course:
    """Liste yalnız seçmeli derste tutulur (şube kapsamıyla aynı kural)."""
    course: Course | None = Course.objects.filter(pk=course_id).first()
    if course is None:
        raise ValidationError({field: "Ders bulunamadı."})
    if course.course_type != CourseType.ELECTIVE:
        raise ValidationError(
            {
                field: f"'{course.name}' zorunlu ders — öğrenci listesi yalnız seçmeli "
                "derslerde tutulur."
            }
        )
    return course


def course_enrollments(*, course_id: int, school_year_id: int) -> dict[int, list[int]]:
    """Tek dersin şube → listedeki öğrenci pk'leri (listesiz şube sözlükte yoktur)."""
    from apps.dersler import selectors as ders_selectors

    index = ders_selectors.enrollment_index(school_year_id, course_ids=[course_id])
    return {
        section_id: sorted(ids)
        for (cid, section_id), ids in sorted(index.lists.items())
        if cid == course_id
    }


def _offering_add_section(course: Course, school_year_id: int, level: int, section_id: int) -> None:
    """Şubeyi dersin o seviyedeki kapsamına ekler (yoksa kapsam kaydı açılır)."""
    kayit = CourseSectionOffering.objects.filter(
        course=course, school_year_id=school_year_id, level=level
    ).first()
    if kayit is None:
        CourseSectionOffering.objects.create(
            course=course, school_year_id=school_year_id, level=level, section_ids=[section_id]
        )
        return
    ids = [int(x) for x in kayit.section_ids or []]
    if section_id not in ids:
        kayit.section_ids = [*ids, section_id]
        kayit.save(update_fields=["section_ids", "updated_at"])


def _offering_remove_section(
    course: Course, school_year_id: int, level: int, section_id: int
) -> None:
    """Şubeyi dersin kapsamından çıkarır; kapsamı boşalan kayıt silinir."""
    kayit = CourseSectionOffering.objects.filter(
        course=course, school_year_id=school_year_id, level=level
    ).first()
    if kayit is None:
        return
    ids = [int(x) for x in kayit.section_ids or [] if int(x) != section_id]
    if ids:
        kayit.section_ids = ids
        kayit.save(update_fields=["section_ids", "updated_at"])
    else:
        kayit.delete()


def _replace_section_list(
    course: Course, school_year_id: int, section: Any, student_ids: list[int]
) -> None:
    """(ders, yıl, şube) listesini KALICI siler ve yeniden yazar.

    Aynı öğrencinin bu derste BAŞKA şubeden kalmış satırı da silinir (şube
    değiştirmiş öğrenci): teklik anahtarı (ders, yıl, öğrenci)'dir.
    """
    # `get_queryset()` SoftDeleteQuerySet döndürür — `hard_delete` tipli kalır.
    CourseEnrollment.all_objects.get_queryset().filter(
        course=course, school_year_id=school_year_id, section=section
    ).hard_delete()
    if not student_ids:
        return
    CourseEnrollment.all_objects.get_queryset().filter(
        course=course, school_year_id=school_year_id, student_id__in=student_ids
    ).hard_delete()
    CourseEnrollment.objects.bulk_create(
        [
            CourseEnrollment(
                course=course, school_year_id=school_year_id, section=section, student_id=sid
            )
            for sid in student_ids
        ]
    )


@transaction.atomic
def set_section_enrollment(
    *,
    course_id: int,
    school_year_id: int,
    section_id: int,
    student_ids: list[int],
    complement_course_id: int | None = None,
) -> dict[str, Any]:
    """Tek şubede seçmeli dersi alan öğrencileri TAMAMEN değiştirir.

    - Boş liste = "şubenin tamamı" (listesiz şube kuralı): satırlar silinir,
      şube kapsamda kalır.
    - Dolu liste şubeyi dersin kapsamına EKLER (listelenen şube, dersin
      okutulduğu şubedir — iki ayrı yerden girilmesi gerekmesin).
    - `complement_course_id` verilirse şubenin LİSTEDE OLMAYAN aktif
      öğrencileri o derse yazılır ("kalanları öbür derse ata": 9/A'nın bir
      grubu Kur'an-ı Kerim, kalanı Peygamberimizin Hayatı). Tamamlayıcı küme
      BOŞSA o ders için şube kapsamdan çıkarılır — listesiz şube "tamamı"
      demek olduğundan "bu şubede kimse almıyor" ancak böyle ifade edilir.

    Öğrenci o şubenin AKTİF öğrencisi olmalı; hata metni ad içermez (KVKK).
    """
    from apps.okul.models import ClassSection, Student, StudentStatus

    course = _elective_course(course_id)
    section = ClassSection.objects.filter(pk=section_id, school_year_id=school_year_id).first()
    if section is None:
        raise ValidationError(
            {"section_id": "Şube bu ders yılında bulunamadı (silinmiş olabilir)."}
        )
    level = int(section.class_level)
    if level not in (course.levels or []):
        raise ValidationError(
            {"section_id": f"'{course.name}' dersi {level_label(level)} düzeyinde okutulmuyor."}
        )

    ids: list[int] = []
    for raw in student_ids:
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValidationError({"student_ids": "Öğrenci seçimi geçersiz; listeden seçin."})
        ids.append(raw)
    ids = list(dict.fromkeys(ids))

    roster = set(
        Student.objects.filter(
            status=StudentStatus.ACTIVE,
            class_level=section.class_level,
            class_section=section.class_section,
        ).values_list("pk", flat=True)
    )
    yabanci = [sid for sid in ids if sid not in roster]
    if yabanci:
        raise ValidationError(
            {
                "student_ids": f"Seçilen öğrencilerden {len(yabanci)} tanesi {section.class_label} "
                "şubesinin aktif öğrencisi değil — listeyi yenileyip yeniden seçin."
            }
        )

    _replace_section_list(course, school_year_id, section, ids)
    if ids:
        _offering_add_section(course, school_year_id, level, int(section.pk))

    tamamlayici: dict[str, Any] | None = None
    if complement_course_id is not None:
        if complement_course_id == course_id:
            raise ValidationError({"complement_course_id": "Kalanlar aynı derse atanamaz."})
        diger = _elective_course(complement_course_id, field="complement_course_id")
        if level not in (diger.levels or []):
            raise ValidationError(
                {
                    "complement_course_id": f"'{diger.name}' dersi {level_label(level)} "
                    "düzeyinde okutulmuyor."
                }
            )
        kalan = sorted(roster - set(ids))
        _replace_section_list(diger, school_year_id, section, kalan)
        if kalan:
            _offering_add_section(diger, school_year_id, level, int(section.pk))
        else:
            _offering_remove_section(diger, school_year_id, level, int(section.pk))
        tamamlayici = {"course_id": diger.pk, "student_ids": kalan}

    return {"section_id": int(section.pk), "student_ids": ids, "complement": tamamlayici}


# --------------------------------------------------------------------------- #
# Şube değişikliği / nakil → seçmeli ders seçimi bekleyen öğrenci (07.10.2026)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class SectionChangeSummary:
    """Şube değişikliği köprüsünün özeti — aktarım raporu yalnız SAYI basar."""

    #: Yeni şubesi seçmeliyi bölünerek okuttuğu için seçim bekleyen öğrenci.
    pending: int = 0
    #: Eski şubelerin listelerinden silinen satır.
    removed_rows: int = 0


def _listed_course_ids(school_year_id: int, section_id: int) -> set[int]:
    """Şubede öğrenci listesiyle (bölünerek) okutulan seçmeliler."""
    return set(
        CourseEnrollment.objects.filter(
            school_year_id=school_year_id,
            section_id=section_id,
            student__deleted_at__isnull=True,
        )
        .values_list("course_id", flat=True)
        .distinct()
    )


@transaction.atomic
def handle_student_section_changes(student_ids: Iterable[int]) -> SectionChangeSummary:
    """Şubesi değişen ya da yeni kaydedilen öğrencilerin seçmeli listelerini toparlar.

    Okul uygulamasının köprüsüdür (öğrenci aktarımı, elle düzenleme, yeni kayıt;
    `okul.services.persons.notify_student_section_changes`). Her öğrenci için:

    1. Başka şubelerdeki liste satırları KATI silinir — liste güncel durumdur
       (`CourseEnrollment` docstring'i); dersleri öneri olarak saklanır.
    2. Yeni şubede öğrenci listeli seçmeli varsa öğrenci SEÇİM BEKLER
       (`PendingElectiveChoice`). Yoksa iş biter: listesiz ders şubenin
       tamamıdır, zorunlu ders şubeden türer.

    YALNIZ şubesi gerçekten değişen, yeni gelen ya da yeniden aktifleşen öğrenci
    verilir: hiçbir listede olmayan eski öğrenci o dersleri almıyor olabilir,
    onu bekletmek yanlış olurdu. Aktif ders yılı yoksa hiçbir şey yapılmaz.
    """
    from apps.dersler.models import PendingElectiveChoice
    from apps.okul import selectors as okul_selectors
    from apps.okul.models import ClassSection, Student, StudentStatus

    ids = sorted({int(x) for x in student_ids})
    year = okul_selectors.active_school_year()
    if not ids or year is None:
        return SectionChangeSummary()
    bekleyen = 0
    silinen = 0
    for ogrenci in Student.objects.filter(pk__in=ids):
        eski_bekleyen = PendingElectiveChoice.all_objects.get_queryset().filter(
            student=ogrenci, school_year=year
        )
        onerilen: set[int] = set()
        for onceki in eski_bekleyen:
            onerilen.update(int(x) for x in onceki.previous_course_ids or [])
        eski_bekleyen.hard_delete()

        sube = None
        if (
            ogrenci.status == StudentStatus.ACTIVE
            and ogrenci.class_level is not None
            and ogrenci.class_section
        ):
            sube = ClassSection.objects.filter(
                school_year=year,
                class_level=ogrenci.class_level,
                class_section=ogrenci.class_section,
            ).first()
        bayat = CourseEnrollment.all_objects.get_queryset().filter(
            student=ogrenci, school_year=year
        )
        if sube is not None:
            bayat = bayat.exclude(section=sube)
        onerilen.update(int(x) for x in bayat.values_list("course_id", flat=True))
        sayi, _ = bayat.hard_delete()
        silinen += sayi

        if sube is None or not _listed_course_ids(int(year.pk), int(sube.pk)):
            continue
        PendingElectiveChoice.objects.create(
            student=ogrenci,
            school_year=year,
            section=sube,
            previous_course_ids=sorted(onerilen),
        )
        bekleyen += 1
    return SectionChangeSummary(pending=bekleyen, removed_rows=silinen)


@transaction.atomic
def resolve_elective_choice(
    *, student_id: int, course_ids: list[int], school_year_id: int
) -> dict[str, Any]:
    """Seçim bekleyen öğrencinin şubesindeki listeli seçmelilerden aldıklarını yazar.

    Öğrenci ölçeğinde TAM DEĞİŞTİRMEDİR: şubenin listeli dersleri arasında
    seçilenlerin listesine öğrenci eklenir, seçilmeyenlerden çıkarılır; boş seçim
    "bu şubede bölünerek okutulan derslerin hiçbirini almıyor" demektir. Çıkarma
    bir listeyi BOŞALTIRSA ders o şubenin kapsamından düşer — listesiz şube
    "şubenin tamamı" demek olduğundan öbür türlü ders bütün şubeye geçerdi
    (`set_section_enrollment` tamamlayıcı kuralının aynısı). Hata metni ad
    içermez (KVKK).
    """
    from apps.dersler.models import PendingElectiveChoice
    from apps.okul.models import Student, StudentStatus

    bekleyen = (
        PendingElectiveChoice.objects.filter(student_id=student_id, school_year_id=school_year_id)
        .select_related("section")
        .first()
    )
    if bekleyen is None:
        raise ValidationError(
            {
                "student_id": "Bu öğrenci için bekleyen seçmeli ders seçimi yok; seçim başka "
                "bir pencereden kaydedilmiş olabilir."
            }
        )
    sube = bekleyen.section
    ogrenci = Student.objects.filter(pk=student_id, status=StudentStatus.ACTIVE).first()
    if (
        ogrenci is None
        or sube.deleted_at is not None
        or (ogrenci.class_level, ogrenci.class_section) != (sube.class_level, sube.class_section)
    ):
        raise ValidationError(
            {"student_id": "Öğrencinin şubesi seçim beklerken değişti; listeyi yenileyin."}
        )

    secilen: set[int] = set()
    for raw in course_ids:
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ValidationError({"course_ids": "Ders seçimi geçersiz; listeden seçin."})
        secilen.add(raw)
    listeli = _listed_course_ids(school_year_id, int(sube.pk))
    yabanci = secilen - listeli
    if yabanci:
        raise ValidationError(
            {
                "course_ids": f"Seçilen derslerden {len(yabanci)} tanesi {sube.class_label} "
                "şubesinde öğrenci listesiyle okutulmuyor; listeyi yenileyin."
            }
        )

    for course_id in sorted(listeli):
        satirlar = CourseEnrollment.all_objects.get_queryset().filter(
            course_id=course_id, school_year_id=school_year_id, student_id=student_id
        )
        if course_id in secilen:
            # Teklik (ders, yıl, öğrenci)'dir: başka şubeden kalmış satır düşer.
            satirlar.exclude(section=sube).hard_delete()
            if not satirlar.filter(section=sube, deleted_at__isnull=True).exists():
                CourseEnrollment.objects.create(
                    course_id=course_id,
                    school_year_id=school_year_id,
                    section=sube,
                    student_id=student_id,
                )
            continue
        satirlar.filter(section=sube).hard_delete()
        if not CourseEnrollment.objects.filter(
            course_id=course_id, school_year_id=school_year_id, section=sube
        ).exists():
            ders = Course.objects.get(pk=course_id)
            _offering_remove_section(ders, school_year_id, int(sube.class_level), int(sube.pk))
    bekleyen.hard_delete()
    return {
        "student_id": int(student_id),
        "section_id": int(sube.pk),
        "course_ids": sorted(secilen),
    }


def forget_student_enrollments(student_id: int) -> None:
    """KVKK: ayrılan/silinen öğrencinin seçmeli listeleri ve bekleyen seçimi KATI silinir.

    `persons.register_student_forget_hook` ile bağlanır (`DerslerConfig.ready`) —
    fotoğraf ve BEP kaydının emsali. Ders seçimi öğrencinin kişisel verisidir;
    öğrenci okuldan ayrılınca tutulması için sebep kalmaz (KVKK md. 7/1).
    """
    from apps.dersler.models import PendingElectiveChoice

    CourseEnrollment.all_objects.get_queryset().filter(student_id=student_id).hard_delete()
    PendingElectiveChoice.all_objects.get_queryset().filter(student_id=student_id).hard_delete()
