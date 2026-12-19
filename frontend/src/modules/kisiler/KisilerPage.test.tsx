// Kişiler sayfası testi (F4-D4): sekmeli liste, KVKK gereği TCKN'nin listede
// GÖRÜNMEMESİ, gecikmeli arama, elle ekleme/düzenleme/silme akışı (alan hataları
// backend `fields`'tan), boş/hata durumları ve içe aktarma paneli (önizle → aktar,
// already_imported uyarısı, şablon indirme).
//
// 20.09.2026: üçüncü sekme "BEP" (BEP kapsamındaki öğrenciler — ayrıntısı
// bep/BepListesiPaneli.test.tsx'te). Sekme URL'de tutulur (`?tab=bep`), bu yüzden
// sayfa yönlendirici içinde kurulur.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../lib/api";
import { saveBlob } from "../../lib/download";
import { ConfirmProvider } from "../../ui/ConfirmProvider";
import { SnackbarProvider } from "../../ui/SnackbarProvider";
import type { Personnel, Student, StudentImportReport, StudentListParams } from "../okul/api";

const okulApiMock = vi.hoisted(() => ({
  getGradeLevels: vi.fn(),
  listStudents: vi.fn(),
  getStudent: vi.fn(),
  createStudent: vi.fn(),
  updateStudent: vi.fn(),
  deleteStudent: vi.fn(),
  listPersonnel: vi.fn(),
  createPersonnel: vi.fn(),
  updatePersonnel: vi.fn(),
  deletePersonnel: vi.fn(),
  previewStudentImport: vi.fn(),
  commitStudentImport: vi.fn(),
  previewPersonnelImport: vi.fn(),
  commitPersonnelImport: vi.fn(),
  studentTemplate: vi.fn(),
  personnelTemplate: vi.fn(),
  // Fotoğraf paneli (19.09.2026) — ayrıntısı FotografPaneli.test.tsx'te.
  photoStats: vi.fn(() => Promise.resolve({ with_photo: 0, active_students: 0, without_photo: 0 })),
  previewPhotoImport: vi.fn(),
  commitPhotoImport: vi.fn(),
  deleteAllPhotos: vi.fn(),
}));

// Yalnız `okulApi` taklit edilir; etiket sabitleri + importCounts gerçek kalır
// (sayfa ile api katmanı arasındaki sözleşme sahte veriyle örtülmesin).
vi.mock("../okul/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../okul/api")>();
  return { ...actual, okulApi: okulApiMock };
});

vi.mock("../../lib/download", () => ({ saveBlob: vi.fn() }));

// BEP sekmesi (20.09.2026): liste ucu + parola uyarısının sorduğu güvenlik durumu.
const iepApiMock = vi.hoisted(() => ({
  list: vi.fn(),
  add: vi.fn(),
  remove: vi.fn(),
  deleteAll: vi.fn(),
}));
const guvenlikApiMock = vi.hoisted(() => ({ durum: vi.fn() }));

vi.mock("../bep/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../bep/api")>();
  const exemptionApi = {
    ...actual.exemptionApi,
    list: () => Promise.resolve({ results: [], courses: [] }),
  };
  return { ...actual, iepApi: iepApiMock, exemptionApi };
});
vi.mock("../guvenlik/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../guvenlik/api")>();
  return { ...actual, guvenlikApi: { ...actual.guvenlikApi, ...guvenlikApiMock } };
});

// Seçmeli ders seçimi bekleyenler bandı (07.10.2026) — ayrıntısı
// dersler/SecimBekleyenler.test.tsx'te; burada varsayılan "bekleyen yok".
const derslerApiMock = vi.hoisted(() => ({
  pendingElectiveChoices: vi.fn(() => Promise.resolve({ school_year: 1, results: [] })),
}));
vi.mock("../dersler/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../dersler/api")>();
  return { ...actual, derslerApi: { ...actual.derslerApi, ...derslerApiMock } };
});

import KisilerPage from "./KisilerPage";

const STUDENT: Student = {
  id: 1,
  first_name: "Ayşe",
  last_name: "Yılmaz",
  full_name: "Ayşe Yılmaz",
  student_number: "123",
  class_level: 10,
  class_section: "A",
  class_label: "10/A",
  status: "ACTIVE",
};

const PERSONNEL: Personnel = {
  id: 5,
  first_name: "Mehmet",
  last_name: "Demirci",
  title: "Öğretmen",
  branch: "Coğrafya",
  branch_key: "cografya",
  is_active: true,
  full_name: "Mehmet Demirci",
};

const PREVIEW_REPORT: StudentImportReport = {
  file_hash: "abc",
  file_name: "",
  total_rows: 4,
  processed: 3,
  created_students: 2,
  updated_students: 1,
  unchanged_students: 0,
  already_imported: false,
  dry_run: true,
  warnings: [{ row_number: 3, field: "class", issue: "Sınıf/şube çözülemedi", raw_value: "8-A" }],
  skipped: [],
};

function page<T>(results: T[], count = results.length) {
  return { count, next: null, previous: null, results };
}

/** `route` derin bağlantıyı sınar: sekme URL'deki `tab` parametresinden okunur. */
function renderPage(route = "/kisiler") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter initialEntries={[route]}>
      <QueryClientProvider client={qc}>
        <SnackbarProvider>
          <ConfirmProvider>
            <KisilerPage />
          </ConfirmProvider>
        </SnackbarProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  okulApiMock.getGradeLevels.mockResolvedValue({
    levels: [
      { value: 9, label: "9" },
      { value: 10, label: "10" },
    ],
    prep_enabled: false,
  });
  okulApiMock.listStudents.mockResolvedValue(page([STUDENT]));
  okulApiMock.getStudent.mockResolvedValue({ ...STUDENT, gender: "K" });
  okulApiMock.listPersonnel.mockResolvedValue(page([PERSONNEL]));
  iepApiMock.list.mockResolvedValue({
    results: [
      {
        id: 7,
        student_id: 1,
        student_number: "123",
        full_name: "Ayşe Yılmaz",
        class_label: "10/A",
        // 07.10.2026: satır gerekçe + tedbirleri de taşır (ayrıntısı BepListesiPaneli.test).
        reason_category: "IEP",
        reason_label: "BEP",
        placement: "NONE",
        target_room_id: null,
        seat_preference: "NONE",
        solo_desk: false,
        extra_minutes: 0,
        reader: false,
        scribe: false,
        measures: [],
      },
    ],
  });
  guvenlikApiMock.durum.mockResolvedValue({
    password_set: true,
    locked: false,
    security_file_missing: false,
    reset_available: false,
    transition_pending: false,
    transition: "",
    protected_fields: [],
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("KisilerPage — öğrenci listesi", () => {
  it("mutlu yol: liste yüklenir (yalnız ad + no + sınıf + durum — KVKK'da fazlası yok)", async () => {
    renderPage();
    expect(await screen.findByText("Ayşe Yılmaz")).toBeInTheDocument();
    expect(screen.getByText("10/A")).toBeInTheDocument();
    expect(screen.getByText("Aktif")).toBeInTheDocument();
    expect(okulApiMock.listStudents).toHaveBeenCalledWith({
      search: "",
      classLevel: null,
      classSection: "",
      limit: 25,
      offset: 0,
    });
  });

  it("arama gecikmeli olarak sorguya yansır", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.type(screen.getByLabelText("Ara"), "yılmaz");

    await waitFor(() =>
      expect(okulApiMock.listStudents).toHaveBeenLastCalledWith(
        expect.objectContaining({ search: "yılmaz", offset: 0 }),
      ),
    );
  });

  it("boş liste: yönlendirici boş-durum kartı", async () => {
    okulApiMock.listStudents.mockResolvedValue(page<Student>([]));
    renderPage();
    expect(await screen.findByText("Gösterilecek öğrenci yok")).toBeInTheDocument();
  });

  it("hata: backend Türkçe mesajı hata bandında gösterilir", async () => {
    okulApiMock.listStudents.mockRejectedValue(
      new ApiError(500, "server_error", "Sicil okunamadı."),
    );
    renderPage();
    expect(await screen.findByText("Sicil okunamadı.")).toBeInTheDocument();
  });

  it("hata bandı canlı bölgedir — ekran okuyucuya duyurulur", async () => {
    okulApiMock.listStudents.mockRejectedValue(
      new ApiError(500, "server_error", "Sicil okunamadı."),
    );
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Sicil okunamadı.");
  });
});

describe("KisilerPage — öğrenci ekleme/düzenleme/silme", () => {
  it("zorunlu alan boşken istek atılmaz, hata alanın altında görünür", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: "Öğrenci ekle" }));
    const dialog = await screen.findByRole("dialog", { name: "Yeni öğrenci" });
    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));

    expect(await within(dialog).findByText("Ad zorunludur.")).toBeInTheDocument();
    expect(within(dialog).getByText("Soyad zorunludur.")).toBeInTheDocument();
    expect(okulApiMock.createStudent).not.toHaveBeenCalled();
  });

  it("yeni öğrenci: boş sınıf alanı null olarak gönderilir", async () => {
    okulApiMock.createStudent.mockResolvedValue({ ...STUDENT, id: 2 });
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: "Öğrenci ekle" }));
    const dialog = await screen.findByRole("dialog", { name: "Yeni öğrenci" });
    await user.type(within(dialog).getByLabelText(/^Ad \*$/), "Zeynep");
    await user.type(within(dialog).getByLabelText(/^Soyad \*$/), "Kaya");
    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));

    await waitFor(() =>
      expect(okulApiMock.createStudent).toHaveBeenCalledWith(
        expect.objectContaining({
          first_name: "Zeynep",
          last_name: "Kaya",
          class_level: null,
          status: "ACTIVE",
        }),
      ),
    );
  });

  it("cinsiyet elle girilebilir ama listede sütun olarak gösterilmez", async () => {
    okulApiMock.createStudent.mockResolvedValue({ ...STUDENT, id: 3 });
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    // Liste: cinsiyet sütunu YOKTUR (yalnız yerleştirme kuralı için tutulur).
    expect(screen.queryByRole("columnheader", { name: /Cinsiyet/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Öğrenci ekle" }));
    const dialog = await screen.findByRole("dialog", { name: "Yeni öğrenci" });
    await user.type(within(dialog).getByLabelText(/^Ad \*$/), "Zeynep");
    await user.type(within(dialog).getByLabelText(/^Soyad \*$/), "Kaya");
    const cinsiyet = within(dialog).getByLabelText("Cinsiyet");
    expect(within(dialog).getByRole("option", { name: "Belirtilmemiş" })).toBeInTheDocument();
    await user.selectOptions(cinsiyet, "K");
    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));

    await waitFor(() =>
      expect(okulApiMock.createStudent).toHaveBeenCalledWith(
        expect.objectContaining({ gender: "K" }),
      ),
    );
  });

  it("backend alan hatası (fields) ilgili alanın altına yazılır", async () => {
    okulApiMock.createStudent.mockRejectedValue(
      new ApiError(400, "validation_error", "Girdiğiniz bilgileri kontrol edin.", {
        student_number: ["Bu okul numarası zaten kayıtlı."],
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: "Öğrenci ekle" }));
    const dialog = await screen.findByRole("dialog", { name: "Yeni öğrenci" });
    await user.type(within(dialog).getByLabelText(/^Ad \*$/), "Zeynep");
    await user.type(within(dialog).getByLabelText(/^Soyad \*$/), "Kaya");
    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));

    expect(await within(dialog).findByText("Bu okul numarası zaten kayıtlı.")).toBeInTheDocument();
    expect(within(dialog).getByText("Girdiğiniz bilgileri kontrol edin.")).toBeInTheDocument();
  });

  it("satıra tıklama düzenleme formunu açar; alanlar dolu gelir", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: "Ayşe Yılmaz kaydını düzenle" }));
    const dialog = await screen.findByRole("dialog", { name: "Öğrenciyi düzenle" });
    expect(within(dialog).getByLabelText("Okul no")).toHaveValue("123");
  });

  it("kart cinsiyeti detay ucundan okur: liste satırında alan yoktur", async () => {
    okulApiMock.updateStudent.mockResolvedValue(STUDENT);
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: "Ayşe Yılmaz kaydını düzenle" }));
    const dialog = await screen.findByRole("dialog", { name: "Öğrenciyi düzenle" });
    await waitFor(() => expect(within(dialog).getByLabelText("Cinsiyet")).toHaveValue("K"));
    expect(okulApiMock.getStudent).toHaveBeenCalledWith(STUDENT.id);

    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));
    await waitFor(() =>
      expect(okulApiMock.updateStudent).toHaveBeenCalledWith(
        STUDENT.id,
        expect.objectContaining({ gender: "K" }),
      ),
    );
  });

  it("cinsiyet okunamazsa kayıt alanı göndermez: kayıtlı değer silinmez", async () => {
    okulApiMock.getStudent.mockRejectedValue(new Error("okunamadı"));
    okulApiMock.updateStudent.mockResolvedValue(STUDENT);
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: "Ayşe Yılmaz kaydını düzenle" }));
    const dialog = await screen.findByRole("dialog", { name: "Öğrenciyi düzenle" });
    expect(await within(dialog).findByText(/Cinsiyet bilgisi okunamadı/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText("Cinsiyet")).toBeDisabled();

    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));
    await waitFor(() => expect(okulApiMock.updateStudent).toHaveBeenCalled());
    expect(okulApiMock.updateStudent.mock.calls[0][1]).not.toHaveProperty("gender");
  });

  it("son sayfadaki tek kayıt silinince önceki sayfaya düşer (boş sayfada kilitlenmez)", async () => {
    const SON_KAYIT: Student = {
      ...STUDENT,
      id: 9,
      first_name: "Zeynep",
      last_name: "Kaya",
      full_name: "Zeynep Kaya",
    };
    // İkinci sayfada tek kayıt var; silinince o sayfa boşalır (count 26 → 25).
    let silindi = false;
    okulApiMock.listStudents.mockImplementation((params: StudentListParams) =>
      Promise.resolve(
        (params.offset ?? 0) === 0
          ? page([STUDENT], silindi ? 25 : 26)
          : silindi
            ? page<Student>([], 25)
            : page([SON_KAYIT], 26),
      ),
    );
    okulApiMock.deleteStudent.mockImplementation(() => {
      silindi = true;
      return Promise.resolve(undefined);
    });
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: /Sonraki/ }));
    await screen.findByText("Zeynep Kaya");

    await user.click(screen.getByRole("button", { name: "Zeynep Kaya kaydını düzenle" }));
    const dialog = await screen.findByRole("dialog", { name: "Öğrenciyi düzenle" });
    await user.click(within(dialog).getByRole("button", { name: "Sil" }));
    const confirmDialog = await screen.findByRole("dialog", {
      name: "Öğrenci sicilden silinsin mi?",
    });
    await user.click(within(confirmDialog).getByRole("button", { name: "Sil" }));

    // Önceki sayfa yeniden yüklenir: liste dolu ve sayfalama çubuğu yerinde.
    expect(await screen.findByText("Ayşe Yılmaz")).toBeInTheDocument();
    expect(screen.queryByText("Gösterilecek öğrenci yok")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Önceki/ })).toBeDisabled();
  });

  it("silme: onay dialogu onaylanınca API çağrılır", async () => {
    okulApiMock.deleteStudent.mockResolvedValue(undefined);
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: "Ayşe Yılmaz kaydını düzenle" }));
    const dialog = await screen.findByRole("dialog", { name: "Öğrenciyi düzenle" });
    await user.click(within(dialog).getByRole("button", { name: "Sil" }));

    // Başlık soru, gövde sonuç; "soft delete" jargonu yerine ne olduğu yazar.
    const confirmDialog = await screen.findByRole("dialog", {
      name: "Öğrenci sicilden silinsin mi?",
    });
    expect(
      within(confirmDialog).getByText(
        /Kayıt silinmez, gizlenir: geçmiş oturumların evrakı değişmez\./,
      ),
    ).toBeInTheDocument();
    expect(within(confirmDialog).queryByText(/soft delete/i)).not.toBeInTheDocument();
    await user.click(within(confirmDialog).getByRole("button", { name: "Sil" }));

    await waitFor(() => expect(okulApiMock.deleteStudent).toHaveBeenCalledWith(1));
  });
});

describe("KisilerPage — öğretmen sekmesi", () => {
  it("sekmeye geçince öğretmen listesi yüklenir", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("tab", { name: /Öğretmenler/ }));

    expect(await screen.findByText("Mehmet Demirci")).toBeInTheDocument();
    expect(screen.getByText("Coğrafya")).toBeInTheDocument();
    expect(okulApiMock.listPersonnel).toHaveBeenCalledWith({
      search: "",
      limit: 25,
      offset: 0,
    });
  });

  // docs/sozluk.md: arayüzde "öğretmen" — "personel" yalnız e-Okul raporunun
  // adı geçerken kalır ("Personel Listesi raporu").
  it("ekleme diyaloğu ve bildirim “öğretmen” der (“personel” değil)", async () => {
    okulApiMock.createPersonnel.mockResolvedValue(PERSONNEL);
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("tab", { name: /Öğretmenler/ }));
    await user.click(await screen.findByRole("button", { name: "Öğretmen ekle" }));

    const dialog = await screen.findByRole("dialog", { name: "Yeni öğretmen" });
    await user.type(within(dialog).getByLabelText(/^Ad \*$/), "Mehmet");
    await user.type(within(dialog).getByLabelText(/^Soyad \*$/), "Demirci");
    await user.click(within(dialog).getByRole("button", { name: "Kaydet" }));

    expect(await screen.findByText("Öğretmen eklendi.")).toBeInTheDocument();
    expect(screen.queryByText(/Personel eklendi/)).not.toBeInTheDocument();
    // e-Okul raporunun ADI değişmez.
    expect(screen.getByText(/OOK01001R1 — Personel Listesi raporunu/)).toBeInTheDocument();
  });

  it("öğretmen silme onayı başlıklıdır ve sonucu söyler", async () => {
    okulApiMock.deletePersonnel.mockResolvedValue(undefined);
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("tab", { name: /Öğretmenler/ }));
    await user.click(await screen.findByRole("button", { name: "Mehmet Demirci kaydını düzenle" }));

    const dialog = await screen.findByRole("dialog", { name: "Öğretmeni düzenle" });
    await user.click(within(dialog).getByRole("button", { name: "Sil" }));

    const onay = await screen.findByRole("dialog", { name: "Öğretmen sicilden silinsin mi?" });
    expect(within(onay).getByText(/gözetmen aday havuzundan kalkar/)).toBeInTheDocument();
    await user.click(within(onay).getByRole("button", { name: "Sil" }));

    await waitFor(() => expect(okulApiMock.deletePersonnel).toHaveBeenCalledWith(5));
    expect(await screen.findByText("Öğretmen silindi.")).toBeInTheDocument();
  });
});

describe("KisilerPage — BEP sekmesi", () => {
  it("üçüncü sekme BEP'tir; liste yalnız sekme açılınca istenir ve tam başlığıyla çizilir", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    expect(screen.getAllByRole("tab")).toHaveLength(3);
    // BEP verisi sekme açılmadan istenmez (özel nitelikli veri — gereksiz okuma yok).
    expect(iepApiMock.list).not.toHaveBeenCalled();

    await user.click(screen.getByRole("tab", { name: /BEP/ }));

    // Sekme etiketi kısa ("BEP ve tedbirler"), panel başlığı tam addır (07.10.2026).
    expect(await screen.findByText("BEP ve sınav tedbirleri")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Çıkar" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /BEP/ })).toHaveAttribute("aria-selected", "true");
    expect(iepApiMock.list).toHaveBeenCalledTimes(1);
    // Sicil sekmesinin parçaları kalktı.
    expect(screen.queryByText("Öğrenci sicili")).not.toBeInTheDocument();
  });

  it("derin bağlantı: /kisiler?tab=bep doğrudan BEP sekmesini açar (kılavuz buraya bağlanır)", async () => {
    renderPage("/kisiler?tab=bep");

    expect(await screen.findByText("BEP ve sınav tedbirleri")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /BEP/ })).toHaveAttribute("aria-selected", "true");
    expect(okulApiMock.listStudents).not.toHaveBeenCalled();
  });

  it("geçersiz sekme parametresi sessizce Öğrenciler sekmesine düşer", async () => {
    renderPage("/kisiler?tab=yok-boyle-sekme");

    expect(await screen.findByText("Öğrenci sicili")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Öğrenciler/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });
});

describe("KisilerPage — içe aktarma paneli", () => {
  it("yapıştırılan metin: önizleme raporu gösterilir, Aktar önizlemeden önce kapalıdır", async () => {
    okulApiMock.previewStudentImport.mockResolvedValue(PREVIEW_REPORT);
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    expect(screen.getByRole("button", { name: "Aktar" })).toBeDisabled();

    await user.type(screen.getByLabelText("Ya da tabloyu yapıştırın"), "ad\tsoyad");
    await user.click(screen.getByRole("button", { name: /Önizle/ }));

    await waitFor(() =>
      expect(okulApiMock.previewStudentImport).toHaveBeenCalledWith({ text: "ad\tsoyad" }),
    );
    expect(await screen.findByText("Önizleme — hiçbir kayıt yazılmadı")).toBeInTheDocument();
    expect(screen.getByText("Uyarılar (1)")).toBeInTheDocument();
    expect(screen.getByText("Sınıf/şube çözülemedi")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Aktar" })).toBeEnabled();
  });

  it("aktar: commit sonrası liste tazelenir ve already_imported uyarısı görünür", async () => {
    okulApiMock.previewStudentImport.mockResolvedValue(PREVIEW_REPORT);
    okulApiMock.commitStudentImport.mockResolvedValue({
      ...PREVIEW_REPORT,
      dry_run: false,
      already_imported: true,
      warnings: [],
    });
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.type(screen.getByLabelText("Ya da tabloyu yapıştırın"), "ad\tsoyad");
    await user.click(screen.getByRole("button", { name: /Önizle/ }));
    await screen.findByText("Önizleme — hiçbir kayıt yazılmadı");

    const callsBefore = okulApiMock.listStudents.mock.calls.length;
    await user.click(screen.getByRole("button", { name: "Aktar" }));

    await waitFor(() =>
      expect(okulApiMock.commitStudentImport).toHaveBeenCalledWith({ text: "ad\tsoyad" }),
    );
    expect(await screen.findByText(/daha önce aktarılmış/)).toBeInTheDocument();
    await waitFor(() =>
      expect(okulApiMock.listStudents.mock.calls.length).toBeGreaterThan(callsBefore),
    );
  });

  it("öğrenci aktarımı: seçmeli ders seçimi bekleyecek öğrenci önizlemede ve sonuçta söylenir", async () => {
    // 07.10.2026: şubesi değişen / yeni gelen öğrencinin yeni şubesi seçmeliyi
    // bölünerek okutuyorsa öğrenci seçim bekler — aktarmadan ÖNCE görünür.
    okulApiMock.previewStudentImport.mockResolvedValue({
      ...PREVIEW_REPORT,
      elective_choices_pending: 2,
    });
    okulApiMock.commitStudentImport.mockResolvedValue({
      ...PREVIEW_REPORT,
      dry_run: false,
      elective_choices_pending: 2,
    });
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.type(screen.getByLabelText("Ya da tabloyu yapıştırın"), "ad\tsoyad");
    await user.click(screen.getByRole("button", { name: /Önizle/ }));
    expect(
      await screen.findByText(/Aktarılırsa 2 öğrencinin seçmeli ders seçimi bekleyecek/),
    ).toBeInTheDocument();

    const bantSorgusu = derslerApiMock.pendingElectiveChoices.mock.calls.length;
    await user.click(screen.getByRole("button", { name: "Aktar" }));

    expect(
      await screen.findByRole("link", { name: "Ders Havuzu → Seçimleri yap" }),
    ).toHaveAttribute("href", "/dersler?secim=bekleyen");
    // Aktarım şube değiştirdi: bekleyenler bandı da tazelenir.
    await waitFor(() =>
      expect(derslerApiMock.pendingElectiveChoices.mock.calls.length).toBeGreaterThan(bantSorgusu),
    );
  });

  it("öğretmen aktarımı: branşlardan üretilen zümreler sonuçta bildirilir ve Ayarlar'a bağlanır", async () => {
    const rapor = {
      file_hash: "xyz",
      file_name: "",
      total_rows: 2,
      processed: 2,
      created_personnel: 2,
      updated_personnel: 0,
      unchanged_personnel: 0,
      already_imported: false,
      dry_run: true,
      warnings: [],
      skipped: [],
    };
    okulApiMock.previewPersonnelImport.mockResolvedValue(rapor);
    okulApiMock.commitPersonnelImport.mockResolvedValue({
      ...rapor,
      dry_run: false,
      departments_created: ["Coğrafya", "Fizik"],
    });
    const user = userEvent.setup();
    renderPage("/kisiler?tab=personel");

    await user.type(await screen.findByLabelText("Ya da tabloyu yapıştırın"), "ad\tsoyad");
    await user.click(screen.getByRole("button", { name: /Önizle/ }));
    // Önizleme zümre ÜRETMEZ — bant yalnız aktarım sonucunda görünür.
    await screen.findByText("Önizleme — hiçbir kayıt yazılmadı");
    expect(screen.queryByText(/zümre oluşturuldu/)).toBeNull();

    await user.click(screen.getByRole("button", { name: "Aktar" }));
    expect(
      await screen.findByText(/Öğretmenlerin branşlarından 2 zümre oluşturuldu: Coğrafya, Fizik/),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ayarlar → Zümreler" })).toHaveAttribute(
      "href",
      "/ayarlar?tab=zumreler",
    );
  });

  it("önizleme hatası: backend mesajı bantta görünür, Aktar kapalı kalır", async () => {
    okulApiMock.previewStudentImport.mockRejectedValue(
      new ApiError(
        400,
        "validation_error",
        "Dosya (file) veya metin (text) alanlarından biri gerekli.",
      ),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.type(screen.getByLabelText("Ya da tabloyu yapıştırın"), "x");
    await user.click(screen.getByRole("button", { name: /Önizle/ }));

    expect(
      await screen.findByText("Dosya (file) veya metin (text) alanlarından biri gerekli."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Aktar" })).toBeDisabled();
  });

  it("dosya seçimi kaldırılınca yapıştırma alanı yeniden etkinleşir", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    const dosyaAlani = screen.getByLabelText(
      "Dosya (e-Okul .xls veya şablon .xlsx)",
    ) as HTMLInputElement;
    // e-Okul ihracı BÜYÜK harfli .XLS uzantısıyla iner — seçici onu da kabul etmeli.
    expect(dosyaAlani.accept).toContain(".xls");
    await user.upload(dosyaAlani, new File(["x"], "OOG01001R020_827.XLS"));
    expect(screen.getByLabelText("Ya da tabloyu yapıştırın")).toBeDisabled();

    await user.click(screen.getByRole("button", { name: /Dosyayı kaldır/ }));

    expect(screen.getByLabelText("Ya da tabloyu yapıştırın")).toBeEnabled();
    expect(dosyaAlani.files?.length ?? 0).toBe(0);
  });

  it("şablon indir: blob dosya olarak kaydedilir", async () => {
    const blob = new Blob(["x"]);
    okulApiMock.studentTemplate.mockResolvedValue(blob);
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Ayşe Yılmaz");

    await user.click(screen.getByRole("button", { name: "Şablon indir" }));

    await waitFor(() => expect(saveBlob).toHaveBeenCalledWith(blob, "sablon-ogrenci.xlsx"));
  });
});
