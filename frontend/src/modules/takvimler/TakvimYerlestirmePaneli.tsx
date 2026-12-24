// Sınav Takvimi — Yerleştirme paneli (F6) — OYS'den UYARLA. Çizelge: satır =
// (gün, ders saati), sütun = sınıf düzeyi. Boş hücre → o düzeyin havuz girdileri
// dialog'da (tıkla-yerleştir, DnD yok); dolu hücre çipi + kaldır. Onaylı
// takvimde satırda "Oturum üret". Uyarı üç-kanalı: grid.errors bandı /
// grid.warnings bandı / placeEntry uyarıları KALICI uyarı bandı — kural hesabı
// backend'dedir, FE yalnız sunar. (18.09.2026: yerleştirme uyarıları eskiden
// kırmızı snackbar kuyruğunda akıp kayboluyordu; artık "Kapat" denene dek
// ekranda birikir. Sert ret — 400 — snackbar'da kalır.)
// Rozetler (Uygulama / Kendi dersliğinde / üst makam) ders adı span'ının
// DIŞINDADIR (ders adının tam metin eşleşmesi bozulmasın). Kullanıcı metninde
// "ızgara" denmez: "yerleştirme çizelgesi" (docs/sozluk.md). M3 token'ları.

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { ApiError } from "../../lib/api";
import { formatDate } from "../../lib/format";
import Button from "../../ui/Button";
import Dialog from "../../ui/Dialog";
import Icon from "../../ui/Icon";
import { SkeletonList } from "../../ui/Skeleton";
import { useSnackbar } from "../../ui/SnackbarProvider";
import UyariBandi from "../../ui/UyariBandi";
import type {
  AutoPlaceMode,
  AutoPlaceResult,
  CalendarGrid,
  CalendarGridCell,
  ExamCalendarStatusCode,
} from "./api";
import { EXAM_AUTHORITY_SHORT_TR, EXAM_AUTHORITY_TR, examCalendarApi } from "./api";

interface SlotTarget {
  date: string;
  periodNo: number;
  level: number;
}

const AUTO_MODE_ACIKLAMA: Record<AutoPlaceMode, string> = {
  FILL: "Havuzda bekleyen sınavlar boş ders saatlerine yerleştirilir; çizelgedekilere dokunulmaz.",
  REDISTRIBUTE:
    "Sabitlenmemiş sınavlar havuza alınıp baştan dağıtılır; kilitli olanlar yerinde kalır.",
};

const ROZET_SINIFI = "rounded-full px-1.5 text-label-small";

/**
 * Sınavın türü ve düzeni — eskiden ders adına yapışık " [U]" / " (KD)"
 * kısaltmalarıydı (açıklanmamış kısaltma — docs/sozluk.md §2). Yazılı + kelebek
 * olağan durumdur ve rozetsizdir.
 */
function SinavRozetleri({ cell }: { cell: Pick<CalendarGridCell, "exam_kind" | "is_butterfly"> }) {
  return (
    <>
      {cell.exam_kind === "PRACTICE" ? (
        <span className={`${ROZET_SINIFI} bg-surface-container-highest text-on-surface`}>
          Uygulama
        </span>
      ) : null}
      {!cell.is_butterfly ? (
        <span className={`${ROZET_SINIFI} bg-surface-container-highest text-on-surface`}>
          Kendi dersliğinde
        </span>
      ) : null}
    </>
  );
}

export default function TakvimYerlestirmePaneli({
  calendarId,
  status,
  onChanged,
}: {
  calendarId: number;
  status: ExamCalendarStatusCode;
  onChanged: () => void;
}) {
  const snackbar = useSnackbar();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [pickSlot, setPickSlot] = useState<SlotTarget | null>(null);
  const [autoOpen, setAutoOpen] = useState(false);
  // Bakanlık yazısı (10.09.2026) md. 7: sınavlar haftaların son gününden
  // başlanarak planlanır — varsayılan açık, idareci kapatabilir (kısıt değil).
  const [fromLastDay, setFromLastDay] = useState(true);
  const [autoResult, setAutoResult] = useState<AutoPlaceResult | null>(null);
  // Elle yerleştirmenin uyarıları: işlemi ENGELLEMEZ ama okunmalıdır — kalıcı
  // bantta birikir (aynı cümle iki kez yazılmaz), "Kapat" ile boşalır.
  const [placeWarnings, setPlaceWarnings] = useState<string[]>([]);
  // Sınavı olmayan ders saatleri: null = henüz seçilmedi (aşağıdaki varsayılan).
  const [bosSaatler, setBosSaatler] = useState<boolean | null>(null);
  const editable = status === "DRAFT";
  const approved = status === "APPROVED";

  const gridQuery = useQuery({
    queryKey: ["exam-calendar-grid", calendarId],
    queryFn: () => examCalendarApi.grid(calendarId),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["exam-calendar-grid", calendarId] });
    void queryClient.invalidateQueries({ queryKey: ["exam-calendar-entries", calendarId] });
    onChanged();
  };

  const placeMutation = useMutation({
    mutationFn: (p: { entryId: number; date: string; periodNo: number }) =>
      examCalendarApi.placeEntry(p.entryId, { date: p.date, period_no: p.periodNo }),
    onSuccess: (data) => {
      // Uyarıyla yerleşir — sert reddi backend 400 ile döndürür (onError).
      // Uyarı HATA değildir: kırmızı snackbar kuyruğuna değil kalıcı banda gider
      // (emsal: otomatik yerleştirme raporu diyaloğu).
      if (data.warnings.length > 0) {
        setPlaceWarnings((prev) => [...new Set([...prev, ...data.warnings])]);
      }
      setPickSlot(null);
      invalidate();
    },
    onError: (e) => snackbar.error(e instanceof ApiError ? e.message : "Yerleştirilemedi."),
  });

  const unplaceMutation = useMutation({
    mutationFn: (entryId: number) => examCalendarApi.unplaceEntry(entryId),
    onSuccess: () => {
      // Kaldırılan sınav yeni yer bekler: boş saatler görünmezse satırı da
      // kaybolur ve idareci onu koyacak yer bulamaz.
      setBosSaatler(true);
      invalidate();
    },
    onError: (e) => snackbar.error(e instanceof ApiError ? e.message : "Kaldırılamadı."),
  });

  const pinMutation = useMutation({
    mutationFn: (p: { entryId: number; isPinned: boolean }) =>
      examCalendarApi.pinEntry(p.entryId, p.isPinned),
    onSuccess: invalidate,
    onError: (e) => snackbar.error(e instanceof ApiError ? e.message : "Sabitleme değişmedi."),
  });

  const autoPlaceMutation = useMutation({
    mutationFn: (mode: AutoPlaceMode) => examCalendarApi.autoPlace(calendarId, mode, fromLastDay),
    onSuccess: (data) => {
      // Rapor DİYALOGDA kalır: atlanan girdi gerekçesiyle görülmeden kapanmasın
      // (snackbar tek satırlık ve kaybolur — sessiz düşme kanalı olurdu).
      setAutoOpen(false);
      setAutoResult(data);
      invalidate();
    },
    onError: (e) =>
      snackbar.error(e instanceof ApiError ? e.message : "Otomatik yerleştirilemedi."),
  });

  const createSessionMutation = useMutation({
    mutationFn: (p: { date: string; periodNo: number }) =>
      examCalendarApi.createSession(calendarId, { date: p.date, period_no: p.periodNo }),
    onSuccess: (data) => {
      // İkili eğitimde slot iki oturum üretir (sabah + öğleden sonra).
      const adlar = (data.sessions ?? [{ name: data.name }]).map((o) => o.name);
      snackbar.success(
        adlar.length > 1
          ? `${adlar.length} oturum üretildi: ${adlar.join(" · ")}`
          : `Oturum üretildi: ${adlar[0]}`,
      );
      invalidate();
    },
    onError: (e) => snackbar.error(e instanceof ApiError ? e.message : "Oturum üretilemedi."),
  });

  const grid = gridQuery.data;
  // Varsayılan ilk yüklemede BİR KEZ belirlenir: yerleştirilecek sınav varken ya da
  // çizelge boşken bütün saatler, iş bittiyse yalnız sınavı olanlar. Sonradan
  // kendiliğinden değişmez — son sınav yerleşince tablo idarecinin elinde daralmasın.
  if (grid && bosSaatler === null) {
    setBosSaatler(grid.unplaced.length > 0 || !Object.values(grid.cells).some((c) => c.length > 0));
  }
  const allRows = useMemo(() => buildRows(grid), [grid]);
  const rows = useMemo(
    () => (grid && bosSaatler === false ? onlyFilledRows(grid, allRows) : allRows),
    [grid, allRows, bosSaatler],
  );

  if (gridQuery.isPending) return <SkeletonList rows={6} />;
  if (!grid) {
    return (
      <p role="alert" className="text-body-medium text-error">
        Yerleştirme çizelgesi yüklenemedi.
        {gridQuery.error instanceof ApiError ? ` ${gridQuery.error.message}` : ""}
      </p>
    );
  }
  // KS'de ders saati listesi boşsa varsayılan devreye girer (B6) — bu dal
  // yalnız yapılandırma bozulursa görünür.
  if (grid.periods.length === 0) {
    return (
      <p role="alert" className="text-body-medium text-on-surface-variant">
        Ders saati listesi boş — yerleştirme çizelgesi oluşturulamıyor. Ayarlar → Okul
        Bilgileri’ndeki günlük ders saati sayısını kontrol edin.
      </p>
    );
  }

  const unplacedByLevel = (level: number) => grid.unplaced.filter((c) => c.level === level);

  const havuzdaBekleyen = grid.unplaced.length;

  return (
    <div>
      {editable ? (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Button
            variant="tonal"
            icon="auto_fix_high"
            disabled={autoPlaceMutation.isPending}
            onClick={() => setAutoOpen(true)}
          >
            Otomatik yerleştir
          </Button>
          <span className="text-body-small text-on-surface-variant">
            {havuzdaBekleyen > 0
              ? `Havuzda ${havuzdaBekleyen} sınav bekliyor.`
              : "Havuzda bekleyen sınav yok."}
          </span>
        </div>
      ) : null}
      {grid.errors.length > 0 ? (
        <div
          role="alert"
          className="mb-3 rounded-shape-sm bg-error-container p-3 text-body-small text-on-error-container"
        >
          {grid.errors.map((e, i) => (
            <div key={i} className="flex items-start gap-2">
              <Icon name="error" size="sm" className="mt-0.5 shrink-0" />
              <span>{e}</span>
            </div>
          ))}
        </div>
      ) : null}
      {grid.warnings.length > 0 ? (
        <div className="mb-3 rounded-shape-sm bg-secondary-container p-3 text-body-small text-on-secondary-container">
          {grid.warnings.map((w, i) => (
            <div key={i}>{w}</div>
          ))}
        </div>
      ) : null}
      <UyariBandi
        className="mb-3"
        title="Yerleştirme uyarıları"
        messages={placeWarnings}
        onClose={() => setPlaceWarnings([])}
      />

      <label className="mb-2 flex w-fit cursor-pointer items-center gap-2 text-body-medium text-on-surface">
        <input
          type="checkbox"
          className="h-4 w-4 accent-primary"
          checked={bosSaatler !== false}
          onChange={(e) => setBosSaatler(e.target.checked)}
        />
        Boş ders saatlerini göster
        {bosSaatler === false && allRows.length > rows.length ? (
          <span className="text-body-small text-on-surface-variant">
            ({allRows.length - rows.length} boş ders saati gizli)
          </span>
        ) : null}
      </label>

      <div className="overflow-x-auto rounded-shape-lg border border-outline-variant bg-surface-container-lowest">
        <table className="w-full border-collapse text-body-small">
          <caption className="sr-only">Sınav takvimi yerleştirme çizelgesi</caption>
          <thead>
            <tr className="border-b border-outline-variant">
              <th className="sticky left-0 z-10 bg-surface-container-lowest px-3 py-2 text-left text-label-medium text-on-surface-variant">
                Tarih / Ders Saati
              </th>
              {grid.levels.map((l) => (
                <th
                  key={l.value}
                  className="px-2 py-2 text-center text-label-small text-on-surface-variant"
                >
                  {l.display_label} ({l.student_count})
                </th>
              ))}
              {approved ? <th className="px-2 py-2" /> : null}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={`${row.date}|${row.periodNo}`}
                className={`border-b border-outline-variant${
                  row.isExamPeriod ? "" : " bg-surface-container-low"
                }`}
              >
                <th
                  scope="row"
                  className="sticky left-0 z-10 bg-surface-container-lowest px-3 py-2 text-left font-normal"
                >
                  {row.firstOfDay ? (
                    <span className="block text-body-medium text-on-surface">{row.dayLabel}</span>
                  ) : null}
                  <span className="block text-body-small text-on-surface-variant">
                    {row.periodName}
                    {row.isExamPeriod ? "" : " · sınav saati değil"}
                  </span>
                </th>
                {grid.levels.map((l) => {
                  const key = `${row.date}|${row.periodNo}|${l.value}`;
                  const cells = grid.cells[key] ?? [];
                  return (
                    <td key={l.value} className="px-1 py-1 text-center align-top">
                      {cells.map((c) => (
                        <div
                          key={c.entry_id}
                          className={`mb-1 inline-flex items-center gap-1 rounded-shape-sm px-2 py-1 text-label-small text-on-surface ${
                            c.authority === "SCHOOL" ? "bg-subject-1" : "bg-subject-2"
                          }`}
                        >
                          <span>{c.course_name}</span>
                          <SinavRozetleri cell={c} />
                          {c.authority !== "SCHOOL" ? (
                            <span
                              title={`${EXAM_AUTHORITY_TR[c.authority]} sınavı`}
                              className="rounded-full bg-tertiary-container px-1.5 text-label-small text-on-tertiary-container"
                            >
                              {EXAM_AUTHORITY_SHORT_TR[c.authority]}
                            </span>
                          ) : null}
                          {editable ? (
                            <button
                              type="button"
                              aria-label={
                                c.is_pinned
                                  ? `${c.course_name} sabitlemesini kaldır`
                                  : `${c.course_name} sınavını sabitle`
                              }
                              aria-pressed={c.is_pinned}
                              title={
                                c.is_pinned
                                  ? "Sabitlenmiş — otomatik yerleştirme bu sınavı oynatmaz"
                                  : "Sabitle"
                              }
                              className="-my-2 flex min-h-8 min-w-8 shrink-0 items-center justify-center rounded-shape-sm hover:bg-on-surface/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                              onClick={() =>
                                pinMutation.mutate({
                                  entryId: c.entry_id,
                                  isPinned: !c.is_pinned,
                                })
                              }
                            >
                              <Icon name={c.is_pinned ? "lock" : "lock_open"} size="sm" />
                            </button>
                          ) : null}
                          {editable ? (
                            <button
                              type="button"
                              aria-label={`${c.course_name} yerleşimini kaldır`}
                              className="-my-2 -mr-1 flex min-h-8 min-w-8 shrink-0 items-center justify-center rounded-shape-sm hover:bg-on-surface/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                              onClick={() => unplaceMutation.mutate(c.entry_id)}
                            >
                              <Icon name="close" size="sm" />
                            </button>
                          ) : null}
                          {c.session_id ? (
                            <button
                              type="button"
                              aria-label="Üretilen oturuma git"
                              className="-my-2 -mr-1 flex min-h-8 min-w-8 shrink-0 items-center justify-center rounded-shape-sm hover:bg-on-surface/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                              onClick={() => navigate(`/oturumlar/${c.session_id}`)}
                            >
                              <Icon name="open_in_new" size="sm" />
                            </button>
                          ) : null}
                        </div>
                      ))}
                      {editable ? (
                        <button
                          type="button"
                          aria-label={`${row.dayLabel} ${row.periodName} ${l.display_label} sınav yerleştir`}
                          className="inline-flex min-h-8 min-w-8 items-center justify-center rounded-shape-sm text-outline outline-offset-2 hover:bg-on-surface/5 focus-visible:bg-on-surface/8 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                          onClick={() =>
                            setPickSlot({ date: row.date, periodNo: row.periodNo, level: l.value })
                          }
                        >
                          <Icon name="add" size="sm" />
                        </button>
                      ) : null}
                    </td>
                  );
                })}
                {approved ? (
                  <td className="px-2 py-1 text-center">
                    {rowHasButterfly(grid, row) ? (
                      <Button
                        variant="tonal"
                        icon="auto_awesome"
                        disabled={createSessionMutation.isPending}
                        onClick={() =>
                          createSessionMutation.mutate({ date: row.date, periodNo: row.periodNo })
                        }
                      >
                        Oturum üret
                      </Button>
                    ) : null}
                  </td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="mt-2 text-body-small text-on-surface-variant">
        BAK / İL / İLÇE rozetli sınavlar Bakanlık ya da İl/İlçe Millî Eğitim Müdürlüğünce yapılır;
        tarih ve saatleri ilgili makamın kılavuzuna göredir ve o günlerde okul geneli ayrıca sınav
        yapılmaz. “Uygulama” rozeti uygulamalı sınavı, “Kendi dersliğinde” rozeti kelebek dağıtıma
        girmeyen (öğrencilerin kendi dersliğinde yapılan) sınavı gösterir.
      </p>

      {pickSlot ? (
        <Dialog
          open
          onClose={() => setPickSlot(null)}
          title="Sınav yerleştir"
          actions={
            <Button variant="text" onClick={() => setPickSlot(null)}>
              Kapat
            </Button>
          }
        >
          <div className="flex flex-col gap-2">
            {unplacedByLevel(pickSlot.level).length === 0 ? (
              <p className="text-body-small text-on-surface-variant">
                Bu sınıf düzeyinde havuzda yerleştirilecek ders yok.
              </p>
            ) : (
              unplacedByLevel(pickSlot.level).map((c) => (
                <button
                  key={c.entry_id}
                  type="button"
                  className="flex min-h-9 items-center justify-between rounded-shape-sm border border-outline-variant px-3 text-left text-body-medium text-on-surface hover:bg-on-surface/5"
                  onClick={() =>
                    placeMutation.mutate({
                      entryId: c.entry_id,
                      date: pickSlot.date,
                      periodNo: pickSlot.periodNo,
                    })
                  }
                >
                  <span className="flex flex-wrap items-center gap-1.5">
                    <span>{c.course_name}</span>
                    <SinavRozetleri cell={c} />
                    {c.authority !== "SCHOOL" ? (
                      <span className="text-body-small text-on-surface-variant">
                        {EXAM_AUTHORITY_TR[c.authority]} sınavı
                      </span>
                    ) : null}
                  </span>
                  <Icon name="add_circle" />
                </button>
              ))
            )}
          </div>
        </Dialog>
      ) : null}

      {autoOpen ? (
        <Dialog
          open
          onClose={() => setAutoOpen(false)}
          title="Otomatik yerleştir"
          actions={
            <Button variant="text" onClick={() => setAutoOpen(false)}>
              Vazgeç
            </Button>
          }
        >
          <div className="flex flex-col gap-3">
            <p className="text-body-small text-on-surface-variant">
              Program, havuzdaki sınavları hafta içi günlere ve okulun sınav saatlerine dağıtır:
              aynı öğrenciye günde ikiden fazla sınav düşürmez (MEB Ölçme ve Değerlendirme
              Yönetmeliği md. 5), katılımcıları kesişen iki sınavı aynı saate koymaz, üst makam
              sınavı olan güne okul sınavı yazmaz (MEB Yazılı ve Uygulamalı Sınavlar Yönergesi md.
              5). Bakanlık/İl/İlçe sınavları elle yerleştirilir.
            </p>
            <label className="flex items-start gap-2 text-body-medium text-on-surface">
              <input
                type="checkbox"
                className="mt-0.5 h-5 w-5 accent-primary"
                checked={fromLastDay}
                onChange={(e) => setFromLastDay(e.target.checked)}
              />
              <span>
                Son günden başlayarak yerleştir
                <span className="block text-body-small text-on-surface-variant">
                  Bakanlığın 10.09.2026 tarihli yazısı: okul geneli sınav tarihleri sınav
                  haftalarının son gününden başlanarak planlanır. Kapatırsanız sınavlar günlere
                  dengeli yayılır.
                </span>
              </span>
            </label>
            {(["FILL", "REDISTRIBUTE"] as AutoPlaceMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                disabled={autoPlaceMutation.isPending}
                className="rounded-shape-sm border border-outline-variant p-3 text-left hover:bg-on-surface/5 disabled:opacity-60"
                onClick={() => autoPlaceMutation.mutate(mode)}
              >
                <span className="block text-body-medium text-on-surface">
                  {mode === "FILL" ? "Boşları doldur" : "Sabitler hariç yeniden dağıt"}
                </span>
                <span className="block text-body-small text-on-surface-variant">
                  {AUTO_MODE_ACIKLAMA[mode]}
                </span>
              </button>
            ))}
          </div>
        </Dialog>
      ) : null}

      {autoResult ? (
        <Dialog
          open
          onClose={() => setAutoResult(null)}
          title="Otomatik yerleştirme sonucu"
          actions={
            <Button variant="text" onClick={() => setAutoResult(null)}>
              Kapat
            </Button>
          }
        >
          <div className="flex flex-col gap-3 text-body-small">
            <p className="text-on-surface">
              {autoResult.placed.length} sınav yerleştirildi
              {autoResult.cleared > 0 ? `, ${autoResult.cleared} sınav yeniden dağıtıldı` : ""}.
            </p>
            {autoResult.skipped.length > 0 ? (
              <div className="rounded-shape-sm bg-error-container p-3 text-on-error-container">
                <p className="mb-1 text-label-medium">
                  Yerleştirilemeyen {autoResult.skipped.length} sınav:
                </p>
                <ul className="list-disc pl-4">
                  {autoResult.skipped.map((s) => (
                    <li key={s.entry_id}>
                      {s.course_name} — {s.reason}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {autoResult.warnings.length > 0 ? (
              <div className="rounded-shape-sm bg-secondary-container p-3 text-on-secondary-container">
                <p className="mb-1 text-label-medium">Uyarılar:</p>
                <ul className="list-disc pl-4">
                  {autoResult.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </Dialog>
      ) : null}
    </div>
  );
}

interface GridRow {
  date: string;
  periodNo: number;
  periodName: string;
  dayLabel: string;
  firstOfDay: boolean;
  /** Ayarlarda sınava açık saat mi — kapalı satır soluk çizilir (yasak değil). */
  isExamPeriod: boolean;
}

function buildRows(grid: CalendarGrid | undefined): GridRow[] {
  if (!grid) return [];
  const rows: GridRow[] = [];
  for (const day of grid.days) {
    // Hafta sonu günleri tamamen atlanmaz — backend hafta sonuna UYARIYLA
    // yerleştirmeye izin verir; yerleştirilmiş girdisi olan hafta sonu günü
    // ızgarada görünür (boş hafta sonları gizli — kompakt ızgara).
    if (day.is_weekend && !dayHasCells(grid, day.date)) continue;
    grid.periods.forEach((p, idx) => {
      rows.push({
        date: day.date,
        periodNo: p.no,
        periodName: p.name,
        dayLabel: day.is_weekend ? `${formatDate(day.date)} (Hafta sonu)` : formatDate(day.date),
        firstOfDay: idx === 0,
        isExamPeriod: p.is_exam_period,
      });
    });
  }
  return rows;
}

/** Yalnız sınavı olan satırlar; gün etiketi günün kalan ilk satırına taşınır. */
function onlyFilledRows(grid: CalendarGrid, rows: GridRow[]): GridRow[] {
  const dolu = rows.filter((row) =>
    grid.levels.some(
      (l) => (grid.cells[`${row.date}|${row.periodNo}|${l.value}`] ?? []).length > 0,
    ),
  );
  return dolu.map((row, i) => ({ ...row, firstOfDay: i === 0 || dolu[i - 1].date !== row.date }));
}

function dayHasCells(grid: CalendarGrid, date: string): boolean {
  return grid.periods.some((p) =>
    grid.levels.some((l) => (grid.cells[`${date}|${p.no}|${l.value}`] ?? []).length > 0),
  );
}

function rowHasButterfly(grid: CalendarGrid, row: GridRow): boolean {
  return grid.levels.some((l) => {
    const cells = grid.cells[`${row.date}|${row.periodNo}|${l.value}`] ?? [];
    return cells.some((c) => c.is_butterfly && !c.session_id);
  });
}
