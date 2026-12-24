// Genel Bakış (24.12.2026 — işe dönük ekran): solda "Sizi bekleyenler", sağda
// "Yaklaşan sınavlar" ve okul sayıları. Eski modül kartları menünün kopyasıydı, kalktı.
// Sayfanın TEK adı "Genel Bakış"tır (gezinme + üst çubuk + h1 — docs/sozluk.md §4).

import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { formatDate, formatNumber } from "../../lib/format";
import Button from "../../ui/Button";
import Icon from "../../ui/Icon";
import { SkeletonList } from "../../ui/Skeleton";
import type { Dashboard, DashboardTask, TaskTone, UpcomingDay, UpcomingItem } from "./api";
import { DASHBOARD_KEY, dashboardApi, taskAction, upcomingLink } from "./api";

const ODAK =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-surface";

const ROZET: Record<TaskTone, string> = {
  setup: "bg-subject-2 text-on-surface",
  urgent: "bg-error-container text-on-error-container",
  warning: "bg-tertiary-container text-on-tertiary-container",
  draft: "bg-surface-container-high text-on-surface-variant",
};

function IsSatiri({ task }: { task: DashboardTask }) {
  const eylem = taskAction(task);
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
      <span
        className={`min-w-28 rounded-full px-3 py-1 text-center text-label-small ${ROZET[task.tone]}`}
      >
        {task.badge}
      </span>
      <div className="min-w-60 flex-1">
        <p className="text-body-large font-medium text-on-surface">{task.title}</p>
        <p className="text-body-medium text-on-surface-variant">{task.detail}</p>
      </div>
      {eylem && (
        <Link
          to={eylem.to}
          // Aynı adlı düğmeler ekran okuyucuda işiyle ayrılır.
          aria-label={`${eylem.label}: ${task.title}`}
          className={`inline-flex min-h-[var(--ks-control-height)] items-center rounded-shape-md border border-outline-variant bg-surface-container-lowest px-4 text-label-large font-semibold text-primary hover:border-primary/40 ${ODAK}`}
        >
          {eylem.label}
        </Link>
      )}
    </li>
  );
}

function Bekleyenler({ tasks }: { tasks: DashboardTask[] }) {
  return (
    <section aria-labelledby="bekleyenler-baslik" className="ks-panel">
      <h2
        id="bekleyenler-baslik"
        className="border-b border-outline-variant/70 px-4 py-3 text-title-medium font-semibold text-on-surface"
      >
        Sizi bekleyenler
        {tasks.length > 0 && (
          <span className="ml-2 text-body-medium font-normal text-on-surface-variant">
            {formatNumber(tasks.length)} iş
          </span>
        )}
      </h2>
      {tasks.length === 0 ? (
        <p className="flex items-center gap-3 px-4 py-8 text-body-large text-on-surface-variant">
          <Icon name="task_alt" aria-hidden="true" />
          Şu an bekleyen iş yok.
        </p>
      ) : (
        <ul className="divide-y divide-outline-variant/70">
          {tasks.map((task, i) => (
            <IsSatiri key={`${task.kind}-${task.target_id ?? "genel"}-${i}`} task={task} />
          ))}
        </ul>
      )}
    </section>
  );
}

function kalanGun(gun: number): string {
  if (gun === 0) return "bugün";
  if (gun === 1) return "yarın";
  return `${gun} gün sonra`;
}

function SinavSatiri({ item }: { item: UpcomingItem }) {
  return (
    <li>
      <Link
        to={upcomingLink(item)}
        className={`group relative block overflow-hidden rounded-shape-sm px-2 py-2 ${ODAK}`}
      >
        <span aria-hidden="true" className="state-layer" />
        <span className="relative flex items-baseline justify-between gap-3">
          <span className="text-body-medium font-medium text-on-surface">
            {item.time_label && <span className="mr-2 tabular-nums">{item.time_label}</span>}
            {item.title}
          </span>
          <span className="shrink-0 text-label-small text-on-surface-variant">
            {item.status_label}
          </span>
        </span>
        <span className="relative block text-body-small text-on-surface-variant">
          {item.is_makeup && "Mazeret sınavı: "}
          {item.courses.length > 0 ? item.courses.join(", ") : "Ders eklenmedi"}
        </span>
      </Link>
    </li>
  );
}

function Yaklasanlar({ days, moreDays }: { days: UpcomingDay[]; moreDays: number }) {
  return (
    <section aria-labelledby="yaklasan-baslik" className="ks-panel p-4">
      <h2 id="yaklasan-baslik" className="text-title-medium font-semibold text-on-surface">
        Yaklaşan sınavlar
      </h2>
      {days.length === 0 ? (
        <p className="mt-2 text-body-medium text-on-surface-variant">
          Tarihi belli, bugünden sonra sınav yok.
        </p>
      ) : (
        <div className="mt-3 space-y-4">
          {days.map((gun) => (
            <div key={gun.date}>
              <h3 className="flex items-baseline justify-between gap-3 border-b border-outline-variant/70 px-2 pb-1 text-label-large font-semibold text-on-surface">
                <span>
                  {formatDate(gun.date)} {gun.weekday_label}
                </span>
                <span className="font-normal text-on-surface-variant">
                  {kalanGun(gun.days_left)}
                </span>
              </h3>
              <ul className="mt-1">
                {gun.items.map((item) => (
                  <SinavSatiri
                    key={`${item.kind}-${item.target_id}-${item.time_label}-${item.title}`}
                    item={item}
                  />
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
      {moreDays > 0 && (
        <p className="mt-3 px-2 text-body-small text-on-surface-variant">
          Sonrasında {formatNumber(moreDays)} sınav günü daha var.
        </p>
      )}
    </section>
  );
}

function OkulVerisi({ counts }: { counts: Dashboard["counts"] }) {
  const satirlar = [
    { ad: "Öğrenci", sayi: counts.students, to: "/kisiler" },
    { ad: "Öğretmen", sayi: counts.personnel, to: "/kisiler?tab=personel" },
    { ad: "Şube", sayi: counts.sections, to: "/ayarlar?tab=subeler" },
    { ad: "Sınav salonu", sayi: counts.rooms, to: "/salonlar" },
  ];
  return (
    <section aria-labelledby="okul-verisi-baslik" className="ks-panel p-4">
      <h2 id="okul-verisi-baslik" className="text-title-medium font-semibold text-on-surface">
        Okul verisi
      </h2>
      <ul className="mt-2 grid grid-cols-2 gap-x-4">
        {satirlar.map(({ ad, sayi, to }) => (
          <li key={ad}>
            <Link
              to={to}
              className={`group relative flex items-baseline justify-between overflow-hidden rounded-shape-sm px-2 py-2 text-body-medium text-on-surface-variant ${ODAK}`}
            >
              <span aria-hidden="true" className="state-layer" />
              <span>{ad}</span>
              <span className="font-semibold tabular-nums text-on-surface">
                {formatNumber(sayi)}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function PanelPage() {
  const sorgu = useQuery({
    queryKey: DASHBOARD_KEY,
    queryFn: () => dashboardApi.get(),
    // Bir iş bitirilip dönülünce liste eski hâliyle kalmasın.
    staleTime: 0,
  });
  const veri = sorgu.data;
  return (
    <div className="mx-auto max-w-7xl space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="ks-page-title">Genel Bakış</h1>
          {veri?.semester_label && <p className="ks-page-description">{veri.semester_label}</p>}
        </div>
        <Link
          to="/oturumlar?yeni=1"
          className={`inline-flex min-h-[var(--ks-control-height)] items-center gap-2 rounded-shape-md bg-primary px-4 text-label-large font-semibold text-on-primary shadow-elevation-1 hover:shadow-elevation-2 ${ODAK}`}
        >
          <Icon name="add" size="sm" aria-hidden="true" />
          Yeni oturum
        </Link>
      </header>
      {veri ? (
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(20rem,1fr)]">
          <Bekleyenler tasks={veri.tasks} />
          <div className="space-y-4">
            <Yaklasanlar days={veri.upcoming} moreDays={veri.upcoming_more_days} />
            <OkulVerisi counts={veri.counts} />
          </div>
        </div>
      ) : sorgu.isError ? (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 rounded-shape-sm bg-error-container px-4 py-3 text-body-medium text-on-error-container"
        >
          <Icon name="error" size="lg" />
          <span className="min-w-60 flex-1">
            Bekleyen işler ve yaklaşan sınavlar okunamadı. Menüdeki sayfalar kullanılabilir.
          </span>
          <Button variant="outlined" onClick={() => void sorgu.refetch()}>
            Yeniden dene
          </Button>
        </div>
      ) : (
        <SkeletonList rows={5} />
      )}
    </div>
  );
}
