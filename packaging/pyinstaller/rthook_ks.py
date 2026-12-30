"""PyInstaller çalışma-zamanı kancası — paketlenmiş uygulamanın ortamını kurar.

BU DOSYADAKİ WINDOWS YOLU BU ORTAMDA DOĞRULANMADI — ilk Windows koşusunda
sınanacak. Linux yolu (`KS_FRONTEND_DIR`) debian:11 + debian:12 kurulum
provalarında koşturuldu.

Kanca, giriş betiğinden (`giris.py`) ÖNCE çalışır; yaptığı üç iş de "ilk
import'tan önce ortam değişkeni set etmek" gerektirdiği için başka bir yere
konulamaz:

1. **WeasyPrint DLL dizini (yalnız Windows).** WeasyPrint pango/harfbuzz/
   fontconfig kütüphanelerini çalışma anında `LoadLibrary` ile açar;
   paketleyici bunları statik çözümlemeyle göremediği için DLL'ler paket
   köküne ayrıca kopyalanır (`packaging/windows/dll_kapanisi.py`). WeasyPrint
   ≥60 `WEASYPRINT_DLL_DIRECTORIES` değişkenini resmen destekler ve bu değişken
   `weasyprint` import edilmeden ÖNCE dolu olmalıdır.

2. **Fontconfig yapılandırması (yalnız Windows).** Windows'ta sistem fontconfig
   yapılandırması yoktur; ayrıca sistem fontlarına güvenilmez (tasarım §5.1:
   yalnız gömülü DejaVu). Paketteki `fonts.conf.tmpl` şablonu, YAZILABİLİR bir
   önbellek dizini (`%LOCALAPPDATA%\\KelebekSinav\\cache\\fontconfig`) ve
   gömülü font dizini işlenerek kullanıcı veri dizinine yazılır;
   `FONTCONFIG_FILE` oraya bakar. Kurulum dizini salt-okunur olabileceği için
   şablon paketin içinde İŞLENMEZ.

   **Bu yolların hepsi ASCII olmak ZORUNDADIR (30.12.2026 saha çöküşü).**
   fontconfig yolu UTF-8 okur ama dosyayı Windows'un ANSI kod sayfasıyla açar;
   "Kelebek Sınav" klasöründeki "ı" yüzünden yazı tipleri bulunamıyor, Pango
   boş yazı tipiyle süreci kapatıyordu (0xC0000005). MINGW64 döneminde sorun
   gizliydi: o DLL'ler Python'un yazdığı ortam değişkenini hiç görmüyor, DLL'in
   yanındaki göreli ayarı okuyordu; UCRT64 DLL'leri görüyor. ASCII olmayan
   kurulum yolunda yazı tipleri `_ascii_base`in seçtiği dizine kopyalanır.

3. **Frontend dizini (her platform).** Derlenmiş SPA paket içinde
   `frontend/dist` altındadır; Django tarafı bu yolu `KS_FRONTEND_DIR`
   değişkeninden okur.

Kancadaki hiçbir hata programı durdurmaz: eksik font yapılandırması PDF'i
bozar ama sınav kayıtlarına erişimi engellememeli. Sorunlar günlüğe değil
(günlük henüz kurulmadı) `KS_RTHOOK_UYARI` değişkenine yazılır.
"""

from __future__ import annotations

import filecmp
import os
import shutil
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ENV_WARNING = "KS_RTHOOK_UYARI"
ENV_FRONTEND_DIR = "KS_FRONTEND_DIR"
ENV_WEASYPRINT_DLL = "WEASYPRINT_DLL_DIRECTORIES"

_FONTS_CONF_TEMPLATE = "fonts.conf.tmpl"
_FONTS_CONF = "fonts.conf"


def _bundle_root() -> Path:
    """Paketlenmiş kaynakların kökü (`sys._MEIPASS`)."""
    bundle = getattr(sys, "_MEIPASS", None)
    return Path(str(bundle)) if bundle else Path(__file__).resolve().parent


def _warn(message: str) -> None:
    """Uyarıyı ortam değişkenine biriktirir (günlük henüz kurulmadı)."""
    current = os.environ.get(ENV_WARNING, "")
    os.environ[ENV_WARNING] = f"{current} | {message}" if current else message


def _cache_root() -> Path:
    """Yazılabilir önbellek dizini — masaüstü kabuğuyla AYNI yerleşim."""
    try:
        from desktop.paths import resolve_app_paths

        return resolve_app_paths().cache
    except Exception:  # noqa: BLE001 — kanca hiçbir koşulda açılışı durdurmaz
        fallback = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or "."
        return Path(fallback) / "KelebekSinav" / "cache"


def announce_frontend_dir(root: Path) -> None:
    """Derlenmiş SPA'nın yolunu `KS_FRONTEND_DIR` ile Django'ya bildirir."""
    dist = root / "frontend" / "dist"
    if dist.is_dir():
        os.environ.setdefault(ENV_FRONTEND_DIR, str(dist))
    else:
        _warn(f"Arayüz dosyaları bulunamadı: {dist}")


def announce_weasyprint_dll_dirs(root: Path) -> None:
    """WeasyPrint'in arayacağı DLL dizinlerini bildirir (Windows)."""
    candidates = [root, root / "dll"]
    existing = [str(path) for path in candidates if path.is_dir()]
    if existing:
        os.environ.setdefault(ENV_WEASYPRINT_DLL, os.pathsep.join(existing))


def _ascii_base(cache_root: Path) -> Path | None:
    """fontconfig dosyalarının duracağı ASCII yollu, yazılabilir dizin.

    Önce kullanıcının önbellek dizini denenir. Windows kullanıcı adı Türkçe harf
    taşıyorsa o yol da ASCII değildir; bütün kullanıcılara açık olan ve adı her
    dilde ASCII kalan `%ProgramData%` / `%PUBLIC%` altına düşülür (oraya yalnız
    yazı tipi ve ayar dosyası yazılır, okul verisi yazılmaz).
    """
    candidates = [cache_root]
    for variable in ("PROGRAMDATA", "PUBLIC"):
        value = os.environ.get(variable)
        if value:
            candidates.append(Path(value) / "KelebekSinav" / "cache")
    for candidate in candidates:
        if not str(candidate).isascii():
            continue
        try:
            (candidate / "fontconfig").mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        return candidate
    return None


def _ascii_font_dir(font_dir: Path, base: Path) -> Path:
    """Gömülü yazı tiplerinin ASCII yolu; gerekiyorsa kopyalar (yalnız değişeni)."""
    if str(font_dir).isascii():
        return font_dir
    target_dir = base / "fonts"
    target_dir.mkdir(parents=True, exist_ok=True)
    for source in sorted(font_dir.glob("*.ttf")):
        target = target_dir / source.name
        if target.is_file() and filecmp.cmp(source, target, shallow=False):
            continue
        # Yarım kopya bırakılmaz: tam yazılır, sonra yerine konur.
        temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        shutil.copyfile(source, temp)
        temp.replace(target)
    return target_dir


def setup_fontconfig(root: Path, cache_root: Path) -> Path | None:
    """Gömülü fontları gösteren `fonts.conf`'u yazılabilir dizine üretir (Windows).

    Şablondaki `@FONT_DIR@` ve `@CACHE_DIR@` yer tutucuları doldurulur. Dosya
    her açılışta denetlenir: kurulum dizini değişmiş (taşınabilir zip başka
    bir klasöre açılmış) olabilir. Yazılan bütün yollar ASCII'dir (modül başlığı).
    """
    template = root / _FONTS_CONF_TEMPLATE
    if not template.is_file():
        _warn(f"Font yapılandırma şablonu bulunamadı: {template}")
        return None

    base = _ascii_base(cache_root)
    if base is None:
        _warn("Font yapılandırması için Türkçe harf içermeyen yazılabilir klasör bulunamadı.")
        return None
    try:
        font_dir = _ascii_font_dir(root / "fonts", base)
        content = template.read_text(encoding="utf-8")
        content = content.replace("@FONT_DIR@", escape(font_dir.as_posix()))
        content = content.replace("@CACHE_DIR@", escape((base / "fontconfig").as_posix()))
        target = base / _FONTS_CONF
        # Ortak dizinde dosyayı başka bir Windows kullanıcısı yazmış olabilir
        # (üzerine yazılamaz ama okunur): içerik aynıysa dokunulmaz.
        if not target.is_file() or target.read_text(encoding="utf-8") != content:
            target.write_text(content, encoding="utf-8")
    except OSError as error:
        _warn(f"Font yapılandırması yazılamadı: {error}")
        return None

    os.environ["FONTCONFIG_FILE"] = str(target)
    os.environ["FONTCONFIG_PATH"] = str(target.parent)
    return target


def setup() -> None:
    """Kancanın tüm adımları (test edilebilirlik için ayrı fonksiyon)."""
    root = _bundle_root()
    announce_frontend_dir(root)
    if sys.platform.startswith("win"):
        announce_weasyprint_dll_dirs(root)
        setup_fontconfig(root, _cache_root())


setup()
