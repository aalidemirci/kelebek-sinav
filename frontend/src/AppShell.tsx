import { useState } from "react";
import type { ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";

import UpdateBanner from "./modules/guncelleme/UpdateBanner";
import DensitySwitcher from "./ui/DensitySwitcher";
import Icon from "./ui/Icon";
import ThemeSwitcher from "./ui/ThemeSwitcher";

interface NavItem {
  to: string;
  label: string;
  icon: string;
}

// Gezinme etiketi KISA addır; sıra bilinçlidir (değiştirme — kullanıcı kas
// hafızası). Ana sayfanın tek adı "Genel Bakış"tır: eskiden gezinmede "Panel",
// üst çubukta "Genel bakış", sayfada "Panel" yazıyordu (docs/sozluk.md §4).
const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Genel Bakış", icon: "space_dashboard" },
  { to: "/takvimler", label: "Takvimler", icon: "calendar_month" },
  { to: "/oturumlar", label: "Oturumlar", icon: "event_seat" },
  // 19.09.2026: yeni öğe oturumların ARDINA eklendi — mevcut öğelerin birbirine
  // göre sırası değişmedi (iş akışı: oturum → yoklama → mazeret).
  { to: "/mazeret", label: "Mazeret Takibi", icon: "assignment_late" },
  { to: "/salonlar", label: "Salonlar", icon: "meeting_room" },
  { to: "/kisiler", label: "Kişiler", icon: "group" },
  { to: "/dersler", label: "Ders Havuzu", icon: "menu_book" },
  { to: "/ayarlar", label: "Ayarlar", icon: "settings" },
  { to: "/kilavuz", label: "Kılavuz", icon: "auto_stories" },
];

// Üst çubuk başlığı sayfanın h1'iyle AYNIDIR (docs/sozluk.md §4) — Başlık
// Düzeninde tam ad. Bir sayfanın h1'i değişirse burası da değişir; eşlik
// `App.test.tsx` "üst çubuk başlığı" testiyle korunur.
const PAGE_TITLES: Array<[prefix: string, title: string]> = [
  ["/takvimler", "Sınav Takvimleri"],
  ["/oturumlar", "Sınav Oturumları"],
  ["/mazeret", "Mazeret Takibi"],
  ["/salonlar", "Sınav Salonları"],
  ["/kisiler", "Kişiler"],
  ["/dersler", "Ders Havuzu"],
  ["/ayarlar", "Ayarlar"],
  ["/kilavuz", "Kullanım Kılavuzu"],
  ["/hakkinda", "Hakkında ve Lisans"],
  ["/kurulum", "Kurulum Sihirbazı"],
  ["/", "Genel Bakış"],
];

const COLLAPSE_KEY = "kelebek-sinav-sidebar-collapsed";

function pageTitle(pathname: string): string {
  return (
    PAGE_TITLES.find(([prefix]) =>
      prefix === "/" ? pathname === "/" : pathname.startsWith(prefix),
    )?.[1] ?? "Kelebek Sınav"
  );
}

function navLinkClass(isActive: boolean, collapsed: boolean): string {
  const base = `group relative flex min-h-[var(--ks-control-height)] shrink-0 items-center overflow-hidden rounded-shape-md text-label-large font-medium transition-all duration-short-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
    collapsed ? "justify-center px-2" : "gap-3 px-3"
  }`;
  return isActive
    ? `${base} bg-sidebar-active font-semibold text-on-sidebar`
    : `${base} text-on-sidebar-muted hover:bg-on-sidebar/8 hover:text-on-sidebar`;
}

function SidebarContent({
  collapsed,
  onNavigate,
}: {
  collapsed: boolean;
  onNavigate?: () => void;
}) {
  return (
    <>
      <div
        className={`flex h-16 shrink-0 items-center border-b border-on-sidebar/10 ${
          collapsed ? "justify-center px-2" : "gap-3 px-4"
        }`}
      >
        <span className="ks-logo-tile flex h-10 w-10 shrink-0 items-center justify-center rounded-shape-md">
          <img src="/app-logo.png" alt="" className="h-8 w-8 object-contain" />
        </span>
        {!collapsed && (
          <div className="min-w-0">
            <p className="truncate text-title-medium font-semibold tracking-tight text-on-sidebar">
              Kelebek Sınav
            </p>
          </div>
        )}
      </div>

      {/* Alçak ekranda gezinme kendi içinde kayar; alttaki tema/yoğunluk kesilmez. */}
      <nav
        aria-label="Ana gezinme"
        className="scrollbar-none flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto px-3 py-3"
      >
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === "/"}
            title={collapsed ? item.label : undefined}
            aria-label={collapsed ? item.label : undefined}
            onClick={onNavigate}
            className={({ isActive }) => navLinkClass(isActive, collapsed)}
          >
            <span aria-hidden="true" className="state-layer" />
            <Icon name={item.icon} size="xl" filled className="relative z-10 shrink-0 opacity-95" />
            {!collapsed && <span className="relative z-10 truncate">{item.label}</span>}
          </NavLink>
        ))}
      </nav>

      <div className="shrink-0 space-y-0.5 border-t border-on-sidebar/10 px-3 py-2">
        {!collapsed && (
          <p className="flex items-center gap-2 px-3 py-1.5 text-body-small text-on-sidebar-muted">
            <span className="h-2 w-2 rounded-full bg-success" />
            Veriler bu cihazda
          </p>
        )}
        <NavLink
          to="/hakkinda"
          title={collapsed ? "Hakkında ve Lisans" : undefined}
          aria-label={collapsed ? "Hakkında ve Lisans" : undefined}
          onClick={onNavigate}
          className={({ isActive }) => navLinkClass(isActive, collapsed)}
        >
          <span aria-hidden="true" className="state-layer" />
          <Icon name="info" size="xl" filled className="relative z-10 shrink-0 opacity-95" />
          {!collapsed && <span className="relative z-10 truncate">Hakkında ve Lisans</span>}
        </NavLink>
        <DensitySwitcher
          collapsed={collapsed}
          className="text-on-sidebar-muted hover:bg-on-sidebar/8 hover:text-on-sidebar"
        />
        <div
          className={`flex min-h-[var(--ks-control-height)] items-center rounded-shape-md ${
            collapsed ? "justify-center" : "gap-1 px-1"
          }`}
        >
          <ThemeSwitcher className="text-on-sidebar-muted hover:bg-on-sidebar/8 hover:text-on-sidebar" />
          {!collapsed && <span className="text-label-large text-on-sidebar-muted">Tema</span>}
        </div>
      </div>
    </>
  );
}

export default function AppShell({ children }: { children: ReactNode }) {
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(
    () => window.localStorage.getItem(COLLAPSE_KEY) === "true",
  );
  const [mobileOpen, setMobileOpen] = useState(false);
  const title = pageTitle(location.pathname);

  const toggleCollapsed = () => {
    setCollapsed((current) => {
      const next = !current;
      window.localStorage.setItem(COLLAPSE_KEY, String(next));
      return next;
    });
  };

  return (
    <div className="flex min-h-screen bg-surface text-on-surface">
      <aside
        className={`ks-sidebar sticky top-0 z-40 hidden h-screen shrink-0 flex-col transition-[width] duration-medium-1 ease-emphasized lg:flex ${
          collapsed ? "w-[4.75rem]" : "w-60"
        }`}
      >
        <SidebarContent collapsed={collapsed} />
        <button
          type="button"
          onClick={toggleCollapsed}
          aria-label={collapsed ? "Kenar çubuğunu genişlet" : "Kenar çubuğunu daralt"}
          title={collapsed ? "Kenar çubuğunu genişlet" : "Kenar çubuğunu daralt"}
          className="absolute -right-3 top-[3.125rem] flex h-7 w-7 items-center justify-center rounded-full border border-outline-variant bg-surface-container-lowest text-on-surface-variant shadow-elevation-2 transition hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          <Icon name={collapsed ? "chevron_right" : "chevron_left"} size="sm" />
        </button>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* YALNIZ dar pencerede (menü çekmecesi için): geniş ekranda sayfanın kendi
            h1'i vardır, aynı adı ikinci kez yazan bir çubuk yer kaplamasın. */}
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-outline-variant/70 bg-surface-container-lowest/95 px-4 backdrop-blur-md sm:px-5 lg:hidden">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            aria-label="Gezinme menüsünü aç"
            className="ks-icon-button"
          >
            <Icon name="menu" />
          </button>
          <img
            src="/app-logo.png"
            alt=""
            className="ks-logo-tile h-9 w-9 shrink-0 rounded-shape-sm object-contain"
          />
          <p className="min-w-0 truncate text-title-medium font-semibold text-on-surface">
            {title}
          </p>

          {/* Tema anahtarı YALNIZ kenar çubuğundadır (görünüm ayarları bir arada:
              yoğunluk + tema; dar ekranda menü çekmecesinden erişilir). Eskiden
              burada ikinci bir kopyası vardı — aynı ayarın iki düğmesi hangisinin
              "asıl" olduğu sorusunu doğuruyordu. */}
        </header>

        {/* clip: taşma kırpılır ama kaydırma kabı oluşmaz; hidden içerideki sticky'yi bozar. */}
        <main className="min-w-0 flex-1 overflow-x-clip px-4 py-5 sm:px-5 lg:px-7 lg:py-5">
          <div className="mx-auto w-full max-w-[100rem]">
            {/* F8: GitHub sürüm denetimi — kabuk remount olmadığından denetim
                uygulama ömründe bir kez koşar; çevrimdışıysa sessizce gizli. */}
            <UpdateBanner />
            {children}
          </div>
        </main>
      </div>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            className="absolute inset-0 animate-scrim-in bg-scrim/50 backdrop-blur-sm"
            aria-label="Gezinme menüsünü kapat"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="ks-sidebar relative flex h-full w-72 animate-dialog-in flex-col shadow-elevation-4">
            <SidebarContent collapsed={false} onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
    </div>
  );
}
