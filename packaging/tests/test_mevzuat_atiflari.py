"""Mevzuat atıflarının kilidi: depodaki her atıf `docs/mevzuat/` metnine karşı sınanır.

Üç kilit vardır:

1. **Var mı** — çekirdek denetçi (`scripts/mevzuat/mevzuat_atif.py`) bütün depoyu tarar;
   madde, fıkra ya da bent metinde yoksa veya mülgaysa test düşer.
2. **Doğru hüküm mü** — denetçi, bendin var olup BAŞKA şey söylediğini göremez (ÖDY md. 4
   14.11.2026'da yeniden yazıldı, BEP hükmü ç bendinden d bendine kaydı). Bu yüzden
   kullanıcının gördüğü ve yazdırdığı her atıf `mevzuat_proje.DAYANAKLAR`da hükümden BİREBİR
   bir alıntıyla durur; alıntı o bentten kaybolursa test düşer.
3. **Sayı tutuyor mu** — programın uyguladığı süre ve sınırlar (`KURAL_SAYILARI`) kaynak
   koddan okunur ve hükümdeki rakamla karşılaştırılır.

Dosya listesi git'ten gelir. Kapı kabında git YOKTUR; orada `scripts/gates.sh`in kök dizine
yazdığı liste okunur. İkisi de yoksa test atlanmaz, düşer.
"""

from __future__ import annotations

import ast
import functools
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "scripts" / "mevzuat"))

import mevzuat_atif as MA  # noqa: E402
import mevzuat_proje as MP  # noqa: E402

DEPO_LISTESI = KOK / ".ks-depo-listesi.tmp"
#: `(mevzuat dosyası, "madde/fıkra-bent")`
Atif = tuple[str, str]


# --------------------------------------------------------------------------- #
# Dosya listesi
# --------------------------------------------------------------------------- #


def _git_listesi() -> list[str]:
    git = shutil.which("git")
    if git is None:
        return []
    # S603: komut satırı sabittir, dış girdi yok.
    cikti = subprocess.run(  # noqa: S603
        [git, "-C", str(KOK), "ls-files", "-c", "-o", "--exclude-standard", "-z"],
        capture_output=True,
        check=False,
    ).stdout
    return [y for y in cikti.decode("utf-8").split("\0") if y]


@functools.cache
def _depo_dosyalari() -> tuple[str, ...]:
    yollar = _git_listesi()
    if not yollar and DEPO_LISTESI.is_file():
        yollar = [y for y in DEPO_LISTESI.read_bytes().decode("utf-8").split("\0") if y]
    kapsam = tuple(sorted(y for y in yollar if MA._kapsamda(y)))
    assert len(kapsam) > 100, "dosya listesi üretilemedi: git yok ve kapı listesi yazılmamış"
    return kapsam


# --------------------------------------------------------------------------- #
# Kullanıcının gördüğü metin
# --------------------------------------------------------------------------- #


def _gorunen_mu(yol: str) -> bool:
    if "/tests/" in yol or "/migrations/" in yol or ".test." in yol:
        return False
    return yol.startswith(("backend/templates/", "backend/apps/", "desktop/", "frontend/src/"))


def _python_dizgeleri(kaynak: str) -> Iterator[str]:
    """Docstring ve yorum dışındaki dizgeler (yan yana yazılanlar birleşik gelir)."""
    agac = ast.parse(kaynak)
    disi: set[int] = set()
    for dugum in ast.walk(agac):
        if isinstance(dugum, ast.Expr) and isinstance(dugum.value, ast.Constant):
            disi.add(id(dugum.value))
        if isinstance(dugum, ast.JoinedStr):
            disi.update(id(p) for p in dugum.values)
            yield "".join(str(p.value) for p in dugum.values if isinstance(p, ast.Constant))
    for dugum in ast.walk(agac):
        if (
            isinstance(dugum, ast.Constant)
            and isinstance(dugum.value, str)
            and id(dugum) not in disi
        ):
            yield dugum.value


def _duzle(metin: str) -> str:
    """Denetçinin okumadığı yazımları okuduğu biçime çevirir (anlam değişmez).

    "6698 sayılı Kanunun 5/2-ç maddesi" → "… md. 5/2-ç" · "164/1-h-ı-l-o" → "164/1-h, ı, l, o"
    · cümle sonundaki nokta bentten ayrılır ("md. 5/1-ş, ü." içinde "ü" atlanıyordu).
    """
    metin = metin.replace("&nbsp;", " ").replace("&quot;", '"')
    metin = re.sub(r"<[^<>]*>|\{[{%].*?[%}]\}", " ", metin)
    metin = re.sub(r"\s+", " ", metin)
    metin = re.sub(r"(Kanun)un (\d+/\d+-[a-zçğıöşü]) maddesi", r"\1 md. \2", metin)
    for _ in range(4):
        metin = re.sub(r"(\d/\d+-[a-zçğıöşü](?:, [a-zçğıöşü])*)-(?=[a-zçğıöşü]\b)", r"\1, ", metin)
    return re.sub(r"(?<=[-\s][a-zçğıöşü])\.(?=\s|$)", " .", metin)


def _gorunen_parcalar(yol: str, kaynak: str) -> list[str]:
    if yol.endswith(".py"):
        return [_duzle(p) for d in _python_dizgeleri(kaynak) for p in d.split("\n")]
    if yol.endswith(".html"):
        kaynak = re.sub(r"\{% comment %\}.*?\{% endcomment %\}|\{#.*?#\}", " ", kaynak, flags=re.S)
        kaynak = re.sub(r"<style.*?</style>", " ", kaynak, flags=re.S)
        return [_duzle(p) for p in re.split(r"</(?:td|th|p|li|div|h\d)>", kaynak)]
    kaynak = re.sub(r"/\*.*?\*/", " ", kaynak, flags=re.S)
    kaynak = re.sub(r"^\s*//.*$", " ", kaynak, flags=re.M)
    kaynak = re.sub(r'kaynak="([^"]*)"\s*>', r"> \1 <br/>", kaynak)
    return [_duzle(p) for p in re.split(r"</(?:p|li|td|h\d|Mevzuat)>|;\n", kaynak)]


#: İki harfli bentler ("md. 5/1-z, aa, bb") — denetçi bunları okumaz, burada ayrıca toplanır.
_CIFT_BENT = re.compile(r"(\d+/\d+)-((?:[a-zçğıöşü]{1,2}, )*[a-zçğıöşü]{1,2})(?![a-zçğıöşü])")
_CIFT = re.compile(r"\b([a-zçğıöşü])\1\b")


def _parca_atiflari(yol: str, parca: str) -> Iterator[tuple[str | None, str]]:
    ciftler = {m[1]: [h * 2 for h in _CIFT.findall(m[2])] for m in _CIFT_BENT.finditer(parca)}
    # Araya giren iki harfli bent listenin gerisini de okutmuyordu; tek harfliler ayrı okunur.
    tekler = re.sub(r"(?:, |(?<=\d)-)([a-zçğıöşü])\1\b", "", parca)
    for a in MA.atiflar([tekler], yol.split("/")[0]):
        govde = a["madde"] + (f"/{a['fikra']}" if a["fikra"] else "")
        cift = ciftler.pop(govde, [])
        for bent in cift:
            yield a["kaynak"], f"{govde}-{bent}"
        if a["bent"] or not cift:
            yield a["kaynak"], govde + (f"-{a['bent']}" if a["bent"] else "")


@functools.cache
def _gorunen_atiflar() -> tuple[tuple[str, str | None, str], ...]:
    """(dosya yolu, mevzuat dosyası, atıf) — kullanıcının gördüğü ve yazdırdığı bütün atıflar."""
    cikti: dict[tuple[str, str | None, str], None] = {}
    for yol in _depo_dosyalari():
        if not _gorunen_mu(yol) or not yol.endswith((".py", ".html", ".ts", ".tsx")):
            continue
        for parca in _gorunen_parcalar(yol, (KOK / yol).read_text(encoding="utf-8")):
            for kaynak, atif in _parca_atiflari(yol, parca):
                if kaynak is not None and kaynak.startswith("#"):
                    continue  # mevzuat değil: Bakanlık yazısı, çizelge açıklaması
                kaynak = kaynak or MP.ADSIZ_KARSILIK.get((yol, atif))
                cikti[(yol, kaynak, atif)] = None
    return tuple(cikti)


# --------------------------------------------------------------------------- #
# Hüküm metni
# --------------------------------------------------------------------------- #


def _sade(metin: str) -> str:
    metin = re.sub(r"[“”\"'’‘]", "", metin.replace("­", ""))
    return re.sub(r"\s+", " ", metin).strip()


def _hukum(dosya: str, atif: str) -> str:
    """Atfın gösterdiği parça: maddenin, varsa fıkranın ya da bendin metni."""
    m = re.fullmatch(r"(\d+)(?:/(\d+))?(?:-([a-zçğıöşü]{1,2}))?", atif)
    assert m, f"okunamayan atıf: {atif}"
    mevzuat = MA.yukle(dosya)
    assert m[1] in mevzuat.maddeler, f"{dosya} md. {m[1]} yok"
    parca = mevzuat.maddeler[m[1]]
    fikralar = mevzuat.fikralar(m[1])
    if m[2] and fikralar:
        assert int(m[2]) in fikralar, f"{dosya} md. {atif}: fıkra yok"
        parca = fikralar[int(m[2])]
    if m[3]:
        bas = re.search(rf"(?<![\w(]){m[3]}\)", parca, re.I)
        assert bas, f"{dosya} md. {atif}: bent yok"
        son = re.search(r"(?:\n|\s)[a-zçğıöşü]{1,2}\)\s", parca[bas.end() :])
        parca = parca[bas.start() : bas.end() + (son.start() if son else len(parca))]
    assert not MA.mulga(parca), f"{dosya} md. {atif}: mülga"
    return _sade(parca)


# --------------------------------------------------------------------------- #
# 1. Var mı
# --------------------------------------------------------------------------- #


def _hatalar(yollar: list[str]) -> list[str]:
    cikti = []
    for yol in yollar:
        for b in MA.denetle(yol)["bulgu"]:
            if b["duzey"] == "HATA":
                goreli = os.path.relpath(yol, KOK)
                cikti.append(f"{goreli}: {b['kaynak']} md. {b['atif']} — {b['ileti']}")
    return cikti


def test_depoda_karsiligi_olmayan_atif_yok() -> None:
    assert _hatalar([str(KOK / y) for y in _depo_dosyalari()]) == []


@pytest.mark.parametrize(
    ("metin", "beklenen"),
    [
        ("OKY md. 45/9", "45/9"),  # fıkra yok
        ("OKY md. 999", "999"),  # madde yok
        ("Ölçme ve Değerlendirme Yönetmeliği md. 5/1-b", "5/1-b"),  # 14.11.2026'da mülga
        ("573 KHK md. 16/7", None),  # numaralı fıkrası olmayan madde: UYARI, hata değil
        ("OKY md. 48/1", None),
    ],
)
def test_denetci_kasitli_hatayi_yakalar(tmp_path: Path, metin: str, beklenen: str | None) -> None:
    """Kilidin kendisi sınanır: yanlış atıf HATA verir, doğru atıf vermez."""
    belge = tmp_path / "deneme.md"
    belge.write_text(f"Dayanak: {metin} uyarınca.\n", encoding="utf-8")
    hatalar = [b["atif"] for b in MA.denetle(str(belge))["bulgu"] if b["duzey"] == "HATA"]
    assert hatalar == ([beklenen] if beklenen else [])


# --------------------------------------------------------------------------- #
# 2. Doğru hüküm mü
# --------------------------------------------------------------------------- #


def test_gorunen_her_atif_dayanak_tablosunda() -> None:
    """Yeni bir atıf, hükmünden alıntısı `DAYANAKLAR`a yazılmadan kullanıcıya gösterilemez."""
    adsiz = [(y, a) for y, k, a in _gorunen_atiflar() if k is None]
    assert adsiz == [], "mevzuat adı yazılmamış atıf"
    eksik = [(y, k, a) for y, k, a in _gorunen_atiflar() if (k, a) not in MP.DAYANAKLAR]
    assert eksik == [], "hüküm alıntısı DAYANAKLAR'a yazılmamış atıf"


def test_dayanak_tablosunda_olu_satir_yok() -> None:
    kullanilan = {(k, a) for _, k, a in _gorunen_atiflar()}
    kullanilan |= {(k, a) for _, _, _, k, a, _ in MP.KURAL_SAYILARI}
    assert set(MP.DAYANAKLAR) - kullanilan == set()


@pytest.mark.parametrize("anahtar", sorted(MP.DAYANAKLAR), ids=lambda a: f"{a[0][:14]}-{a[1]}")
def test_alinti_gosterilen_hukumde_birebir_gecer(anahtar: Atif) -> None:
    hukum = _hukum(*anahtar)
    assert [a for a in MP.DAYANAKLAR[anahtar] if _sade(a) not in hukum] == []


def test_kaymis_bent_yakalanir() -> None:
    """14.11.2026 vakası: ç bendi VAR ama BEP hükmü artık d bendinde."""
    alinti = _sade(MP.DAYANAKLAR[(MP.ODY, "4/1-d")][0])
    assert alinti in _hukum(MP.ODY, "4/1-d")
    assert alinti not in _hukum(MP.ODY, "4/1-ç")


def test_kilavuz_alintilari_birebir() -> None:
    """Kılavuzdaki `<Mevzuat kaynak="…">` kutuları hüküm metnidir, özet değil."""
    kaynak = (KOK / "frontend/src/modules/kilavuz/KilavuzPage.tsx").read_text(encoding="utf-8")
    kutular = re.findall(r'<Mevzuat kaynak="([^"]+)">(.*?)</Mevzuat>', kaynak, re.S)
    assert len(kutular) >= 6
    for baslik, metin in kutular:
        atiflar = list(_parca_atiflari("frontend", baslik.replace(" ve md. ", ", ")))
        assert atiflar, baslik
        hukum = " ".join(_hukum(dosya or "", atif) for dosya, atif in atiflar)
        for cumle in re.split(r"(?<=\.)\s+(?=[A-ZÇĞİÖŞÜ])", _sade(metin)):
            # İlk harf ayrı tutulur: cümle, hükmün ortasından başlıyor olabilir.
            assert cumle[1:].rstrip(".") in hukum, f"{baslik}: “{cumle}” hükümde birebir geçmiyor"


# --------------------------------------------------------------------------- #
# 3. Sayı tutuyor mu
# --------------------------------------------------------------------------- #


def _sabit(yol: str, ad: str) -> Any:
    for dugum in ast.parse((KOK / yol).read_text(encoding="utf-8")).body:
        if not isinstance(dugum, ast.Assign | ast.AnnAssign) or dugum.value is None:
            continue
        hedefler = dugum.targets if isinstance(dugum, ast.Assign) else [dugum.target]
        if any(isinstance(h, ast.Name) and h.id == ad for h in hedefler):
            return ast.literal_eval(dugum.value)
    raise AssertionError(f"{yol}: {ad} bulunamadı")


@pytest.mark.parametrize("satir", MP.KURAL_SAYILARI, ids=lambda s: f"{s[1]}-{s[4]}")
def test_kural_sayisi_hukumle_ayni(satir: tuple[str, str, int | str, str, str, str]) -> None:
    yol, ad, deger, dosya, atif, alinti = satir
    sabit = _sabit(yol, ad)
    assert deger in sabit if isinstance(deger, str) else sabit == deger
    assert _sade(alinti) in _hukum(dosya, atif)
