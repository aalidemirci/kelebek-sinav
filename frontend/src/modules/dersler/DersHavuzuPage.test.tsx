// Ders havuzu testleri: "Sınav" sütunu (yazılı / uygulama / sınav yok) ve
// satırdan düzenleme yolu. Sınav biçimi takvim havuzunun neyi kendiliğinden
// çekeceğini belirler — sütun kayarsa idareci yanlış dersi siler.
// Liste useState + Promise.all ile, "Şubeler" sütununun kapsam haritası
// react-query ile gelir (03.09.2026) — sağlayıcı üçlüsü: QueryClient +
// Snackbar + Confirm. KVKK: ders adları kataloğa aittir, kişi verisi yok.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../lib/api";
import { ConfirmProvider } from "../../ui/ConfirmProvider";
import { SnackbarProvider } from "../../ui/SnackbarProvider";
import type {
  Course,
  CourseEnrollmentSection,
  CourseSectionOffering,
  CourseSectionOfferingRow,
  EnrollmentCountRow,
  PendingElectiveChoice,
} from "./api";

const dersler = vi.hoisted(() => ({
  listCourses: vi.fn(),
  listDuplicates: vi.fn(() => Promise.resolve([])),
  createCourse: vi.fn(),
  updateCourse: vi.fn(),
  // Tipli varsayılan: `results: []` tek başına `never[]` çıkarır ve
  // mockResolvedValue kapsam satırlarını kabul etmez (tsc kapısı — emsal
  // TakvimHavuzPaneli.test.tsx şube mock'u).
  sectionOfferings: vi.fn(
    (): Promise<{
      school_year: number;
      results: CourseSectionOfferingRow[];
      not_offered?: number[];
      covered_levels?: number[];
    }> => Promise.resolve({ school_year: 1, results: [] }),
  ),
  courseSections: vi.fn((): Promise<{ school_year: number; offerings: CourseSectionOffering[] }> =>
    Promise.resolve({ school_year: 1, offerings: [] }),
  ),
  setCourseSections: vi.fn(
    (): Promise<{ school_year: number; offerings: CourseSectionOffering[] }> =>
      Promise.resolve({ school_year: 1, offerings: [] }),
  ),
  getCatalogStatus: vi.fn(() =>
    Promise.resolve({
      year: 2026,
      year_label: "2026-2027",
      school_type: "ANADOLU_LISESI",
      school_type_label: "Anadolu Lisesi",
      has_prep_class: false,
      transitional: false,
      custom: false,
      synced: true,
      data_available: true,
      warnings: ["12. sınıf zorunlu dersleri için önceki çizelge bu sürümde yok."],
      levels: [
        {
          level: 9,
          label: "9. Sınıf",
          explicit: false,
          programs: [
            {
              key: "anadolu-lisesi-2025",
              name: "Anadolu Lisesi Haftalık Ders Çizelgesi (TTK 09.05.2025/5)",
              source: "TTK 09.05.2025 tarihli ve 5 sayılı karar — https://ttkb.meb.gov.tr/x.pdf",
              role: "ortak+seçmeli",
            },
          ],
          default_program_keys: ["anadolu-lisesi-2025"],
          warnings: [],
        },
      ],
      programs: [],
      school_types: [],
    }),
  ),
  resyncCatalog: vi.fn(),
  // Seçmeli ders öğrenci listeleri (19.09.2026): varsayılan "hiç liste yok".
  enrollmentCounts: vi.fn((): Promise<{ school_year: number; results: EnrollmentCountRow[] }> =>
    Promise.resolve({ school_year: 1, results: [] }),
  ),
  courseEnrollments: vi.fn(
    (): Promise<{ school_year: number; sections: CourseEnrollmentSection[] }> =>
      Promise.resolve({ school_year: 1, sections: [] }),
  ),
  previewEnrollmentImport: vi.fn(),
  commitEnrollmentImport: vi.fn(),
  // Seçmeli ders seçimi bekleyenler (07.10.2026): varsayılan "bekleyen yok".
  pendingElectiveChoices: vi.fn(
    (): Promise<{ school_year: number; results: PendingElectiveChoice[] }> =>
      Promise.resolve({ school_year: 1, results: [] }),
  ),
  resolveElectiveChoice: vi.fn(),
}));

const okul = vi.hoisted(() => ({
  getGradeLevels: vi.fn(() =>
    Promise.resolve({
      levels: [
        { value: 9, label: "9" },
        { value: 10, label: "10" },
      ],
      prep_enabled: false,
    }),
  ),
  listClassSections: vi.fn(() =>
    Promise.resolve([
      { id: 1, class_level: 9, class_section: "A", class_label: "9/A", group: null },
      { id: 2, class_level: 9, class_section: "B", class_label: "9/B", group: null },
    ]),
  ),
  listClassSectionGroups: vi.fn(() => Promise.resolve([])),
  // Öğrenci listesi diyaloğu şubenin aktif öğrencilerini sorar (uydurma kişiler).
  listStudents: vi.fn(() =>
    Promise.resolve({
      count: 1,
      next: null,
      previous: null,
      results: [
        {
          id: 41,
          first_name: "Deniz",
          last_name: "Deneme",
          full_name: "Deniz Deneme",
          student_number: "501",
          class_level: 9,
          class_section: "A",
          class_label: "9/A",
          status: "ACTIVE",
        },
      ],
    }),
  ),
}));

vi.mock("./api", async (importActual) => {
  const actual = await importActual<typeof import("./api")>();
  return { ...actual, derslerApi: { ...actual.derslerApi, ...dersler } };
});
vi.mock("../okul/api", async (importActual) => {
  const actual = await importActual<typeof import("../okul/api")>();
  return { ...actual, okulApi: { ...actual.okulApi, ...okul } };
});

import DersHavuzuPage from "./DersHavuzuPage";

function ders(overrides: Partial<Course> = {}): Course {
  return {
    id: 1,
    name: "Coğrafya",
    levels: [9],
    level_labels: ["9. Sınıf"],
    course_type: "COMMON",
    source: "MEB_CATALOG",
    exam_mode: "WRITTEN",
    exam_mode_label: "Yazılı",
    is_active: true,
    catalog_excluded: false,
    ...overrides,
  };
}

const BEDEN = ders({
  id: 2,
  name: "Beden Eğitimi ve Spor",
  levels: [9, 10],
  level_labels: ["9. Sınıf", "10. Sınıf"],
  exam_mode: "PRACTICE",
  exam_mode_label: "Uygulama",
});

function renderPage(route = "/dersler") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  // Router: "Seçimleri yap" penceresi URL'de durur (`?secim=bekleyen`).
  return render(
    <QueryClientProvider client={qc}>
      <SnackbarProvider>
        <ConfirmProvider>
          <MemoryRouter initialEntries={[route]}>
            <DersHavuzuPage />
          </MemoryRouter>
        </ConfirmProvider>
      </SnackbarProvider>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.clearAllMocks());

const BEKLEYEN: PendingElectiveChoice = {
  student_id: 31,
  student_number: "512",
  full_name: "Deniz Deneme",
  class_level: 9,
  class_label: "9/B",
  section_id: 2,
  courses: [
    { course_id: 7, course_name: "Almanca", listed_count: 14, enrolled: false, suggested: true },
  ],
};

describe("DersHavuzuPage — seçmeli ders seçimi bekleyenler (07.10.2026)", () => {
  // clearAllMocks uygulamayı SIFIRLAMAZ: öbür testler "bekleyen yok" varsayımıyla koşsun.
  afterEach(() =>
    dersler.pendingElectiveChoices.mockResolvedValue({ school_year: 1, results: [] }),
  );

  it("bant bekleyeni sayar, 'Seçimleri yap' pencereyi açar", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([ders()]);
    dersler.pendingElectiveChoices.mockResolvedValue({ school_year: 1, results: [BEKLEYEN] });

    renderPage();

    expect(
      await screen.findByText(/1 öğrencinin seçmeli ders seçimi bekliyor/),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Seçimleri yap" }));
    expect(
      await screen.findByRole("dialog", { name: "Seçmeli ders seçimi bekleyen öğrenciler" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Kapat" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Seçmeli ders seçimi bekleyen öğrenciler" }),
      ).not.toBeInTheDocument(),
    );
  });

  it("derin bağlantı (?secim=bekleyen) pencereyi doğrudan açar", async () => {
    dersler.listCourses.mockResolvedValue([ders()]);
    dersler.pendingElectiveChoices.mockResolvedValue({ school_year: 1, results: [BEKLEYEN] });

    renderPage("/dersler?secim=bekleyen");

    expect(await screen.findByRole("checkbox", { name: /Almanca/ })).toBeChecked();
  });
});

describe("DersHavuzuPage", () => {
  it("yürürlükteki çizelge panelini dayanağıyla basar; 'yeniden uygula' senkronu tetikler", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([ders()]);
    dersler.resyncCatalog.mockResolvedValue({
      result: {
        created: 0,
        updated: 2,
        unchanged: 59,
        restored: 1,
        excluded: 0,
        errors: [],
        warnings: [],
      },
      status: {},
    });

    renderPage();

    expect(
      await screen.findByText(/Yürürlükteki çizelge — Anadolu Lisesi, 2026-2027/),
    ).toBeInTheDocument();
    expect(screen.getByText(/TTK 09\.05\.2025 tarihli ve 5 sayılı karar/)).toBeInTheDocument();
    expect(screen.getByText(/önceki çizelge bu sürümde yok/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Çizelgeyi yeniden uygula/ }));
    await waitFor(() => expect(dersler.resyncCatalog).toHaveBeenCalled());
    expect(await screen.findByText(/2 güncellenen, 1 geri açılan/)).toBeInTheDocument();
  });

  it("çizelge dışı kalan ders idari pasiften ayrı rozetlenir", async () => {
    dersler.listCourses.mockResolvedValue([
      ders({
        id: 5,
        name: "Hazırlık Sınıfı Türk Dili ve Edebiyatı",
        is_active: false,
        catalog_excluded: true,
      }),
      ders({ id: 6, name: "Girişimcilik", is_active: false }),
    ]);

    renderPage();

    const tablo = within(await screen.findByRole("table"));
    expect(tablo.getByText("Çizelge dışı")).toBeInTheDocument();
    expect(tablo.getByText("Pasif")).toBeInTheDocument();
  });

  it("listede Sınav sütunu dersin sınav biçimini basar", async () => {
    dersler.listCourses.mockResolvedValue([ders(), BEDEN]);

    renderPage();

    expect(await screen.findByRole("columnheader", { name: "Sınav" })).toBeInTheDocument();
    // Sayfa açıklaması da "Yazılı" diyor — sorgu TABLOYA daraltılır.
    const tablo = within(screen.getByRole("table"));
    expect(tablo.getByText("Yazılı")).toBeInTheDocument();
    expect(tablo.getByText("Uygulama")).toBeInTheDocument();
    // "Sınıf" sözcüğü bir kez yazılır (satır tek sırada kalsın).
    expect(screen.getByRole("cell", { name: "9., 10. Sınıf" })).toBeInTheDocument();
  });

  it("satırdan düzenleme sınav biçimini günceller", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([ders(), BEDEN]);
    dersler.updateCourse.mockResolvedValue(BEDEN);

    renderPage();
    await user.click(
      await screen.findByRole("button", { name: "Beden Eğitimi ve Spor dersini düzenle" }),
    );

    const dialog = await screen.findByRole("dialog", {
      name: "Dersi düzenle: Beden Eğitimi ve Spor",
    });
    await user.selectOptions(within(dialog).getByRole("combobox", { name: "Sınav" }), "WRITTEN");
    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));

    await waitFor(() =>
      expect(dersler.updateCourse).toHaveBeenCalledWith(2, {
        name: "Beden Eğitimi ve Spor",
        levels: [9, 10],
        course_type: "COMMON",
        exam_mode: "WRITTEN",
      }),
    );
  });

  it("yeni ders eklerken seçilen sınav biçimi gönderilir", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([ders()]);
    dersler.createCourse.mockResolvedValue(ders({ id: 3, name: "Görsel Sanatlar" }));

    renderPage();
    await user.click(await screen.findByRole("button", { name: "Ders ekle" }));

    const dialog = await screen.findByRole("dialog", { name: "Havuza ders ekle" });
    await user.type(within(dialog).getByLabelText(/Ders adı/), "Görsel Sanatlar");
    // Sınıf düzeyi çipleri tek kaynaktan etiketlenir: "9. Sınıf" (docs/sozluk.md).
    await user.click(within(dialog).getByRole("button", { name: "9. Sınıf" }));
    await user.selectOptions(within(dialog).getByRole("combobox", { name: "Sınav" }), "PRACTICE");
    await user.click(within(dialog).getByRole("button", { name: "Ekle" }));

    await waitFor(() =>
      expect(dersler.createCourse).toHaveBeenCalledWith({
        name: "Görsel Sanatlar",
        levels: [9],
        course_type: "COMMON",
        exam_mode: "PRACTICE",
      }),
    );
  });
  it("ders türü “Zorunlu” diye adlandırılır — “Ortak” yalnız MEB'in sınav terimidir", async () => {
    dersler.listCourses.mockResolvedValue([ders()]);

    renderPage();

    const tablo = within(await screen.findByRole("table"));
    expect(tablo.getByText("Zorunlu")).toBeInTheDocument();
    expect(tablo.queryByText("Ortak")).not.toBeInTheDocument();
    const tur = screen.getByRole("combobox", { name: "Tür" });
    expect(within(tur).getByRole("option", { name: "Zorunlu" })).toBeDefined();
    // Süzgeç ve sütun "Sınıf düzeyi" der; değerler "9. Sınıf" biçimindedir.
    const duzey = screen.getByRole("combobox", { name: "Sınıf düzeyi" });
    expect(within(duzey).getByRole("option", { name: "9. Sınıf" })).toBeDefined();
    expect(screen.getByRole("columnheader", { name: "Sınıf düzeyleri" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Ders Havuzu" })).toBeInTheDocument();
  });

  it("pasifleştirme başlığı soru olan onaydan geçer", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([ders()]);
    dersler.updateCourse.mockResolvedValue(ders({ is_active: false }));

    renderPage();
    await user.click(await screen.findByRole("button", { name: "Coğrafya dersini pasifleştir" }));

    const onay = await screen.findByRole("dialog", { name: "Ders pasifleştirilsin mi?" });
    expect(within(onay).getByText(/yeni sınav planlamalarında seçilemez/)).toBeInTheDocument();
    await user.click(within(onay).getByRole("button", { name: "Pasifleştir" }));

    await waitFor(() => expect(dersler.updateCourse).toHaveBeenCalledWith(1, { is_active: false }));
    expect(await screen.findByText("“Coğrafya” pasifleştirildi.")).toBeInTheDocument();
  });

  it("Şubeler sütunu: zorunlu derste “Sınıf düzeyinin tamamı”, seçmelide şube özeti", async () => {
    dersler.listCourses.mockResolvedValue([
      ders({ id: 1, name: "Matematik", course_type: "COMMON" }),
      ders({ id: 2, name: "Almanca", course_type: "ELECTIVE" }),
    ]);
    dersler.sectionOfferings.mockResolvedValue({
      school_year: 1,
      results: [{ course: 2, level: 9, section_ids: [1, 2] }],
    });

    renderPage();

    expect(await screen.findByRole("columnheader", { name: "Şubeler" })).toBeInTheDocument();
    // Zorunlu ders sınıf düzeyinin tamamında okutulur; şube düğmesi çizilmez.
    expect(screen.getByText("Sınıf düzeyinin tamamı")).toBeInTheDocument();
    expect(screen.queryByText("Seviye geneli")).not.toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "Almanca dersinin şubelerini düzenle" }),
    ).toHaveTextContent("9: A, B");
  });

  it("şubesi girilmemiş YAZILI seçmeli uyarı işaretiyle görünür", async () => {
    // Havuz doldurma onu atlayacak — sessiz düşmesin diye sütunda işaretlenir.
    dersler.listCourses.mockResolvedValue([
      ders({ id: 2, name: "Almanca", course_type: "ELECTIVE", exam_mode: "WRITTEN" }),
    ]);
    dersler.sectionOfferings.mockResolvedValue({ school_year: 1, results: [] });

    renderPage();

    const dugme = await screen.findByRole("button", {
      name: "Almanca dersinin şubelerini düzenle",
    });
    expect(dugme).toHaveTextContent("Girilmedi");
    // Uyarı simgesi Icon bileşenidir; metne ham "⚠" yazılmaz (docs/sozluk.md §3).
    expect(
      within(dugme).getByRole("img", { name: /takvim havuzuna kendiliğinden girmez/ }),
    ).toBeInTheDocument();
    expect(dugme).not.toHaveTextContent("⚠");
  });

  it("sınavı yazılı olmayan seçmelide “Girilmedi” uyarısız görünür", async () => {
    dersler.listCourses.mockResolvedValue([
      ders({
        id: 2,
        name: "Müzik",
        course_type: "ELECTIVE",
        exam_mode: "PRACTICE",
        exam_mode_label: "Uygulama",
      }),
    ]);
    dersler.sectionOfferings.mockResolvedValue({ school_year: 1, results: [] });

    renderPage();

    const dugme = await screen.findByRole("button", { name: "Müzik dersinin şubelerini düzenle" });
    expect(dugme).toHaveTextContent("Girilmedi");
    expect(within(dugme).queryByRole("img")).not.toBeInTheDocument();
  });

  it("kayıtlı şubeler okunamazsa kaydetme kapalıdır (boş seçim var olan tanımı silmesin)", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([
      ders({ id: 2, name: "Almanca", course_type: "ELECTIVE", levels: [9] }),
    ]);
    dersler.courseSections.mockRejectedValue(
      new ApiError(400, "validation_error", "Aktif ders yılı yok."),
    );

    renderPage();
    await user.click(
      await screen.findByRole("button", { name: "Almanca dersinin şubelerini düzenle" }),
    );

    const dialog = await screen.findByRole("dialog", { name: "Almanca — şubeler" });
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Şubeler yüklenemedi: Aktif ders yılı yok.",
    );
    expect(within(dialog).getByRole("button", { name: "Kaydet" })).toBeDisabled();
    expect(dersler.setCourseSections).not.toHaveBeenCalled();
  });

  it("şube kapsamı diyaloğu seçimi seviye seviye kaydeder", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([
      ders({ id: 2, name: "Almanca", course_type: "ELECTIVE", levels: [9] }),
    ]);
    dersler.sectionOfferings.mockResolvedValue({ school_year: 1, results: [] });
    dersler.courseSections.mockResolvedValue({ school_year: 1, offerings: [] });
    dersler.setCourseSections.mockResolvedValue({
      school_year: 1,
      offerings: [{ level: 9, section_ids: [1] }],
    });

    renderPage();
    await user.click(
      await screen.findByRole("button", { name: "Almanca dersinin şubelerini düzenle" }),
    );

    const dialog = await screen.findByRole("dialog", { name: "Almanca — şubeler" });
    await user.click(await within(dialog).findByLabelText("Almanca 9. Sınıf: 9/A"));
    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));

    await waitFor(() =>
      expect(dersler.setCourseSections).toHaveBeenCalledWith(2, [{ level: 9, section_ids: [1] }]),
    );
  });

  it("kayıtlı kapsam diyaloğa yüklenir", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([
      ders({ id: 2, name: "Almanca", course_type: "ELECTIVE", levels: [9] }),
    ]);
    dersler.sectionOfferings.mockResolvedValue({
      school_year: 1,
      results: [{ course: 2, level: 9, section_ids: [2] }],
    });
    dersler.courseSections.mockResolvedValue({
      school_year: 1,
      offerings: [{ level: 9, section_ids: [2] }],
    });

    renderPage();
    await user.click(
      await screen.findByRole("button", { name: "Almanca dersinin şubelerini düzenle" }),
    );

    const dialog = await screen.findByRole("dialog", { name: "Almanca — şubeler" });
    expect(await within(dialog).findByLabelText("Almanca 9. Sınıf: 9/B")).toBeChecked();
    expect(within(dialog).getByLabelText("Almanca 9. Sınıf: 9/A")).not.toBeChecked();
  });

  it("Şubeler sütunu öğrenci listeli şubeyi sayısıyla yazar (“9: A (14), B”)", async () => {
    dersler.listCourses.mockResolvedValue([
      ders({ id: 2, name: "Kur'an-ı Kerim", course_type: "ELECTIVE" }),
    ]);
    dersler.sectionOfferings.mockResolvedValue({
      school_year: 1,
      results: [{ course: 2, level: 9, section_ids: [1, 2] }],
    });
    dersler.enrollmentCounts.mockResolvedValue({
      school_year: 1,
      results: [{ course: 2, section: 1, count: 14 }],
    });

    renderPage();

    const dugme = await screen.findByRole("button", {
      name: "Kur'an-ı Kerim dersinin şubelerini düzenle",
    });
    await waitFor(() => expect(dugme).toHaveTextContent("9: A (14), B"));
  });

  it("şube penceresi listeli şubeyi ayırır; “Öğrenciler” seçiciyi pencerenin YERİNE açar", async () => {
    const user = userEvent.setup();
    const kuran = ders({ id: 2, name: "Kur'an-ı Kerim", course_type: "ELECTIVE", levels: [9] });
    dersler.listCourses.mockResolvedValue([kuran]);
    dersler.sectionOfferings.mockResolvedValue({
      school_year: 1,
      results: [{ course: 2, level: 9, section_ids: [1, 2] }],
    });
    dersler.courseSections.mockResolvedValue({
      school_year: 1,
      offerings: [{ level: 9, section_ids: [1, 2] }],
    });
    dersler.courseEnrollments.mockResolvedValue({
      school_year: 1,
      sections: [{ section_id: 1, student_ids: [41] }],
    });

    renderPage();
    await user.click(
      await screen.findByRole("button", { name: "Kur'an-ı Kerim dersinin şubelerini düzenle" }),
    );

    const kapsam = await screen.findByRole("dialog", { name: "Kur'an-ı Kerim — şubeler" });
    const liste = within(
      await within(kapsam).findByRole("list", { name: "9. Sınıf şubelerinde öğrenciler" }),
    );
    expect(await liste.findByText("1 öğrenci (şubenin bir kısmı)")).toBeInTheDocument();
    expect(liste.getByText("şubenin tamamı")).toBeInTheDocument();

    await user.click(liste.getByRole("button", { name: "9/A şubesinde bu dersi alan öğrenciler" }));
    // İç içe diyalog YOK: Esc ve odak tuzağı çakışırdı — şube penceresi kapanır.
    const secici = await screen.findByRole("dialog", { name: "Kur'an-ı Kerim — 9/A öğrencileri" });
    expect(
      screen.queryByRole("dialog", { name: "Kur'an-ı Kerim — şubeler" }),
    ).not.toBeInTheDocument();
    expect(await within(secici).findByRole("checkbox", { name: "501 Deniz Deneme" })).toBeChecked();

    await user.click(within(secici).getByRole("button", { name: "Vazgeç" }));
    // Geri dönünce şube penceresi kaydedilmemiş seçimiyle yeniden görünür.
    const geri = await screen.findByRole("dialog", { name: "Kur'an-ı Kerim — şubeler" });
    expect(within(geri).getByLabelText("Kur'an-ı Kerim 9. Sınıf: 9/B")).toBeChecked();
  });

  it("“e-Okul'dan seçmeli öğrencileri aktar” aktarım penceresini açar", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([ders()]);

    renderPage();
    await user.click(
      await screen.findByRole("button", { name: "e-Okul'dan seçmeli öğrencileri aktar" }),
    );

    const dialog = await screen.findByRole("dialog", {
      name: "e-Okul'dan seçmeli ders öğrencilerini aktar",
    });
    expect(within(dialog).getByText("OOK10002R010 - Seçmeli Ders Öğrencileri")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Vazgeç" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "e-Okul'dan seçmeli ders öğrencilerini aktar" }),
      ).not.toBeInTheDocument(),
    );
  });
});

describe("DersHavuzuPage — bu yıl açılmayan seçmeliler (19.09.2026)", () => {
  it("açılmayan seçmeli varsayılan gizli; göster deyince “Bu yıl açılmadı” diye görünür", async () => {
    const user = userEvent.setup();
    dersler.listCourses.mockResolvedValue([
      ders({ id: 2, name: "Kur'an-ı Kerim", course_type: "ELECTIVE" }),
      ders({ id: 3, name: "Astronomi ve Uzay Bilimleri", course_type: "ELECTIVE" }),
    ]);
    dersler.sectionOfferings.mockResolvedValue({
      school_year: 1,
      results: [{ course: 2, level: 9, section_ids: [1, 2] }],
      not_offered: [3],
      covered_levels: [9],
    });

    renderPage();

    expect(
      await screen.findByText(
        /1 seçmeli bu yıl açılmadı \(e-Okul seçmeli raporunda öğrencisi yok\)/,
      ),
    ).toBeInTheDocument();
    const tablo = within(screen.getByRole("table"));
    expect(tablo.getByText("Kur'an-ı Kerim")).toBeInTheDocument();
    expect(tablo.queryByText("Astronomi ve Uzay Bilimleri")).not.toBeInTheDocument();
    // Pasifleştirme değil — metin bunu söyler.
    expect(screen.getByText(/Pasifleştirilmedi/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Açılmayanları göster" }));

    const dugme = await screen.findByRole("button", {
      name: "Astronomi ve Uzay Bilimleri dersinin şubelerini düzenle",
    });
    expect(dugme).toHaveTextContent("Bu yıl açılmadı");
    // Uyarı simgesi yok: açılmamak bir eksik değil, e-Okul'un söylediği durumdur.
    expect(within(dugme).queryByRole("img")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Açılmayanları gizle" })).toBeInTheDocument();
  });

  it("rapor aktarılmadıysa açılmayan bilgisi ve düğmesi hiç görünmez", async () => {
    dersler.listCourses.mockResolvedValue([
      ders({ id: 3, name: "Astronomi ve Uzay Bilimleri", course_type: "ELECTIVE" }),
    ]);
    dersler.sectionOfferings.mockResolvedValue({ school_year: 1, results: [] });

    renderPage();

    expect(
      await screen.findByRole("button", {
        name: "Astronomi ve Uzay Bilimleri dersinin şubelerini düzenle",
      }),
    ).toHaveTextContent("Girilmedi");
    expect(screen.queryByText(/bu yıl açılmadı/)).not.toBeInTheDocument();
  });
});
