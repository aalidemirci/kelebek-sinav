"""`okul` modelleri — kurum künyesi, ders yılı/dönemler, kişi sicilleri, şube kataloğu, içe aktarma.

DD (disiplin-defteri-codex) `apps/okul/models.py` kalıbından KS'ye uyarlandı
(tasarım §4 + §11 UYARLA):

- `Student`: kelebek yalnız ad-soyad + okul no + sınıf/şube kullanır. TCKN ve
  veli alanları HİÇ YOKTUR (tasarım §5: en iyi KVKK önlemi veriyi hiç
  edinmemek). TEK demografi alanı 20.09.2026'da kullanıcı kararıyla eklenen
  `gender`'dır; yalnız kız/erkek ayrışması kuralına hizmet eder ve hiçbir
  çıktıya basılmaz. U3 kararı gereği ad-soyad `EncryptedCharField`'dır — DD'nin
  aksine burada ad ŞİFRELİDİR ve ad temelli arama Python katmanına taşınmıştır
  (teknik borç TB3; selectors zaten Python tarafında katlayarak arıyor).
- `Personnel`: DD kalıbı + `is_active` (gözetmen havuzu aktif personelden
  türetilir — U2) + şifreli ad-soyad.
- `ClassSection`: DD `ClassResponsibility`'nin sadeleşmiş karşılığı — şube
  kataloğu. Salon-şube eşlemesi (`ExamRoom.linked_section`, F2) ve R2k şube
  yoklaması bu kataloğa bağlanır; import sonrası görülen (seviye, şube)
  çiftleri tohumlanır.
- `ClassSectionGroup`: şube kümesi (SAY/EA/DİL gibi) — YALNIZ seçim kolaylığı;
  şube en çok bir kümededir ve küme kimliği oturum kaydına yazılmaz.
- `SubjectDepartment`: okul zümre başkanları kurulunun zümreleri; başkan
  `Personnel`'e FK'dır. Sınav takvimi imza bloğu buradan seçilir (B7 revizyonu —
  "her ders bir zümre" varsayımı kalktı).
- `SchoolConfig.school_type/has_prep_class`: U4 — geçerli sınıf seviyeleri okul
  türünden türetilir; v1'de tek tür (Anadolu Lisesi) ama sabit kod 9-12 YOKTUR.
- Koşullu UniqueConstraint'ler SQLite partial index ile çalışır (DD'de kanıtlı).
"""

from __future__ import annotations

from django.db import models
from django.utils import timezone

from shared.crypto import EncryptedCharField, EncryptedTextField
from shared.models import BaseModel


class EducationModel(models.TextChoices):
    """Okulun eğitim modeli — ders saatlerinin kaç oturuma bölündüğü.

    İkili eğitimde aynı ders saati iki farklı ZAMANA denk gelir (3. ders sabah
    grubunda 10:10, öğle grubunda 15:10 başlar). Bu ayrım şimdilik yalnız
    BASIMA girer: çakışma denetimi, salon ön seçimi ve kelebek sıra bütçesi iki
    vardiyayı hâlâ aynı anda sayar (20.09.2026 kullanıcı kararı — ihtiyatlı
    taraf; tasarım §2.5 "açık borç").
    """

    FULL_DAY = "FULL_DAY", "Tam gün"
    DUAL = "DUAL", "İkili eğitim"


class Shift(models.TextChoices):
    """Şubenin devam ettiği oturum (yalnız ikili eğitimde anlamlıdır).

    Boş değer "belirtilmemiş"tir ve tam gün okulun normalidir; ikili eğitimde
    işaretlenmemiş şube SABAH çizelgesine düşer (veri yokluğu sessiz hataya
    değil, görünür varsayılana çevrilir — evrak yine de basılır).
    """

    MORNING = "MORNING", "Sabah"
    AFTERNOON = "AFTERNOON", "Öğleden sonra"


class SeparationMode(models.TextChoices):
    """Kız/erkek ayrışması kuralı (20.09.2026 kullanıcı isteği).

    Okul varsayılanı burada (`SchoolConfig.default_separation_mode`), oturum
    bazlı değeri `sinav.ExamSession.separation_mode` alanındadır — sinav okul'u
    import eder, tersi YASAK (CLAUDE.md), bu yüzden seçenekler burada durur.
    Değerler `sinav.validator.SEPARATION_*` sabitleriyle AYNI kalmalıdır.

    Etiketler docs/sozluk.md'ye tabidir: iç kod (DESK/ROOM) kullanıcı metninde
    GEÇMEZ.
    """

    NONE = "NONE", "Kapalı"
    DESK = "DESK", "Aynı sıraya oturtma"
    ROOM = "ROOM", "Ayrı salonlar"


class SectionSpreadMode(models.TextChoices):
    """Kelebek dağıtımında şubelerin salonlara dağılışı (25.10.2026 kullanıcı isteği).

    "Bir arada" motorun OYS'den gelen davranışıdır: bir sınavın içinde şubeler
    salonlara BÜTÜN paketlenir (`sinav.engine._pack_section_chunks`); "dağıtılır"
    her şubeyi oturumdaki salonlara payı oranında böler. Okul varsayılanı burada
    (`SchoolConfig.default_section_spread`), oturum değeri
    `sinav.ExamSession.section_spread` alanındadır — seçeneklerin burada durma
    gerekçesi `SeparationMode` ile aynı. Etiketler docs/sozluk.md'ye tabidir.
    """

    TOGETHER = "TOGETHER", "Şubeler bir arada"
    SPREAD = "SPREAD", "Şubeler salonlara dağıtılır"


class ProximityMode(models.TextChoices):
    """Kelebek dağıtımında yakınlık önceliği (06.11.2026 kullanıcı kararı).

    "Bütün komşu sıralar" motorun varsayılanıdır: aramanın ağır cezası bütün komşu
    sıralara eşit gider. "En yakın komşular öncelikli" bu cezayı yalnız önündeki sıraya
    ve koridorun tam karşısına verir (`sinav.engine._closest_neighbour`); bu yüzden
    komşu sıra çifti sayısı artabilir. Yön sıralaması sınırlı kanıta, ceza sayısı
    varsayıma dayanır: seçim okulun tercihidir, varsayılan kapalıdır. Okul varsayılanı
    `SchoolConfig.default_proximity_mode`, oturum değeri
    `sinav.ExamSession.proximity_mode`; etiketler docs/sozluk.md'ye tabidir.
    """

    STANDARD = "STANDARD", "Bütün komşu sıralar"
    CLOSEST = "CLOSEST", "En yakın komşular öncelikli"


class SchoolType(models.TextChoices):
    """Okul türü — ders havuzunun çizelge kaynağı ve seviye kümesi bundan türetilir (U4).

    Her türün haftalık ders çizelgesi `data/ders-cizelgeleri/<program>.md`
    dosyalarından gelir (`apps.dersler.catalog`): dosyanın `okul_turu` meta
    satırı bu koda bağlanır. Veri dosyası olmayan tür de seçilebilir — havuz
    boş başlar, arayüz bunu söyler (`GET /setup/school-types/` `available`).
    Ortaöğretimde hepsi 9-12'dir; Hazırlık (0) `has_prep_class` ile eklenir.
    """

    ANADOLU_LISESI = "ANADOLU_LISESI", "Anadolu Lisesi"
    FEN_LISESI = "FEN_LISESI", "Fen Lisesi"
    SOSYAL_BILIMLER_LISESI = "SOSYAL_BILIMLER_LISESI", "Sosyal Bilimler Lisesi"
    ANADOLU_IMAM_HATIP_LISESI = "ANADOLU_IMAM_HATIP_LISESI", "Anadolu İmam Hatip Lisesi"
    MESLEKI_VE_TEKNIK_ANADOLU_LISESI = (
        "MESLEKI_VE_TEKNIK_ANADOLU_LISESI",
        "Mesleki ve Teknik Anadolu Lisesi",
    )
    COK_PROGRAMLI_ANADOLU_LISESI = (
        "COK_PROGRAMLI_ANADOLU_LISESI",
        "Çok Programlı Anadolu Lisesi",
    )
    GUZEL_SANATLAR_LISESI = "GUZEL_SANATLAR_LISESI", "Güzel Sanatlar Lisesi"
    SPOR_LISESI = "SPOR_LISESI", "Spor Lisesi"


#: Okul türü → hazırlıksız seviye listesi. Hazırlık (0) `has_prep_class` ile eklenir.
#: Ortaöğretim kurumlarının tamamı 9-12'dir (OKY md. 4); tür farkı seviye
#: kümesinde değil çizelge dosyasında yaşar.
SCHOOL_TYPE_LEVELS: dict[str, tuple[int, ...]] = {
    str(school_type): (9, 10, 11, 12) for school_type in SchoolType
}

#: Hazırlık sınıfının seviye kodu (OYS `ders_yapisi.PREP_COURSE_LEVEL` paritesi).
PREP_LEVEL = 0

#: Günlük ders saati sayısının varsayılanı. Genel ortaöğretimde haftalık ders
#: çizelgeleri 8 saat/gün üzerine kuruludur; mesleki ve teknik programlarda
#: değiştiği için alan AYARDIR (`SchoolConfig.daily_period_count`).
DEFAULT_DAILY_PERIOD_COUNT = 8

#: Ayarlanabilir üst sınır — ikili öğretim/atölye günü dâhil makul tavan.
MAX_DAILY_PERIOD_COUNT = 16


def grade_levels_for(school_type: str, *, has_prep_class: bool) -> tuple[int, ...]:
    """Okul türü + hazırlık bayrağından geçerli sınıf seviyeleri (artan sırada)."""
    base = SCHOOL_TYPE_LEVELS.get(school_type, SCHOOL_TYPE_LEVELS[SchoolType.ANADOLU_LISESI])
    return (PREP_LEVEL, *base) if has_prep_class else base


class SchoolConfig(BaseModel):
    """Kurum bilgisi — TEK satır (singleton, pk=1).

    Kurulum sihirbazı doldurur; evrak antedi (okul adı/ilçe/müdür) buradan
    çözülür. `setup_completed` sihirbaz kapısıdır.

    `app_password_hash` (DD F5-D5 kalıbı, tasarım §5): adı tarihsel — içeriği
    parolanın özeti DEĞİLDİR; veri anahtarının (DEK) tek yönlü parmak izini
    tutar (`shared.crypto.key_fingerprint`). Parola/tuz/sarmal `guvenlik.json`
    dosyasındadır; DB ile güvenlik dosyasının eşleşmesi bu damgayla denetlenir
    ve alan şifreleme geçişi bu alanla AYNI işlemde damgalanır.
    """

    SINGLETON_PK = 1

    school_name = models.CharField("okul adı", max_length=255, blank=True, default="")
    province = models.CharField("il", max_length=64, blank=True, default="")
    district = models.CharField("ilçe", max_length=64, blank=True, default="")
    principal_name = models.CharField("müdür adı", max_length=128, blank=True, default="")
    school_type = models.CharField(
        "okul türü",
        max_length=32,
        choices=SchoolType.choices,
        default=SchoolType.ANADOLU_LISESI,
    )
    has_prep_class = models.BooleanField("hazırlık sınıfı var", default=False)
    # Kademeli dönüşüm / çok programlı okul: seviye → uygulanan çizelge program
    # anahtarları. BOŞ sözlük = varsayılan (okul türü + hazırlık bayrağı + ders
    # yılından `apps.dersler.catalog.default_assignment` türetir). Dolu ise her
    # seviye için YALNIZ yazılan programlar uygulanır; yazılmayan seviye
    # varsayılanda kalır. Örn. AL→Fen dönüşümünün ilk yılı:
    # {"9": ["fen-lisesi-2025"]}. Küme/şube kimliği gibi hiçbir oturum kaydına
    # yazılmaz; yalnız katalog senkronunun girdisidir.
    level_programs = models.JSONField(
        "seviye bazlı çizelge programları",
        default=dict,
        blank=True,
        help_text='{"9": ["fen-lisesi-2025"], "10": ["anadolu-lisesi-2025"]} — boşsa varsayılan.',
    )
    # Ders kataloğunun en son hangi girdiyle (program ataması + dosya özetleri +
    # ders yılı) senkronlandığının damgası; `apps.dersler.services
    # .ensure_catalog_synced` farkı görünce kataloğu yeniden türetir.
    catalog_stamp = models.CharField("katalog damgası", max_length=64, blank=True, default="")
    # Kız/erkek ayrışmasının OKUL varsayılanı (20.09.2026 kullanıcı kararı K2):
    # ihtiyacı olan okul bir kez ayarlar, her oturumda yeniden seçmez. Yeni
    # oturum bu değerle açılır; oturum bazında (yalnız taslakken) değiştirilir.
    default_separation_mode = models.CharField(
        "kız/erkek ayrışması varsayılanı",
        max_length=8,
        choices=SeparationMode.choices,
        default=SeparationMode.NONE,
    )
    # Şube dağılımının OKUL varsayılanı (25.10.2026 kullanıcı kararı): ayrışma
    # kuralıyla aynı düzen — yeni oturum bu değerle açılır, oturumda (yalnız
    # taslakken) değiştirilir. Varsayılan bugünkü davranıştır (bir arada).
    default_section_spread = models.CharField(
        "şube dağılımı varsayılanı",
        max_length=10,
        choices=SectionSpreadMode.choices,
        default=SectionSpreadMode.TOGETHER,
    )
    # Yakınlık önceliğinin OKUL varsayılanı (06.11.2026): şube dağılımıyla aynı düzen.
    default_proximity_mode = models.CharField(
        "yakınlık önceliği varsayılanı",
        max_length=10,
        choices=ProximityMode.choices,
        default=ProximityMode.STANDARD,
    )
    setup_completed = models.BooleanField("kurulum tamamlandı", default=False)
    app_password_hash = models.CharField(
        "uygulama parolası özeti", max_length=255, blank=True, default=""
    )
    # B6 — program köprüsü SADELEŞTİR: OYS zil çizelgesinin yerini alan
    # düzenlenebilir varsayılan ders saati listesi. Öğe şekli OYS sözleşmesiyle
    # birebir: {"no": int, "name": str, "start": "SS:DD"}. Boş liste →
    # apps.sinav.services_calendar.default_bell_schedule() kullanılır.
    bell_schedule = models.JSONField(
        "ders saati listesi",
        default=list,
        blank=True,
        help_text='[{"no": 1, "name": "1. Ders", "start": "08:30"}, ...] — boşsa varsayılan.',
    )
    # Günlük ders saati sayısı AYARDIR, sabit değil: genel liselerde 8 saat
    # yerleşiktir ama mesleki/teknik programlarda atölye ve işletmede beceri
    # eğitimi günleriyle değişir (03.09.2026 kararı). `bell_schedule` boşken
    # varsayılan zil çizelgesi BU SAYIDAN türetilir — iki alan çelişirse
    # elle girilmiş `bell_schedule` kazanır (idari veri ham veriyi ezmez).
    daily_period_count = models.PositiveSmallIntegerField(
        "günlük ders saati sayısı",
        default=DEFAULT_DAILY_PERIOD_COUNT,
        help_text="Bir okul gününde kaç ders saati var (genel liselerde 8).",
    )
    # Sınav yapılabilecek ders saatleri (saat no listesi); BOŞ = tümü serbest.
    # Otomatik takvim yerleştirici YALNIZ bu saatlere koyar; elle yerleştirmede
    # dışına çıkmak uyarı üretir — idari takdir sert kısıta çevrilmez.
    exam_period_nos = models.JSONField(
        "sınav ders saatleri",
        default=list,
        blank=True,
        help_text="[1, 2, 3] — sınav yapılabilecek ders saatleri; boşsa tümü.",
    )
    # Eğitim modeli + öğleden sonra çizelgesi (20.09.2026): ikili eğitimde aynı
    # ders saati iki farklı zamana denk gelir. `bell_schedule` SABAH (ya da tam
    # gün) oturumudur; ikinci oturum ayrı alanda durur — tek listeye "shift"
    # kolonu eklemek `{no, name, start}` sözleşmesini ve saat no'suna göre
    # çalışan ızgara anahtarını kırardı.
    education_model = models.CharField(
        "eğitim modeli",
        max_length=10,
        choices=EducationModel.choices,
        default=EducationModel.FULL_DAY,
    )
    afternoon_bell_schedule = models.JSONField(
        "öğleden sonra ders saatleri",
        default=list,
        blank=True,
        help_text="İkili eğitimde öğle grubunun çizelgesi; boşsa sabahınki kullanılır.",
    )
    # Ders akışı PARAMETRELERİ (ilk ders, süre, teneffüs, uzun ara, blok düzeni).
    # Çizelgenin kendisi yukarıdaki listelerdir — bu alanlar yalnız hesaplayıcıyı
    # yeniden doldurmak içindir, çünkü idareci hesaptan sonra satırları ELLE
    # düzeltebilir ve o düzeltme akıştan türetilemez.
    bell_flow = models.JSONField("ders akışı", default=dict, blank=True)
    afternoon_bell_flow = models.JSONField("öğleden sonra ders akışı", default=dict, blank=True)
    # Okulun OYSS ayarları (19.12.2026, kullanıcı kararı): Bakanlık takviminin okula
    # uygulanışındaki varsayılanlar okuldan okula değişir. YALNIZ varsayılandan sapan
    # değer saklanır — `{"single_period": 3, "double_periods": [1, 5], "courses":
    # {"<düzey>:<AD ANAHTARI>": <ders kimliği> | 0}}`; 0 = bu okulda OYSS uygulanmaz.
    # Boş sözlük = Bakanlık kuralı + kendiliğinden eşleşme. Doğrulama ve okuma
    # `sinav.services_calendar`dadır (okul, sinav'ı import etmez).
    oyss_settings = models.JSONField("OYSS ayarları", default=dict, blank=True)

    class Meta:
        verbose_name = "kurum yapılandırması"
        verbose_name_plural = "kurum yapılandırması"

    def __str__(self) -> str:
        return self.school_name or "Kurulmamış okul"

    @classmethod
    def load(cls) -> SchoolConfig:
        """Singleton satırı döndürür; yoksa KAYDEDİLMEMİŞ varsayılan (okuma yazmaz)."""
        instance: SchoolConfig | None = cls.objects.filter(pk=cls.SINGLETON_PK).first()
        return instance if instance is not None else cls(pk=None)

    @property
    def grade_levels(self) -> tuple[int, ...]:
        """Bu okulda geçerli sınıf seviyeleri (0=Hazırlık dahil olabilir)."""
        return grade_levels_for(self.school_type, has_prep_class=self.has_prep_class)


class SchoolYear(BaseModel):
    """Ders yılı (örn. '2026-2027'). Tek-aktif kuralı hem serviste hem DB kısıtında."""

    name = models.CharField("ad", max_length=32)
    start_date = models.DateField("başlangıç")
    end_date = models.DateField("bitiş")
    is_active = models.BooleanField("aktif", default=False)

    class Meta:
        verbose_name = "ders yılı"
        verbose_name_plural = "ders yılları"
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_schoolyear_name_alive",
            ),
            # Savunma hattı: aktif yıl değişimi serviste "önce eskisini kapat"
            # sırasıyla yapılır; kısıt yarış/hata durumunda ikinci aktifi keser.
            models.UniqueConstraint(
                fields=["is_active"],
                condition=models.Q(is_active=True, deleted_at__isnull=True),
                name="uq_schoolyear_single_active",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class SchoolTerm(BaseModel):
    """Ders yılının iki dönemi.

    Sınav takvimi (F6, `ExamCalendar.semester`) ve dönem bazlı raporlar buna
    bağlanır; tahminî sınav pencereleri (`statutory_window`) dönem sınırlarına kırpılır.
    """

    school_year = models.ForeignKey(
        SchoolYear,
        on_delete=models.CASCADE,
        related_name="terms",
        verbose_name="ders yılı",
    )
    sequence = models.PositiveSmallIntegerField("dönem", choices=((1, "1. dönem"), (2, "2. dönem")))
    start_date = models.DateField("başlangıç")
    end_date = models.DateField("bitiş")

    class Meta:
        verbose_name = "ders dönemi"
        verbose_name_plural = "ders dönemleri"
        ordering = ["school_year", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["school_year", "sequence"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_schoolterm_year_sequence_alive",
            ),
            models.CheckConstraint(
                condition=models.Q(sequence__in=(1, 2)),
                name="ck_schoolterm_sequence",
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="ck_schoolterm_date_order",
            ),
        ]
        indexes = [
            models.Index(fields=["school_year", "start_date"], name="schoolterm_year_start_idx"),
        ]

    @property
    def name(self) -> str:
        return f"{self.sequence}. dönem"

    def __str__(self) -> str:
        return f"{self.school_year.name} · {self.name}"


class Personnel(BaseModel):
    """Okul personeli — login'siz sicil kaydı.

    Gözetmen aday havuzu (F7) = aktif personel − muaf; `is_active` bu yüzden
    buradadır. Ad-soyad ŞİFRELİDİR (U3) — ada dayalı arama/teklik Python
    katmanında yapılır (TB3), unvan/branş süzgeçleri DB tarafında kalır.
    """

    first_name = EncryptedCharField("ad", max_length=100)
    last_name = EncryptedCharField("soyad", max_length=100)
    title = models.CharField("unvan", max_length=64, blank=True, default="")
    branch = models.CharField("branş", max_length=64, blank=True, default="")
    is_active = models.BooleanField("aktif", default=True)

    class Meta:
        verbose_name = "personel"
        verbose_name_plural = "personel"
        # Şifreli alanda DB sıralaması anlamsızdır (token sırası) — kayıt sırası
        # kararlı olsun diye pk; ad sıralaması selector'da Python ile yapılır.
        ordering = ["pk"]

    def __str__(self) -> str:
        return self.full_name

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def get_full_name(self) -> str:
        """OYS `User.get_full_name` paritesi — evrak şablonları (AYNEN kopya) bu adı çağırır."""
        return self.full_name


class ClassSectionGroup(BaseModel):
    """Şube kümesi — "Sayısal", "Eşit Ağırlık", "Dil" gibi seçim kolaylığı etiketi.

    AMACI YALNIZ SEÇİM MALİYETİNİ DÜŞÜRMEKTİR: sınav sihirbazında şubeler tek
    tek işaretlenmek yerine küme çipiyle topluca eklenir. Küme kimliği HİÇBİR
    oturum kaydına yazılmaz — `ExamSessionCourse.section_ids` somut şube
    pk'leri tutmaya devam eder. Aksi hâlde küme sonradan değişince ONAYLANMIŞ
    oturumun katılımcı kümesi geriye dönük kayar; bu SNAPSHOT desenini ve
    "aynı seed → aynı dağıtım" sözleşmesini bozardı.

    Üyelik TEKtir (kullanıcı kararı 31.08.2026): bir şube en çok bir kümededir
    (`ClassSection.group`). Küme yıldan bağımsızdır — "Sayısal" her yıl aynı
    kümedir; yıla bağlanan şubenin kendisidir. Kişisel veri içermez.
    """

    name = models.CharField("küme adı", max_length=60)
    order = models.PositiveSmallIntegerField("sıra", default=0)

    class Meta:
        verbose_name = "şube kümesi"
        verbose_name_plural = "şube kümeleri"
        # Görüntü sıralaması Türk alfabesiyle selector'da; DB sırası kararlı olsun.
        ordering = ["order", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_classsectiongroup_name_alive",
            )
        ]

    def __str__(self) -> str:
        return self.name


class ClassSection(BaseModel):
    """Şube kataloğu — ders yılı içinde görülen (seviye, şube) çiftleri.

    İçe aktarma sonrası tohumlanır (`imports._ensure_class_sections`), elle de
    eklenebilir. F2'de `ExamRoom.linked_section` buna FK verir (klasik düzen ve
    "şube dersliği" eşlemesi); R2k şube yoklaması bu katalogdan üretilir.
    """

    school_year = models.ForeignKey(
        SchoolYear,
        on_delete=models.PROTECT,
        related_name="class_sections",
        verbose_name="ders yılı",
    )
    class_level = models.PositiveSmallIntegerField("sınıf")
    class_section = models.CharField("şube", max_length=8)
    group = models.ForeignKey(
        ClassSectionGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sections",
        verbose_name="şube kümesi",
        help_text="Yalnız seçim kolaylığı; oturum kaydına küme kimliği YAZILMAZ.",
    )
    # Vardiya KÜME DEĞİLDİR: küme yalnız seçim kolaylığıdır ve hiçbir kayda
    # yazılmaz (CLAUDE.md §3), vardiya ise evrakın saatini belirleyen VERİDİR.
    shift = models.CharField(
        "oturum",
        max_length=10,
        choices=Shift.choices,
        blank=True,
        default="",
        help_text="İkili eğitimde şubenin oturumu; tam gün okulda boş bırakılır.",
    )

    class Meta:
        verbose_name = "şube"
        verbose_name_plural = "şubeler"
        ordering = ["school_year", "class_level", "class_section"]
        constraints = [
            models.UniqueConstraint(
                fields=["school_year", "class_level", "class_section"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_class_section_alive",
            )
        ]
        indexes = [
            models.Index(
                fields=["school_year", "class_level", "class_section"],
                name="okul_class_section_lookup_idx",
            )
        ]

    def __str__(self) -> str:
        return f"{self.school_year.name} — {self.class_label}"

    @property
    def class_label(self) -> str:
        if self.class_level == 0:
            return f"Hz/{self.class_section}"
        return f"{self.class_level}/{self.class_section}"


class SubjectDepartment(BaseModel):
    """Zümre — okul zümre başkanları kurulunu oluşturan sınıf/alan zümreleri.

    Mevzuat karşılığı "eğitim kurumu sınıf/alan zümresi": aynı sınıfı okutan
    veya alanı aynı olan öğretmenlerden oluşan zümre (Ölçme ve Değerlendirme
    Yönetmeliği md. 3; Yazılı ve Uygulamalı Sınavlar Yönergesi md. 4). Okul
    geneli ortak yazılı sınavların soru/uygulama/değerlendirme sorumluluğu bu
    zümrelerdedir (YUSY md. 5), imza bloğu da buradan beslenir.

    B7 revizyonu: sınav takvimi PDF'inin imza bloğu artık "her ders bir zümre"
    varsaymaz — takvime SEÇİLEN zümreler basılır (`ExamCalendar
    .signatory_departments`). 01.10.2026 kullanıcı kararı: zümre seçilmemiş
    takvimde ve mazeret sınav takviminde KURULDAKİ (`is_board_member`) zümrelerin
    tamamı basılır; eski "takvimdeki derslerden boş imza çizgisi" dalı kalktı
    (`services_calendar.department_chairs`).

    Başkan adı `Personnel` üzerindeki ŞİFRELİ alandan okunur; bu modelde ad
    kopyası TUTULMAZ. Zümre adı düz metindir — teklik kısıtı DB'de çalışır.
    """

    name = models.CharField("zümre adı", max_length=80)
    head = models.ForeignKey(
        "okul.Personnel",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="chaired_departments",
        verbose_name="zümre başkanı",
        help_text="Personel sicilinden seçilir; boş bırakılırsa evrakta noktalı çizgi basılır.",
    )
    is_board_member = models.BooleanField(
        "kurul üyesi",
        default=True,
        help_text="Okul zümre başkanları kuruluna katılan zümre.",
    )
    # Zümrenin BRANŞLARI (20.09.2026, kullanıcı isteği): öğretmen sicilindeki
    # `Personnel.branch` değerleri. İki işe yarar — zümreler branşlardan ÜRETİLİR
    # (`services.departments.generate_from_branches`) ve başkan seçicisi yalnız bu
    # branşların öğretmenlerini listeler. Liste metindir, FK değil: branş ayrı bir
    # katalog değildir, e-Okul listesinden gelen serbest metindir; eşleşme yazıma
    # değil ANAHTARA göredir (`branch_key` — büyük/küçük harf, şapka ve boşluk
    # farkları aynı branştır). Boş liste = branşı tanımsız zümre: başkan adayı bütün
    # aktif öğretmenlerdir (eski davranış). Bir branş EN ÇOK bir zümrededir.
    branches = models.JSONField(
        "branşlar",
        default=list,
        blank=True,
        help_text="Zümrenin öğretmen sicilindeki branşları; başkan adayları bunlardan listelenir.",
    )

    class Meta:
        verbose_name = "zümre"
        verbose_name_plural = "zümreler"
        # Ad ŞİFRELİ DEĞİL — Personnel'deki Python dolambacı burada gerekmez.
        # Görüntü sıralaması yine de Python'da (Türk alfabesi, selectors).
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(deleted_at__isnull=True),
                name="uq_subjectdepartment_name_alive",
            )
        ]

    def __str__(self) -> str:
        return self.name


class StudentStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Aktif"
    LEFT = "LEFT", "Ayrıldı"


class Student(BaseModel):
    """Öğrenci — kelebek dağıtımının kişi kaydı (tasarım §4).

    Evrak sözleşmesi: `full_name`, `student_number`, `class_label` — OYS
    sinav_islemleri SNAPSHOT alanları (SeatAssignment vb.) bu üçünden kopyalanır.

    ŞİFRELEME KAPSAMI (U3, tasarım §5): `first_name`/`last_name`/`gender`
    şifrelidir; okul no ve sınıf/şube AÇIKTIR (motor, sıralama, teklik ve
    süzgeçler bunlara dayanır; ad olmadan takma-adlıdırlar). TCKN ve veli alanı
    YOKTUR.

    `gender` TEK demografi alanıdır ve 20.09.2026'da kullanıcı kararıyla
    eklendi: kız/erkek ayrışması yerleştirme kuralının girdisidir, kaynağı
    e-Okul sınıf listesidir. Hiçbir evraka, dışa aktarıma ya da ekran rozetine
    BASILMAZ; şifreli olduğu için DB'de süzülemez/sıralanamaz (selector
    katmanında Python ile — tasarım §5).
    """

    first_name = EncryptedCharField("ad", max_length=100)
    last_name = EncryptedCharField("soyad", max_length=100)
    gender = EncryptedCharField("cinsiyet", max_length=1, blank=True, default="")
    student_number = models.CharField("okul no", max_length=16, blank=True, default="")
    class_level = models.PositiveSmallIntegerField("sınıf", null=True, blank=True)
    class_section = models.CharField("şube", max_length=8, blank=True, default="")
    status = models.CharField(
        "durum", max_length=16, choices=StudentStatus.choices, default=StudentStatus.ACTIVE
    )

    class Meta:
        verbose_name = "öğrenci"
        verbose_name_plural = "öğrenciler"
        # Ad şifreli → DB'de ada sıralanamaz; sınıf/şube/no sıralaması yeter
        # (okul no metin alanıdır, sayısal sıralama selector'da yapılır).
        ordering = ["class_level", "class_section", "student_number"]
        indexes = [
            models.Index(fields=["class_level", "class_section"], name="okul_student_class_idx"),
        ]
        constraints = [
            # Okul numaralı AKTİF canlı kayıt tekil — içe aktarma upsert anahtarı.
            # Ayrılan öğrencinin numarası ileride başka öğrenciye verilebilir.
            models.UniqueConstraint(
                fields=["student_number"],
                condition=(
                    models.Q(deleted_at__isnull=True, status="ACTIVE")
                    & ~models.Q(student_number="")
                ),
                name="uq_student_number_active_alive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.class_label or 'sınıfsız'})"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def class_label(self) -> str:
        """'10/A' — evrak ve arayüzün beklediği sınıf etiketi; sınıfsız → ''."""
        if self.class_level is None or not self.class_section:
            return ""
        if self.class_level == 0:
            return f"Hz/{self.class_section}"
        return f"{self.class_level}/{self.class_section}"


class StudentPhoto(BaseModel):
    """Öğrencinin e-Okul fotoğrafı (19.09.2026) — fotoğraflı salon planı ve yoklama için.

    Kaynak e-Okul'un fotoğraflı öğrenci listesi (OOG01001R080) Excel ihracıdır
    (`eokul_foto`, `services.photos`); eşleşme okul numarasıyla.

    KVKK (kullanıcı kararı 19.09.2026 — "veritabanında, yedeğe girer"):
    - Uygulama parolası açıksa adlar gibi Fernet ile ŞİFRELİ saklanır
      (`EncryptedTextField`, base64 JPEG); parola açma/kapama geçişi alanı
      kendiliğinden kapsar (`app_password.encrypted_field_map`).
    - Görüntü YENİDEN KODLANIR: meta veri (EXIF vb.) atılır, boyut sınırlanır.
    - Öğrenci ayrılınca ya da silinince fotoğraf KATI silinir (soft-delete yok —
      kişisel veri artığı kalmasın); Ayarlar'dan hepsi tek düğmeyle silinir.
    - Arşiv evrakı fotoğrafın KOPYASINI tutmaz (snapshot deseni ad/no içindir):
      silinen fotoğraf eski oturumun evrakında da basılmaz.
    """

    student = models.OneToOneField(
        Student,
        on_delete=models.CASCADE,
        related_name="photo",
        verbose_name="öğrenci",
    )
    image = EncryptedTextField("fotoğraf", help_text="Yeniden kodlanmış JPEG (base64).")
    sha256 = models.CharField(
        "özet",
        max_length=64,
        help_text="Yeniden kodlanmış JPEG'in özeti — aynı fotoğrafın yeniden aktarımını ayırt eder.",
    )
    width = models.PositiveSmallIntegerField("genişlik")
    height = models.PositiveSmallIntegerField("yükseklik")

    class Meta:
        verbose_name = "öğrenci fotoğrafı"
        verbose_name_plural = "öğrenci fotoğrafları"
        ordering = ["student"]

    def __str__(self) -> str:
        return f"fotoğraf — öğrenci {self.student_id}"


class ImportSourceType(models.TextChoices):
    """İçe aktarma kaynak türü (xlsx ve pano yapıştırma AYNI türdedir)."""

    STUDENTS = "STUDENTS", "Öğrenci"
    PERSONNEL = "PERSONNEL", "Personel"
    # e-Okul "Seçmeli Ders Öğrencileri" (OOK10002R010) PDF'i — `dersler.enrollment_import`.
    ELECTIVES = "ELECTIVES", "Seçmeli ders öğrencileri"
    PHOTOS = "PHOTOS", "Öğrenci fotoğrafları"


class ImportStatus(models.TextChoices):
    RUNNING = "RUNNING", "Çalışıyor"
    COMPLETED = "COMPLETED", "Tamamlandı"
    FAILED = "FAILED", "Başarısız"
    PREVIEWED = "PREVIEWED", "Önizlendi"


class ImportRun(BaseModel):
    """Her toplu içe aktarma için bir kayıt (geçmiş izi + idempotency uyarısı).

    DD kalıbı: aynı dosyanın yeniden COMMIT'i ENGELLENMEZ — `already_imported`
    yalnız UYARIDIR (güncelleme meşru). Kısıt bozulmasın diye yeniden commit
    MEVCUT COMPLETED satırı günceller (yeni satır açmaz).
    """

    source_type = models.CharField(
        "kaynak türü", max_length=16, choices=ImportSourceType.choices, db_index=True
    )
    file_name = models.CharField("dosya adı", max_length=255, blank=True, default="")
    file_hash = models.CharField("içerik özeti (SHA256)", max_length=64, db_index=True)
    status = models.CharField(
        "durum", max_length=16, choices=ImportStatus.choices, default=ImportStatus.RUNNING
    )
    started_at = models.DateTimeField("başlangıç", default=timezone.now)
    finished_at = models.DateTimeField("bitiş", null=True, blank=True)
    report = models.JSONField("rapor", default=dict, blank=True)

    class Meta:
        verbose_name = "içe aktarma koşusu"
        verbose_name_plural = "içe aktarma koşuları"
        ordering = ["-started_at"]
        indexes = [
            models.Index(fields=["source_type", "file_hash"], name="okul_importrun_hash_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["source_type", "file_hash"],
                condition=models.Q(deleted_at__isnull=True, status="COMPLETED"),
                name="uq_importrun_completed_per_hash",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_source_type_display()} — {self.file_name or self.file_hash[:12]}"
