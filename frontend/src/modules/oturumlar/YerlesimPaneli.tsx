// Yerleşim krokisi (F3) — OYS T11 panelinden UYARLANDI: salon sekmeli kroki,
// çakışma grupları RENK KODLU (kelebek deseni gözle doğrulanır), yer değiştirme
// yalnız DAĞITILDI durumunda; doğrulayıcı raporu anında döner, sert ihlal
// kırmızı snackbar.
//
// İKİ YOL, TEK AKIŞ (20.09.2026): sürükle-bırak (fare) ve tıkla-tıkla (klavye,
// dokunmatik, ekran okuyucu) aynı `uygula()` üzerinden gider. Hedef DOLUYSA
// takas (swap-seats), BOŞSA taşıma (move-seat) olur — koltuk numarasını hedef
// salonun planından backend türetir, ön yüz numaralandırma yapmaz. Sürükle-bırak
// klavyeyle çalışmadığı için tıkla-tıkla yolu KALDIRILMAZ (erişilebilirlik);
// kuralla sabitlenmiş satır sürüklenemez ama hedef olabilir — reddi gerekçesiyle
// backend söyler.
// Kroki grid KİMLİĞİNDEN çizilir (desk_row, desk_col, slot) — R1 ile birebir.
// Geometri salonlar modülünden (pasif salonlar DAHİL — arşiv görünümü: salon
// sonradan pasifleşse de eski oturumun krokisi çizilebilmeli). Gözetmen izleri
// KS'de bilinçle yoktur (F3 kapsamı).

import { useMemo, useState, type DragEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import Card from "../../ui/Card";
import Icon from "../../ui/Icon";
import { SkeletonList } from "../../ui/Skeleton";
import Tabs, { tabPanelProps } from "../../ui/Tabs";
import { useSnackbar } from "../../ui/SnackbarProvider";
import { examRoomApi } from "../salonlar/api";
import { PROXIMITY_PAIR_NOTE } from "../okul/api";
import { FURNITURE_LABELS, seatPositionLabel } from "../salonlar/planEdit";
import type {
  ExamSession,
  RoomExamMixRow,
  RoomOccupancyRow,
  SeatAssignmentRow,
  ValidationReport,
} from "./api";
import { examSessionApi, usesDistributionNumber, violationApprovalNote } from "./api";
import SalonOnerisi from "./SalonOnerisi";

/** Çakışma grubu → tonal renk sınıfı (M3 token döngüsü — ham renk yok).
 *
 * 6 ayrık ton ayırt edici renk kümesinden gelir (nötr palette secondary/surface
 * rolleri gridir, grupları ayırmaz); error-container BİLİNÇLE dışarıda — kırmızı dolgu panelde
 * "ihlal" okunur. 6'dan fazla grupta döngü başa döner ve ikinci turdaki
 * gruplara iç halka (ring) ayracı eklenir (nadir durum).
 */
const GROUP_TONES = [
  "bg-subject-2 text-on-surface",
  "bg-subject-1 text-on-surface",
  "bg-subject-6 text-on-surface",
  "bg-subject-10 text-on-surface",
  "bg-subject-4 text-on-surface",
  "bg-surface-container-lowest text-on-surface border border-outline",
] as const;

/**
 * Kural denetiminin özeti. Kullanıcıya TEK soru cevaplanır: "onaylayabilir
 * miyim?" — motorun iç ölçütleri (komşu çift sayısı, yakınlık puanı, en kısa
 * mesafe) varsayılan KAPALI "Ayrıntı" bölümündedir (docs/sozluk.md §1: "sert
 * kısıt", "İHLAL = 0", "halka", "yakınlık skoru" yüzeye çıkmaz).
 */
function ReportSummary({
  report,
  groupLabels,
  approvable,
  closestFirst,
}: {
  report: ValidationReport;
  groupLabels: Record<string, string>;
  /** Oturum onay bekliyor mu (DAĞITILDI) — cümlenin sonu buna göre kurulur. */
  approvable: boolean;
  /** Plan "En yakın komşular öncelikli" dağıtıldı mı — dağıtım kaydından okunur. */
  closestFirst: boolean;
}) {
  const count = report.hard_violations.length;
  const distances = Object.entries(report.min_same_group_distance);
  return (
    <div
      className={`rounded-shape-md border p-3 text-body-medium ${
        report.is_valid ? "border-outline-variant text-on-surface" : "border-error text-error"
      }`}
      role={report.is_valid ? undefined : "alert"}
    >
      <p className="flex items-center gap-2 font-medium">
        <Icon name={report.is_valid ? "check_circle" : "error"} size="lg" />
        {report.is_valid
          ? `Kural ihlali yok${approvable ? " — oturum onaylanabilir" : ""}.`
          : `${count} kural ihlali var${approvable ? ` — ${violationApprovalNote(report)}` : ""}.`}
      </p>
      {!report.is_valid && (
        <ul className="mt-1 list-disc pl-5 text-body-small">
          {report.hard_violations.slice(0, 5).map((v) => (
            <li key={v}>{v}</li>
          ))}
          {count > 5 && (
            <li>… ve {count - 5} ihlal daha (tam liste Dağıtım Doğrulama Raporu'nda).</li>
          )}
        </ul>
      )}
      <details className="mt-2 text-body-small text-on-surface-variant">
        <summary className="cursor-pointer rounded-shape-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
          Ayrıntı
        </summary>
        <ul className="mt-1 flex flex-col gap-0.5 pl-4">
          <li>
            Komşu sıralara düşen aynı sınav çifti (yan, ön, arka, çapraz):{" "}
            {report.first_ring_same_group_pairs}
          </li>
          {closestFirst && <li>{`Bu seçimde sayı artabilir. ${PROXIMITY_PAIR_NOTE}`}</li>}
          <li>Yakınlık puanı (düşük iyidir): {formatNumber(report.proximity_score)}</li>
          <li>
            Aynı şubeden, farklı sınava giren komşu çift:{" "}
            {report.cross_group_same_section_first_ring_pairs}
          </li>
          {distances.length > 0 && (
            <li>
              Aynı sınava giren en yakın iki öğrenci arasındaki mesafe (sıra aralığı):
              <ul className="list-disc pl-5">
                {distances.map(([group, distance]) => (
                  <li key={group}>
                    {groupLabels[group] ?? `Grup ${group}`}: {formatNumber(distance)}
                  </li>
                ))}
              </ul>
            </li>
          )}
        </ul>
      </details>
    </div>
  );
}

/**
 * Salon başına sınav çeşidi: hesap backend'dedir, burada yalnız gösterilir. Evraka basılmaz.
 * Sayı oturma düzenini anlatır; sonuç vaat eden cümle yazılmaz (ölçülen geometridir).
 */
function SalonSinavCesidi({
  occupancy,
  mix,
}: {
  occupancy: RoomOccupancyRow[];
  mix: RoomExamMixRow[];
}) {
  const adlar = new Map(occupancy.map((o) => [o.room_id, o.room_name]));
  return (
    <details className="text-body-small text-on-surface-variant">
      <summary className="cursor-pointer text-label-medium text-on-surface">
        Salonlarda sınav çeşidi
      </summary>
      <ul className="mt-1 flex flex-col gap-0.5 pl-4">
        {mix.map((m) => (
          <li key={m.room_id}>
            {adlar.get(m.room_id) ?? "Salon"}: {m.exam_count} sınav
            {m.front_same_percent !== null &&
              `, önünde aynı sınav olan öğrenci %${formatNumber(m.front_same_percent)}`}
          </li>
        ))}
      </ul>
      <p className="mt-1 pl-4">
        Oran, önündeki sırada aynı sınava giren biri olan öğrencilerin payıdır; salonun ilk dolu
        sırası sayılmaz. Önündeki sıra, aynı sütunda plandaki bir önceki sıradır: plana konmamış boş
        satır atlanır. Yalnız oturma düzenini anlatır.
      </p>
    </details>
  );
}

/** Dolu ve boş koltuk AYNI enlidir: dar boş koltuk yanındaki öğrenciyi sütundan kaydırıyordu. */
const KOLTUK_ENI = "w-24";

/** Koltuk değişikliğinin bildirimi hep SON işlemi söyler (kuyrukta birikmez). */
const KOLTUK_BILDIRIMI = { topic: "koltuk" };

export default function YerlesimPaneli({ session }: { session: ExamSession }) {
  const snackbar = useSnackbar();
  const qc = useQueryClient();
  const seating = useQuery({
    queryKey: ["exam-seating", session.id],
    queryFn: () => examSessionApi.seating(session.id),
  });
  // Kroki geometrisi salon planından (pasif salonlar dahil — arşiv görünümü).
  const rooms = useQuery({ queryKey: ["exam-rooms-all"], queryFn: () => examRoomApi.list(true) });
  const [activeRoom, setActiveRoom] = useState<string>("");
  const [picked, setPicked] = useState<SeatAssignmentRow | null>(null);
  /** Sürüklenen satırın kimliği (yalnız fare yolu) ve üstünde durulan koltuk. */
  const [dragId, setDragId] = useState<number | null>(null);
  const [dropKey, setDropKey] = useState<string | null>(null);

  const swappable = session.status === "DISTRIBUTED";

  /** İki mutasyonun ORTAK sonucu: seçimi bırak, yerleşimi tazele, raporu söyle. */
  const onDone = (islem: string) => (result: { report: ValidationReport }) => {
    setPicked(null);
    void qc.invalidateQueries({ queryKey: ["exam-seating", session.id] });
    if (result.report.is_valid) {
      snackbar.success(`${islem}; kural ihlali yok.`, KOLTUK_BILDIRIMI);
    } else {
      snackbar.error(
        `${islem} ama ${result.report.hard_violations.length} kural ihlali oluştu; ${
          result.report.blocking_violations.length > 0
            ? "bu hâliyle oturum onaylanamaz"
            : violationApprovalNote(result.report)
        }.`,
        KOLTUK_BILDIRIMI,
      );
    }
  };
  const onFail = (fallback: string) => (e: unknown) => {
    setPicked(null);
    snackbar.error(e instanceof ApiError ? e.message : fallback, KOLTUK_BILDIRIMI);
  };

  const swap = useMutation({
    mutationFn: (pair: { a: number; b: number }) =>
      examSessionApi.swapSeats(session.id, pair.a, pair.b),
    onSuccess: onDone("Takas yapıldı"),
    onError: onFail("Takas yapılamadı."),
  });

  const move = useMutation({
    mutationFn: (p: { assignment: number; room: number; row: number; col: number; slot: number }) =>
      examSessionApi.moveSeat(session.id, p.assignment, {
        room: p.room,
        desk_row: p.row,
        desk_col: p.col,
        slot: p.slot,
      }),
    onSuccess: onDone("Öğrenci taşındı"),
    onError: onFail("Öğrenci taşınamadı."),
  });

  const groupTone = useMemo(() => {
    const map = new Map<string, string>();
    for (const room of seating.data?.rooms ?? []) {
      for (const a of room.assignments) {
        if (!map.has(a.conflict_group)) {
          const tone = GROUP_TONES[map.size % GROUP_TONES.length];
          // İkinci ton döngüsü: ring ayracıyla görsel ayrım korunur (7+ grup).
          const cycled =
            map.size >= GROUP_TONES.length ? `${tone} ring-2 ring-inset ring-outline` : tone;
          map.set(a.conflict_group, cycled);
        }
      }
    }
    return map;
  }, [seating.data]);

  if (seating.isPending || rooms.isPending) {
    return <SkeletonList rows={3} />;
  }
  if (seating.isError) {
    return (
      <p role="alert" className="text-body-medium text-error">
        Yerleşim yüklenemedi:{" "}
        {seating.error instanceof ApiError ? seating.error.message : "beklenmeyen hata."}
      </p>
    );
  }
  const data = seating.data;
  if (!data || data.rooms.length === 0) {
    return <p className="text-body-medium text-on-surface-variant">Oturumda yerleşim yok.</p>;
  }

  // Liste oturumun salon sırasındadır; seçilip boş kalan salon da görünür. Doluluk
  // özetinde olmayan salon (salonu oturumdan düşmüş eski kayıt) sona eklenir.
  const ozetliler = new Set(data.occupancy.map((o) => o.room_id));
  const roomTabs = [
    ...data.occupancy.map((o) => ({
      key: String(o.room_id),
      label: o.room_name,
      hint: `${o.placed}/${o.capacity} (%${formatNumber(o.percent)})`,
    })),
    ...data.rooms
      .filter((r) => !ozetliler.has(r.room_id))
      .map((r) => ({ key: String(r.room_id), label: r.room_name, hint: undefined })),
  ];
  const currentKey = activeRoom || String(data.rooms[0].room_id);
  const currentRoom = data.rooms.find((r) => String(r.room_id) === currentKey) ?? {
    room_id: Number(currentKey),
    room_name: roomTabs.find((t) => t.key === currentKey)?.label ?? "",
    assignments: [],
  };
  const plan = rooms.data?.results.find((r) => r.id === currentRoom.room_id)?.layout_plan;

  const byKey = new Map(
    currentRoom.assignments.map((a) => [`${a.desk_row}:${a.desk_col}:${a.slot}`, a]),
  );

  /** Bırakma/tıklama hedefi: dolu koltuk (takas) ya da boş koltuk (taşıma). */
  type Hedef =
    | { dolu: true; assignment: SeatAssignmentRow }
    | { dolu: false; row: number; col: number; slot: number };

  /** Fare ve klavye yollarının ORTAK ucu — hedefin doluluğu işlemi seçer. */
  const uygula = (kaynakId: number, hedef: Hedef) => {
    if (hedef.dolu) {
      if (hedef.assignment.id === kaynakId) return;
      swap.mutate({ a: kaynakId, b: hedef.assignment.id });
      return;
    }
    move.mutate({
      assignment: kaynakId,
      room: currentRoom.room_id,
      row: hedef.row,
      col: hedef.col,
      slot: hedef.slot,
    });
  };

  const handleSeatClick = (assignment: SeatAssignmentRow) => {
    if (!swappable) return;
    if (picked === null) {
      setPicked(assignment);
      return;
    }
    if (picked.id === assignment.id) {
      setPicked(null);
      return;
    }
    uygula(picked.id, { dolu: true, assignment });
  };

  /** Boş koltuğa tıklama YALNIZ bir öğrenci seçiliyken anlamlıdır (klavye yolu). */
  const handleEmptyClick = (row: number, col: number, slot: number) => {
    if (!swappable || picked === null) return;
    uygula(picked.id, { dolu: false, row, col, slot });
  };

  /** Bırakma hedefi ortak davranışı — `key` yalnız görsel vurgu içindir. */
  const dropProps = (key: string, hedef: Hedef) => ({
    onDragOver: (e: DragEvent<HTMLElement>) => {
      if (dragId === null) return;
      if (hedef.dolu && hedef.assignment.id === dragId) return;
      e.preventDefault(); // preventDefault YOKSA tarayıcı bırakmaya izin vermez
      e.dataTransfer.dropEffect = "move";
      setDropKey(key);
    },
    onDragLeave: () => setDropKey((k) => (k === key ? null : k)),
    onDrop: (e: DragEvent<HTMLElement>) => {
      e.preventDefault();
      setDropKey(null);
      // Sürükleme aynı bileşen içindedir; dataTransfer yalnız yedek kanaldır.
      const kaynak = dragId ?? Number(e.dataTransfer.getData("text/plain"));
      setDragId(null);
      if (!Number.isFinite(kaynak) || kaynak <= 0) return;
      uygula(kaynak, hedef);
    },
  });

  // Dağıtım numarası yalnız kelebek düzeninde anlamlıdır; "Kendi dersliğinde"
  // düzeninde backend hep 0 yazar (karıştırma yok) — o satır gösterilmez.
  const usedSeed = usesDistributionNumber(session.layout_mode)
    ? data.distribution_params.seed
    : undefined;
  // Kurala girmeyen öğrenci SAYISI; dağıtım doğrulama raporuna basılmadığı için burada
  // görünür. Kimliksizdir, hangi öğrenci olduğu söylenmez.
  const unknownGender = Number(data.distribution_params.separation_unknown ?? 0);

  return (
    <div className="flex flex-col gap-4">
      <ReportSummary
        report={data.report}
        groupLabels={data.conflict_group_labels}
        approvable={swappable}
        closestFirst={data.distribution_params.proximity_mode === "CLOSEST"}
      />
      {unknownGender > 0 && (
        <p className="text-body-small text-on-surface">
          Bu dağıtımda {unknownGender} öğrencinin cinsiyet bilgisi yoktu; kız/erkek ayrışması kuralı
          onlara uygulanmadı.
        </p>
      )}
      {swappable && (
        <p className="text-body-small text-on-surface-variant">
          Yer değiştirmek için öğrenciyi hedef koltuğa sürükleyin ya da önce öğrenciye, sonra hedefe
          tıklayın. Dolu koltukta yer değişir, boş koltuğa taşınır; kurallar yeniden denetlenir.
        </p>
      )}
      {/* Geniş pencerede salon listesi planın solunda, sayfa kayarken yerinde kalır. */}
      <div className="grid gap-4 lg:grid-cols-[11rem_minmax(0,1fr)]">
        <div className="min-w-0 lg:sticky lg:top-5 lg:self-start">
          <Tabs
            items={roomTabs}
            active={currentKey}
            onChange={setActiveRoom}
            idBase="yerlesim-salon"
            ariaLabel="Salonlar"
            stacked
          />
        </div>

        <div {...tabPanelProps("yerlesim-salon", currentKey)} className="min-w-0 space-y-3">
          {/* Renk açıklaması: insan-okur ders + seviye etiketi (conflict_group_labels). */}
          <div className="flex flex-wrap gap-2">
            {[...groupTone.entries()].map(([group, tone]) => (
              <span key={group} className={`rounded-full px-3 py-1 text-label-small ${tone}`}>
                {data.conflict_group_labels[group] ?? `Grup ${group}`}
              </span>
            ))}
          </div>

          {swappable && usesDistributionNumber(session.layout_mode) && (
            <SalonOnerisi
              key={currentKey}
              sessionId={session.id}
              roomId={currentRoom.room_id}
              onApplied={(moved, report) => onDone(`${moved} öğrencinin yeri değişti`)({ report })}
              onFailed={(e) => {
                onFail("Öneri uygulanamadı.")(e);
                // Yerleşim arada değiştiyse ret gelir: güncel düzen ve öneri yeniden okunur.
                void qc.invalidateQueries({ queryKey: ["exam-seating", session.id] });
              }}
            />
          )}

          {!plan ? (
            <p className="text-body-medium text-on-surface-variant">Salon planı bulunamadı.</p>
          ) : (
            // p-3: 1366 pikselde sayfa kaydırma çubuğu varken de 4 sütun yatay kaymadan sığar.
            <Card elevation={1} className="overflow-x-auto p-3">
              {/* Dinamik sütun sayısı — RoomEditor'la aynı yapısal inline istisna. */}
              <div
                role="group"
                aria-label={`${currentRoom.room_name} oturma planı`}
                className="grid w-max gap-1"
                style={{
                  gridTemplateColumns: `repeat(${plan.grid.cols}, minmax(3rem, max-content))`,
                }}
              >
                {Array.from({ length: plan.grid.rows }, (_, row) =>
                  Array.from({ length: plan.grid.cols }, (_, col) => {
                    const desk = plan.desks.find((d) => d.row === row && d.col === col);
                    const furniture = plan.furniture.find((f) => f.row === row && f.col === col);
                    if (furniture) {
                      return (
                        <div
                          key={`${row}:${col}`}
                          className="flex min-h-12 min-w-12 items-center justify-center rounded-shape-sm bg-secondary-container p-1 text-center text-label-small text-on-secondary-container"
                        >
                          {/* Tek etiket kaynağı salon editörüyle ortaktır (planEdit):
                            eskiden burada "Öğrt. Masası" kısaltması ve iki tahta
                            türü için tek "Tahta" vardı — açıklanmamış kısaltma
                            kullanılmaz (docs/sozluk.md §2). */}
                          {FURNITURE_LABELS[furniture.kind]}
                        </div>
                      );
                    }
                    if (!desk) {
                      return <div key={`${row}:${col}`} className="min-h-12 min-w-12" />;
                    }
                    const size = desk.type === "TRIPLE" ? 3 : desk.type === "DOUBLE" ? 2 : 1;
                    return (
                      <div
                        key={`${row}:${col}`}
                        className="flex min-h-12 gap-1 rounded-shape-sm border border-outline-variant bg-surface p-1"
                      >
                        {Array.from({ length: size }, (_, slot) => {
                          const seatKey = `${row}:${col}:${slot}`;
                          const a = byKey.get(seatKey);
                          const isDropTarget = dropKey === seatKey;
                          if (!a) {
                            const konum = seatPositionLabel({
                              deskRow: row,
                              deskCol: col,
                              slot,
                              deskType: desk.type,
                            });
                            return (
                              <button
                                key={slot}
                                type="button"
                                // Boş koltuk YALNIZ bir öğrenci seçiliyken tıklanabilir;
                                // sürükle-bırakta her zaman hedeftir.
                                disabled={!swappable || picked === null}
                                onClick={() => handleEmptyClick(row, col, slot)}
                                aria-label={
                                  picked
                                    ? `Boş koltuk (${konum}) — seçili öğrenciyi buraya taşı`
                                    : `Boş koltuk (${konum})`
                                }
                                {...(swappable
                                  ? dropProps(seatKey, { dolu: false, row, col, slot })
                                  : {})}
                                className={`flex min-h-12 ${KOLTUK_ENI} items-center justify-center rounded-shape-xs border border-dashed text-label-small text-on-surface-variant transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-default ${
                                  isDropTarget
                                    ? "border-primary bg-primary-container text-on-primary-container"
                                    : "border-outline-variant"
                                }`}
                              >
                                Boş
                              </button>
                            );
                          }
                          const tone = groupTone.get(a.conflict_group) ?? GROUP_TONES[0];
                          const isPicked = picked?.id === a.id;
                          // Kuralla sabitlenmiş satır SÜRÜKLENMEZ (backend de reddeder);
                          // hedef olmaya devam eder — gerekçeyi backend söyler.
                          const draggable = swappable && a.status !== "PINNED";
                          return (
                            <button
                              key={slot}
                              type="button"
                              disabled={!swappable}
                              draggable={draggable}
                              onDragStart={
                                draggable
                                  ? (e) => {
                                      setPicked(null);
                                      setDragId(a.id);
                                      e.dataTransfer.setData("text/plain", String(a.id));
                                      e.dataTransfer.effectAllowed = "move";
                                    }
                                  : undefined
                              }
                              onDragEnd={() => {
                                setDragId(null);
                                setDropKey(null);
                              }}
                              {...(swappable
                                ? dropProps(seatKey, { dolu: true, assignment: a })
                                : {})}
                              onClick={() => handleSeatClick(a)}
                              aria-pressed={isPicked}
                              aria-label={`Koltuk ${a.seat_no} — ${a.full_name} (${a.class_label})${
                                isPicked ? " — takas için seçili" : ""
                              }`}
                              className={`flex min-h-12 ${KOLTUK_ENI} flex-col items-center justify-center rounded-shape-xs px-1 text-center transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:cursor-default ${tone} ${
                                isPicked ? "ring-2 ring-tertiary" : ""
                              } ${isDropTarget ? "ring-2 ring-primary" : ""} ${
                                draggable ? "cursor-grab active:cursor-grabbing" : ""
                              }`}
                            >
                              <span className="text-label-large">{a.seat_no}</span>
                              <span className="w-full truncate text-label-small">
                                {a.full_name}
                              </span>
                              <span className="text-label-small opacity-80">
                                {a.class_label}
                                {a.status === "PINNED" && " · Sabit"}
                                {a.status === "MANUAL" && " · Elle"}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    );
                  }),
                )}
              </div>
            </Card>
          )}
        </div>
      </div>

      {usesDistributionNumber(session.layout_mode) && data.exam_mix.length > 0 && (
        <SalonSinavCesidi occupancy={data.occupancy} mix={data.exam_mix} />
      )}
      {usedSeed !== undefined && usedSeed !== null && (
        <p className="text-body-small text-on-surface-variant">
          Dağıtım numarası: <span className="font-medium text-on-surface">{String(usedSeed)}</span>{" "}
          — aynı numara, aynı girdilerle aynı yerleşimi verir.
        </p>
      )}
    </div>
  );
}
