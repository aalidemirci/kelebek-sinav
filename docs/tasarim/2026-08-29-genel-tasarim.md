# Kelebek Sınav — Genel Tasarım ve Geliştirme Planı

*Tarih: 29.08.2026 · Durum: Kabul edildi (dört ana karar kullanıcı onaylı) ·
Kaynak analiz: [docs/kesif/2026-08-29-kesif-raporlari.md](../kesif/2026-08-29-kesif-raporlari.md)*

---

## 1. Altmış saniyede proje

Liseler için **tamamen çevrimdışı, tek kullanıcılı, girişsiz** bir masaüstü
programı (Windows 10/11 + Pardus 23; Pardus 21 desteği 19.12.2026'da bırakıldı): ortak sınavlarda öğrencileri kelebek
düzeniyle salonlara dağıtır, sınav takvimini mevzuat pencerelerine göre planlar
ve tüm salon/takvim evrakını PDF olarak üretir.

**Köken:** OYS'nin (okulapp — çok kullanıcılı Django+React okul yönetim
sistemi) `sinav_islemleri` + `ders_yapisi` modüllerinden **kod çıkarılarak**
türetilir. Mimari şablon: **disiplin-defteri-codex** (aynı kullanıcının kanıtlı
masaüstü mimarisi). Eski PySide6 "Kelebek Sınav" (apps/sinav-islemleri) temel
alınmaz — kullanıcı kalitesini beğenmedi; işlevsel referans dahi OYS'dir.

| Katman | Teknoloji |
|---|---|
| Backend | Django 5.1 + DRF 3.15, **SQLite** (WAL), Python **3.12** |
| Evrak | WeasyPrint 68.0 + pypdf 6.14.2 + openpyxl 3.1.5 (DD sabitlemeleri), DejaVu Sans gömülü |
| Frontend | React 18 + TypeScript + Vite + Tailwind (M3 "Mürekkep" kiti) |
| Masaüstü | pywebview + waitress (127.0.0.1, rastgele boş port) |
| Paket | Windows: PyInstaller onedir + Inno Setup · Linux: PyInstaller onedir → `.deb` |
| Güvenlik | Uygulama parolası (opsiyonel) + Fernet alan şifrelemesi + X25519 şifreli yedek |
| Sürüm | CalVer (`VERSION` dosyası) + `surum.json` DB damgası + GitHub Release |

Geliştirme yalnız Docker'da (host'a Python/Node kurulmaz); kapı zinciri
`scripts/gates.sh` (pytest cov≥75 → ruff → mypy strict → FE tsc/eslint/vitest).

---

## 2. Verilmiş kararlar

### 2.1 Kullanıcı kararları (29.08.2026)

| # | Karar | Seçim |
|---|---|---|
| U1 | Kapsam | **Tam kapsam, fazlı:** önce kelebek dağıtım + evrak (F1-F5), sonra sınav takvimi (F6), gözetmen (F7) |
| U2 | Gözetmen | **Elle listeden seçim, ayara bağlı (varsayılan kapalı).** Oto-atama alınmaz: OYS'de Tur 242'de program verisi eksikken askıya alınmış, Tur 459'da program+devamsızlık köprüleriyle yeniden açılmıştı — masaüstünde bu köprüler hiç olmayacağından aynı yanlış-seçim sorunu geri gelirdi. Salon başına 1 gözetmen + 5 salona 1 yedek + R6 tebliğ korunur |
| U3 | Şifreleme | **Parola + alan şifrelemesi ALINIR** (öneri düz SQLite idi; kullanıcı şifreleme istedi — bkz. §5) |
| U4 | Okul türü | Seviye kümesi ve veri formatı okul türüne göre parametrik. **03.09.2026 revizyonu:** sekiz ortaöğretim türünün TTK çizelgeleri program dosyası olarak gömülü; havuz okulun yürürlükteki çizelgesinden türetilir, kademeli dönüşüm seviye bazlı atamayla (§7.2) |

### 2.2 Teknik kararlar

| # | Karar | Gerekçe |
|---|---|---|
| K3 | PDF motoru WeasyPrint + pypdf + openpyxl, DD sabitlemeleriyle **aynen** (F0 itibarıyla 68.0 / 6.14.2 / 3.1.5) | ReportLab OYS'de reddedilmiş; DD şablonunda fontconfig çift-düzeltme + `--pdf-duman` hattı hazır |
| K5 | Ders havuzu = pakete gömülü MEB fixture md + ilk açılışta idempotent tembel tohum (`ensure_meb_catalog` + `ensure_course_aliases`) | Çevrimdışı güncelleme yolu = CalVer uygulama sürümü; UI'dan elle ekleme/pasifleştirme; `is_active=False` import'la geri açılmaz |
| K6 | Python 3.12 sabit | DD Linux build zinciri `python:3.12-bullseye` (glibc 2.31 = Pardus 21) |
| K7 | CalVer + `VERSION` + `surum.json` (dosya, tablo değil) + updates.py | DD'den birebir; eski exe yeni DB'yi açmaz |
| K8 | Tek pywebview penceresi; içeride React Router rotaları + panel sekmeleri | OYS FE düzeni zaten böyle; çok pencere pywebview/waitress karmaşası |
| K9 | Yedek: günlük açılış yedeği + rotasyon, `Connection.backup()` RAM görüntüsü (dosya kopyalama asla — WAL), migrate öncesi ayrı yedek, `.ksbak` + yeni magic | DD deseni; **DD'deki "parolasız kipte günlük yedek atlanır" dalı düzeltilir: parolasızsa düz, parolalıysa X25519 şifreli — yedek her gün alınır** |
| K10 | Öğrenci girişi: DD import boru hattı (xlsx VE pano → aynı rows matrisi, dry-run/commit, sha256 idempotency uyarısı, fuzzy TR sütun eşleme, "boş hücre silmez") | e-Okul PDF parser'ları v1'de alınmaz (pypdf glif/bitişme riskleri OYS kodunda belgeli); **TCKN hiç toplanmaz** |
| K11 | `Course.levels` JSON + Python süzme | SQLite'ta `levels__contains` yok; ~60 ders için ara tablo maliyetine değmez |
| K12 | `statutory_window` + `_daily_exam_load` (öğrenci-bazlı günlük limit) alınır | Mevzuat çekirdeği (OKY md. 45, ÖDY md. 5/1-ç, ADR-0044 karar 13) |
| K13 | Kitapçık (R10) + Word soru şablonu alınır, **senkron** | booklet.py/word_template.py saf; 90×4 sayfa < 30 sn masaüstünde kabul edilebilir |
| K14 | F27 anonimleştirme (ARŞİV + 730 gün) korunur; Celery beat yerine **açılışta aday tespiti + kullanıcı onaylı geri dönüşsüz tetik** | KVKK saklama süresi gerekçesi geçerli kalır |
| K16 | Klasik düzen (HOME_CLASSROOM) alınır | Yoklama/kitapçık/tutanak tek SeatAssignment altyapısından; kesmek evrak setini ikiye bölerdi |
| K17 | Linux pencere motoru **PyQt5 + QtWebEngine** (F9'da kayda geçti — karar F0 paket iskeletinden) | WebKitGTK/PyGObject yolu ELENDİ: typelib paketleme + Pardus 21/23 ABI oynaklığı. PyQt5 tekerlekleri manylinux2014 (glibc 2.17) olduğundan bullseye derlemesi Pardus 21'de çalışır. Qt'nin sistemden beklediği X/GL/ses kütüphaneleri `.deb` Depends'ine girer — tek doğruluk kaynağı `packaging/linux/build.sh::DEPENDS_QT` |
| K19 | **Takvim havuzu ORTAK + YAZILI derslerle açılır**; seçmeliler seviye/şube kapsamı seçilerek eklenir. `Course.exam_mode` (YAZILI/UYGULAMA/YOK) çizelgenin isteğe bağlı 4. sütunundan gelir (31.08.2026) | Saha geri bildirimi: kataloğun tamamı havuza basılınca ~175 girdi çıkıyor, idareci sınavı yapılacak ~30 girdi kalana dek tek tek siliyordu. Karar gerekçesi, alternatifleri ve sonuçları **§7.1**'de |

### 2.3 Kimlik sabitleri (F0'da toplu — DD kalıntısı sıfır toleranslı)

`KS_*` env öneki (DD'de 17 `DD_*` env: 13 çalışma zamanı + 4 derleme betiği) · veri dizini `kelebek-sinav`
(%LOCALAPPDATA%, Roaming/OneDrive asla) · çerez `ks_oturum` · `X-KS-Token` ·
yedek uzantısı `.ksbak` + yeni magic · AppUserModelID · **Inno AppId GUID
mutlaka yeni üretilir** (yoksa Disiplin Defteri kurulumlarıyla çakışır) ·
AppMutex `KelebekSinav`.

---


### 2.4 Kelebek sıra bütçesi (20.09.2026 — kullanıcı vakası)

Kullanıcı bildirdi: *"10. sınıfların tamamının sınavı varken 9'larda sadece 3
şubenin sınavı olunca kelebek dağıtım için yeterli salon olmuyor."*

**Kök neden — yanlış birim.** Program salon yeterliliğini KOLTUKLA ölçüyordu
(`_total_room_capacity`, sihirbazın kapasite çubuğu, motorun "baskın grup >
kapasite/2" uyarısı). Kelebek düzeninin sert kısıtı ise SIRA başınadır (K8): bir
sıraya aynı çakışma grubundan iki öğrenci oturamaz, yani **her sıra her sınavdan
en çok bir öğrenci alır**. İkili sırada koltuk ölçüsü ihtiyacı iki katı gösterir —
30 koltuklu bir derslik tek bir sınavın 15 öğrencisini taşır.

**Kullanıcı kuralı — hangi salonlar kullanılabilir.** "Sadece sınavı olan
şubelerin derslikleri kullanılabilir, diğer şubeler derse devam eder." Yani salon
eklemek serbest bir hamle DEĞİLDİR; havuz, o saatte sınava giren şubelerin
derslikleri (+ şubeye bağlanmamış serbest salonlar) ile sınırlıdır.

**Sonuç kural.** Şube dersliği şubesini tam aldığında (koltuk ≈ mevcut, sıra ≈
mevcut/2) iki kısıt şuna iner:

> Hiçbir sınav, o saatte sınava giren toplam öğrencinin **yarısını** geçemez.

Kullanıcının vakası: 10. sınıf 180, toplam 270, yarısı 135 → 45 öğrenci
kaçınılmaz olarak aynı sınavla yan yana. Koltuk (270/270) tam yettiği için ekran
yeşildi. Çözüm salon eklemek değil **mevcut dengesi**dir: 180'lik sınavın
karşısına 180'lik bir sınav (10. sınıfın tamamı ↔ 9. sınıfın tamamı) — o zaman
iki seviyenin derslikleri birbirini tam karşılar.

**Uygulama.** Hesap tek yerde: `engine.butterfly_fit(grup mevcutları, sıra
histogramı)`. En kalabalık t grubun toplamı `Σ min(sıra koltuğu, t)` sınırını
aşamaz (iki-taraflı akış fizibilitesinin Gale-Ryser biçimi); `deficit`
kaçınılmaz ihlalin sayısıdır ve tekli/ikili/üçlü sıra karışımında da doğrudur.
Dört kanal:

1. `place_entry` — yerleştirmede uyarı (SERT DEĞİL: "zorunlu hâl" takdiri okul
   müdürlüğünündür, idareci sınavı bölmeyi de seçebilir).
2. `calendar_validation` — kural öncesi kurulmuş ve elle düzenlenmiş takvimler
   için kalıcı kanal.
3. `auto_place_entries` — ceza demetine `kelebek` terimi. Terim slotun
   açığındaki **değişimdir** (eksi olabilir), açığın kendisi değil: mutlak açık
   "180'liğin yanına katıl" (90→45) ile "boş slota git" (0→45) arasını ayırt
   edemez, ikisi de "45" görünürdü. Değişimle birincisi −45, ikincisi +45 olur
   ve yerleştirici sınavları mevcut dengesine göre eşleştirir.
4. Sihirbaz 3. adımı — `GET /exam-sessions/{id}/butterfly-fit/` (`?rooms=` ile
   henüz kaydedilmemiş seçim; salon editöründeki koltuk önizlemesi deseni, iş
   kuralı ön yüze kopyalanmaz).

**Salon ön seçimi değişti.** `create_session_from_slot` eskiden katılımcı
SEVİYELERİN tüm dersliklerini ön-seçiyordu (31.08.2026 kararı); sınavı olmayan
şubenin dersliğini boş sayarak sıra bütçesini şişiriyordu. Yeni davranış slottaki
her girdinin şubelerinin BİRLEŞİMİ (`selectors.rooms_for_sections`) — eski
kararın gerekçesi ("aynı slotta seviye geneli başka bir ders varsa onun salonları
düşmesin") birleşimle korunur. `section_rooms_for_levels` klasik (kendi
dersliğinde) düzen eşlemesine kaldı.


Aşağıdaki üç ekin ölçümleri, kanıt tablosu, reddedilen seçenekler, açık sınırlar ve kaynak künyeleri
[motor denetim raporundadır](2026-11-motor-denetimi.md).

#### Eki: sayılı yol ve motor sürümü (06.11.2026 — kullanıcı kararı)

Motorun yakınlık aritmetiği doğrudur; hata ihlal içeren takasların kabulündedir. Sonsuz
ceza ihlal saymaz, takas iki öğrencinin ortak terimini yanlış ölçer. En çok "aynı sıraya
oturtma" kipi (72/72 mevcutta 30 dağıtım numarasının 1'inde onaylanabilir plan) ve üçlü
sıra etkileniyordu. İki farklı ayrışma anahtarı ya da üçlü sıra varken motor artık ihlali
SAYAR; Faz 0'da aynı gruptan farklı anahtarlı öğrenciyi salonlar arası takas eder, salon
hedefin üstünde kalırsa sıraları anahtara ayırıp yeniden kurar. Karma salonda grup kotası
salonun sıra sayısına indirilir (20/1 vakası). Aynı sıra ihlali kimi kümeli senaryoda
ARTAR: kız/erkek kuralı kabulle geçilmediği için önce o sağlanır, aynı sınav ihlali idare
kabulüne kalır.

Bütün sıraları ikili, tam dolu ve jokersiz salonda tek sayılı kız/erkek mevcudu bir sırayı
karışık bırakır; hiçbir motor çözemez. Joker boş kalan koltuğa oturur, tekli sıra bölüşümü
değiştirir: bu iki durumda zorunluluk kalkabilir (`separation_desk_gap` ikisini de gözetir).
Bu yüzden sihirbaz dağıtımdan önce eksik sıra sayısını söyler (cinsiyete göre sayı
söylenmez). Motor sürümü `distribution_params`a yazılır ve R8'de basılır: aynı numara
yalnız aynı sürümde ve aynı girdilerle aynı yerleşimi verir (öğrencinin başka sınavdaki son
yeri de girdidir: araya sınav girince aynı numara başka plan verir, R8 bunu söyler); geçmiş
yerleşimler kayıtlı olduğu için etkilenmez.

Bu ölçümler oturma geometrisine aittir, kopya ölçülmedi. Yön sıralaması sınırlı kanıta,
sayılar varsayıma dayanır.

#### Eki: girdi sırası ve harman (06.11.2026 — kullanıcı kararı)

İki sınavlı tam salonda sıra deseni tektir; motor grup içi sırayı okul no sırasından
aldığı için her dağıtım numarası her öğrenciyi aynı koltuğa oturtuyordu. Harman bu sırayı
numaradan türeyen karıştırmayla bozar ve HER dağıtımda açıktır: kapılı biçim altın kaydı
korurdu ama sorunu testten gizlerdi. Harman girdi sırasını plana taşıyacağı için önce
katılımcı, sabit yerleşim ve salon listesi kanonik sıraya dizilir; ders satırı ya da salon
seçim sırası değişince aynı numara aynı planı verir. Altın kayıt ve sayılı yol kilitleri bu
sürüm için yenilendi; sözleşme "aynı motor sürümünde"dir ve sürüm hiç yayımlanmadığı için
2 kaldı.

Ürün koduyla ölçüm (sentetik, 4 salon 5x4, 20 numara, önceki koltuk açık; önce / sonra):

| Senaryo | Farklı numarada aynı koltuk | Sıra arkadaşı tekrarı | Halka tekrarı |
|---|---|---|---|
| 2 sınav tam | %100 / %3,06 | %100 / %2,38 | %61,82 / %13,18 |
| 4 sınav tam | %31,50 / %1,69 | %17,75 / %1,81 | %31,85 / %7,40 |
| 2 sınav %85 | %44,93 / %2,43 | %27,63 / %2,81 | %31,18 / %10,91 |
| 4 sınav %85 | %17,68 / %1,58 | %11,87 / %1,44 | %16,79 / %2,98 |
| 2 sınav, şube = salon payı | %100 / %4,84 | %100 / %5,25 | %61,82 / %29,01 |

Bedeli: aynı salonda kalma %100'den %36-56'ya iner (şube bölünüyorsa, kimin hangi salona
düştüğü değişir); şube sayımı aynıdır. Şube salon payına tam oturuyorsa öğrenci aynı salonda
kalır, halka tekrarı %21-29'dadır. Sonuç düzenin numaraya bağlandığını gösterir, kopya
azaldığını göstermez; kopya ölçülmedi.

Birleşik ölçüm kız/erkek için ayrı bir kusuru ortaya çıkardı: 2 ikili + 2 üçlü tam salonda
onay 30 numarada 16'dan 12'ye düştü. Neden harman değildi. Başarısız 18 planın hepsinde tek
bir ikili salon tek sayılıydı, üçlü salonlar 3'ün katındaydı: uyum üç öğrencilik kaydırma
ister, tek takas cezayı artırdığı için oraya varamaz; harman yalnız başlangıç sayılarının
hangi tarafa düştüğünü değiştiriyordu. `_key_targets` en yakın uyumlu salon sayılarını bulur:
onay bağımsız ve numaraya bloklu dağılımda 30/30 oldu.

İlk hedef tek ve yalnız aynı grup takasıyla yürünüyordu; denetim iki açık buldu. Birincisi:
şubeler tek cinsiyetliyken salonun sayısı aynı grup takasıyla oynamayabilir, eşit kaydırmalı
hedeflerden yanlışı seçilince iş geri alınıyor ve sınır izin verdiği hâlde karışık sıra
kalıyordu (360 veride 29'unda hiçbir numara onay vermedi; önceki "29/30" genel oran değildi).
Şimdi birden çok hedef denenir, aynı grup takası kalmayınca grup kotası değişir: kız/erkek
ihlali kabulle geçilemez, aynı sınavın yan yana gelmesi geçilir. İkincisi: sabit öğrencinin
yanındaki boş koltuk serbest tekli sıra sayılıyordu (2 ikili + 2 üçlü tam salon, 6 pin: 30
veride 3 onay). Sabit öğrencinin sırası artık anahtarına kilitlidir ve sihirbazın eksik sıra
uyarısı da bunu görür. Yeniden ölçüm (sentetik): sınırın izin verdiği 360 tek cinsiyet
verisinin hepsinde ilk numara onay verdi; 2 ve 6 pinli tam salonlarda da hepsi onaylandı; aynı
sıra çifti ortalaması düzeltme öncesinden yüksek çıkan kurulum olmadı. Sınırın izin VERMEDİĞİ
kurulumda (eksik sıra var) şube içi tek cinsiyet karışık sırayı birden fazla bırakabilir (20
ikili salon, 6 sınav: eksik 1 sıra, karışık 5); plan zaten onaylanmaz, sihirbaz önceden uyarır.

#### Eki: yakınlık önceliği (06.11.2026 — kullanıcı kararı)

Seçimlik kip `okul.ProximityMode` ("Bütün komşu sıralar" / "En yakın komşular öncelikli"),
okul varsayılanı `SchoolConfig.default_proximity_mode`, oturum alanı
`ExamSession.proximity_mode`; düzeni şube dağılımınınkidir (yalnız taslakta değişir, dağıtım
anındaki etkin değer `distribution_params["proximity_mode"]`a yazılır, R8 adını basar,
anahtarı olmayan eski dağıtım varsayılan okunur). Varsayılan kapalıdır, kapalıyken plan bit
bit aynıdır. Etkin değeri `effective_proximity_mode(session, strict=…)` verir: klasik düzende
ve katı dağıtımda kapalıdır, çünkü katıda bütün komşu sıralar zaten yasaktır. Sihirbazın Dağıt
adımı seçimi her dağıtımdan önce kaydeder ve elindeki oturum nesnesiyle KARŞILAŞTIRMAZ: dağıtım
reddedilirse o nesne bayattır, kayıt atlanırsa ekrandaki seçimle plan ayrışırdı. Ret sonrası
oturum tazelenir; adıma dönüş kayıtlı değerle başlar. "Yeniden dağıt" diyaloğunda seçim kilitli
görünür.

Kip yalnız `_pair_penalty`nin birincilini değiştirir: +10 yalnız tam ön-arka, iç çapraz ve
koridor karşısına gider (`_closest_neighbour`), öteki komşu çift 1/d² ile kalır. İkincil ve aynı
sıra sonsuzu değişmez. Parametre iki yolda da açık geçirilir (eski yol ve `_RoomState`); modül
düzeyinde durum tutulmaz, gömülü sunucu altı iş parçacıklıdır. Doğrulayıcıya dokunulmadı: R8 her
kipte bütün komşu sıraları sayar, bu yüzden kip açıkken o sayı artabilir ve R8 bunu söyler. Yeni
çift türü doğrulayıcıya eklenmedi; özet tek tanımlı kalır. R8'in bu notu bölüm bandının altında
kendi satırındadır (`.sec-note`, koyu renk): `.sec .hint` koyu bant içindir, satıra sığmayınca
bandın altına düşer ve açık rengiyle beyaz kâğıtta okunmaz (06.11.2026 denetim bulgusu; aynı
kusur sürümle uzayan "Aynı dağıtım numarası…" ipucunda da vardı, o da `.sec-note` oldu). Not ölçü
söyler, yargı söylemez: kipin kazanç vermediği kurulumlar vardır (aşağıda), metin ona göre yazıldı.

Dayanak: yön sıralaması sınırlı kanıta, +10 ve komşu sınırı varsayıma dayanır. Kip bir sonuç
vaat etmez; metinlerde kopyanın azaldığı yazılmaz. Ürün koduyla ölçüm (sentetik, 4 salon × 40
koltuk, 20 veri; birim salon başına çift): 4 sınav tam salonda tam ön 11,88'den 0'a, komşu sıra
37,98'den 45,00'e, koridor çaprazı 5,06'dan 6,96'ya; 3 sınav %85'te tam ön 12,20'den 6,28'e, komşu
sıra 32,77'den 40,73'e; 2 sınavda %85 ve %100 dolulukta kazanç yok (%100'de aynı plan ölçüleri,
%85'te tam ön 20,00'den 20,46'ya; düşük doluluk aşağıda). Arka arkaya oturumda bedel: 4 sınav tam salonda iki numaranın aynı koltuğu %1,69'dan
%3,88'e, komşu tekrarı %7,40'tan %9,39'a çıktı. Katı dağıtımda 20 veride plan birebir aynı kaldı.

İki sınavda sonuç dolulukla değişir (2 salon × 40 koltuk, 20 veri, salon başına çift; tam ön-arka
ve iç çapraz birlikte; 06.11.2026'da ürün koduyla yeniden ölçüldü): %50'de 3,88'den 0,30'a, %60'ta
6,12'den 3,35'e, %70'te 12,10'dan 9,10'a; %80'de 16,27'den 16,45'e, %85'te 20,00'den 20,35'e, %100'de
32,00 ile aynı. Düşük dolulukta bedel büyüktür: ayrı sütundaki bütün komşu sıra çiftleri %50'de
6,65'ten 17,48'e, %60'ta 13,80'den 25,02'ye çıktı. %50'deki toplamın içinde çapraz çiftler 0,53'ten
12,55'e çıktı, aynı satırdaki koridor çiftleri 6,13'ten 4,92'ye indi.

Dengesiz mevcutta kazanç küçülür (4 salon × 40 koltuk, 12 numara, salon başına çift, en yakın
komşu çift, kip kapalı→açık): [70,50,25,15] 17,96'dan 13,98'e, [90,40,30] 26,33'ten 23,21'e,
[100,30,20] 28,38'den 27,31'e, [110,50] değişmedi. Komşu sıra çiftleri ilk üçünde arttı (54,08'den
61,31'e; 82,46'dan 85,79'a; 88,29'dan 89,62'ye). İki sınav %85'te en yakın çift 20,56'dan 20,21'e
inerken komşu sıra 64,00'dan 67,42'ye çıktı: kazanç küçüktür, not bu yüzden yargı söylemez.

Doluluk eşiği sıra türüne bağlıdır (2 salon × 5×4 ızgara, 24 numara, ayrışma anahtarsız; iki salon
toplamı en yakın çift, kip kapalı→açık): iki denk sınav %80'de ikili 33,46→32,96, üçlü
83,92→80,54, tek sütunu tekli karma 24,83→21,29; %100'de ikili ve karmada aynı, üçlüde 147,83→128.
Dengesiz (%70-%30) %80'de üçlü 101,79→90,38, karma 39,50→32,79. Üç denk sınav tam üçlü salonda
96→96, dört denk 65,88→64: "üç ve dört sınavda belirgin azalır" da tam üçlüde tutmaz. Kılavuz bu
yüzden doluluk eşiği vermez, eğilimi ve ölçümün kapsamını söyler. Yerleşim sekmesinin Ayrıntı
bölümü R8 ile aynı etiketi kullanır; plan bu kipte dağıtıldıysa (`distribution_params`) aynı notu
gösterir.

Koridor karşısı ağırlığı `_closest_neighbour` eşiğiyle (0,5 sütun) belirlenir: ikili-ikili 0,5,
ikili-üçlü 0,417, üçlü-üçlü 0,333 ağırlık alır; bir yanı tek kişilik olan çift (tekli-üçlü 0,667,
tekli-ikili 0,75, tekli-tekli 1) almaz. Kullanıcı metni bu yüzden "ikili ve üçlü sıralarda" der.
Ölçüm (2 salon
× 30 koltuk, 5×6, 20 veri, yan yana aynı sınav çifti salon başına, tam salon): 2 sınavda 7,05'ten
0'a, 3 sınavda 3,85'ten 1,40'a, 4 sınavda 0,60'tan 1,00'e. Ön-arka ağırlıklı kalınca yan yana
çift çoğu kurulumda artmadı; yalnız 4 sınavda küçük bir artış var.

#### Eki: tekli oturtma ve salon önerisi (29.12.2026 — kullanıcı kararı)

Kullanıcı bir salon planında boş sıralar dururken öğrencilerin ikişer oturduğunu gördü ve
"bu sıralara birer kişi koyup tekli oturan sayısını artırmak daha güvenli olmaz mı" dedi.
25.10.2026 ölçümü yalnız iki seçeneği (boşluk önde, boşluk arkada) karşılaştırmıştı; üçüncü
seçenek olan yayma ölçülünce itiraz haklı çıktı. Karar: "tekli oturtma ana plan olsun, diğer
daha iyi seçenek varsa o öneri olsun".

Ölçüm (20 ikili sıra, 40 dağıtım numarası, salon başına ortalama; aynı sırada aynı sınav 0):

| Sınav mevcutları | Tek oturan | Komşu sıralarda aynı sınav çifti |
|---|---|---|
| 14 / 7 / 6 / 6 | 3,3 → 7,0 | 22,5 → 22,7 |
| 12 / 12 | 5,5 → 16,0 | 20,0 → 24,0 |
| 15 / 15 | 1,9 → 10,0 | 42 → 46,9 |
| 10 / 10 / 10 | 3,1 → 10,0 | 20,8 → 22,0 |

Yani kazanç bedelsiz değildir: iki sınavlı salonda komşu çift artar. Bu yüzden uzak düzen
atılmadı, sayılarıyla öneriye çevrildi (yeni planda öneri 12/12'de salonların %42'sinde, dört
sınavlıda %5'inde çıkıyor). Öneri toplam çifti düşürürken en yakın komşuları çoğaltabiliyordu
(10 → 21); en yakın komşu çiftinin artmaması şart koşuldu. Hesap salon başına ortalama 70 ms
sürer, açılan salon için yapılır. Bütün sayılar oturma geometrisine aittir, kopya ölçülmedi.

### 2.5 Ders saatleri ve ikili eğitim (20.09.2026 — kullanıcı isteği)

Üç istek birlikte geldi: (1) takvim evrakında saatlerin yazdırılması seçeneğe
bağlı olsun, (2) ikili eğitimde aynı ders saati sabah ve öğle grubunda farklı
zamanda başladığı için buna bir çözüm bulunsun, (3) ders saatleri kullanıcı
tarafından ayarlanabilsin — ki o güne dek hiçbir ekrandan ayarlanamıyordu
(`SchoolConfig.bell_schedule` alanı vardı, serileştiricide yoktu).

**Hesap tek yerde.** `okul.bell` saf modülü ders akışından (ilk ders, ders ve
teneffüs süresi, uzun ara konumu + süresi, blok düzeni) çizelgeyi üretir.
Kardeş depo `okulzili`nin `SessionSchedule` / `suggest_next_session_start`
mantığından uyarlandı; oradaki zil, tören ve haftalık şema katmanları ALINMADI
— burada gereken tek şey her ders saatinin başlangıcıdır. Varsayılan akış eski
sabit listeyi (08:30'dan 50'şer dakika) birebir üretir ve `default_bell_schedule`
artık onun üzerine kuruludur; regresyon testi bunu kilitler.

Hesaplanan liste **elle düzeltilebilir**; akış parametreleri ayrıca saklanır
(`bell_flow`) çünkü elle düzeltme akıştan geri türetilemez ve hesaplayıcı bir
daha açıldığında son girilenlerle dolmalıdır. Ön yüz kendi aritmetiğini tutmaz:
`POST /setup/bell-preview/` çağrılır (salon editöründeki koltuk önizlemesiyle
aynı desen).

**İkili eğitim.** `education_model` (Tam gün / İkili eğitim) iki çizelge tutar;
öğleden sonra oturumunun başlangıcı sabahın GERÇEK bitişinden önerilir (blok
düzeni ve uzun ara hesaba girdiği için "son ders + süre" kestirmesi yanlış
olurdu). Şubeler `ClassSection.shift` ile işaretlenir — vardiya küme DEĞİLDİR
(küme yalnız seçim aracıdır ve hiçbir kayda yazılmaz), evrakın saatini
belirleyen veridir.

**Oturtma birimi `(gün, ders saati, VARDİYA)`dır.** İlk sürümde vardiya yalnız
basıma giriyordu ve bu YANLIŞ bir "ihtiyatlı taraf" gerekçesiyle savunulmuştu;
kullanıcının itirazı üzerine ölçüldü (20.09.2026) ve gerekçenin tersine döndüğü
görüldü:

- **Çakışma denetiminde sorun YOKTU** — `_scope_overlaps` seviye farklıysa zaten
  `False` döner, sabah ve öğle grupları farklı seviyeler olduğundan denetim hiç
  yanlış tetiklenmiyordu.
- **Sıra bütçesinde sorun VARDI ve iyimser yöndeydi.** Ölçülen vaka: 9. sınıf
  (sabah, 60 öğrenci, 32 sıra) tek başına "28 öğrenci yan yana kalır" uyarısı
  veriyor; aynı saate 11. sınıfın (öğle) sınavı konunca uyarı KAYBOLUYORDU —
  program iki sınavın birbirini dengelediğini sanıyor, oysa biri 10:10'da öbürü
  14:40'ta. Gerçek sorun duruyor, program susuyordu.
- **Slottan üretilen oturum da tutarsızdı:** tek oturum, tek saat, iki vardiyanın
  dersliklerini birden içeriyordu (sabah dolu olan derslikler dahil).

Bu yüzden sıra bütçesi, uyarılar, otomatik yerleştirme ceza terimi ve slot→oturum
üretimi vardiya başına ayrıldı. Tam gün okulda hesap TEK anahtarla (`""`) koşar ve
davranış birebir eskisidir — ayrım yalnız `education_model = DUAL` iken açılır.
Bir girdinin şubeleri iki vardiyaya yayılmışsa (kalabalık okulda bir seviyenin
bölünmesi) o sınav her vardiyada AYRI oturur: üretilen oturumda kapsam o
vardiyanın şubelerine daraltılır — "kapsam aynen taşınır" kuralının tek
istisnasıdır ve gerekçesi fizikseldir.

**Saatin basılması takvim başına ayardır** (`ExamCalendar.print_period_times`,
varsayılan açık): kapalıyken evrakta yalnız "3. Ders" basılır. İkili eğitimde
satırın zamanı o satırda sınavı olan şubelerin vardiyasına göre yazılır
("Sabah 10:10", gerekirse iki vardiya birden). Metin `_pdf_day_rows`ta
hesaplanır — şablon iş kuralı tutmaz.

## 3. Bağımlılık kesim listesi (OYS → tek kullanıcılı çevrimdışı)

Doğrulanmış kritik gerçek: **hiçbir başka OYS app'i `sinav_islemleri`'nden
Python import'u yapmıyor** — modül temiz kesilir. Dış referansların tümü string
düzeyinde: denetim app'i (kvkk_media_scope 2, kvkk_scope 6, services 5,
anonymize_database ~8 kayıt), core purge/reset yönetim komutları, bildirim
takvim sinyal alıcıları ve config settings kayıtları. Ayrıca `ders_yapisi`
selectors/services `ExamSessionCourse`'a `get_model` ile erişir (ters yönde
çalışma zamanı bağı) — iki modül birlikte taşındığından kesimi engellemez.

| # | Bağlanma noktası | Karar | Karşılık |
|---|---|---|---|
| B1 | DRF izinleri / roller (`permissions.py`) | KALDIR | DD kalıbı: authsuz DRF + `desktop/session_guard.py` belirteci (fail-closed 403) |
| B2 | FE auth (Bearer + 401 refresh; rol kodu yalnız 3 takvim dosyasında) | KALDIR | DD authsuz `lib/api.ts` (aynı `ApiError{status,code,message,fields}`); `CAN_VIEW/CAN_APPROVE` bayrakları `true` |
| B3 | Celery (2 görev: kitapçık + gece anonimleştirme) | SADELEŞTİR | `generate_booklets_for_run` zaten senkron çağrılabilir → doğrudan çağrı; anonimleştirme → K14. Celery/Redis pakete hiç girmez |
| B4 | Takvim onayında bildirim sinyali (tek dış sinyal) | KALDIR | Snackbar yeter |
| B5 | `gorevlendirme` köprüsü (`absent_staff_ids`) | KALDIR | Kod köprüsüz boş kümeye zaten zarif düşüyor; havuz = aktif personel − muaf |
| B6 | `program` köprüsü (`teachers_free_at`, zil çizelgesi) | SADELEŞTİR | Oturum saati serbest giriş + ayarlanabilir varsayılan saat listesi |
| B7 | `zumre` imza köprüsü | UYARLA (30.08.2026 revizyonu) | Zümre yapısı okul app'inde yerelleşti (`okul.SubjectDepartment`: ad + başkan→Personnel + kurul üyeliği); imza bloğu takvim başına seçilir (`ExamCalendar.signatory_departments`). Seçim yoksa OYS'nin modülsüz dalı (derslerden boş imza çizgileri) yedek yol olarak DURUR |
| B8 | `ders_yapisi` köprüsü (Course FK, `course_level_student_ids` vb.) | YERELLEŞTİR | Course yerel tablo (`db_table` bagajı atılır); öğrenci kümesi yerel `(level, section)` kayıtlarından; kayıt verisi yoksa "seviyenin tamamı" **konservatif düşüşü aynen korunur** |
| B9 | `core` köprüsü (Student/Personnel/SchoolYear/SchoolConfig) | YERELLEŞTİR | DD çekirdeğinden: SchoolConfig(pk=1)+kurulum kapısı, Personnel, Student (veli alanları atılır), ImportRun+parser'lar, SchoolYear |
| B10 | Nakil ön-kontrolü (sihirbaz Adım 0, YUSY md. 5/1-v) | SADELEŞTİR | Kullanıcı beyanlı onay kutusu; "kim/ne zaman" damgası korunur |
| B11 | AuditLog/denetim/AccessLog | KALDIR | KVKK yükü yerelde: F27 anonimleştirme + `veri_sizintisi.py` paket denetimi + şifreleme (U3) |
| B12 | "Hazırlayan onaylayamaz" çift-kişi takvim kuralı | SADELEŞTİR | SUBMITTED tek tıkla geçilir; **APPROVED kilidi ve onay damgaları kalır** (resmî evrak değeri) |
| B13 | Postgres `levels__contains` | UYARLA | Python süzme (K11) |
| B14 | Postgres DateRangeField/ExclusionConstraint (LessonGroup zinciri) | ALMA | Porta girmeyen modellerde; migration ağacı 0001'den |
| B15 | `select_for_update`, çok-yıl eşzamanlılık | SADELEŞTİR | Tek yazar; SQLite WAL + `transaction_mode=IMMEDIATE` |
| B16 | X-Accel-Redirect medya | UYARLA | Doğrudan `FileResponse` + FE `saveBlob` |
| B17 | `BaseModel.created_by` (User FK) | UYARLA | User yok → alan düşer; soft-delete + koşullu unique aynen (SQLite kısmi index DD'de kanıtlı) |
| B18 | e-Okul/AI ders adı çözüm zinciri + PDF parser'lar | ALMA (v1) | Şablon+pano+xlsx yolu; **CourseAlias SEED dosyası yine taşınır** (xlsx'teki ders adları da MEB adına çözülmeli) |
| B19 | FE Celery polling (SorularPaneli 4 sn) | SADELEŞTİR | Senkron üretim + tek istek |

---

## 4. Veri modeli (özet)

**Okul çekirdeği (DD'den uyarlanır):** `SchoolConfig` (pk=1, okul adı/ilçe/tür,
`setup_completed`) · `SchoolYear` (tek aktif) · `Personnel` (ad-soyad*, branş,
unvan, `is_active`, gözetmen muafiyeti ayrı tabloda) · `Student` (ad*, soyad*,
okul no, `class_level`, `class_section` — **veli ve TCKN alanları yok**) ·
`ImportRun` (source_type, sha256, koşullu unique) · `ClassSectionGroup`
(şube kümesi SAY/EA/DİL — `ClassSection.group` FK, TEK üyelik) · `SubjectDepartment`
(zümre adı, başkan→`Personnel`, `is_board_member` — okul zümre başkanları
kurulu; sınav takvimi imza bloğunun kaynağı, B7 revizyonu; **`branches`** JSON —
zümrenin öğretmen sicilindeki branşları, 20.09.2026: zümreler branşlardan ÜRETİLİR
ve başkan adayları bu branşların öğretmenleridir, aşağıdaki not) · `StudentPhoto`
(öğrenci başına tek fotoğraf: `image`* base64 JPEG + sha256 + ölçü — 19.09.2026,
§6; öğrenci aktif olmaktan çıkınca ya da silinince KATI silinir).

**Zümrelerin branştan üretimi (20.09.2026, kullanıcı isteği —
`okul/services/departments.py`).** İstek: "zümreleri e-Okul'dan yüklenen öğretmen
listesindeki branş bilgisinden otomatik üret; sonradan ekleme çıkarma yapılabilsin;
zümre başkanı seçerken ilgili branştaki öğretmenler listelensin." Kararlar:

* **Branş ayrı katalog DEĞİLDİR**, e-Okul'dan gelen serbest metindir
  (`Personnel.branch`). Zümre branşlarını METİN listesi olarak taşır
  (`SubjectDepartment.branches`); eşleşme yazıma değil ANAHTARA göredir
  (`departments.branch_key` — harf büyüklüğü, Türkçe harf, şapka ve boşluk katlanır:
  "COĞRAFYA" = "Coğrafya", "Ahlâk" = "Ahlak"). Anahtar backend'de üretilir ve iki
  serileştiricide döner (`Personnel.branch_key`, `SubjectDepartment.branch_keys`) —
  arayüz normalizasyon KOPYALAMAZ, yalnız eşitlik sorar.
* **Bir branş en çok bir zümrededir** (`_ensure_branches_free`); bir zümre birden
  çok branş taşıyabilir (Tarih + Coğrafya + Felsefe → "Sosyal Bilimler"). Branşı boş
  zümrede başkan adayı bütün aktif öğretmenlerdir (eski davranış); arayüzdeki
  "tüm öğretmenleri göster" kutusu istisnalar içindir. Kayıtlı başkan listede
  yoksa seçenek olarak korunur ("başka branş" / "listede yok").
* **Üretim idempotenttir ve ad tekliğini çiğnemez:** branşı bir zümrede olan aday
  atlanır (COVERED), adı branşla aynı olan zümre yeniden yaratılmaz — branş ona
  bağlanır (LINKABLE), kalanı için zümre açılır (NEW). Zümre adı imza bloğuna
  "<ad> Zümre Başkanı" diye basıldığından tamamı büyük/küçük yazım başlık biçimine
  çevrilir (`shared.text.tr_title` — ders adlarıyla TEK uygulama).
* **Kendiliğinden üretim YALNIZ katalog boşken** (öğretmen aktarımının commit ucu —
  `generate_if_catalog_empty`; sonuç yanıtta `departments_created`). Katalogda tek
  zümre bile varsa idarecinin düzeni sayılır: kaldırılan zümre sonraki aktarımda
  sessizce geri gelmez. O durumda üretim Ayarlar → Zümreler'deki "Branşlardan zümre
  üret" penceresinden, adaylar görülüp seçilerek yapılır. Önizleme ucu üretmez;
  içe aktarma servisine (`imports.py`) dokunulmadı — tetik view katmanındadır.
* Adaylar AKTİF öğretmenlerden okunur; branşı boş kayıt (memur, hizmetli) aday
  üretmez. Veri göçü yok: eski kurulumdaki elle açılmış zümreler üretim penceresinde
  aynı adlı branşa bağlanır.

**Ders havuzu (OYS ders_yapisi'ndan):** `Course` (name, `levels` JSON,
course_type ORTAK/SECMELI, source MEB/MANUAL, `is_active`, **`exam_mode`
YAZILI/UYGULAMA/YOK** — 31.08.2026 K19; çizelgenin isteğe bağlı "Sınav"
sütunundan gelir, varsayılan YAZILI) ·
`CurriculumFramework` + girdileri (program_key, version — idempotent upsert) ·
`CourseAlias` (SEED + OPERATOR; OPERATOR SEED'i ezer, tersi asla).
`VALID_COURSE_LEVELS` **SchoolConfig'den türetilir** (v1: 0=Hazırlık, 9-12).
`CourseSectionOffering` (seçmelinin (ders, yıl, seviye) şube kapsamı — 03.09.2026) ·
`CourseEnrollment` (seçmelinin (ders, yıl, şube) öğrenci listesi — 19.09.2026,
§7.3; listesiz şube dersi tamamen alır).

**Sınav çekirdeği (OYS sinav_islemleri'nden):** `ExamRoom` (plan JSON: grid ≤
30×30, SINGLE/DOUBLE/TRIPLE sıralar, kapı/tahta/öğretmen masası; kapasite
plandan) · `ExamSession` (durum makinesi DRAFT→DISTRIBUTED→APPROVED→ARCHIVED,
`layout_mode` BUTTERFLY/HOME_CLASSROOM, `distribution_params` ile seed) ·
`ExamSessionCourse` (**baştan tek-seviyeli** — Tur 241 dersi; `shared_booklet`
**dersin oturum içi niteliğidir**: kardeş satırlarda senkron YAZILIR, ret yok —
18.09.2026 revizyonu, CLAUDE.md §3)
· `ExamSessionRoom` · `SeatAssignment` (SNAPSHOT: ad/no/şube* kopyası;
`conflict_group`; NORMAL/PINNED/MANUAL) · `ExamAttendanceRecord` (girmeyen +
mazeret; arşivde güncellenebilir — MEB 5 iş günü) · `PlacementRule` (4 tip;
SESSION > PERMANENT; gerekçe **yalnız kategori** — KVKK md. 6 tasarımı aynen) ·
`ProctorAssignment`/`ProctorExemption` (U2) · `QuestionDocument` + `BookletRun`
· `ExamCalendar` + `ExamCalendarEntry` + `ExamTrackItem/Mark` (F6).
`ExamRoomGroup` (derslik kümesi Sabah/Öğle — `ExamRoom.group` FK, TEK üyelik;
`block` ALANINDAN AYRI: blok evraka basılır, küme basılmaz) ·
`PlacementRule` BEŞ tipli (BELIRLI_KOLTUK eklendi) + koltuk koordinatı
(`target_desk_row/col/slot` — `seat_no` DEĞİL) + `seat_preference` (ön/arka,
odak = öğretmen masası) + `solo_desk` (sıra tek başına; kapasite azalır) ·
`ExamCalendarEntry.authority` (SCHOOL/MINISTRY/PROVINCIAL/DISTRICT — sınavı
hazırlayan makam; teklik kısıtına GİRMEZ) · `ExamCalendar.footnote_text`
(düzenlenebilir dipnot, varsayılandan kopyalanır) + `signatory_departments`
(M2M → `okul.SubjectDepartment`) · `ExamCalendarEntry.participant_type` +
`section_ids` (LEVEL/SECTIONS — `ExamSessionCourse` ile **birebir aynı kalıp**;
31.08.2026 K19). Girdinin `level`'ı zorunlu ve teklik anahtarının parçası
olduğundan yön oturum tarafının TERSİDİR: seviye verilir, şubeler ona karşı
denetlenir. Şube kümesi kimliği girdiye YAZILMAZ — seçim anında somut şube
pk listesine açılır (§10 kümeler invariantı). `IepStudent` (BEP kapsamındaki
öğrenciler — YALNIZ üyelik: `student_ref`*) · `IndividualQuestionDocument`
(oturumda bireysel soru dosyası: `session` + `student_ref`* + dosya + puan
bölümü; satırın varlığı seçimdir) · `ExamSession.individual_changed_at`
(kitapçık bayatlık damgası) — 20.09.2026, §9 "BEP…"; ikisinde de öğrenci bağı
FK DEĞİL şifreli metindir ve satırlar KATI silinir.

(*) işaretli alanlar şifrelenir — bkz. §5.

**Motor sözleşmeleri (aynen korunur):**
- Çakışma birimi `(course, level)`; anahtar `"<course_id>:<level>"`, ortak
  kitapçıkta `"<course_id>:*"`. Şube kısıt DEĞİL; motor yalnız grup anahtarı görür.
- **Şube dağılımı (25.10.2026, kullanıcı isteği):** Faz 0 şubeyi salonlara BÜTÜN
  paketler (OYS Tur 243 talep 6 — tekrarlanan sınavlarda düzey genelinde
  "kaynaşma" riski; yan kazancı kâğıdın şube şube kolay ayrılması). Karışım
  isteyen okul için seçimlik kip: "Şubeler salonlara dağıtılır" — şube mevcudu
  grubun salon kotalarına oranla bölünür (`engine._spread_section_chunks`).
  Kullanıcı kararları: ayar okul varsayılanı + oturumda (ayrışma kuralının
  düzeni), varsayılan "bir arada" (güncelleyen okulun dağıtımı değişmez). Yalnız
  üçüncü kademe değişir; kotalar, kelebek fizibilitesi ve determinizm aynıdır.
  R8 seçimin adını basar.
- Sert kısıt: aynı gruptan iki öğrenci **aynı masada** oturamaz — denetim
  `(desk_row, desk_col)` kimliğinden, mesafeden değil. Katı mod 1. halkayı
  (Chebyshev ≤ 1) serte çevirir.
- Determinizm: aynı seed → aynı sonuç (aynı motor sürümünde; ders satırı ve salon
  seçim sırasından bağımsız, §2.4 eki); seed yoksa üretilip
  `distribution_params.seed`'e yazılır ve R8'de basılır.
- **Ceza demeti (31.08.2026, K18):** `_pair_penalty` LEKSİKOGRAFİK ikili döner
  `(birincil, ikincil)`. Birincil bugünkü skalerin BİT BİT aynısıdır (aynı sıra
  = ∞ sert kısıt); ikincil yalnız komşu çiftlerde çiftin ODAĞA (öğretmen masası,
  `layout.reference_cell`) uzaklığıdır. İkincil ancak birincil TAM EŞİTKEN karar
  verir. İki taraf da ∞ iken eşitlik ikincile düşer ve ∞ ihlal saymadığı için eski
  yolda ihlal sayısı artabilir; ihlalin sayıldığı yol sayılı yoldur (06.11.2026 eki).
  Yeni rng çekilişi yoktur; determinizm korunur.
- Çift denetim: motorun her çıktısı **bağımsız `validator.py`**'den geçer;
  onay ihlal=0'da doğrudan verilir, ihlalli yerleşimde yalnız idarenin AÇIK
  kabulüyle (31.10.2026'ya kadar "onay yalnız ihlal=0 ise" idi — aşağıdaki not).
- **Onay kapısı (31.10.2026, saha bulgusu + kullanıcı kararı):** "Onay yalnız
  ihlal=0" OYS'den aynen taşınmıştı; keşifteki gerekçesi "sessiz onay mevzuat
  riski"ydi (kelebek düzeni kanonik mevzuatta yoktur, dönemlik kılavuzlardan
  gelir). Sahada sınıf düzeyleri ya da derslerin mevcutları dengesiz olduğunda
  komşuluk ihlali matematiksel olarak kaçınılmazdı (`engine.butterfly_fit.deficit`)
  ve oturum HİÇ onaylanamıyordu; kullanıcı "yerleştirilmeyen öğrenci yoksa uyar,
  isterse onaylasın" dedi. Kural artık şudur: kelebek komşuluğu ihlali onay
  penceresinde listelenir, onay ayrı bir kutu işaretiyle (`accept_violations`)
  verilir, ihlal sayısı `approved_violation_count`a yazılır ve R8 "idarenin
  kararıyla onaylanmıştır" basar — sessiz onay yine yoktur, karar kayıtlıdır.
  Kabulle de geçilemeyenler doğrulayıcının `blocking_violations` listesidir
  (kayıt bütünlüğü + kız/erkek ayrışması — K3 kararı korundu; ayrışma ihlalinin
  satırı 06.11.2026'dan beri yalnız kuralın adı + konumdur, okul numarası ve
  cinsiyet sözcüğü taşımaz) ve yerleşimde koltuğu olmayan
  katılımcı. Kapasite yetmezse motor dağıtımı reddeder; koltuksuz katılımcı pratikte
  dağıtımdan sonra değişen listeden doğar (`placement_drift.added`). Motorun "koltuk
  bulamadı" dalı savunmadır: 04.11.2026'da 1.902'si tam dolu 6.000 rastgele dağıtımda
  tetiklenmedi, tetiklense de aynı sayım yakalar. Bu denetim eskiden onayda HİÇ yoktu
  (ihlalsiz oturum koltuksuz öğrenciyle onaylanabiliyordu); yoklaması alınmış oturumda
  uygulanmaz, çünkü o yerleşim yeniden dağıtılamaz ve kapı onayı kalıcı kilitlerdi.
  R8 onay dayanağı olduğu için motorun sıra başına "kaçınılmaz oldu" satırları D
  bölümüne basılmaz: ihlalin dağıtım anındaki kopyasıydılar, raporu ikiye katlıyor ve
  "kural ihlali değildir" başlığıyla çelişiyorlardı (04.11.2026, 12 ihlalli vaka).

---

## 5. Şifreleme tasarımı (U3 — kullanıcı kararı)

DD'nin kanıtlı katmanı taşınır: `shared/crypto.py` (Fernet + Argon2id) +
`app_password` servisi (etkinleştir/kaldır/kurtarma anahtarı) + FE
`GuvenlikKapisi` + "Şimdi kilitle".

- **Şifrelenen alanlar:** `Student.first_name/last_name`,
  `Personnel.first_name/last_name`, `StudentPhoto.image` (19.09.2026 —
  fotoğraf addan daha tanıtıcıdır) ve **tüm SNAPSHOT kopyaları**
  (`SeatAssignment.full_name`, `ExamAttendanceRecord`, `ProctorAssignment.teacher_name`).
  Kaynak şifreli olup snapshot düz kalsaydı şifreleme anlamsızlaşırdı.
  Fotoğrafın snapshot'ı YOKTUR: evrak basılırken canlı kayıttan okunur;
  arşiv evrakının yeniden basımında silinmiş fotoğraf yerine boş kutu çıkar
  (KVKK: ayrılan öğrencinin fotoğrafı saklanmaz).
- **Şifreli ÖĞRENCİ BAĞI (20.09.2026 — BEP):** `IepStudent.student_ref` ve
  `IndividualQuestionDocument.student_ref` FK değil, öğrenci pk'sini taşıyan
  `EncryptedCharField`'dır. Gerekçe aşağıdaki "açık kalanlar" satırının ters
  yüzüdür: okul no ve şube açık olduğu için düz FK, ad şifreli olsa bile "şu
  numaralı öğrenci BEP kapsamında" bilgisini açıkta bırakırdı. Bedeli: teklik,
  süzme ve öksüz kayıt temizliği Python'dadır (`services_individual`), FK
  bütünlüğü yoktur; çözülemeyen bağ (kilitli kasa, yarım geçiş) ATLANIR ve asla
  silinmez. Kullanıcı kararı: parola bu özellik için zorunlu değildir — kapalıyken
  bağ düz saklanır ve arayüz uyarır (§9 "BEP…" paragrafı, KVKK md. 6/4).
- **Açık kalanlar:** okul no, sınıf/şube, koltuk/salon/grup düzeni (ad
  olmadan takma-adlıdır; motor, sıralama ve teklik bunlara dayanır).
- **Bedeller (bilinçli kabul):** ad temelli arama/sıralama/teklik DB'de
  çalışmaz → Python tarafında (~600-1000 kayıt; DD F5-D5 dersi: selector
  dolambacı baştan kurulur, migration acısı yaşanmaz — alanlar **doğuştan**
  `EncryptedCharField`). Parola süreç ömrünce bellekte (DD kabulü); boşta
  kilit yok, kilitleme = kapatma veya "Kilitle".
- **Yedek:** parola etkinken X25519 şifreli `.ksbak`; parolasızken düz
  `.ksbak`. Her iki kipte de günlük yedek **alınır** (K9 düzeltmesi).
- **"Parola kurulu mu?" tek dosyaya bağlı değildir (24.09.2026 sertleştirme).**
  Cevap: güvenlik dosyası (`guvenlik.json`) VAR **ya da** DB'deki anahtar parmak
  izi (`SchoolConfig.app_password_hash`) DOLU. Parolasız kip ikisinin de
  yokluğudur. Parmak izi dolu + dosya yok ya da kullanılamıyor = **güvenlik
  dosyası kayıp** kilidi: kapı veri uçlarını 423 `guvenlik_dosyasi_kayip` ile
  keser, yalnız durum / yedek listesi / yedekten geri yükleme açıktır; `enable()`
  reddeder; geri yükleme dosyayı yedeğin kurtarma başlığından yeniden yazar.
  Dosya kullanılamıyor AMA parmak izi boşsa (korunan satır yok) dosya arşivlenip
  parolasız kipe dönülebilir. "Kullanılabilir güvenlik dosyası" kuralı TEKTİR
  (`desktop.backup_crypto.is_usable_security_state`); masaüstü yedek katmanı da
  aynı kuralla kip belirler, başlığı kullanılamayan yedek almaz ve o gün
  rotasyon koşmaz. Şifreli alan parola kuruluyken anahtarsız YAZMAZ
  (`KeyMissingError` → 423); parolasız kipte düz yazım sürer. Şifreleme
  geçişinin sonunda WAL sıfırlanır ve VACUUM koşar, bağlantılar `secure_delete`
  ile açılır: eski düz sürüm boş sayfalarda kalmaz.
- **Kurtarma anahtarını yenileme (görev devri, 24.09.2026).** Parola değişimi
  yalnız parola sarmalını yeniler; kurtarma anahtarı ayrı işlemle yenilenir
  (Ayarlar → Güvenlik, parola ister). Aynı DEK yeni anahtar + yeni tuzla
  sarmalanır, önceki dosya `guvenlik-arsiv-<damga>.json` olarak KOPYALANIR.
  DEK değişmediği için yenilemeden önceki yedekler ve arşiv dosyası eski
  anahtarla açılmaya devam eder — arayüz ve kılavuz bunu açıkça söyler; tam
  iptal DEK'in yeniden üretilmesini (tüm satırların yeniden şifrelenmesi + yeni
  yedek anahtarı) gerektirir ve yapılmadı.
- **Cinsiyet (20.09.2026 kullanıcı kararı — bu maddenin TEK istisnası).**
  `Student.gender` ("K"/"E"/boş) e-Okul sınıf listesindeki "Cinsiyeti"
  sütunundan KENDİLİĞİNDEN okunur ve YALNIZ kız/erkek ayrışması yerleştirme
  kuralının girdisidir. Kullanıcının gerekçesi: veri zaten okulun e-Okul'da
  işlediği veridir, hiçbir yerde yayınlanmaz, yalnız yerel cihazda ve hizmet
  gereği işlenir. Veri minimizasyonu için önerilen ŞUBE bazlı işaretleme
  "kullanıcıya ek iş çıkarmayalım" gerekçesiyle REDDEDİLDİ. Ölçülülük (KVKK
  md. 4/2-ç) şu kısıtlarla sağlanır ve hepsi KORUMA TESTİYLE sabittir: alan
  adlar gibi ŞİFRELİ (`EncryptedCharField`), hiçbir evraka / dışa aktarıma /
  kitapçığa basılmaz, öğrenci listesinde sütun yoktur, ekranda rozet yoktur,
  liste API yanıtı alanı taşımaz (kart detay ucundan okur), R8'e KURALIN ADI girer
  (ihlal satırı da kuralın adı + konumdur, okul numarası taşımaz; oturma planıyla
  okunursa o sıradaki iki öğrencinin farklı cinsiyette olduğu anlaşılabilir, bu
  yüzden "eşleme kalktı" denmez), uyarı metinleri yalnız SAYI söyler, öğrenci
  ayrılınca/silinince kayıtla birlikte gider. Motor ve doğrulayıcı cinsiyeti
  BİLMEZ: soyut `separation_key` görürler.
- TCKN, veli, sağlık serbest metni **hiç toplanmaz** — en iyi KVKK önlemi
  veriyi hiç edinmemektir; şifreleme buna ek katmandır.

---

## 6. e-Okul içe aktarma planı

- **Öğrenci:** e-Okul sınıf/okul listesi **veya pano yapıştırma** → aynı
  `rows` matrisi (DD `read_sheet`/`text_to_grid`). Kritik sütunlar:
  sınıf/şube + okul no + ad-soyad (TCKN'siz). Fuzzy TR sütun eşleme (sinonim
  sıralaması kritik), başlık ilk 10 satırda aranır; `normalize_class_section`
  ("10/A", "10-A", "10 A") — **seviye aralığı okul türünden parametrik** (U4).
- **Öğretmen:** e-Okul/MEBBİS personel listesi (dosya/pano; e-Okul personel
  PDF'inde TCKN/e-posta yok — zaten toplamıyoruz). Upsert anahtarı normalize
  ad-soyad (DD kabulü, ≤100 personel).
- **Gerçek e-Okul biçimi (30.08.2026 düzeltmesi, F1 varsayımının revizyonu):**
  e-Okul'un "Excel" düğmesi `.xlsx` DEĞİL, **Excel 97-2003 (.xls / BIFF8)**
  üretir ve dosya BÜYÜK harfli `.XLS` uzantısıyla iner — openpyxl bu kabı hiç
  açmaz, bu yüzden `xlrd` eklendi ve `read_sheet` kap imzasına göre yol seçer.
  Ayrıca **sınıf listesi (OOG01001R020) düz tablo değildir:** tek sayfada şube
  şube bloklar hâlinde gelir ve **sınıf/şube için sütun yoktur** — bilgi yalnız
  blok başlığındadır (`AL - 10. Sınıf / A Şubesi …`). Blokları düzleştirip
  sentetik "Sınıf/Şube" sütunu yazan, sayaç dipnotlarını boşaltan önişleyici:
  `apps/okul/eokul.py` (satır numaraları korunur — uyarılar Excel'deki satırla
  aynı kalsın). **Şube harfi ASCII'ye KATLANMAZ:** e-Okul şubeleri Türk
  alfabesi sırasıyla açar, yani aynı okulda hem `10/I` hem `10/İ` bulunur;
  katlama iki sınıfı tek şubeye çökertirdi (`normalize.tr_upper`).
- **Desen:** dry-run (atomic + `set_rollback`) → rapor (`ImportIssue`
  satır/alan/sorun/maskeli değer) → kullanıcı raporu gördükten sonra "Aktar";
  sha256 idempotency **uyarısı**; "boş hücre mevcut veriyi silmez";
  created/updated/unchanged ayrı sayılır.
- **İndirilebilir şablonlar:** başlık + örnek satır + yönerge sayfası
  (OYS'nin zengin şablonuyla DD minimalizminin ortası).
- Import sonrası görülen `(level, section)` çiftleri **şube kataloğu tohumu**
  olur (salon-şube eşleme ve R2k için).
- e-Okul PDF parser'ları (OOG01001R070, OOK01001R1) v1'de **alınmaz**; teknik
  borca yazılır (pypdf glif/bitişme riskleri OYS kodunda belgeli).
- **Tek istisna — OOK10002R010 Seçmeli Ders Öğrencileri (19.09.2026, §7.3):**
  *Öğrenci Seçmeli Derslerini Belirle → Raporlar* altındaki bu raporun Excel
  ihracı ders adı bantlarını DÜŞÜRÜR (Crystal "yalnız veri" çıktısı: satırlar
  gelir, hangi derse ait oldukları gelmez), yani Excel yolu yoktur. PDF okunur
  (`apps/dersler/enrollment_import.py`): ders başlığı + satırdan YALNIZ okul no
  ve sınıf/şube alınır, ad hiç ayrıştırılmaz. Glif riski gerçek raporla
  ölçüldü: 25 ders grubu, 8.385 satır aynı raporun Excel ihracıyla birebir.
  Desen öğrenci aktarımıyla aynıdır (önizle → rapor → aktar, `ImportRun`
  `ELECTIVES`, sha256 uyarısı); sorunlar sayfa/satır + okul no ile raporlanır.
- **Öğrenci fotoğrafları — OOG01001R080 (19.09.2026, kullanıcı isteği):**
  e-Okul bu fotoğraflı listeyi **sınıf düzeyi başına** verir; her düzeyin
  dosyası ayrı aktarılır. **Excel yolu seçildi, PDF değil:** `.XLS` (BIFF8)
  içinde fotoğraflar çalışma kitabının OfficeArt görsel deposundadır
  (MSODRAWINGGROUP → FBSE, gömülü JPEG/PNG), sayfadaki her şekil görsel
  sırasını ve hücre çapasını taşır; okul no çapanın ALTINDAKİ hücrenin sonundaki
  sayıdır (`apps/okul/eokul_foto.py`). Kayıt eşleşmesi okul numarasıyla,
  öğrenci aktarımından gelen kayda yapılır — Excel'in başlığında yalnız ilk
  şubenin adı bulunması sorun olmaz. PDF'te fotoğraf ile adın bağı yalnız sayfa
  KONUMUNDAN kurulabilirdi (kırılgan); PDF yolu yazılmadı. Gerçek raporla
  ölçüldü: 430 öğrenci hücresi (6'sında "fotoğraf yok" simgesi), 430 farklı
  okul no, etiketsiz 1 logo.
  Kurallar: (1) görsel Pillow'la YENİDEN KODLANIR (EXIF/meta atılır, ≤240×320,
  JPEG); (2) birden çok şeklin paylaştığı görsel ve DIB/metafile "fotoğraf yok"
  simgesidir — yer tutucu sayılır, kayıtlı fotoğrafı silmez; (3) **mükerrer
  yükleme** (kullanıcı kararı): aynı fotoğraf (sha256) sessiz geçer, kayıtlı
  fotoğrafı FARKLI öğrenci önizlemede sayılıp okul no · şube ile listelenir ve
  idareci `keep`/`replace` seçer; (4) desen öğrenci aktarımıyla aynıdır
  (önizle → rapor → aktar, `ImportRun` `PHOTOS`, sha256 uyarısı). Saklama
  kararı (kullanıcı): veritabanında, yedeğe girer, parola açıkken şifreli
  (§5); ayrılan öğrencinin fotoğrafı silinir; Kişiler ekranında "Tüm
  fotoğrafları sil". Tüketiciler: R1 fotoğraflı oturma planı (§9) ve oturum
  detayındaki Yoklama planı.

## 7. MEB ders havuzu planı

- Gömülü veri: [data/ders-cizelgeleri/](../../data/ders-cizelgeleri/) —
  okul türü başına **program dosyaları** (`<program_key>.md`; 03.09.2026'da
  15 dosya: AL, Fen, SBL ve hazırlık varyantları, AİHL (+program/proje),
  GSL dört bölüm, Spor (+tematik), MTAL ortak dersler; 19.09.2026'da AİHL
  program/proje dosyası B grubundaki yedi programa bölündü, AİHL Fen ve Sosyal
  Bilimler programı ile Spor'un 2026 nesli (+tematik) eklendi → 24 dosya; okul
  program/proje dosyalarından yalnız uyguladığını işaretler) +
  `ders-adi-takma-adlari.md` (~55 takma ad). Eski birleşik
  `anadolu-lisesi-2025-2026.md` ve OYS'den kopyalanan `cerceveler/` (KS'de
  hiç tüketilmeyen saat matrisleri) kaldırıldı — bkz. §7.2.
- Parser'lar saf ve aynen taşınır: `catalog_parser`, `curriculum_parser`,
  normalize yardımcıları (`_match_key`, `titlecase_tr`,
  `repair_truncated_course_name` — çıplak `.upper()/.lower()` TR'de yasak).
- Çizelge tablosunun **isteğe bağlı 4. sütunu "Sınav"**: `YAZILI` / `UYGULAMA` /
  `YOK`. Sütun yoksa veya hücre boşsa `YAZILI` sayılır — üç sütunlu dosyalar
  (elle yazılmış eski çizelgeler) değişmeden çözülür.
  Tanınmayan etiket satırı, mevcut hata kalıbındaki gibi, `errors`'a düşürür ve
  satır atlanır.
- İlk açılışta idempotent tohum; UI: ders havuzu sayfası (liste + elle ekle +
  **düzenle** + pasifleştir + mükerrer tespiti/birleştirme
  `consolidate_duplicate_course`). Liste "Sınav" sütununu gösterir; sınav
  biçimi ders bazında değiştirilebilir (§7.1).
- Yeni okul türü = yeni md dosyası + `program_key` (+ `okul.SchoolType`'a bir
  satır); kod değişikliği gerekmez (U4 altyapı şartı).

### 7.2 Okul türü çizelgeleri ve kademeli dönüşüm (03.09.2026)

**Sorun (kullanıcı bulgusu).** Hazırlıksız bir Anadolu Lisesi'nde ders havuzu
"Hazırlık, 9. Sınıf, …" etiketleri gösteriyordu: gömülü tek dosya AL ile
"Hazırlık Sınıfı Bulunan AL" çizelgelerinin birleşimiydi ve tohum okulun
yapılandırmasına bakmıyordu. Aynı kökten iki eksik daha: diğer ortaöğretim
türlerinin çizelgesi yoktu (TB2) ve okul türü dönüşümündeki "kademeli"
uygulama (yeni çizelge 9'dan başlar, üst sınıflar eskide kalır) hiç
modellenmemişti — oysa MTAL'de 2026-2027'de üç nesil (2023/40, 2024/41,
2026/85) aynı anda yürürlüktedir, GSL/Spor 2025 çizelgeleri de ortak dersleri
hazırlık-9-10'dan başlatır.

**Karar.**

1. **Program dosyası = TTK çizelgesi.** Her çizelge ayrı `.md` (meta bloğu:
   `program_key`, `okul_turu` (virgülle çoklu — ÇPAL, AL/MTAL/AİHL dosyalarını
   paylaşır), `hazirlik`, `bolum`, `varsayilan`, `kaynak`, `yururluk`,
   `kademeli`, `kademeli_ilk_seviyeler`, `secmeli_kademeli`). Yürürlük kuralı
   dosyada yaşar; `CatalogProgram.covers(seviye, yıl, tür)` üç kalıbı tek
   kuralla verir (kademesiz · ortak kademeli/seçmeli hemen · tümü kademeli).
2. **Seviye ataması** (`catalog.default_assignment`): okul türü + hazırlık +
   aktif ders yılı → her seviyede hangi program(lar). Aynı bölüm grubunda
   birden çok nesil varsa (seviye, tür) için EN YENİ kapsayan nesil; hiçbiri
   kapsamıyorsa yürürlüğü BAŞLAMIŞ en yeni program yedek + UYARI (aktarılmamış
   önceki nesil; henüz başlamamış çizelge geçmiş yıla yedek olmaz).
   `SchoolConfig.level_programs` (`{"9": ["fen-lisesi-2025"]}`) seviye bazında
   ezer: kademeli tür dönüşümü, çok programlı okul, bölümlü GSL'de bulunmayan
   bölümü bırakma. Boş sözlük = varsayılan. **19.09.2026 eki (TTK 02.09.2026/
   102-103, Spor):** aynı çizelgenin yeni kararı YENİ program dosyasıdır; eski
   dosya geçmiş yıl için kalır. Açık atama yürürlük süzgecinden geçmediğinden
   yeni nesle kendiliğinden GEÇMEZ — aynı bölüm grubu + hazırlık varyantında
   daha yeni bir nesil o seviyenin ortak derslerini kapsıyorsa plan UYARIR
   (`catalog._superseded_by`), atamaya dokunmaz: atama idari karardır, sessiz
   düzeltme de sessiz düşme kadar yanlıştır. OYS'nin
   `CurriculumFramework/Entry/Assignment` üçlüsü (ADR-0037) ALINMADI: KS'de
   haftalık saat ve ders programı yok; dosya + JSON alanı yeter.
3. **Birleştirme** (`catalog.effective_rows`): ad → seviye birleşimi; tür
   çatışmasında SEÇMELİ (havuz otomatik doldurması eksik doldurur, idareci
   ekler), sınav biçiminde YOK > UYGULAMA > YAZILI. Aynı çizelgede hem ortak hem
   seçmeli olan ders tek kayıttır: ortak bölümü lise seviyesindeyse ORTAK +
   birleşim (Fen BTY 9-10), yalnız hazırlıkta ortaksa SEÇMELİ (AL BTY) — dosya
   notlarında gerekçelenir.
4. **Senkron** (`services.sync_catalog` + `ensure_catalog_synced`): etkin
   satırlar upsert; çizelge dışı kalan MEB dersi `is_active=False +
   catalog_excluded=True`; geri girerse yalnız bayraklı kayıt açılır (idari
   pasif korunur, K5). Tetik DAMGA'dır (`catalog_stamp` = yapılandırma + yıl +
   dosya özetleri): ilk kurulum, ayar kaydı, kurulum tamamlama, ders yılı
   aktivasyonu, ders listesi açılışı ve **sürümle gelen yeni dosya** aynı
   yoldan iner — 0003 tarzı veri göçü artık gerekmez. Türün hiç dosyası yoksa
   dokunulmaz (uyarı).
5. **Arayüz:** okul türü seçici `GET /setup/school-types/` (veri olmayan tür
   "çizelge verisi yok" ekiyle); kurulum 1. adımı ve Ayarlar → Okul bilgileri
   ortak `CizelgeAtamaMatrisi` bileşenini kullanır — plan `GET
   /courses/catalog-status/` önizlemesiyle (kaydedilmemiş seçim), "Seviye
   bazında özelleştir" program × seviye matrisi açar. Ders havuzu ekranı
   yürürlükteki çizelgeyi dayanağıyla (TTK karar tarih/sayı) ve uyarıları
   basar; "Çizelgeyi yeniden uygula" zorla senkron; çizelge dışı ders "Çizelge
   dışı" rozetiyle idari pasiften ayrılır.

**Kaynak usulü (evrakmotoru ile aynı).** Resmî PDF (ttkb.meb.gov.tr /
meslek.meb.gov.tr) `data/raw/` altında (git dışı); `pypdf` düzen kipi (MTAL
ÇÖP'lerinde döndürülmüş tablo için `orientations`) → `scripts/
cizelge_metninden_tablo.py` taslağı → satır satır teyit → dosya + kürasyon
notu + dayanak. AL çizelgesi evrakmotoru korpusundaki kanonik aktarımla
karşılaştırıldı: 9-12 satırları birebir doğru çıktı; kullanıcının şüphesi
(yanlış çizelge) doğrulanmadı, sorun tohumun yapılandırmaya bakmamasıydı.
Kürasyon düzeltmesi: "Hedef Temelli Destek Eğitimi" `YOK` (kararın
AÇIKLAMALAR bölümü: "Ders notla değerlendirilmez").

**Bilinçli boşluklar** (TB2): GSL önceki nesil çizelgeleri (2026-2027'de
yalnız 12. sınıf ortak dersleri; uyarıyla yedek — Spor'da bu boşluk 19.09.2026'da
TTK 2026/102-103 ile kapandı), MTAL seçmeli tablosu ve hazırlıklı MTAL (resmî
PDF taranmış görüntü), MTAL alan/dal meslek dersleri (56 alan — okul elle
ekler), ÖP Fen/SBL (2025/24-25; SBL nüshası "TASLAK"), ÖP hazırlıklı Anadolu
Lisesi (2026/104 — yalnız protokollü proje okulları).

### 7.1 Sınav biçimi (`exam_mode`) ve havuz doldurmanın daralması (31.08.2026, K19)

**Sorun (saha geri bildirimi).** Takvim havuzu "Katalogdan Doldur" ile aktif
kataloğun TAMAMINI (19 ortak + 45 seçmeli satır) okulun öğrencisi olan her
seviyeye açıyordu: ölçülen **169 (ders, seviye) çifti**. İdareci gerçekte sınav
yapılacak ~30 girdi kalana dek satırları tek tek siliyor; tek tek ekleme
(autocomplete) yolu da aynı derecede yavaş kalıyordu. Havuza sınavı hiç olmayan
ders (Rehberlik ve Yönlendirme) ve uygulama sınavı yapılan dersler (Beden
Eğitimi ve Spor, Görsel Sanatlar/Müzik, Spor Eğitimi, Sanat Eğitimi) de
giriyordu.

**Karar.**

1. `Course.exam_mode`: `WRITTEN` (Yazılı, varsayılan) / `PRACTICE` (Uygulama) /
   `NONE` (Sınav yok). Kaynak çizelgenin "Sınav" sütunu (yukarıdaki madde).
2. `fill_calendar_pool` yalnız **ORTAK + YAZILI** dersleri çeker
   (`taught_course_levels(course_types=[COMMON], exam_modes=[WRITTEN])`).
   Ölçülen etki: 169 → **33 girdi** (hazırlıksız, 9-12 öğrencili okul).
   Dönüş sözlüğünün şekli değişmez (`created/existed/skipped/total_pairs`).
3. Seçmeliler ayrı akıştan gelir: seviye sekmeli seçim diyaloğu
   (`elective-options` ucu, ders adları TR sıralı) + tek çağrılık toplu ekleme
   (`bulk-entries`). Havuzda olan ders işaretli ve kilitli görünür; reddedilen
   kalem sessizce düşmez, `skipped` nedeniyle raporlanır.
4. Takvim girdisi **katılımcı kapsamı** kazanır (`participant_type` +
   `section_ids`): "Seviye geneli" varsayılan, "Şube seç" seçeneğinde şube
   kümesi çipleri kümeyi somut şube listesine AÇAR. Dayanak YUSY md. 5/1-b —
   okul geneli ortak yazılı sınavlar aynı sınıf düzeyinde birden çok şubesi
   bulunan okullarda ortak yapılır; yalnız bir-iki şubenin aldığı seçmelide
   kapsam doğal olarak dardır.
5. Takvim yaratılırken (yalnız tur 1 ve 2) havuz **kendiliğinden tohumlanır**;
   tohum hatası takvim yaratılmasını ASLA düşürmez. Tur 3 havuzu elle
   doldurulur (YUSY md. 5/1-c: üçüncü sınav il sınıf/alan zümresi kararına
   bağlıdır — otomatik varsayım yapılamaz).
6. Elle ekleme formu KALIR ve kenar durumların yoludur: uygulama sınavı,
   "kelebek değil" ve üst makam sınavı girdileri oradan eklenir. Seçilen dersin
   `exam_mode`'u UYGULAMA ise formun "Tür" alanı kendiliğinden Uygulama'ya
   gelir (iki alan ayrı kalır: `exam_mode` dersin niteliği, `ExamKind` o
   girdinin türüdür).

**Sınıflamanın statüsü — mevzuat değil kürasyon.** Mevzuat hangi dersin yazılı,
hangisinin uygulamalı sınavla ölçüleceğini ders ders saymaz; ÖDY
md. 5/1-ı ile YUSY md. 5/1-ğ yalnız Türkçe/Türk dili ve edebiyatı ve yabancı
dil derslerinde yazılı + uygulamalı iki aşamayı zorunlu kılar. Bu yüzden
`exam_mode` bir **çizelge kürasyonudur**: varsayılanı yaygın okul pratiğidir ve
idareci Ders Havuzu ekranından ders bazında değiştirebilir. "Rehberlik ve
Yönlendirme" satırı kataloğa sınav için değil ders programı doğrulaması için
girmiştir (çizelge kürasyon notu, Tur 362) → `NONE`.

**Alternatifler ve neden reddedildi.**

- *(a) Bugünkü hâl — her şeyi doldur, idareci silsin.* Ölçülen yük ~135 satır
  silme; kullanıcı bunu "çok uzun sürüyor, deneyimi zayıflatıyor" diye bildirdi.
  Reddedildi.
- *(b) Ders programı / ders kayıt verisinden türetmek (OYS'nin kaynağı).* KS'de
  ne ders programı ne de ders kaydı verisi var (B6 ve B8 sapmaları, TB4) —
  türetilecek veri yok. Reddedildi.
- *(c) Seçmelileri de otomatik doldurup kapsamı sonradan daraltmak.* Bir
  seçmelinin hangi seviyede fiilen açıldığı okul kararıdır; katalog bunu
  bilmez — otomatik doldurma (a)'nın seçmeli hâline dönerdi. Reddedildi.
- *(ç) `ExamKind.PRACTICE`'i ders niteliği olarak yeniden kullanmak.* İkisi
  ayrı kavram: `ExamKind` bir takvim girdisinin türü, `exam_mode` dersin
  niteliğidir; birleştirmek "bu ders bu kez uygulamalı sınandı" kaydını
  imkânsız kılardı. Reddedildi — iki enum ayrı durur.

**Sonuçlar.**

- `exam_mode` MEB kaynağının kazandığı **çizelge verisidir**: import'ta
  `levels`/`course_type` gibi ezilir. `is_active` ise bilinçle korunur — o idari
  karardır (K5). İkisi karıştırılmamalı; kod bunu yorumla söylemelidir.
- Kapsam **kümeler invariantına tabidir**: girdi yalnız LEVEL/SECTIONS tutar,
  küme kimliği tutmaz (§10) — üçüncü bir katılımcı tipi eklenmez (TB7 kesimi
  takvim tarafında da geçerlidir).
- Mevcut kurulumlar için **veri göçü şarttır**: `ensure_meb_catalog` tek bir
  `MEB_CATALOG` kaydı varsa hiçbir dosyayı okumadan döner, yani çizelgeye sütun
  eklemek yalnız sıfırdan kurulan makineleri etkiler. Göç ada göre (normalize
  eşleştirmeyle) sınıflar; geri alma `noop` — idarecinin elle verdiği değerler
  silinmesin diye.
- Günlük sınav yükü hesabı **gevşetilmez**: kapsam verisi geldi diye
  `_daily_exam_load`'un "kayıt verisi olmayan ders seviyenin tamamını kapsar"
  konservatif düşüşü kaldırılmaz (risk #4, TB10).

### 7.3 Seçmeli ders öğrenci listesi — "şubenin bir kısmı" (19.09.2026)

**Bağlam.** Şube kapsamı (`CourseSectionOffering`) "bu seçmeliyi hangi şubeler
alıyor"u söyler, "şubedeki hangi öğrenciler"i söylemez. Din öğretimi
seçmelilerinde tipik durum: 9/A ve 9/B'de bir grup Kur'an-ı Kerim, kalanı
Peygamberimizin Hayatı. İki ders de iki şubeyi kapsam gösterince katılımcı
çözümü her öğrenciyi iki derse yazıyor, oturum çakışmayla kilitleniyor, soru
kitapçığı yanlış derse basılıyor ve takvim iki sınavı aynı saate koymayı
reddediyordu.

**Karar.** Kural ŞUBE BAZINDADIR: (ders, ders yılı, şube) için
`dersler.CourseEnrollment` satırı varsa o şubeden YALNIZ listedeki öğrenciler
dersi alır; satır yoksa şubenin tamamı alır (bugünkü davranış — veri girmeyen
okulda hiçbir şey değişmez). Liste kaynağı e-Okul OOK10002R010 PDF'idir (§6)
ya da şube penceresindeki elle seçici; seçicinin "işaretlenmeyenleri şu derse
yaz" seçeneği tamamlayıcı dersin listesini aynı işlemde yazar.

- **Katılımcı çözümü** (`participants._resolve_sections`) SECTIONS
  satırında şube kadrosunu listeyle süzer; listedeki ama şubeden ayrılmış
  öğrenci SAYIyla uyarılır (ad yok). LEVEL satırı listeyi UYGULAMAZ ama
  listenin varlığını uyarır — "Sınıf düzeyinin tamamı" açık bir seçimdir.
- **Takvim sert kısıtı** (`_scope_overlaps`) ortak şubede soruyu öğrenciye
  indirir: iki ders de o şubede listeliyse kesişim liste kesişimidir; biri
  listesizse şube "tamamı" sayılır ve kesişir. Ret metni kaç öğrencinin iki
  dersi birden aldığını söyler.
- **Günlük sınav yükü** (TB10) listeye yalnız TAM olduğunda güvenir:
  `course_level_student_ids` dersin o seviyedeki BÜTÜN kapsam şubelerinde liste
  varken küme döner; tek şube listesizse boş (bilinmiyor) → ders seviyenin
  tamamının yüküne eklenir. Risk #4 korunur.
- **Yerleşim sapması:** dağıtılmış/onaylı oturumda yerleşim snapshot'ı
  (`SeatAssignment.student_id` + `conflict_group`) güncel çözümle karşılaştırılır
  (`participants.placement_drift`); fark varsa oturum sayfası "yeniden dağıtın"
  bandı gösterir. Yerleşim sessizce değiştirilmez (snapshot deseni).

**Alternatifler ve neden reddedildi.**

- *(a) OYS'nin `ParticipantType.GROUPS` + şube-içi grup modeli (TB7).* Grup
  bir ara kavramdır: idareci önce grup kurar, sonra öğrenci atar, sonra oturumda
  grubu seçer. e-Okul veriyi zaten (ders → öğrenci) biçiminde verir; ara model
  eşlemeyi iki kez yaptırırdı. Takvim girdisi için "ÜÇÜNCÜ TİP YOK" kuralı da
  yeni bir katılımcı tipini dışlar. Reddedildi.
- *(b) Listeyi oturum dersine (`ExamSessionCourse`) yazmak.* Her sınavda
  yeniden girilirdi; dört takvim ve her oturum aynı bilgiyi ister. Kaynak ders
  havuzudur — kapsam kararının (03.09.2026) aynı gerekçesi. Reddedildi.
- *(c) Listeyi `Course` üzerinde alan olarak tutmak.* Katalog yıldan
  bağımsızdır ve `sync_catalog` alanlarını ezer; öğrenci yıla bağlıdır.
  Reddedildi (anahtar yıl + şube içerir).

**Sonuçlar.**

- Liste satırları KATI silinir (soft-delete değil): yeniden aktarım ve elle
  düzeltme listeyi TAMAMEN değiştirir, eski satırlar tarih taşımaz; öğrenci-ders
  eşleşmesi amacı için gerekenden uzun saklanmaz (KVKK saklama ilkesi — veri
  minimizasyonu, CLAUDE.md §1.6).
- Şube kapsamdan çıkarılırsa (`set_course_sections`) o şubenin listesi de
  düşer — kapsam dışı şubede "bir kısmı" listesi anlamsızdır.
- e-Okul aktarımı yalnız raporun KAPSADIĞI şubelerde yeniler (raporda herhangi
  bir derste satırı geçen şubeler): rapor tek düzey ya da tek şube için
  alınabildiğinden, "rapordaki dersin bütün listesini sil" kuralı öbür
  düzeylerin listesini sessizce silerdi. Önizleme kapsamı ("9. Sınıf düzeyinden
  12 şube") söyler. Bedeli: hiçbir seçmeliyi almayan şube kapsanmaz, eski
  listesi varsa elle temizlenir.
- **Havuz otomasyonu (19.09.2026, kullanıcı kararı "açılmayanlar ayrılsın, yenisi
  eklensin"):** raporda olup havuzda hiçbir adayı bulunmayan seçmeli önizlemede
  "Havuza ekle" ile işaretli gelir ve aktarımda seçmeli (MANUAL) açılır —
  zorunlu dersle aynı adlı başlık açılmaz. Rapor kapsamı `ElectiveReportSection`e
  yazılır; öğrencili BÜTÜN şubeleri kapsanan düzeyde şube kapsamı olmayan seçmeli
  "bu yıl açılmadı" sayılır. Pasifleştirme DEĞİLDİR (`is_active` idari karar):
  Ders Havuzu'nda gizlenir, takvim havuzu doldurması onları tek özet satırla
  bildirir; şube girilince ders kendiliğinden yeniden açılır. Kısmi rapor
  (tek şube) o düzey hakkında hüküm vermez.
- Yıl geçişinde liste KOPYALANMAZ (şube pk'leri yıla bağlı; kapsam kararıyla
  aynı).
- Motor ve evrak DEĞİŞMEDİ: çakışma anahtarı hâlâ `"<course_id>:<level>"`;
  katılımcı doğru çözüldüğünde kitapçık, R1/R4/R5/R7 ve R8 kendiliğinden doğru
  olur.

**07.10.2026 eki — şube değiştiren / nakil gelen öğrenci (kullanıcı isteği).**
İstek: "nakil gelen veya sınıfı değiştirilen öğrenciyi yeni sınıfındaki derslerle
ilişkilendirip eski sınıfıyla bağını silsin; sınıfın bölünerek aldığı ders varsa
uyarıp hangi dersi aldığını seçtirsin." Teşhis: zorunlu dersler ve listesiz
seçmeliler şubeden TÜREDİĞİ için zaten doğru çalışıyordu (bağ saklanmaz). Kusur
listeli şubedeydi: öğrenci yeni şubenin hiçbir listesinde olmadığından bölünmüş
derslerin sınavından SESSİZCE düşüyordu; eski şubedeki satırı silinmiyor (okumada
süzülüyor, her oturumda "artık bu şubede değil" uyarısı basıyordu) ve ayrılan
öğrencinin satırları da kalıyordu.

- **Köprü:** öğrenci aktarımı (`imports._ingest_students` — şube kataloğu
  tohumlandıktan SONRA), elle düzenleme ve yeni kayıt (`persons`) şubesi değişen /
  yeni gelen / yeniden aktifleşen öğrenciyi `persons.notify_student_section_changes`
  ile `dersler.services.handle_student_section_changes`e verir
  (`setup.sync_course_catalog` emsali — okul ders havuzunun kuralını bilmez).
  Eski şube satırları KATI silinir; yeni şubede liste varsa öğrenci
  `PendingElectiveChoice` olur (eski dersleri öneri olarak tutulur). Şubesi
  değişmeyen öğrenci BEKLETİLMEZ: hiçbir listede olmaması dersi almadığı anlamına
  gelebilir.
- **Engel (kullanıcı kararı — uyarı değil):** katılımcı çözümü listeli şubedeki
  bekleyeni katılımcı saymaz, `pending_choices`e yazar; `distribute_session`
  reddeder, sihirbaz "Devam"ı kilitler. Listesiz ders (şubenin tamamı) ve LEVEL
  satırı etkilenmez — öğrenci oraya zaten kendiliğinden girer.
- **Günlük yük:** kapsamdaki şubede bekleyen varsa `course_level_student_ids`
  "bilinmiyor"a döner (listesiz şube gerekçesi). Takvim kesişimi (`_scope_overlaps`)
  bekleyeni bilmez: öğrenci iki listeli dersi birden seçerse dağıtımda çift ders
  çakışması onu durdurur.
- **Kapanış:** "Seçimleri yap" penceresi (öğrenci ölçeğinde TAM DEĞİŞTİRME; boş
  seçim = hiçbirini almıyor; boşalan liste dersi şubenin kapsamından düşürür —
  yoksa ders bütün şubeye geçerdi), e-Okul raporunda geçmek (raporda HİÇ geçmeyen
  bekleyen kapanmaz — rapor şube değişikliğinden eski olabilir), yeniden şube
  değişikliği, ayrılma/silme (`forget_student_enrollments` — KVKK md. 7/1,
  fotoğraf ve BEP emsali).
- **Geçiş:** `dersler/0009` göçü güncelleme öncesi artıkları bir kez toparlar
  (ayrılmışın satırları silinir; şube değiştirmişin eski satırı silinir, yeni
  şubesi listeliyse seçim bekler). Şifreli alana dokunmaz (açılışta kilitliyken
  koşabilir).

---

## 8. Arayüz planı (M3 "Mürekkep")

DD'nin 23 bileşenlik M3 kiti + Tailwind token altyapısı aynen (`rgb(var(--*))`
CSS değişkenleri; ham renk/px yasak; M3 token bütünlüğü testi taşınır).

**Nötr palet ve sıkı düzen (24.12.2026 kullanıcı kararı — "ChatGPT gibi daha verimli
bir palet"; seçenekler nötr + siyah düğme / nötr + turkuaz düğme, seçilen İKİNCİSİ).**
Yüzeyler gri tonudur, turkuaz yalnız eylem ve bağlantıdadır; `secondary-container` bilinçle
gridir. Ayırt edici renk gereken yer (koltuk grupları, takvim çipi, "dağıtıldı" rozeti)
`--md-subject-*` kümesini kullanır. Üst çubuk geniş ekranda yoktur (h1'i tekrarlıyordu).
Bakanlık bandı kapalı açılır, yapılacak iş özetindedir. Yerleştirme çizelgesinin boş saatleri
ilk yüklemede bir kez karara bağlanır (bekleyen sınav yoksa gizli), son sınav yerleşince
kendiliğinden daralmaz; sınav kaldırılınca açılır.

**Oturum ekranı ve kılavuz (25.12.2026).** Yerleşim sekmesinde salon listesi planın solundadır
(`Tabs` `stacked`; dar pencerede yatay çubuk) ve doluluk çiplerinin yerini aldı; sıra
`occupancy`den gelir, boş kalan salon da görünür. Sütun 11rem'dir: 1366 pikselde 4 sütunlu plan
yatay kaydırma istemeden sığar. Kılavuzun içindekileri sayfadaki başlıklardan üretilir, ayrı
liste tutulmaz. `main` `overflow-x-clip` kullanır; `hidden` yapışkan sütunları bozar.

**Genel Bakış işe dönüktür (24.12.2026 kullanıcı kararı).** Menüyü tekrarlayan modül kartları
kalktı; yerine "Sizi bekleyenler", "Yaklaşan sınavlar" ve okul sayıları geldi (`GET /dashboard/`,
`sinav/services_dashboard.py`). Uç salt okunurdur ve KURAL YAZMAZ: her satır ilgili modülün
kendi hesabından gelir. Yanıt işin türünü ve hedef kaydını verir, sayfayı arayüz seçer
(`panel/api.ts::taskAction`). Satırlar yalnız sayı söyler; öğrenci kimliği, BEP, tedbir, muafiyet
ve cinsiyet bilgisi panele girmez. Oturumu olan sınavın tarih ve saati oturumundur; takvim girdisi
yalnız canlı oturumu yoksa görünür. Bitiş tarihi geçmiş takvim iş sayılmaz. Dağıtımdan sonra
değişen öğrenci listesi (`placement_drift`) burada sorulmaz: her oturumun katılımcısını yeniden
çözmek gerekir, uyarı oturum sayfasındadır.

Rotalar (tek pencere, lazy): **Hub** → Oturumlar → Oturum Detayı (sekmeler:
Yerleşim/Gözetmen/Sorular/Yoklama/Çıktılar) → Salonlar (+ Salon Editörü) →
Ders Havuzu → Takvimler → Takvim Detayı (Havuz/Yerleştirme/Takip) → Kişiler
(öğrenci/öğretmen + içe aktarma) → Ayarlar/Kurulum sihirbazı (Ayarlar sekmeleri:
Ders Yılları/Şubeler/**Şube Kümeleri**/**Zümreler**/Okul Bilgileri/Güvenlik/
Güncelleme) → Oturum Detayı sekmelerine **Yerleştirme Kuralları** eklendi;
Salonlar ekranında **Kümeler** diyaloğu (toplu atama) →
**Kullanım Kılavuzu** (`/kilavuz`, statik adım adım anlatım).
Takvim Detayı → Havuz paneli 31.08.2026'da ikiye ayrıldı (K19, §7.1):
**"Zorunlu dersleri ekle"** (eski "Katalogdan Doldur" ucu, daraltılmış kapsam) +
**"Seçmeli ders seç"** diyaloğu (seviye sekmeleri · onay kutulu ders listesi ·
satır içi katılımcı kapsamı: Seviye geneli / şube kümesi çipleri / tek tek
şube). Küme çipi şubeleri seçime EKLER, ayrı durum tutmaz — emsal desen
`SinavSihirbazi.applyGroup`. Havuz tablosunda kapsam sütunu görünür.

Korunan FE desenleri: 5 adımlı sınav sihirbazı (Adım 0 beyanlı nakil onayı) ·
salon editörü **palet + tıkla-yerleştir** (DnD bilinçli yok — ADR-0016) ·
koltuk **tıkla-seç-tıkla takas** (kurala takılırsa Türkçe uyarı) · koltuk
numaralandırma önizlemesi backend'den (`preview-seats` — iş kuralı tek yerde) ·

**Yerleşimde sürükle-bırak (20.09.2026 kullanıcı isteği) — ADR-0016'dan sapma
DEĞİL.** ADR-0016 bir DnD **kütüphanesini** erişilebilirlik ve bağımlılık
gerekçesiyle reddetmişti; yerleşim krokisindeki sürükle-bırak tarayıcının kendi
sürükleme olaylarıyla yazıldı (yeni bağımlılık yok) ve **tıkla-tıkla yolu
KALDIRILMADI** — sürükleme klavyeyle çalışmaz, ikisi de aynı `uygula()`
akışından geçer. Hedef DOLUYSA takas (`swap-seats`), BOŞSA taşıma
(`move-seat`). Salon editöründe DnD hâlâ YOKTUR (ADR-0016 yerinde durur):
oradaki işlem "palete tıkla, hücreye tıkla"dır ve taşınacak bir nesne yoktur.
Boş koltuk ancak bir öğrenci seçiliyken tıklanabilir (seçimsiz gürültü yapmaz);
kuralla sabitlenmiş satır sürüklenemez ama HEDEF olabilir — reddi gerekçesiyle
backend söyler (tek doğruluk kaynağı serviste).
çakışma grupları 6 tonluk renk rozetleri · React Query tek `queryClient`
(staleTime 30 sn, 4xx retry yok, mutasyon→invalidate+snackbar) · Dialog
`onClose` useCallback disiplini · `formatDate` gg.aa.yyyy + `todayIso()`
(UTC yasağı) · Türkçe yerel arama `toLocaleLowerCase('tr')`.

Hızlı başlangıç: `generate-section-rooms` — her aktif şubeye 40 koltuklu
(4 sütun × 5 sıra, ikili) derslik üretimi, idempotent.

**Varsayılan salon şablonu (02.09.2026 kullanıcı kararı).** Okul içinde
salonlar birbirine benzer, okullar arasında farklıdır: uygulama tek bir
varsayılan biçim dayatır, farkı olan salonu idareci editörden düzeltir.
Şablon = **öğretmen masası ön-sol (0, 0)** + 4 sütun × 5 sıra ikili sıra;
**kapı yoktur** (yeri okula göre değişir, numaralandırmaya girmez ve yanlış
basılırsa resmî krokide yanlış bilgi olur). Masa sol öndeyken numaralandırma
kendiliğinden onun önünden başlar — kural şablona yazılıdır, numaralandırma
koduna değil (`reference_cell`). Şablonu backend üretir
(`GET /exam-rooms/default-plan/`, `desk_rows`/`cols` parametreli); tüketicileri:
şube derslikleri üretimi, "Yeni salon" ve editördeki "Varsayılan şablon"
düğmesi (açık salonun ızgara ölçüsünde uygular).

Değişiklikten önce kurulmuş okullar için **toplu düzeltme**: Salonlar →
"Şablonu topluca uygula" (`POST /exam-rooms/apply-default-plan/`). Diyalog eski
düzendeki salonları işaretli açar, her salon kendi satır/sütun ölçüsünde kalır
(kapasite değişmez) ve **yerleşimi yapılmış salonlar atlanır** — `SeatAssignment`
koltuğu `(desk_row, desk_col, slot)` + `seat_no` ile sakladığından numaralandırma
yönü değişirse basılmış evrakla plan çelişirdi. Aynı salon editörden tek tek
değiştirilebilir: bilinçli karar serbest, körlemesine toplu iş değil.

---

## 9. Evrak kataloğu

**30.08.2026 sadeleştirmesi (kullanıcı kararı).** Basılı set on bir belgeden
altıya indi; salon evrakı TEK belgede birleşti. Gerekçe: bir salon için R1
(kroki) + R2 (yoklama) + R3 (kapı listesi) + R7 (zarf kapağı) ayrı ayrı
basılıyordu — dört yaprak. Artık tek belge, çift yüz basıldığında **salon
başına bir kâğıt**.

| Kod | Belge | Kapsam | Yaprak |
|---|---|---|---|
| R1 | **Salon Sınav Evrakı** — fotoğraflı oturma planı, yoklama ve imza kartların üstünde (yaprak 1) + künye · gözetmen kontrol listesi · evrak sayımı · teslim zinciri (yaprak 2) — 19.09.2026 düzeni | salon | 2 |
| R4 | **Şube Sınav Duyurusu** — öğrenci → salon + koltuk; sınıf panosuna asılır | şube | 1 |
| R5 | Toplu Dağıtım Çizelgesi (openpyxl) — idare çalışma kopyası, basılmaz | oturum | — |
| R6 | Gözetmen Görevlendirme / Tebliğ-Tebellüğ (yalnız gözetmen ayarı açıkken) | oturum | 1 |
| R7 | **Sınav İhlal ve Kopya Tutanağı** — salon zarfına konan boş form | salon | 1 |
| R8 | Dağıtım Doğrulama Raporu (seed basılır) — idare nüshası | oturum | 1 |

Ayrıca: R10 kişiselleştirilmiş kitapçık ZIP · oturumsuz boş salon yerleşim
planı · resmî takvim PDF (tek A4 hedefi — yön içeriğe göre; aşağıda) · Word soru
şablonu · tümü-ZIP · BEP kapsamındaki öğrenciler idare özeti (20.09.2026 — yalnız
idare nüshası, tümü-ZIP'e GİRMEZ; aşağıdaki "BEP…" paragrafı).

**Takvim PDF'i (30.08.2026 eklentileri):** okul dışı makam sınavları (Bakanlık /
İl MEM / İlçe MEM) hücrede nötr dolgu + sol kenar çizgisi + makam etiketiyle
ayrışır — RENKLİ DOLGU YOK (palet nötr slate); tablonun altında lejant satırı ·
AÇIKLAMALAR bloğunun ardına düzenlenebilir **DİPNOT** bloğu (`footnote_text`) ·
imza bloğu takvime seçilen zümrelerden üretilir, seçim yoksa derslerden boş
çizgi (B7 revizyonu). Şablon sözleşmesi değişmedi: `chairs` + `school_chair_name`.

**01.10.2026 — takvim PDF'i tek A4 (kullanıcı isteği: "çok yer kaplıyor; mümkünse
dikey ya da yatay tek A4'e sığsın").** Eski düzen tipik bir okulda (dört düzey, iki
hafta, 53 sınav, 11 zümre) ÜÇ yatay sayfaydı: her (gün, ders saati) satırı iki
satırlık tarih hücresi taşıyordu, açıklamalar 10 pt tek sütundu, zümre imzaları
üçlü sıralarda 30 pt boşlukla bir sayfa tutuyordu. Yeni düzen:

* **Tablo** `Tarih | Gün | Ders saati | düzeyler`. Tarih gg.aa.yyyy, gün adı ayrı
  sütunda; ikisi de günün ders saatlerini BİRLEŞTİREN hücrede (rowspan). Her gün
  kendi `<tbody>`'sidir ve sayfa sınırında BÖLÜNMEZ — devam sayfasında tarihsiz
  ders saati satırı olamaz (30.08.2026 kusurunun yeni yapıdaki karşılığı). Günler
  arasında koyu ayraç; aynı hücredeki sınavlar noktalı çizgiyle ayrılır.
* **Açıklamalar** iki sütun, ince punto, madde numarası asılı girintili
  (`_description_items` yalnız dizgi için ayırır, metin aynen kalır); dipnot
  açıklamaların SONUNDA "DİPNOT:" etiketiyle. Makam lejantı yalnız tabloda okul
  dışı makam sınavı varsa basılır.
* **İmza şeridi**: zümre başkanları + düzenleyen müdür yardımcısı eşit hücrelerde
  (yatayda 6, dikeyde 4 sütun); UYGUNDUR (okul müdürü) sağ sütunda, çizgisi
  şeridin son satırıyla aynı hizada.
* **Sığdırma ÖLÇÜLEREK yapılır, tahminle değil:** `CalendarPdfFit` üç sıklık
  kademesi (rahat 8,6 pt · sıkı 7,9 pt · en sıkı 7,2 pt tablo) × iki yön tanımlar;
  `shared.pdf.html_to_pdf_fit` varyantları SIRAYLA dizer, tek sayfaya sığan
  ilkini basar, hiçbiri sığmazsa en az sayfalıyı. Sıra okunurluk tercihidir:
  önce punto, sonra yön (küçük takvim rahat ve yatay kalır — Tur 644). Alt sınır
  bilinçlidir: daha büyük takvim okunmaz hâle gelmektense ikinci sayfaya akar.
  Ölçüm (gerçek Anadolu Lisesi çizelgesi, sentetik veri): 8 şube/1 hafta ve 24
  şube/2 hafta → dikey-sıkı; 38 şube + hazırlık → yatay-en sıkı; 3 hafta/23
  satır → dikey-en sıkı; hepsi tek sayfa (eskisi üçer sayfa). Bedeli süredir:
  bağlam bir kez kurulur, varyant başına dizim ~0,2-0,45 sn (tipik takvim ~2 sn);
  arayüz düğmesi bu sürede "Hazırlanıyor…" der. Garanti
  `test_calendar.py::test_tipik_okulun_takvimi_tek_a4_sayfaya_sigar`.
* **İmza kaynağı (kullanıcı kararı, 01.10.2026):** zümre SEÇİLMEMİŞ takvimde B7
  yedek dalı her ders için boş imza basıyordu (tipik okulda 26 hücre, "Psikoloji
  Zümre Başkanı" gibi gerçekte olmayan unvanlarla) ve takvim hiçbir düzende tek
  sayfaya sığmıyordu. Artık okul zümre başkanları KURULUNDAKİ zümrelerin tamamı
  basılır (`department_chairs`); katalog boşsa zümre imzası basılmaz — düzenleyen
  ve okul müdürü kalır. Mazeret sınav takvimi aynı listeyi kullanır. Sonuç: aynı
  sentetik okul zümre seçilmeden de tek sayfa.

**01.10.2026 — evrak tasarım dili denetimi (kullanıcı isteği: "tüm belgelerin
tasarım dilini denetle"; önerilerin hepsi onaylandı).** İki evrak ailesi kasıtlı
olarak ayrı kaldı — resmî yazı (`documents/base.html`: antetli, takvim + mazeret
belgeleri) ve sınav evrakı (`sinav/reports/base.html`: kompakt oturum bandı,
formlar) — ama ortak dil birleştirildi:

* **Tek imza bileşeni** (`print/_imza.html` + `print/_bilesenler.css`): eskiden
  `.sig-grid` (30 pt boşluk, boş adda "…………………") ve `.signs` (20 pt, "Ad Soyad /
  İmza") vardı; "UYGUNDUR" dört ayrı biçimde basılıyordu (R6'da iri ve harf
  aralıklı, takvimde küçük kalın, mazeret belgelerinde ince, R8'de hiç). Boş ad
  kuralı tek: görev kalın + "Ad Soyad / İmza". R8'in müdür hücresi artık
  "UYGUNDUR" başlıklı; R1/R7'de atanmış gözetmenin adı imza çizgisinin altına,
  R6/R8'de yapılandırmadaki müdür adı basılır. R4'ün tek satırlık imzası sayfa
  bütçesi gereği istisnadır.
* **Tablo başlığı tek renk:** resmî yazı ailesinin neredeyse siyah (`--pr-ink`)
  başlığı sınav evrakının koyu arduvazına (`--pr-bar`) çekildi.
* **Düzenleme anı:** resmî yazı ailesi de sol altta "Düzenleme: gg.aa.yyyy ss:dd"
  basar (`print_stamp`); mazeret takip çizelgesindeki başlık altı satırı kalktı.
* **R6 resmî antetli:** görevlendirme ve tebliğ-tebellüğ resmî yazışmadır — okul
  adı bandı yerine T.C. / kurum / birim (`_head.html` `letterhead`).
* **Harf aralığı ≥ 1 pt kalktı** ("T.C.", "UYGUNDUR", "TEBLİĞ EDEN", krokinin "ÖN
  CEPHE" şeridi): PDF'te harf harf çıkıyor, aranamıyordu. Filigran istisnadır.
* **Somut kusurlar:** mazeret takip çizelgesinde bölüm başlığı + açıklaması
  sayfa sonunda öksüz kalıyordu (açıklama artık tablosuna bağlı) · mazeret sınav
  takvimi sınav takviminin tablo düzenine geçti (Tarih | Gün birleşik hücre, "2.
  Ders · 09:20" tek satır, gün sayfada bölünmez) · R4'te dayanak satırı sarıp
  "md. 5." alt satıra düşüyordu (öteki evrakın 6,8 pt dayanak puntosu) · R8'de puan
  ve mesafeler tek ondalık · takvim doğrulamasındaki "Girdi #12" iç kimliği ders ve
  düzey adına döndü · takvim aralığı dışına düşen (ya da ders saati çizelgeden
  çıkarılan) sınav PDF'ten sessizce düşüyordu — artık kendi tarihiyle basılır,
  uyarı düzeltmeyi hatırlatır.

**Kaldırılanlar:** R2 (salon yoklama — R1'e girdi) · R2k (şube yoklama —
duyuru ve salon yoklaması ikisini de karşılıyordu) · R3 (kapı listesi — kroki
ve duyuru zaten söylüyor) · R9 (teslim tutanağı — teslim zinciri R1 yaprak
1'e girdi). Eski R7 (zarf kapağı) içeriği R1'in sayım bölümüne taşındı; R7
kodu **ihlal/kopya tutanağına** verildi (kaynak: evrakmotoru SAL-SNV-FR-007).

**Sayfa bütçesi (bağlayıcı).** Bir derslikte **40 öğrenci sığar**, fazlası
**kontrolsüz taşmaz**. Üç mekanizma: `reports.photo_plan_metrics` R1'in
fotoğraflı planını ayrılan kutuya (`PHOTO_PLAN_BOX_PX`) sığdırır,
`reports.kroki_metrics` boş salon planının krokisini (hücre yüksekliği + punto
salonun satır/sütun sayısından), `reports.list_row_metrics` duyuru satırının
punto ve dolgusunu sayfa bütçesinden türetir. Ölçüler WeasyPrint kutu ağacından ÖLÇÜLEREK bulundu;
garanti `test_reports.py::test_r1_salon_evraki_iki_yaprak` ile sabittir.
Birim uyarısı: WeasyPrint iç birimi CSS px'tir (1 pt = 4/3 px) ve tablo
hücresine `height` vermek satırı kısaltmaz, UZATIR.

**29.10.2026 — veriye bağlı uzunluk bütçeye girer (saha bulgusu).** Gerçek bir okulun
kurulumunda iki taşma çıktı: R4'ün salon dağılımı özeti şube 13 salona dağılınca dört
satıra sardı (bütçe onu tek satır sayıyordu), R7'nin "Sınavı yapılan ders(ler)" listesi
dörtte bir genişlikteki hücrede altı seviye ekli dersle dokuz satıra sardı. Çözüm:
R4'te özetin sardığı satırlar liste bütçesinden düşülür (`reports._spread_extra_px`,
kestirim güvenli yönde); R7'de liste tam genişlikte kendi satırındadır, aynı dersin
seviyelerini tek başlıkta toplar ve çok uzunsa küçük puntoya iner. Testler gerçek
biçimli adlarla koşar ("11/A Dersliği", seviye ekli ders): kısa "D-201" adı özeti hiç
sardırmadığı için taşma görünmüyordu.

**18.09.2026 evrak revizyonu (değerlendirme belgesi §3).** Örnek PDF'ler gerçek
uzunlukta ders adlarıyla yeniden üretilip gözle incelendi; bulgular ve kararlar:

* **Ders kodu.** Karışık salonda yoklama listesinin "Ders" sütunu ve kroki
  hücresi tek harf taşır (A, B, C — ders etiketinin doğal sırası); açıklama
  listenin üstünde ("DERS KODLARI: A = …"), künyede kod özeti, sayım tablosunda
  kod + tam ad + süre. Gerekçe ölçümdür: "Türk Dili ve Edebiyatı — 10. Sınıf"
  gibi gerçek bir etiket %16'lık sütunda sarıyor, 40 öğrencili R1 üçüncü sayfaya
  taşıyordu. Bütçe testleri artık gerçek uzunlukta adlarla koşar.
* **Seviye.** Aynı ders bir oturumda ≥2 seviyedeyse R1/R5/R7 ve kitapçık bandı
  adı seviyeyle basar; şube duyurusu (R4) seviyesiz basar (şube tek seviyededir)
  ve ad/ders sütun payını en uzun metinlere göre bölüşür.
* **Süre.** Üst bantta "Süre: 40 dk" (ders süreleri farklıysa "derse göre
  40-60 dk"); ders bazlı süre R1 sayım tablosunda. R6 görevlendirme yazısının
  giriş cümlesi de süreyi söyler.
* **Çift yüz baskı.** R1'in ilk yaprağı `break-before: right` ile daima ön yüze
  düşer; toplu basımda bir salonun krokisi öncekinin arkasına basılmaz.
* **Plan sonradan değiştiyse.** Yerleşimden sonra salon planı daraltılmışsa
  krokide görünmeyen öğrenciler için kroki altına "DİKKAT: N öğrencinin koltuğu
  güncel salon planında yok" notu düşer (yoklama listesi snapshot'tan tamdır).
  Salonu silinmiş oturumun evrakı da üretilir (snapshot + `include_deleted`).
* **R8 dili.** "İhlal", "seed", "sert/yumuşak kısıt" idareci diline çevrildi
  ("KURAL İHLALİ YOKTUR", "Dağıtım numarası"); imza "Düzenleyen — Müdür
  Yardımcısı". R4'e de düzenleyen imza satırı + dayanak eklendi.
* **Antet.** Resmî yazışma usulü: kurum satırı büyük harf (`tr_upper`), birim
  satırı "<Okul Adı> Müdürlüğü". Takvimde onay tarihi basılır.
* **Bilinçli olarak yapılmayanlar.** R1 yaprak 1'e "sınava girmeyen öğrenci
  numaraları" satırı ve daha büyük "tespit" kutusu eklenmedi — yaprak 1 bütçesi
  dolu, bilgi yaprak 2'deki yoklamada zaten var. Kitapçık bandına süre
  eklenmedi (`booklet.py` AYNEN sınıfında).

**19.09.2026 — fotoğraflı oturma planı, yoklama plan üzerinde (kullanıcı
kararı).** İstek: "salon oturma planını fotoğraflı yapalım; yoklama/imza da
doğrudan bu plan üzerinde olsun; bir sayfası fotoğraflı plan, bir sayfası
diğer hususlar." Yukarıdaki 18.09 maddelerinden "ders kodu", "plan sonradan
değiştiyse" ve "bilinçli olarak yapılmayanlar" bu düzende şöyle karşılanır:

* **Yaprak 1 = plan + yoklama.** Her koltuk bir KART: koltuk no (+ karışık
  salonda ders kodu rozeti), fotoğraf, ad, okul no · şube, "İmza" alanı ve
  "Yok" kutusu. Ayrı yoklama/imza listesi KALKTI — öğrenci imzasını kendi
  kartına atar, gözetmen girmeyenin "Yok" kutusunu işaretler. Yaprak 2 künye,
  gözetmen kontrol listesi, sayım ve teslim zincirini taşır; kontrol listesi
  maddeleri plana göre yeniden yazıldı ("Öğrenciler fotoğrafla eşleştirilip
  oturtuldu", "Plandaki imzalar alındı; girmeyenler işaretlendi").
  25.10.2026: listenin teslim akışı imza bloğuyla eşitlendi — sınav evrakı
  sayılarak ZÜMRE temsilcisine, yoklama ve tutanaklar NÖBETÇİ müdür
  yardımcısına (eski "Evrak ve tutanaklar müdür yardımcısına" maddesi kaynak
  yönergeyle çelişiyordu: evrakmotoru SAL-SNV-YN-001 md. 11/3, 13/1); sınav
  öncesine "Raporlu veya izinli öğrenci sınava alınmadı" eklendi (SAL-SNV-YN-001 md. 12/1-e;
  OKY md. 48/5). Öncesi sütunu bir madde uzundur, sonunda sütununun son hücresi
  boş kalır. Koruma: `test_reports.test_r1_gozetmen_listesi_teslim_akisi`.
  Aynı gün iki kullanıcı kararı daha: (1) teslim zincirinin SON halkası — zümre
  temsilcisi topladığı evrakı nöbetçi müdür yardımcısına teslim eder (E bölümünde
  saat + imza satırı). SAL-SNV-YN-001 md. 11/5 bunu YAZMAZ ("zümre başkanınca ders
  öğretmenlerine dağıtılır"); kullanıcı okul belgelerinin şimdilik değişmemesini,
  adımın yalnız programda olmasını seçti (çelişki evrakmotoru İŞ 6 brifinde açık iş).
  (2) R7 "Tutanak, öğrencinin sınav kâğıdıyla birlikte nöbetçi müdür yardımcısına
  teslim edildi" — eski "sınav evrakıyla birlikte" md. 13/1 ile gerilimliydi;
  evrakmotoru FR-007 aynı cümleye çekildi.
* **Kart geometrisi hesaplanır** (`photo_plan_metrics`, kroki deseni): masalı
  satırlar kalan yüksekliği paylaşır, ön cephe bandı ince şerittir. İki düzen
  vardır ve BÜYÜK fotoğraf veren seçilir: DİKEY (fotoğraf üstte — tipik 5×4
  derslik) / YATAY (fotoğraf solda — 10×2 gibi derin salon). Fotoğraf 30 px'in
  altına inerse düşer (6×8 üçlü sıra gibi); ad, numara ve imza kalır.
  Ölçülen 8 geometride yaprak 1 tek sayfadır; `PHOTO_PLAN_BOX_PX = 820`
  ölçülen sınırın (835) altında pay bırakır.
* **Fotoğrafsız öğrenci** kartında fotoğraf yerine "fotoğraf yok" kutusu
  basılır; fotoğraf hiç aktarılmamış okulda plan yine tam çalışır.
* **Planda yeri olmayan öğrenci** (plan yerleşimden sonra daraltılmış):
  lejant satırı "DİKKAT: N öğrencinin koltuğu güncel salon planında yok…"
  uyarısına döner ve bu öğrenciler planın altında AYRI listede imza yeriyle
  basılır — kimse yoklamadan düşmez (A11'in yeni hâli).
* **KVKK satırı** yaprak 1'in altındadır; madde atfı yaprak 2 dipnotunda
  durur, yaprak 1'de tekrarlanmaz.
* **Uygulama içi eşi:** oturum detayındaki Yoklama sekmesi aynı planı salon
  salon gösterir (`YoklamaPlani`); karta basmak "Girmedi" işaretler, yeniden
  basmak onayla kaldırır. Salon planı yüklenemezse liste görünümüne düşülür —
  yoklama hiçbir koşulda alınamaz hâle gelmez.
* **Kaldırılan:** adlı kroki (`build_room_kroki(with_names=True)`,
  `KROKI_BOX_R1_PX`) — kroki artık yalnız boş salon planındadır.

**19.09.2026 — PDF motoru tek kapıdan, sırayla (çöküş tanısı).** Paketli program
(beta.6) "Tümünü indir" sırasında uyarı vermeden kapandı; Windows olay günlüğünde
`libpangoft2-1.0-0.dll` içinde erişim ihlali vardı. Makine kodu çözümlemesi: WeasyPrint
PDF'e yazı tipi gömerken Pango'dan NULL yazı tipi almış (`pango_fc_font_map_get_hb_face`
+4). Kurulu programın DLL'leri ve gerçek şablonlarla Windows'ta koşulan tanıda sıralı
basım (60 belge) hiç düşmedi; iki iş parçacığının eşzamanlı basımı yedi koşunun birinde
yığın bozulmasıyla (0xC0000374) düştü. Gömülü sunucu altı iş parçacıklıdır ve üç PDF yolu
(salon evrakı, kitapçık bandı, takvim) kilitsizdi. Kararlar (kullanıcı onaylı):

* **Tek kapı + kilit** — `shared.pdf.html_to_pdf`; basımlar süreç genelinde sırayla.
  Kilit süreyi uzatmadı (iş zaten Python kilidine bağlı). Koruma testi başka
  `write_pdf` çağrısına izin vermez.
* **Paylaşılan `FontConfiguration`** — Windows paketinde fontconfig önbelleği hiç
  yazılmıyor; paylaşım belge başına ~%4-9 hız kazandırdı (ölçüldü) ve her belgede
  fontconfig kurulumunu kaldırdı. Belgelerde `@font-face` yok (yalnız gömülü DejaVu).
* **Çöküş kaydı** — `faulthandler` açılışta `logs/cokme.log`a bağlanır; yerel çöküşte
  bütün iş parçacıklarının yığını (yalnız kod konumu) yazılır.
* **Ertelenen:** PDF üretimini ayrı alt süreçte koşmak (teknik borç TB15) — kayıt
  yeni bir çöküş gösterirse.

**20.09.2026 — BEP kapsamındaki öğrenciler + bireysel soru dosyası (kullanıcı
isteği).** İstek: "BEP kapsamındaki öğrencilerin sınavlarını da sisteme yükleyip
sınav evrakını isimlerine basalım; hangi öğrenciye ayrı sınav yapılacağını
kullanıcı seçsin; öğrenciyi ayrıştıracak bir işaret ne yoklama kâğıdına ne sınav
kâğıdına basılsın." Dayanak: ÖDY md. 4/1-d, 5/1-n, 6/1-ç · YUSY md. 5/1-u ·
OKY md. 45/1-ğ · ÖDSHGM 10.09.2026 yazısı md. 8 · kanun düzeyinde 573 sayılı KHK
md. 16/1 ("sınavlarda gerekli önlemler alınır ve düzenlemeler yapılır"). OYS'de
karşılığı yoktur (yalnız `RuleReason.IEP` kategorisi vardı) — KS'ye özgü iştir.

* **İki kayıt** (`sinav/services_individual.py`): `IepStudent` kalıcı listedir ve
  YALNIZ üyelik tutar; `IndividualQuestionDocument` bir oturumda bir öğrenciye
  dersin soru dosyası yerine basılacak PDF'tir — satırın VARLIĞI seçimdir, dosya
  sonra yüklenir. Kullanıcı kararları: liste kalıcı + seçim oturumda; parola
  zorunlu değil, uyarı var; basılı bilgi yalnız idare özeti.
* **Öğrenci aynı ders grubunda kalır.** `conflict_group` değişmez: yerleşim, "aynı
  seed → aynı dağıtım", salon evrakı, ders kodu rozeti ve sayım tablosu bireysel
  dosyadan HABERSİZDİR. Bireysel dosya yalnız `booklet.build_room_package`in
  doküman sözlüğünde kendi anahtarıyla yaşar (`"<grup anahtarı>#<satır pk>"`);
  bant ders adı grubun adıyla AYNI yardımcıdan gelir (`services._band_course_name`).
* **İşaret yok — iki dolaylı iz kabul edildi.** Program kâğıdın KENDİSİNİ
  gizleyemez: sayfa sayısı ("Sayfa 1/2") ve soru bazlı puan tablosunun kutu sayısı
  farklı olabilir. Kelebek düzeninde komşular zaten farklı sınav çözdüğü için göze
  batmaz; "kendi dersliğinde" düzeninde batabilir — panel "aynı sayfa sayısı ve tek
  puan kutusu" önerir, PDF'in içine ad yazılmamasını söyler.
* **İsimsiz yedek bireysel dosyadan basılmaz** (`booklet.CourseDoc.backup`, §11
  sapma notu): aksi hâlde salona tek öğrenciye özgü sınavın adsız kopyası düşerdi.
* **Seçili ama dosyasız öğrenci kitapçık üretimini DURDURUR** ("soru dosyası
  eksik dersler" kuralının eşi). Ret metni öğrenci kimliği taşımaz, yalnız sayı
  söyler; kim olduğu panelde görünür. Kitapçığı bireysel dosyadan basılacak
  öğrenci, grubunun ders dosyasını gerektirmez (tek öğrencili mazeret oturumu).
* **Bayatlık.** Satırlar KATI silindiği için "bireysel dosyaya dokunuldu" damgası
  oturumda durur (`ExamSession.individual_changed_at`); üretimden sonra seçim,
  değiştirme ya da kaldırma üretimi `is_stale` yapar.
* **İdare özeti** (`bep_idare_ozeti.html`): oturuma giren BEP'li öğrenciler — salon,
  koltuk, okul no, ad, şube, ders, "basılacak kitapçık". `REPORT_CODES`te DEĞİLDİR:
  "Tümünü indir" paketine girmez, ayrı uçtan bilerek indirilir. Gözetmen/salon
  nüshası ÜRETİLMEZ (kullanıcı kararı — bilgiyi idareci kendisi aktarır). Dipnot
  md. 6/3 bendi göstermez (19.12.2026 kullanıcı kararı, konu kapandı — `docs/mevzuat-notlari/6698-kvkk.md` "Değerlendirme
  notları — BEP").
* **KVKK (md. 6'ya işaret eden veri).** Şifreli öğrenci bağı (§5); tanı/açıklama/
  serbest metin alanı YOK; satırlar KATI silinir — öğrenci pasifleşince/silinince
  anında (`persons.register_student_forget_hook` → `forget_student`; bağımlılık
  yönü sinav → okul korunur), kancaya uğramayan yollar için okumada
  (`purge_stale`), arşiv anonimleştirmesinde, oturum silinince ve "Tüm BEP
  kayıtlarını sil" düğmesiyle; listeden çıkarma yalnız ONAYLANMAMIŞ oturumların
  dosyalarını düşürür (onaylı/arşiv oturumun kaydı o sınavın yapıldığı hâlin
  parçasıdır). Bireysel PDF diske `soru_b_<uuid>.pdf` adıyla yazılır; hata, günlük
  ve uç YOLU öğrenci kimliği taşımaz (öğrenci pk'si gövdede, satır kimliği opak).
* **Bilinçli olarak yapılmayanlar.** Ek süre / öğrenciye özgü süre (salon evrakına
  basılsa işaret olurdu — 07.10.2026'da salon evrakına BASILMADAN yapıldı, aşağıda);
  "bu derste hep ayrı kâğıt" gibi ders bazlı kalıcı tercih (hangi derslerin
  uyarlandığı da veridir); e-Okul'dan BEP aktarımı.

**07.10.2026 eki — kalıcı sınav tedbirleri (kullanıcı isteği ve kararları).** İstek:
"özel eğitim ihtiyacı olan öğrencilerin okul numaralarını girerek hangi tedbirlerin
uygulanacağını seçebilsek (ayrı salon, ek süre, kendi sınıfında, okuyucu desteği,
yazıcı desteği vb.)". Kararlar: tedbir YALNIZ idare özetinde basılır; okuyucu/yazıcı
görevlisini program atamaz; liste gerekçeyle herkesi kapsar (BEP / engel durumu /
sağlık / diğer). Kanun düzeyinde dayanak 573 KHK md. 16/1 ("sınavlarda gerekli önlemler
alınır ve düzenlemeler yapılır"); yönetmelik düzeyinde Özel Eğitim Hizmetleri Yönetmeliği
md. 24/1-b ("süre, ortam, yöntem, cihaz ve materyallerde düzenlemeler yapılarak gerekli
tedbirler alınır") — metin aynı gün depoya alındı
(`docs/mevzuat-notlari/ozel-egitim-hizmetleri-yonetmeligi.md`, atıf haritasıyla), idare
özetinin dayanağı ve kılavuz ona bağlandı. Yönetmelik de tedbirleri ADIYLA saymaz (yer =
ortam, ek süre = süre, okuyucu/yazıcı = yöntem eşlemesi programındır), kararı BEP
geliştirme birimine verir (ÖEHY md. 47, 48/1-f, ğ) ve yalnız özel eğitim ihtiyacı olan
öğrencileri kapsar: sağlık/diğer gerekçesinin dayanağı OKY md. 45/1-a'dır (genel yetki hükmü; 19.12.2026
kullanıcı kararıyla idare özetine SABİT satır olarak yazıldı — koşullu basım belgedeki
gerekçeyi ele verirdi). Programda karşılığı OLMAYAN hüküm (19.12.2026 kararı: gerekçesiz
genel sınav muafiyeti eklenecek, `docs/teknik-borc.md` TB19): ÖEHY md. 24/1-ç yabancı dil
muafiyeti — öğrenciyi zorunlu bir dersin sınavından çıkaran kayıt yoktur.

* **Tek satır, tek liste.** `IepStudent` (tarihsel ad) gerekçe kategorisi + tedbir
  alanlarını taşır; Kişiler'deki sekme "BEP ve tedbirler" oldu (anahtar `bep` — derin
  bağlantılar bozulmasın). Ayrı model reddedildi: BEP'li öğrencinin tedbiri iki listede
  iki kez girilir ve iki şifreli bağ birbirinden kopabilirdi. BEP'e özgü işler gerekçesi
  BEP olan satırla sınırlıdır; gerekçe BEP'ten çıkınca onaylanmamış oturumlardaki
  bireysel soru dosyaları düşer (`update_accommodation`).
* **Yer tedbiri = yerleştirme kuralı.** Kendi sınıfında → `HOME_CLASSROOM`, ayrı salon →
  `SEPARATE_ROOM` (salon tedbirde seçilir), ön sırada → `FRONT_ROW`; salon içi ön/arka ve
  "sırada tek başına" aynen taşınır. `_effective_rules` tedbirden KAYITSIZ kural üretir
  ve en alta koyar: oturum kuralı > kalıcı kural > tedbir. Yeni motor yok; `move_seat`in
  "tek başına" kapısı ve klasik düzen uyarısı aynı sözlükten okur. Kural satırı
  yazılmaz: tedbirin kaynağı şifreli bağlı listedir.
* **Süre ve destek yerleşimi değiştirmez.** Ek süre ve okuyucu/yazıcı desteği idare
  özetinin "Tedbirler" sütunundadır. Dağıtım ekranda uyarır (destekli öğrenci ayrı
  salonda değil; aynı ayrı salonda iki destekli öğrenci; ek süreli öğrenci sayısı;
  klasik düzende ayrı salon gerektiren öğrenci) ama bu uyarılar R8'e GİRMEZ
  (`distribution_params`a yazılmaz). Ek süre iki denetime girer: aynı gün oturum
  çakışması (öğrencinin aralığı ek süre kadar uzar) ve takvimde ardışık iki ders
  saatinde sınava giren ek süreli öğrenci (takvimde süre olmadığı için yaklaşık,
  ihtiyatlı). Metinler yalnız SAYI söyler.
* **Ekranlar.** Liste: gerekçe + tedbir özeti (metin backend'den, `measure_labels`),
  ekleme (ad/okul no ya da okul numaralarıyla toplu — hepsine aynı tedbir) ve düzenleme
  penceresi. Oturum: Yerleştirme Kuralları'nda "Kalıcı sınav tedbirleri" bölümü
  (oturuma giren tedbirliler, oturum kuralının ezdiği satırın rozeti, idare özeti).
  İdare özeti BEP'li ve tedbirli öğrencileri birlikte basar; gerekçe basılmaz.
* **Bilinçli olarak yapılmayanlar.** Okuyucu/yazıcı görevlendirmesi (kullanıcı kararı —
  görev çizelgesinde dolaylı işaret olurdu); salon evrakına öğrenci düzeyinde süre
  notu; tedbirin süre sonu/tarihi (tarih de veri olurdu — durum geçince idareci
  kaldırır); okuyucu/yazıcı için ayrı salonu ZORLAMAK (öneri ve uyarı var, karar
  idarecinin).

Şablonlar: `templates/sinav/reports/` (base · _head · _kroki · _kroki_style ·
_foto_plan · _foto_plan_style · r1_salon_evraki · r4_announcement ·
r6_assignment · r7_tutanak · r8_validation · room_layout · bep_idare_ozeti) + `booklet_overlay` + `calendar_pdf` +
**`print/_design.css` ("Kurumsal Sade": `--pr-*` token'ları, DejaVu,
`text-transform` YASAK — WeasyPrint TR i→I tuzağı, `|unlocalize` zorunlu)**
birlikte kopyalanır. Hesaplanan CSS kuralları **`<head>` içinde** basılmalıdır:
WeasyPrint gövdedeki `<style>` öğesini ve inline `style` özniteliğindeki CSS
değişkenlerini yok sayar (ölçüldü).

Kitapçık invariantları: bant üst 4mm + 32mm ≤ 40mm; soru PDF'i **ölçeklenmez**
(1:1); A4 dikey ±6pt yükleme doğrulaması; ≤2 sayfa→bant yalnız 1. sayfada,
>2→tek sayfalarda; salon başına tek WeasyPrint render (90×4 sayfa < 30 sn).
OYSS kâğıdında bant ve sayfa numarası YOK; aynı sayfa kuralıyla alanlar + kimlik satırı.

**19.12.2026 eki — sınav muafiyeti (kullanıcı kararları).** Açık kalem TB19: ÖEHY
ÖEHY md. 24/1-ç yabancı dil muafiyetinin programda karşılığı yoktu, muaf öğrenci şubesiyle
birlikte dersin oturumuna giriyordu. Kararlar: (1) kayıt genel ve gerekçesizdir
(`sinav.ExamExemption`: şifreli öğrenci bağı + ders); (2) kalıcıdır, o dersin bütün
oturumlarını kapsar, mazeret dâhil; (3) Kişiler → BEP ve tedbirler ekranında girilir;
(4) basılı bilgi yalnız idare özetindedir; (5) oturum ekranı muafiyeti göstermez.

- Süzgeç `participants.resolve_session`dadır: satır tipi ne olursa olsun muaf öğrenci
  katılımcılardan düşer, `CourseResolution.exempt`e yazılır. Uyarı üretilmez. Motor,
  doğrulayıcı, evrak ve kitapçık muafiyeti hiç görmez (öğrenci katılımcı değildir).
- İdare özeti (`render_iep_summary`) muaf öğrencileri güncel çözümden türetir
  (`services_exemption.session_exempt_rows`); tedbirli öğrenci olmasa da üretilir.
  Oturum ekranında bu durumda yalnız indirme düğmesi çizilir.
- Dağıtımdan sonra girilen muafiyet yerleşimi değiştirmez; `placement_drift` bandı
  yeniden dağıtım ister.
- Yapılmayan: takvimin günlük sınav yükü ve salon yeterliliği hesapları muaf öğrenciyi
  düşmez; muafiyet ders yılı geçişinde kendiliğinden gözden geçirilmez.

**22.10.2026 — OYSS soru kâğıdına öğrenci bilgisi (kullanıcı isteği).** İstek: "EBA
OYSS sisteminin ürettiği soru kâğıdı bu formatta; bunun üstüne isim basabilir miyiz; A4'e
çıktı alındığında karışmaması için 3. sayfaların üst kısmına da sınıf, numara, ad soyad."
Bakanlığın Ortak Yazılı Sınav Sistemi (OYSS; 2026-2027'den itibaren Maarif Modeli'nin
uygulandığı düzeylerde okul geneli ortak yazılı sınavlar — `docs/mevzuat/meb-2026-2027-oyss.md`)
kâğıdı kendi başlığıyla üretir: logo, yıl/dönem/ders/okul satırları, TEK satırda üç alan
etiketi, altta kendi "Sayfa x / y" numarası. Programın bandı bu başlığı örterdi.
* **Tanıma.** `oyss_paper.detect`: 1. sayfada "Ortak Yazılı Sınav" + aynı satırda "Adı ve
  Soyadı / Sınıfı/Şubesi / Öğrenci Numarası". Konum kendi içerik akışı okuyucumuzdan gelir
  (pypdf `ContentStream`; ToUnicode + glif genişliği; döndürülmüş filigran atlanır) —
  pypdf'in hazır konum yolları gerçek kâğıtta (Chrome "PDF olarak kaydet") yanlış matris
  verdi ya da özyineleme sınırına çarptı. Yeni bağımlılık eklenmedi (PyMuPDF AGPL'dir;
  pdfminer paket ve spec yükü getirirdi).
* **Basım.** Bant yerine zeminsiz metin kutuları: 1. sayfada değer kendi alanına, etiketle
  aynı taban çizgisine (DejaVu Sans 11 pt; sığmazsa 6 pt'ye kadar küçülür, kutu taşmaz);
  tek numaralı sayfaların (3, 5…) üst boşluğuna kimlik satırı "Sınıfı/Şubesi · Öğrenci
  Numarası · Adı ve Soyadı" (kullanıcının saydığı sıra; sayfanın ilk metnine 4 pt'den
  fazla yaklaşmaz). Sayfa kuralı bandınkiyle aynıdır (`_header_page_indices`): çift yüzlü
  A4 basımda her yaprağın önü kimlik taşır. İsimsiz yedekte hiçbir şey basılmaz. Metinden
  OYSS diye tanınıp alan satırı konumlanamayan kâğıtta kimlik satırı 1. sayfaya da basılır.
* **Gösterim.** `QuestionDocument` / `IndividualQuestionDocument.paper_format` (göç
  `sinav/0020`) yüklemede yazılır; panel "OYSS soru kâğıdı" der ve puan bölümünü
  söylemez. Üretim biçimi PDF'ten yeniden tanır — alan yalnız gösterimdir.
* **Bilinçli olarak yapılmayanlar.** Sabah/öğle oturum kâğıdı denetimi (kâğıt "SABAH
  OTURUMU" basıyor; öğle kâğıdının yazımı ve tam gün okulun ne aldığı bilinmiyor — yanlış
  alarm riski); A3 kitapçık dizimi (istenmedi); okulun kendi kâğıdındaki ad alanlarını
  doldurmak (Bakanlık işareti şart — program şablonunun 4 cm sözleşmesi geçerli kalır).

## 10. Mevzuat invariantları (testlerle sabitlenecek)

Tam metinler: [docs/mevzuat/](../mevzuat/). Kelebek düzeni/S-numaralandırma/
paketleme mevzuatta YOK (ODSGM/İl MEM kılavuz geleneği) → "kılavuz uyumlu
varsayılan, ayarla değiştirilebilir" ilkesi.

- Takvim pencereleri (ÖDY md. 5/1-ç'nin 14.11.2026'dan ÖNCEKİ metni; bugünkü bent
  takvimi Bakanlığa bırakır, hesap yalnız ilanı girilmemiş yılın tahminidir): 1D1S Ekim, 1D2S Aralık, 2D1S Mart,
  2D2S Mayıs — ayın son Pazartesisi + 11 gün (`statutory_window`); dönemde 2
  sınav; 3. tur dönemin son iki haftası elle. **19.09.2026 eki:** Bakanlık bir
  ders yılının haftalarını ayrıca ilan ettiyse varsayılan İLANDIR
  (`official_windows.OFFICIAL_WINDOWS` → `services_calendar.default_window`;
  2026-2027: ÖDSHGM 10.09.2026 / E-26614336-480.99-168561496 — 2-13 Kasım,
  4-15 Ocak, 29 Mart-9 Nisan, 7-18 Haziran). "Kılavuz uyumlu varsayılan,
  değiştirilebilir" ilkesi: yeni takvim tarihleri ilanla dolar, takvim sayfası
  farkı öneri olarak gösterir, hiçbir yerleştirme buna göre reddedilmez.
  Yazının md. 7'si ("son günden başlanarak") otomatik yerleştirmede TERCİHTİR
  (`from_last_day`, varsayılan açık). Göç `sinav/0013` yalnız dokunulmamış ve
  yerleştirmesiz taslakları ilana çeker. **Aynı gün eki — ülke geneli sınavlar:**
  yazının eki (`official_windows.NATIONAL_EXAMS`; lisede 10. TDE 12.11.2026, 9.
  Matematik 06.01.2027, 9. TDE 07.04.2027, 10. Matematik 09.06.2027) takvim
  oluşturulurken uygulanır (`apply_national_exams`): girdi Bakanlık sınavı olur,
  resmî GÜNÜNE okulun ilk uygun sınav saatiyle SABİTLENİR. Ek ders saati vermez —
  saati idareci düzeltir (kullanıcı kararı; havuzda bekletme seçeneği reddedildi,
  çünkü o zaman gün okul sınavlarına ancak elle yerleştirmeden sonra kapanırdı).
  YUSY md. 5 gereği o gün o düzeye otomatik okul sınavı konmaz (mevcut üst
  makam kuralı). **30.12.2026 eki — yayımlanan sınav saati (kullanıcı kararı):** 1. dönem
  2. yazılının kılavuzu saati verdi (9. Matematik 10.30-11.10, öğlenci grup 14.30-15.10).
  Saat `NATIONAL_EXAMS`e girer; sınav başlangıcı en yakın ders saatine konur (o saat doluysa
  kaydırılmaz, rapora yazılır), takvim PDF'i ve oturum resmî saati basar
  (`official_exam_times`). Saati yayımlanmayan turda önceki davranış sürer. **22.10.2026 eki — OYSS uygulama takvimi (kullanıcı isteği:
  "bakanlığın güncel OYSS sınav takvimini ve sınav yapılacak ders saatlerini
  programa entegre edebilir miyiz?"):** Maarif Modeli düzeylerinde (lisede 9-11) on
  derste okul geneli ortak yazılı sınavın GÜNÜ ve DERS SAATİ Bakanlıktan gelir
  (Ortak Yazılı Sınav Sistemi; metin `docs/mevzuat/meb-2026-2027-oyss.md`). Veri
  `official_windows.OYSS_SCHEDULES`, uygulama `apply_oyss_schedule` (takvim
  oluşturulurken ülke geneliden SONRA; eski taslakta bandın tek "Takvime uygula"sı
  ikisini birlikte uygular). Kararlar: sınav okul sınavı kalır (makam değişmez) ve
  resmî gün + saate sabitlenir; iki sınavlı günde tablo sırası (önce gelen 2. saat);
  10 Kasım = 4. saat (belge izin verir, anma programı sabahı kaplar); "İngilizce"
  birinci yabancı dile, 11. sınıfın zorunlusu olmayan beş dersi "Seçmeli X"e bağlanır
  (seçmeli girdi kapsamsız yaratılmaz); başka gün = UYARI; saat değişikliği uyarılmaz
  (okul müdürlüğü planlayabilir); mazeret haftası (23-27 Kasım) yalnız bilgidir.
- Günlük sınav limiti **öğrenci-bazlı**: 3. sınav = uyarı (OKY md. 45),
  ≥4 = sert hata; kayıt verisi olmayan ders "seviyenin tamamı" sayılır
  (konservatif düşüş korunmalı).
- Sınav süresi varsayılan 40 dk; tavan bir ders saati (ÖDY md. 5/1-l).
- Mazeret bildirimi 5 iş günü (YUSY md. 5/1-y) → yoklama mazereti **arşivde de**
  güncellenebilir.
- Onay ihlal=0'da doğrudan, kelebek ihlalinde yalnız idarenin açık kabulüyle
  (31.10.2026 — §4 "Onay kapısı"); APPROVED kilidi + onay damgası (tek kullanıcıda da).
- Nakil ön kontrolü beyanı (YUSY md. 5/1-v) damgalı.
- Uyarı/hata metinlerinde öğrenci ADI asla — okul no kullanılır (kız/erkek ayrışması
  ihlali okul no da taşımaz).
- **Sınavı hazırlayan makam** (30.08.2026): ülke geneli sınavlar Bakanlıkça,
  il geneli sınavlar il MEM'ce belirlenen tarih/saatte yapılır ve o tarihlerde
  başka sınav yapılmaz (YUSY md. 5) → takvim girdisinde `authority` alanı;
  aynı gün+seviyede okul sınavı ile üst makam sınavı yan yana düşerse UYARI
  (sert kısıt değil — "zorunlu hâl" takdiri okul müdürlüğünündür).
- **Mazeret sınavı takvimi**: mevzuat okul geneli sınavların mazeret işlemlerini
  okul müdürlüğüne bırakır, TARİH VERMEZ (YUSY md. 5) → "izleyen hafta"
  ifadesi varsayılan dipnot metnindedir ve madde numarasına BAĞLANMAZ;
  kullanıcı `footnote_text` ile değiştirebilir.
- **Mazeret takibi ve mazeret sınavı** (19.09.2026, kullanıcı isteği ve
  kararları — `services_makeup`, ekran `/mazeret`): kaynak yoklama kaydıdır
  (`ExamAttendanceRecord`); dönemin bütün kayıtları tek listede izlenir.
  Mazeret sınavı Mazeret Takibi ekranından TOPLU açılır: seçilen kayıtlar tek
  TASLAK oturuma (`ExamSession.is_makeup`) girer, farklı günlerin sınavları
  birleşebilir, her (ders, düzey) bir `ParticipantType.MAKEUP` satırıdır
  ("Mazeretli öğrenciler"); salon/dağıtım/evrak/yoklama normal akıştır.
  Katılımcılar kayıttan ANLIK türetilir — YALNIZ "Mazeretli" + aktif öğrenci
  (OKY md. 48/1 "özrünü belgelendirenlerin"; YUSY md. 5/1-aa); durum sonradan
  değişirse öğrenci düşer, dağıtılmış oturumda `placement_drift` bandı çıkar.
  "Bir defaya mahsus" (OKY md. 48/1; ülke/il/ilçe geneli için ayrıca YUSY
  md. 5/1-çç): mazeret oturumundaki kayda ikincisi açılmaz. Süre dönemi aşamaz
  (48/1) → kayıtlar tek dönemden, mazeret oturumunun dönemi değiştirilemez.
  Aynı öğrenci bir oturumda iki derse düşemeyeceği için iki mazerete birden
  alınamaz. 5 iş günü (YUSY md. 5/1-y; OKY md. 36/7 zorunlu hâlde 20 iş
  gününe uzatma) UYARIDIR — kullanıcı kararı "uyarsın, karar idarenin"; tatil
  verisi yok, hafta sonu düşülür. Rapor PDF (resmî antet, Düzenleyen — Müdür
  Yardımcısı / UYGUNDUR Okul Müdürü) + Excel; bölümler: tüm girmeyenler, e-Okul'a
  "G" (OKY md. 48/4, YUSY md. 6/1-f), mazeret sınavı bekleyenler, il/ilçe
  MEM'e bildirim (YUSY md. 5/1-z; oturum türü "Okul" dışı + Mazeretli).
  Ülke/il geneli sınavların mazeret TARİHİ il MEM'ce ilan edilir (YUSY md. 5/1-aa) —
  ekran uyarır, tarih idarecinin girdisidir.
- **Mazeret sınav takvimi** (20.09.2026, kullanıcı isteği ve kararları —
  `makeup_schedule`, `services_makeup_plan`): son sınav yapılıp yoklamalar
  girildikten sonra YALNIZ mazeret sınavlarını içeren ayrı takvim. OKY md. 48/1
  mazeret sınavının "önceden duyurularak" yapılmasını ister — takvim o duyurudur.
  Parametreler idarecinin: ilk gün, kaç güne sığacağı (hafta içi sayılır), öğrenci
  başına günlük en çok sınav (1-3; 2 esas, 3 zorunlu hâl — YUSY md. 5/1-s,
  OKY md. 45/1-g), ders saatleri, sıra kipi. Kapsam öğrenci öğrenci bilindiği için
  çakışma ve günlük sınır KESİN denetlenir (olağan takvimin düzey/şube yaklaşıklığı
  burada yok). Kararlar: (1) sıra kesin korunur, "boş saatlere öne çek" seçeneğiyle
  öğrenci bazına gevşetilir; (2) sığmayan reddedilmez — gerekçesiyle listelenir ve
  "en az N gün gerekir" söylenir; (3) ülke/il/ilçe geneli sınavlar otomatik
  yerleşmez, idareci il/ilçe MEM'in ilan ettiği gün ve saate sabitler (YUSY md.
  5/1-aa, bb); (4) ilan nüshası ADSIZDIR (tarih, saat, ders, öğrenci sayısı), öğrenci
  listeli nüsha ayrı belgedir ve adlar gizlenip yalnız okul numarasıyla basılabilir;
  (5) onaylı takvimin oturumları tek tıkla üretilir, aynı saatteki sınavlar tek
  oturumda toplanır. Dönem sınırı (OKY md. 48/1 "dönemi aşamaz"), hafta sonu, olağan
  sınav haftasıyla çakışma ve üst makam günü UYARIDIR ("katı bir kısıtlama olmasın").
- **BEP kapsamındaki öğrenci** (20.09.2026): ölçme ve değerlendirmede BEP esas
  alınır (ÖDY md. 4/1-d, 5/1-n, 6/1-ç; YUSY md. 5/1-u; OKY md. 45/1-ğ) ve sınavı
  BEP'i doğrultusunda ders öğretmenince hazırlanır (ÖDSHGM 10.09.2026 yazısı
  md. 8) → oturumda "bireysel soru dosyası". Invariantlar: çakışma grubu DEĞİŞMEZ;
  salonlara giden evrakta ve kitapçık bandında ayıran işaret YOKTUR; seçili ama
  dosyasız öğrenci üretimi durdurur; idare özeti pakete girmez; ret/günlük/uç yolu
  öğrenci kimliği taşımaz (§9).
- **Kümeler YALNIZ seçim aracıdır** (31.08.2026): küme kimliği hiçbir oturum
  kaydına yazılmaz; sihirbaz kümeyi yazma anında somut şube/salon pk'lerine
  açar. **Aynı kural takvim girdisine de uygulanır** (31.08.2026 eki):
  `ExamCalendarEntry` yalnız LEVEL/SECTIONS tutar, küme kimliği tutmaz; slottan
  oturum üretilirken girdinin kapsamı olduğu gibi `ExamSessionCourse`'a taşınır.
  Aksi hâlde küme sonradan değişince ONAYLANMIŞ oturumun katılımcı kümesi
  geriye dönük kayar (SNAPSHOT deseni + "aynı seed → aynı dağıtım" ihlali).
- **Havuz otomatik doldurması dar kapsamlıdır** (31.08.2026, K19):
  `fill_calendar_pool` yalnız ORTAK + YAZILI dersleri çeker; seçmeliler seçim
  diyaloğuyla, uygulama sınavı yapılan ve sınavı hiç olmayan dersler ise ELLE
  eklenir. Sınav biçimi sınıflaması mevzuat hükmü değil çizelge kürasyonudur
  (§7.1) — idareci ders bazında değiştirebilir, bu yüzden koda gömülü ders adı
  listesi tutulmaz.
- **Özel durum yerleştirmesi**: koltuk koordinatı `(desk_row, desk_col, slot)`
  ile tutulur — `seat_no` numaralandırma düzeni değişince kayar, koordinat
  kaymaz. "Tek başına" kardeş koltukları motor girdisinden DÜŞÜRÜR; sahte
  `SeatAssignment` ASLA yazılmaz (student FK'sı + SNAPSHOT deseni).
- **İmza bloğu sözleşmesi**: `_calendar_signatures` çıktısı
  `{"chairs": [{"name", "role"}], "school_chair_name"}` — `calendar_pdf.html`
  bu iki anahtarı tüketir; kaynak değişse de sözleşme değişmez.

---

## 11. Çıkarım haritası (AYNEN / UYARLA / ALMA)

### AYNEN (kopyala; import yolları dışında dokunma)
OYS: `engine.py` (533) · `validator.py` (162) · `layout.py` (331) ·
`booklet.py` (225) · `word_template.py` (110) · `participants.py` (260) ·
rapor şablonları (11) + `booklet_overlay.html` + `calendar_pdf.html` +
`print/_design.css` · ders_yapisi saf parser'ları + normalize yardımcıları ·
`data/ders-cizelgeleri/*.md` · FE `planEdit.ts`, GROUP_TONES, REPORT_CATALOG,
RoomEditor/YerlesimPaneli grid kimliği kalıpları.
DD: `desktop/` tamamı (main, errors 0-8, lock, session_guard, integrity,
paths, logging_setup, server, window, django_bootstrap, version) ·
`packaging/veri_sizintisi.py` · fontconfig çift-düzeltme · pyinstaller spec
kalıbı · Inno/deb betikleri + kap-ici-test.sh · gates.sh · FE ui/ M3 kiti +
lib/ + KurulumKapisi + queryClient · koruma testleri (format.test.ts tarih
disiplini, App.test.tsx M3 token bütünlüğü) · updates.py · `shared/crypto.py`
+ `app_password` + GuvenlikKapisi (U3).

> **31.08.2026 sapması:** `engine.py` · `validator.py` · `layout.py` AYNEN
> sınıfından ÇIKTI. Gerekçe: kaçınılmaz komşu çiftlerin öğretmen masasına
> çekilmesi (kullanıcı isteği) motorun ceza fonksiyonuna dokunmayı gerektirdi;
> `layout._reference_cell` public `reference_cell` oldu (ikinci doğruluk
> kaynağı doğmasın diye). Sert kısıt, determinizm ve doğrulayıcı sözleşmesi
> DEĞİŞMEDİ — bkz. §4 ceza demeti. Kasım 2026 motor denetiminden beri çiftler masaya
> ÇEKİLMEZ (kullanıcı kararı): masaya uzaklık yalnız eşitlik bozar
> (`2026-11-motor-denetimi.md`).
>
> **20.09.2026 sapması (`booklet.py` — AYNEN sınıfında KALIR):** `CourseDoc`'a
> VARSAYILANLI tek alan eklendi (`backup: bool = True`) ve isimsiz yedek döngüsü
> `backup=False` dokümanı atlar. İmzalar, varsayılan davranış ve çıktı DEĞİŞMEDİ;
> alan yalnız bireysel soru dosyası için `False` verilir (§9). Emsal:
> `validator.PlacedStudent` etiket alanları — aynı "varsayılanlı genişletme" deseni.
> Soru PDF'i doğrulaması (`question_pdf.validate_question_pdf`) `services
> .upload_question_document`ten AYNEN taşındı; ders dosyası ve bireysel dosya
> ortak kullanır, kurallar ve ret metinleri aynıdır.

### UYARLA
`models.py` (created_by düşer; soft-delete + koşullu unique + SNAPSHOT kalır;
şifreli alanlar doğuştan; migration 0001'den) · `services.py` 2354 (Celery→
senkron; 5 köprü yerel arayüze — **fonksiyon imzaları korunarak**) ·
`services_calendar.py` (çekirdek aynen; onay tek-kullanıcı; bildirim dalı
silinir) · selectors/serializers/views/urls (izinler düşer; GET+POST tek-action
— Tur 644 dersi) · `reports.py` (zümre imza dalı; takvimde seçilen zümre yoksa
boş çizgi — B7 revizyonu) · FE `api.ts` →
DD authsuz istemci · `SinavSihirbazi` (Adım 0 beyan; sectionsApi yerel uca) ·
GozetmenlerPaneli (havuz = aktif personel − muaf) · SorularPaneli (senkron) ·
DD `backup.py` (iki kipte de günlük yedek) · DD import çekirdeği (veli/TCKN
alanları atılır; `_ensure_student_classes` → şube kataloğu tohumu) ·
ders_yapisi services (Python süzme; mükerrer + consolidate + CourseAlias).

### ALMA
`permissions.py`, boş `signals.py`, Celery `tasks.py`, `admin.py` · denetim
app'i + kvkk_scope kayıtları · bildirim modülü · gorevlendirme/program/zumre
köprü uçları · LessonGroup/LessonEnrollment/TeachingAssignment + btree_gist ·
`db_table='sinav_islemleri_course'` bagajı · e-Okul PDF parser'ları + AI ders
adı zinciri (v1) · FE useAuth/Bearer altyapısı · DD'den: Holiday/iş-günü
motoru, ClassResponsibility (tohum fikri hariç), year_rollover, imha, disiplin
app'i, guardian_* alanları.

---

## 12. Faz planı ve doğrulama kapıları

| Faz | İş | Kapı |
|---|---|---|
| **F0 İskelet** | DD'den şablon türetme; §2.3 kimlik sabitleri toplu değişimi; boş Django+FE ayakta; WeasyPrint requirements'a **F0'da** girer (hiddenimports/fontconfig erken yakalansın) | Windows exe açılır/kapanır; çıkış kodları 0-8 testleri; `--pdf-duman` (ĞÜŞİÖÇ + DejaVu /BaseFont) geçer; gates.sh yeşil |
| **F1 Çekirdek veri** | SchoolConfig + kurulum sihirbazı + health ucu; SchoolYear; Personnel; Student; **şifreleme + parola katmanı (doğuştan)**; import boru hattı (şablon + xlsx + pano); Course + MEB tohumu + CourseAlias; şube tohumu | dry-run/commit parite testleri; tohum idempotentliği; TR sütun eşleme; şifreli kipte ad-temelli selector testleri |
| **F2 Salon + motor** | ExamRoom + plan JSON + RoomEditor + preview-seats; engine/validator/layout/participants kopyası; generate-section-rooms | Saf motor test omurgası yeşil: aynı-seed determinizm, satranç modu, S-rota 2D tuzağı, pin sabitliği, rastgele senaryolarda ihlal=0 |
| **F2 eki (31.08.2026)** | Derslik kümeleri (Sabah/Öğle) + toplu atama; motor odak altyapısı (`reference_cell` → `RoomSeats.focus`) | Küme CRUD + toplu atama testleri; odak taşınması satranç modunda korunur; mevcut motor testleri DEĞİŞMEDEN yeşil |
| **F3 Oturum akışı** | 5 adımlı sihirbaz; ExamSession+Course (tek-seviyeli); dağıtım+seed; durum makinesi; PlacementRule 4 tip; takas; yoklama; SNAPSHOT. Sapma: katılımcı tipi yalnız LEVEL/SECTIONS — OYS'deki GROUPS (şube-içi grup) alınmadı (TB7); Adım 0 nakil özeti veri sorgusu yerine beyan + son içe aktarma tazeliği (B10) | Uçtan uca senaryo; onayda ihlal=0 şartı; arşivde mazeret güncellenebilir |
| **F3 eki (31.08.2026)** | Şube kümeleri; oturum planı kopyalama (`copy-plan`); koltuk sabitleme (BELIRLI_KOLTUK + ön/arka + tek başına); kaçınılmaz komşuların odağa çekilmesi | Küme→şube açılımı seviyeyle kesişir; kopyalama idempotent + şube yıllar arası yeniden eşlenir; sabit koltuk üç seed'de aynı; tek başına kardeş koltuğu kapatır; odak terimi ihlal sayısını ARTIRMAZ ve determinizmi bozmaz |
| **F4 Evrak seti** | R1-R5, R7-R9 + boş plan + tümü-ZIP; _design.css; ARCHIVED yeniden basım | Her raporda TR karakter duman testi; `text-transform` tarama testi; `|unlocalize` denetimi |
| **F5 Kitapçık** | R10 senkron + A4 ±6pt doğrulama + Word şablonu | Bant ≤ 40mm invariantı; sayfa kuralları; 90×4 < 30 sn |
| **F6 Takvim** | ExamCalendar + statutory_window + grid + günlük limit + slot→oturum + takvim PDF; **30.08.2026 eki:** hazırlayan makam (`authority`), düzenlenebilir dipnot, seçilen zümrelerden imza bloğu | Pencere hesabı + öğrenci-bazlı limit senaryoları; makam ızgara hücresinde + PDF etiketinde; üst makam günü çakışması uyarı üretir; seçili zümre PDF'e başkan adıyla basılır, seçim yoksa yedek dal |
| **F6 eki (31.08.2026)** | `Course.exam_mode` + çizelgenin isteğe bağlı "Sınav" sütunu + ada göre veri göçü; havuz otomatik doldurması ORTAK+YAZILI'ya daraldı; seçmeli seçim diyaloğu (seviye sekmeleri + kapsam) ve toplu ekleme ucu; takvim girdisinde katılımcı kapsamı (LEVEL/SECTIONS); tur 1-2 takviminde otomatik havuz tohumu (K19, §7.1) | Üç sütunlu çizelgeler DEĞİŞMEDEN çözülür; göç ada göre UYGULAMA/YOK işaretler ve geri alınabilir; fill-pool seçmeli/uygulama/sınavsız dersi ÇEKMEZ; toplu ekleme idempotent ve reddedilen kalem sessizce düşmez; şube kapsamı slottan üretilen oturuma taşınır; tur 3'te tohum koşmaz; `_daily_exam_load` değişmeden yeşil |
| **F6 eki-2 (03.09.2026)** | Ders saati ayarı (`daily_period_count` + `exam_period_nos`; varsayılan zil çizelgesi ondan türer) · aynı slotta kapsam kesişimi SERT kısıt · salon kapasitesi uyarısı · `is_pinned` sabitleme · `auto_place_entries` (FILL/REDISTRIBUTE) + `auto-place` ve `pin` uçları · kılavuz bölümü | Otomatik dağıtım günde ikiyi geçmez ve sınav saatleri dışına çıkmaz; üst makam sınavı yerleştirilmez, rapora gerekçesiyle düşer; sabitlenen girdi REDISTRIBUTE'ta yerinde kalır; kapsamı kesişen ikinci sınav 400 alır ve eski çakışmalar `calendar_validation`da görünür; aynı havuz → aynı dağıtım; `_daily_exam_load` DEĞİŞMEDEN yeşil |
| **F6 eki-3 (03.09.2026)** | Seçmeli ders şube kapsamı ders havuzuna taşındı (`CourseSectionOffering` = (ders, ders yılı, seviye) → şubeler; Ders Havuzu ekranında "Şubeler" sütunu + diyalog) · `fill_calendar_pool` şubesi tanımlı yazılı seçmelileri de çeker · seçmeli seçim diyaloğu ve toplu ekleme kapsamı katalogdan ön-doldurur · takvim girdisi kopyayı tutar, fark "özel" rozetiyle görünür | Kapsam yalnız SEÇMELİ derse yazılır ve tam değiştirme yapar; silinmiş şube okumada düşer; kapsamsız seçmeli havuza GİRMEZ ve `skipped`'a nedeniyle yazılır; gönderilen kapsam katalogu ezer ve rozet üretir; yıl geçişinde kopyalama yok (her yıl yeniden girilir) |
| **F3 eki-2 (18.09.2026)** | Saha vakası (TDE 9 + TDE 10 oturumu): "Ortak kitapçık" kutusu MEB'in "ortak sınav" terimiyle karışıp her satırda işaretlendi → iki seviye tek çakışma grubu sayıldı, ikinci soru dosyası reddedildi, dağıtımdan sonra geri yol yoktu. Düzeltme: bayrak ders-başı ayar (kardeşlere yayılır, ret kalktı; ekleme formundan çıktı), Sorular paneli aynı-kitapçık grubunu tek satırda gösterir, `revert_session_to_draft` (DAĞITILDI → TASLAK, "Taslağa al"), karma seviyeli evrakta ders adı seviyeli (`_seat_course_names`), R8 çok satırlı `{# #}` sızıntısı `{% comment %}` ile kapandı | Kardeş senkron + miras testi; taslağa alma yerleşimi siler ve tanımı korur, tam döngü yeniden dağıtılır; R1/R7 karma seviyede "Coğrafya — 9. Sınıf" basar; R8 çıktısında `{#` yok; FE: ders-başı kutu `updateCourse` çağırır, panelde tek satır/tek Yükle, "Taslağa al" onay diyaloğundan geçer |
| **Değerlendirme turu (18.09.2026)** | `docs/degerlendirme/2026-09-18-…` planının uygulanması. Doğruluk: silinmiş salonun evrakı, soru dosyasının diskten silinmesi + silme ucunda durum kapısı, yoklaması alınmış oturumda yeniden dağıtım/taslağa alma reddi, sabit koltukta takas reddi, oturum silinince kural/muafiyet temizliği, ölü oturum bağının takvimde serbest kalması (`has_live_session`), ders birleştirmede grup anahtarının yeniden yazılması, MEB dersinde ad değişikliği reddi, merkezî Django `ValidationError` çevirisi, eksik medya dosyasında Türkçe 404, ön-sürüm doğal sıralaması. Evrak: §9 "18.09.2026 evrak revizyonu". Dil: `docs/sozluk.md` bağlayıcı sözlük; iç kod ve `id=` sızıntıları temizlendi; mazeret etiketleri "Mazeretli/Mazeretsiz". Mevzuat: OKY seçilmiş maddeleri depoya alındı, tüm atıflar metinden doğrulandı. Süreç: `kapilar.yml` (kapı betiği CI'da), backend test kapsamı %88 → %92 | Her düzeltme kendi regresyon testiyle; sayfa bütçesi testleri GERÇEK uzunlukta ders adlarıyla; `bash scripts/gates.sh` uçtan uca yeşil |
| **F7 Gözetmen** | Elle atama; salon başına 1 + yedek; R6; yeniden dağıtımda sıfırlama | Ayar kapalıyken R6 katalogda görünmez |
| **F8 Bakım** | Günlük yedek+rotasyon (iki kip); F27 elle-tetik anonimleştirme; surum.json; updates.py+UpdateBanner | Eski exe yeni DB'yi açmaz; anonimleştirme sonrası yeniden basım kırılmaz |
| **F9 Paketleme** | PyInstaller onedir + Inno (yeni GUID, WebView2 gömülü) + .deb (bullseye; pango/fontconfig Depends); kap-ici-test debian 11+12; veri_sizintisi.py ×2 platform | Temiz Windows 11 ve Pardus 21'de: kurulum → sihirbaz → içe aktarma → dağıtım → R1 PDF uçtan uca |

## 13. Riskler

1. **hiddenimports körlüğü (DD borç K7):** WeasyPrint/pypdf/openpyxl zinciri
   spec'e elle eklenmezse testler geçer, paket sahada çöker → F0 pdf-duman kapısı.
2. **services.py köprü uyarlaması** en riskli kalem: fonksiyon imzaları
   korunmazsa motor/rapor testleri sessizce anlamını yitirir.
3. **Şifreleme bedeli (U3):** ad-temelli her sorgu Python'a taşınmalı;
   atlanan tek sorgu şifreli kipte sessiz boş sonuç verir (DD F5-D5 vakası).
   Selector disiplinini F1'den kurmak şart.
4. **Konservatif düşüş kaybı:** günlük limitte "kayıtsız ders = seviyenin
   tamamı" kuralı gevşetilirse mevzuat denetimi delinir. **31.08.2026 eki:**
   takvim girdisine şube kapsamı gelmesi bu kuralı DEĞİŞTİRMEZ — kapsam
   katılımcı önizlemesinde, slottan oturum üretiminde ve (03.09.2026'dan beri)
   aynı SLOT kesişimi sert kısıtında kullanılır; `_daily_exam_load` şube
   listesine bakmaz (TB10). **19.09.2026 eki:** seçmeli ders öğrenci listesi
   (§7.3) gerçek kayıt verisidir ve günlük limite girer — ama yalnız dersin o
   seviyedeki BÜTÜN kapsam şubelerinde liste varken; eksik listede düşüş aynen
   işler.
5. **Fontconfig/DejaVu:** fonts.conf'ta DOCTYPE kalırsa sessiz ret → bozuk
   Türkçe evrak; build.ps1 ezme adımı atlanmamalı. **30.12.2026 eki:** ayardaki
   yolların tümü ASCII olmalı. fontconfig UTF-8 yolu ANSI kod sayfasıyla açar;
   UCRT64 DLL'leriyle (beta.5) "Kelebek Sınav" klasöründe her PDF süreci çökertti.
6. **Kimlik çakışması:** Inno AppId GUID yenilenmez veya `DD_*` kalıntısı
   kalırsa iki uygulama aynı makinede veri karıştırır.
7. **UTC tarih tuzağı:** 00:00-03:00 arası bir gün geri kayma —
   format.test.ts koruma testi taşınmazsa sınav tarihli evrakta nüksedebilir.
8. **Okul türü verisi (U4):** 03.09.2026'dan itibaren sekiz türün çizelgesi
   gömülü (§7.2); kalan boşluklar (MTAL seçmeli/meslek dersleri, GSL önceki
   nesil) uyarıyla görünür, elle ekleme yolu açık.
9. **F27 geri dönüşsüz:** onay diyaloğu + aday listesi olmadan tetiklenirse
   veri kaybı şikâyeti kaçınılmaz.
10. **Takvim damgaları:** tek-kullanıcı sadeleştirmesi onaylayan/tarih
    damgalarını silerse basılan takvim PDF'inin resmî değeri düşer.

## 14. Açık işler / teknik borç başlangıcı

- e-Okul PDF parser'ları (şube listesi, personel) → v2 adayı. (Seçmeli Ders
  Öğrencileri raporu 19.09.2026'dan beri PDF'ten okunur — Excel ihracında ders
  adı yok, §6.)
- Okul türü çizelgeleri: sekiz tür gömülü (§7.2, 03.09.2026). Kalan
  küratörlük: GSL önceki nesil çizelgeleri (2023/41, 2024/46; Spor'unki
  19.09.2026'da TTK 2026/102-103 ile gereksizleşti), MTAL
  seçmeli dersler tablosu (2026/62 — taranmış PDF, OCR/elle aktarım gerekir),
  hazırlıklı MTAL (2024/42, 2026/63), ÖP Fen/SBL (2025/24-25), ÖP hazırlıklı
  Anadolu Lisesi (2026/104). Meslek dersleri
  özel: ortak sınavın en az biri uygulamalı yapılır (ÖDY md. 5/1-h) —
  sınıflama zümre kararına bağlı, katalogla taşınmaz.
- Ortaokul/ilkokul kademesi → seviye kümesi parametrik olduğunda değerlendirilir.
- okulapp.org yayın alanı: sürüm kartı + tanıtım sayfaları (DD deseni;
  `okulapp.org/CLAUDE.md` "Ortak çalışma düzeni"ne tabi).
