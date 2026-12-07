"""jarvis/ altındaki yalnız-.pyc modülleri geri derlemeden okumak ve yamalamak için araç.

Neden: Python 3.12 bayt kodunu güvenilir biçimde kaynağa çeviren açık araç yok (pycdc 47 modülün hiçbirini
çeviremedi, PyLingual da çoğunu bozuk bıraktı). Bu araç kaynağa çevirmeye çalışmaz; bunun yerine
  1) `dis`  : her .pyc'yi okunabilir bayt kodu dökümüne çevirir (modülü yeniden yazarken şartname olarak kullanılır),
  2) `bul`  : tüm .pyc'lerde bir metin arar (adres, mesaj, ad...),
  3) `yama` : yamalar.json'daki "şunu bununla değiştir" kurallarını .pyc içindeki metinlere uygular,
  4) `geri-al`: yamalanmış dosyaları yedekten geri koyar.

Python 3.12 ile çalıştırın (.pyc dosyalarının sürümü). Kullanım (proje kökünden):
    python tools/pyc_araclari.py dis
    python tools/pyc_araclari.py bul unlualp
    python tools/pyc_araclari.py yama --dry      # yalnızca ne değişeceğini göster
    python tools/pyc_araclari.py yama            # uygula (yedek: referans/pyc_yedek/)
    python tools/pyc_araclari.py geri-al
"""

from __future__ import annotations
import argparse
import dis
import importlib.util
import io
import json
import marshal
import shutil
import sys
from contextlib import redirect_stdout
from pathlib import Path
from types import CodeType

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "jarvis"
BACKUP = ROOT / "referans" / "pyc_yedek"
DIS_OUT = ROOT / "referans" / "disassembly"
RULES = Path(__file__).with_name("yamalar.json")


def pycs() -> list[Path]:
    return sorted(p for p in PKG.rglob("*.pyc") if "__pycache__" not in p.parts)


def load(path: Path) -> tuple[bytes, CodeType]:
    data = path.read_bytes()
    if data[:4] != importlib.util.MAGIC_NUMBER:
        sys.exit(f"{path.name}: bu Python sürümüyle uyumsuz (3.12 gerekir, siz {sys.version.split()[0]} kullanıyorsunuz).")
    return data[:16], marshal.loads(data[16:])


def walk_strings(code: CodeType):
    """(kod nesnesi yolu, metin) çiftleri: tüm iç içe fonksiyonlar dahil."""
    for const in code.co_consts:
        if isinstance(const, str):
            yield code.co_name, const
        elif isinstance(const, (tuple, frozenset)):
            for item in const:
                if isinstance(item, str):
                    yield code.co_name, item
        elif isinstance(const, CodeType):
            yield from walk_strings(const)


def cmd_dis(args) -> None:
    DIS_OUT.mkdir(parents=True, exist_ok=True)
    for p in pycs():
        _, code = load(p)
        buf = io.StringIO()
        with redirect_stdout(buf):
            dis.dis(code)
        name = ".".join(p.relative_to(PKG).with_suffix("").parts)
        doc = code.co_consts[0] if code.co_consts and isinstance(code.co_consts[0], str) else ""
        (DIS_OUT / f"{name}.txt").write_text(f"# {name}\n# {doc[:200]!r}\n\n{buf.getvalue()}", encoding="utf-8")
    print(f"{len(pycs())} modül döküldü: {DIS_OUT}")


def cmd_bul(args) -> None:
    needle = args.metin.lower()
    hits = 0
    for p in pycs():
        _, code = load(p)
        for where, s in walk_strings(code):
            if needle in s.lower():
                hits += 1
                i = s.lower().index(needle)
                print(f"{p.relative_to(PKG)} [{where}]: …{s[max(0, i - 40): i + len(needle) + 60]!r}")
    print(f"\n{hits} eşleşme")


def patch_code(code: CodeType, rules: list[dict], counter: dict) -> CodeType:
    new_consts = []
    for const in code.co_consts:
        if isinstance(const, str):
            for r in rules:
                if r["ara"] in const:
                    const = const.replace(r["ara"], r["yerine"])
                    counter[r["ara"]] = counter.get(r["ara"], 0) + 1
        elif isinstance(const, CodeType):
            const = patch_code(const, rules, counter)
        new_consts.append(const)
    return code.replace(co_consts=tuple(new_consts))


def cmd_yama(args) -> None:
    rules = json.loads(Path(args.yamalar).read_text(encoding="utf-8"))
    rules = [r for r in rules if r.get("ara") and "yerine" in r]
    if not rules:
        sys.exit("yamalar.json'da kural yok.")
    total = 0
    for p in pycs():
        mine = [r for r in rules if not r.get("dosya") or r["dosya"] in str(p.relative_to(PKG))]
        if not mine:
            continue
        header, code = load(p)
        counter: dict = {}
        new = patch_code(code, mine, counter)
        if not counter:
            continue
        total += sum(counter.values())
        print(f"{p.relative_to(PKG)}: " + ", ".join(f"{k!r} ×{v}" for k, v in counter.items()))
        if args.dry:
            continue
        backup = BACKUP / p.relative_to(PKG)
        if not backup.exists():  # ilk (özgün) hali bir kez yedeklenir
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, backup)
        blob = header + marshal.dumps(new)
        marshal.loads(blob[16:])  # geçerli mi
        p.write_bytes(blob)
    print(f"\n{total} değişiklik" + (" (deneme, hiçbir şey yazılmadı)" if args.dry else " uygulandı"))


def cmd_geri_al(args) -> None:
    n = 0
    for b in sorted(BACKUP.rglob("*.pyc")) if BACKUP.exists() else []:
        shutil.copy2(b, PKG / b.relative_to(BACKUP))
        n += 1
    print(f"{n} dosya yedekten geri konuldu")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="komut", required=True)
    sub.add_parser("dis").set_defaults(fn=cmd_dis)
    b = sub.add_parser("bul"); b.add_argument("metin"); b.set_defaults(fn=cmd_bul)
    y = sub.add_parser("yama"); y.add_argument("--dry", action="store_true")
    y.add_argument("--yamalar", default=str(RULES)); y.set_defaults(fn=cmd_yama)
    sub.add_parser("geri-al").set_defaults(fn=cmd_geri_al)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
