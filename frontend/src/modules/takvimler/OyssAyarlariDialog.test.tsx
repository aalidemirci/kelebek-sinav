// OYSS ayarları penceresi (19.12.2026): ders saatleri ve ders eşleşmeleri sunucudan
// gelen seçeneklerle düzenlenir; "kendiliğinden" null, "uygulanmaz" 0 olarak gider.
// İki sınavlı günün iki saati aynı olamaz; "Varsayılana dön" Bakanlık kuralına çeker.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SnackbarProvider } from "../../ui/SnackbarProvider";
import type { OyssSettings } from "./api";

const calApi = vi.hoisted(() => ({
  oyssSettings: vi.fn(),
  saveOyssSettings: vi.fn(),
}));

vi.mock("./api", async (importActual) => {
  const actual = await importActual<typeof import("./api")>();
  return { ...actual, examCalendarApi: { ...actual.examCalendarApi, ...calApi } };
});

import OyssAyarlariDialog from "./OyssAyarlariDialog";

function ayarlar(overrides: Partial<OyssSettings> = {}): OyssSettings {
  return {
    single_period: 2,
    double_periods: [2, 4],
    default_single_period: 2,
    default_double_periods: [2, 4],
    period_options: [1, 2, 3, 4, 5, 6, 7, 8],
    rows: [
      {
        key: "11:matematik",
        level: 11,
        level_label: "11. Sınıf",
        course_name: "Matematik",
        default_course_id: 31,
        default_course_name: "Seçmeli Matematik",
        course_id: null,
        options: [
          { id: 31, name: "Seçmeli Matematik" },
          { id: 32, name: "Seçmeli Temel Matematik" },
        ],
      },
      {
        key: "9:ingilizce",
        level: 9,
        level_label: "9. Sınıf",
        course_name: "İngilizce",
        default_course_id: 41,
        default_course_name: "Birinci Yabancı Dil",
        course_id: null,
        options: [{ id: 41, name: "Birinci Yabancı Dil" }],
      },
    ],
    ...overrides,
  };
}

function ciz(onSaved = vi.fn()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <SnackbarProvider>
        <OyssAyarlariDialog calendarId={5} onClose={vi.fn()} onSaved={onSaved} />
      </SnackbarProvider>
    </QueryClientProvider>,
  );
  return onSaved;
}

afterEach(() => vi.clearAllMocks());

describe("OyssAyarlariDialog", () => {
  it("eşleşmeyi ve ders saatini değiştirip kaydeder", async () => {
    calApi.oyssSettings.mockResolvedValue(ayarlar());
    calApi.saveOyssSettings.mockResolvedValue(ayarlar());
    const onSaved = ciz();
    const user = userEvent.setup();

    const matematik = await screen.findByLabelText("Matematik — 11. Sınıf");
    expect(
      screen.getByRole("option", { name: "Kendiliğinden (Seçmeli Matematik)" }),
    ).toBeInTheDocument();
    await user.selectOptions(matematik, "Seçmeli Temel Matematik");
    await user.selectOptions(
      screen.getByLabelText("İngilizce — 9. Sınıf"),
      "Bu okulda OYSS uygulanmaz",
    );
    await user.selectOptions(screen.getByLabelText("Günde tek sınav"), "3. ders saati");
    await user.click(screen.getByRole("button", { name: "Kaydet" }));

    await waitFor(() => expect(calApi.saveOyssSettings).toHaveBeenCalledTimes(1));
    expect(calApi.saveOyssSettings).toHaveBeenCalledWith(5, {
      single_period: 3,
      double_periods: [2, 4],
      courses: { "11:matematik": 32, "9:ingilizce": 0 },
    });
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });

  it("iki sınavlı günde aynı ders saatini kaydettirmez", async () => {
    calApi.oyssSettings.mockResolvedValue(ayarlar());
    ciz();
    const user = userEvent.setup();

    await user.selectOptions(
      await screen.findByLabelText("İki sınavlı günde ikinci sınav"),
      "2. ders saati",
    );

    expect(screen.getByText("İki sınav aynı ders saatinde olamaz.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Kaydet" })).toBeDisabled();
  });

  it("varsayılana dön Bakanlık kuralına ve kendiliğinden eşleşmeye çeker", async () => {
    calApi.oyssSettings.mockResolvedValue(
      ayarlar({
        single_period: 5,
        double_periods: [3, 6],
        rows: ayarlar().rows.map((r) => ({ ...r, course_id: 0 })),
      }),
    );
    calApi.saveOyssSettings.mockResolvedValue(ayarlar());
    ciz();
    const user = userEvent.setup();

    await screen.findByLabelText("Matematik — 11. Sınıf");
    await user.click(screen.getByRole("button", { name: "Varsayılana dön" }));
    await user.click(screen.getByRole("button", { name: "Kaydet" }));

    await waitFor(() => expect(calApi.saveOyssSettings).toHaveBeenCalledTimes(1));
    expect(calApi.saveOyssSettings).toHaveBeenCalledWith(5, {
      single_period: 2,
      double_periods: [2, 4],
      courses: { "11:matematik": null, "9:ingilizce": null },
    });
  });
});
