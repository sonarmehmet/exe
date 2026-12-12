"""JARVIS.exe'yi PyInstaller ile üretir (yalnızca Windows'ta çalıştırın).

Kullanım (proje kökünden):
    pip install -r requirements.txt pyinstaller
    python scripts/build_win.py

Çıktı: dist/JARVIS/JARVIS.exe   (--onefile ile: dist/JARVIS.exe)

Giriş noktası win_entry.py'dir; o da `python -m jarvis` ile aynı yolu (jarvis/__main__.py) çalıştırır.
Not: jarvis/ içindeki birçok modül yalnızca derlenmiş .pyc olarak durur (bkz. docs/MODULLER.md);
`--collect-submodules` bunları da pakete katar.
"""

from __future__ import annotations
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEP = os.pathsep  # PyInstaller --add-data ayracı: Windows'ta ';'

DATA_DIRS = [
    ("jarvis/ui/hud", "jarvis/ui/hud"),  # arayüz (html/js/css/ses efektleri)
    ("jarvis/ui/phone", "jarvis/ui/phone"),  # telefon arayüzü
    ("jarvis/prompts", "jarvis/prompts"),  # karakter talimatları
    ("jarvis/eklentiler", "jarvis/eklentiler"),  # paketle gelen eklentiler (.py olarak okunur)
]
HIDDEN = ["clr", "segno", "pypdfium2", "webview.platforms.winforms", "webview.platforms.edgechromium",
          "faster_whisper", "ctranslate2", "tokenizers", "onnxruntime", "av",
          "win32com", "win32com.client", "pythoncom", "pywintypes"]  # faster_whisper..av: arkada dinleme; win32com..: AutoCAD COM. Kurulu değilse atlanır


def main() -> int:
    ap = argparse.ArgumentParser(description="JARVIS.exe üretir")
    ap.add_argument("--onefile", action="store_true", help="tek dosyalık JARVIS.exe (açılışı daha yavaş)")
    opts = ap.parse_args()
    if sys.platform != "win32":
        print("Bu betik yalnızca Windows'ta JARVIS.exe üretir.", file=sys.stderr)
        return 1
    try:
        import PyInstaller.__main__ as pyi
    except ImportError:
        print("PyInstaller yok: pip install pyinstaller", file=sys.stderr)
        return 1
    args = [
        str(ROOT / "win_entry.py"),
        "--name", "JARVIS",
        "--windowed",  # konsol penceresi açma (günlük dosyaya yazılır)
        "--noconfirm",
        "--onefile" if opts.onefile else "--onedir",
        "--clean",
        "--paths", str(ROOT),
        "--collect-submodules", "jarvis",
        "--collect-submodules", "webview",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    for src, dst in DATA_DIRS:
        args += ["--add-data", f"{ROOT / src}{SEP}{dst}"]
    for name in HIDDEN:
        args += ["--hidden-import", name]
    pyi.run(args)
    exe = ROOT / "dist" / ("JARVIS.exe" if opts.onefile else "JARVIS/JARVIS.exe")
    print("Hazır:", exe)
    return 0


if __name__ == "__main__":
    sys.exit(main())
