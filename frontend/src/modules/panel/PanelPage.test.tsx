// Genel Bakış testleri (24.12.2026): iş satırı → doğru sayfa, boş durum, yaklaşan
// sınavların bağlantısı, okunamayan veride sayfanın ayakta kalması.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Dashboard, DashboardTask } from "./api";
import { taskAction } from "./api";

const get = vi.hoisted(() => vi.fn());
vi.mock("./api", async (importActual) => {
  const actual = await importActual<typeof import("./api")>();
  return { ...actual, dashboardApi: { get } };
});

import PanelPage from "./PanelPage";

const is = (ek: Partial<DashboardTask>): DashboardTask => ({
  kind: "session_draft",
  tone: "draft",
  badge: "Taslak",
  title: "Kasım Oturumu dağıtılmadı",
  detail: "Sınav tarihi 10.11.2026.",
  target_id: 7,
  ...ek,
});

const VERI: Dashboard = {
  semester_label: "2026-2027 · 1. dönem",
  tasks: [
    is({
      kind: "absence_overdue",
      tone: "urgent",
      badge: "Süresi geçti",
      title: "2 mazeret kararı bekliyor",
      target_id: null,
    }),
    is({}),
  ],
  upcoming: [
    {
      date: "2026-11-10",
      weekday_label: "Salı",
      days_left: 1,
      items: [
        {
          kind: "session",
          target_id: 7,
          time_label: "09:20",
          title: "Kasım Oturumu",
          courses: ["Coğrafya — 9. Sınıf"],
          status: "DRAFT",
          status_label: "Taslak",
          is_makeup: false,
        },
        {
          kind: "calendar",
          target_id: 3,
          time_label: "11:00",
          title: "4. Ders",
          courses: ["Fizik — 10. Sınıf", "Kimya — 9. Sınıf"],
          status: "APPROVED",
          status_label: "Oturum yok",
          is_makeup: false,
        },
      ],
    },
  ],
  upcoming_more_days: 2,
  counts: { students: 1144, sections: 8, personnel: 40, rooms: 4 },
};

function ekranaBas() {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <PanelPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  get.mockReset();
  get.mockResolvedValue(VERI);
});

describe("PanelPage", () => {
  it("bekleyen işi yapılacağı sayfaya bağlar", async () => {
    ekranaBas();
    const liste = await screen.findByRole("region", { name: /Sizi bekleyenler/ });
    expect(within(liste).getByText("2 iş")).toBeInTheDocument();
    expect(
      within(liste).getByRole("link", { name: "Karar ver: 2 mazeret kararı bekliyor" }),
    ).toHaveAttribute("href", "/mazeret");
    expect(
      within(liste).getByRole("link", { name: "Oturumu aç: Kasım Oturumu dağıtılmadı" }),
    ).toHaveAttribute("href", "/oturumlar/7");
    expect(screen.getByText("2026-2027 · 1. dönem")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Yeni oturum" })).toHaveAttribute(
      "href",
      "/oturumlar?yeni=1",
    );
  });

  it("yaklaşan sınavı gününe dizer; oturumu olmayan takvime gider", async () => {
    ekranaBas();
    const bolum = await screen.findByRole("region", { name: "Yaklaşan sınavlar" });
    expect(within(bolum).getByRole("heading", { level: 3 })).toHaveTextContent(
      "10.11.2026 Salıyarın",
    );
    expect(within(bolum).getByRole("link", { name: /Kasım Oturumu/ })).toHaveAttribute(
      "href",
      "/oturumlar/7",
    );
    expect(within(bolum).getByRole("link", { name: /Fizik — 10. Sınıf/ })).toHaveAttribute(
      "href",
      "/takvimler/3",
    );
    expect(within(bolum).getByText(/2 sınav günü daha/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Öğrenci\s*1\.144/ })).toHaveAttribute(
      "href",
      "/kisiler",
    );
  });

  it("iş ve sınav yokken bunu söyler", async () => {
    get.mockResolvedValue({ ...VERI, tasks: [], upcoming: [], upcoming_more_days: 0 });
    ekranaBas();
    expect(await screen.findByText("Şu an bekleyen iş yok.")).toBeInTheDocument();
    expect(screen.getByText(/bugünden sonra sınav yok/)).toBeInTheDocument();
  });

  it("veri okunamazsa sayfa ayakta kalır ve yeniden denenir", async () => {
    get.mockRejectedValueOnce(new Error("bağlantı yok"));
    ekranaBas();
    expect(await screen.findByRole("alert")).toHaveTextContent("okunamadı");
    expect(screen.getByRole("heading", { level: 1, name: "Genel Bakış" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Yeniden dene" }));
    expect(await screen.findByText("2 mazeret kararı bekliyor")).toBeInTheDocument();
  });
});

describe("taskAction", () => {
  it.each([
    ["setup_year", null, "/ayarlar?tab=ders-yillari"],
    ["setup_students", null, "/kisiler"],
    ["setup_rooms", null, "/salonlar"],
    ["setup_calendar", null, "/takvimler"],
    ["absence_pending", null, "/mazeret"],
    ["makeup_waiting", null, "/mazeret"],
    ["makeup_plan_draft", 4, "/mazeret?tab=takvim"],
    ["makeup_plan_sessions", 4, "/mazeret?tab=takvim"],
    ["elective_choices", null, "/dersler?secim=bekleyen"],
    ["elective_sections", null, "/dersler"],
    ["session_distributed", 5, "/oturumlar/5"],
    ["session_past", null, "/oturumlar"],
    ["session_past", 5, "/oturumlar/5"],
    ["session_more", null, "/oturumlar"],
    ["calendar_draft", 3, "/takvimler/3"],
    ["calendar_sessions", 3, "/takvimler/3"],
    ["ministry_pending", 3, "/takvimler/3"],
  ])("%s (%s) → %s", (kind, target_id, to) => {
    expect(taskAction(is({ kind, target_id }))?.to).toBe(to);
  });

  it("bilinmeyen türe düğme çizmez", () => {
    expect(taskAction(is({ kind: "yeni_tur" }))).toBeNull();
  });
});
