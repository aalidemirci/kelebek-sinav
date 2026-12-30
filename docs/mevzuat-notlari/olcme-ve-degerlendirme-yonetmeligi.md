# Ölçme ve Değerlendirme Yönetmeliği — 14.11.2026 değişikliğinin programa karşı okunması

Yönetmeliğin tam metni: [`docs/mevzuat/meb-olcme-ve-degerlendirme-yonetmeligi.md`](../mevzuat/meb-olcme-ve-degerlendirme-yonetmeligi.md).
Bu dosya metin DEĞİLDİR (kısaltma: **ÖDY**; bu dosyada adı yazılmayan "md." ÖDY'dir).
Değişiklik Resmî Gazete 14.11.2026 / 33430'dadır; okuma 30.12.2026'da yapıldı. Eski metin
git geçmişindedir (30.12.2026'dan önceki işlemeler).

## Yeri değişen hükümler (atıflar düzeltildi)

| Hüküm | Eski yer | Yeni yer |
|---|---|---|
| Kaynaştırma/bütünleştirme öğrencisinde BEP esas alınır | 4 üncü madde ç bendi | md. 4/1-d |
| Sınav işlemlerinde güvenirlik, gizlilik, tarafsızlık | 4 üncü madde d bendi | md. 4/1-e |
| Ortak yazılı sınavda BEP esas alınır | 6 ncı madde d bendi | md. 6/1-ç |

Eski bentler hâlâ VAR ama başka şey söylüyor. "Madde var mı" denetimi bunu göremez;
`mevzuat_proje.DAYANAKLAR`daki birebir alıntılar bu yüzden tutulur.

## Programın davranışına değen değişiklikler (kullanıcı kararları: 31.12.2026)

1. **Sınav haftaları Yönetmelikten çıktı (md. 5/1-ç).** Eski bent dört sınavın haftalarını ay
   olarak sayıyordu; yenisi "Bakanlıkça belirlenen takvim" der. Program ilanı girilmemiş yılda
   hâlâ eski kuralla tarih üretiyor (`services_calendar.statutory_window`). Metinler bunu artık
   "programın tahmini" diye sunuyor. **Karar:** tahmin sürer; yalnız öneridir, yerleştirme
   ona göre reddedilmez. Bakanlığın ilanı `official_windows`a girilince tahminin yerini alır.
2. **İl ve ilçe geneli ortak sınav ÖDY'den çıktı (ÖDY 5 inci maddenin birinci fıkrasının b bendi mülga; md. 6/1-b).** Bakanlığın ortak
   yapacağı sınavların dışında kalan her sınav okul genelidir. OKY md. 45/1-c ve YUSY md. 5/1-a
   il/ilçe geneli sınavı hâlâ anar. Programda `ExamAuthority` İl MEM ve İlçe MEM seçenekleri,
   takvim açıklamasının 2. maddesi, dipnot ve kılavuz bu türü taşıyor. **Karar:** seçenekler
   kalır; OKY ya da YUSY bu sınavı anmayı bırakırsa yeniden bakılır.
3. **Konu soru dağılım tablosunu her dönem Bakanlık yayımlar (md. 5/1-f).** İl zümreleri yalnız
   Bakanlığın yayımlamadığı sınıf ve dersler için tablo hazırlar. **Karar:** takvimin
   varsayılan açıklaması buna göre düzeltildi (eskisi "zümrelerce ilan edilen" diyordu).
   Açıklama takvime oluşturulurken kopyalanır: eski takvimin metni kendiliğinden değişmez,
   taslakta "Varsayılan metne dön" ile yenilenir. YUSY md. 5/1-m okul geneli sınavın tablosunu
   hâlâ il zümrelerine verir; Yönetmelik üst norm ve daha yeni olduğu için o esas alındı.
4. **Mücbir sebeple tarih değişikliği Valiliklere geçti (md. 5/1-ç).** YUSY md. 5/1-ç okul
   geneli sınavda okul müdürlüğünü yetkili sayar. Programda bunu söyleyen metin yoktur; karar gerekmedi.

## Değişmeyenler

Dönemde iki sınav ve üçüncü sınavın il zümresi kararı (md. 5/1-c) · günde iki, zorunlu hâlde üç
sınav (md. 5/1-k) · sınav süresinin bir ders saatini aşamaması (md. 5/1-l) · birden fazla şubede
ortak sınav esası (md. 5/1-d) · mazeret, "G" ve sonuç duyurma süreleri (ÖDY'de değil, OKY ile
YUSY'dedir).
