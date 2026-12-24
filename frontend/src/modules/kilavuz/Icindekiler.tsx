// Kılavuzun içindekiler listesi (24.12.2026). Başlıklar sayfanın KENDİSİNDEN okunur:
// ayrı bir liste tutulsaydı kılavuz değiştikçe ikisi ayrışırdı. Ana başlıklar hep
// görünür; alt başlıklar yalnız okunan bölümde açılır (yoksa liste ekrana sığmaz) ve
// yalnız liste metnin yanındayken görünür: üstteyken açılsa okunan metin yerinden oynardı.

import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";

interface Baslik {
  id: string;
  metin: string;
  altlar: { id: string; metin: string }[];
}

/** Başlığın "okunuyor" sayıldığı yükseklik (dar pencerenin yapışkan çubuğu dâhil). */
const OKUMA_CIZGISI = 120;

function basliklariOku(kap: HTMLElement): Baslik[] {
  const liste: Baslik[] = [];
  kap.querySelectorAll<HTMLElement>("h2, h3").forEach((el, i) => {
    el.id = `bolum-${i + 1}`;
    const metin = el.textContent ?? "";
    const son = liste[liste.length - 1];
    if (el.tagName === "H2") liste.push({ id: el.id, metin, altlar: [] });
    else son?.altlar.push({ id: el.id, metin });
  });
  return liste;
}

const BAG =
  "block rounded-shape-xs px-2 py-1 hover:bg-on-surface/8 hover:text-on-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary";

export default function Icindekiler({ kap }: { kap: RefObject<HTMLElement> }) {
  const [basliklar, setBasliklar] = useState<Baslik[]>([]);
  const [okunan, setOkunan] = useState("");
  const liste = useRef<HTMLElement>(null);

  useEffect(() => {
    const el = kap.current;
    if (el === null) return;
    setBasliklar(basliklariOku(el));
    const hepsi = [...el.querySelectorAll<HTMLElement>("h2, h3")];
    const guncelle = () => {
      let id = hepsi[0]?.id ?? "";
      for (const h of hepsi) {
        if (h.getBoundingClientRect().top > OKUMA_CIZGISI) break;
        id = h.id;
      }
      setOkunan(id);
    };
    guncelle();
    window.addEventListener("scroll", guncelle, { passive: true });
    window.addEventListener("resize", guncelle);
    return () => {
      window.removeEventListener("scroll", guncelle);
      window.removeEventListener("resize", guncelle);
    };
  }, [kap]);

  // Uzun bölümde okunan alt başlık listenin görünen kısmında kalsın. Yalnız liste kayar:
  // scrollIntoView sayfayı da oynatırdı.
  useEffect(() => {
    const nav = liste.current;
    const bag = nav?.querySelector<HTMLElement>('[aria-current="location"]');
    if (!nav || !bag) return;
    const n = nav.getBoundingClientRect();
    const b = bag.getBoundingClientRect();
    if (b.top < n.top) nav.scrollTop -= n.top - b.top + 12;
    else if (b.bottom > n.bottom) nav.scrollTop += b.bottom - n.bottom + 12;
  }, [okunan]);

  return (
    <nav
      ref={liste}
      aria-labelledby="icindekiler-baslik"
      className="ks-panel scrollbar-thin p-3 xl:sticky xl:top-5 xl:max-h-[calc(100vh-2.5rem)] xl:self-start xl:overflow-y-auto"
    >
      <p
        id="icindekiler-baslik"
        className="px-2 pb-1 text-title-small font-semibold text-on-surface"
      >
        İçindekiler
      </p>
      <ol className="text-body-medium text-on-surface-variant">
        {basliklar.map((b) => {
          const acik = b.id === okunan || b.altlar.some((a) => a.id === okunan);
          return (
            <li key={b.id}>
              {/* Sayfa içi atlama: tarayıcının kendi bağlantısı, rota değişmez. */}
              <a
                href={`#${b.id}`}
                aria-current={b.id === okunan ? "location" : undefined}
                className={`${BAG} ${acik ? "font-semibold text-on-surface" : ""}`}
              >
                {b.metin}
              </a>
              {acik && b.altlar.length > 0 && (
                <ol className="mb-1 ml-3 hidden border-l border-outline-variant pl-1 text-body-small xl:block">
                  {b.altlar.map((a) => (
                    <li key={a.id}>
                      <a
                        href={`#${a.id}`}
                        aria-current={a.id === okunan ? "location" : undefined}
                        className={`${BAG} ${a.id === okunan ? "font-semibold text-primary" : ""}`}
                      >
                        {a.metin}
                      </a>
                    </li>
                  ))}
                </ol>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
