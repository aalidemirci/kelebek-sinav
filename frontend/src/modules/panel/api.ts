// Genel Bakış API istemcisi (24.12.2026) — backend `apps/sinav/services_dashboard.py`.
// Metinler sunucudan gelir (kural kopyası yazılmaz); arayüz yalnız işin TÜRÜNDEN
// gidilecek sayfayı ve düğme adını seçer.

import { api } from "../../lib/api";
import { SECIM_BEKLEYENLER_YOLU } from "../dersler/SecimBekleyenler";

export type TaskTone = "setup" | "urgent" | "warning" | "draft";

export interface DashboardTask {
  kind: string;
  tone: TaskTone;
  badge: string;
  title: string;
  detail: string;
  target_id: number | null;
}

export interface UpcomingItem {
  kind: "session" | "calendar" | "makeup_plan";
  target_id: number;
  time_label: string;
  title: string;
  courses: string[];
  status: string;
  status_label: string;
  is_makeup: boolean;
}

export interface UpcomingDay {
  date: string; // ISO — görüntü lib/format.ts::formatDate
  weekday_label: string;
  days_left: number;
  items: UpcomingItem[];
}

export interface Dashboard {
  semester_label: string;
  tasks: DashboardTask[];
  upcoming: UpcomingDay[];
  upcoming_more_days: number;
  counts: { students: number; sections: number; personnel: number; rooms: number };
}

export const DASHBOARD_KEY = ["dashboard"] as const;

export const dashboardApi = {
  get: () => api.get<Dashboard>("/dashboard/"),
};

const detay = (kok: string, id: number | null) => (id === null ? kok : `${kok}/${id}`);

/** İşin açıldığı sayfa ve düğme adı; bilinmeyen tür düğmesiz gösterilir. */
export function taskAction(task: DashboardTask): { to: string; label: string } | null {
  switch (task.kind) {
    case "setup_year":
      return { to: "/ayarlar?tab=ders-yillari", label: "Ders yılını tanımla" };
    case "setup_students":
      return { to: "/kisiler", label: "Listeyi yükle" };
    case "setup_rooms":
      return { to: "/salonlar", label: "Salonları oluştur" };
    case "setup_calendar":
      return { to: "/takvimler", label: "Takvim oluştur" };
    case "absence_overdue":
    case "absence_pending":
      return { to: "/mazeret", label: "Karar ver" };
    case "makeup_waiting":
      return { to: "/mazeret", label: "Kayıtları aç" };
    case "makeup_plan_draft":
    case "makeup_plan_sessions":
      return { to: "/mazeret?tab=takvim", label: "Takvimi aç" };
    case "elective_choices":
      return { to: SECIM_BEKLEYENLER_YOLU, label: "Seçimleri yap" };
    case "elective_sections":
      return { to: "/dersler", label: "Şubeleri gir" };
    case "session_draft":
    case "session_distributed":
      return { to: detay("/oturumlar", task.target_id), label: "Oturumu aç" };
    case "session_past":
    case "session_more":
      return {
        to: detay("/oturumlar", task.target_id),
        label: task.target_id === null ? "Oturumları aç" : "Oturumu aç",
      };
    case "calendar_draft":
    case "calendar_sessions":
    case "ministry_pending":
      return { to: detay("/takvimler", task.target_id), label: "Takvimi aç" };
    default:
      return null;
  }
}

export function upcomingLink(item: UpcomingItem): string {
  if (item.kind === "session") return `/oturumlar/${item.target_id}`;
  if (item.kind === "calendar") return `/takvimler/${item.target_id}`;
  return "/mazeret?tab=takvim";
}
