# CLAUDE.md — Kelebek Sınav

> Her oturumda otomatik yüklenir. Amaç: projeyi ilk kez gören bir ajanın kodu
> doğru okuması ve **kasıtlı kararları kusur sanmaması**. Ana referans:
> `docs/tasarim/2026-08-29-genel-tasarim.md` — "neden böyle?" sorusunun cevabı
> %90 oradadır. Ham keşif malzemesi: `docs/kesif/`.
>
> Depo dili **Türkçe**: yorumlar, commit mesajları, testler, dokümanlar,
> kullanıcıya görünen tüm metinler. Tanımlayıcılar (sınıf/alan/uç adları)
> İngilizce — model ve API yüzeyi OYS'den çıkarıldığı için birebir korunur.

---

## 1. Altın kurallar

1. **Köken iki depo, kalıp değişmez.** İş mantığı OYS'den
   (`../okulapp/backend/apps/sinav_islemleri` + `ders_yapisi`), masaüstü/
   paketleme/M3 iskeleti disiplin-defteri-codex'ten (`../disiplin-defteri-codex`)
   çıkarılır. Tasarım belgesindeki **AYNEN/UYARLA/ALMA** haritasına uymayan
   "iyileştirme" yapma; AYNEN sınıfındaki dosyalarda imza/sözleşme değiştirme.
2. **Eski PySide6 uygulaması (`../sinav-islemleri`) referans DEĞİLDİR** —
   kullanıcı kalitesini beğenmedi; oradan kod alma.
3. **okulapp bu cihazda bayat olabilir.** OYS koduna bakmadan önce
   `git -C ../okulapp fetch` + `origin/main` teyidi.
4. **Tek kullanıcılı, girişsiz, çevrimdışı masaüstü.** "Auth yok / CSRF yok /
   herkese açık endpoint" bulgu değildir (DD §6 kalıbı). Yerel güvenlik =
   oturum belirteci (`X-KS-Token`, fail-closed) + opsiyonel uygulama parolası
   + Fernet alan şifrelemesi (tasarım §5).
5. **Test/lint yalnız Docker'da.** Host'a Python/Node kurulmaz. Kapı:
   `bash scripts/gates.sh` yeşil olmadan iş bitmiş sayılmaz.
6. **KVKK:** TCKN, veli verisi, sağlık serbest metni **hiç toplanmaz**;
   uyarı/hata metinlerinde öğrenci adı asla (okul no kullanılır); gerçek
   öğrenci verisi/e-Okul ihracı depoya girmez. İki katman: `.gitignore`
   ÖNLER, `packaging/depo_sizintisi.py` DENETLER (gates.sh'in ilk kapısı —
   izlenen dosyalarda veri biçimi + TCKN sağlaması arar). Dağıtım paketinin
   karşılığı `packaging/veri_sizintisi.py`, iki platform derlemesinde koşar.
   Her iki betik de bulguyu KONUMLA raporlar, eşleşen değeri BASMAZ —
   hata çıktısı da bir sızıntı kanalıdır.

## 2. Bilinen tuzaklar (gerçek kusurların yaşadığı yerler)

- **Nötr palet (24.12.2026 kullanıcı kararı, tasarım §8):** `secondary-container` ve yüzey
  rolleri GRİDİR, birbirinden ayırt edilmez; grup/durum ayıran renk `bg-subject-*` +
  `text-on-surface` ile verilir (1 mavi, 2 turkuaz, 6 turuncu, 10 mor, 4 fıstık yeşili),
  onay `success-container`dır. Karşıtlık `palet.test.ts` ile kilitlidir (metin ≥ 4,5:1).
- **Genel Bakış toplar, kural yazmaz (24.12.2026, tasarım §8):** `services_dashboard` salt
  okunurdur; yeni iş türü eklenirse hesabı ilgili modülden alınır, `panel/api.ts::taskAction`a
  sayfası yazılır. Satır yalnız SAYI söyler; BEP, tedbir, muafiyet, cinsiyet panele GİRMEZ.
- **Tarih disiplini:** `new Date().toISOString().slice(0,10)` YASAK →
  `lib/format.ts::todayIso()`; backend'de UTC'den yerel tarih türetme yasak.
  Koruma testi `format.test.ts` F0'da taşınır.
- **Türkçe büyük harf:** evrak şablonlarında `text-transform: uppercase`
  YASAK (WeasyPrint i→I basar); Python'da çıplak `.upper()/.lower()` TR metne
  uygulanmaz — normalize yardımcıları kullanılır (yalnız eşleştirme için).
- **hiddenimports (DD borç K7):** her yeni Python bağımlılığı ÜÇ yere elle
  eklenir — `packaging/pyinstaller/*.spec` hiddenimports, `test_spec_kapsami.py`
  içindeki `DAGITIM_IMPORT_ESLEME` ve `giris.py` içindeki `RUNTIME_MODULES`.
  İlk ikisi statiktir; sigorta **`--bagimlilik-duman`** kipidir: paketlenmiş
  ikili her derlemede modülleri gerçekten import eder. (`--pdf-duman` yalnız
  WeasyPrint zincirini sınar — 30.08.2026'da `xlrd` eklendiğinde yeni
  bağımlılığı sınayan kapı olmadığı görüldü.)
- **WeasyPrint ölçü tuzakları (evrak sayfa bütçesi):** iç birim CSS px'tir
  (1 pt = 4/3 px) · tablo hücresine `height` vermek satırı KISALTMAZ, UZATIR
  (satır ölçüsü punto + dolgu ile ayarlanır) · gövdedeki `<style>` ve inline
  `style` özniteliğindeki CSS değişkenleri YOK SAYILIR (hesaplanan kurallar
  `<head>`e, `extra_style` bloğuna basılır) · sütun genişliği hesabına
  güveniliyorsa `table-layout: fixed` şart · hücreye BLOK kutu koyan tablolarda
  `tr { break-inside: avoid }` ŞART: `documents/base.html` bunu `.doc-table`
  için TANIMLAMAZ (kardeş `sinav/reports/base.html` tanımlar) ve kural yoksa
  uzun tablo satırı sayfa sınırında bölünüp devam sayfasında satır başlığı
  (tarih/saat) OLMADAN basılır · `overflow: hidden` blok kutunun yanına
  float konmaz (içerik float'ın ALTINA kayar) — yan yana iki kutu gerekiyorsa
  iki hücreli tablo (`.fp-hbody`) · aynı görsel TEK nesne olarak gömülür:
  görsel SAYAN testte her fotoğraf farklı üretilir. Bütçe sabitleri
  `reports.py` (`PHOTO_PLAN_BOX_PX` — R1 fotoğraflı plan, `KROKI_BOX_LAYOUT_PX`,
  `_ANN_FIXED_PX`) — ÖLÇÜLEREK bulundu; garanti
  `test_reports.py::test_r1_salon_evraki_iki_yaprak` (bir derslikte 40 öğrenci
  sığar, fazlası kontrolsüz taşmaz). Uzunluğu veriye bağlı metin sabit bütçeye
  SAYILMAZ (29.10.2026 saha bulgusu): R4'ün salon dağılımı özeti şube 13 salona
  dağılınca dört satıra sardı — sardığı satırlar liste bütçesinden düşülür
  (`_spread_extra_px`); R7'nin ders listesi tam genişlikte kendi satırındadır.
  Bütçe testleri GERÇEK biçimli adlarla koşar ("11/A Dersliği", seviye ekli ders):
  kısa "D-201" adı özeti hiç sardırmadığı için taşmayı göstermiyordu.
- **PDF üretimi TEK kapıdan ve SIRAYLA (19.09.2026 çöküş tanısı):** WeasyPrint'e
  yalnız `shared.pdf.html_to_pdf` ile gidilir — süreç genelinde kilit + paylaşılan
  `FontConfiguration`. Pango/fontconfig C katmanı aynı süreçte EŞZAMANLI basımda
  yerel belleği bozuyor: paketli program "Tümünü indir"de `libpangoft2` erişim
  ihlaliyle kapandı (Pango NULL yazı tipi verdi), aynı DLL'lerle Windows tanısında
  paralel basım yığın bozulmasıyla (0xC0000374) düştü, sıralı basım düşmedi.
  Gömülü sunucu altı iş parçacıklıdır; kilit olmadan evrak/kitapçık/takvim PDF'i
  çakışır. Koruma testi `shared/tests/test_pdf.py` başka `write_pdf`e izin vermez.
  Aynı kapının ikinci girişi `html_to_pdf_fit`tir (sayfaya sığdırma: varyantları
  kilit altında sırayla dizer, sığan ilkini basar) — WeasyPrint'e üçüncü bir yol
  açılmaz.
  Yerel çöküş Python istisnası DEĞİLDİR, `uygulama.log`a düşmez — `logs/cokme.log`
  (`faulthandler`, `desktop.logging_setup.enable_crash_log`) o anın yığınını tutar.
  Tanı düzeneği (Windows): kurulu programın `_internal` DLL'leri + yerel Python312;
  önce `SetDllDirectoryW(_internal)` ŞART — yoksa PATH'teki GTK3-Runtime DLL'leri
  karışır ve süreç ilk basımda çöker (yanıltıcı "bilinmeyen modül" kaydı).
  UCRT64 DLL'lerinde (beta.5+) bu da yetmez: `_internal` PATH'in de BAŞINA konur
  (`pango_version()` 15900+ görülmeli).
- **fontconfig yolları ASCII olmalı (30.12.2026 saha çöküşü):** fontconfig UTF-8 yolu
  ANSI kod sayfasıyla açar; kurulum klasörü "Kelebek Sınav"daki "ı" yüzünden yazı tipi
  bulunamaz ve Pango ilk PDF'te süreci kapatır (0xC0000005, `libpangoft2`). Ayarı
  `rthook_ks.setup_fontconfig` yazar, gerekirse yazı tiplerini ASCII dizine kopyalar.
  Derleme yolu ASCII olduğundan hata sahaya kadar görünmedi: `build.ps1` artık
  `--pdf-duman`ı Türkçe harfli klasörde de koşar, bu adım kaldırılmaz.
- **Açık SQLite bağlantısı Windows'ta dosyayı kilitler (30.12.2026):** `close_all()`
  yalnız çağıran iş parçacığınınkini kapatır. Ana iş parçacığında (açılışta) DB'ye dokunan
  her yeni adım bağlantısını kapatmalıdır; yoksa program içinden geri yükleme çalışmaz.
- **Şifreli alan sorguları:** ad-temelli filtre/sıralama/teklik DB'de
  çalışmaz → selector katmanında Python ile (tasarım §5). Yeni ad sorgusu
  doğrudan ORM filtresiyle yazılmaz.
- **"Parola kurulu mu?" = dosya VAR ya da parmak izi DOLU (24.09.2026, tasarım §5):**
  `app_password.is_password_set` / `gate_state` tek kaynaktır; güvenlik
  dosyasının VARLIĞINA tek başına bakan yeni bir kod yazılmaz (masaüstü yedek
  katmanı dahil — `desktop.backup.database_key_fingerprint`). Parmak izi dolu +
  dosya yok/kullanılamaz = kayıp kilidi (423 `guvenlik_dosyasi_kayip`).
  "Kullanılabilir dosya" kuralı TEKTİR: `backup_crypto.is_usable_security_state`.
  Sonuçları: (1) kilit kapısı parolasız kipte her API isteğinde parmak izini
  DB'den sorar — API'ye giden yeni testler `django_db` ister (ya da
  `settings.DATABASES` değiştiren testlerde `_stored_fingerprint` yamalanır,
  `test_live_restore.py` emsali); (2) şifreli alan parola kuruluyken anahtarsız
  yazmaz (`crypto.KeyMissingError`) — kilitliyken koşan bir iş (açılış, yönetim
  komutu, veri göçü) şifreli alana yazamaz, tasarlanırken bu hesaba katılır;
  (3) güvenlik dosyasını değiştiren işlem `_state_lock` altında koşar, arşiv adı
  `archive_target()`'tan alınır (aynı saniyede ezilmez).
- **`table-layout: fixed` + sütun yüzdesi = content-box tuzağı:** hücre dolgusu
  yüzdenin DIŞINA eklenir ve tablo sayfayı taşırır (ölçüldü: R1 yoklama +91pt,
  R4 duyuru +57pt). Çözüm `box-sizing: border-box`'u O TABLOYA vermek; ama o
  zaman ad sütununun içi dolgu kadar daralır — `_NAME_CELL_CHROME_PX` yatay
  dolguyu da içermek ZORUNDA, yoksa adlar sarar ve sayfa bütçesi kırılır.
- **`.sec .hint` tek satırlıktır (06.11.2026):** ipucu koyu bant içindir, rengi koyu zemine
  seçildi; satıra sığmayan metin bandın altına, beyaz kâğıda düşer ve okunmaz (PDF metninde
  yine vardır, metin arayan test geçer). Uzun not bandın altında `.sec-note`tur. Koruma:
  `test_reports.test_bant_ipucu_tek_satira_sigar`,
  `test_yakinlik_onceligi.test_r8_acik_renkli_ipucu_yalniz_koyu_bant_icinde_basilir`.
- **Evrak imzaları TEK bileşendir (01.10.2026 tasarım denetimi):** iki evrak
  ailesi (resmî yazı: `documents/base.html` — takvim, mazeret belgeleri; sınav
  evrakı: `sinav/reports/base.html`) imza hücresini `print/_imza.html` ile, stili
  `print/_bilesenler.css` ile basar. Boş ad kuralı tektir: ad yoksa görev kalın,
  altında "Ad Soyad / İmza" ("…………………" basılmaz). "UYGUNDUR" yalnız o parçanın
  `baslik`ıdır; başlıklı ve başlıksız hücre aynı satırdaysa başlıksıza `ust=True`
  verilir (çizgiler hizalı kalır). Takvim ve mazeret takvimi `print/_imza_seridi.html`
  şeridini paylaşır (müdür hücresi son satırın İÇİNDEDİR — hiza bu yüzden tutar).
  R4'ün tek satırlık imzası sayfa bütçesi gereği bilinçli istisnadır. Harf aralığı
  1 pt ve üstü YASAK (PDF metni "U YGUNDUR" diye çıkar, aranmaz) — tek istisna
  "TASLAK" filigranı. Koruma: `test_reports.test_imza_tek_bilesenden`,
  `test_harf_araligi_pdf_metnini_bozmaz`. Resmî yazı ailesi altbilgide `print_stamp`
  (yerel "gg.aa.yyyy ss:dd") verilirse sol altta düzenleme anını basar.
- **Kroki kutu modeli:** `box-sizing: border-box` YALNIZ `.kroki` ve `.fplan`
  (fotoğraflı plan) alt ağaçlarına verilir. GLOBAL verilirse sütunlar daralır,
  metin sarar ve evrak ikinci sayfaya taşar (denendi — o gün R1 yoklama + R4
  duyuru, beş test kırmızı) — öteki tablolar content-box'a göre kalibre edildi.
- **OYSS soru kâğıdı kendi başlığını taşır, bant BASILMAZ (22.10.2026, tasarım §9):**
  `oyss_paper.detect` 1. sayfada "Ortak Yazılı Sınav" + AYNI satırda üç etiket (Adı ve
  Soyadı / Sınıfı/Şubesi / Öğrenci Numarası) arar. Konum kendi okuyucumuzdandır
  (pypdf'in AÇIK `ContentStream` API'si): `extract_text` ziyaretçisi Chrome'un "PDF olarak
  kaydet" (Skia) çıktısında boşlukla başlayan parçalara sıfırlanmış matris verir, layout
  kipi özyineleme sınırına çarpar — ikisi de gerçek kâğıtta denendi. Dizeler
  `ContentStream(..., "bytes")` ile HAM okunur: pypdf 2 baytlık CID dizesini UTF-16 sanar
  ve `get_original_bytes()` başına BOM ekler. Basım `booklet._oyss_marks`: 1. sayfada
  alanlara (DejaVu Sans; sığmazsa küçülür, kutu taşmaz), tek numaralı sayfaların (3, 5…)
  üstüne kimlik satırı; bant ve "Sayfa x / y" YOK (kâğıdın kendi numarası var). Taban
  çizgisi CSS'te `_OYSS_BASELINE_RATIO` ile kurulur; test etiketle 0,5 pt'ye kilitler.
  `paper_format` alanı yalnız GÖSTERİMDİR, üretim biçimi PDF'ten yeniden tanır. Tanıma
  hata yutar: tanınamayan kâğıt eskisi gibi bant alır (başlığı örter) ve arayüzde "tek
  puan kutusu" görünür — üreticisi değişmiş bir kâğıt gelirse önce `oyss_paper`a bakılır.
  Gerçek OYSS kâğıdı (gizli sınav sorusu) depoya GİRMEZ: test kâğıdı WeasyPrint'le
  çalışma anında taklit edilir (`test_oyss_kagidi.py`).
- **Öğrenci fotoğrafı KVKK verisidir (19.09.2026, tasarım §6 + §9):**
  `okul.StudentPhoto` — tek alan `EncryptedTextField` (base64 JPEG); parola
  açıkken şifreli, `encrypted_field_map` parola geçişine kendiliğinden katar,
  yedeğe girer. Kaynak e-Okul OOG01001R080 **Excel**'idir (`okul/eokul_foto.py`
  — BIFF8 içindeki OfficeArt görsel deposu + şekil çapası; okul no çapanın
  ALTINDAKİ hücreden). PDF yolu YAZILMADI (konumdan eşleştirme kırılgan).
  Görsel Pillow'la YENİDEN KODLANIR (EXIF/meta atılır, ≤240×320); e-Okul'un
  "fotoğraf yok" simgesi (birden çok şeklin paylaştığı görsel, DIB/metafile)
  yer tutucudur ve kayıtlı fotoğrafı SİLMEZ. Mükerrer yükleme: aynı sha256
  sessiz geçer, FARKLI fotoğrafta `on_conflict` (keep/replace) idarecinin
  seçimidir — sessizce ezilmez. Öğrenci aktif olmaktan çıkınca
  (`update_student`) ya da silinince (`delete_student`) fotoğraf KATI silinir;
  evrak ve uç (`photo_data_uris`) yalnız aktif öğrencinin fotoğrafını verir ve
  çözülemeyen değeri atlar (evrak fotoğrafsız basılır, çökmez). Paket
  sigortası: `--pdf-duman` JPEG'in PDF'e gerçekten gömüldüğünü sınar —
  WeasyPrint çözemediği görseli yalnız UYARIYLA atlar.
- **BEP verisi KVKK md. 6'ya işaret eder (20.09.2026, tasarım §9 + `docs/mevzuat-notlari/
  6698-kvkk.md` "Değerlendirme notları — BEP"):** `sinav.IepStudent` kalıcı listedir
  ve YALNIZ üyelik tutar; `sinav.IndividualQuestionDocument` oturumdaki bireysel soru
  dosyasıdır (satırın varlığı seçimdir). Öğrenci bağı FK DEĞİL `EncryptedCharField`'dır
  — okul no açık alan olduğundan düz FK "şu numaralı öğrenci BEP kapsamında" derdi.
  Bedeli: teklik, süzme ve öksüz temizliği `services_individual`'da Python'la;
  çözülemeyen bağ (kilitli kasa) ATLANIR, asla silinmez. Satırlar KATI silinir
  (soft-delete yok): öğrenci pasifleşince/silinince anında — okul sinav'ı import
  ETMEZ, temizlik `persons.register_student_forget_hook` kancasıyla
  (`SinavConfig.ready`) gelir — ayrıca okumada (`purge_stale`), arşiv
  anonimleştirmesinde, oturum silinince. EKLENMEYECEKLER: tanı/rapor/engel türü/
  açıklama ya da herhangi bir serbest metin alanı; salon evrakına, duyuruya,
  tutanağa, R8'e, kitapçık bandına öğrenciyi ayıran işaret; gözetmene/salona giden
  BEP ya da tedbir belgesi (kullanıcı kararı: basılı bilgi yalnız idare özeti, o da
  `REPORT_CODES`e ve "Tümünü indir"e GİRMEZ); okuyucu/yazıcı görevlisi ataması.
  **Kalıcı sınav tedbirleri (07.10.2026, kullanıcı kararları — tasarım §9 eki):**
  aynı satır gerekçe KATEGORİSİ (`RuleReason`: BEP/engel durumu/sağlık/diğer —
  "gerekçeyle herkes") ve tedbirleri taşır (tarihsel ad `IepStudent` korundu); BEP'e
  özgü işler (hatırlatma, bireysel soru dosyası) YALNIZ gerekçesi BEP olan satıra
  açılır (`iep_rows`), tedbirler bütün satırlardadır (`accommodation_rows`). YER
  tedbiri `_effective_rules`in en altında KAYITSIZ kural olarak doğar (oturum kuralı
  > kalıcı kural > tedbir; `PlacementRule` satırı YAZILMAZ — düz FK şifreli bağı
  açardı; kayıtsız kural `pk is None`). Ek süre ve okuyucu/yazıcı yerleşimi
  değiştirmez: YALNIZ idare özetine basılır, dağıtım uyarıları `distribution_params`a
  YAZILMAZ (R8'e girerdi), çakışma denetimleri (`overlapping_session_conflicts`,
  takvimde ardışık ders saati) ek süreyi hesaba katar ve yalnız SAYI söyler. Koruma:
  `test_sinav_tedbirleri.py::test_salon_evrakinda_ve_dogrulama_raporunda_tedbir_izi_yok`,
  `test_individual_questions.py::test_modelde_serbest_metin_alani_yok` (metin alanı
  ya şifreli bağdır ya seçenekli). Hata, günlük ve uç YOLU
  öğrenci kimliği taşımaz (Django 4xx yanıtını yoluyla günlüğe yazar): öğrenci
  pk'si gövdede gelir, yoldaki kimlik opak satır kimliğidir; ret metni yalnız SAYI
  söyler. Parola bu özellik için zorunlu DEĞİL (kullanıcı kararı) — kapalıyken
  arayüz uyarır. İdare özetinin dipnotu md. 6/3 bendi GÖSTERMEZ (19.12.2026
  kullanıcı kararı, konu kapandı — yeniden önerilmez). Aynı özetin dayanağındaki OKY
  md. 45/1-a sağlık/diğer gerekçeli tedbirin genel hükmüdür ve SABİT basılır: gerekçeye
  göre koşullu basım belgede hangi gerekçenin bulunduğunu ele verirdi.
  **Sınav muafiyeti (19.12.2026, kullanıcı kararları — tasarım §9 eki):**
  `sinav.ExamExemption` yalnız (şifreli öğrenci bağı, ders) tutar; karşıladığı durum
  ÖEHY md. 24/1-ç yabancı dil muafiyetidir ama kayıt GEREKÇESİZDİR — gerekçe, kategori,
  tarih, açıklama alanı EKLENMEZ. KALICIDIR: muaf öğrenci o dersin bütün oturumlarında
  (düzey, şube, mazeret satırı) katılımcı sayılmaz; süzgeç tek yerdedir
  (`participants.resolve_session` → `CourseResolution.exempt`). Çözüm SESSİZDİR:
  muafiyet uyarı, sayı ya da rozet üretmez (uyarı metni R8'e ve ekrana giderdi) —
  oturum ekranında tek iz, tedbirli öğrenci yokken de çıkan "İdare özeti" düğmesidir
  (`summary_available`; sayı ve kimlik taşımaz). Basılı bilgi YALNIZ idare özetinin
  "Muafiyet nedeniyle bu sınava girmeyen öğrenciler" bölümüdür; o bölüme dayanak ya da
  gerekçe sütunu eklenmez. Dağıtımdan sonra girilen muafiyet `placement_drift`e
  "öğrenci çıktı" diye düşer, bant neden söylemez. Koltuğu olan öğrenci idare özetinin
  muafiyet bölümüne GİRMEZ (belge "salona yerleştirilmemiş" der; sınavdan sonra girilen
  muafiyet geçmişi değiştirmez) ve yoklaması alınmış oturumda `placement_drift` None'dır
  (yeniden dağıtılamaz). Ekleme okul numarasıyladır (gövdede),
  ders öğrencinin sınıf düzeyinde okutuluyor olmalıdır; yanıt öğrenci pk'si taşımaz.
  Silme yolları BEP'inkidir (forget kancası, `purge_stale`, "Tüm kayıtları sil").
  HESABA KATILMAYAN: takvimin günlük sınav yükü ve salon yeterliliği muaf öğrenciyi
  düşmez. Koruma: `test_sinav_muafiyeti.py`.
- **Zümreler branştan ÜRETİLİR, branş katalog değildir (20.09.2026, tasarım §4):**
  `SubjectDepartment.branches` öğretmen sicilindeki serbest metindir (`Personnel
  .branch`); eşleşme yazıma değil ANAHTARA göredir (`okul.services.departments
  .branch_key` — "COĞRAFYA" = "Coğrafya", "Ahlâk" = "Ahlak"). Anahtar backend'de
  üretilir ve serileştiricide döner (`branch_key` / `branch_keys`) — arayüzde
  normalizasyon KOPYASI yazmayın, yalnız eşitlik sorun. Bir branş en çok bir
  zümrededir. Kendiliğinden üretim YALNIZ katalog boşken olur (öğretmen aktarımının
  commit VIEW'ı; `imports.py`ye dokunulmadı, önizleme üretmez): katalogda zümre
  varken sessizce eklemek idarecinin kaldırdığı zümreyi geri getirirdi — o durumda
  üretim Ayarlar → Zümreler'deki pencereden, seçilerek yapılır. Üretim adı branşla
  aynı zümreyi yeniden yaratmaz, branşı ona BAĞLAR (ad tekliği). Zümre adı imza
  bloğuna "<ad> Zümre Başkanı" basıldığı için tamamı büyük yazım başlık biçimine
  çevrilir — `shared.text.tr_title` ders adlarıyla TEK uygulamadır (okul, dersler'i
  import etmez).
- **Salon planında ÖN CEPHE bandı:** ızgaranın 0. satırı öğretmen masası/tahta/
  kapı içindir ve arayüzdeki "Sıra satırı" sayımına GİRMEZ (`planEdit
  .FRONT_BAND_ROWS`). `layout.DEFAULT_LAYOUT_PLAN` (6×4) ile `planEdit
  .emptyPlan()` BİREBİR aynı kalmalı — test ikisini karşılaştırır.
- **Varsayılan salon şablonu bilinçlidir** (`layout.default_section_plan`,
  02.09.2026): öğretmen masası **(0, 0) ön-sol**, **kapı YOK**, 4 sütun × 5 sıra
  ikili = 40 koltuk. "Numaralandırma öğretmen masasının önünden başlar" kuralı
  numaralandırma KODUNDA değil ŞABLONDA yaşar — `reference_cell` masayı bulur,
  S rotası oradan başlar; masa taşınırsa numaralar da taşınır. Kapı
  `_REFERENCE_PRIORITY`de yoktur (yalnız krokiye çizilir); varsayılana konursa
  resmî salon evrakına YANLIŞ bilgi basılır. Şablonun tek doğruluk kaynağı
  backend'dir: FE kendi kopyasını üretmez, `GET /exam-rooms/default-plan/`
  (`services.default_room_plan`) çağırır — hem "Yeni salon" hem editördeki
  "Varsayılan şablon" düğmesi. Şablon `desk_rows`/`cols` alır: 4×5 sabit
  değildir, editör açık salonun ızgarasını gönderir (okullar arası fark).
  Eski kurulumlar için toplu düzeltme `POST /exam-rooms/apply-default-plan/`
  (`apply_default_plan_to_rooms`): her salon KENDİ ölçüsünde şablona çekilir
  (kapasite korunur), bozuk/boş plan 5×4'e kurtarılır ve **yerleşimi yapılmış
  salon ATLANIR** — `SeatAssignment` koltuğu `(desk_row, desk_col, slot)` +
  `seat_no` ile saklar, numaralandırma yönü değişirse basılmış evrakla plan
  çelişir. Editörden tek tek değiştirmek yine serbesttir (bilinçli karar);
  atlama yalnız KÖRLEMESİNE toplu iş içindir.
- **Kullanıcıya gösterilen her katalog listesi TR sıralanır:** DB `order_by`
  SQLite'ta BINARY'dir (Ç/Ğ/İ/Ö/Ş/Ü, Z'den sonra). ViewSet'lerde `get_queryset`
  QuerySet döndürür (detay yolları için), sıralı liste `list()` override'ında
  `*_sorted()` selector'ıyla verilir.
- **Soft-delete ileri-FK'da SÜZMEZ:** `obj.fk` erişimi `_base_manager`
  üzerinden (ve `select_related` JOIN'iyle) çözülür — silinmiş kayıt geri
  gelir. Silme her yerde soft olduğundan `on_delete=PROTECT` de hiç
  tetiklenmez. Evrağa ad basan her yol `deleted_at`'i ELLE denetler
  (emsal `services_calendar._chair_name`).
- **Ders havuzu okulun YÜRÜRLÜKTEKİ çizelgesinden türetilir (03.09.2026,
  tasarım §7.2):** `data/ders-cizelgeleri/<program_key>.md` dosyaları TTK
  çizelgeleridir (meta bloğu: `okul_turu`, `hazirlik`, `bolum`, `yururluk`,
  `kademeli`…); `apps.dersler.catalog` okul türü + hazırlık + aktif ders yılı +
  `SchoolConfig.level_programs`'tan seviye→program planını çözer, satırları
  ada göre birleştirir (tür çatışmasında SEÇMELİ, sınavda YOK>UYGULAMA>YAZILI
  kazanır), `services.sync_catalog` kataloğa uygular. Tuzaklar: (1) senkron
  DAMGA ile tetiklenir (`catalog_stamp` = yapılandırma + yıl + dosya özetleri);
  eski "MEB kaydı varsa dosyayı okuma" erken dönüşü YOK, dosya değişikliği
  veri göçü GEREKTİRMEZ (0003 göçü tarihsel emsaldir, tekrarlanmaz). (2)
  Çizelge dışı kalan MEB dersi `is_active=False + catalog_excluded=True` olur ve
  yalnız BU bayraklı kayıt senkronla geri açılır; idarecinin pasifleştirdiği
  ders (bayraksız) asla geri açılmaz — `is_active` idari karardır. (3) Okul
  türünün HİÇ program dosyası yoksa senkron hiçbir kayda dokunmaz (veri yokluğu
  sessiz silmeye dönüşmez). (4) Ayar kaydı (`update_school_config`), kurulum
  tamamlama ve ders yılı aktivasyonu senkronu KENDİLERİ koşturur — testlerde
  `settings.CATALOG_DIR` tmp dizine çevrilmezse gerçek çizelgeler yüklenir.
  (5) Kademeli çizelgede (GSL/Spor 2025, MTAL nesilleri) kapsanmayan seviye en
  yeni programa DÜŞER ve plan uyarı taşır — sessiz düşme yok; uyarı ders havuzu
  panelinde görünür. (6) Aynı ders programlar arasında AYNI adla yazılır
  (kademeli/çok programlı birleşim ada göredir); "Seçmeli X" öneki resmî
  çizelge adıysa korunur. (7) Program ANAHTARI kaldırmak/yeniden adlandırmak
  (1)'in istisnasıdır ve veri göçü İSTER: anahtar `SchoolConfig.level_programs`
  içinde kayıtlıdır, `validate_level_programs` bilinmeyen anahtarı REDDEDER
  (Okul Bilgileri hiç kaydedilemez) ve çizelge matrisi bayat anahtara kutu
  çizmez. Emsal `okul/0007` (19.09.2026 — AİHL B grubu yedi programa bölündü;
  eski anahtar yenilerine AÇILIR, havuz aynı kalır). Aynı bölünme bir ilkeyi de
  yerleştirdi: programa göre değişen ZORUNLULUK kodla değil, varsayılan dışı
  program dosyasındaki SEÇMELİ satırla anlatılır ("Osmanlı Türkçesi | 10" —
  tür çatışmasında SEÇMELİ kazanır). İki alanı karıştırma: `exam_mode` çizelge
  verisidir, senkronda EZİLİR (`levels`/`course_type` sınıfı); `is_active` idari
  karardır ve KORUNUR.
- **Sentetik veri fixture'ı eklerken muafiyet ADIYLA yazılır:** hem
  `.gitignore` hem `depo_sizintisi.MUAF_YOLLAR` tek tek dosya adı tutar; joker
  (`veri/*.xls`) o klasöre bırakılan GERÇEK bir e-Okul ihracını da muaf tutar
  ve KVKK koruması tam orada delinir. Sağlamalı örnek bir kimlik numarası test
  KAYNAĞINA yazılmaz, çalışma anında üretilir (aksi hâlde kapı kendi testini
  yakalar — `test_depo_sizintisi.py` deseni).
- **Aynı çizelgenin YENİ KARARI yeni program dosyasıdır** (ders havuzu
  maddesinin eki — 19.09.2026, TTK 02.09.2026/102-103 Spor emsali): eski dosya
  yerinde düzenlenmez ve silinmez (`program_key` kararlı anahtardır; aktif ders
  yılı eski olan kurulum onunla çözülür), yeni dosya yeni `yururluk` ile eklenir
  ve program her (seviye, tür) için en yeni KAPSAYAN nesli kendisi seçer. İki
  sonucu: hiçbir neslin kapsamadığı seviyede yedek, yürürlüğü BAŞLAMIŞ en yeni
  nesildir (2026 çizelgesi 2025-2026'ya sızmaz); AÇIK atama (`level_programs`
  — varsayılan dışı Tematik Spor yalnız böyle seçilir) yeni nesle kendiliğinden
  GEÇMEZ, `catalog._superseded_by` UYARIR ve atamaya dokunmaz (idari karar).
  TTKB listesinde bağlantısı değişen çizelgede önce karar sayfasına bakın:
  yeniden dizgi sanılan şey yeni karar çıkabilir. 09.2026'dan beri TTKB PDF'leri
  DYS çıktısıdır (sayfa Form XObject'e sarılı): düz pypdf düzen kipi yalnız
  filigranı döker ve PDF "taranmış" SANILIR — `scripts/cizelge_pdf_metni.py`
  formu açar; usul `data/ders-cizelgeleri/README.md` "Aktarım tuzakları".
- **Django `{# #}` yorumu TEK satırlıktır:** çok satıra yayılınca metin olarak
  BASILIR (R8 doluluk tablosunda örnek PDF'e sızdı, 18.09.2026). Şablonda çok
  satırlı açıklama `{% comment %}` bloğuyla yazılır; koruma testi
  `test_reports.py::test_r8_yorum_sizintisi_yok`.
- **"Ortak" sözcüğü üç anlam taşımaz:** MEB'de "ortak sınav/ortak yazılı" okul
  geneli sınavdır. Kullanıcı metninde ders türü için "zorunlu", seviyeler arası
  tek kitapçık için "tüm seviyeler aynı kitapçık" kullanılır; "ortak" yalnız
  MEB anlamında geçer ("ortak öğrenci" de yazılmaz: "iki dersi birden alan
  öğrenci").
- **Kullanıcı metninin sözlüğü `docs/sozluk.md`'dir (bağlayıcı):** salon/derslik,
  öğretmen/personel, sınıf düzeyi, katılımcı kapsamı, "dağıtım numarası" (seed),
  "kural ihlali"; iç kodlar (K5, R10, F6…) ve iç kimlikler (`id=…`) kullanıcı
  metninde, hata mesajında ve evrakta GEÇMEZ. Sınıf düzeyi etiketi tek
  kaynaktan: `dersler.text.level_label` / FE `gradeLevelLabel` ("9. Sınıf").
- **Servis hatası merkezî çevrilir:** `ks_exception_handler` Django
  `ValidationError`'ını 400'e çevirir (DRF tanımaz → 500 olurdu) ve kaynağı
  servis hatası olan alan-sözlüğü retlerinde `message`'a GEREKÇEYİ yazar (arayüz
  snackbar'da `message` basar). Serializer alan hatalarında genel cümle kalır.
- **DRF tek alanlı UniqueConstraint'ten ALAN düzeyinde UniqueValidator türetir;**
  `Meta.validators = []` onu silmez. Teklik mesajı servisten gelecekse alan elle
  tanımlanır (`validators=[]`) — emsal `SubjectDepartmentSerializer`,
  `ExamTrackItemSerializer`.
- **Soft-delete `SET_NULL`'ı da tetiklemez:** silinen oturuma bağlı takvim
  girdisinde `session_id` ölü kimliği taşır. Canlılık tek yardımcıdan sorulur
  (`services_calendar.has_live_session`); liste/ızgara yalnız canlı kimliği döner.
- **`version_key` iki kopyadır** (`desktop/version.py`, `okul/services/updates.py`)
  ve AYNI kalmalıdır; ön-sürüm eki doğal sıralanır (`beta.10 > beta.9`).
- **Mevzuat atfı:** metin `docs/mevzuat/`, notlar `docs/mevzuat-notlari/`. Atfa ad ya da kısaltma yazılır
  (OKY, ÖDY, YUSY, ÖEHY, KVKK, 573 KHK; `md. 45, 48`, eğik çizgi değil). Ekrana ya da evraka giren her atfın
  hükümden BİREBİR alıntısı `scripts/mevzuat/mevzuat_proje.py::DAYANAKLAR`a yazılır (bent kayar, yerinde
  başka hüküm durur). Denetim: `python scripts/mevzuat/mevzuat_atif.py --hepsi --uyari`; kilit
  `packaging/tests/test_mevzuat_atiflari.py`. Çekirdek dört dosya evrakmotoru'nun kopyasıdır, burada
  değiştirilmez; HATA susturulmaz, metin düzeltilir. Mevzuat değişince kural sayıları da okunur.
- **Fotoğraftan özellik çıkarılmaz:** Öğrenci fotoğrafı biyometrik
  İŞLENMEDİĞİ için KVKK md. 5 kapsamındadır ve evrak dipnotlarındaki KVKK md. 5/2-ç
  dayanağı buna bağlıdır: programa yüz tanıma, otomatik fotoğraf eşleştirme ya
  da fotoğraftan özellik çıkarımı EKLENMEZ — eklenirse veri KVKK md. 6'ya girer ve
  KVKK md. 5/2 şartlarının hiçbiri yetmez (gerekçe `docs/mevzuat-notlari/6698-kvkk.md`
  "Değerlendirme notları").
- **SQLite:** `levels__contains` yok (Python süzme); yedek daima
  `Connection.backup()` (dosya kopyalama WAL'de yasak).
- **Kimlik sabitleri:** `KS_*` env, `ks_oturum`, `X-KS-Token`, `.ksbak`,
  yeni Inno AppId GUID — şablondan kalan `DD_`/`ddbak`/disiplin kalıntısı
  sıfır tolerans.

## 3. Değişmez sözleşmeler (motor)

- Çakışma grubu anahtarı `"<course_id>:<level>"` / ortak kitapçıkta
  `"<course_id>:*"` — soru dosyası, kitapçık ve R8 hep bu anahtarla eşleşir.
- Sert kısıt denetimi `(desk_row, desk_col)` KİMLİĞİNDEN (mesafeden değil).
- Aynı seed → aynı dağıtım; seed R8'de basılır. Sözleşmenin birimi motor sürümüdür
  (`engine.ENGINE_VERSION`, `distribution_params["engine_version"]`, R8'de "Dağıtım
  yöntemi sürümü"): aynı girdi + aynı numara başka yerleşim verecekse sürüm ARTIRILIR.
  Girdi yalnız öğrenci ve salon değildir: öğrencinin başka oturumdaki son yeri de
  (`_previous_seats_map`) girdidir, R8'de görünmez ve araya sınav girince aynı numara başka
  plan verir. Kullanıcı metni bu yüzden "aynı girdilerle" der, "birebir yeniden üretilir" demez.
  Geçmiş yerleşim kayıtlıdır, sürüm değişince etkilenmez; alanı olmayan kayıtta R8
  satırı basılmaz. Sözleşme girdi SIRASINDAN bağımsızdır: motor katılımcı, sabit yerleşim
  ve salon listesini kanonik sıraya dizer (`_input_key`, salon kimliği), servis de kural
  pinlerinden ve "Ayrı salonlar" bölüşümünden ÖNCE salonları kimlik sırasına alır. Ders
  satırı ya da salon seçim sırası plana sızmaz.
- **Harman her dağıtımda açıktır, kapısı yoktur** (06.11.2026 kullanıcı kararı, tasarım
  §2.4 eki): `_blend_section_order` şube içi sırayı, `_blend_room_order` salon payının grup
  içi sırasını numaradan türeyen karıştırmayla bozar; ana rng'ye dokunmazlar. Yani şube
  içinde okul no sırası KORUNMAZ. Ayrışma kapalıyken VE önceki koltuk yokken grup deseni,
  ceza, ihlal ve şube-salon sayımı harmansız hâliyle birebirdir (test kilitli). İkinci
  sınavdan itibaren önceki koltuk vardır: cezalı sıra öğrenciye bağlı olduğu için desen ve
  yakınlık skoru değişir, ihlal sayısı ölçümde değişmedi ama bunun güvencesi yoktur (sabit
  veride test edilir, kanıt değildir). Ayrışma açıkken takas sonucu değişebilir.
  Aynı grup içinde önceki koltuk takası iki yolda da vardır ve yalnız o terimi
  karşılaştırır. Harman düzenin numaraya bağlandığını gösterir, kopyanın azaldığını DEĞİL;
  ölçülen şey oturma geometrisidir. Şube salon payına tam oturuyorsa aynı salonda kalma
  %100 ve halka tekrarı %21-29 kalır.
- **Sayılı yol** (06.11.2026 kullanıcı kararı, tasarım §2.4 eki): sonsuz ceza ihlal
  SAYMAZ (iki taraf da ∞ iken karşılaştırma ikincile düşer) ve eski takas iki öğrencinin
  ortak terimini yanlış ölçer. İki farklı ayrışma anahtarı ya da üçlü sıra varken
  (`_uses_counted_path`) `_counted_fill` + `_counted_room` koşar: demet `(ayrışma, aynı
  sıra, yumuşak, odak)`, odak yalnız eşitlik bozar (kullanıcı kararı: kaçınılmaz çiftler
  masaya ÇEKİLMEZ — odağı yumuşaktan önceye almak halkayı %7-26 artırıyordu). Faz 0'da
  `_balance_separation` aynı gruptan farklı anahtarlı öğrenciyi salonlar arası takas eder,
  takas karışık sırayla durursa `_key_targets`in hedeflerine yürür (ikili ve üçlü salon
  birlikteyken ikili salon çift, üçlü salon 3'ün katı sayı ister; tek takas üç öğrencilik
  kaydırmaya varamaz). Eşit kaydırmalı hedefler (`_KEY_TARGET_LIMIT`) sırayla denenir:
  yürüyüş önce aynı grup takası arar, kalmadıysa İKİ AYRI GRUBUN öğrencisini takas eder ve
  grup kotası değişir (şube içi tek cinsiyette zorunludur; kız/erkek ihlali kabulle
  geçilemez, aynı sınavın yan yana gelmesi geçilir). En az karışık sıra, sonra en az aynı
  sıra çifti, sonra en az grup değişimi seçilir, karışık sıra düşmezse geri alınır. Sabit
  öğrencinin sırası anahtarına KİLİTLİDİR (`separation_locks`): yanındaki boş koltuk serbest
  tekli sıra sayılmaz; `_room_floor`, `_key_targets`, `separation_desk_gap` ve sihirbazın
  `session_separation_gap`i kilidi görür (kilit `desk_sizes`in alt kümesidir, sıra ölçüsü
  aynı histogramdır). Salon hedefin üstünde kalırsa `_rebuild` sıraları anahtara ayırıp yeniden kurar (sabit
  öğrenciler yerinde kalır, sıralarını kendi anahtarının tarafına çeker; kurulum ihlali
  düşürmezse geri alınır). `_room_floor` DURMA hedefidir, alt sınır değildir: kullanıcı
  metninde "kaçınılmaz" diye kullanılmaz; bölüşüm sayısı sıra ölçülerinin çarpımı olduğu
  için `_FLOOR_SPLIT_BUDGET`le SAYAÇLA sınırlıdır (duvar saati kullanılmaz: aynı numara aynı
  plan). Sayılı yolda ve karma salonda (`counted or any(size != 2)`) `_fit_quotas_to_desks`
  grup kotasını salonun sıra sayısına indirir; artımlı hesaptır, hamle başına yalnız iki
  salon yeniden hesaplanır. Anahtarsız ikili yol bu kodlardan geçmez (`test_altin_kayit`);
  yeni yolun kalitesini `test_sayili_yol.py` kilitler — altın kayıt ve eski testler bu
  yolu SINAMAZ (ters çevrilmiş kabul koşulu 681/681 geçmişti). Sabit öğrencinin SINAVI Faz
  0'a girmez: sıranın boş koltuğuna aynı sınav düşebilir, bu ihlal kabulle geçilir. Sınır izin
  vermiyorsa (`_key_targets` boş) hedef yürüyüşü koşmaz: tek cinsiyetli şubede karışık sıra
  eksik sıradan fazla kalabilir; plan onaylanmaz, sihirbaz zaten uyarır. Sıra başına
  uyarı neden iddia etmez (`DESK_CONFLICT_WARNING_TAIL`); eski kayıtlardaki metin
  `LEGACY_DESK_CONFLICT_WARNING_TAIL` ile R8'den ayıklanır.
- **Tekli oturtma ana plandır, uzaklık öneridir** (29.12.2026 kullanıcı kararı, tasarım §2.4
  eki; `ENGINE_VERSION` 3): Faz 3 (`_solo_room`, iki arama yolundan da sonra, kendi alt-rng'si)
  boş koltuğu olan salonda öğrencileri sıralara eşit yayar. Demet `(ayrışma, aynı sıra, katı
  komşu, sıra arkadaşı, yumuşak, odak)`: ihlal artmaz, katı komşu aynı sıradan SONRA gelir
  (birleşik sayım iki komşu ihlalini bir aynı sıra ihlaliyle takas ediyordu). İki sınavlı
  kalabalık salonda komşu aynı sınav çiftinin ARTMASI bilinen bedeldir, kusur değildir. Boş
  koltuğu olmayan salonun planı 2. sürümle aynıdır. `suggest_room` önce daha çok tek oturanı,
  yoksa belirgin uzaklık kazancını önerir (en yakın komşu çifti ARTMAZ, en az 2 çift ve %10).
  `services_suggestion` hiçbir şey SAKLAMAZ, istemciden koltuk ALMAZ: öneri yerleşimden
  yeniden hesaplanır, damga tutmazsa ret. Sabit satırlar, kapasite sınırının ötesi ve "tek
  başına" sıraları dokunulmazdır. Uygulanan satır MANUAL olur ve "Elle" satırı bulunan salona
  öneri YAPILMAZ (yoksa uzaklık önerisinin ardından hemen tersi önerilir). Evraka, R8'e,
  `distribution_params`a girmez; yanıt öğrenci kimliği taşımaz. Koruma: `test_tekli_oturma.py`.
- **Altın kayıt ne zaman yenilenir:** `test_altin_kayit.py` kırmızıysa önce davranış değişikliğinin
  bilinçli olup olmadığı sorulur. Aynı girdi + aynı numara başka yerleşim veriyorsa bu kullanıcı
  kararıdır: `ENGINE_VERSION` artırılır (yayımlanmamış sürüm genişliyorsa aynı kalır), kayıt
  `_altin_kayit_uret` ile yenilenir, gerekçe commit mesajına ve CHANGELOG'a yazılır ("aynı numara
  eski sürümden farklı plan verir"). Kaydı yeşile döndürmek için yenilemek yasaktır; kapılı biçim
  de yasaktır (sorunu testten gizler). Kayıt yalnız anahtarsız ikili yolu kilitler: sayılı yolun
  kilidi `test_sayili_yol.py`, seçimlik kipin kapalıyken değişmezliği aynı kayıttır.
- **Motor denetiminin açık sınırları** (`docs/tasarim/2026-11-motor-denetimi.md`, kusur sanılmasın,
  çözülmüş de sanılmasın): kopya ÖLÇÜLMEDİ, ölçülen oturma geometrisidir, kullanıcı metninde
  "kopya azalır" yazılmaz ve hiçbir katsayı bilimsel sonuç diye sunulmaz (yön sıralaması sınırlı
  kanıta, sayılar varsayıma dayanır); veri sentetiktir, gerçek okulda kız/erkek dağılımı
  bilinmiyor; paketli Windows'ta aynı numara aynı plan yalnız 120 öğrencilik uydurma veride sınandı, büyük kurulumda süre paketin Python'uyla ölçüldü; tek dağıtımın en iyi
  plana açığı (%9,27) düzeltmeden önce ölçüldü, daha güçlü arama gerekçesizdir (ceza ile yakınlık
  aynı yönde olmak zorunda değil); motorda süre bütçesi yok, sınır sayaçladır (ölçülen en kötü:
  3600 öğrenci tam dolu, kız/erkek açık, 11-23 sn; üst sınır bilinmiyor). Arka sıra, köşe, ön
  sıra cezası ve metreli model denendi ya da incelendi, EKLENMEZ.
- **Sınav çeşidi yalnız ekrandadır:** `services.room_exam_mix` (`seating` ucunun `exam_mix`i) salon
  başına sınav çeşidini ve önünde aynı sınav olan öğrenci oranını verir: pay aynı sütunda plandaki
  bir önceki sırada aynı sınav olan (plana konmamış boş satır atlanır, planda olup boş kalan sıra
  atlanmaz), payda ilk dolu satırın arkasındakiler. Yan etkisizdir; `room_occupancy` R8'e gittiği
  için ayrı işlevdir, evraka ve `distribution_params`a girmez: dağıtım ve R8 yolu hesabı hiç
  çağırmaz, koruma testi çağrıyı yakalar. Oran sınav sayısıyla tek düze inmez (ölçüm: 5 sınav tamda
  %0,1, 6 sınavda %12): sihirbaz "genellikle artar" der. %100 güvencesi yalnız tam dolu, eşit
  mevcutlu iki sınavda ve kız/erkek kapalıyken vardır; başka durum için aralık yazılmaz.
- **"Aynı sıraya oturtma" parite uyarısı:** `engine.separation_desk_gap` (ikili sırada
  Σceil(n/2) − sıra) sihirbazın salon adımında `butterfly-fit` ucundan gelir. Yalnız
  eksik SIRA sayısı söylenir; kız/erkek sayısı evraka, R8'e, `distribution_params`a
  girmez. Motor bunu çözemez ve ihlal kabulle geçilmez: karar idarenindir.
- Motor çıktısı bağımsız `validator.py`'den geçer. **Onay kapısı TEK hesaptır**
  (`services.approval_check`; 31.10.2026 kullanıcı kararı — eski kural "onay yalnız
  ihlal=0" OYS'den "sessiz onay olmasın" gerekçesiyle gelmişti): kelebek komşuluğu
  ihlali (aynı sıra; katı dağıtımda komşu sıra) düzey/ders mevcutları elverişsizken
  kaçınılmazdır — onay ancak AÇIK kabulle (`accept_violations`, arayüzde kutu) verilir,
  sayısı `ExamSession.approved_violation_count`a yazılır (R8 "idarenin kararıyla
  onaylanmıştır" basar, rozet görünür, `reopen` sıfırlar). Motorun sıra başına "bu dağıtımda
  önlenemedi" uyarısı (`engine.DESK_CONFLICT_WARNING_TAIL`) R8'e basılmaz: ihlalin kopyasıdır ve
  D bölümü "kural ihlali değildir" der. Kabulle de GEÇİLEMEYENLER:
  `SeatingReport.blocking_violations` (kayıt bütünlüğü: çifte koltuk, iki koltukta
  öğrenci, dağıtımdan sonra değişen plan + kız/erkek ayrışması — K3) ve yerleşimde
  koltuğu olmayan katılımcı (`placement_drift.added`; yoklaması alınmış oturumda
  sayılmaz — yeniden dağıtılamadığı için onayı kalıcı kilitlerdi). Sınıflandırmayı
  doğrulayıcı yapar (ihlalin türünü yalnız o bilir), kararı servis verir; yeni bir
  ihlal türü eklenirse hangi listeye gireceği bilinçle seçilir.
- SNAPSHOT deseni: SeatAssignment/yoklama/gözetmen kayıtlarındaki ad/no/şube
  kopyaları arşiv evrakının sabitliği içindir — kaldırılmaz.
- `ExamSessionCourse` tek-seviyeli; kitapçık sözlüğü grup anahtarıyla
  (OYS Tur 241 dersi). **`shared_booklet` dersin oturum içi niteliğidir,
  satırın değil** (18.09.2026): kardeş satırlar daima aynı değeri taşır — açık
  verilen değer `_sync_shared_booklet` ile kardeşlere YAYILIR, verilmeyen değer
  kardeşten miras alınır (eski "uyuşmazlıkta ret" kalktı; idareci ilk satırda
  yanlış işaretlediği bayrağı ikinci satıra zorla taşıyor, sonra soru dosyası
  yükleyemiyordu). Arayüz: ekleme formunda SORULMAZ; yalnız aynı ders ≥2
  seviyedeyken listenin altındaki ders-başı kutu vardır ve Sorular paneli grubu
  TEK satırda gösterir (`groupQuestionRows`). Kullanıcıya "ortak kitapçık"
  DENMEZ — MEB'de "ortak sınav" okul geneli sınavdır; ek metni tek yerde
  (`SHARED_BOOKLET_SUFFIX`).
- **Durum makinesinde geri yol** (18.09.2026): DAĞITILDI → TASLAK
  `revert_session_to_draft` (`POST /exam-sessions/{id}/revert-to-draft/`,
  FE "Taslağa al"). Yerleşim + gözetmen görevlendirmesi soft-delete,
  `distribution_params` sıfırlanır; ders/salon satırları, kural, muafiyet, soru
  dosyası ve kitapçık koşuları KORUNUR. Onaylı oturum önce `reopen`.
- **Yoklaması alınmış oturumun yerleşimi DEĞİŞMEZ:** yoklama sınavdan sonra
  alınır; o andan itibaren yerleşim sınavın yapıldığı düzenin kaydıdır.
  `_ensure_no_attendance` yeniden dağıtımı ve taslağa almayı REDDEDER (kayıtlar
  sessizce silinmez — idareci isterse önce Yoklama sekmesinden kaldırır).
- **Mazeret sınavı yoklama kaydından TÜRER** (19.09.2026, `services_makeup`,
  ekran `/mazeret`): oturum `ExamSession.is_makeup`, satırı
  `ParticipantType.MAKEUP` ("Mazeretli öğrenciler"), bağ
  `ExamAttendanceRecord.makeup_course`. Katılımcı listesi SAKLANMAZ —
  `participants._resolve_makeup` bağlı kayıtlardan YALNIZ hâlâ "Mazeretli" + aktif
  olanı verir; sonradan değişen sayıyla uyarılır ve `placement_drift`e düşer.
  MAKEUP satırı elle eklenmez/değiştirilmez (`MAKEUP_ROW_MANUAL_MESSAGE` — plan
  kopyalama da atlar; yalnız süre ve "aynı kitapçık" açık) ve takvimde üçüncü tip
  DEĞİLDİR (`CALENDAR_PARTICIPANT_CHOICES`). Mazeret oturumundaki kayda ikinci
  mazeret sınavı AÇILMAZ (OKY md. 48/1 "bir defaya mahsus"), kayıtlar tek dönemden
  gelir ve mazeret oturumunun dönemi değişmez, aynı öğrenci bir oturumda iki
  mazerete alınamaz; onaylanmış mazeret sınavından çıkarma reddedilir. Bağın
  canlılığı `live_makeup_course` ile ELLE sorulur (soft-delete SET_NULL'ı
  tetiklemez; silinen mazeret oturumunun kaydı kendiliğinden serbest kalır).
  5 iş günü süresi UYARIDIR (kullanıcı kararı; hafta sonu düşülür, tatil verisi
  yok). Rapor ucu biçimi `?kind=pdf|xlsx` alır — `?format=` DRF içerik
  müzakeresine ayrılmıştır, "pdf" verilince uç 404 döner.
- **Mazeret TAKVİMİ öğrenci öğrenci hesaplar, olağan takvimle KARIŞMAZ** (20.09.2026,
  `makeup_schedule` saf modül + `services_makeup_plan`, ekran `/mazeret?tab=takvim`):
  kapsam sınıf düzeyi/şube değil, takvime AÇIKÇA bağlanmış yoklama kayıtlarıdır
  (`ExamAttendanceRecord.makeup_plan_item` → `MakeupPlanItem` = ders + düzey). Bağ
  anlık türetilmez: sonradan "Mazeretli" olan kayıt kendiliğinden bir saate düşseydi
  çakışma güvencesi sessizce delinirdi — taslakta "Kayıtları güncelle" ile eklenir.
  SERT: aynı öğrenci aynı saatte iki sınavda olamaz (elle taşımada ret, onayı engeller)
  ve otomatik yerleştirmede öğrenci başına günlük sınır (1-3; YUSY md. 5/1-s gereği
  4 yok). SIRA kullanıcı kararıdır: `strict_order` açıkken bir sınav, asıl takvimde
  kendinden önceki hiçbir sınavdan önceye konmaz; asıl takvimde AYNI saatteki sınavlar
  küme sayılır, birbirini itmez. Kapalıyken yalnız her öğrencinin kendi sırası korunur.
  Sıra anahtarı kalemin EN ERKEN asıl oturumunun tarih+saatidir. Sabit (`is_pinned`) ve
  oturumu üretilmiş kalem yerinde kalır, yalnız doluluk sayılır, sıra kuralının dışındadır.
  Ülke/il/ilçe geneli sınav (`external`) OTOMATİK YERLEŞMEZ — tarihini il/ilçe MEM ilan
  eder (YUSY md. 5/1-aa, bb), idareci elle sabitler. Sığmayan kalemin gerekçesi
  kalemde SAKLANIR (`note`; sonradan hesaplanan gerekçe o anki dolulukla çelişirdi),
  "en az gün" ise her istekte aynı girdiyle yeniden hesaplanır. Tarih sınırları (dönem
  dışı, hafta sonu, olağan sınav haftasıyla çakışma, üst makam günü) UYARIDIR. Takvime
  alınmış kayıt elle mazeret sınavına alınamaz (`create_makeup_session(from_plan=…)`);
  onaylı takvimin her saati TEK mazeret oturumu olur (`create_sessions`, idempotent) ve
  oturumu üretilmiş takvim yeniden açılamaz. İlan PDF'i ADSIZDIR (öğrenci adı/numarası
  yok); öğrenci listeli nüsha ayrı belgedir ve adlar gizlenebilir.
- **Karma seviyeli oturumda evrak ders adı:** `_seat_course_names` aynı ders
  ≥2 seviyedeyse adı seviyeyle basar ("Coğrafya — 9. Sınıf"; R1/R5/R7 ve kitapçık
  bandı); şube duyurusunda (R4) `SeatRow.course_plain` ile SEVİYESİZ basılır
  (şube tek seviyededir).
- **Karışık salonda DERS KODU:** oturma planı kartının rozeti ve planda yeri
  olmayanlar listesinin "Ders" sütunu TEK HARF taşır (A, B, C — ders
  etiketinin doğal sırası); açıklaması planın üstünde, künyede kod özeti,
  sayım tablosunda kod + tam ad + süre.
  Gerekçe ölçümdür: gerçek ders etiketi ("Türk Dili ve Edebiyatı — 10. Sınıf")
  dar sütunda sarıp 40 öğrencili evrakı üçüncü sayfaya taşırıyordu. Sayfa
  bütçesi testleri bu yüzden GERÇEK uzunlukta adlarla koşar (`_GERCEK_DERSLER`);
  "Ders 0" gibi kısa fixture'a dönmeyin. R4'te ad/ders sütun payı en uzun
  metinlere göre bölüşülür (`_announcement_columns`).
- **Evrakta sınav süresi:** `ReportHeader.duration_label` üst bantta
  ("40 dk" / "derse göre 40-60 dk"), ders bazlı süre R1 sayım tablosunda;
  ders süresi oturum süresini ezer (`_group_durations`).
- **Soru dosyası satırı iz, dosyası geçicidir:** değiştirilen/kaldırılan soru
  PDF'i DİSKTEN de silinir (`_retire_question_documents`, commit sonrası);
  satır (sayfa sayısı, sha256) kalır. Silme ucu yükleme ile aynı durum
  kapısından geçer (onaylı/arşivde ret). Yedek medya dosyalarını KAPSAMAZ;
  dosyası olmayan kayıtta indirme `media_missing` 404 döner.
- **Ders birleştirme grup anahtarını yeniden yazar:** `consolidate_duplicate_course`
  sınav dersi, takvim girdisi ve seçmeli kapsamı taşır; yerleşim snapshot'larındaki
  `conflict_group` aynı işlemde güncellenir. İki ders aynı dağıtılmış oturumdaysa
  REDDEDER. **Derse bağlı HER kayıt taşınır (23.12.2026):** seçmeli öğrenci listesi,
  bekleyen seçimin önerisi, sınav muafiyeti, mazeret takvimi kalemi, OYSS ders eşleşmesi —
  taşınmayan liste "listesiz şube" okunur ve şubenin TAMAMI sınava girerdi. `Course`a
  bakan yeni bir alan (FK ya da JSON içinde pk) eklenirse `_move_course_references`e de
  eklenir. Aynı şubede bir ders listeli, öbürü listesizse ve listeli seçmeli zorunlu derse
  birleştiriliyorsa RET (doğru öğrenci kümesi bilinemez). Koruma: `test_consolidate.py`.
- **İhlal/uyarı metni idareci diliyle, denetim kimlikle:** `validator.PlacedStudent`
  ve `engine.RoomSeats` isteğe bağlı ETİKET alanları taşır (salon adı, sıra konumu,
  ders etiketi, okul no). Etiketler denetime ve yerleşime GİRMEZ; etiketsiz kurulumda
  metin ham kimlik ve koordinata düşer (motor testleri değişmeden yeşil — `focus`
  ile aynı genişletme deseni). Konum tek yerden: `layout.desk_position_label` ("3. sıra,
  1. sütun"; ön cephe bandı sayılmaz, FE `planEdit.seatPositionLabel` ile AYNI).
  Yeni bir uyarıya `room_id`, `id=`, `(2,1)` ya da iç kural kodu (`AYRI_SALON`)
  yazmayın; KVKK gereği öğrenci ADI da yazılmaz, okul numarası yazılır. Tek istisna
  kız/erkek ayrışması ihlalidir: o satır okul numarası da taşımaz (§3 ayrışma
  maddesi) — numara kişiyi, kural cinsiyet farkını söylerdi.
- **Kitapçık üretimi yerleşimin kopyasıdır:** ZIP salon/koltuk/ad taşır. Yerleşim
  sonradan değişirse (yeniden dağıtım, taslağa alma, koltuk takası) üretim
  `is_stale` olur (`selectors.booklet_run_is_stale` — canlı yerleşimin son
  `updated_at`'i üretimden yeniyse). Dosya silinmez; arayüz satırı uyarıyla
  işaretler. Yerleşime dokunan yeni bir işlem `updated_at`'i İLERLETMELİDİR
  (`QuerySet.update()` ilerletmez).
- **Bireysel soru dosyası çakışma grubunu DEĞİŞTİRMEZ** (20.09.2026): öğrenci aynı
  `conflict_group`ta kalır — yerleşim, "aynı seed → aynı dağıtım", salon evrakı, ders
  kodu ve sayım bireysel dosyadan habersizdir. Dosya yalnız `booklet
  .build_room_package`in doküman sözlüğünde kendi anahtarıyla yaşar
  (`"<grup anahtarı>#<satır pk>"` — `services_individual.document_key`); bant ders
  adı grubunkiyle AYNI yardımcıdan gelir (`services._band_course_name`) ve
  `CourseDoc.backup=False` isimsiz yedek döngüsünü kapatır (salona tek öğrenciye
  özgü sınavın adsız kopyası düşmesin). Seçili ama dosyası yüklenmemiş öğrenci
  kitapçık üretimini REDDETTİRİR (sessizce dersin dosyasına düşmek bu özelliğin
  önlediği hatadır); kitapçığı bireysel dosyadan basılacak öğrenci grubunun ders
  dosyasını gerektirmez. Satırlar katı silindiği için bayatlık damgası oturumdadır
  (`ExamSession.individual_changed_at`): bireysel dosyaya dokunan her yeni işlem
  `services_individual._touch` çağırmalıdır.
- **Uygulama içi güncelleme yalnız Windows'tadır:** `updates.installer_supported`;
  Linux'ta `can_download` false + `platform: "linux"` döner, arayüz paketle
  güncellemeye yönlendirir. Testler Linux kabında koştuğu için güncelleme
  testlerinde platform fixture'la Windows'a çevrilir.
- Takvim ızgarası hücre anahtarı `"<iso_tarih>|<period_no>|<level>"` — FE ve
  PDF ORTAK tüketir; hücre sözlüğüne alan eklenir, anahtar biçimi değişmez.
- Takvim imza bloğu sözleşmesi `{"chairs": [{"name", "role"}],
  "school_chair_name"}` (`_calendar_signatures` çıktısı). Kaynak takvime seçilen
  zümrelerdir (`okul.SubjectDepartment`); seçim yoksa okul zümre başkanları
  KURULUNDAKİ ("Kurulda" işaretli) zümrelerin tamamı basılır, katalog boşsa zümre
  imzası hiç basılmaz (01.10.2026 kullanıcı kararı — `department_chairs`; eski
  "derslerden boş çizgi" B7 dalı gerçekte olmayan unvanlar basıyor ve takvimi tek
  A4'e sığdırmıyordu). Mazeret sınav takvimi aynı listeyi kullanır. Şablon iki
  anahtarı görmeye devam eder; servis şeride `sign_rows` olarak dizer.
  `school_chair_name` slotunun ETİKETİ "Düzenleyen — Müdür Yardımcısı"dır
  (18.09.2026; eski "Okul Zümre Başkanı" mevzuatta yoktu ve hiç dolmuyordu).
  Antet resmî yazışma usulündedir: kurum satırı `tr_upper`, birim satırı
  "<Okul Adı> Müdürlüğü" (`letterhead_unit`).
- **Takvim PDF'i tek A4'e SIĞDIRILIR, yönü sabit değildir** (01.10.2026, tasarım
  §9): `CalendarPdfFit` üç sıklık × iki yön varyantı tanımlar, `render_calendar_pdf`
  bunları sırayla GERÇEKTEN dizer ve tek sayfaya sığan ilkini basar (hiçbiri
  sığmazsa en az sayfalıyı). Çoklu dizim israf değildir — sığmayı tahmin etmek
  imza şeridi, sarılan ders adı ve açıklama uzunluğu yüzünden tutmaz. Ölçü
  değiştiren (punto, boşluk, sütun) her düzenleme sentetik okulda yeniden
  ölçülür; güvence `test_tipik_okulun_takvimi_tek_a4_sayfaya_sigar`. Gün
  `<tbody>`'si sayfa sınırında bölünmez (tarih/gün hücresi rowspan'dır — bölünen
  gün devam sayfasında TARİHSİZ basılırdı). Şablonda `tr` ve `tbody` için
  `break-inside: avoid` ŞART; test şablonu tarar.
- **Ceza demeti:** `engine._pair_penalty` leksikografik `(birincil, ikincil)`
  döner. Birincil sert/yumuşak yakınlık cezasıdır (sert kısıt kaynağı; yakınlık önceliği
  açıkken ağırlığı daralır — aşağıdaki madde);
  ikincil YALNIZ eşitlik bozar (kaçınılmaz komşu çiftin öğretmen masasına
  uzaklığı). Birincili sonlu bir hamleyi ikincil değiştirmez; ama iki taraf da ∞ iken
  eşitlik ikincile düşer ve ∞ ihlal saymadığı için eski yolda ihlal sayısı artabilir.
  İhlalin sayıldığı yol `_RoomState`tir (aşağıda "Sayılı yol").
- **Kümeler seçim aracıdır:** şube/derslik kümesi kimliği HİÇBİR oturum
  kaydına yazılmaz; sihirbaz kümeyi somut pk listesine açar.
- **Takvim girdisi katılımcı kapsamı LEVEL/SECTIONS'tır** (kümeler kuralının
  takvim ayağı): `ExamCalendarEntry.participant_type` + `section_ids` —
  ÜÇÜNCÜ TİP YOK, şube kümesi kimliği girdiye YAZILMAZ (arayüz kümeyi somut
  şube pk listesine açar). `level` zorunlu ve teklik anahtarının parçası
  olduğundan yön oturum tarafının TERSİDİR: seviye verilir, şubeler ona karşı
  denetlenir (hepsi o seviyeye ait ve canlı olmalı). Slottan oturum üretilirken
  kapsam olduğu gibi `ExamSessionCourse`'a taşınır — "LEVEL" sabiti yazılmaz.
  Kapsamdaki şube SONRADAN silinebilir (JSON liste, FK koruması yok; onaylı
  takvimde girdi de düzenlenemez): `create_session_from_slot` kayıp şubeyi
  ATLAR, kapsamı tümüyle silinmiş girdiyi oturuma almaz/BAĞLAMAZ ve slotun
  kalanını üretir — kilitlemek OYS Tur 644'ün kapattığı hata sınıfını geri
  getirirdi. Sessiz düşmenin panzehiri `calendar_validation` uyarısıdır.
- **Havuz otomatik doldurması:** `fill_calendar_pool` ORTAK + YAZILI dersleri
  ve **şube kapsamı GİRİLMİŞ** yazılı seçmelileri çeker (03.09.2026); dönüş
  sözlüğünün şekli (`created/existed/skipped/total_pairs`) değişmez. Kapsamsız
  seçmeli `skipped`'a nedeniyle yazılır (sessiz düşme yok) ve seçim
  diyaloğundan elle eklenir; uygulama sınavı (`PRACTICE`) ve sınavsız (`NONE`)
  dersler hiç girmez. Tohum tur 1-2'de takvim yaratılırken kendiliğinden koşar,
  tur 3'te koşmaz; tohum hatası takvim yaratılmasını düşürmez.
- **Seçmeli ders kapsamının KAYNAĞI ders havuzudur** (`dersler
  .CourseSectionOffering`, 03.09.2026): "bu seçmeliyi hangi şubeler alıyor"
  bir kez Ders Havuzu ekranında girilir, dört takvim de onu kullanır. Anahtar
  `(ders, ders yılı, seviye)` — `Course` üzerinde ALAN OLAMAZ: katalog yıldan
  bağımsızdır ve `sync_catalog` alanlarını ezer, şube ise yıla bağlıdır (yıl
  geçince pk'ler ölü referansa dönerdi). Kapsam YALNIZ `ELECTIVE` derste
  yazılabilir. `set_course_sections` TAM DEĞİŞTİRMEDİR (gönderilmeyen seviye
  silinir); okuma (`course_section_map`) silinmiş şubeyi süzer. Yıl geçişinde
  kopyalama YOKTUR — her yıl yeniden girilir (bilinçli karar).
- **Seçmeli ders öğrenci listesi ŞUBE BAZINDADIR** (`dersler.CourseEnrollment`,
  19.09.2026, tasarım §7.3 — TB7/TB10'u kapattı): (ders, yıl, şube) satırı varsa
  o şubeden YALNIZ listedekiler dersi alır, yoksa şubenin TAMAMI — veri girmeyen
  okulda hiçbir şey değişmez. Uygulandığı üç yer: SECTIONS katılımcı çözümü
  (`_resolve_sections`; LEVEL satırı listeyi UYGULAMAZ, varlığını uyarır),
  takvim slot kesişimi (`_scope_overlaps` + `EnrollmentIndex`) ve
  `course_level_student_ids` — sonuncusu dersin o seviyedeki BÜTÜN kapsam
  şubeleri listeliyse küme döner, tek şube listesizse boş (günlük limit
  düşüşü). Satırlar KATI silinir (tam değiştirme, tarih tutulmaz;
  `all_objects...hard_delete()`); `set_course_sections` kapsamdan çıkan şubenin
  listesini düşürür; yıl geçişinde kopyalanmaz. Kaynak e-Okul OOK10002R010
  **PDF**'idir (TB1'in tek istisnası — Excel ihracında ders adı yok;
  `enrollment_import.py` satırdan yalnız okul no + sınıf/şube okur, ad
  AYRIŞTIRILMAZ) ya da şube penceresindeki seçici. Aktarım yalnız raporun
  KAPSADIĞI şubelerde (raporda satırı geçen) yeniler: rapor tek düzey/şube için
  alınmış olabilir, kapsam dışı şubenin listesi ve kapsamı SİLİNMEZ; raporda
  olmayan derse hiç dokunulmaz. Aktarım havuzu da toparlar (kullanıcı kararı):
  havuzda HİÇ adayı olmayan başlık önizlemede `addable` gelir, idarecinin
  işaretlediği `add_titles` seçmeli (MANUAL) açılır — zorunlu adla çakışan başlık
  açılmaz; kapsanan şubeler `ElectiveReportSection`e yazılır ve öğrencili bütün
  şubeleri kapsanan düzeyde kapsamı olmayan seçmeli "bu yıl açılmadı" sayılır
  (`selectors.elective_offer_status`) — PASİFLEŞTİRİLMEZ (`is_active` idari
  karar), Ders Havuzu'nda gizlenir, `fill_calendar_pool` onları `skipped`'a tek
  özet satırla yazar; şube girilince kendiliğinden açılır. Liste dağıtımdan SONRA
  değişirse yerleşim DEĞİŞMEZ: `participants.placement_drift` snapshot'ı güncel
  çözümle karşılaştırır, oturum sayfası "yeniden dağıtın" bandı gösterir.
- **Şube değişikliği eski listeyi SİLER, bölünmüş derste SEÇİM BEKLETİR**
  (07.10.2026, tasarım §7.3 eki): öğrenci aktarımı, elle düzenleme ve yeni kayıt
  şubesi değişen/yeni gelen/yeniden aktifleşen öğrenciyi
  `persons.notify_student_section_changes` köprüsüyle bildirir (aktarımda şube
  kataloğu tohumlandıktan SONRA). Eski şube satırları KATI silinir; yeni şubede
  liste varsa `dersler.PendingElectiveChoice` yazılır. Bekleyen öğrenci listeli
  şubede katılımcı SAYILMAZ ve o dersi içeren oturum DAĞITILAMAZ (kullanıcı kararı:
  uyarı değil engel — `SessionResolution.has_pending_choices`); listesiz ders ve
  LEVEL satırı etkilenmez. Şubesi değişmeyen öğrenci asla bekletilmez. Kapanış:
  "Seçimleri yap" (`resolve_elective_choice` — boşalan liste dersi şube kapsamından
  düşürür, yoksa ders bütün şubeye geçerdi), e-Okul raporunda GEÇMEK (geçmeyen
  bekleyen kapanmaz), ayrılma/silme (`forget_student_enrollments` forget kancası).
  Şube değiştiren yeni bir yol yazılırsa köprüyü çağırmalıdır — `QuerySet.update`
  ile şube değiştirmek bekleyeni yazmaz (okumadaki süzgeç yalnız emniyettir).
- **Takvim girdisi kapsamın KOPYASINI tutar** (snapshot): katalog sonradan
  değişince onaylanmış takvimin kapsamı geriye dönük kaymaz — küme kuralının
  aynı gerekçesi. `add_calendar_entries_bulk` kapsam GÖNDERİLMEMİŞSE katalogdan
  ön-dolar, gönderilmişse gönderilen kazanır (tek sınava mahsus istisna).
  Fark `scope_differs_from_catalog` ile rozetlenir (`entries` ucunda küme
  context'ten gelir — satır başına sorgu yok).
- **Kız/erkek ayrışması: motor cinsiyet BİLMEZ** (20.09.2026, tasarım §5 +
  `docs/mevzuat-notlari/6698-kvkk.md` "Değerlendirme notları — cinsiyet"): kip
  `okul.SeparationMode` (Kapalı / Aynı sıraya oturtma / Ayrı salonlar), okul
  varsayılanı `SchoolConfig.default_separation_mode`, oturum alanı
  `ExamSession.separation_mode`. Motor ve doğrulayıcı yalnız VARSAYILANLI
  `separation_key` görür ("K"/"E"/boş=joker); anahtarı SERVİS üretir
  (`_with_separation_keys`). İhlal satırı kuralın adı + konumdur ("Ayrı oturma
  kuralı ihlali: <salon>, <sıra konumu>."; ayrı salonda "<salon>, salon mevcudu N" —
  sayı jokerler DÂHİL salon mevcududur): okul no ve cinsiyet sözcüğü YOKTUR
  (06.11.2026) — aynı metin ekrana ve R8'e gider, kişiyle cinsiyeti eşlerdi. KALAN
  RİSK: sıra kipinde satır, aynı paketteki oturma planıyla okunursa o sıradaki iki
  adın farklı cinsiyette olduğunu (hangisinin ne olduğunu değil) ele verir; konum
  idareci için gereklidir, ihlal onayı engellediği için satır yalnız onaysız R8'dedir.
  "Eşleme tamamen kalktı" DENMEZ. "kız"/"erkek" sözcüğü yalnız "Ayrı salonlar"
  kapasite reddinde (ekranda, kalıcı değil, SAYI) geçer.
  Cinsiyet kaynağı e-Okul sınıf listesidir (`Student.gender`,
  `EncryptedCharField`) ve HİÇBİR evraka, kitapçığa, dışa aktarıma, listeye ya
  da rozete BASILMAZ — liste API yanıtı da alanı taşımaz (`StudentListSerializer`;
  kart detay ucundan okur, okuyamazsa kayıtta alan gönderilmez). R8'e kuraldan adı
  ve varsa ihlal satırı girer; cinsiyeti bilinmeyen öğrenci uyarısı R8'de ayıklanır,
  SAYISI `distribution_params["separation_unknown"]` ile Yerleşim sekmesinde görünür.
  Koruma testleri `test_ayrisma.py::test_evrakta_cinsiyet_izi_yok` (temiz oturum),
  `test_ihlalli_onaysiz_oturumun_r8inde_cinsiyet_ve_okul_no_yok`,
  `test_ihlalli_oturumun_yerlesim_ekraninda_cinsiyet_izi_yok`,
  `test_ham_ayrisma_anahtari_hicbir_metne_dusmez` (sözcük değil anahtar arar: iz harfi
  verir) ve `test_persons.py::test_api_ogrenci_listesi_cinsiyet_tasimaz`. Kural SERTTİR (sağlanamazsa
  onay engellenir — 31.10.2026'dan beri kelebek ihlali kabulle onaylanabilir, bu
  ihlal kabulle de GEÇİLEMEZ: `blocking_violations`), cinsiyeti bilinmeyen öğrenci JOKER'dir (dağıtım durmaz,
  uyarı SAYI söyler), pin çakışması İHLAL sayılır (doğrulayıcı pin bilmez) ve
  klasik düzende kural HİÇ UYGULANMAZ (`effective_separation_mode`). "Ayrı
  salonlar" bölüşümü servis katmanındadır (`_distribute_separate_rooms`, alt
  seed = `seed + bölüm sırası`) — motor tek salon bilir. Aynı motor sürümünde
  kural KAPALIYKEN çıktı `test_altin_kayit.py` ile bit bit kilitlidir; o kaydı yenilemek
  AYRI bir karardır (2. sürümde harman için yenilendi, 06.11.2026 kullanıcı kararı).
- **Yakınlık önceliği seçimliktir, varsayılan kapalıdır** (06.11.2026 kullanıcı kararı;
  kip `okul.ProximityMode`, okul varsayılanı `SchoolConfig.default_proximity_mode`, oturum
  alanı `ExamSession.proximity_mode`; düzeni şube dağılımınınkidir: yalnız taslakta değişir,
  dağıtım anındaki ETKİN değer `distribution_params["proximity_mode"]`a yazılır, R8'e ADI
  basılır, anahtarı olmayan eski dağıtım varsayılan okunur). "En yakın komşular öncelikli"
  `_pair_penalty`nin birincilinde birinci halka ağırlığını yalnız `_closest_neighbour` çiftine
  verir (tam ön-arka, iç çapraz, koridor karşısı; koridor eşiği 0,5 sütun: ikili ve üçlü sıra
  alır, bir yanı tek kişilik çift almaz). Kusur sanılmayacak üç karar: (1) kip iki arama yoluna
  da PARAMETREYLE geçer (`narrow`, `_RoomState`), modül düzeyinde durum TUTULMAZ — gömülü sunucu
  altı iş parçacıklıdır; (2) doğrulayıcı KİPTEN BAĞIMSIZDIR, R8 her kipte bütün komşu sıraları
  sayar; açıkken o sayının artması beklenir, R8 bunu bandın altındaki notla söyler (`.sec-note`;
  `.sec .hint` tek satırlıktır ve koyu zemin içindir); (3) kip `ENGINE_VERSION` ARTIRMAZ:
  kapalıyken plan bit bit aynıdır, kip dağıtımın girdisidir. Etkin değeri
  `effective_proximity_mode(session, strict=…)` verir: klasik düzende ve katı dağıtımda
  kapalıdır. Yön sıralaması sınırlı kanıta, +10 varsayıma dayanır: kullanıcı metninde sonuç vaat
  edilmez, kopyanın azaldığı yazılmaz, sayının artışı için neden uydurulmaz (kazanç vermediği
  kurulumlar vardır — tasarım "Eki: yakınlık önceliği").
- **Şube dağılımı seçimliktir, varsayılan "bir arada"dır** (25.10.2026 kullanıcı
  kararları; kip `okul.SectionSpreadMode`, okul varsayılanı
  `SchoolConfig.default_section_spread`, oturum alanı `ExamSession.section_spread` —
  ayrışma kuralının düzeni): şubenin az salonda toplanması BİLİNÇLİDİR (OYS Tur 243
  talep 6 — "kaynaşma" riski; `_pack_section_chunks`). "Şubeler salonlara dağıtılır"
  yalnız Faz 0'ın üçüncü kademesini değiştirir (`_spread_section_chunks`: şube mevcudu
  grubun salon kotalarına `_group_room_quotas` ile bölünür) — salon/grup kotaları,
  kelebek fizibilitesi, Faz 1-2 ve "aynı seed → aynı dağıtım" aynıdır; varsayılan
  kip `test_altin_kayit.py` kilidinin altındadır. Klasik düzende etkisizdir
  (`effective_section_spread`), değer yalnız taslakta değişir, dağıtım anındaki kip
  `distribution_params["section_spread"]`a yazılır ve R8'e ADI basılır; anahtarı
  olmayan eski dağıtım "bir arada" okunur (kip yokken motorun tek davranışı).
  "Ayrı salonlar" yolu (`_distribute_separate_rooms`) kipi her bölüme geçirir.
- **Koltuk sabitleme koordinattır:** `(desk_row, desk_col, slot)` — `seat_no`
  numaralandırma düzeni değişince kayar. "Tek başına" kardeş koltukları motor
  girdisinden düşürür; sahte `SeatAssignment` yazılmaz.
- **Elle düzeltmenin İKİ ucu vardır** (20.09.2026; öneri uygulama ayrı uçtur, `room-suggestion`): dolu↔dolu `swap_seats`,
  dolu→BOŞ `move_seat` (`POST /exam-sessions/{id}/move-seat/`). İkisi de yalnız
  DAĞITILDI durumda çalışır, PINNED satırı REDDEDER (A12), satırı MANUAL
  işaretler ve `seating_report`la döner. `move_seat` hedefi KİMLİKLE alır
  (`room, desk_row, desk_col, slot`); `seat_no` hedef salonun planından
  `room_seats` ile YENİDEN türetilir — eski numara taşınmaz, ön yüz
  numaralandırma yapmaz. Yazım `save()` iledir (`QuerySet.update()` kitapçık
  bayatlık damgasını ilerletmez). Arayüzde sürükle-bırak bu iki ucu tek akışta
  kullanır ve tıkla-tıkla yolu KALDIRILMAZ (klavye; tasarım §"Yerleşimde
  sürükle-bırak"). **Dağıtımın koltuk havuzundan ÇIKARDIĞI koltuğa elle de
  girilmez** — yoksa idarecinin koyduğu kısıt sessizce delinir: kapasite
  sınırının ötesi (`capacity_override`, dağıtımda `seats[:cap]`) ve "tek başına
  otursun" kuralıyla boşaltılmış KARDEŞ koltuklar (`solo_desk` —
  `_effective_rules` ile sorulur) reddedilir. Koltuk havuzunu daraltan yeni bir
  kural eklenirse `move_seat`e de kapısı yazılmalıdır.
- `ExamCalendarEntry.authority` teklik kısıtına GİRMEZ: bir (ders, seviye, tür)
  ya okul ya üst makam sınavıdır. Aynı gün+seviyede ikisi birden varsa UYARI
  üretilir (sert kısıt değil — "zorunlu hâl" takdiri okul müdürlüğünündür).
- **Aynı slotta kapsam kesişimi SERT kısıttır** (03.09.2026): `place_entry`
  aynı gün+saat+seviyede kapsamı kesişen ikinci sınavı REDDEDER — üç kanallı
  uyarı deseninin tek istisnası, çünkü "zorunlu hâl" yorumu yok (öğrenci aynı
  anda iki salonda olamaz). Kesişim `_scope_overlaps`: seviye farklıysa yok, en
  az biri LEVEL ise var, ikisi de SECTIONS ise ortak şubeler; ortak şubede iki
  dersin de öğrenci listesi varsa soru ÖĞRENCİYE iner (liste kesişimi), biri
  listesizse şube kesişir (19.09.2026 — ret metni iki dersi birden alan öğrenci
  SAYISINI söyler). Bu kural `_daily_exam_load`u GEVŞETMEZ (ADR-0044 karar 13,
  risk #4): oradaki soru "öğrenci o GÜN kaç sınava girer" ve ders kaydı yalnız
  TAM listede bilinir (aşağıda); eksikse kapsam ihtiyatlı okunur; burada soru
  "aynı ANDA olabilir mi" ve kesişim kesin cevap verir. Denetim
  `calendar_validation`da da durur (kural öncesi kurulmuş takvimler +
  yerleştirmeden sonra genişletilen kapsam ya da değişen liste).
- **Otomatik yerleştirme KURAL MOTORU TUTMAZ** (`auto_place_entries`, F6 eki-2):
  yalnız SIRA ve TERCİH üretir, her yerleştirmeyi `place_entry`ye yaptırır ve
  reddedilen slotu atlar (`place_entry` kendi savepoint'inde koşar — `_seed_pool`
  emsali). Skorlama yaklaşıktır, kararı veren yerleştirmedir; ikinci bir mevzuat
  kopyası yazılırsa iki motor zamanla ayrışır. Üst makam sınavları OTOMATİK
  YERLEŞTİRİLMEZ (tarihleri ilgili makamın kılavuzunda — YUSY md. 5), rapora
  gerekçesiyle düşer. Ceza demeti leksikografiktir (motor `_pair_penalty`
  deseni): `(3. sınav, kapasite aşımı, seviye günlük yükü, [geç gün], gün
  toplamı, saat)` — köşeli bileşen yalnız "son günden başla" açıkken (aşağıda).
- **Sabitleme (`is_pinned`) elle yerleştirmenin yan etkisidir:** `place_entry`
  varsayılan `pin=True` (idareci bilerek koydu), otomatik yerleştirme
  `pin=False`. `REDISTRIBUTE` kipi yalnız sabitsizleri havuza alır; `unplace`
  bayrağı DÜŞÜRÜR (havuzdaki girdinin korunacak slotu yok) ve yerleşmemiş girdi
  sabitlenemez — aksi hâlde otomatik yerleştirmeyi sessizce engellerdi.
- **Ders saatleri AYARDIR, hesap TEK yerdedir** (20.09.2026): zil çizelgesi
  (`SchoolConfig.bell_schedule`) alanı vardı ama serileştiricide olmadığı için
  hiçbir ekrandan düzenlenemiyordu — okul varsayılana mahkûmdu. Saatler artık
  `okul.bell` saf modülünde DERS AKIŞINDAN hesaplanır (`LessonFlow`: ilk ders,
  ders/teneffüs süresi, uzun ara konumu+süresi, blok düzeni → `periods_from_flow`;
  kardeş depo `okulzili`nin `SessionSchedule` mantığından uyarlandı, zil/tören
  katmanı ALINMADI). Varsayılan akış eski sabit listeyi (08:30'dan 50'şer dakika)
  BİREBİR üretir — `default_bell_schedule` artık onun üzerine kuruludur ve
  regresyon testi bunu kilitler. Hesaplanan liste ELLE düzeltilebilir; akış
  parametreleri (`bell_flow`) ayrıca saklanır çünkü elle düzeltme akıştan
  türetilemez. Ön yüz kendi aritmetiğini TUTMAZ: `POST /setup/bell-preview/`
  (salon editöründeki koltuk önizlemesi deseni). Elle girilen çizelge
  `daily_period_count`ı BELİRLER (çizelge kazanır) ve `exam_period_nos` ona göre
  kırpılır — aksi hâlde olmayan bir saate takvim kurulurdu.
- **İkili eğitimde aynı ders saati İKİ ZAMANA denk gelir** (20.09.2026 kullanıcı
  isteği): `SchoolConfig.education_model` (Tam gün / İkili eğitim) +
  `afternoon_bell_schedule` + şube alanı `ClassSection.shift`. Vardiya KÜME
  DEĞİLDİR (küme yalnız seçim kolaylığıdır ve hiçbir kayda yazılmaz) — evrakın
  SAATİNİ belirlediği için şubenin kendi alanındadır; toplu işaret
  `sections.assign_section_shift`. İşaretlenmemiş şube SABAH sayılır (veri
  yokluğu görünür varsayılana çevrilir, evrak yine basılır).
  **Oturtma birimi `(gün, ders saati, VARDİYA)`dır** (21.09.2026): ilk sürümde
  vardiya yalnız basıma giriyordu ve bu "ihtiyatlı taraf" diye savunulmuştu —
  kullanıcının itirazı üzerine ölçüldü, gerekçe TERSİNE döndü. Çakışma
  denetiminde sorun yoktu (`_scope_overlaps` seviye farklıysa zaten `False`
  döner, vardiyalar farklı seviyelerdir); sıra bütçesinde ise İYİMSERDİ: sabah
  grubunun gerçek açığı, aynı ders saatine öğle grubunun sınavı konunca
  KAYBOLUYORDU (ölçüm: 9. sınıf 60 öğrenci / 32 sıra → "28 öğrenci yan yana"
  uyarısı, 11. sınıf eklenince uyarı yok). Slottan üretilen oturum da tek oturum,
  tek saat, iki vardiyanın derslikleriyle çıkıyordu.
  Şimdi: `_butterfly_fits` vardiya başına sözlük döner (tam günde tek anahtar
  `""` ve hesap birebir eskisi — ayrım YALNIZ `education_model=DUAL` iken açılır),
  uyarı hangi oturum olduğunu söyler, otomatik yerleştirici ceza terimi
  vardiyaların açık TOPLAMINI kullanır, `create_sessions_from_slot` vardiya başına
  AYRI oturum üretir (kendi saati + kendi dersliği; `create_session_from_slot`
  ilkini döndüren ince sarmalayıcıdır). Şubeleri iki vardiyaya YAYILAN sınav
  reddedilir (aynı soru kâğıdı iki farklı saatte kullanılamaz) ve
  `calendar_validation` bunu onaydan önce uyarır. Evrakta satırın zamanı
  `_period_time_label`dan gelir: tam günde tek saat, ikili eğitimde vardiya adıyla
  ("Sabah 10:10"), satırda iki vardiya varsa ikisi de. Vardiya ayrımı `ExamSession`
  ALANI DEĞİLDİR — oturum zaten tek vardiyanın şubelerini taşır; `_daily_exam_load`
  da seviye bazlı olduğu için dokunulmadı.
- **Evrakta saatin BASILMASI takvim başına ayardır:** `ExamCalendar
  .print_period_times` (varsayılan AÇIK — mevcut takvimlerin çıktısı değişmez).
  Kapalıyken yalnız ders saati adı basılır ("3. Ders"). Zaman metni
  `_pdf_day_rows`ta HESAPLANIR, şablon iş kuralı tutmaz (`pc.time_label`).
- **Ders saati ayarı ikilidir** (`SchoolConfig.daily_period_count` +
  `exam_period_nos`): gün uzunluğu genel liselerde 8'dir ama mesleki/teknik
  programlarda değişir, bu yüzden AYARDIR; `bell_schedule` boşken varsayılan
  çizelge ondan türer (`default_bell_schedule` — 08:30'dan 50'şer dakika, ilk 8
  saat eski sabit listeyle BİREBİR). `exam_period_nos` otomatik yerleştiriciyi
  BAĞLAR, elle yerleştirmeyi yalnız UYARIR (mevzuat saat kısıtı koymaz; YUSY
  md. 5 saati okul müdürlüğüne bırakır). Ayar açıkça gönderilirse aralık dışı
  saat HATA, yalnız gün kısaldıysa taşan kuyruk kırpılır.
- **Sınav haftaları VARSAYILANDIR, kısıt değil** (19.09.2026, kullanıcı kararı —
  "katı bir kısıtlama olmasın"): Bakanlığın ilan ettiği haftalar
  `sinav/official_windows.py`'de yıl bazında durur (2026-2027: ÖDSHGM
  10.09.2026 yazısı, metni `docs/mevzuat/`); `default_window` ilanı, ilan yoksa
  TAHMİN verir (`statutory_window`; ÖDY md. 5/1-ç 14.11.2026'dan beri hafta saymaz,
  takvimi Bakanlık belirler — hükümmüş gibi yazılmaz). Yalnız yeni takvimin ön
  tarihleri ve takvim sayfasındaki öneridir — takvim tarihi idarecinin kararıdır,
  yerleştirme buna göre REDDEDİLMEZ. Yeni yılın yazısı gelince tabloya yıl eklenir
  (önce metin `docs/mevzuat/`e). Otomatik yerleştirmenin "son günden başla"sı
  (yazı md. 7) da TERCİHTİR: ceza demetinde geç gün, gün toplamından ÖNCE gelir
  (`from_last_day`, varsayılan açık; kapalıyken eski dengeli yayma).
- **Ülke geneli sınavlar resmî GÜNE, saati yayımlandıysa resmî SAATE sabitlenir**
  (19.09 ve 30.12.2026, kullanıcı kararları): yazının eki `official_windows.NATIONAL_EXAMS`te
  gün verir, SAATİ her turun kılavuzu verir (`hours`, `afternoon_hours`; 1. dönem 2. yazılı
  10.30-11.10, öğlenciler 14.30-15.10). Kılavuz DUVAR SAATİ verir: sınav başlangıcı en yakın
  ders saatine konur, evrak/oturum/Genel Bakış resmî saati `official_exam_times`tan basar (zil
  10:10, sınav 10:30). O ders saati doluysa başka saate KAYDIRILMAZ, rapora yazılır. Resmî
  saatle çakışmayan girdi `pending`dir, "Takvime uygula" onu taşır; doğrulama uyarır, reddetmez.
  Saati yayımlanmayan sınavda aşağıdaki eski davranış geçerlidir. `apply_national_exams` havuzdaki (ders, düzey,
  YAZILI) girdiyi MINISTRY yapar — o turun yazılısı ülke geneli sınavdır — ve
  `place_entry` ile resmî güne, okulun ilk uygun sınav saatine SABİTLER (tek kural
  motoru; sert çakışan saat atlanır). Takvim oluşturulurken `_seed_pool` onu
  kendiliğinden koşar (hata yutulur); eski taslaklar için `national-exams` ucu.
  İdempotent: saati yayımlanmamış sınavda resmî gündeki girdinin SAATİNE dokunmaz
  (idareci düzeltti). Gün
  takvim aralığı dışındaysa YERLEŞTİRMEZ (ızgarada görünmeyen güne konmaz), girdi
  MINISTRY olarak havuzda bekler. Plan okulun AKTİF ÖĞRENCİSİ olan düzeylerden
  kurulur, derslerden değil — aksi hâlde havuzda olmayan ders sessizce kaybolurdu.
- **OYSS uygulama takvimi gün VE ders saati verir, sınav OKUL sınavı kalır**
  (22.10.2026, kullanıcı isteği; metin `docs/mevzuat/meb-2026-2027-oyss.md`): veri
  `official_windows.OYSS_SCHEDULES` (1. dönemin iki turu girildi; sonraki turlar Bakanlık yayımladıkça eklenir —
  önce metin `docs/mevzuat/`e). `apply_oyss_schedule` ülke geneliden SONRA koşar
  (`_seed_pool` ve `national-exams` POST → `apply_ministry_schedules`): girdi SCHOOL
  kalır, `place_entry(pin=True)` ile resmî gün + takvimin saatine SABİTLENİR. Saat
  düzey + gündeki EŞLEŞEN OYSS sınavı sayısından çıkar: 1 → 2., 2 → TABLO SIRASIYLA
  2. ve 4. (belge sırayı söylemez); 10.11 → 4 ("uygulanabilecektir" — varsayılanımız).
  Aynı turun ülke geneli (düzey, ders) çifti OYSS satırını düşürür; `excluded` (7. ve
  11. sınıf İngilizce) hiç uygulanmaz. Eşleştirme önce Bakanlığın adıyla, sonra
  `pool_names` ile ("İngilizce" → "Birinci Yabancı Dil"/"Yabancı Dil"; 11. sınıfta
  Matematik/Fizik/Kimya/Biyoloji/Coğrafya → "Seçmeli X" — TTK 2025 çizelgeleri).
  Seçmeli girdi YARATILMAZ (kapsamsız girdi düzeyin tamamını sınava sokardı —
  `needs_pool`); karşılıksız satırlar tek özet satırıdır (9. sınıfta Felsefe olağan).
  İdempotent: resmî gününde duran girdinin SAATİNE dokunmaz (okul müdürlüğü başka
  saat planlayabilir); başka gündeki girdiyi "Takvime uygula" resmî güne geri çeker.
  Başka gün `calendar_validation` UYARISIDIR (ret değil). Kural cümleleri sunucudadır
  (`oyss_info.notes`) — arayüzde kopya kural yazılmaz. Ülke geneli sınavın ders saati
  22.10.2026'da hâlâ yayımlanmamıştı (yukarıdaki madde geçerli).
  **Bu varsayılanlar okulun AYARIDIR** (19.12.2026 kullanıcı kararı — "ayarlanabilir
  olsun"): `SchoolConfig.oyss_settings` tek ve iki sınavlı günün ders saatlerini ve
  (düzey, OYSS dersi) → havuz dersi eşleşmesini tutar (`0` = bu okulda OYSS uygulanmaz);
  takvim sayfasındaki banttan "OYSS ayarları" penceresiyle düzenlenir
  (`GET/PATCH exam-calendars/{id}/oyss-settings/`). Kusur sanılmayacaklar: (1) YALNIZ
  varsayılandan sapan değer saklanır — Bakanlık kuralı değiştirirse dokunmamış okul yeni
  kurala kendiliğinden geçer; (2) kayıt takvime DOKUNMAZ, "Takvime uygula" ayrı adımdır
  ve resmî gününde duran sınavın saati yine idarecinindir; (3) güne özgü resmî saat
  (10 Kasım → 4) okul ayarından etkilenmez; (4) okuma hoşgörülüdür (`_oyss_prefs`):
  o düzeyde artık okutulmayan ders ya da artık olmayan ders saati yok sayılır,
  kendiliğinden eşleşme geri gelir; bir ders bir düzeyde TEK OYSS sınavına bağlanır (kayıt
  reddeder, sonradan doğan çakışmada elle seçim kazanır, öteki satır karşılıksız kalır); (5) alan okul modelindedir ama doğrulaması
  `sinav.services_calendar`dadır (okul, sinav'ı import etmez) ve okul ayarları
  serileştiricisinde YOKTUR. Ayar boşken çıktı eskisiyle birebirdir
  (`test_oyss_takvim.py`); ayarın etkisi `test_oyss_ayarlari.py`.
- **Salon yeterliliği KOLTUKLA değil SIRAYLA ölçülür** (20.09.2026, kullanıcı
  vakası): kelebek sert kısıtı sıra başınadır — bir sıra her sınavdan EN ÇOK BİR
  öğrenci alır, yani ikili sırada koltuk ölçüsü ihtiyacı İKİ KATI gösterir. Tek
  hesap `engine.butterfly_fit(grup mevcutları, {sıra koltuğu: kaç sıra})`: en
  kalabalık t grubun toplamı `Σ min(c, t)` sınırını aşamaz (iki-taraflı akış
  fizibilitesinin Gale-Ryser biçimi; kaba kuvvetle doğrulandı), `deficit`
  kaçınılmaz ihlalin SAYISIDIR. Histogram alır çünkü otomatik yerleştirici bunu
  aday × slot kadar çağırır. Kullanılabilir salonlar o saatte **SINAVI OLAN
  şubelerin derslikleri** + şubeye bağlanmamış salonlardır (kullanıcı kuralı:
  sınavı olmayan şube derstedir, dersliği boş değildir) — slot→oturum ön seçimi
  `selectors.rooms_for_sections`, `section_rooms_for_levels` KLASİK düzen
  eşlemesine kaldı. Şube dersliği şubesini tam aldığında kural şuna iner: hiçbir
  sınav, o saatte sınava girenlerin YARISINI geçemez (10. sınıfın tamamı ↔ 9.
  sınıfın tamamı eşleşmesinin matematiği budur). Dört kanal: `place_entry`
  uyarısı · `calendar_validation` · `auto_place_entries` ceza demetindeki
  `kelebek` terimi · sihirbaz 3. adımı (`GET /exam-sessions/{id}/butterfly-fit/`,
  `?rooms=` ile kaydedilmemiş seçim). Ceza terimi slotun açığındaki DEĞİŞİMDİR
  (eksi olabilir), açığın kendisi DEĞİL: mutlak açık "180'liğin yanına katıl"
  (90→45) ile "boş slota git" (0→45) arasını ayırt edemez ve yerleştirici
  sınavları mevcut dengesine göre eşleştiremezdi. Motorun eski "Baskın grup >
  kapasite/2" uyarısı bu hesaba bağlandı; grup anahtarını idareci diline çeviren
  `group_labels` isteğe bağlıdır (etiketsiz çağıran ham anahtara düşer).
- **Salon kapasitesi UYARIDIR:** aynı slottaki toplam mevcut aktif salon
  kapasitesini aşarsa uyarılır; kapasite 0 iken (salon tanımsız) denetim hiç
  çalışmaz — sert kısıt, kataloğu eksik okulda takvimi kurulamaz hâle getirirdi.

## 4. Nasıl koşulur

```bash
docker compose build backend
docker compose run --rm backend python manage.py migrate
docker compose run --rm frontend npm install
bash scripts/gates.sh
```

Ön yüz testleri kapıda KAPSAMLA koşar; eşikler `frontend/vitest.config.ts`te
(19.09.2026 ölçümü: satır %89,5 · dal %84,9 · işlev %63,2 → eşik 82/78/55). JSON
raporunun `success` alanı eşiği SÖYLEMEZ; kapı özet satırının varlığını ve
"does not meet" satırının yokluğunu ayrıca arar.

Kapı betiği GitHub'da da koşar (`.github/workflows/kapilar.yml` — her PR ve
main push'u; betiği OLDUĞU GİBİ çağırır, ikinci komut listesi tutulmaz). Bu
makinede Docker Desktop elle başlatılır; ana ağaçta düzenleme sürerken kapıyı
ayrı bir `git worktree` kopyasında koşmak iki işi birbirinden ayırır.

## 5. Commit ve süreç

- Conventional Commits, Türkçe, kapsam etiketli: `feat(sinav): …`,
  `fix(okul): …`, `chore(paket): …`.
- Sürüm: CalVer, `VERSION` dosyası. `v*` etiketi paketleri üretir, GitHub
  Release'i açar. **R2 yüklemesi (`indir.okulapp.org/kelebek-sinav/`) bugün
  ELLEDİR:** depoda secret tanımlı olmadığından adım uyarıyla atlanır, koşu yine
  yeşil biter (30.12.2026'da `gh secret list` boş). Adımlar `packaging/README.md`
  "Yayın hattı". Elle kalan öteki iş okulapp.org deposundaki
  `src/data/ks-release.json`'dur;
  o siteye yazarken `../okulapp.org/CLAUDE.md` "Ortak çalışma düzeni" kuralları
  BAĞLAYICIDIR (taze taban · yalnız kendi alanı: `ks-release.json` +
  `src/pages/kelebek-sinav/**` · commit başlığı "Kelebek Sınav: …").
- Faz kapıları (F0-F9) tasarım belgesi §12'de — kapısı geçilmeden faz kapanmaz.
