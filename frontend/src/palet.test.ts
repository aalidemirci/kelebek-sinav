// Palet karşıtlığı (24.12.2026): nötr palete geçerken ana düğmenin 3,97, seçili gezinme
// satırının 2,77 kaldığı ölçüldü. Metin/zemin çiftleri iki temada da WCAG AA'yı
// (4,5:1) karşılamalıdır; index.css'te renk değiştiren bu testi görür.

import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

type Renk = [number, number, number];

const CSS = readFileSync(path.join(process.cwd(), "src", "index.css"), "utf8");
const KOYU_BASI = CSS.indexOf('[data-theme="dark"] {');

function oku(blok: string): Record<string, Renk> {
  return Object.fromEntries(
    [...blok.matchAll(/--([\w-]+):\s*(\d+) (\d+) (\d+);/g)].map((m) => [
      m[1],
      [Number(m[2]), Number(m[3]), Number(m[4])] as Renk,
    ]),
  );
}

function parlaklik(renk: Renk): number {
  const [r, g, b] = renk.map((v) => {
    const k = v / 255;
    return k <= 0.03928 ? k / 12.92 : ((k + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function karsitlik(a: Renk, b: Renk): number {
  const [yuksek, dusuk] = [parlaklik(a), parlaklik(b)].sort((x, y) => y - x);
  return (yuksek + 0.05) / (dusuk + 0.05);
}

const ACIK = oku(CSS.slice(0, KOYU_BASI));
const KOYU = { ...ACIK, ...oku(CSS.slice(KOYU_BASI)) };

const YUZEYLER = ["md-surface", "md-surface-container-lowest", "md-surface-container"];
const CIFTLER: Array<[metin: string, zemin: string]> = [
  ["md-on-primary", "md-primary"],
  ["ks-on-sidebar", "ks-sidebar-active"],
  ["ks-on-sidebar-muted", "ks-sidebar"],
  ["ks-on-success-container", "ks-success-container"],
  ["md-inverse-on-surface", "md-inverse-surface"],
  ...["primary", "secondary", "tertiary", "error"].map((r): [string, string] => [
    `md-on-${r}-container`,
    `md-${r}-container`,
  ]),
  ...["md-on-surface", "md-on-surface-variant", "md-primary", "md-error", "md-tertiary"].flatMap(
    (metin) => YUZEYLER.map((zemin): [string, string] => [metin, zemin]),
  ),
  ...Array.from({ length: 12 }, (_, i): [string, string] => [
    "md-on-surface",
    `md-subject-${i + 1}`,
  ]),
];

describe("palet karşıtlığı", () => {
  it.each([
    ["açık", ACIK],
    ["koyu", KOYU],
  ])("%s temada metin çiftleri 4,5:1 ve üstündedir", (_ad, tema) => {
    const dusukler = CIFTLER.map(([metin, zemin]) => ({
      cift: `${metin} / ${zemin}`,
      oran: Number(karsitlik(tema[metin], tema[zemin]).toFixed(2)),
    })).filter(({ oran }) => !(oran >= 4.5));
    expect(dusukler).toEqual([]);
  });
});
