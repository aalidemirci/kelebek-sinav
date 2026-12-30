// Kullanım Kılavuzu testleri: adım sırası, ders havuzu pasifleştirme ipucu
// (kullanıcı isteğinin çekirdeği) ve sınav takvimi bölümündeki mevzuat
// dayanakları. Metin kayarsa test kırılır — kılavuz "boş sayfa" olamaz.
//
// 03.09.2026'da eklenen bölümler de kilitlidir: çizelge ataması (1. adım),
// yürürlükteki TTK çizelgesi ve düzenlemenin kalıcı olmaması (4. adım),
// varsayılan salon şablonu + toplu uygulama (6. adım), yerleştirme kuralının
// tuzakları (8. adım) ve yedekten geri yükleme (10. adım). Bu özellikler
// kılavuzda ANLATILMADAN sürüme girmesin.
//
// 18.09.2026 (değerlendirme §3.5): yanlış bilgiler düzeltildi ("her açılışta
// yedek" → her gün ilk açılışta; evrak onayı beklemez; olmayan "Yeniden Dağıt"
// düğmesi; çizelge verisi paragrafı), eksik konular eklendi (yoklama, muaf
// öğretmenler, Ayarlar → Şubeler, süreç takip kalemleri, parola/kilit/kurtarma
// anahtarı, güncelleme, Pardus geri yükleme) ve sözlük turu yapıldı.
//
// 20.09.2026: "BEP kapsamındaki öğrenciler ve bireysel soru dosyası" başlığı
// (8. adım) — adımlar, işaret yok güvencesi, idare özeti, veri ve dayanak atıfları
// kilitlidir; kitapçık uyarısının yeni metni ("Güncel değil") de burada denetlenir.
//
// NOT: `getByText` yalnız elemanın DOĞRUDAN metin çocuklarına bakar; bu yüzden
// aranan ifade tek bir elemanın (çoğu yerde <strong>) içinde kalacak şekilde
// seçilmiştir — <strong> sınırını aşan bir regex hiç eşleşmez.

import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import KilavuzPage from "./KilavuzPage";

function renderPage() {
  return render(
    <MemoryRouter>
      <KilavuzPage />
    </MemoryRouter>,
  );
}

describe("KilavuzPage", () => {
  it("içindekiler bütün ana başlıkları sırayla verir, okunan bölümün alt başlıklarını açar", () => {
    renderPage();
    const liste = screen.getByRole("navigation", { name: "İçindekiler" });
    const ana = screen.getAllByRole("heading", { level: 2 });
    for (const h of ana) {
      expect(within(liste).getByRole("link", { name: h.textContent ?? "" })).toHaveAttribute(
        "href",
        `#${h.id}`,
      );
    }
    // Kimlikler tekildir (bağlantı yanlış başlığa atlamasın).
    const kimlikler = [...document.querySelectorAll("h2, h3")].map((h) => h.id);
    expect(new Set(kimlikler).size).toBe(kimlikler.length);

    // 9. adımın alt başlığına kadar kaydırılmış sayfa: yalnız o bölüm açılır.
    const hedef = screen.getByRole("heading", { level: 3, name: "Mazeret sınav takvimi" });
    const siradaki = [...document.querySelectorAll<HTMLElement>("h2, h3")];
    siradaki.forEach((h, i) => {
      h.getBoundingClientRect = () => ({ top: i <= siradaki.indexOf(hedef) ? 0 : 900 }) as DOMRect;
    });
    fireEvent.scroll(window);
    expect(within(liste).getByRole("link", { name: "Mazeret sınav takvimi" })).toHaveAttribute(
      "aria-current",
      "location",
    );
    expect(
      within(liste).queryByRole("link", { name: "Yedek alma ve yedekten dönme" }),
    ).not.toBeInTheDocument();
  });

  it("adımları sırayla ve ilgili ekran bağlantılarıyla listeler", () => {
    renderPage();

    expect(
      screen.getByRole("heading", { level: 1, name: "Kullanım Kılavuzu" }),
    ).toBeInTheDocument();
    const basliklar = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent ?? "");
    expect(basliklar[0]).toBe("Kurulum ve okul künyesi");
    expect(basliklar).toContain("Sınav takvimi");
    expect(basliklar).toContain("Zümreler ve zümre başkanları kurulu");
    expect(basliklar).toContain("Evrak, gözetmenler ve yoklama");
    expect(basliklar).toContain("Bakım: yedek, parola ve güncelleme");

    // Sayfa adı her yerde "Ders Havuzu"dur (4. adım + seçmeli öğrenci listesi
    // + şubesi değişen öğrencinin seçimi (07.10.2026) + 7. adım ipucu).
    const dersHavuzu = screen.getAllByRole("link", { name: "Ders Havuzu" });
    expect(dersHavuzu.length).toBe(4);
    for (const link of dersHavuzu) expect(link).toHaveAttribute("href", "/dersler");
    expect(screen.getByRole("link", { name: "Ayarlar → Zümreler" })).toHaveAttribute(
      "href",
      "/ayarlar?tab=zumreler",
    );
  });

  it("ders havuzunda tür/sınav biçimi ayrımını ve pasifleştirme ipucunu anlatır", () => {
    renderPage();
    expect(screen.getByText(/Okulunuzda okutulmayan dersleri/)).toBeInTheDocument();
    expect(screen.getByText(/ders eşleştirmesi ilk seferde doğru olur/)).toBeInTheDocument();
    // Sınav biçimi alanı pasifleştirme ihtiyacını kaldırdı — kılavuz bunu söylemeli.
    expect(screen.getByText(/Rehberlik ve Yönlendirme/)).toBeInTheDocument();
    expect(screen.getByText(/pasifleştirmenize/)).toBeInTheDocument();
  });

  it("takvim havuzunun zorunlu/seçmeli ders akışını anlatır", () => {
    renderPage();
    expect(screen.getByRole("heading", { level: 3, name: /Havuzu doldurmak/ })).toBeInTheDocument();
    expect(screen.getByText(/Havuzda zaten bulunan ders işaretli ve/)).toBeInTheDocument();
    expect(
      screen.getByText(/takvime kümenin adı değil, seçilen şubeler yazılır/),
    ).toBeInTheDocument();
  });

  it("seçmeliyi şubenin bir kısmı alıyorsa öğrenci listesini ve e-Okul raporunu anlatır", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: /Seçmeli dersi şubenin bir kısmı alıyorsa/ }),
    ).toBeInTheDocument();
    // e-Okul yolu ekrandaki adlarla birebir: ekran → Raporlar → rapor kodu ve adı.
    expect(screen.getByText("Öğrenci Seçmeli Derslerini Belirle")).toBeInTheDocument();
    expect(screen.getByText("OOK10002R010 - Seçmeli Ders Öğrencileri")).toBeInTheDocument();
    // Excel ihracı ders adlarını düşürür — yalnız PDF okunur.
    expect(screen.getByText(/Excel çıktısında ders adları bulunmaz/)).toBeInTheDocument();
    expect(screen.getByText(/iki dersi birden alan öğrenci yoksa/)).toBeInTheDocument();
    // Havuz otomasyonu: yeni seçmeli onayla eklenir; açılmayan gizlenir ama pasif olmaz.
    expect(screen.getByText(/Havuza ekle/)).toBeInTheDocument();
    expect(screen.getByText(/Bu yıl açılmadı/)).toBeInTheDocument();
    expect(
      screen.getByText(/pasifleştirilmez; şubelerini girerseniz yeniden açılır/),
    ).toBeInTheDocument();
    // "Ortak" yalnız MEB anlamında (okul geneli sınav) geçer — docs/sozluk.md.
    expect(screen.queryByText(/ortak öğrenci/i)).not.toBeInTheDocument();
  });

  it("sınav haftalarını Bakanlık yazısıyla verir; son günden başlama bir tercihtir", () => {
    renderPage();
    // 2026-2027 için ÖDSHGM 10.09.2026 tarihli yazı (docs/mevzuat/meb-2026-2027-…).
    expect(screen.getByText(/10\.09\.2026 tarihli yazısı esastır/)).toBeInTheDocument();
    expect(screen.getByText(/1\. dönem 1\. yazılı 2-13 Kasım 2026/)).toBeInTheDocument();
    expect(screen.getByText(/Bu tarihleri kullan/)).toBeInTheDocument();
    expect(screen.getByText(/sınav haftalarının son gününden başlanarak/)).toBeInTheDocument();
    expect(screen.getByText(/kutuyu kaldırırsanız sınavlar günlere dengeli/)).toBeInTheDocument();
    expect(screen.getByText(/merkezî bir sınav denk gelirse/)).toBeInTheDocument();
    // Yazının eki: ülke geneli sınavlar — tarihleri resmî ekle birebir; saat kılavuzdan.
    expect(
      screen.getByText(/10\. sınıf Türk Dili ve Edebiyatı \(12\.11\.2026/),
    ).toBeInTheDocument();
    expect(screen.getByText(/10\. sınıf Matematik \(09\.06\.2027 Çarşamba\)/)).toBeInTheDocument();
    expect(screen.getByText("10.30-11.10")).toBeInTheDocument();
    expect(screen.getByText(/öğlenci gruplar 14\.30-15\.10'da girer/)).toBeInTheDocument();
    expect(screen.getByText("“Takvime uygula”")).toBeInTheDocument();
  });

  it("günlük sınav sayısı sınırını mevzuat dayanağıyla verir", () => {
    renderPage();
    expect(
      screen.getByText(/bir günde yapılacak yazılı ve uygulamalı sınavların sayısının ikiyi/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Ölçme ve Değerlendirme Yönetmeliği/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Yazılı ve Uygulamalı Sınavlar Yönergesi/).length).toBeGreaterThan(
      0,
    );
    expect(screen.getByText(/Dördüncü sınavı hiç kabul etmez/)).toBeInTheDocument();
  });

  it("ihlalli yerleşimin kabulle onaylanmasını ve kabulle geçilemeyenleri anlatır (31.10.2026)", () => {
    renderPage();
    expect(screen.getByText("kural ihlali varsa program uyarır")).toBeInTheDocument();
    expect(
      screen.getByText("“İhlalleri gördüm; oturumu bu hâliyle onaylıyorum”"),
    ).toBeInTheDocument();
    expect(screen.getByText(/Kabulle de geçilemeyen durumlar vardır/)).toBeInTheDocument();
    expect(screen.queryByText(/kural ihlali varsa onay verilmez/)).not.toBeInTheDocument();
  });

  it("küme, koltuk sabitleme ve kopyalama adımlarını anlatır", () => {
    renderPage();
    expect(screen.getByText(/İkili eğitim yapıyorsanız salonları kümeleyin/)).toBeInTheDocument();
    expect(screen.getByText(/kendi dersliğinde, arka sırada ve tek başına/)).toBeInTheDocument();
    expect(screen.getByText(/tanı ya da rapor bilgisi hiç kaydedilmez/)).toBeInTheDocument();
    expect(screen.getByText(/masaya uzaklık yalnız eşitlik bozar/)).toBeInTheDocument();
    expect(screen.queryByText(/öğretmen masasına en yakın sıralara/)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ayarlar → Şube Kümeleri" })).toHaveAttribute(
      "href",
      "/ayarlar?tab=sube-kumeleri",
    );
  });

  it("okul türünü çizelge kaynağı olarak anlatır ve kademeli dönüşümü söyler", () => {
    renderPage();
    expect(screen.getByText(/hangi MEB haftalık ders çizelgesinin/)).toBeInTheDocument();
    // Tam eşleşme: kartın adı <strong> içindedir (4. adım da aynı sözü cümle içinde anar).
    expect(screen.getByText("çizelge ataması")).toBeInTheDocument();
    expect(
      screen.getByText(/Kademeli bir çizelgede kapsanmayan sınıf düzeyi kalırsa/),
    ).toBeInTheDocument();
  });

  it("çizelge verisinin gerçek durumunu söyler: sekiz tür var, eksikler adıyla sayılır", () => {
    renderPage();
    // Eski metin "çizelge verisi henüz gelmemiş türler" diyordu — sekiz türün de
    // çizelgesi gömülüdür; eksik kalanlar docs/teknik-borc.md TB2'dekilerdir.
    expect(screen.getByText(/sekizinin de çizelgesi programla birlikte gelir/)).toBeInTheDocument();
    expect(screen.getByText(/Çizelgede eksik kalanlar sınırlıdır/)).toBeInTheDocument();
    expect(screen.getByText(/alan\/dal meslek derslerini ve seçmeli dersleri/)).toBeInTheDocument();
    expect(
      screen.getByText(/12\. sınıfın tabi olduğu önceki çizelge bulunmaz/),
    ).toBeInTheDocument();
    // TTK 02.09.2026/102: Spor Lisesi'nin yeni çizelgesi 2026-2027'den itibaren bütün
    // sınıf düzeylerinde — önceki çizelge boşluğu yalnız Güzel Sanatlar'da kaldı.
    expect(screen.getByText(/Spor Lisesinde bu boşluk yoktur/)).toBeInTheDocument();
    expect(screen.queryByText(/Güzel Sanatlar ve Spor Liselerinde/)).not.toBeInTheDocument();
    expect(screen.queryByText(/çizelge verisi henüz gelmemiş türler/)).not.toBeInTheDocument();
  });

  it("ders havuzunun yürürlükteki çizelgeden türediğini ve senkron sınırlarını anlatır", () => {
    renderPage();
    expect(screen.getByText(/“Yürürlükteki çizelge”/)).toBeInTheDocument();
    expect(screen.getByText(/“Çizelge dışı”/)).toBeInTheDocument();
    // Çizelge dersinde Düzenle kalıcı DEĞİL (senkron levels/tür/sınav biçimini ezer);
    // pasifleştirme kalıcı. Kılavuz bu ayrımı söylemezse kullanıcı tuzağa düşer.
    expect(
      screen.getByText(/çizelgeden gelen bir derste bu düzenleme kalıcı değildir/),
    ).toBeInTheDocument();
    expect(screen.getByText(/pasifleştirme her zaman kalıcıdır/)).toBeInTheDocument();
  });

  it("varsayılan salon şablonunu ve toplu uygulamayı anlatır", () => {
    renderPage();
    expect(screen.getByText(/varsayılan şablonla/)).toBeInTheDocument();
    expect(screen.getByText(/öğretmen masasının önünden/)).toBeInTheDocument();
    expect(screen.getByText(/“Şablonu topluca uygula”/)).toBeInTheDocument();
    expect(screen.getByText(/Yerleşimi yapılmış salonlar atlanır/)).toBeInTheDocument();
    // Düğmenin adı "Salon kümeleri"dir (eski "Kümeler" / "Derslik Kümeleri" değil).
    expect(screen.getByText("“Salon kümeleri”")).toBeInTheDocument();
  });

  it("yerleştirme kuralının seçeneklerini, zamanlamasını ve tuzaklarını anlatır", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: /Engelli ve özel durumlu öğrencilerin/ }),
    ).toBeInTheDocument();
    // BEP dayanağı: ortak sınavlara katılım süreçleri okul müdürlüğünün sorumluluğunda.
    expect(
      screen.getByText(/katılımıyla ilgili süreçlerden okul müdürlükleri sorumludur/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Kuralı dağıtımdan önce ekleyin/)).toBeInTheDocument();
    expect(screen.getByText(/“Kendi dersliğinde” için bağlı şube şarttır/)).toBeInTheDocument();
    // Liste dışı salon artık evrakta basılıyor (A1 düzeltmesi) — eski "o salon için
    // evrak basılmaz" uyarısı yanlış bilgi olurdu.
    expect(
      screen.getByText(/Kural, oturumun salon listesinde olmayan bir salonu da hedef alabilir/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/salon sınav evrakı basılmaz/)).not.toBeInTheDocument();
    expect(
      screen.getByText(/Koltuk, numarasıyla değil koordinatıyla saklanır/),
    ).toBeInTheDocument();
    expect(screen.getByText(/eklendiği oturuma özgüdür/)).toBeInTheDocument();
  });

  it("dağıtım sonrası iki çıkış yolunu gerçek düğme adlarıyla anlatır", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: /“Yeniden dağıt” ve “Taslağa al”/ }),
    ).toBeInTheDocument();
    // Düğme adı cümle düzenindedir; jargon ("çekirdek sayı") yerine sözlük terimi.
    expect(screen.getAllByText("“Yeniden dağıt”").length).toBeGreaterThan(0);
    expect(screen.queryByText(/Yeniden Dağıt/)).not.toBeInTheDocument();
    expect(screen.queryByText(/çekirdek sayı/)).not.toBeInTheDocument();
    expect(
      screen.getByText(
        /Aynı dağıtım\s+numarası \(seed\),\s+programın aynı dağıtım yöntemi sürümünde ve aynı girdilerle aynı dağıtımı\s+üretir/,
      ),
    ).toBeInTheDocument();
  });

  it("kız/erkek ayrışmasını seçenekleri ve veri kaynağıyla anlatır (20.09.2026)", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: /Kız ve erkek öğrencileri ayrı oturtma/ }),
    ).toBeInTheDocument();
    // Seçenek adları sözlükten; iç kod (DESK/ROOM) kılavuzda GEÇMEZ.
    expect(screen.getByText("“Kız/erkek ayrışması”")).toBeInTheDocument();
    expect(screen.getAllByText("Ayrı salonlar").length).toBeGreaterThan(0);
    expect(screen.queryByText(/DESK|ROOM/)).not.toBeInTheDocument();
    // Veri kaynağı ve "hiçbir belgeye basılmaz" güvencesi yazılıdır.
    expect(screen.getByText("e-Okul sınıf listesinden kendiliğinden okunur")).toBeInTheDocument();
    expect(screen.getByText("basılmaz")).toBeInTheDocument();
    expect(screen.getByText(/oturum onaylanamaz/)).toBeInTheDocument();
    // İhlali elle düzeltme kadar otomatik dağıtım da bırakabilir: "yalnız elle" denmez.
    expect(screen.getByText(/dağıtımın kendisi de bırakabilir/)).toBeInTheDocument();
    expect(screen.queryByText(/elle\s+düzeltme sonrası kural ihlali/)).not.toBeInTheDocument();
    // İhlal satırının neyi yazdığı ve plana bakınca kalan çıkarım açıkça söylenir.
    expect(
      screen.getByText(/ihlalin yeri de yazar .* farklı cinsiyette olduğu\s+anlaşılabilir/s),
    ).toBeInTheDocument();
  });

  it("yerleşimi elle düzeltmenin iki yolunu anlatır — sürükleme ve tıklama (20.09.2026)", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: /bir öğrencinin yerini değiştirme/ }),
    ).toBeInTheDocument();
    // Dolu hedef = yer değiştirme, boş hedef = taşıma; fare olmayan yol da yazar.
    expect(screen.getByText("sürükleyip bırakabilirsiniz")).toBeInTheDocument();
    expect(screen.getByText(/boş bir koltuğa bırakırsanız öğrenci oraya/)).toBeInTheDocument();
    expect(screen.getByText(/Fare kullanmadan da yapılabilir/)).toBeInTheDocument();
    // Sabit koltuğun gerekçesi ve kuralların yeniden denetlendiği söylenir.
    expect(screen.getByText(/sürüklenemezler/)).toBeInTheDocument();
    // Hedef olamayan boş koltuklar da anlatılır (tek başına oturma + kapasite sınırı).
    expect(
      screen.getByText("tek başına oturan bir öğrencinin sırasındaki boş koltuk"),
    ).toBeInTheDocument();
    expect(screen.getAllByText("kapasite sınırı").length).toBeGreaterThan(0);
    expect(
      screen.getByText(/Her değişiklikten sonra kurallar yeniden denetlenir/),
    ).toBeInTheDocument();
  });

  it("zümrelerin branşlardan üretildiğini ve başkan adaylarının branşa göre geldiğini anlatır (20.09.2026)", () => {
    renderPage();
    expect(screen.getByText("zümreler öğretmenlerin branşlarından üretilir")).toBeInTheDocument();
    expect(screen.getByText("öğretmen listesindeki branşlardan üretilir")).toBeInTheDocument();
    expect(screen.getByText("“Branşlardan zümre üret”")).toBeInTheDocument();
    expect(screen.getByText("“Branşları düzenle”")).toBeInTheDocument();
    expect(screen.getByText("o zümrenin branşlarındaki")).toBeInTheDocument();
  });

  it("BEP kapsamındaki öğrencileri ve bireysel soru dosyasını anlatır (20.09.2026)", () => {
    const { container } = renderPage();
    expect(
      screen.getByRole("heading", {
        level: 3,
        name: "BEP kapsamındaki öğrenciler ve bireysel soru dosyası",
      }),
    ).toBeInTheDocument();
    // (a) Adımlar: liste (derin bağlantıyla) → oturumda seçim + PDF → kitapçık üretimi.
    // (07.10.2026) Liste "BEP ve tedbirler" oldu; derin bağlantı kalıcı tedbirler bölümündedir.
    expect(screen.getByRole("link", { name: "Kişiler → BEP ve tedbirler" })).toHaveAttribute(
      "href",
      "/kisiler?tab=bep",
    );
    expect(screen.getByText("“BEP” gerekçesiyle")).toBeInTheDocument();
    expect(screen.getByText("“Bireysel soru dosyası uygula”")).toBeInTheDocument();
    expect(screen.getByText("“Kitapçıkları üret”")).toBeInTheDocument();
    expect(
      screen.getByText(/Seçmediğiniz öğrenci, dersin soru dosyasından basılan kitapçığı alır/),
    ).toBeInTheDocument();
    // (b) İşaret yok güvencesi.
    expect(screen.getByText("Öğrenciyi ayıran hiçbir işaret basılmaz.")).toBeInTheDocument();
    expect(screen.getByText(/PDF'in içine öğrencinin adını yazmayın/)).toBeInTheDocument();
    // (c) İdare özeti yalnız idarede kalır.
    expect(screen.getByText("“İdare özeti (PDF)”")).toBeInTheDocument();
    expect(screen.getByText("Yalnız idarede kalır")).toBeInTheDocument();
    expect(screen.getByText(/“Tümünü\s+indir” paketine girmez/)).toBeInTheDocument();
    // (d) Dosyası yüklenmemiş seçim varken kitapçık üretilmez.
    expect(screen.getByText("kitapçık üretilmez")).toBeInTheDocument();
    // (e) Veri: yalnız üyelik; tanı/açıklama yok; ayrılan öğrencinin kaydı silinir; parola önerilir.
    expect(screen.getByText("tanı tutmaz")).toBeInTheDocument();
    expect(screen.getByText(/Tanı, rapor ya da açıklama kaydedilmez/)).toBeInTheDocument();
    expect(
      screen.getByText(/okuldan ayrıldığında ya da sicilden silindiğinde liste kaydı/),
    ).toBeInTheDocument();
    expect(screen.getByText("“Tüm kayıtları sil”")).toBeInTheDocument();
    expect(screen.getByText(/uygulama parolası\s+koymanız önerilir/)).toBeInTheDocument();
    // Dayanak atıfları docs/mevzuat atıf haritalarıyla ve idare özetiyle BİREBİR —
    // başka madde numarası uydurulmaz. Kanun ve yönetmelik düzeyi 07.10.2026'da eklendi
    // (idare özetinde de var — test_individual_questions.test_idare_ozeti_icerigi).
    expect(
      screen.getByText(
        /Dayanak: 573 sayılı Özel Eğitim Hakkında Kanun Hükmünde Kararname md\. 16\/1; Özel Eğitim\s+Hizmetleri Yönetmeliği md\. 24\/1-a, b; Ölçme ve Değerlendirme Yönetmeliği md\. 4\/1-d, 5\/1-n,\s+6\/1-ç; Yazılı ve Uygulamalı\s+Sınavlar Yönergesi md\. 5\/1-u; Ortaöğretim Kurumları\s+Yönetmeliği md\. 45\/1-a ve 45\/1-ğ; ÖDSHGM'nin\s+10\.09\.2026 tarihli yazısı md\. 8\./,
      ),
    ).toBeInTheDocument();
    // "Ortak" yalnız MEB anlamında geçer: bireysel soru dosyasının karşıtı "dersin
    // soru dosyası"dır — "ortak kitapçık/ortak kâğıt" denmez (docs/sozluk.md).
    expect(container.textContent ?? "").not.toMatch(/ortak (kitapçık|kâğıt|kağıt)/i);
    // Yerleştirme kuralı bölümü buraya yönlendirir: kuralın "BEP" gerekçesi ile BEP
    // listesi ayrı şeylerdir (kural öğrenciyi listeye eklemez).
    expect(
      screen.getByText(/gerekçesi BEP olan bir kural\s+öğrenciyi BEP listesine eklemez/),
    ).toBeInTheDocument();
    // Eski uyarı metni iki nedeni kapsamıyordu; kılavuz panelle aynı metni anar.
    expect(screen.getByText("“Güncel değil — yeniden üretin”")).toBeInTheDocument();
    expect(screen.queryByText(/Eski yerleşime göre/)).not.toBeInTheDocument();
  });

  it("kalıcı sınav tedbirlerini anlatır: yer, ek süre, destek — evraka basılmaz (07.10.2026)", () => {
    renderPage();
    expect(
      screen.getByRole("heading", {
        level: 3,
        name: "Kalıcı sınav tedbirleri: ayrı salon, ek süre, okuyucu ve yazıcı desteği",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("“Okul numaralarıyla toplu”")).toBeInTheDocument();
    expect(screen.getByText(/yalnız oturumun “İdare özeti \(PDF\)”/)).toBeInTheDocument();
    expect(screen.getByText(/Görevli öğretmeni program atamaz/)).toBeInTheDocument();
    expect(screen.getByText(/yalnız kaç öğrenci olduğunu/)).toBeInTheDocument();
    // Dayanak (07.10.2026): alıntı depodaki ÖEHY md. 24/1-b metniyle birebirdir
    // (docs/mevzuat/ozel-egitim-hizmetleri-yonetmeligi.md); kararı BEP geliştirme
    // birimi verir, program kaydeder; yönetmelik sağlık/diğer gerekçesini kapsamaz.
    expect(
      screen.getByText(
        /^Tüm ölçme ve değerlendirme süreçlerinde öğrencilerin yetersizlik türü, gelişim özellikleri ve eğitim performansları doğrultusunda süre, ortam, yöntem, cihaz ve materyallerde düzenlemeler yapılarak gerekli tedbirler alınır\.$/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Özel Eğitim Hizmetleri Yönetmeliği md. 24/1")).toBeInTheDocument();
    expect(screen.getByText("program karar vermez")).toBeInTheDocument();
    expect(
      screen.getByText(/sınavlarda refakat edilmesi\s+gereken öğrencileri de bu birim belirler/),
    ).toBeInTheDocument();
    expect(screen.getByText(/onun kapsamında değildir/)).toBeInTheDocument();
  });

  it("motorun neyi gözettiğini ve sınırlarını anlatır, sonuç vaat etmez (06.11.2026)", () => {
    renderPage();
    expect(screen.getByText("Program yerleşimde neyi gözetir?")).toBeInTheDocument();
    expect(screen.getByText("Gözetmedikleri de bilinçlidir:")).toBeInTheDocument();
    // Sert kısıt aynı sıradır; ön-arka yalnız katı dağıtımda yasaktır. Tam dolu iki sınavda
    // herkesin önünde aynı sınav oturabildiği için "ön arkaya düşmez" denemez.
    expect(screen.getByText(/aynı sıraya düşmez, komşu sıralardan/)).toBeInTheDocument();
    expect(screen.getByText(/seçiliyse komşu sıra da yasaktır/)).toBeInTheDocument();
    expect(screen.queryByText(/ön arkaya düşmez/)).not.toBeInTheDocument();
    // Harman: okul numarası sırası korunmaz, seçim sırası planı değiştirmez.
    expect(screen.getByText(/okul\s+numarası sırası korunmaz/)).toBeInTheDocument();
    // Karar 5: varsayılan kipin bedeli ölçüyle yazılır.
    expect(
      screen.getByText("Şubeler bir arada kipinde en yakın komşular çoğunlukla aynı şubedendir."),
    ).toBeInTheDocument();
    expect(screen.getByText(/%77-100 çıktı/)).toBeInTheDocument();
    expect(screen.getByText(/8-12 salonda %14-22/)).toBeInTheDocument();
    // Kız/erkek sınırı: motorun çözemediği durum açıkça söylenir, cinsiyete göre sayı yazılmaz.
    expect(screen.getByText("Tam dolu salonun sınırı:")).toBeInTheDocument();
    // Zorunluluk koşulludur: tekli sıra ya da cinsiyeti bilinmeyen öğrenci varsa kalkabilir.
    const sinir = screen.getByText("Tam dolu salonun sınırı:").closest("p");
    expect(sinir).toHaveTextContent("bütün sıralar ikiliyse, her koltuk doluyorsa");
    expect(sinir).toHaveTextContent("cinsiyeti bilinmeyen öğrenci yoksa");
    expect(sinir).toHaveTextContent("Tekli sıra ya da cinsiyeti bilinmeyen öğrenci varsa");
    expect(screen.getByText(/yalnız ekrandadır, evraka basılmaz/)).toBeInTheDocument();
    // "Herkesin önünde" koşulludur (test_sayili_yol ölçer); koşul dışında sınır gibi okunan
    // bir aralık yazılmaz: ölçülen aralık mevcuta ve kız/erkek kuralına göre taşıyor.
    expect(
      screen.getByText(/mevcutları eşit iki sınav varsa ve kız\/erkek kuralı kapalıysa/),
    ).toBeInTheDocument();
    expect(screen.getByText(/önceden bir aralık söylenemez/)).toBeInTheDocument();
    expect(screen.queryByText(/%78-97/)).not.toBeInTheDocument();
    // Dayanak: kanıtın sınırı yazılır; kopya sonucu vaat edilmez.
    expect(screen.getByText(/yön sıralaması sınırlı kanıta/)).toBeInTheDocument();
    expect(screen.getByText(/arama\s+tamamlanamadığı için/)).toBeInTheDocument();
    expect(screen.getByText(/kopya ölçülmedi/)).toBeInTheDocument();
    expect(screen.queryByText(/kopya azal/i)).not.toBeInTheDocument();
  });

  it("yakınlık önceliğini bedeliyle anlatır, sonuç vaat etmez (06.11.2026)", () => {
    renderPage();
    expect(screen.getByText("Yakınlık önceliği ne işe yarar?")).toBeInTheDocument();
    expect(
      screen.getByText(/Bu sayı en yakın komşuları ayrıca göstermez; artması tek başına/),
    ).toBeInTheDocument();
    // Neden uydurulmaz: seçimin kazanç vermediği kurulumlar vardır.
    expect(screen.queryByText(/uzağa kaydığı için/)).not.toBeInTheDocument();
    expect(screen.getByText(/sınırlı kanıta, programın kullandığı/)).toBeInTheDocument();
    // Koridor karşısı ikili ve üçlü sıralarda ağırlık alır; bir yanı tek kişilikse almaz.
    expect(screen.getByText(/ikili ve üçlü sıralarda koridorun tam karşısına/)).toBeInTheDocument();
    expect(screen.getByText(/bir yanında tek kişilik sıra varsa/)).toBeInTheDocument();
    // Etki doluluğa ve mevcut dengesine göre değişir; dengesiz mevcut da söylenir.
    // Ölçümün kapsamı söylenir; bir kurulumun doluluk eşiği bütün salonlara genellenmez
    // (azalma üçlü ve karma sıralı iki sınavlı salonda %80 ve üstünde de görüldü).
    expect(screen.getByText(/iki salon, sınırlı sayıda deneme/)).toBeInTheDocument();
    expect(screen.getByText(/azalma çoğunlukla sınırlı kaldı/)).toBeInTheDocument();
    expect(screen.getByText(/Sizin salonlarınızda sonuç başka olabilir/)).toBeInTheDocument();
    expect(screen.queryByText(/doluluk %70/)).not.toBeInTheDocument();
  });

  it("dayanak metinler kartı alıntı yapılan dört metni sayar", () => {
    renderPage();
    const kart = screen.getByRole("heading", { level: 2, name: "Dayanak metinler" }).parentElement;
    expect(kart).not.toBeNull();
    const metin = kart?.textContent ?? "";
    expect(metin).toContain("Millî Eğitim Bakanlığı Ölçme ve Değerlendirme Yönetmeliği");
    expect(metin).toContain("Millî Eğitim Bakanlığı Yazılı ve Uygulamalı Sınavlar Yönergesi");
    expect(metin).toContain("Millî Eğitim Bakanlığı Ortaöğretim Kurumları Yönetmeliği");
    expect(metin).toContain("Özel Eğitim Hizmetleri Yönetmeliği (Resmî Gazete 07.07.2018/30471)");
    // Metinler programın içinde gelmez (depodadır) — eski "programla birlikte gelen" yanlıştı.
    expect(metin).not.toMatch(/programla birlikte gelen/);
  });

  it("takvim onayını tek “Onayla” adımıyla anlatır", () => {
    renderPage();
    expect(screen.getByText(/Takvimin iki durumu vardır/)).toBeInTheDocument();
    expect(screen.queryByText(/Onaya Sunuldu/)).not.toBeInTheDocument();
    expect(screen.getByText(/program onayın kalkacağını söyleyip sizden onay/)).toBeInTheDocument();
  });

  it("evrakın dağıtımdan itibaren basıldığını söyler (onay beklenmez)", () => {
    renderPage();
    expect(screen.getByText("dağıtıldığı andan itibaren")).toBeInTheDocument();
    expect(screen.queryByText(/Oturum onaylanınca evrak paneli açılır/)).not.toBeInTheDocument();
  });

  it("muafiyetin nerede tanımlandığını söyler", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: "Gözetmen görevlendirme ve muaf öğretmenler" }),
    ).toBeInTheDocument();
    expect(screen.getByText("“Muaf öğretmenler”")).toBeInTheDocument();
  });

  it("yoklama sekmesini mazeret süresinin dayanağıyla anlatır", () => {
    renderPage();
    expect(
      screen.getByRole("heading", {
        level: 3,
        name: "Yoklama: sınava girmeyen öğrenciler ve mazeret",
      }),
    ).toBeInTheDocument();
    // Alıntı depodaki YUSY md. 5 metniyle birebirdir (docs/mevzuat); aynı hüküm takvim
    // adımının mazeret kutusunda da geçer.
    expect(
      screen.getAllByText(
        /en geç 5 \(beş\) iş günü\s+içerisinde velisi tarafından okul müdürlüğüne/,
      ),
    ).toHaveLength(2);
    expect(screen.getByText("arşivlenmiş oturumda da güncellenebilir")).toBeInTheDocument();
    // Yoklama fotoğraflı plan üzerinde alınır (19.09.2026) — eski liste düğmesi yok.
    expect(screen.queryByText(/“Girmedi işaretle”/)).not.toBeInTheDocument();
  });

  it("mazeret takibini, bir defaya mahsus kuralını ve raporu anlatır (19.09.2026)", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: "Mazeret takibi ve mazeret sınavı" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Mazeret Takibi" })).toHaveAttribute(
      "href",
      "/mazeret",
    );
    // Alıntılar depodaki OKY md. 48/1 ve YUSY md. 5/1-z metniyle birebirdir.
    expect(
      screen.getByText(/önceden\s+duyurularak bir defaya mahsus yapılır\./),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/resmî yazı ile\s+il\/ilçe millî eğitim müdürlüklerine bildirilir\./),
    ).toBeInTheDocument();
    expect(screen.getByText("yalnız Mazeretli öğrenciler")).toBeInTheDocument();
  });

  it("mazeret sınav takvimini ve ilan nüshasının adsız olduğunu anlatır (20.09.2026)", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: "Mazeret sınav takvimi" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Mazeret Takvimi" })).toHaveAttribute(
      "href",
      "/mazeret?tab=takvim",
    );
    expect(screen.getByText("yalnız mazeret sınavları")).toBeInTheDocument();
    expect(screen.getByText("bir günde en çok kaç sınava gireceğini")).toBeInTheDocument();
    expect(screen.getByText(/öğrenci adı ya da numarası taşımaz/)).toBeInTheDocument();
  });

  it("öğrenci fotoğraflarını ve fotoğraflı oturma planını anlatır (19.09.2026)", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: "Öğrenci fotoğrafları (isteğe bağlı)" }),
    ).toBeInTheDocument();
    // e-Okul raporu kodu, biçimi ve düzey başına ayrı dosya.
    // e-Okul yolu ekrandaki adlarla birebir: modül → Raporlar → rapor kodu ve adı.
    expect(screen.getAllByText("Öğrenci İşlemleri → Raporlar").length).toBeGreaterThan(0);
    expect(screen.getByText("OOG01001R080 - Fotoğraflı Öğrenci Listesi")).toBeInTheDocument();
    expect(screen.getByText("sınıf düzeyi başına")).toBeInTheDocument();
    // Mükerrer yüklemede seçim kullanıcıdadır; KVKK silme düğmesi anlatılır.
    expect(screen.getByText("Mevcut fotoğrafları koru")).toBeInTheDocument();
    expect(screen.getByText("Yenileriyle değiştir")).toBeInTheDocument();
    expect(screen.getByText("“Tüm fotoğrafları sil”")).toBeInTheDocument();
    for (const link of screen.getAllByRole("link", { name: "Kişiler" })) {
      expect(link).toHaveAttribute("href", "/kisiler");
    }
    // Salon evrakı: 1. yaprak fotoğraflı plan + yoklama; eski "yoklama ve imza
    // listesi (2. yaprak)" anlatımı yanlış bilgi olurdu.
    expect(
      screen.getByText(/fotoğraflı oturma planıdır ve yoklama da onun üstünde/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/yoklama ve imza listesi/)).not.toBeInTheDocument();
  });

  it("Ayarlar → Şubeler sekmesini ve süreç takip kalemlerini anlatır", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: "Şube kataloğu: Ayarlar → Şubeler" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ayarlar → Şubeler" })).toHaveAttribute(
      "href",
      "/ayarlar?tab=subeler",
    );
    expect(
      screen.getByRole("heading", {
        level: 3,
        name: "Süreç Takip: işleri izleme ve kalemleri düzenleme",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("“Kalem yönetimi”")).toBeInTheDocument();
  });

  it("yedek alma ve yedekten geri yükleme akışını anlatır", () => {
    renderPage();
    expect(
      screen.getByRole("heading", { level: 3, name: "Yedek alma ve yedekten dönme" }),
    ).toBeInTheDocument();
    // Günlük yedek HER açılışta değil, her gün İLK açılışta alınır (desktop/backup.py).
    expect(screen.getByText("her gün ilk açılışta")).toBeInTheDocument();
    expect(screen.queryByText(/her açılışta kendiliğinden bir/)).not.toBeInTheDocument();
    expect(screen.getByText(/Günlük yedekler de aynı bilgisayarda tutulur/)).toBeInTheDocument();
    expect(screen.getByText(/“Yedekten geri yükle”/)).toBeInTheDocument();
    expect(screen.getByText(/kapatılıp yeniden açılmalıdır/)).toBeInTheDocument();
    expect(screen.getByText(/“Yedekten Geri Yükle”/)).toBeInTheDocument();
    // Pardus/Linux kurtarma komutu (docs/kurulum.md §5.1 ile aynı).
    expect(screen.getByText("kelebek-sinav --geri-yukle")).toBeInTheDocument();
  });

  it("parola, kilit ekranı, kurtarma anahtarı ve güncellemeyi anlatır", () => {
    renderPage();
    expect(
      screen.getByRole("heading", {
        level: 3,
        name: "Uygulama parolası, kilit ekranı ve kurtarma anahtarı",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("“Parolamı unuttum”")).toBeInTheDocument();
    expect(screen.getByText("yalnız bir kez")).toBeInTheDocument();
    // Görev devri: yenileme ayrı işlemdir ve sınırı dürüstçe söylenir.
    expect(screen.getByText("“Kurtarma anahtarını yenile”")).toBeInTheDocument();
    expect(screen.getByText(/Parolayı değiştirmek eski\s+kurtarma anahtarını/)).toBeInTheDocument();
    expect(screen.getByText(/eski anahtarla açılmaya devam eder/)).toBeInTheDocument();
    expect(screen.getByText(/tam koruma değildir/)).toBeInTheDocument();
    // Kayıp güvenlik dosyası: parolasız kipe dönülmez, çıkış yolları söylenir.
    expect(screen.getByText("“Güvenlik dosyası bulunamadı ya da okunamıyor”")).toBeInTheDocument();
    expect(screen.getByText(/parolasız çalışmaya dönmez/)).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 3, name: "Programı güncelleme" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ayarlar → Güncelleme" })).toHaveAttribute(
      "href",
      "/ayarlar?tab=guncelleme",
    );
    expect(screen.getByText("tek isteği budur")).toBeInTheDocument();
  });

  it("sözlük: personel/derslik kümesi/ızgara/seviye sözcükleri kılavuzda geçmez", () => {
    const { container } = renderPage();
    const metin = container.textContent ?? "";
    // "Personel" yalnız e-Okul raporunun adında kalır ("Personel Listesi raporu").
    expect(metin.replace(/Personel Listesi raporu/g, "")).not.toMatch(/personel/i);
    expect(metin).not.toMatch(/derslik kümesi|derslik kümeleri/i);
    expect(metin).not.toMatch(/ızgara/i);
    expect(metin).not.toMatch(/seviye/i);
  });

  it("Bakanlık/MEM sınavlarının takvimde ayrı göründüğünü söyler", () => {
    renderPage();
    expect(screen.getByText(/BAK \/ İL \/ İLÇE/)).toBeInTheDocument();
    expect(screen.getByText(/mazeret sınavlarının bu takvimi izleyen hafta/)).toBeInTheDocument();
  });
});
