// OYSS ayarları (19.12.2026, kullanıcı kararı): Bakanlık takviminin okula uygulanışındaki
// üç varsayılan — tek ve iki sınavlı günün ders saatleri, OYSS dersinin ders havuzundaki
// karşılığı — okuldan okula değişebildiği için ayardır. Ayar OKULA aittir (takvime
// değil): sonraki sınav turlarında da geçerlidir. Seçenekler ve varsayılanlar sunucudan
// gelir; ön yüz eşleştirme kuralı tutmaz.

import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { ApiError } from "../../lib/api";
import Button from "../../ui/Button";
import Dialog from "../../ui/Dialog";
import Select from "../../ui/Select";
import { useSnackbar } from "../../ui/SnackbarProvider";
import type { OyssSettings, OyssSettingsRow } from "./api";
import { examCalendarApi } from "./api";

/** Seçici değerleri: boş dize = kendiliğinden, "0" = OYSS uygulanmaz, sayı = havuz dersi. */
const KENDILIGINDEN = "";
const UYGULANMAZ = "0";

function satirDegeri(row: OyssSettingsRow): string {
  return row.course_id === null ? KENDILIGINDEN : String(row.course_id);
}

function kendiligindenEtiketi(row: OyssSettingsRow): string {
  return row.default_course_name
    ? `Kendiliğinden (${row.default_course_name})`
    : "Kendiliğinden (karşılığı yok)";
}

export default function OyssAyarlariDialog({
  calendarId,
  onClose,
  onSaved,
}: {
  calendarId: number;
  onClose: () => void;
  onSaved: () => void;
}) {
  const snackbar = useSnackbar();
  const ayarlar = useQuery({
    queryKey: ["exam-calendar-oyss-settings", calendarId],
    queryFn: () => examCalendarApi.oyssSettings(calendarId),
    retry: false,
  });
  const [tek, setTek] = useState("");
  const [ilk, setIlk] = useState("");
  const [ikinci, setIkinci] = useState("");
  const [dersler, setDersler] = useState<Record<string, string>>({});

  const doldur = (veri: OyssSettings) => {
    setTek(String(veri.single_period));
    setIlk(String(veri.double_periods[0] ?? ""));
    setIkinci(String(veri.double_periods[1] ?? ""));
    setDersler(Object.fromEntries(veri.rows.map((r) => [r.key, satirDegeri(r)])));
  };
  useEffect(() => {
    if (ayarlar.data) doldur(ayarlar.data);
  }, [ayarlar.data]);

  const kaydet = useMutation({
    mutationFn: () =>
      examCalendarApi.saveOyssSettings(calendarId, {
        single_period: Number(tek),
        double_periods: [Number(ilk), Number(ikinci)],
        courses: Object.fromEntries(
          Object.entries(dersler).map(([key, v]) => [key, v === KENDILIGINDEN ? null : Number(v)]),
        ),
      }),
    onSuccess: () => {
      snackbar.success("OYSS ayarları kaydedildi.");
      onSaved();
    },
    onError: (e) =>
      snackbar.error(e instanceof ApiError ? e.message : "OYSS ayarları kaydedilemedi."),
  });

  const veri = ayarlar.data;
  const saatSecenekleri = (veri?.period_options ?? []).map((no) => ({
    value: String(no),
    label: `${no}. ders saati`,
  }));
  const ayniSaat = ilk !== "" && ilk === ikinci;

  const varsayilanaDon = () => {
    if (!veri) return;
    setTek(String(veri.default_single_period));
    setIlk(String(veri.default_double_periods[0] ?? ""));
    setIkinci(String(veri.default_double_periods[1] ?? ""));
    setDersler(Object.fromEntries(veri.rows.map((r) => [r.key, KENDILIGINDEN])));
  };

  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title="OYSS ayarları"
      actions={
        <>
          <Button variant="text" onClick={varsayilanaDon} disabled={!veri || kaydet.isPending}>
            Varsayılana dön
          </Button>
          <Button variant="text" onClick={onClose} disabled={kaydet.isPending}>
            Vazgeç
          </Button>
          <Button
            icon="check"
            onClick={() => kaydet.mutate()}
            disabled={!veri || ayniSaat || kaydet.isPending}
          >
            {kaydet.isPending ? "Kaydediliyor…" : "Kaydet"}
          </Button>
        </>
      }
    >
      {ayarlar.isError ? (
        <p className="text-body-medium text-error">OYSS ayarları yüklenemedi.</p>
      ) : !veri ? (
        <p className="text-body-medium text-on-surface-variant">Yükleniyor…</p>
      ) : (
        <div className="flex flex-col gap-4">
          <p className="text-body-medium text-on-surface-variant">
            Bu ayarlar okulunuza aittir ve sonraki sınav turlarında da geçerlidir. Değişiklik
            takvime kendiliğinden yansımaz: kaydettikten sonra “Takvime uygula”ya basın. Resmî
            gününde duran sınavın saatine program dokunmaz; onu Yerleştirme sekmesinde taşıyın.
          </p>
          <div className="flex flex-wrap gap-3">
            <div className="w-56">
              <Select
                label="Günde tek sınav"
                value={tek}
                onChange={(e) => setTek(e.target.value)}
                options={saatSecenekleri}
              />
            </div>
            <div className="w-56">
              <Select
                label="İki sınavlı günde ilk sınav"
                value={ilk}
                onChange={(e) => setIlk(e.target.value)}
                options={saatSecenekleri}
              />
            </div>
            <div className="w-56">
              <Select
                label="İki sınavlı günde ikinci sınav"
                value={ikinci}
                onChange={(e) => setIkinci(e.target.value)}
                options={saatSecenekleri}
                error={ayniSaat ? "İki sınav aynı ders saatinde olamaz." : undefined}
              />
            </div>
          </div>
          {veri.rows.length > 0 && (
            <div className="flex flex-col gap-2">
              <p className="text-title-small font-semibold text-on-surface">
                OYSS dersinin ders havuzundaki karşılığı
              </p>
              <p className="text-body-small text-on-surface-variant">
                Program dersi önce Bakanlığın adıyla, bulamazsa bilinen karşılığıyla eşleştirir.
                Okulunuzda ders başka adla okutuluyorsa ya da o sınav OYSS ile yapılmıyorsa buradan
                değiştirin.
              </p>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {veri.rows.map((row) => (
                  <Select
                    key={row.key}
                    label={`${row.course_name} — ${row.level_label}`}
                    value={dersler[row.key] ?? KENDILIGINDEN}
                    onChange={(e) => setDersler((prev) => ({ ...prev, [row.key]: e.target.value }))}
                    options={[
                      { value: KENDILIGINDEN, label: kendiligindenEtiketi(row) },
                      { value: UYGULANMAZ, label: "Bu okulda OYSS uygulanmaz" },
                      ...row.options.map((o) => ({ value: String(o.id), label: o.name })),
                    ]}
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}
