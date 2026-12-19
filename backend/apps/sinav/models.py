"""sinav modelleri — salon (F2) + oturum (F3) + kitapçık (F5) + takvim (F6) + gözetmen (F7).

OYS `sinav_islemleri/models.py`'den UYARLA (tasarım §11): `created_by` ve User
FK'ları düşer (onay/beyan damgaları ad-snapshot + zaman olarak kalır — B12),
`linked_section` → okul.ClassSection, Course → dersler.Course, Semester →
okul.SchoolTerm; SeatAssignment/ExamAttendanceRecord ad snapshot'ları
EncryptedCharField (U3). Gözetmen modelleri F7 ile tamamlandı.
"""

from __future__ import annotations

from django.db import models

from apps.okul.models import ProximityMode, SectionSpreadMode, SeparationMode
from shared.crypto import EncryptedCharField
from shared.models import BaseModel


class NumberingScheme(models.TextChoices):
    """Koltuk numaralandırma düzeni (dönemlik kılavuz: S düzeni varsayılan)."""

    S_PATTERN = "S_PATTERN", "S düzeni"
    STRAIGHT = "STRAIGHT", "Düz"


class DeskType(models.TextChoices):
    SINGLE = "SINGLE", "Tekli"
    DOUBLE = "DOUBLE", "İkili"
    TRIPLE = "TRIPLE", "Üçlü"


class FurnitureKind(models.TextChoices):
    DOOR = "DOOR", "Kapı"
    BLACKBOARD = "BLACKBOARD", "Yazı tahtası"
    SMART_BOARD = "SMART_BOARD", "Akıllı tahta"
    TEACHER_DESK = "TEACHER_DESK", "Öğretmen masası"


class ExamRoomGroup(BaseModel):
    """Derslik kümesi — "Sabah", "Öğle", "Zemin Kat" gibi seçim kolaylığı etiketi.

    GEREKÇE (kullanıcı, 31.08.2026): ikili eğitim yapan okullarda
    `generate_section_rooms` her şube için bir derslik üretir; salon listesi
    kalabalıklaşır ve sınav sihirbazında tek tek işaretlemek zorlaşır. Küme
    çipiyle "Sabah"ın tüm derslikleri tek tıkla seçilir.

    `ExamRoom.block` ile KARIŞTIRILMAZ: blok/kat serbest konum bilgisidir ve
    resmî salon evrakının başlığına basılır (r1_salon_evraki) — küme adı evraka
    girmez, yalnız seçim aracıdır. Küme kimliği hiçbir oturum kaydına yazılmaz;
    `ExamSessionRoom` somut salon satırları tutmaya devam eder.

    Üyelik TEKtir: bir salon en çok bir kümededir (`ExamRoom.group`).
    Kişisel veri içermez.
    """

    name = models.CharField("küme adı", max_length=60)
    order = models.PositiveSmallIntegerField("sıra", default=0)

    class Meta:
        verbose_name = "derslik kümesi"
        verbose_name_plural = "derslik kümeleri"
        ordering = ["order", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examroomgroup_name_alive",
            )
        ]

    def __str__(self) -> str:
        return self.name


class ExamRoom(BaseModel):
    """Sınav salonu — 2D yerleşim planı + numaralandırma düzeni.

    `layout_plan` JSON şeması SERVİS katmanında doğrulanır (`layout.py`);
    kapasite plandaki aktif sıra hücrelerinden hesaplanır, ayrıca alan olarak
    tutulmaz. `linked_section` "bu salon 11-C'nin dersliğidir" eşlemesidir —
    klasik (kendi dersliğinde) düzenin ve KENDI_DERSLIGINDE sabit kuralının
    temeli. Kişisel veri içermez.
    """

    name = models.CharField(
        "salon adı",
        max_length=80,
        db_index=True,
        help_text="Örn. 'D-204', 'Fen Laboratuvarı'.",
    )
    block = models.CharField(
        "blok / kat",
        max_length=80,
        blank=True,
        default="",
        help_text="Serbest konum bilgisi (örn. 'A Blok 2. Kat'). Salon evrakına BASILIR.",
    )
    group = models.ForeignKey(
        ExamRoomGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rooms",
        verbose_name="derslik kümesi",
        help_text="Yalnız seçim kolaylığı (ör. Sabah/Öğle); evraka basılmaz.",
    )
    linked_section = models.ForeignKey(
        "okul.ClassSection",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="exam_rooms",
        verbose_name="bağlı şube",
        help_text="Salon bir şubenin dersliğiyse o şube (klasik düzen eşlemesi).",
    )
    layout_plan = models.JSONField(
        "yerleşim planı",
        default=dict,
        blank=True,
        help_text="2D plan: grid + sıralar (tekli/ikili/üçlü) + mobilya. "
        "Şema layout.validate_layout_plan ile doğrulanır.",
    )
    numbering_scheme = models.CharField(
        "numaralandırma",
        max_length=10,
        choices=NumberingScheme.choices,
        default=NumberingScheme.S_PATTERN,
    )
    is_active = models.BooleanField(
        "aktif",
        default=True,
        help_text="Pasif salon yeni oturum planlamasında seçilemez; kayıt silinmez.",
    )

    class Meta:
        verbose_name = "sınav salonu"
        verbose_name_plural = "sınav salonları"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examroom_name_alive",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class ExamSessionType(models.TextChoices):
    SCHOOL = "SCHOOL", "Okul"
    DISTRICT = "DISTRICT", "İlçe"
    PROVINCE = "PROVINCE", "İl"
    NATIONAL = "NATIONAL", "Ülke"


class LayoutMode(models.TextChoices):
    """Oturum düzeyinde düzen — kelebek veya kendi dersliğinde (K16)."""

    BUTTERFLY = "BUTTERFLY", "Kelebek"
    HOME_CLASSROOM = "HOME_CLASSROOM", "Kendi dersliğinde"


class ExamSessionStatus(models.TextChoices):
    DRAFT = "DRAFT", "Taslak"
    DISTRIBUTED = "DISTRIBUTED", "Dağıtıldı"
    APPROVED = "APPROVED", "Onaylandı"
    ARCHIVED = "ARCHIVED", "Arşiv"


class ParticipantType(models.TextChoices):
    """Oturum dersi katılımcı atama yolu.

    OYS'deki üçüncü tip (GROUPS — şube içi ders grupları) ALINMADI: gruplar
    OYS'de ders programı çekirdeğinden (LessonGroup/SectionGroup) türer ve o
    zincir KS'ye taşınmadı (tasarım §11 ALMA). LEVEL + SECTIONS lise ortak
    sınav pratiğini karşılar (TB7). Seçmeliyi şubenin bir kısmı alıyorsa
    karşılığı yeni bir tip DEĞİL, ders havuzundaki şube öğrenci listesidir
    (`dersler.CourseEnrollment`, 19.09.2026, tasarım §7.3): SECTIONS çözümü
    listeli şubede yalnız listedekileri alır.
    """

    # Etiketler docs/sozluk.md "Katılımcılar" kararıdır; FE `PARTICIPANT_TYPE_TR`
    # ile AYNI sözcükler (evrak ve API `participant_label` buradan beslenir).
    LEVEL = "LEVEL", "Sınıf düzeyinin tamamı"
    SECTIONS = "SECTIONS", "Seçili şubeler"
    # Mazeret sınavı (19.09.2026, kullanıcı kararı): katılımcılar, bu satıra
    # BAĞLANMIŞ yoklama kayıtlarından yalnız hâlâ "Mazeretli" olanlardır
    # (`ExamAttendanceRecord.makeup_course`). Satır elle eklenmez; Mazeret Takibi
    # ekranı `services_makeup.create_makeup_session` ile açar.
    MAKEUP = "MAKEUP", "Mazeretli öğrenciler"


#: Takvim girdisinin kapsamı YALNIZ düzey/şubedir (CLAUDE.md §3 "üçüncü tip yok");
#: mazeretli öğrenci kapsamı yalnız mazeret sınavı OTURUMUNDA vardır.
CALENDAR_PARTICIPANT_CHOICES = [
    (ParticipantType.LEVEL.value, ParticipantType.LEVEL.label),
    (ParticipantType.SECTIONS.value, ParticipantType.SECTIONS.label),
]


class ExamSession(BaseModel):
    """Sınav oturumu — tarih/saat + düzen + durum.

    Düzen oturum düzeyindedir (K3); gözetmen opsiyoneldir (U2, varsayılan
    kapalı). Adım 0 nakil ön kontrol onayı beyan damgasıyla oturuma yazılır
    (transfer_check_* — B10: veri sorgusu yok, kullanıcı beyanı + ad + zaman).
    Yalnız TASLAK durumda düzenlenebilir; durum geçişleri serviste. Onay
    damgaları (approved_*) tek kullanıcıda da KORUNUR — basılı evrakın resmî
    değeri damgaya dayanır (tasarım B12). Oturum tanımı kişisel veri içermez;
    öğrenci verisi snapshot ALT-modellerindedir.
    """

    name = models.CharField("oturum adı", max_length=120)
    exam_date = models.DateField("sınav tarihi", db_index=True)
    start_time = models.TimeField("başlangıç saati")
    duration_minutes = models.PositiveSmallIntegerField(
        "süre (dk)",
        default=40,
        help_text="Oturumun varsayılan süresi (40 dk); ders bazlı süre ezilebilir.",
    )
    session_type = models.CharField(
        "tür", max_length=10, choices=ExamSessionType.choices, default=ExamSessionType.SCHOOL
    )
    layout_mode = models.CharField(
        "düzen", max_length=14, choices=LayoutMode.choices, default=LayoutMode.BUTTERFLY
    )
    # Kız/erkek ayrışması (20.09.2026): yeni oturum okul varsayılanıyla açılır
    # (`SchoolConfig.default_separation_mode`), yalnız TASLAKken değiştirilir ve
    # dağıtımda `distribution_params`a yazılır (R8 basabilsin). Klasik düzende
    # (kendi dersliğinde) UYGULANMAZ — K6 kullanıcı kararı.
    separation_mode = models.CharField(
        "kız/erkek ayrışması",
        max_length=8,
        choices=SeparationMode.choices,
        default=SeparationMode.NONE,
    )
    # Şube dağılımı (25.10.2026): ayrışma kuralıyla aynı düzen — okul varsayılanıyla
    # açılır (`SchoolConfig.default_section_spread`), yalnız TASLAKken değiştirilir,
    # dağıtımda `distribution_params`a yazılır (R8 adını basar). Klasik düzende
    # anlamı yoktur: şube zaten kendi dersliğindedir.
    section_spread = models.CharField(
        "şube dağılımı",
        max_length=10,
        choices=SectionSpreadMode.choices,
        default=SectionSpreadMode.TOGETHER,
    )
    # Yakınlık önceliği (06.11.2026): şube dağılımıyla aynı düzen. Etkin değeri
    # `services.effective_proximity_mode` verir: klasik düzende ve katı dağıtımda kapalıdır.
    proximity_mode = models.CharField(
        "yakınlık önceliği",
        max_length=10,
        choices=ProximityMode.choices,
        default=ProximityMode.STANDARD,
    )
    proctors_enabled = models.BooleanField(
        "gözetmen modülü", default=False, help_text="U2 — varsayılan kapalı."
    )
    semester = models.ForeignKey(
        "okul.SchoolTerm",
        on_delete=models.PROTECT,
        related_name="exam_sessions",
        verbose_name="dönem",
    )
    status = models.CharField(
        "durum",
        max_length=12,
        choices=ExamSessionStatus.choices,
        default=ExamSessionStatus.DRAFT,
        db_index=True,
    )
    distribution_params = models.JSONField(
        "dağıtım parametreleri",
        default=dict,
        blank=True,
        help_text="Seed, mod ve opsiyonlar (dağıtım motoru yazar; seed R8'de basılır).",
    )
    # Adım 0 — nakil ön kontrol beyanı (Yönerge md. 5/1-v): kim/ne zaman.
    # OYS'de User FK'siydi; tek kullanıcıda beyan sahibi ad SNAPSHOT'ı yeter.
    transfer_check_confirmed_by_name = models.CharField(
        "nakil kontrolünü onaylayan", max_length=128, blank=True, default=""
    )
    transfer_check_confirmed_at = models.DateTimeField(
        "nakil kontrolü onay zamanı", null=True, blank=True
    )
    approved_by_name = models.CharField("onaylayan", max_length=128, blank=True, default="")
    approved_at = models.DateTimeField("onay zamanı", null=True, blank=True)
    # Onay anındaki kural ihlali SAYISI (31.10.2026): >0 ise oturum idarenin açık
    # kabulüyle, ihlallerle onaylanmıştır — R8 bunu basar. Kalıcı kayıttır: sonradan
    # yeniden doğrulama (anonim arşiv) onay anının sonucunu değiştiremez. Yeniden
    # açmada sıfırlanır.
    approved_violation_count = models.PositiveIntegerField("onaydaki kural ihlali", default=0)
    # F27: arşiv saklama süresi dolunca snapshot'lar anonimleştirilir (geri
    # dönüşsüz — F8'de elle tetikli); damga doluysa oturum anonimleşmiştir.
    anonymized_at = models.DateTimeField("anonimleştirme zamanı", null=True, blank=True)
    # Mazeret sınavı oturumu (19.09.2026): dersleri yalnız "Mazeretli öğrenciler"
    # satırlarıdır. Bu oturumda sınava girmeyene İKİNCİ mazeret sınavı açılmaz
    # (Ortaöğretim Kurumları Yön. md. 48/1 "bir defaya mahsus"; ülke/il/ilçe
    # geneli sınavlarda ayrıca Yönerge md. 5/1-çç).
    is_makeup = models.BooleanField("mazeret sınavı", default=False)
    # Bireysel soru dosyası seçimi/yüklemesi/kaldırması bu damgayı ilerletir
    # (20.09.2026). Satırlar KATI silindiği için kendi `updated_at`'leri kaldırmayı
    # anlatamaz; kitapçık üretiminin bayatlığı bu damgaya karşı da ölçülür. Kimlik
    # taşımaz: yalnız "bu oturumda bireysel dosyaya dokunuldu" der.
    individual_changed_at = models.DateTimeField(
        "bireysel soru dosyası değişim zamanı", null=True, blank=True
    )

    class Meta:
        verbose_name = "sınav oturumu"
        verbose_name_plural = "sınav oturumları"
        ordering = ["-exam_date", "start_time"]

    def __str__(self) -> str:
        return f"{self.name} — {self.exam_date}"

    @property
    def is_draft(self) -> bool:
        return self.status == ExamSessionStatus.DRAFT


class ExamSessionCourse(BaseModel):
    """Oturumdaki bir ders + TEK seviye + katılımcı tanımı.

    OYS Tur 241 dersi (CLAUDE.md §3): her satır tek seviyeye bağlıdır —
    "Matematik — 9. Sınıf" ve "Matematik — 10. Sınıf" ayrı satırlar. Soru
    dosyası ve çakışma grubu satır bazında seviyeye ayrışır. Katılımcı
    referansları JSON id listeleridir (`section_ids`) — nihai öğrenci listesi
    katılımcı çözümleyiciden anlık türetilir, burada KİŞİSEL VERİ TUTULMAZ.
    `shared_booklet` ("ortak kitapçık"): aynı dersin oturumdaki TÜM satırları
    tek kitapçıkla giriyorsa tek çakışma grubu sayılır — bayrak kardeş
    satırlarda senkron tutulur (servis doğrular).
    """

    session = models.ForeignKey(
        ExamSession, on_delete=models.CASCADE, related_name="courses", verbose_name="oturum"
    )
    course = models.ForeignKey(
        "dersler.Course",
        on_delete=models.PROTECT,
        related_name="session_courses",
        verbose_name="ders",
    )
    duration_minutes = models.PositiveSmallIntegerField(
        "süre (dk)", null=True, blank=True, help_text="Boş = oturum süresi."
    )
    participant_type = models.CharField(
        "katılımcı tipi", max_length=10, choices=ParticipantType.choices
    )
    level = models.PositiveSmallIntegerField(
        "seviye",
        null=True,
        blank=True,
        help_text="Satırın tek seviyesi (0 = Hazırlık). Servis katmanı zorunlu kılar.",
    )
    section_ids = models.JSONField(
        "şube id'leri",
        default=list,
        blank=True,
        help_text="SECTIONS tipi için okul.ClassSection id.",
    )
    shared_booklet = models.BooleanField(
        "ortak kitapçık",
        default=False,
        help_text="Karma seviyeler tek kitapçık/tek çakışma grubu.",
    )

    class Meta:
        verbose_name = "oturum dersi"
        verbose_name_plural = "oturum dersleri"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "course", "level"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examsessioncourse_level_alive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.session_id} — {self.course} ({self.level})"


class ExamSessionRoom(BaseModel):
    """Oturumda kullanılacak salon."""

    session = models.ForeignKey(
        ExamSession, on_delete=models.CASCADE, related_name="rooms", verbose_name="oturum"
    )
    room = models.ForeignKey(
        ExamRoom, on_delete=models.PROTECT, related_name="session_rooms", verbose_name="salon"
    )
    order = models.PositiveSmallIntegerField(
        "kullanım sırası", default=0, help_text="Dağıtım/paketleme salon sırası."
    )
    capacity_override = models.PositiveSmallIntegerField(
        "kapasite sınırı",
        null=True,
        blank=True,
        help_text="Boş = plandan hesaplanan kapasite.",
    )

    class Meta:
        verbose_name = "oturum salonu"
        verbose_name_plural = "oturum salonları"
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "room"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examsessionroom_alive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.session_id} — {self.room}"


class SeatStatus(models.TextChoices):
    NORMAL = "NORMAL", "Normal"
    PINNED = "PINNED", "Sabit"  # yerleştirme kuralı yerleştirmesi
    MANUAL = "MANUAL", "Elle taşındı"  # önizleme takası


class SeatAssignment(BaseModel):
    """Yerleşim — bir öğrencinin oturumdaki koltuğu (SNAPSHOT deseni).

    Ad/no/şube SNAPSHOT'tır: yerleşim arşivi yıllar sonra denetimde açılabilir;
    kaynak kayıt değişse de evrak tutarlı kalır. `full_name` snapshot'ı
    ŞİFRELİDİR (U3, tasarım §5 — kaynak şifreli olup kopya düz kalsaydı
    şifreleme anlamsızlaşırdı); okul no ve sınıf etiketi düz kalır (süzgeç ve
    sıralama bunlara dayanır). Koltuk kimliği (desk_row, desk_col, slot) +
    rota numarası (seat_no) salon planından gelir; koordinatlar plandan
    yeniden türetilir, burada tutulmaz.
    """

    session = models.ForeignKey(
        ExamSession,
        on_delete=models.CASCADE,
        related_name="seat_assignments",
        verbose_name="oturum",
    )
    student = models.ForeignKey(
        "okul.Student",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="exam_seat_assignments",
        verbose_name="öğrenci",
        help_text="Anonimleştirilmiş arşivde boş (F27) — canlı yerleşimde her zaman dolu.",
    )
    # Snapshot alanları (arşiv tutarlılığı — kaynak değişse de evrak sabit).
    full_name = EncryptedCharField("ad soyad (snapshot)", max_length=150)
    student_number = models.CharField("okul no (snapshot)", max_length=20)
    class_label = models.CharField("sınıf/şube (snapshot)", max_length=12)
    room = models.ForeignKey(
        ExamRoom,
        on_delete=models.PROTECT,
        related_name="seat_assignments",
        verbose_name="salon",
    )
    desk_row = models.PositiveSmallIntegerField("sıra satırı")
    desk_col = models.PositiveSmallIntegerField("sıra sütunu")
    slot = models.PositiveSmallIntegerField("sıra içi pozisyon")
    seat_no = models.PositiveSmallIntegerField("koltuk no")
    status = models.CharField(
        "durum", max_length=8, choices=SeatStatus.choices, default=SeatStatus.NORMAL
    )
    conflict_group = models.CharField(
        "çakışma grubu",
        max_length=24,
        help_text="Motor anahtarı: '<course_id>:<level>' veya '<course_id>:*'.",
    )
    # AYRIŞMA ANAHTARI SNAPSHOT'I (20.09.2026): arşiv oturumun yeniden
    # doğrulanması ve R8 yeniden basımı canlı öğrenci verisine bağlı kalmasın
    # (ad/no/şube snapshot deseniyle aynı gerekçe). Kaynağı şifreli olduğu için
    # kopyası da ŞİFRELİDİR; F27 anonimleştirmesinde ad/no ile birlikte boşalır.
    separation_key = EncryptedCharField(
        "ayrışma anahtarı (snapshot)", max_length=1, blank=True, default=""
    )

    class Meta:
        verbose_name = "yerleşim"
        verbose_name_plural = "yerleşimler"
        ordering = ["room_id", "seat_no"]
        constraints = [
            # Bir koltuğa tek öğrenci; bir öğrenciye oturumda tek koltuk (canlı).
            models.UniqueConstraint(
                fields=["session", "room", "seat_no"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_seat_session_room_seat_alive",
            ),
            models.UniqueConstraint(
                fields=["session", "student"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_seat_session_student_alive",
            ),
        ]
        indexes = [
            models.Index(fields=["session", "room"], name="sinav_seat_session_room_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.session_id}/{self.room_id} #{self.seat_no} — No {self.student_number}"


class ExcuseStatus(models.TextChoices):
    PENDING = "PENDING", "Beklemede"
    # Mevzuat "mazeret" der (Yönerge md. 5/1-y); "özürlü" engellilik çağrışımı
    # taşıdığından kullanılmaz (docs/sozluk.md).
    EXCUSED = "EXCUSED", "Mazeretli"
    UNEXCUSED = "UNEXCUSED", "Mazeretsiz"


class ExamAttendanceRecord(BaseModel):
    """Sınava GİRMEYEN öğrenci kaydı + mazeret durumu.

    Yalnız DURUM kaydı — belge dosyası YÜKLENMEZ; `note` alanına belge
    no/tarih yazılır (mevzuat: mazeret sınav tarihinden itibaren en geç 5 iş
    günü içinde yazılı bildirilir — Yönerge md. 5/1-y). Snapshot alanları
    SeatAssignment deseniyle; `full_name` ŞİFRELİDİR (U3). İşaretleme yalnız
    ONAYLI/ARŞİV oturumda (yerleşim kesinleşmeden yoklama anlamsız); mazeret
    güncellemesi ARŞİVDE DE açıktır — belge günler sonra gelir, arşiv
    salt-okunurluğu yerleşim evrakı içindir, idari yoklama süreci değil.
    """

    session = models.ForeignKey(
        ExamSession,
        on_delete=models.CASCADE,
        related_name="attendance_records",
        verbose_name="oturum",
    )
    student = models.ForeignKey(
        "okul.Student",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="exam_attendance_records",
        verbose_name="öğrenci",
        help_text="Anonimleştirilmiş arşivde boş (F27).",
    )
    # Snapshot (SeatAssignment deseni — arşiv tutarlılığı).
    full_name = EncryptedCharField("ad soyad (snapshot)", max_length=150)
    student_number = models.CharField("okul no (snapshot)", max_length=20)
    class_label = models.CharField("sınıf/şube (snapshot)", max_length=12)
    room = models.ForeignKey(
        ExamRoom,
        on_delete=models.PROTECT,
        related_name="attendance_records",
        verbose_name="salon",
    )
    seat_no = models.PositiveSmallIntegerField("koltuk no")
    excuse_status = models.CharField(
        "mazeret durumu",
        max_length=10,
        choices=ExcuseStatus.choices,
        default=ExcuseStatus.PENDING,
        db_index=True,
    )
    note = models.TextField(
        "açıklama",
        blank=True,
        default="",
        help_text=(
            "Belge no/tarih gibi serbest metin (örn. 'Rapor no 123, 10.06.2026'). "
            "SAĞLIK TANISI YAZMAYIN — KVKK Madde 6 özel nitelikli veridir."
        ),
    )
    # Mazeret sınavına alındığı satır (19.09.2026). Soft-delete SET_NULL'ı
    # tetiklemez (CLAUDE.md §3): bağın CANLI olup olmadığı satırın ve oturumunun
    # `deleted_at`ından sorulur — `services_makeup.live_makeup_course`.
    makeup_course = models.ForeignKey(
        ExamSessionCourse,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="makeup_records",
        verbose_name="mazeret sınavı dersi",
    )
    # Mazeret TAKVİMİNE alındığı kalem (20.09.2026). Takvim kapsamı açıkça bağlanır,
    # anlık türetilmez: sonradan "Mazeretli" olan bir kayıt kendiliğinden bir saate
    # düşseydi "aynı öğrenci aynı saatte iki sınavda olamaz" güvencesi sessizce
    # delinirdi. Canlılık `services_makeup_plan.live_plan_item` ile sorulur.
    makeup_plan_item = models.ForeignKey(
        "sinav.MakeupPlanItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="records",
        verbose_name="mazeret takvimi sınavı",
    )

    class Meta:
        verbose_name = "sınav yoklama kaydı"
        verbose_name_plural = "sınav yoklama kayıtları"
        ordering = ["room_id", "seat_no"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "student"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examattendance_session_student_alive",
            ),
        ]
        indexes = [
            models.Index(fields=["session", "room"], name="sinav_attend_sess_room_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.session_id} — #{self.seat_no} girmedi ({self.excuse_status})"


class RuleScope(models.TextChoices):
    SESSION = "SESSION", "Oturum"
    PERMANENT = "PERMANENT", "Kalıcı"


class RuleType(models.TextChoices):
    HOME_CLASSROOM = "HOME_CLASSROOM", "Kendi dersliğinde"
    FIXED_ROOM = "FIXED_ROOM", "Belirli salon"
    FRONT_ROW = "FRONT_ROW", "Ön sıra"
    SEPARATE_ROOM = "SEPARATE_ROOM", "Ayrı salon"
    FIXED_SEAT = "FIXED_SEAT", "Belirli koltuk"


class SeatPreference(models.TextChoices):
    """Salon içinde tercih edilen uç — ön/arka ODAK noktasına göre tanımlıdır.

    "Ön" = öğretmen masasına (yoksa tahtaya) en yakın sıra, "arka" = en uzak.
    `layout.reference_cell` ile aynı odak; mobilyasız planda ön=min(desk_row).
    """

    NONE = "NONE", "Fark etmez"
    FRONT = "FRONT", "Ön sıra"
    BACK = "BACK", "Arka sıra"


class RuleReason(models.TextChoices):
    """Gerekçe YALNIZ kategori — tanı/rapor detayı ASLA tutulmaz (KVKK Madde 6)."""

    DISABILITY = "DISABILITY", "Engel durumu"
    IEP = "IEP", "BEP"
    HEALTH = "HEALTH", "Sağlık"
    OTHER = "OTHER", "Diğer"


class PlacementRule(BaseModel):
    """Sabit yerleştirme kuralı.

    ÖZEL NİTELİKLİ VERİYE İŞARET EDER (KVKK Madde 6): `reason_category`
    kategori düzeyinde bile engel/BEP/sağlık bilgisini ima eder — yalnız
    kategori tutulur, serbest metin alanı BİLİNÇLE YOKTUR (OYS tasarımı aynen).

    Kapsam: SESSION → yalnız o oturumda (session zorunlu); PERMANENT → tüm
    oturumlarda (session boş). Oturum kuralı kalıcı kuralı EZER. Dağıtımda
    kural sahibi öğrenci PINNED statüsüyle yerleşir; kelebek motoru taşıyamaz.

    31.08.2026 genişletmesi (engelli/özel durumlu öğrenci): BELIRLI_KOLTUK tipi
    salon + koordinat üçlüsüyle koltuğu birebir sabitler. Koltuk seçilmezse
    `seat_preference` (ön/arka) ve `solo_desk` (sıra tek başına) devreye girer;
    arayüz varsayılanı KENDI_DERSLIGINDE + arka sıra + tek başınadır. Öğrenci
    başına TEK canlı kural sözleşmesi korunur — koordinat AYRI SATIR DEĞİL,
    aynı satırın sütunlarıdır.
    """

    student = models.ForeignKey(
        "okul.Student",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="exam_placement_rules",
        verbose_name="öğrenci",
        help_text="Anonimleştirilmiş arşivin oturum-kurallarında boş (F27).",
    )
    scope = models.CharField(
        "kapsam", max_length=10, choices=RuleScope.choices, default=RuleScope.PERMANENT
    )
    session = models.ForeignKey(
        ExamSession,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="placement_rules",
        verbose_name="oturum",
        help_text="Yalnız SESSION kapsamında dolu.",
    )
    rule_type = models.CharField("kural tipi", max_length=14, choices=RuleType.choices)
    target_room = models.ForeignKey(
        ExamRoom,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="placement_rules",
        verbose_name="hedef salon",
        help_text="BELIRLI_SALON / AYRI_SALON için zorunlu.",
    )
    # BELIRLI_KOLTUK için koordinat üçlüsü — plandaki koltuk kimliği
    # (seat_no DEĞİL: numaralandırma düzeni değişince seat_no kayar, koordinat
    # kaymaz). Üçü birlikte dolu ya da birlikte boş olur (CheckConstraint).
    target_desk_row = models.PositiveSmallIntegerField(
        "sıra satırı", null=True, blank=True, help_text="BELIRLI_KOLTUK için zorunlu."
    )
    target_desk_col = models.PositiveSmallIntegerField(
        "sıra sütunu", null=True, blank=True, help_text="BELIRLI_KOLTUK için zorunlu."
    )
    target_slot = models.PositiveSmallIntegerField(
        "sıra içi pozisyon", null=True, blank=True, help_text="BELIRLI_KOLTUK için zorunlu."
    )
    seat_preference = models.CharField(
        "koltuk tercihi",
        max_length=6,
        choices=SeatPreference.choices,
        default=SeatPreference.NONE,
        help_text="Koltuk seçilmediğinde salonun hangi ucundan verileceği.",
    )
    solo_desk = models.BooleanField(
        "tek başına otursun",
        default=False,
        help_text=(
            "Sıradaki diğer koltuklar KİMSEYE verilmez — salon kapasitesi sıra "
            "koltuk sayısı kadar (ikili sırada 2) azalır."
        ),
    )
    reason_category = models.CharField(
        "gerekçe kategorisi",
        max_length=10,
        choices=RuleReason.choices,
        default=RuleReason.OTHER,
    )

    class Meta:
        verbose_name = "yerleştirme kuralı"
        verbose_name_plural = "yerleştirme kuralları"
        ordering = ["-created_at"]
        constraints = [
            # Öğrenci başına tek canlı KALICI kural; oturum başına tek canlı kural.
            models.UniqueConstraint(
                fields=["student"],
                condition=models.Q(deleted_at__isnull=True, session__isnull=True),
                name="uq_placementrule_permanent_alive",
            ),
            models.UniqueConstraint(
                fields=["student", "session"],
                condition=models.Q(deleted_at__isnull=True, session__isnull=False),
                name="uq_placementrule_session_alive",
            ),
            # Koltuk koordinatı üçlüdür: ya üçü de dolu ya da üçü de boş.
            models.CheckConstraint(
                condition=(
                    models.Q(
                        target_desk_row__isnull=True,
                        target_desk_col__isnull=True,
                        target_slot__isnull=True,
                    )
                    | models.Q(
                        target_desk_row__isnull=False,
                        target_desk_col__isnull=False,
                        target_slot__isnull=False,
                    )
                ),
                name="ck_placementrule_seat_triplet",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.student_id} — {self.get_rule_type_display()} ({self.get_scope_display()})"


class ScoreMode(models.TextChoices):
    """Başlık puan bölümü (K5): tek kutu varsayılan; soru sayısı girilirse tablo."""

    SINGLE_BOX = "SINGLE_BOX", "Tek puan kutusu"
    QUESTION_TABLE = "QUESTION_TABLE", "Soru bazlı puan tablosu"


class QuestionPaperFormat(models.TextChoices):
    """Soru PDF'inin biçimi — kitapçıkta öğrenci bilgisinin nereye basılacağı (22.10.2026).

    Yüklemede `oyss_paper.detect` ile belirlenir ve arayüzde gösterilir. Kitapçık
    üretimi biçimi PDF'ten YENİDEN tanır (tek doğruluk kaynağı dosyanın kendisi);
    bu alan yalnız gösterimdir — eski yüklemelerde varsayılan değerde kalır.
    """

    TEMPLATE = "TEMPLATE", "Program şablonu (üst 4 cm bant)"
    OYSS = "OYSS", "OYSS soru kâğıdı"


class QuestionDocument(BaseModel):
    """Oturum dersinin soru dosyası (F5 — OYS §4.5/T7'den UYARLA).

    Sınav öncesi gizlilik: dosya yalnız yerel API üzerinden (X-KS-Token)
    sunulur, media URL'i yoktur. Kişisel veri içermez (sorular), ama üretilen
    kitapçıklar içerir (BookletRun'a bakınız).
    """

    # FK + kısmi unique (OneToOne DEĞİL): yeniden yükleme eskisini soft-delete
    # eder; sert unique sütunu silinmiş satırla çakışırdı (DD soft-delete izi).
    session_course = models.ForeignKey(
        ExamSessionCourse,
        on_delete=models.CASCADE,
        related_name="question_documents",
        verbose_name="oturum dersi",
    )
    file = models.FileField("soru PDF'i", upload_to="exam_questions/%Y/%m/")
    page_count = models.PositiveSmallIntegerField("sayfa sayısı")
    sha256 = models.CharField("içerik özeti", max_length=64)
    score_mode = models.CharField(
        "puan bölümü", max_length=14, choices=ScoreMode.choices, default=ScoreMode.SINGLE_BOX
    )
    question_count = models.PositiveSmallIntegerField(
        "soru sayısı", null=True, blank=True, help_text="Puan tablosu için (K5)."
    )
    paper_format = models.CharField(
        "kâğıt biçimi",
        max_length=8,
        choices=QuestionPaperFormat.choices,
        default=QuestionPaperFormat.TEMPLATE,
    )
    # scaling_enabled alanı OYS Tur 239'da kaldırılmıştı; KS'ye hiç girmedi —
    # ölçekleme yok, bant sabit 4 cm.

    class Meta:
        verbose_name = "soru dosyası"
        verbose_name_plural = "soru dosyaları"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["session_course"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_questiondoc_sessioncourse_alive",
            ),
        ]

    def __str__(self) -> str:
        return f"Soru dosyası — oturum dersi {self.session_course_id}"


class BookletRunStatus(models.TextChoices):
    PENDING = "PENDING", "Bekliyor"
    IN_PROGRESS = "IN_PROGRESS", "Üretiliyor"
    COMPLETED = "COMPLETED", "Tamamlandı"
    FAILED = "FAILED", "Başarısız"


class BookletRun(BaseModel):
    """Kişiselleştirilmiş kitapçık üretim koşusu (R10 — OYS T7'den UYARLA).

    KS'de üretim SENKRONDUR (Celery yok): koşu tek çağrıda COMPLETED/FAILED'a
    iner; PENDING/IN_PROGRESS değerleri durum sözlüğü OYS ile birebir kalsın
    diye korunur. Çıktı ZIP salon bazlı birleşik PDF'ler taşır ve KİŞİSEL VERİ
    İÇERİR (kitapçık başlığında ad/no/şube) — dosya yalnız API'den sunulur.
    """

    session = models.ForeignKey(
        ExamSession, on_delete=models.CASCADE, related_name="booklet_runs", verbose_name="oturum"
    )
    status = models.CharField(
        "durum",
        max_length=12,
        choices=BookletRunStatus.choices,
        default=BookletRunStatus.PENDING,
        db_index=True,
    )
    file = models.FileField("ZIP", upload_to="exam_booklets/%Y/%m/", blank=True)
    backup_copies = models.PositiveSmallIntegerField(
        "isimsiz yedek kopya", default=0, help_text="Salon başına isimsiz kitapçık adedi."
    )
    manifest = models.JSONField(
        "manifest",
        default=dict,
        blank=True,
        help_text="Salon → dosya adı/kitapçık/sayfa sayıları (PII yok).",
    )
    error_message = models.TextField("hata", blank=True, default="")
    completed_at = models.DateTimeField("tamamlanma", null=True, blank=True)

    class Meta:
        verbose_name = "kitapçık koşusu"
        verbose_name_plural = "kitapçık koşuları"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Kitapçık koşusu #{self.pk} — oturum {self.session_id} ({self.status})"


# ===========================================================================
# BEP kapsamındaki öğrenciler + bireysel soru dosyası (20.09.2026)
# ===========================================================================


class AccommodationPlacement(models.TextChoices):
    """Kalıcı sınav tedbirinin YER ayağı (07.10.2026) — oturumda yerleştirme kuralına açılır.

    Her seçenek bir `RuleType`'a karşılık gelir (`services_individual
    .accommodation_rules`); yeni bir yerleştirme motoru YOKTUR.
    """

    NONE = "NONE", "Yer kuralı yok"
    HOME_CLASSROOM = "HOME_CLASSROOM", "Kendi sınıfında"
    SEPARATE_ROOM = "SEPARATE_ROOM", "Ayrı salon"
    FRONT_ROW = "FRONT_ROW", "Ön sırada"


#: Ek süre üst sınırı (dakika) — iki ders saatini aşan ek süre veri hatasıdır.
MAX_EXTRA_MINUTES = 120


class IepStudent(BaseModel):
    """BEP kapsamındaki öğrenci + kalıcı SINAV TEDBİRLERİ.

    Tarihsel ad: 20.09.2026'da YALNIZ BEP üyeliğiydi. 07.10.2026 kullanıcı isteği
    ve kararlarıyla aynı satır öğrencinin kalıcı sınav tedbirlerini de taşır ve
    BEP dışındaki gerekçeleri kapsar ("gerekçeyle herkes"): BEP / engel durumu /
    sağlık / diğer. Bir öğrenci için TEK satır vardır. BEP'e özgü işler
    (oturumdaki hatırlatma, bireysel soru dosyası) yalnız gerekçesi BEP olan
    satıra uygulanır.

    Dayanak: kaynaştırma/bütünleştirme yoluyla eğitim gören öğrencinin ölçme ve
    değerlendirmesinde BEP esas alınır (ÖDY md. 4/1-ç, 5/1-n, 6/1-d; Yönerge
    md. 5/1-u; OKY md. 45/1-ğ) ve sınavı BEP'i doğrultusunda ders öğretmenince
    hazırlanır (ÖDSHGM 10.09.2026 yazısı md. 8); engellilik durumu ve özellikleri
    dikkate alınarak sınavlarda gerekli önlemler alınır ve düzenlemeler yapılır
    (573 sayılı KHK md. 16/1). Tedbirler bu "düzenleme"nin kaydıdır — tanının değil.
    Düzenlemenin İÇERİĞİ yönetmeliktedir: ölçme ve değerlendirmede "süre, ortam,
    yöntem, cihaz ve materyallerde düzenlemeler yapılarak gerekli tedbirler alınır"
    (Özel Eğitim Hizmetleri Yönetmeliği md. 24/1-b — yer = ortam, ek süre = süre,
    okuyucu/yazıcı = yöntem; eşleme programındır). Kararı okulun BEP geliştirme
    birimi verir (md. 47, 48/1-f, ğ); program kaydeder. Yönetmelik özel eğitim
    ihtiyacı olan öğrenciler içindir: sağlık/diğer gerekçesi onun kapsamında değildir
    (metin ve atıf haritası `docs/mevzuat/meb-ozel-egitim-hizmetleri-yonetmeligi.md`).

    Tedbirler: YER (`placement` — kendi sınıfında / ayrı salon / ön sırada; salon
    içi tercih ve "sırada tek başına" ile) her oturumda yerleştirme kuralı olarak
    uygulanır, oturumdaki kural kazanır. SÜRE (`extra_minutes`) ve DESTEK
    (`reader`, `scribe`) yerleşimi değiştirmez: YALNIZ idare özetine basılır
    (kullanıcı kararı 07.10.2026 — salon evrakına öğrenci notu yok, gözetmene
    idareci bildirir) ve çakışma denetimleri ek süreyi hesaba katar. Okuyucu/yazıcı
    görevlisini program ATAMAZ (kullanıcı kararı).

    ÖZEL NİTELİKLİ VERİYE İŞARET EDER (KVKK md. 6 — `PlacementRule` emsali, bir
    adım ötesi: burada kayıt bir kuralın gerekçesi değil, listenin kendisidir):

    - Tanı, rapor, engel türü, açıklama, tarih ya da SERBEST METİN alanı YOKTUR ve
      EKLENMEZ; gerekçe yalnız kategoridir, tedbirler seçenek/sayıdır.
    - Öğrenci bağı FK DEĞİL şifreli metindir (`student_ref` = öğrenci pk'si):
      okul numarası ve şube açık alan olduğundan düz FK, çalınmış bir veri
      klasöründe "şu numaralı öğrenci BEP kapsamında" demek olurdu. Bedeli:
      teklik ve süzme Python'dadır (`services_individual`), FK bütünlüğü yoktur —
      ayrılan/silinen öğrencinin kaydı serviste KATI silinir (fotoğraf emsali).
      Tedbir alanları açıktır ama bağ çözülmeden kimseye bağlanmaz.
    - Soft-delete KULLANILMAZ: kaldırılan kayıt iz bırakmaz (`hard_delete`).
    - Uygulama parolası kapalıyken alan DÜZ saklanır; arayüz bunu uyarır
      (kullanıcı kararı: parola zorunlu değil, uyarı var — KVKK md. 6/4).
    """

    student_ref = EncryptedCharField("BEP kapsamındaki öğrenci", max_length=20)
    reason_category = models.CharField(
        "gerekçe",
        max_length=10,
        choices=RuleReason.choices,
        default=RuleReason.IEP,
        help_text="Yalnız kategori — tanı/rapor bilgisi ASLA tutulmaz.",
    )
    placement = models.CharField(
        "yer",
        max_length=14,
        choices=AccommodationPlacement.choices,
        default=AccommodationPlacement.NONE,
    )
    target_room = models.ForeignKey(
        ExamRoom,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="accommodations",
        verbose_name="ayrı salon",
        help_text="Yalnız “Ayrı salon” yerinde dolu.",
    )
    seat_preference = models.CharField(
        "salon içinde",
        max_length=6,
        choices=SeatPreference.choices,
        default=SeatPreference.NONE,
    )
    solo_desk = models.BooleanField("sırada tek başına", default=False)
    extra_minutes = models.PositiveSmallIntegerField(
        "ek süre (dakika)", default=0, help_text="0 = ek süre yok."
    )
    reader = models.BooleanField("okuyucu desteği", default=False)
    scribe = models.BooleanField("yazıcı desteği", default=False)

    class Meta:
        verbose_name = "BEP kapsamındaki öğrenci"
        verbose_name_plural = "BEP kapsamındaki öğrenciler"
        ordering = ["pk"]

    def __str__(self) -> str:
        # Öğrenci kimliği BİLİNÇLE yok: __str__ günlüğe ve hata metnine sızar.
        return f"BEP kaydı #{self.pk}"


class ExamExemption(BaseModel):
    """Sınav muafiyeti: öğrenci bir dersin sınavlarına GİRMEZ (19.12.2026, kullanıcı kararı).

    Karşıladığı durum Özel Eğitim Hizmetleri Yönetmeliği md. 24/1-ç'dir (yabancı dil
    dersi muafiyeti — veli talebi + BEP geliştirme birimi kararı, e-Okul'a işlenir);
    kayıt ise GENELDİR ve GEREKÇESİZDİR: yalnız (öğrenci, ders). Muaf öğrenci o dersin
    hiçbir sınav oturumunda katılımcı sayılmaz (`participants.resolve_session`).

    KVKK md. 6'ya işaret eder (yabancı dil muafiyeti üç yetersizlik türünden birini
    düşündürür) — `IepStudent`in korumaları aynen:
    - Öğrenci bağı FK DEĞİL şifreli metindir: düz FK, okul numarası açık alan
      olduğundan "şu numaralı öğrenci şu dersten muaf" derdi. Teklik ve süzme
      `services_exemption`da Python'la; çözülemeyen bağ ATLANIR, asla silinmez.
    - Gerekçe, kategori, tarih, açıklama ya da serbest metin alanı YOKTUR ve EKLENMEZ.
    - Satır KATI silinir (soft-delete yok): idareci kaldırınca, öğrenci
      pasifleşince/silinince (forget kancası) ve okumada (`purge_stale`).
    - Bilgi YALNIZ idare özetine basılır; oturum ekranı muafiyeti göstermez.
    """

    student_ref = EncryptedCharField("muaf öğrenci", max_length=20)
    course = models.ForeignKey(
        "dersler.Course",
        on_delete=models.CASCADE,
        related_name="exam_exemptions",
        verbose_name="ders",
    )

    class Meta:
        verbose_name = "sınav muafiyeti"
        verbose_name_plural = "sınav muafiyetleri"
        ordering = ["pk"]

    def __str__(self) -> str:
        # Öğrenci kimliği BİLEREK yok (günlük/hata metnine sızmasın).
        return f"Sınav muafiyeti #{self.pk}"


class IndividualQuestionDocument(BaseModel):
    """Bir öğrenciye o oturumda dersin soru dosyası YERİNE basılacak PDF.

    Satırın VARLIĞI seçimdir ("bu öğrenciye bireysel soru dosyası uygulanacak");
    `file` boşsa dosya henüz yüklenmemiştir ve kitapçık üretimi reddedilir —
    sessizce ortak kitapçığa düşmek, bu özelliğin önlemek istediği hatanın
    kendisidir. Öğrenci aynı ders grubunda (`conflict_group`) KALIR: yerleşim,
    salon evrakı, ders kodu ve sayım değişmez; fark yalnız kitapçığın içeriğidir.
    Hiçbir evrakta ve kitapçık bandında bu öğrenciyi ayıran işaret BASILMAZ
    (koruma testi `test_individual_questions.py`).

    KVKK: `IepStudent` ile aynı kurallar — şifreli öğrenci bağı, soft-delete yok,
    serbest metin yok. Dosya diske öğrenciyle İLİŞKİSİZ adla yazılır; yedek medya
    dosyalarını kapsamaz (soru dosyası emsali). Arşiv anonimleştirmesinde ve
    oturum silinince satır + dosya KATI silinir.
    """

    session = models.ForeignKey(
        ExamSession,
        on_delete=models.CASCADE,
        related_name="individual_questions",
        verbose_name="oturum",
    )
    student_ref = EncryptedCharField("bireysel soru dosyası öğrencisi", max_length=20)
    file = models.FileField("bireysel soru PDF'i", upload_to="exam_questions/%Y/%m/", blank=True)
    page_count = models.PositiveSmallIntegerField("sayfa sayısı", null=True, blank=True)
    sha256 = models.CharField("içerik özeti", max_length=64, blank=True, default="")
    score_mode = models.CharField(
        "puan bölümü", max_length=14, choices=ScoreMode.choices, default=ScoreMode.SINGLE_BOX
    )
    question_count = models.PositiveSmallIntegerField("soru sayısı", null=True, blank=True)
    paper_format = models.CharField(
        "kâğıt biçimi",
        max_length=8,
        choices=QuestionPaperFormat.choices,
        default=QuestionPaperFormat.TEMPLATE,
    )

    class Meta:
        verbose_name = "bireysel soru dosyası"
        verbose_name_plural = "bireysel soru dosyaları"
        ordering = ["pk"]

    def __str__(self) -> str:
        return f"Bireysel soru dosyası #{self.pk} — oturum {self.session_id}"


# ===========================================================================
# F6 — sınav takvimi + süreç takibi (OYS FAZ T / ADR-0044'ten UYARLA)
# ===========================================================================


class ExamCalendarStatus(models.TextChoices):
    DRAFT = "DRAFT", "Taslak"
    SUBMITTED = "SUBMITTED", "Onaya Sunuldu"
    APPROVED = "APPROVED", "Onaylandı"


class ExamKind(models.TextChoices):
    """Sınav türü — yazılı / uygulama (Excel '[UYGULAMA SINAVI]' ayrı slot)."""

    WRITTEN = "WRITTEN", "Yazılı"
    PRACTICE = "PRACTICE", "Uygulama"


class ExamAuthority(models.TextChoices):
    """Sınavı hazırlayan/yapan makam (Ölçme ve Değ. Yön. md. 5-6; Yönerge md. 5).

    Okul dışı makamların sınavları takvimde AYRI görünür: sınav ve mazeret
    sınavı tarih/saatleri o makamın kılavuzunda ilan edilir (Yönerge md. 5) ve
    o günlerde okul geneli ayrıca sınav yapılmaz (aynı madde) — yerleştirme
    uyarısı bu ayrımdan beslenir.
    """

    SCHOOL = "SCHOOL", "Okul"
    MINISTRY = "MINISTRY", "Bakanlık"
    PROVINCIAL = "PROVINCIAL", "İl MEM"
    DISTRICT = "DISTRICT", "İlçe MEM"


class ExamTrackMarkStatus(models.TextChoices):
    """Süreç takip işareti — 'yapılmadı' = kayıt yokluğu (üçüncü durum tutulmaz)."""

    DONE = "DONE", "Yapıldı"
    NOT_APPLICABLE = "NOT_APPLICABLE", "Kapsam dışı"


class ExamCalendar(BaseModel):
    """Ortak sınav takvimi — dönem+tur bazlı (OYS ADR-0044'ten UYARLA).

    DRAFT → SUBMITTED → APPROVED (reopen ile geri alınır); havuz/yerleştirme
    yalnız DRAFT'ta değişir. KS uyarlaması (B12): iki-kişilik "hazırlayan
    onaylayamaz" akışı tek kullanıcıya indi — SUBMITTED tek tıkla geçilir;
    APPROVED kilidi ve onay damgaları (ad-snapshot + zaman) KORUNUR (resmî
    evrak değeri — risk #10). `school_year` FK'sı düştü: dönem (SchoolTerm)
    yılı zaten taşır, teklik (dönem, tur) üstünden. `description_text` ve
    `footnote_text` create sırasında varsayılan mevzuat-dayanaklı metinlerden
    kopyalanır (şablon güncellenirse eski takvimler etkilenmez); ikisi de
    kullanıcı tarafından düzenlenebilir. `signatory_departments` boşsa imza
    bloğu eski B7 dalına düşer (takvimdeki derslerden boş imza çizgileri).
    """

    semester = models.ForeignKey(
        "okul.SchoolTerm",
        on_delete=models.PROTECT,
        related_name="exam_calendars",
        verbose_name="dönem",
    )
    round = models.PositiveSmallIntegerField(
        "sınav turu",
        help_text="Dönem içi kaçıncı ortak sınav (1-3; 3 = haftalık ≥6 saatlik derste).",
    )
    name = models.CharField(
        "takvim adı",
        max_length=120,
        help_text="Otomatik '1. Dönem 1. Sınav Takvimi'; düzenlenebilir.",
    )
    start_date = models.DateField("başlangıç tarihi")
    end_date = models.DateField("bitiş tarihi")
    status = models.CharField(
        "durum",
        max_length=12,
        choices=ExamCalendarStatus.choices,
        default=ExamCalendarStatus.DRAFT,
        db_index=True,
    )
    description_text = models.TextField(
        "açıklama metni",
        blank=True,
        default="",
        help_text="Takvim ile imza bloğu arasındaki açıklamalar (mazeret, 'G', vb.).",
    )
    footnote_text = models.TextField(
        "dipnot",
        blank=True,
        default="",
        help_text=(
            "Açıklamaların altına basılan kısa not (mazeret sınavı takvimi, okul dışı "
            "makam sınavlarının kılavuz tarihleri). Create sırasında varsayılandan kopyalanır."
        ),
    )
    # Saatin BASILMASI takvim başına ayardır (20.09.2026 kullanıcı kararı):
    # bazı okullar evrakta yalnız ders saatini ("3. Ders") göstermek ister —
    # özellikle ikili eğitimde aynı ders saati iki farklı zamana denk geldiği
    # için tek bir saat yazmak yanıltıcı olur. Varsayılan AÇIK: bugünkü çıktı
    # saatleri basıyor, mevcut takvimler değişmeden aynı kalsın.
    print_period_times = models.BooleanField(
        "saatleri yazdır",
        default=True,
        help_text="Kapalıyken evrakta yalnız ders saati adı basılır (ör. '3. Ders').",
    )
    signatory_departments = models.ManyToManyField(
        "okul.SubjectDepartment",
        related_name="exam_calendars",
        blank=True,
        verbose_name="imza zümreleri",
        help_text="İmza bloğunda yer alacak zümreler; boşsa takvimdeki derslerden üretilir.",
    )
    submitted_at = models.DateTimeField("onaya sunulma zamanı", null=True, blank=True)
    approved_by_name = models.CharField(
        "onaylayan (ad-snapshot)", max_length=128, blank=True, default=""
    )
    approved_at = models.DateTimeField("onay zamanı", null=True, blank=True)

    class Meta:
        verbose_name = "sınav takvimi"
        verbose_name_plural = "sınav takvimleri"
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["semester", "round"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examcalendar_sem_round_alive",
            ),
            models.CheckConstraint(
                condition=models.Q(start_date__lte=models.F("end_date")),
                name="ck_examcalendar_date_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_status_display()})"

    @property
    def is_draft(self) -> bool:
        return self.status == ExamCalendarStatus.DRAFT


class ExamCalendarEntry(BaseModel):
    """Takvim havuzu + yerleştirme birimi — (ders, seviye, tür) (ADR-0044).

    Havuzdayken `placed_date`/`period_no` boştur; ızgaraya yerleştirilince
    ikisi de dolar (CheckConstraint çifti). `is_butterfly=False` "Kelebek Değil"
    (kendi sınıfında/ders saatinde). `authority` teklik kısıtına GİRMEZ: bir
    (ders, seviye, tür) ya okul ya da üst makam sınavıdır, ikisi birden değil
    (Ölçme ve Değ. Yön. md. 6). `session` bağı slot→oturum üretiminde
    yazılır (SET_NULL — oturum silinirse slot yeniden üretilebilir). Katılımcı
    listesi anlık türetilir; burada KİŞİSEL VERİ YOK.

    Katılımcı KAPSAMI (`participant_type` + `section_ids`) neden burada?
    Seçmeli ders bir seviyenin tamamında değil, o dersi seçen ŞUBELERDE
    okutulur; kapsam takvim havuzunda seçilir ve `create_session_from_slot`
    ile üretilen `ExamSessionCourse`a AYNEN taşınır (alan kalıbı da onunla
    birebirdir). Kapsam oturuma bırakılsaydı idareci aynı seçimi her slot
    üretiminde yeniden yapardı. `default=LEVEL`: `fill_calendar_pool` ve veri
    göçü girdiyi parametresiz yaratır — ZORUNLU dersler seviye genelidir.
    ŞUBE KÜMESİ KİMLİĞİ BURAYA YAZILMAZ (CLAUDE.md §3: "kümeler seçim
    aracıdır"): arayüz kümeyi somut şube pk listesine açar, kayıt yalnız
    pk'leri görür — aksi hâlde küme sonradan değişince onaylanmış takvimin
    kapsamı geriye dönük kayardı.
    """

    calendar = models.ForeignKey(
        ExamCalendar,
        on_delete=models.CASCADE,
        related_name="entries",
        verbose_name="takvim",
    )
    course = models.ForeignKey(
        "dersler.Course",
        on_delete=models.PROTECT,
        related_name="exam_calendar_entries",
        verbose_name="ders",
    )
    level = models.PositiveSmallIntegerField("seviye", help_text="Sınıf düzeyi (0=Hazırlık, 9-12).")
    exam_kind = models.CharField(
        "sınav türü", max_length=10, choices=ExamKind.choices, default=ExamKind.WRITTEN
    )
    is_butterfly = models.BooleanField(
        "kelebek", default=True, help_text="False = kendi sınıfında (Kelebek Değil)."
    )
    participant_type = models.CharField(
        "katılımcı tipi",
        max_length=10,
        choices=CALENDAR_PARTICIPANT_CHOICES,
        default=ParticipantType.LEVEL,
        help_text="Seviye geneli mi, seçilen şubeler mi (seçmeli derslerde şube kapsamı).",
    )
    section_ids = models.JSONField(
        "şube id'leri",
        default=list,
        blank=True,
        help_text="SECTIONS tipi için okul.ClassSection id (küme kimliği YAZILMAZ).",
    )
    authority = models.CharField(
        "hazırlayan makam",
        max_length=10,
        choices=ExamAuthority.choices,
        default=ExamAuthority.SCHOOL,
        db_index=True,
        help_text="Okul dışı sınavlarda tarih/saat ilgili makamın kılavuzuna göredir.",
    )
    placed_date = models.DateField("yerleştirme tarihi", null=True, blank=True, db_index=True)
    period_no = models.PositiveSmallIntegerField(
        "ders saati", null=True, blank=True, help_text="Ders saati listesindeki saat no (B6)."
    )
    # Sabitleme, otomatik yerleştiricinin (`auto_place_entries`) DOKUNMAYACAĞI
    # girdileri işaretler: idareci bir sınavı bilerek belli bir güne koyduysa
    # "yeniden dağıt" onu yerinden oynatmaz. Elle yerleştirme sabitler
    # (`place_entry(pin=True)`), otomatik yerleştirme sabitlemez — böylece
    # otomatik sonucu beğenmeyen idareci elle koyduklarını kaybetmeden yeniden
    # çalıştırabilir. Havuza geri alınan girdide sabitleme DÜŞER (yerleşmemiş
    # girdinin sabitlenecek slotu yoktur).
    is_pinned = models.BooleanField(
        "sabitlenmiş",
        default=False,
        help_text="True = otomatik yerleştirme bu girdiyi yerinden oynatmaz.",
    )
    session = models.ForeignKey(
        ExamSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="calendar_entries",
        verbose_name="üretilen oturum",
    )
    note = models.CharField("not", max_length=200, blank=True, default="")

    class Meta:
        verbose_name = "sınav takvimi girdisi"
        verbose_name_plural = "sınav takvimi girdileri"
        indexes = [
            models.Index(fields=["calendar", "placed_date"], name="sinav_calentry_cal_date_idx")
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["calendar", "course", "level", "exam_kind"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examcalentry_alive",
            ),
            # Yerleştirme çifti: tarih ve ders saati ya birlikte boş ya birlikte dolu.
            models.CheckConstraint(
                condition=(
                    models.Q(placed_date__isnull=True, period_no__isnull=True)
                    | models.Q(placed_date__isnull=False, period_no__isnull=False)
                ),
                name="ck_examcalentry_slot_pair",
            ),
        ]

    def __str__(self) -> str:
        return f"Takvim #{self.calendar_id} — ders {self.course_id} / {self.level}"


class ExamTrackItem(BaseModel):
    """Sınav süreç takip kalemi kataloğu — GLOBAL, düzenlenebilir.

    Excel 'Sınav Takip' sürecinin sistem karşılığı (KSD ilanı → soru+CA teslimi
    → basım → paketleme → uygulama → 'G' girişi → puan girişi → analiz raporu).
    Kişisel veri yok; silme yerine is_active=False (marks PROTECT ile bağlı).
    """

    name = models.CharField("kalem adı", max_length=160)
    order = models.PositiveSmallIntegerField("sıra", default=0)
    is_active = models.BooleanField("aktif", default=True)
    description = models.CharField("açıklama", max_length=200, blank=True, default="")

    class Meta:
        verbose_name = "sınav süreç kalemi"
        verbose_name_plural = "sınav süreç kalemleri"
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examtrackitem_name_alive",
            )
        ]

    def __str__(self) -> str:
        return self.name


class ExamTrackMark(BaseModel):
    """Takvim girdisi × süreç kalemi işareti (ADR-0044).

    'Yapılmadı' = kayıt yokluğu; işaret kaldırma soft-delete. `marked_by_name`
    ad-snapshot'tır (KS'de User yok — B17); varsayılanı yapılandırmadaki müdür
    adından servis doldurur.
    """

    entry = models.ForeignKey(
        ExamCalendarEntry,
        on_delete=models.CASCADE,
        related_name="track_marks",
        verbose_name="takvim girdisi",
    )
    item = models.ForeignKey(
        ExamTrackItem,
        on_delete=models.PROTECT,
        related_name="marks",
        verbose_name="kalem",
    )
    status = models.CharField("durum", max_length=16, choices=ExamTrackMarkStatus.choices)
    marked_by_name = models.CharField(
        "işaretleyen (ad-snapshot)", max_length=128, blank=True, default=""
    )
    marked_at = models.DateTimeField("işaret zamanı")
    note = models.CharField("not", max_length=200, blank=True, default="")

    class Meta:
        verbose_name = "sınav süreç işareti"
        verbose_name_plural = "sınav süreç işaretleri"
        constraints = [
            models.UniqueConstraint(
                fields=["entry", "item"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_examtrackmark_alive",
            )
        ]

    def __str__(self) -> str:
        return f"Girdi #{self.entry_id} × {self.item_id}: {self.status}"


# ===========================================================================
# F7 — gözetmen görevlendirme (OYS T9b'den UYARLA; U2: elle atama, oto YOK)
# ===========================================================================


class ProctorRole(models.TextChoices):
    """Görev rolü — CHIEF (salon başkanı) OYS Tur 235'te kalktı: okul içi
    sınavda salona TEK öğretmen; devamsızlık ihtimali için salonsuz YEDEK."""

    PROCTOR = "PROCTOR", "Gözetmen"
    RESERVE = "RESERVE", "Yedek"


class ProctorAssignment(BaseModel):
    """Gözetmen görevlendirmesi — SNAPSHOT desenli (arşiv evrak sabitliği).

    KS uyarlaması: `teacher` OYS'deki core.User yerine okul.Personnel'e bağlanır
    (F27 anonimleştirmesinde koparılabilsin diye null/blank); `teacher_name`
    ŞİFRELİ ad-snapshot'tır (tasarım §5 U3 listesi — kaynak şifreliyken kopya
    düz kalamaz). Ada dayalı sıralama/teklik ORM'e yazılmaz (TB3) — teklik FK
    üstünden, sıralama bellekte (`build_assignment_context`).
    """

    session = models.ForeignKey(
        ExamSession,
        on_delete=models.CASCADE,
        related_name="proctor_assignments",
        verbose_name="oturum",
    )
    room = models.ForeignKey(
        ExamRoom,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="proctor_assignments",
        verbose_name="salon",
        help_text="YEDEK rolünde boş; gözetmende zorunlu (servis doğrular).",
    )
    teacher = models.ForeignKey(
        "okul.Personnel",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="proctor_assignments",
        verbose_name="öğretmen",
        help_text="Anonimleştirilmiş arşivde boş (F27).",
    )
    teacher_name = EncryptedCharField("öğretmen adı (snapshot)", max_length=150)
    role = models.CharField(
        "rol", max_length=8, choices=ProctorRole.choices, default=ProctorRole.PROCTOR
    )
    acknowledged = models.BooleanField("tebellüğ edildi", default=False)
    acknowledged_at = models.DateTimeField("tebellüğ zamanı", null=True, blank=True)

    class Meta:
        verbose_name = "gözetmen görevlendirmesi"
        verbose_name_plural = "gözetmen görevlendirmeleri"
        ordering = ["room_id", "id"]
        indexes = [models.Index(fields=["session", "room"], name="sinav_proctor_sess_room_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "teacher"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_proctor_session_teacher_alive",
            ),
            # Salon başına TAM 1 canlı GÖZETMEN (yedekler room=NULL — kapsam dışı).
            models.UniqueConstraint(
                fields=["session", "room"],
                condition=models.Q(deleted_at__isnull=True, role="PROCTOR"),
                name="uq_proctor_session_room_proctor_alive",
            ),
        ]

    def __str__(self) -> str:
        return f"Oturum {self.session_id} — {self.get_role_display()} (salon {self.room_id})"


class ExemptionReason(models.TextChoices):
    """Muafiyet gerekçesi — YALNIZ kategori (KVKK md. 6; PlacementRule emsali)."""

    HEALTH = "HEALTH", "Sağlık"
    DUTY = "DUTY", "İdari görev"
    OTHER = "OTHER", "Diğer"


class ProctorExemption(BaseModel):
    """Gözetmenlik muafiyeti — kapsam oturum ya da kalıcı; gerekçe yalnız kategori.

    HEALTH kategorisi özel nitelikli veriye İŞARET eder — tanı/rapor serbest
    metni BİLİNÇLE YOKTUR (KVKK md. 6). Elle atamada bile muafiyet SERTTİR.
    """

    teacher = models.ForeignKey(
        "okul.Personnel",
        on_delete=models.PROTECT,
        related_name="exam_proctor_exemptions",
        verbose_name="öğretmen",
    )
    scope = models.CharField(
        "kapsam", max_length=10, choices=RuleScope.choices, default=RuleScope.PERMANENT
    )
    session = models.ForeignKey(
        ExamSession,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="proctor_exemptions",
        verbose_name="oturum",
        help_text="Yalnız SESSION kapsamında dolu.",
    )
    reason_category = models.CharField(
        "gerekçe kategorisi",
        max_length=10,
        choices=ExemptionReason.choices,
        default=ExemptionReason.OTHER,
    )

    class Meta:
        verbose_name = "gözetmenlik muafiyeti"
        verbose_name_plural = "gözetmenlik muafiyetleri"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["teacher"],
                condition=models.Q(deleted_at__isnull=True, session__isnull=True),
                name="uq_proctorexemption_permanent_alive",
            ),
            models.UniqueConstraint(
                fields=["teacher", "session"],
                condition=models.Q(deleted_at__isnull=True, session__isnull=False),
                name="uq_proctorexemption_session_alive",
            ),
        ]

    def __str__(self) -> str:
        return f"Muafiyet — personel {self.teacher_id} ({self.get_scope_display()})"


# ===========================================================================
# Mazeret sınav takvimi (20.09.2026, kullanıcı isteği ve kararları)
# ===========================================================================


class MakeupPlanStatus(models.TextChoices):
    DRAFT = "DRAFT", "Taslak"
    APPROVED = "APPROVED", "Onaylandı"


#: Bir öğrencinin bir günde girebileceği mazeret sınavı üst sınırı. "Bir günde
#: yapılacak sınav sayısının ikiyi geçmemesi esastır. Ancak zorunlu hâllerde bir
#: sınav daha yapılabilir" (Yönerge md. 5/1-s; OKY md. 45/1-g) → 3'ten fazlası yok.
MAKEUP_MAX_PER_DAY = 3
MAKEUP_MAX_DAY_COUNT = 20


class MakeupPlan(BaseModel):
    """Mazeret sınav takvimi — YALNIZ mazeret sınavları, öğrenci bazında kesin hesap.

    OKY md. 48/1 mazeret sınavının "önceden duyurularak" yapılmasını ister; bu
    takvim o duyurudur. Olağan takvimden (`ExamCalendar`) AYRIDIR: kapsamı sınıf
    düzeyi/şube değil, mazereti kabul edilmiş yoklama KAYITLARIDIR
    (`ExamAttendanceRecord.makeup_plan_item`) — bu yüzden "aynı öğrenci aynı saatte
    iki sınavda olamaz" ve "öğrenci başına günde en çok N sınav" kuralları kesin
    denetlenir (`makeup_schedule`). Parametreler idarecinindir: başlangıç günü,
    kaç güne sığacağı, günlük sınır, sınav saatleri ve sıra kipi.
    """

    semester = models.ForeignKey(
        "okul.SchoolTerm",
        on_delete=models.PROTECT,
        related_name="makeup_plans",
        verbose_name="dönem",
    )
    name = models.CharField("takvim adı", max_length=120)
    start_date = models.DateField("başlangıç tarihi")
    day_count = models.PositiveSmallIntegerField(
        "gün sayısı", help_text="Hafta içi gün olarak sayılır; hafta sonu atlanır."
    )
    max_per_day = models.PositiveSmallIntegerField(
        "öğrenci başına günlük en çok sınav",
        default=2,
        help_text="2 esastır; 3 yalnız zorunlu hâlde (Yönerge md. 5/1-s).",
    )
    period_nos = models.JSONField(
        "sınav ders saatleri",
        default=list,
        blank=True,
        help_text="Boş = okulun sınav saatleri (Ayarlar → Ders saatleri).",
    )
    # Kesin sıra: bir ders, asıl takvimde kendinden önce gelen hiçbir dersten önceye
    # konmaz. Kapalıyken yalnız her ÖĞRENCİNİN kendi sırası korunur (daha az gün).
    strict_order = models.BooleanField("asıl takvim sırası kesin korunur", default=True)
    status = models.CharField(
        "durum",
        max_length=12,
        choices=MakeupPlanStatus.choices,
        default=MakeupPlanStatus.DRAFT,
        db_index=True,
    )
    approved_by_name = models.CharField("onaylayan", max_length=128, blank=True, default="")
    approved_at = models.DateTimeField("onay zamanı", null=True, blank=True)

    class Meta:
        verbose_name = "mazeret sınav takvimi"
        verbose_name_plural = "mazeret sınav takvimleri"
        ordering = ["-start_date", "-id"]

    def __str__(self) -> str:
        return self.name


class MakeupPlanItem(BaseModel):
    """Mazeret takviminin tek sınavı: (ders, sınıf düzeyi) + yerleştiği gün/saat.

    `source_date`/`source_time` asıl sınavın (bu kaleme bağlı kayıtların EN ERKEN
    oturumunun) zamanıdır — takvim sırası bu anahtardan türer. `external` ülke/il/
    ilçe geneli sınavdır: tarihi il/ilçe MEM ilan eder (Yönerge md. 5/1-aa, bb),
    OTOMATİK yerleştirilmez; idareci elle sabitler. `is_pinned` elle konan kalemi
    "yeniden yerleştir"den korur. `session` üretilen mazeret oturumudur — soft-delete
    SET_NULL'ı tetiklemez, canlılık `services_makeup_plan.live_item_session` ile sorulur.
    """

    plan = models.ForeignKey(
        MakeupPlan, on_delete=models.CASCADE, related_name="items", verbose_name="takvim"
    )
    course = models.ForeignKey(
        "dersler.Course", on_delete=models.PROTECT, related_name="+", verbose_name="ders"
    )
    level = models.PositiveSmallIntegerField("sınıf düzeyi")
    source_date = models.DateField("asıl sınav tarihi")
    source_time = models.TimeField("asıl sınav saati")
    external = models.BooleanField("üst makam sınavı", default=False)
    placed_date = models.DateField("mazeret sınavı tarihi", null=True, blank=True)
    period_no = models.PositiveSmallIntegerField("ders saati", null=True, blank=True)
    is_pinned = models.BooleanField("sabit", default=False)
    # Otomatik yerleştirme kalemi bir saate koyamadıysa GEREKÇESİ (idareci diliyle,
    # okul numarasıyla — ad yazılmaz). Yerleşince boşalır. Saklanır, yeniden
    # hesaplanmaz: sonradan hesaplanan gerekçe o anki dolulukla çelişebilirdi.
    note = models.CharField("yerleşmeme gerekçesi", max_length=400, blank=True, default="")
    session = models.ForeignKey(
        ExamSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="makeup_plan_items",
        verbose_name="mazeret oturumu",
    )

    class Meta:
        verbose_name = "mazeret takvimi sınavı"
        verbose_name_plural = "mazeret takvimi sınavları"
        ordering = ["source_date", "source_time", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "course", "level"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_makeupplanitem_plan_course_level_alive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.plan_id}: ders {self.course_id} / {self.level}"
