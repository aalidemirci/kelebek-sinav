# Evrak şablonları

F4'te OYS `templates/sinav_islemleri/` setinden taşındı (AYNEN; yalnız ad
alanı `sinav_islemleri/` → `sinav/` yol düzeltmesi):

- `print/_design.css` — "Kurumsal Sade" baskı tasarım dili (bayt-eş kopya).
  `base.html` içine Django `{% include %}` ile gömülür; `text-transform`
  YASAK, DejaVu Sans, `--pr-*` token'ları.
- `print/_bilesenler.css` + `print/_imza.html` + `print/_imza_seridi.html` —
  01.10.2026'dan beri iki evrak ailesinin ORTAK imza dili: her iki taban da
  CSS'i `_design.css`in ardından gömer, imza hücresi `_imza.html` ile basılır
  (`only` ile; değişkenler parçanın başında). Takvim ve mazeret takvimi imza
  şeridini paylaşır.
- `sinav/reports/` — evraklar: r1 (salon evrakı), r4 (şube duyurusu), r6
  (gözetmen görevlendirme), r7 (ihlal tutanağı), r8 (doğrulama raporu),
  `bep_idare_ozeti.html` ve oturumsuz boş plan `room_layout.html`. Ortak
  parçalar: `base.html`, `_head.html`, `_kroki*.html`, `_foto_plan*.html`.
  R2, R3 ve R9 kaldırıldı (gerekçe: `apps/sinav/reports.py` başlığı).
- `sinav/mazeret_*.html` — mazeret takip çizelgesi ve mazeret sınav takvimi.
- `sinav/booklet_overlay.html` — kitapçık bandı (F5'te `booklet.py`
  `render_pdf` çağrısına bağlandı; bant üst 4mm + 32mm ≤ 40mm invariantı ve
  296mm sayfa yüksekliği `test_booklets.py` ile korunur).
- `sinav/calendar_pdf.html` — F6 takvim PDF'i; `documents/base.html`'i
  extends eder. 01.10.2026'dan beri tek A4 düzenidir: ölçüler (yön, punto,
  boşluk) şablonda değil `services_calendar.CalendarPdfFit`te durur; servis
  varyantları dizip tek sayfaya sığan ilkini basar.

PyInstaller spec bu ağacı pakete kaynak olarak kopyalar.
