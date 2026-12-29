// Salon düzeni önerisi (29.12.2026): dağıtım öğrencileri olabildiğince tek oturtur;
// aynı sınava girenleri daha uzak tutan başka bir düzen varsa program onu burada
// SAYILARIYLA gösterir, kararı idareci verir. Hesap backend'dedir; arayüz yalnız gördüğü
// önerinin damgasını geri gönderir. Sayılar oturma düzenini anlatır, sonuç vaat etmez.

import { useMutation, useQuery } from "@tanstack/react-query";

import Button from "../../ui/Button";
import Icon from "../../ui/Icon";
import type { RoomSuggestion, RoomSuggestionMeasure, ValidationReport } from "./api";
import { examSessionApi } from "./api";

const BASLIK: Record<RoomSuggestion["kind"], string> = {
  SOLO: "Bu salonda daha çok öğrenci tek oturabilir",
  DISTANCE: "Bu salonda aynı sınava girenler daha uzak oturabilir",
};

const OLCULER: { alan: keyof RoomSuggestionMeasure; ad: string }[] = [
  { alan: "alone", ad: "Sırasında tek oturan öğrenci" },
  { alan: "closest_pairs", ad: "Önde, arkada, çaprazda ve koridorun karşısında aynı sınav çifti" },
  { alan: "ring_pairs", ad: "Komşu sıraların tamamında aynı sınav çifti" },
];

export default function SalonOnerisi({
  sessionId,
  roomId,
  onApplied,
  onFailed,
}: {
  sessionId: number;
  roomId: number;
  onApplied: (moved: number, report: ValidationReport) => void;
  onFailed: (error: unknown) => void;
}) {
  // Anahtar yerleşimin önekini taşır: koltuk değişince öneri de tazelenir.
  const query = useQuery({
    queryKey: ["exam-seating", sessionId, "oneri", roomId],
    queryFn: () => examSessionApi.roomSuggestion(sessionId, roomId),
  });
  const apply = useMutation({
    mutationFn: (token: string) => examSessionApi.applyRoomSuggestion(sessionId, roomId, token),
    onSuccess: (sonuc) => onApplied(sonuc.moved, sonuc.report),
    onError: onFailed,
  });

  const oneri = query.data?.suggestion;
  if (!oneri) return null; // Öneri yoksa ya da hesaplanamadıysa ekran sessizdir.

  return (
    <section
      aria-label="Salon düzeni önerisi"
      className="rounded-shape-md border border-outline-variant bg-surface p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-title-small text-on-surface">
          <Icon name="lightbulb" size="lg" />
          {BASLIK[oneri.kind]}
        </h3>
        <Button
          variant="outlined"
          disabled={apply.isPending || query.isFetching}
          onClick={() => apply.mutate(oneri.token)}
        >
          {apply.isPending ? "Uygulanıyor…" : "Öneriyi uygula"}
        </Button>
      </div>
      <table className="mt-2 text-body-small text-on-surface">
        <thead>
          <tr className="text-left text-on-surface-variant">
            <th scope="col" className="py-0.5 pr-4 font-medium">
              Bu salonda
            </th>
            <th scope="col" className="px-3 py-0.5 text-right font-medium">
              Şimdi
            </th>
            <th scope="col" className="px-3 py-0.5 text-right font-medium">
              Öneride
            </th>
          </tr>
        </thead>
        <tbody>
          {OLCULER.map(({ alan, ad }) => (
            <tr key={alan}>
              <th scope="row" className="py-0.5 pr-4 text-left font-normal">
                {ad}
              </th>
              <td className="px-3 py-0.5 text-right tabular-nums">{oneri.before[alan]}</td>
              <td className="px-3 py-0.5 text-right font-medium tabular-nums">
                {oneri.after[alan]}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <details className="mt-1 text-body-small text-on-surface-variant">
        <summary className="cursor-pointer rounded-shape-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
          {oneri.moves.length} öğrencinin koltuğu değişir
        </summary>
        <p className="mt-1">
          {oneri.moves.map((m) => `${m.from_seat_no} → ${m.to_seat_no}`).join(" · ")}
        </p>
        <p className="mt-1">
          Kelebek kuralı ve yerleştirme kuralları korunur; sabit öğrenciler yerinde kalır. Koltuğu
          değişenler “Elle” diye işaretlenir ve bu salona yeni öneri yapılmaz. Geri alma düğmesi
          yoktur.
        </p>
      </details>
    </section>
  );
}
