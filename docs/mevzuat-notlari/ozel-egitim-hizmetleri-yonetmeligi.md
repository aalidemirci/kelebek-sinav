# Özel Eğitim Hizmetleri Yönetmeliği — atıf haritası ve notlar

Yönetmeliğin tam metni: [`docs/mevzuat/ozel-egitim-hizmetleri-yonetmeligi.md`](../mevzuat/ozel-egitim-hizmetleri-yonetmeligi.md).
Bu dosya metin DEĞİLDİR (kısaltma: **ÖEHY**; bu dosyada adı yazılmayan "md." ÖEHY'dir).
Kanun düzeyi 573 sayılı KHK'dadır (`docs/mevzuat/ozel-egitim-hakkinda-khk-573.md`); bu
yönetmelik o KHK'ya dayanır (md. 3).

**Kapsam sınırı.** Yönetmelik özel eğitim ihtiyacı olan bireyler içindir (md. 1, 2).
Programdaki tedbir listesinin "sağlık" ve "diğer" gerekçeli satırları (ör. kolu kırık
öğrenciye yazıcı desteği) bu yönetmeliğin kapsamında DEĞİLDİR. En yakın genel hüküm
OKY md. 45/1-a'dır ("Sınavlarla ilgili gerekli tedbirler okul müdürlüğünce alınır." —
`ortaogretim-kurumlari-yonetmeligi.md`); bu bağ 19.12.2026'da kullanıcı kararıyla
KURULDU: idare özetinin dayanağı ve kılavuz md. 45/1-a'yı genel hüküm olarak anar.

**Karıştırılan değişiklik.** 11/7/2025 tarihli ve 32953 sayılı Resmî Gazete'deki
değişiklik **Millî Eğitim Bakanlığı Özel Eğitim Kurumları Yönetmeliği**'nedir (özel
eğitim ve rehabilitasyon merkezleri), bu yönetmeliğe DEĞİLDİR. Bazı ikincil kaynaklar
ikisini karıştırıyor; o günün Resmî Gazete fihristiyle doğrulandı (07.10.2026). Bu
yönetmeliğin değişiklik tablosu 25/10/2022 ile biter; programın dayandığı fıkra ve
bentlerin hiçbiri değiştirilmemiştir (2018 özgün metni).

**Programdaki karşılığı (07.10.2026):**

| Programdaki yer | Atıf | Hüküm |
|---|---|---|
| İdare özetinin dayanağı (`bep_idare_ozeti.html`) · kılavuz "BEP kapsamındaki öğrenciler ve bireysel soru dosyası" dayanak satırı (ikisi aynı listedir) · `IepStudent` model açıklaması | md. 24/1-a, b | Tam zamanlı kaynaştırma/bütünleştirme öğrencisinin başarısı BEP'ine göre değerlendirilir; tüm ölçme ve değerlendirme süreçlerinde süre, ortam, yöntem, cihaz ve materyallerde düzenlemeler yapılarak gerekli tedbirler alınır |
| Kılavuz "Kalıcı sınav tedbirleri" alıntısı | md. 24/1 (b bendi) | Aynı hüküm |
| Tedbir türleri (`IepStudent.placement`, `extra_minutes`, `reader`, `scribe`) | md. 24/1-b | Yer tedbiri "ortam", ek süre "süre", okuyucu ve yazıcı desteği "yöntem" düzenlemesidir. Eşleme PROGRAMINDIR: yönetmelik tedbirleri ADIYLA saymaz |
| Kılavuz "Kalıcı sınav tedbirleri" — kararı kim verir | md. 20/1-c, ç · 47/1, 2 · 48/1-f, ğ | BEP, değerlendirmede kullanılacak yöntem ve teknikleri ve eğitim ortamına ilişkin düzenlemeleri içerir; BEP'i okul müdürü ya da görevlendireceği müdür yardımcısının başkanlığındaki BEP geliştirme birimi hazırlar; birim sınavlarda refakat edilmesi gereken öğrencileri belirler. Program kararı VERMEZ, kaydeder |
| Bireysel soru dosyası (`IndividualQuestionDocument`) | md. 24/1-a, d | Başarı BEP'e göre değerlendirilir; görme yetersizliğinde resim, şekil ve grafik içeren sorular kabartma, betimleme ya da eş değer soruyla verilir. Program bu soruları ÜRETMEZ, öğretmenin hazırladığı dosyayı basar |
| Tasarım ilkesi: salon evrakına öğrenciyi ayıran işaret basılmaz · "Kendi sınıfında" yer tedbiri | md. 5/1-ç · 23/1-a | Özel eğitim hizmeti bireyi sosyal ve fiziksel çevresinden mümkün olduğu kadar ayırmadan yürütülür; öğrenci kayıtlı olduğu okulun programını takip eder. YORUMDUR: kararların dayanağı değil, onlarla uyumlu ilke |
| Özel eğitim sınıfına devam eden öğrenci | md. 38/1-a | md. 24/1-b ile aynı hüküm (özel eğitim okulları ve özel eğitim sınıfları için) |
| Sınav muafiyeti — `sinav.ExamExemption`, `services_exemption` (19.12.2026) | md. 24/1-ç | Yabancı dil dersi muafiyeti (veli talebi + BEP geliştirme birimi kararı; e-Okul'a işlenir). Programdaki kayıt GENEL ve GEREKÇESİZDİR (öğrenci + ders): muaf öğrenci o dersin sınav oturumlarında katılımcı sayılmaz. Program kararı ve e-Okul işlemini YAPMAZ, bendi hiçbir evraka BASMAZ (kayıt gerekçe tutmadığı için atıf yapacak yer yoktur; idare özeti yalnız "muafiyet nedeniyle sınava girmeyen" der) |
| Programda karşılığı yok | md. 24/1-c, e, f | Merkezî sistem sınavları; motor beceri gerektiren derslerin uygulamalı bölümlerinden muafiyet; ilkokulda sınıf tekrarı |

**KVKK notu:** ÖEHY bir YÖNETMELİKTİR; KVKK md. 6/3-b "kanunlarda açıkça öngörülme"
der. Bu yönetmelik KVKK md. 6/3 bent tartışmasını değiştirmez (`6698-kvkk.md` "Değerlendirme
notları — sınav tedbirleri", 6. madde).
