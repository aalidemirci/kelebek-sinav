"""Sınav muafiyeti (19.12.2026, kullanıcı kararları).

İstek: Özel Eğitim Hizmetleri Yönetmeliği md. 24/1-ç'deki yabancı dil dersi
muafiyetinin programda karşılığı olsun — öğrenciyi bir dersin sınavından çıkaran
kayıt. Kararlar (19.12.2026):

1. Kayıt GENELDİR ve GEREKÇESİZDİR: yalnız (öğrenci, ders). Gerekçe, kategori,
   tarih, açıklama ya da serbest metin alanı YOKTUR ve EKLENMEZ.
2. KALICIDIR: o dersin bütün sınav oturumlarında öğrenci katılımcı sayılmaz
   (`participants.resolve_session` süzer); idareci kaldırana ya da öğrenci
   ayrılana kadar geçerlidir (BEP listesinin düzeni).
3. Sınav tedbirleri ekranında girilir.
4. Basılı bilgi YALNIZ idare özetidir (`session_exempt_rows`): salonlara giden
   belgelerde öğrenci zaten yoktur (katılımcı değildir), adı hiçbir kâğıtta
   "muaf" diye geçmez.
5. Oturum ekranı SESSİZDİR: muafiyet uyarı, sayı ya da rozet üretmez.

KVKK (md. 6'ya işaret eder — yabancı dil dersinden muafiyet ÖEHY md. 24/1-ç gereği üç
yetersizlik türünden birini düşündürür): BEP kaydının korumaları aynen geçerlidir.
Öğrenci bağı şifreli metindir (düz FK "şu numaralı öğrenci şu dersten muaf" derdi);
teklik ve süzme burada, Python'dadır; çözülemeyen bağ ATLANIR, asla silinmez.
Satırlar KATI silinir. Hata ve günlük metni öğrenci kimliği taşımaz.
"""

from __future__ import annotations

import logging
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.okul import selectors as okul_selectors
from apps.okul.models import Student, StudentStatus
from apps.sinav import reports
from apps.sinav.models import ExamExemption, ExamSession, SeatAssignment

logger = logging.getLogger("kelebek_sinav.sinav")


def _ref_id(ref: str | None) -> int | None:
    """Şifreli bağdan öğrenci pk'si; çözülemeyen/bozuk değer → None (satır atlanır)."""
    text = (ref or "").strip()
    return int(text) if text.isdigit() else None


def _rows() -> list[tuple[ExamExemption, int]]:
    """(satır, öğrenci pk) — bağı çözülemeyen ve dersi silinmiş satır atlanır.

    Soft-delete ileri FK'da süzmez (CLAUDE.md §2): dersin canlılığı elle sorulur.
    """
    sonuc: list[tuple[ExamExemption, int]] = []
    for row in ExamExemption.objects.select_related("course").order_by("pk"):
        student_id = _ref_id(row.student_ref)
        if student_id is None or row.course.deleted_at is not None:
            continue
        sonuc.append((row, student_id))
    return sonuc


def exemption_index() -> dict[int, set[int]]:
    """Ders pk → o dersin sınavından muaf öğrenci pk'leri (katılımcı çözümünün süzgeci)."""
    index: dict[int, set[int]] = {}
    for row, student_id in _rows():
        index.setdefault(row.course_id, set()).add(student_id)
    return index


def exemption_list() -> list[dict[str, Any]]:
    """Liste ekranı satırları — sınıf/şube, okul no, ders sırasıyla (ad şifreli: TB3)."""
    purge_stale()
    rows = _rows()
    students = {s.pk: s for s in Student.objects.filter(pk__in=[sid for _, sid in rows])}
    items = [
        {
            "id": row.pk,
            "student_number": students[sid].student_number,
            "full_name": students[sid].full_name,
            "class_label": students[sid].class_label,
            "course_id": row.course_id,
            "course_name": row.course.name,
        }
        for row, sid in rows
        if sid in students
    ]
    items.sort(
        key=lambda item: (
            reports.class_label_sort_key(str(item["class_label"])),
            reports.student_number_sort_key(str(item["student_number"])),
            _tr_key(str(item["course_name"])),
        )
    )
    return items


def _tr_key(value: str) -> Any:
    from apps.okul.normalize import tr_sort_key

    return tr_sort_key(value)


def course_options() -> list[dict[str, Any]]:
    """Muafiyet girilebilecek dersler: aktif ve sınavı olan dersler, Türkçe sıralı.

    `levels` ön yüzde süzmek için DEĞİL bilgi içindir; "ders öğrencinin sınıf
    düzeyinde okutuluyor mu" denetimi `add_exemption`dadır (tek doğruluk kaynağı).
    """
    from apps.dersler.models import Course, CourseExamMode

    dersler = Course.objects.filter(is_active=True).exclude(exam_mode=CourseExamMode.NONE)
    return [
        {"id": course.pk, "name": course.name, "levels": list(course.levels or [])}
        for course in sorted(dersler, key=lambda c: _tr_key(c.name))
    ]


@transaction.atomic
def add_exemption(student_number: str, course_id: int) -> ExamExemption:
    """Öğrenciyi bir dersin sınavlarından muaf kaydeder (okul numarasıyla).

    Ret metinleri öğrencinin adını ya da başka bir kaydın varlığını söylemez;
    okul numarası idarecinin az önce yazdığı değerdir.
    """
    from apps.dersler.models import Course, CourseExamMode

    number = (student_number or "").strip()
    if not number:
        raise ValidationError("Okul numarası yazın.")
    student = okul_selectors.find_student_by_number(number)
    if student is None or student.status != StudentStatus.ACTIVE:
        raise ValidationError("Bu okul numarasıyla aktif öğrenci bulunamadı.")
    course = Course.objects.filter(pk=course_id, is_active=True).first()
    if course is None or course.exam_mode == CourseExamMode.NONE:
        raise ValidationError("Ders bulunamadı ya da bu dersin sınavı yok.")
    if student.class_level not in {int(level) for level in (course.levels or [])}:
        raise ValidationError(
            f"{course.name} dersi öğrencinin sınıf düzeyinde okutulmuyor; muafiyet "
            "öğrencinin aldığı bir ders için girilir."
        )
    if int(student.pk) in exemption_index().get(course.pk, set()):
        raise ValidationError("Bu öğrenci bu dersten zaten muaf kayıtlı.")
    row: ExamExemption = ExamExemption.objects.create(student_ref=str(student.pk), course=course)
    return row


@transaction.atomic
def remove_exemption(row: ExamExemption) -> None:
    """Muafiyeti kaldırır — iz bırakmaz (katı silme)."""
    row.hard_delete()


@transaction.atomic
def delete_all() -> int:
    """KVKK düğmesinin muafiyet ayağı: BÜTÜN muafiyet kayıtları KATI silinir."""
    removed, _ = ExamExemption.all_objects.get_queryset().all().hard_delete()
    logger.info("Sınav muafiyeti kayıtları silindi: %s kayıt", removed)
    return int(removed)


@transaction.atomic
def forget_student(student_id: int) -> None:
    """Ayrılan/silinen öğrencinin muafiyet kayıtlarını KATI siler (forget kancası)."""
    for row in ExamExemption.all_objects.all():
        if _ref_id(row.student_ref) == student_id:
            row.hard_delete()


@transaction.atomic
def move_course(*, duplicate_id: int, canonical_id: int) -> int:
    """Ders birleştirmenin muafiyet ayağı: kayıtlar asıl derse taşınır; taşınan sayı.

    Öğrenci iki dersten de muafsa kopya satır KATI silinir. Bağı çözülemeyen satır da
    taşınır (silinmez): teklik sorulamaz ama yetim kalırsa muafiyet sessizce düşerdi.
    """
    kayitli = {
        _ref_id(ref)
        for ref in ExamExemption.objects.filter(course_id=canonical_id).values_list(
            "student_ref", flat=True
        )
    }
    tasinan = 0
    for row in ExamExemption.all_objects.filter(course_id=duplicate_id):
        student_id = _ref_id(row.student_ref)
        if student_id is not None and student_id in kayitli:
            row.hard_delete()
            continue
        row.course_id = canonical_id
        row.save(update_fields=["course", "updated_at"])
        tasinan += 1
    return tasinan


def purge_stale() -> int:
    """Aktif olmayan/silinmiş öğrencinin muafiyet kayıtlarını siler; silinen öğrenci sayısı.

    `forget_student` kancasına uğramadan durumu değişen öğrenci için sigorta
    (BEP `purge_stale` deseni). Çözülemeyen bağa DOKUNULMAZ.
    """
    referenced = {sid for _, sid in _rows()}
    if not referenced:
        return 0
    alive = set(
        Student.objects.filter(pk__in=list(referenced), status=StudentStatus.ACTIVE).values_list(
            "pk", flat=True
        )
    )
    stale = referenced - alive
    for student_id in stale:
        forget_student(student_id)
    if stale:
        logger.info("Sınav muafiyeti kayıtları temizlendi: %s öğrenci", len(stale))
    return len(stale)


def session_exempt_rows(session: ExamSession) -> list[dict[str, Any]]:
    """İdare özetinin "muafiyet nedeniyle bu sınava girmeyen öğrenciler" satırları.

    Güncel katılımcı çözümünden türer (saklanmaz): muafiyet olmasaydı bu oturuma
    girecek olan öğrenciler. Yalnız idare özetinde basılır (kullanıcı kararı).

    Yerleşimde KOLTUĞU olan öğrenci listelenmez: muafiyet dağıtımdan sonra girilmiştir
    ve belge "salona yerleştirilmemiştir" der. Sınav yapıldıysa bu kalıcıdır; yapılmadıysa
    oturum yeniden dağıtılınca öğrenci listeye girer.
    """
    from apps.sinav import participants

    resolution = participants.resolve_session(session)
    oturan = set(
        SeatAssignment.objects.filter(session=session)
        .exclude(student=None)
        .values_list("student_id", flat=True)
    )
    items = [
        {
            "student_number": p.student_number,
            "full_name": p.full_name,
            "class_label": f"{p.class_level}/{p.class_section}",
            "course_name": p.course_name,
        }
        for course in resolution.courses
        for p in course.exempt
        if p.student_id not in oturan
    ]
    items.sort(
        key=lambda item: (
            reports.class_label_sort_key(str(item["class_label"])),
            reports.student_number_sort_key(str(item["student_number"])),
        )
    )
    return items
