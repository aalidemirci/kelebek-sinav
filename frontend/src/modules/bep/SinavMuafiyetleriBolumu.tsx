// Kişiler → "BEP ve tedbirler" sekmesinin "Sınav muafiyetleri" bölümü (19.12.2026).
//
// Kullanıcı kararları: kayıt GEREKÇESİZDİR (yalnız öğrenci + ders) ve KALICIDIR —
// öğrenci o dersin bütün sınav oturumlarında (mazeret dâhil) katılımcı sayılmaz,
// siz kaldırana ya da öğrenci okuldan ayrılana kadar. Bilgi yalnız oturumun idare
// özetine basılır; oturum ekranı muafiyeti HİÇ göstermez.
//
// KVKK md. 6'ya işaret eder (yabancı dil muafiyeti — Özel Eğitim Hizmetleri
// Yönetmeliği md. 24/1-ç): bu bölüme gerekçe, tanı, tarih ya da açıklama alanı
// EKLEMEYİN. Onay ve bildirim metinlerinde öğrenci adı ve okul numarası geçmez.

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import Button from "../../ui/Button";
import { useConfirm } from "../../ui/ConfirmProvider";
import DataTable from "../../ui/DataTable";
import type { Column } from "../../ui/DataTable";
import Select from "../../ui/Select";
import { SkeletonList } from "../../ui/Skeleton";
import { useSnackbar } from "../../ui/SnackbarProvider";
import TextField from "../../ui/TextField";
import type { ExamExemption } from "./api";
import { exemptionApi } from "./api";

export default function SinavMuafiyetleriBolumu() {
  const snackbar = useSnackbar();
  const confirm = useConfirm();
  const qc = useQueryClient();
  const [numara, setNumara] = useState("");
  const [dersId, setDersId] = useState("");

  const liste = useQuery({ queryKey: ["exam-exemptions"], queryFn: () => exemptionApi.list() });
  const satirlar = liste.data?.results ?? [];
  const dersler = liste.data?.courses ?? [];

  const tazele = () => {
    void qc.invalidateQueries({ queryKey: ["exam-exemptions"] });
    // Muafiyet katılımcı kümesini değiştirir: oturum sayfaları yeniden çözülsün.
    void qc.invalidateQueries({ queryKey: ["exam-sessions"] });
  };

  const ekle = useMutation({
    mutationFn: () => exemptionApi.add(numara.trim(), Number(dersId)),
    onSuccess: () => {
      snackbar.success("Muafiyet kaydedildi.");
      setNumara("");
      tazele();
    },
    onError: (e) => snackbar.error(e instanceof ApiError ? e.message : "Muafiyet kaydedilemedi."),
  });

  const kaldir = useMutation({
    mutationFn: (id: number) => exemptionApi.remove(id),
    onSuccess: () => {
      snackbar.success("Muafiyet kaldırıldı.");
      tazele();
    },
    onError: (e) => snackbar.error(e instanceof ApiError ? e.message : "Muafiyet kaldırılamadı."),
  });

  const columns: Column<ExamExemption>[] = [
    { header: "Okul no", cell: (s) => s.student_number || "—" },
    { header: "Ad soyad", cell: (s) => s.full_name },
    { header: "Şube", cell: (s) => s.class_label || "—" },
    { header: "Muaf olduğu ders", cell: (s) => s.course_name },
    {
      header: "",
      align: "right",
      cell: (s) => (
        <Button
          variant="text"
          icon="delete"
          disabled={kaldir.isPending}
          onClick={() =>
            void confirm({
              title: "Muafiyet kaldırılsın mı?",
              message:
                "Bu öğrenci bu dersin sınav oturumlarında yeniden katılımcı sayılır. Dağıtılmış " +
                "oturumlar kendiliğinden değişmez; oturum sayfası yeniden dağıtmanızı ister.",
              confirmLabel: "Kaldır",
            }).then((ok) => ok && kaldir.mutate(s.id))
          }
        >
          Kaldır
        </Button>
      ),
    },
  ];

  const hazir = numara.trim() !== "" && dersId !== "";

  return (
    <section aria-label="Sınav muafiyetleri" className="space-y-3">
      <div>
        <p className="text-title-medium text-on-surface">Sınav muafiyetleri</p>
        {liste.data && (
          <p className="text-body-small text-on-surface-variant">
            {formatNumber(satirlar.length)} kayıt
          </p>
        )}
      </div>
      <p className="max-w-4xl text-body-medium text-on-surface-variant">
        Bir dersin sınavlarına girmeyecek öğrenciyi buraya kaydedin (örneğin yabancı dil dersinden
        muaf tutulan öğrenci). Kayıt yalnız öğrenciyi ve dersi tutar;{" "}
        <strong>gerekçe ya da açıklama kaydedilmez</strong>. Öğrenci o dersin bütün sınav
        oturumlarında, mazeret sınavları dâhil, katılımcı sayılmaz: salona yerleştirilmez, adı salon
        evrakına, duyuruya ve kitapçıklara girmez. Muafiyet yalnız oturumun{" "}
        <strong>idare özetinde</strong> görünür. Kaydı siz kaldırana ya da öğrenci okuldan ayrılana
        kadar geçerlidir.
      </p>

      <form
        className="flex flex-wrap items-start gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (hazir && !ekle.isPending) ekle.mutate();
        }}
      >
        <div className="w-40">
          <TextField
            label="Okul no"
            inputMode="numeric"
            value={numara}
            onChange={(e) => setNumara(e.target.value)}
          />
        </div>
        <div className="min-w-64 flex-1 sm:max-w-md">
          <Select
            label="Muaf olduğu ders"
            value={dersId}
            onChange={(e) => setDersId(e.target.value)}
            placeholder="Ders seçin"
            options={dersler.map((d) => ({ value: String(d.id), label: d.name }))}
          />
        </div>
        <div className="pt-1">
          <Button type="submit" icon="add" disabled={!hazir || ekle.isPending}>
            Muafiyet ekle
          </Button>
        </div>
      </form>

      {liste.isError ? (
        <p role="alert" className="text-body-medium text-error">
          {liste.error instanceof ApiError ? liste.error.message : "Muafiyetler yüklenemedi."}
        </p>
      ) : liste.isPending ? (
        <SkeletonList rows={2} />
      ) : satirlar.length === 0 ? (
        <p className="text-body-medium text-on-surface-variant">Kayıtlı sınav muafiyeti yok.</p>
      ) : (
        <DataTable<ExamExemption> columns={columns} rows={satirlar} />
      )}
    </section>
  );
}
