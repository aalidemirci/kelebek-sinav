# Kelebek Sınav

Liseler için **tamamen çevrimdışı, tek kullanıcılı** kelebek sınav planlama
masaüstü uygulaması (Windows 10/11 + Pardus 23).

- Ortak sınav takvimini mevzuat pencerelerine göre planlar (öğrenci bazlı
  günlük sınav limiti denetimiyle),
- öğrencileri kelebek düzeniyle salonlara dağıtır (deterministik, seed'li,
  bağımsız doğrulayıcılı),
- tüm salon ve takvim evrakını A4 PDF olarak üretir: oturma planı, yoklama,
  evrak sayımı ve teslim zinciri **tek salon evrakında** birleşiktir (çift yüz
  basıldığında salon başına bir kâğıt); ayrıca şube duyurusu, ihlal tutanağı,
  görevlendirme yazısı ve kişiselleştirilmiş soru kitapçıkları,
- programın kendi içinde adım adım bir **kullanım kılavuzu** taşır (mevzuat
  dayanaklarıyla; çevrimdışı).

Veri kurumda kalır: tek yerel SQLite dosyası, telemetri yok. Program internete
yalnız güncelleme için çıkar: GitHub'daki son sürümü anonim olarak sorar
(çevrimdışıyken sessizce atlanır), Windows'ta siz isterseniz yeni kurulum
dosyasını da indirir; ikisi de kişisel veri taşımaz. Öğrenci/öğretmen verisi
e-Okul raporlarından (XLS/XLSX, seçmeli dersler için PDF) ya da panodan içe
aktarılır; ders havuzu MEB ders çizelgesinden
okul türü ve kademeye göre tohumlanır. Opsiyonel uygulama parolası ile alan
şifrelemesi ve şifreli yedek.

**Durum:** Program beta aşamasındadır; son sürüm 2026.12.0-beta.6 (30.12.2026).
Bütün sürümlerin değişiklikleri [sürüm notlarındadır](CHANGELOG.md). Eylül
değerlendirmesinden bu yana eklenen başlıca özellikler:

- Bakanlığın **OYSS** takvimi (1. dönem 1. ve 2. yazılı) resmî gün ve ders
  saatleriyle takvime yerleşir; OYSS soru kâğıdına öğrenci bilgisi basılır.
- **BEP ve kalıcı sınav tedbirleri** (ayrı salon, ön sıra, ek süre, okuyucu ve
  yazıcı desteği) ile **sınav muafiyeti** öğrenciye bir kez girilir, bütün
  oturumlarda geçerli olur.
- Salon evrakının oturma planı **öğrenci fotoğraflı** basılabilir; yoklama aynı
  planın üstünde alınır.
- Dağıtımda **kız/erkek ayrışması**, **şube dağılımı** ve **yakınlık önceliği**
  seçilebilir; kural ihlali kalan oturum, idarenin açık kabulüyle onaylanabilir.
- Sınava girmeyenler için **mazeret takibi** ve mazeret sınav takvimi vardır.
- Genel Bakış, bekleyen işleri ve sıradaki sınav günlerini gösterir.
- Linux paketi Pardus 23 (Debian 12) tabanındadır; Pardus 21 desteklenmez.

Önceki durum: Değerlendirme turu tamamlandı (19.09.2026): program mimari, doğruluk,
evrak ve dil yönünden baştan sona gözden geçirildi
([rapor ve plan](docs/degerlendirme/2026-09-18-degerlendirme-ve-gelistirme-plani.md)).
Aynı dersin iki sınıf düzeyinde sınavı olan oturumlarda soru dosyası yükleme
hatası giderildi; dağıtılmış oturum **taslağa alınabiliyor** ya da tek düğmeyle
**yeniden dağıtılabiliyor**. Evrakta **sınav süresi** ve karma oturumlarda sınıf
düzeyi basılıyor; karışık salonlarda ders adı yerine açıklamalı **ders kodu**
kullanıldığı için 40 öğrencilik salon evrakı gerçek ders adlarıyla da iki yaprakta
kalıyor. Hata ve uyarı metinleri iç kimlik yerine salon adı, ders adı ve okul
numarasıyla konuşuyor; arayüz dili tek bir [sözlüğe](docs/sozluk.md) bağlandı.
Yeniden dağıtımdan sonra eski kitapçık paketleri uyarıyla işaretleniyor; Pardus'ta
güncelleme ekranı artık Windows kurulum dosyası önermiyor. Mevzuat atıflarının
tamamı depodaki resmî metinlerden doğrulandı (`docs/mevzuat/`); kalite kapıları
her değişiklikte GitHub'da da koşacak biçimde iş akışına bağlandı.

Önceki durum: Seçmeli dersin **hangi şubelerin aldığı artık ders havuzunda**
tanımlanıyor (03.09.2026): idareci bunu bir kez girer, dört sınav takvimi de
kullanır — takvim havuzu şubesi tanımlı seçmelileri kapsamıyla birlikte
kendiliğinden alır, seçmeli seçim penceresi kutuları dolu getirir. Takvim
girdisi kendi kopyasını tutmaya devam ediyor (onaylı takvimin kapsamı
katalog değişince geriye dönük kaymaz); bir sınava mahsus istisna yaparsanız
havuz tablosunda "özel" rozetiyle görünür. Şubesi girilmemiş seçmeli havuza
girmez, gerekçesiyle raporlanır.

Önceki durum: Sınav takvimi **otomatik kurulabiliyor** (03.09.2026): havuzdaki
sınavlar tek düğmeyle hafta içi günlere ve okulun sınav saatlerine dağıtılıyor —
aynı öğrenciye günde ikiden fazla sınav düşmüyor, kapsamı kesişen iki sınav aynı
saate konmuyor, üst makam sınavı olan güne okul sınavı yazılmıyor ve
Bakanlık/İl/İlçe sınavları hiç yerleştirilmiyor (tarihleri kılavuzlarında).
Elle koyduğunuz sınavlar **kendiliğinden sabitleniyor**: "sabitler hariç yeniden
dağıt" kipi kilitli sınavları yerinde bırakıyor, beğenilmeyen dağıtım tekrar
çalıştırılabiliyor. İşlem sonunda yerleşemeyenleri gerekçesiyle listeleyen bir
rapor açılıyor. Aynı saate kapsamı kesişen iki sınav koymak artık **reddediliyor**
(9/A Almanca ile 9/B Fransızca yan yana durabilir); aynı saatteki mevcut salon
kapasitesini aşarsa uyarı çıkıyor. Okulun **günlük ders saati sayısı** ve **sınav
yapılabilecek ders saatleri** ayara girdi — genel liselerde gün 8 saat, mesleki
ve teknik programlarda atölye günleriyle değiştiği için sorulur.

Önceki durum: Ders havuzu okul türüne göre türetiliyor (03.09.2026): sekiz
ortaöğretim türünün (Anadolu, Fen, Sosyal Bilimler, Anadolu İmam Hatip,
Mesleki ve Teknik Anadolu, Çok Programlı Anadolu, Güzel Sanatlar, Spor
liseleri) TTK haftalık ders çizelgeleri hazırlık varyantları ve bölümleriyle
program dosyası olarak gömüldü; havuz, okul türü + hazırlık sınıfı + ders
yılından **yürürlükteki çizelge**ye göre senkronlanır (hazırlıksız okulda
artık "Hazırlık" seviyesi görünmez). **Kademeli dönüşüm** için seviye bazlı
çizelge ataması eklendi (ör. 9. sınıf Fen Lisesi, 10-12 Anadolu Lisesi;
MTAL'de üç nesil aynı anda); çok programlı okul aynı seviyeye birden çok
çizelge işaretler. Ders havuzu ekranı yürürlükteki çizelgeyi TTK karar
dayanağıyla gösterir, çizelge dışı kalan dersleri rozetler.

Önceki durum: Yerleşim ve seçim akışı genişletildi (31.08.2026): şubeler
(Sayısal/Eşit Ağırlık/Dil) ve derslikler (Sabah/Öğle — ikili eğitimde salon
listesi kalabalıklaşıyor) **kümelenebiliyor** ve sihirbazda tek tıkla
seçiliyor; engelli ya da özel durumu olan öğrencilerin **salonu ve koltuğu
sabitlenebiliyor** (seçim yapılmazsa kendi dersliğinde, arka sırada, tek
başına); bir oturumun ders + şube ve derslik planı **başka oturumdan
kopyalanabiliyor**. O sürümde öğrenci sayıları karışmaya elverişli olmadığında
aynı sınava giren kaçınılmaz komşuluklar öğretmen masasına yakın sıralara
çekiliyordu; bugün çekilmiyor, masaya uzaklık yalnız iki yerleşim başka her
bakımdan denkse birini seçtirir.

Önceki durum: Sınav takvimi genişletildi (30.08.2026): takvim girdisine **sınavı
hazırlayan makam** eklendi (Okul / Bakanlık / İl MEM / İlçe MEM) — üst makam
sınavları ızgarada rozetle, PDF'te ayrı biçimde görünür ve aynı güne okul sınavı
konursa program uyarır; takvimin altına kullanıcı tarafından düzenlenebilir bir
**dipnot** basılır (varsayılanı mazeret sınavı takvimini ve kılavuz tarihlerini
söyler); imza bloğundaki **zümreler artık seçilebilir** — zümreler ve başkanları
Ayarlar → Zümreler ekranında personel listesinden tanımlanır. Ayrıca programa
adım adım **Kullanım Kılavuzu** sayfası eklendi.

Önceki durum: F9 (paketleme) tamamlandı — Windows setup.exe (WebView2 gömülü,
yönetici gerektirmez) + portable.zip ve Linux .deb + .tar.gz yerel olarak
üretildi; temiz debian:11/12 kaplarında kurulum → Türkçe PDF → `--autotest`
provaları ve Windows 11'de paketten gerçek pencere açılışı (kurulum sihirbazı)
doğrulandı. (Pardus 21 / Debian 11 desteği 19.12.2026'da bırakıldı; paket artık
Pardus 23 / Debian 12 tabanındadır.) F9 denetimi zincirdeki bayat noktaları kapattı: Pardus 21
SQLite'ında (`serialize` yok) yedek çöküşü, işlevsiz Inno AppMutex, CI'da
`backend/**` değişikliklerinin paket kapısını tetiklememesi, VERSION↔etiket
kapısı, `.ksbak`/medya sızıntı taraması, `docs/kurulum.md`. Önceki fazlar:
bakım (F8), gözetmen (F7), takvim (F6), kitapçık (F5), evrak seti (F4),
oturum akışı (F3), salonlar + motor (F2). Kalan saha adımı: gerçek Pardus 23
masaüstünde pencere/Qt provası (packaging/README.md "doğrulanmamış" listesi).
F9 sonrası: e-Okul'un **Excel raporları artık değiştirilmeden** yükleniyor —
sınıf listesi (OOG01001R020) ve personel listesi (OOK01001R1) `.XLS` biçiminde
iner, şube blokları ve sayaç dipnotları otomatik çözülür; şube harfleri Türk
alfabesine göre ayrışır (`10/I` ile `10/İ` ayrı sınıflardır).
Plan: [docs/tasarim/2026-08-29-genel-tasarim.md](docs/tasarim/2026-08-29-genel-tasarim.md)

## Köken

İş mantığı [okulapp (OYS)](https://github.com/aalidemirci/okulapp)
`sinav_islemleri` + `ders_yapisi` modüllerinden, masaüstü/paketleme/arayüz
iskeleti disiplin-defteri-codex projesinden türetilir. Ayrıntı: tasarım
belgesi §11 (AYNEN/UYARLA/ALMA haritası).
