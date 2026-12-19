// "Sınav muafiyetleri" bölümü testleri (19.12.2026): liste + boş durum, ekleme (okul
// numarası GÖVDEDE, ders kimliğiyle), sunucu reddinin gösterimi, kaldırma onayı (SATIR
// kimliğiyle; onay ve bildirim metninde öğrenci adı ve okul numarası YOK) ve bölümde
// gerekçe/açıklama alanı bulunmadığı. KVKK: ad ve numaralar UYDURMADIR.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../lib/api";
import { ConfirmProvider } from "../../ui/ConfirmProvider";
import { SnackbarProvider } from "../../ui/SnackbarProvider";
import type { ExamExemption, ExemptionCourse } from "./api";

const exemption = vi.hoisted(() => ({ list: vi.fn(), add: vi.fn(), remove: vi.fn() }));

vi.mock("./api", async (importActual) => {
  const actual = await importActual<typeof import("./api")>();
  return { ...actual, exemptionApi: exemption };
});

import SinavMuafiyetleriBolumu from "./SinavMuafiyetleriBolumu";

const DERSLER: ExemptionCourse[] = [
  { id: 11, name: "Birinci Yabancı Dil", levels: [9, 10, 11, 12] },
  { id: 12, name: "Coğrafya", levels: [9, 10] },
];
// Satır kimliği (id) öğrenci pk'si DEĞİLDİR; yanıt öğrenci pk'si taşımaz.
const SATIR: ExamExemption = {
  id: 41,
  student_number: "101",
  full_name: "Ayşe Yılmaz",
  class_label: "9/A",
  course_id: 11,
  course_name: "Birinci Yabancı Dil",
};

function kur() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <SnackbarProvider>
        <ConfirmProvider>
          <SinavMuafiyetleriBolumu />
        </ConfirmProvider>
      </SnackbarProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  exemption.list.mockResolvedValue({ results: [], courses: DERSLER });
});
afterEach(() => {
  vi.clearAllMocks();
});

describe("SinavMuafiyetleriBolumu", () => {
  it("boş durumda açıklamayı ve boş liste notunu gösterir; gerekçe alanı yoktur", async () => {
    kur();
    expect(await screen.findByText("Kayıtlı sınav muafiyeti yok.")).toBeInTheDocument();
    expect(screen.getByText(/gerekçe ya da açıklama kaydedilmez/)).toBeInTheDocument();
    // KVKK md. 6: bölümde yalnız okul no ve ders girilir.
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    expect(screen.queryByLabelText(/gerekçe|açıklama|tanı|rapor/i)).not.toBeInTheDocument();
  });

  it("okul numarası ve dersle muafiyet ekler", async () => {
    exemption.add.mockResolvedValue({ id: 41 });
    const user = userEvent.setup();
    kur();
    await screen.findByText("Kayıtlı sınav muafiyeti yok.");
    const dugme = screen.getByRole("button", { name: /Muafiyet ekle/ });
    expect(dugme).toBeDisabled();

    await user.type(screen.getByLabelText("Okul no"), " 101 ");
    await user.selectOptions(screen.getByLabelText("Muaf olduğu ders"), "11");
    await user.click(dugme);

    await waitFor(() => expect(exemption.add).toHaveBeenCalledWith("101", 11));
    expect(await screen.findByText("Muafiyet kaydedildi.")).toBeInTheDocument();
    expect(screen.getByLabelText("Okul no")).toHaveValue("");
  });

  it("sunucunun ret gerekçesini gösterir", async () => {
    exemption.add.mockRejectedValue(
      new ApiError(400, "validation_error", "Bu okul numarasıyla aktif öğrenci bulunamadı."),
    );
    const user = userEvent.setup();
    kur();
    await screen.findByText("Kayıtlı sınav muafiyeti yok.");
    await user.type(screen.getByLabelText("Okul no"), "999");
    await user.selectOptions(screen.getByLabelText("Muaf olduğu ders"), "12");
    await user.click(screen.getByRole("button", { name: /Muafiyet ekle/ }));
    expect(
      await screen.findByText("Bu okul numarasıyla aktif öğrenci bulunamadı."),
    ).toBeInTheDocument();
  });

  it("satırı gösterir ve onayla SATIR kimliğiyle kaldırır; onayda ad ve numara yok", async () => {
    exemption.list.mockResolvedValue({ results: [SATIR], courses: DERSLER });
    exemption.remove.mockResolvedValue(undefined);
    const user = userEvent.setup();
    kur();
    const satir = (await screen.findByText("Ayşe Yılmaz")).closest("tr") as HTMLElement;
    expect(within(satir).getByText("Birinci Yabancı Dil")).toBeInTheDocument();
    expect(screen.getByText("1 kayıt")).toBeInTheDocument();

    await user.click(within(satir).getByRole("button", { name: /Kaldır/ }));
    const onay = await screen.findByRole("dialog", { name: "Muafiyet kaldırılsın mı?" });
    expect(onay).not.toHaveTextContent("Ayşe");
    expect(onay).not.toHaveTextContent("101");
    expect(exemption.remove).not.toHaveBeenCalled();
    await user.click(within(onay).getByRole("button", { name: "Kaldır" }));

    await waitFor(() => expect(exemption.remove).toHaveBeenCalledWith(41));
    expect(await screen.findByText("Muafiyet kaldırıldı.")).toBeInTheDocument();
  });
});
