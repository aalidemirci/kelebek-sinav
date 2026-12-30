"""MEVZUAT DENETÇİSİNİN PROJEYE ÖZEL AYARLARI (Kelebek Sınav).

Çekirdek (`mevzuat_atif.py`, `mevzuat_kutugu.py`, `mevzuat_esitle.py`, `mevzuat_adlari.json`)
evrakmotoru deposundan AYNEN kopyalanır, burada düzenlenmez. Projeye özel ne varsa bu dosyadadır.
Kilit testi: `packaging/tests/test_mevzuat_atiflari.py`.
"""

import os

KOK = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MEVZUAT = os.path.join(KOK, "docs", "mevzuat")
UZANTI = (".py", ".ts", ".tsx", ".html", ".md", ".css", ".json", ".yml", ".sh")

OKY = "ortaogretim-kurumlari-yonetmeligi.md"
ODY = "meb-olcme-ve-degerlendirme-yonetmeligi.md"
YUSY = "meb-yazili-ve-uygulamali-sinavlar-yonergesi.md"
OEHY = "ozel-egitim-hizmetleri-yonetmeligi.md"
KVKK = "6698-kvkk.md"
KHK573 = "ozel-egitim-hakkinda-khk-573.md"

# Taranmayanlar: denetçinin kendisi (örnek atıflar taşır) ve o günün kaydı olan, yeniden
# yazılmayan belgeler (keşif raporu, tarihli değerlendirme, sürüm notları).
ATLA = {
    "scripts/mevzuat/",
    "packaging/tests/test_mevzuat_atiflari.py",
    "docs/kesif/",
    "docs/degerlendirme/",
    "CHANGELOG.md",
}

KISALTMA = {
    "573 KHK": KHK573,
    "573 sayılı KHK": KHK573,
    "573 sayılı Özel Eğitim Hakkında KHK": KHK573,
    "573 sayılı Özel Eğitim Hakkında Kanun Hükmünde Kararname": KHK573,
    "Ölçme ve Değ. Yön.": ODY,
}

# Mevzuat olmayan "md." atıfları: ders çizelgelerinin kendi açıklama maddeleri ve Bakanlık yazıları.
IC = [
    "Açıklamalar",
    "Açıklama",
    "açıklama",
    "Takvim açıklaması",
    "takvim açıklaması",
    "Bakanlık yazısı",
    "ÖDSHGM yazısı",
    "yazı",
    "yazısı",
]

# Adı yazılmamış atfın ("md. 5/2-ç") o dosyada hangi mevzuat olduğu: YALNIZ tek mevzuatlı dosyalar.
VARSAYILAN = [
    ("docs/mevzuat-notlari/6698-kvkk.md", KVKK),
    ("docs/mevzuat-notlari/ortaogretim-kurumlari-yonetmeligi.md", OKY),
    ("docs/mevzuat-notlari/ozel-egitim-hizmetleri-yonetmeligi.md", OEHY),
    ("docs/mevzuat-notlari/olcme-ve-degerlendirme-yonetmeligi.md", ODY),
    # Uygulanmış göç dosyası değiştirilmez; "Yönerge md. 5/1-s" YUSY'dir.
    ("backend/apps/sinav/migrations/0015_mazeret_takvimi.py", YUSY),
]

# Kanonik korpusta (evrakmotoru/mevzuat) bu adla karşılığı olmayan metinler ve gerekçesi.
YEREL = {
    KHK573: "Seçilmiş maddeler, mevzuat.gov.tr'den; kanonik korpusta bu KHK yok.",
    "meb-2026-2027-ortak-yazili-sinavlar.md": (
        "Bakanlık yazısı ve ülke geneli sınav takvimi. Kanonikteki nüsha okula gelen yazıdır "
        "(ilçe adı ve doğrulama kodu taşır), bu depo herkese açık olduğundan alınmaz."
    ),
    "meb-2026-2027-oyss.md": "OYSS Uygulama Kılavuzu'ndan seçilmiş bölümler; kanonikte tam karşılığı yok.",
}

# Kullanıcının gördüğü metinde adı o cümlede yazmayan atıf → hangi mevzuat. Metnin gelişinden
# bellidir (aynı hücre, "aynı Yönetmelik", alıntının kendi içi); test bununla çözer.
ADSIZ_KARSILIK = {
    # Hücrenin başında OKY yazar: "OKY md. 164/1-ı (kınama) + md. 48/4".
    ("backend/templates/sinav/reports/r7_tutanak.html", "48/4"): OKY,
    # "Ortaöğretim Kurumları Yönetmeliği md. 45/1-a (…) ve aynı Yönetmelik md. 45/1-ğ".
    ("backend/templates/sinav/reports/bep_idare_ozeti.html", "45/1-ğ"): OKY,
    # OKY md. 48/1 alıntısının içindeki "36 ncı maddenin yedinci fıkrası".
    ("frontend/src/modules/kilavuz/KilavuzPage.tsx", "36/7"): OKY,
    # Alan açıklaması ("Yönerge md. 5/1-s"): değiştirmek göç dosyası doğurur.
    ("backend/apps/sinav/models.py", "5/1-s"): YUSY,
}

# Kullanıcının gördüğü ve yazdırdığı HER atıf → hükümden birebir alıntı(lar). Atfın dayandığı
# cümle yazılır; hüküm değişir ya da bent kayarsa alıntı tutmaz ve test düşer. Tırnak işareti ve
# satır sonu karşılaştırmaya girmez.
DAYANAKLAR: dict[tuple[str, str], tuple[str, ...]] = {
    (KVKK, "5/2-ç"): (
        "Veri sorumlusunun hukuki yükümlülüğünü yerine getirebilmesi için zorunlu olması",
    ),
    (KVKK, "6"): ("sağlığı", "biyometrik ve genetik verileri özel nitelikli kişisel veridir"),
    (KVKK, "6/1"): ("sağlığı", "biyometrik ve genetik verileri özel nitelikli kişisel veridir"),
    (KHK573, "16/1"): (
        "engellilik durumu ve özellikleri dikkate alınarak sınavlarda gerekli önlemler alınır "
        "ve düzenlemeler yapılır",
    ),
    (OEHY, "20"): (
        "Öğretim ve değerlendirmede kullanılacak yöntem ve teknikler ile öğretim materyallerine",
        "Eğitim ortamına ilişkin düzenlemelere",
    ),
    (OEHY, "24/1"): ("süre, ortam, yöntem, cihaz ve materyallerde düzenlemeler yapılarak",),
    (OEHY, "24/1-a"): ("Öğrencilerin başarıları BEP'lerine göre değerlendirilir",),
    (OEHY, "24/1-b"): (
        "süre, ortam, yöntem, cihaz ve materyallerde düzenlemeler yapılarak gerekli tedbirler "
        "alınır",
    ),
    (OEHY, "47"): (
        "BEP geliştirme birimi okul müdürü veya görevlendireceği bir müdür yardımcısının "
        "başkanlığında",
    ),
    (OEHY, "48"): (
        "Özel eğitim ihtiyacı olan öğrencilerden sınavlarda refakat edilmesi gerekenleri "
        "belirlemek",
    ),
    (ODY, "4/1-d"): (
        "Kaynaştırma/bütünleştirme yoluyla eğitim ve öğretimlerine devam eden öğrencilere "
        "yönelik ölçme değerlendirmede BEP esas alınır",
    ),
    (ODY, "4/1-e"): ("güvenirlik, gizlilik ve tarafsızlık ilkeleri çerçevesinde yapılır",),
    (ODY, "5"): (
        "Okullarda sınavlar Bakanlıkça belirlenen takvim doğrultusunda gerçekleştirilir",
        "ortak yazılı sınavların soruları konu soru dağılım tablosuna göre hazırlanır",
        "Bakanlıkça her dönem için konu soru dağılım tabloları yayımlanır. Bakanlıkça "
        "yayımlanmayan sınıf ve derslere ait konu soru dağılım tabloları il sınıf/alan "
        "zümreleri tarafından",
        "birden fazla şubede okutulan derslerin sınavlarının ortak yapılması esastır",
        "sınavların sayısının ikiyi geçmemesi esastır. Ancak zorunlu hâllerde bir sınav daha "
        "yapılabilir",
        "yazılı sınav süresi bir ders saatini aşamaz",
    ),
    (ODY, "5/1-n"): (
        "başarılarının değerlendirilmesinde BEP'te yer alan amaçlar esas alınır",
    ),
    (ODY, "6/1-ç"): ("yönelik ölçme ve değerlendirmede BEP esas alınır",),
    (YUSY, "4"): ("aynı sınıfı okutan veya alanı aynı olan öğretmenlerden oluşan zümreyi",),
    (YUSY, "5"): (
        "Okul geneli ortak yazılı sınavların uygulanmasına ilişkin iş ve işlemler okul "
        "müdürlüklerince yürütülür",
        "Ortak yazılı sınavların soruları, konu soru dağılım tablosuna göre hazırlanır",
        "Ülke, il ve ilçe geneli ortak yazılı sınavların yapılacağı tarihlerde başka sınav "
        "yapılmaz",
        "Ülke geneli yapılacak ortak yazılı sınavlar Bakanlıkça, il geneli yapılacak ortak "
        "yazılı sınavlar ise il millî eğitim müdürlüğünce belirlenen tarih ve saatlerde yapılır",
        "en geç 5 (beş) iş günü içerisinde velisi tarafından okul müdürlüğüne yazılı olarak "
        "bildirilir",
    ),
    (YUSY, "5/1-s"): (
        "Bir günde yapılacak sınav sayısının ikiyi geçmemesi esastır. Ancak zorunlu hâllerde "
        "bir sınav daha yapılabilir",
    ),
    (YUSY, "5/1-ş"): ("gün ve saatlerde eğitim ve öğretime devam edilir",),
    (YUSY, "5/1-u"): ("yönelik ölçme ve değerlendirmede BEP esas alınır",),
    (YUSY, "5/1-ü"): (
        "Ortak sınavlara katılmayan öğrencilerin bilgileri okul müdürlüğü tarafından sınav "
        "bitiminde e-Okula işlenir",
    ),
    (YUSY, "5/1-y"): ("en geç 5 (beş) iş günü içerisinde velisi tarafından",),
    (YUSY, "5/1-z"): (
        "mazeret sınavına katılmasına karar verilen öğrenciler resmî yazı ile il/ilçe millî "
        "eğitim müdürlüklerine bildirilir",
    ),
    (YUSY, "5/1-aa"): (
        "mazeretleri nedeniyle katılamayan öğrenciler için mazeret sınavı yapılır",
        "tarihi il millî eğitim müdürlükleri tarafından ilan edilir",
    ),
    (YUSY, "5/1-bb"): (
        "okul geneli yapılan ortak yazılı sınavların mazeret sınavlarına ilişkin iş ve işlemler "
        "ise okul müdürlüklerince yapılır",
    ),
    (YUSY, "5/1-çç"): (
        "mazeret sınavlarına katılmayan öğrenciler için ayrıca mazeret sınavı yapılmaz",
    ),
    (YUSY, "6"): (
        "Geçerli mazereti olmadan ortak yazılı sınava ve mazeret sınavına katılmayan öğrenciler",
        "aritmetik ortalamaya dâhil edilir",
    ),
    (YUSY, "6/1-f"): (
        "katılmayan öğrencilerin puan hanesine “G”, kopya çeken öğrencilerin puan hanesine “K” "
        "yazılır",
    ),
    (YUSY, "6/1-g"): ("dönem puanları zorunlu hâllerde bir sınav eksiğiyle verilir",),
    (OKY, "36/7"): (
        "özür gününü takip eden en geç 5 iş günü içinde",
        "20 iş gününü aşmamak üzere uzatılabilir",
    ),
    (OKY, "45/1-a"): ("Sınavlarla ilgili gerekli tedbirler okul müdürlüğünce alınır",),
    (OKY, "45/1-g"): (
        "sayısının ikiyi geçmemesi esastır. Ancak zorunlu hâllerde fazladan bir sınav daha "
        "yapılabilir",
    ),
    (OKY, "45/1-ğ"): (
        "Bireyselleştirilmiş Eğitim Programında (BEP) yer alan amaçlar esas alınır",
    ),
    (OKY, "48"): (
        "önceden duyurularak bir defaya mahsus yapılır",
        "birinci dönemdeki özürler için belirlenen süre birinci dönemi",
        "raporlu ve izinli oldukları günlerde yazılı ve uygulamalı sınavlara alınmazlar",
    ),
    (OKY, "48/1"): ("önceden duyurularak bir defaya mahsus yapılır",),
    (OKY, "48/4"): (
        "Geçerli özrü olmadan sınava katılmayan",
        "“G” ve kopya çekenler için “K” olarak belirtilir",
    ),
    (OKY, "48/5"): (
        "raporlu ve izinli oldukları günlerde yazılı ve uygulamalı sınavlara alınmazlar",
    ),
    (OKY, "49"): ("takip eden 10 işgünü içinde öğrenciye duyurulur",),
    (OKY, "86/4"): (
        "Sınav, proje ve performans çalışması ve bu kapsamdaki diğer iş ve işlemleri yürütür",
    ),
    (OKY, "164/1-h"): ("akışını ve düzenini bozacak davranışlarda bulunmak",),
    (OKY, "164/1-ı"): ("Kopya çekmek veya çekilmesine yardımcı olmak",),
    (OKY, "164/1-l"): (
        "Bilişim araçlarını öğretmenler kurulunca belirlenen usul ve esaslara aykırı şekilde "
        "kullanmak",
    ),
    (OKY, "164/1-o"): ("bilişim araçlarını yanında bulundurmak ve kullanmak",),
    (OKY, "164/2-j"): ("Toplu kopya çekmek veya çekilmesine yardımcı olmak",),
    (OKY, "164/3-ı"): ("Zor kullanarak veya tehditle kopya çekmek",),
    (OKY, "164/3-j"): ("Yerine başkasını sınava sokmak, başkasının yerine sınava girmek",),
}

# Programın uyguladığı ya da bastığı sayılar: (kaynak dosya, sabit adı, sabitin değeri ya da
# metninde geçen parça, mevzuat, atıf, hükümdeki rakamı taşıyan birebir alıntı).
_TAKVIM = "backend/apps/sinav/services_calendar.py"
KURAL_SAYILARI: list[tuple[str, str, int | str, str, str, str]] = [
    (
        "backend/apps/sinav/services_makeup.py",
        "NOTICE_BUSINESS_DAYS",
        5,
        YUSY,
        "5/1-y",
        "en geç 5 (beş) iş günü içerisinde",
    ),
    (
        "backend/apps/sinav/models.py",
        "MAKEUP_MAX_PER_DAY",
        3,
        YUSY,
        "5/1-s",
        "ikiyi geçmemesi esastır. Ancak zorunlu hâllerde bir sınav daha yapılabilir",
    ),
    (
        _TAKVIM,
        "DEFAULT_CALENDAR_DESCRIPTION",
        "itibaren en geç 5 iş günü içinde",
        YUSY,
        "5/1-y",
        "en geç 5 (beş) iş günü içerisinde",
    ),
    (
        _TAKVIM,
        "DEFAULT_CALENDAR_DESCRIPTION",
        "takip eden 10 iş günü içinde",
        OKY,
        "49",
        "takip eden 10 işgünü içinde öğrenciye duyurulur",
    ),
]
