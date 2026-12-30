# Kelebek Sınav — Kurulum ve Sorun Giderme Kılavuzu

Bu kılavuz programı kuracak kişi içindir; okul bilişim sorumlusuna da "Çıkış
kodları" bölümü ayrılmıştır. Program **tamamen çevrimdışı** çalışır: hiçbir
veri okul dışına çıkmaz, telemetri yoktur. Program internete yalnız güncelleme
için çıkar: açılışta (bağlantı varsa) ya da siz Ayarlar → Güncelleme'den
denetlediğinizde GitHub'daki son sürümü anonim olarak sorar; Windows'ta siz
"Doğrula ve indir"e basarsanız yeni kurulum dosyasını da indirir. İkisi de
kişisel veri taşımaz; çevrimdışıyken denetim sessizce atlanır.

## 1. Hangi dosyayı indirmeliyim?

Paketler [okulapp.org/kelebek-sinav](https://okulapp.org/kelebek-sinav)
sayfasından ve GitHub Releases'tan indirilir; ikisindeki paketler aynıdır. Okul
ağında GitHub engelliyse siteyi kullanın.

| Dosya | Kimin için |
|---|---|
| `kelebek-sinav-<sürüm>-win64-setup.exe` | Windows 10/11 — önerilen kurulum |
| `kelebek-sinav-<sürüm>-win64-portable.zip` | Windows — kurulumsuz, USB'den |
| `kelebek-sinav_<sürüm>_amd64.deb` | Pardus 23 ve Debian 12 tabanlılar — önerilen |
| `kelebek-sinav-<sürüm>-linux-x64.tar.gz` | Linux — yönetici parolası olmadan |
| `SHA256SUMS-<sürüm>.txt` (GitHub'da `SHA256SUMS.txt`) | İndirilen dosyayı doğrulamak için (bkz. §8) |

Beta sürümlerin `.deb` dosyasında sürüm yalnız noktayla yazılır: 2026.12.0-beta.6
için dosya adı `kelebek-sinav_2026.12.0.beta.6_amd64.deb` olur. Komutlarda
indirdiğiniz dosyanın adını kullanın.

## 2. Windows kurulumu

### 2.1 Kurulum paketi ile (önerilen)

1. `kelebek-sinav-<sürüm>-win64-setup.exe` dosyasını indirin ve çalıştırın.
2. Kurulum **yönetici parolası istemez**; program
   `%LOCALAPPDATA%\Programs\Kelebek Sınav` altına kurulur.
3. Bilgisayarda Microsoft Edge WebView2 yoksa kurucu sessizce kurar
   (paketle gelir; Windows 11'de genellikle zaten kuruludur).
4. Program açıkken yükseltme yapmayın — kurucu açık programı algılar ve
   kapatmanızı ister.

İmzasız paket olduğu için SmartScreen "tanınmayan uygulama" uyarısı verebilir:
"Ek bilgi" → "Yine de çalıştır". Kuruluma güvenmek için önce §8'deki SHA-256
doğrulamasını yapın.

### 2.2 Taşınabilir sürüm (kurulum yapmadan)

`...portable.zip` dosyasını bir klasöre açın, `kelebek-sinav.exe`'yi
çalıştırın. Veriler yine `%LOCALAPPDATA%\KelebekSinav` altına yazılır — zip'i
silmek verileri silmez.

## 3. Pardus / Linux kurulumu

### 3.1 `.deb` paketi ile (önerilen)

```bash
sudo apt install ./kelebek-sinav_<sürüm>_amd64.deb
```

Bağımlılıklar (pango, fontconfig, DejaVu fontları, Qt sistem kütüphaneleri)
dağıtımın deposundan otomatik kurulur. Program menüde "Kelebek Sınav" olarak
görünür; uçbirimden `kelebek-sinav` ile de açılır.

### 3.2 Taşınabilir arşiv ile (yönetici parolası olmadan)

```bash
tar -xzf kelebek-sinav-<sürüm>-linux-x64.tar.gz
cd kelebek-sinav-<sürüm>
./kur.sh
```

`kur.sh` programı `~/.local/opt` altına kopyalar, menü kaydını ve
`~/.local/bin/kelebek-sinav` bağlantısını ekler. Kaldırmak için `./kaldir.sh`.

### 3.3 Yeni sürüme geçiş (Windows ve Pardus)

Program yeni sürümü Ayarlar → Güncelleme ekranında ve açılıştaki bantta haber
verir. Verileriniz kurulum klasörünün dışında durduğu için güncelleme onlara
dokunmaz; yine de program her sürüm geçişinden önce kendiliğinden bir yedek alır.

- **Windows:** "Doğrula ve indir" kurulum dosyasını bütünlüğünü doğrulayarak
  indirir. Programı kapatın, indirilen dosyayı çalıştırın; eski sürümün üzerine
  kurulur.
- **Pardus / Linux:** Uygulama içi indirme yoktur (o düğme Windows kurulum
  dosyasına özgüdür). Yeni `.deb` dosyasını indirip §3.1'deki komutla kurmanız
  yeterlidir — `apt` eski sürümü kendisi yükseltir. Taşınabilir arşivde yeni
  arşivi açıp `./kur.sh` çalıştırın.

## 4. İlk açılış

1. Program yerel bir pencere açar (tarayıcı gerekmez; hiçbir port dışarıya
   açılmaz — sunucu yalnız 127.0.0.1'de, rastgele boş bir portta çalışır).
2. Kurulum sihirbazı okul bilgilerini, ders yılını ve dönemleri sorar.
3. Öğrenci/öğretmen listelerini aktarırsınız (TCKN hiç istenmez ve tutulmaz).
   En kısa yol, e-Okul raporunu **Excel olarak indirip olduğu gibi yüklemek**:
   - öğrenci: *Öğrenci İşlemleri → Raporlar → OOG01001R020 — Sınıf/Şube
     Öğrenci Listesi* (şube blokları ve sayaç dipnotları otomatik çözülür),
   - öğretmen: *Kurum İşlemleri → Raporlar → OOK01001R1 — Personel Listesi*.

   Dosyayı açıp düzenlemeniz, sütun silmeniz ya da `.xlsx` olarak kaydetmeniz
   **gerekmez** (e-Okul dosyaları `.XLS` uzantısıyla iner; program ikisini de
   okur). Alternatifler: uygulamanın kendi Excel şablonu veya tabloyu panoya
   kopyalayıp yapıştırmak. Aktarmadan önce **Önizle** ile kaç kayıt geleceğini
   görebilirsiniz — önizleme hiçbir şey yazmaz.
4. Ders havuzu, seçtiğiniz okul türünün yürürlükteki MEB haftalık ders
   çizelgesinden kendiliğinden dolar (Anadolu, Fen, Sosyal Bilimler, Güzel
   Sanatlar, Spor, Anadolu İmam Hatip, Mesleki ve Teknik Anadolu ve Çok
   Programlı Anadolu liseleri;
   hazırlık sınıflı programlar dahil). Okulunuzda seviyeye göre farklı
   çizelge uygulanıyorsa Ayarlar'dan seviye-program eşlemesini yaparsınız.
   Program/proje uygulayan Anadolu İmam Hatip Lisesi (spor, musiki, görsel
   sanatlar, ilahiyat odaklı hafızlık, fen ve teknoloji, çocuk gelişimi, Kur'an
   eğitim merkezi, fen ve sosyal bilimler) kendi program çizelgesini aynı yerden,
   "Sınıf düzeyine göre özelleştir" ile ana çizelgenin yanına işaretler;
   işaretlenmeyen programın dersleri havuza girmez.

   Seçmeli dersi şubenin yalnız bir kısmı alıyorsa (9/A'da bir grup Kur'an-ı
   Kerim, bir grup Peygamberimizin Hayatı) öğrenci listesini e-Okul'dan alın:
   *Öğrenci Seçmeli Derslerini Belirle ekranı → Raporlar → OOK10002R010 -
   Seçmeli Ders Öğrencileri* raporunu **PDF** olarak kaydedip Ders Havuzu'ndaki
   "e-Okul'dan seçmeli öğrencileri aktar" düğmesiyle yükleyin (Excel çıktısında
   ders adları yoktur). Öğrenciler okul numarasıyla eşleştiği için bunu öğrenci
   listesinden sonra yapın. Aktarım yalnız raporda geçen şubeleri yeniler; raporu
   tek bir sınıf düzeyi için almak öbür düzeylerin listesini silmez.

   Salon evrakının oturma planında ve Yoklama ekranında öğrenci fotoğrafı
   görünsün isterseniz (isteğe bağlı) e-Okul'da *Öğrenci İşlemleri → Raporlar
   → OOG01001R080 - Fotoğraflı Öğrenci Listesi* raporunu **Excel** olarak indirip Kişiler
   ekranındaki "Öğrenci fotoğrafları" kartından yükleyin. e-Okul bu raporu sınıf
   düzeyi başına verir: her düzeyin dosyasını ayrı ayrı aktarın. Fotoğraflar
   okul numarasıyla eşleştiği için bunu da öğrenci listesinden sonra yapın.
   Fotoğraflar yalnız bu bilgisayarın veritabanında durur ve yedeğe girer.
5. İsterseniz Ayarlar → Güvenlik'ten **uygulama parolası** kurarsınız: ad-soyad
   alanları ve öğrenci fotoğrafları şifrelenir, size TEK SEFERLİK bir kurtarma
   anahtarı verilir — yazdırıp güvenli bir yerde saklayın.

## 5. Verileriniz nerede? Yedekleme

| İçerik | Windows | Pardus/Linux |
|---|---|---|
| Veritabanı + ayarlar | `%LOCALAPPDATA%\KelebekSinav\data` | `~/.local/share/kelebek-sinav/data` |
| Otomatik yedekler | `%LOCALAPPDATA%\KelebekSinav\backups` | `~/.local/share/kelebek-sinav/backups` |
| Günlükler | `%LOCALAPPDATA%\KelebekSinav\logs` | `~/.local/state/kelebek-sinav/logs` |

Program **her gün ilk açılışta** otomatik yedek alır (`gunluk-<tarih>.ksbak`),
yedekleri 14 gün saklar ve her sürüm güncellemesinden önce ayrıca bir yedek
bırakır (`pre-migrate-<sürüm>-<tarih>.ksbak`, son 5 adet).

Yedeğin biçimi güvenlik ayarınıza bağlıdır:

* **Uygulama parolası KURULU DEĞİLSE** yedek düz bir SQLite kopyasıdır —
  §5.1'deki yeniden adlandırma yöntemiyle doğrudan geri dönülür.
* **Uygulama parolası KURULUYSA** yedek X25519 + AES-256-GCM ile şifrelidir;
  içeriği ancak parolanız (veya kurtarma anahtarınız) ile açılabilir. Ayarlar →
  Güvenlik'ten istediğiniz an elle şifreli yedek indirip USB'ye alabilirsiniz.

Yedekler bilgisayarın kendisindedir: ayda bir `backups` klasörünü USB belleğe
kopyalamayı alışkanlık edinin.

**Uygulama parolası kuruluysa `data` klasöründeki `guvenlik.json` dosyası
kayıtların anahtarını taşır.** Bilgisayar değiştirirken `data` klasörünü bu
dosyayla birlikte taşıyın. Dosya silinir ya da bozulursa program parolasız
çalışmaya DÖNMEZ; "Güvenlik dosyası bulunamadı ya da okunamıyor" ekranı açılır.
Çıkış yolu dosyanın sağlam kopyasını geri koymak ya da o ekrandan bir yedeği
geri yüklemektir: her şifreli yedek güvenlik dosyasını da içinde taşır.

**Görev devrinde** kurtarma anahtarını Ayarlar → Güvenlik → "Kurtarma
anahtarını yenile" ile yenileyin; parolayı değiştirmek eski kurtarma anahtarını
geçersiz kılmaz. Yenilemeden önce alınmış yedekler ve `data` klasöründeki
`guvenlik-arsiv-*.json` dosyaları eski anahtarla açılmaya devam eder (kayıtların
anahtarı değişmez); bu yedekleri ve eski kâğıdı buna göre saklayın.

### 5.1 Yedekten geri dönme

**Program açılıyorsa** Ayarlar → Güvenlik'teki **"Yedekten geri yükle"** kartını
kullanın: günlük yedeklerden birini seçin ya da elinizdeki `.ksbak` dosyasını
yükleyin, sonra programı kapatıp yeniden açın. (Windows'ta bu yol
2026.12.0-beta.6 ve sonrasında çalışır; daha eski sürümde aşağıdaki aracı
kullanın.)

**Program açılmıyorsa** yedekten dönüş için kendi aracı vardır — düz VE şifreli
yedekleri açar, elle dosya kopyalamak gerekmez:

* **Windows:** Başlat menüsündeki **"Kelebek Sınav — Yedekten Geri Yükle"**
  kısayolunu çalıştırın. (Program PATH'e eklenmez; komut istemi kullanacaksanız
  kurulum klasöründeki exe'yi tam adıyla çağırın:
  `"%LOCALAPPDATA%\Programs\Kelebek Sınav\kelebek-sinav.exe" --geri-yukle`)
* **Pardus/Linux:** uçbirimden `kelebek-sinav --geri-yukle`

Araç yedekleri en yeniden eskiye listeler; seçtiğiniz yedek veritabanının
yerine konur. Şifreli yedekler için uygulama parolanız (parola sonradan
değiştiyse yedeğin alındığı dönemdeki parola da denenebilir) ya da kurtarma
anahtarınız sorulur. Mevcut (bozuk) veritabanı SİLİNMEZ — `db-onceki-<tarih>`
adıyla `data` klasöründe saklanır. İşlem bitince programı normal açın.

Parolasız kipte alınmış (düz) bir yedeği elle de döndürebilirsiniz: programı
kapatın, varsa eski `db.sqlite3`, `db.sqlite3-wal` ve `db.sqlite3-shm`
dosyalarını başka bir klasöre taşıyın (silmeyin — WAL/SHM kalıntıları yeni
dosyayla eşleşirse veriyi bozar), sonra yedeği `data` klasörüne `db.sqlite3`
adıyla kopyalayın. Araç bu adımların hepsini kendisi yaptığı için her iki
kipte de daha güvenlidir.

### 5.2 Bütün verileri silip temiz başlama

Programı kapatın ve yukarıdaki tablodaki üç klasörü silin. Bu işlem GERİ
ALINAMAZ — önce `backups` klasörünü bir yere kopyalayın.

## 6. Sık karşılaşılan sorunlar

### 6.1 "Microsoft Edge WebView2 bulunamadı" (Windows)

Kurulum paketi WebView2'yi kendisi kurar; taşınabilir sürümde eksikse program
Türkçe yönlendirme verir. Microsoft'un sayfasından "Evergreen Bootstrapper"
indirip kurun, programı yeniden açın.

### 6.2 "Kelebek Sınav zaten çalışıyor"

Aynı anda tek kopya açılabilir. Pencere görünmüyorsa oturumu kapatıp açın veya
görev yöneticisinden `kelebek-sinav` sürecini sonlandırın.

### 6.3 "Veri dosyası bozuk görünüyor"

Program veriyi korumak için açılmamıştır. §5.1'deki adımlarla son sağlam
yedeğe dönün. Bozuk dosyayı silmeyin; bir kopyasını saklayın.

### 6.4 "Bu veri, programın daha yeni bir sürümüyle oluşturulmuş"

Bilgisayardaki program eski, veri yeni. Programı son sürüme güncelleyin
(indirme yerleri: §1); veri dosyasına dokunmayın.

### 6.5 PDF üretilmiyor veya Türkçe karakterler bozuk

Önce programı son sürüme güncelleyin: 2026.12.0-beta.5, Windows'ta PDF
hazırlarken kapanıyordu; beta.6'da düzeltildi. Sorun sürerse iki teşhis kipi
vardır. `--pdf-duman` deneme PDF'i üretip denetler; `--bagimlilik-duman` PDF
üretmez, yalnız paketin eksiksiz kurulup kurulmadığına bakar. İkisi de
kayıtlarınıza dokunmaz.

**Windows (PowerShell):** program ekrana yazı yazmaz, sonucu yalnız çıkış
koduyla bildirir. Aşağıdaki komutlar bitmesini bekleyip kodu gösterir:

```powershell
(Start-Process "$env:LOCALAPPDATA\Programs\Kelebek Sınav\kelebek-sinav.exe" "--pdf-duman" -Wait -PassThru).ExitCode
```

```powershell
(Start-Process "$env:LOCALAPPDATA\Programs\Kelebek Sınav\kelebek-sinav.exe" "--bagimlilik-duman" -Wait -PassThru).ExitCode
```

Taşınabilir sürümde tırnak içine `kelebek-sinav.exe`nin açtığınız klasördeki tam
yolunu yazın. Deneme PDF'i `%TEMP%\kelebek-sinav-pdf-duman.pdf` adıyla oluşur.

**Pardus/Linux (uçbirim):**

```bash
kelebek-sinav --pdf-duman deneme.pdf; echo "çıkış kodu: $?"
kelebek-sinav --bagimlilik-duman; echo "çıkış kodu: $?"
```

İki komutta da 0 sorun yok demektir. `--bagimlilik-duman` 10 verirse pakette bir
parça eksiktir: kurulum dosyasını yeniden indirip kurun. `--pdf-duman` 0'dan
farklı bir kod verirse (8 ya da eksi işaretli büyük bir sayı) kodu, §5'teki
günlük klasöründeki dosyalarla birlikte bildirin; Pardus/Linux'ta komutun ekrana
yazdıklarını da ekleyin.

### 6.6 Program hiç açılmıyor, hata da vermiyor

`logs/uygulama.log` dosyasının son satırlarına bakın ve bilişim sorumlusuna
iletin. Veri klasörü OneDrive/Dropbox gibi bir eşitleme klasörünün altındaysa
program uyarı günlükler — eşitleme açık SQLite dosyasını bozabilir; veri
klasörünü eşitleme kapsamından çıkarın.

### 6.7 Program çalışırken aniden kapandı

Böyle bir kapanma çoğunlukla PDF üretimini yapan alt katmandaki bir hatadır ve
`logs/uygulama.log`a düşmez. Program her açılışta `logs/cokme.log` dosyasına bir
satır ekler; ani kapanmada o anın teknik kaydı (hangi program parçasının
çalıştığı) bu satırın altına yazılır. Dosya ad, numara gibi kişisel veri
içermez; iki günlük dosyasını birlikte bilişim sorumlusuna iletin.

Programın evrak, kitapçık ve takvim PDF'lerini aynı anda değil **sırayla**
ürettiğini bilin: bir PDF hazırlanırken istenen ikincisi, birincinin bitmesini
bekler.

## 7. Çıkış kodları (bilişim sorumlusu için)

`kelebek-sinav --autotest` pencere açmadan tüm açılış zincirini koşar ve
aşağıdaki kodlardan biriyle çıkar:

| Kod | Anlamı | Yapılacak |
|---|---|---|
| 0 | Açılış sağlıklı | — |
| 1 | Beklenmeyen hata | `logs/uygulama.log` son satırları |
| 2 | Program zaten çalışıyor | §6.2 |
| 3 | Veritabanı bozuk | §5.1 yedekten dönüş |
| 4 | Veri, programdan yeni sürümle yazılmış | programı güncelle (§6.4) |
| 5 | Veritabanı güncellenemedi (migrate) | `backups` içindeki `pre-migrate-*` yedeğine §5.1 ile dönüş* |
| 6 | Yerel sunucu başlatılamadı | güvenlik yazılımı 127.0.0.1'i engelliyor olabilir |
| 7 | WebView2/pencere motoru yok | §6.1 |
| 8 | PDF duman testi başarısız | §6.5 |
| 9 | Geri yükleme (`--geri-yukle`) başarısız | parola/kurtarma anahtarını doğrulayıp yeniden deneyin; `logs/uygulama.log` |
| 10 | Bağımlılık duman testi başarısız (`--bagimlilik-duman`) | paket eksik üretilmiş; yeniden indirip kurun (§6.5) |

\* Yedekler şifreli de olsa geri yükleme aracı açar — §5.1.

## 8. İndirilen dosyayı doğrulama

Paketler imzasızdır; bütünlüğü özet dosyasıyla doğrulayın. Dosyanın adı sitede
`SHA256SUMS-<sürüm>.txt`, GitHub'da `SHA256SUMS.txt`dir; içerikleri aynıdır.
Aşağıdaki komutta indirdiğiniz dosyanın adını yazın.

Windows (PowerShell):

```powershell
Get-FileHash .\kelebek-sinav-<sürüm>-win64-setup.exe -Algorithm SHA256
```

Linux:

```bash
sha256sum -c SHA256SUMS-<sürüm>.txt --ignore-missing
```

Windows'ta çıkan özet, dosyadaki satırla aynı olmalıdır (büyük/küçük harf farkı
önemsizdir). Linux'ta komut dosya adının yanına `OK` (Türkçe sistemde `TAMAM`)
yazar.

## 9. Programı kaldırma

* **Windows (kurulum paketi):** Ayarlar → Uygulamalar → Kelebek Sınav →
  Kaldır.
* **Windows (taşınabilir):** klasörü silin.
* **Pardus/Linux (.deb):** `sudo apt remove kelebek-sinav`
* **Linux (taşınabilir):** arşivdeki `./kaldir.sh`

Kaldırma işlemi **verilerinizi silmez** — sınav kayıtları ve yedekler §5'teki
klasörlerde durmaya devam eder.
