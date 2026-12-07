"""JARVIS yetenek kayıt klasörü üretici.

Kullanım:
  python kayit_olustur.py plugins/dosya.py --istek "Kullanıcı isteği" --gerekce "Ne işe yarar"
  python kayit_olustur.py plugins/dosya.py --istek "..." --gerekce "..." --cikti degisiklikler

Ne yapar:
  - cikti klasöründeki son numarayı bulur, bir sonrakini verir (0008, 0009...)
  - NNNN-YYYYMMDD-HHMMSS-yetenek-ad/ klasörünü açar
  - aciklama.md, durum.json, fark.diff, sonraki/plugins/dosya.py dosyalarını yazar
  - GUNLUK.md'ye bir satır ekler
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

PLUGINS_YOLU = r"C:\Users\ZALMAN\AppData\Roaming\JARVIS V4\plugins"


def crlf(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\n", "\r\n")


def sonraki_no(cikti: Path) -> str:
    sayilar = [int(m.group(1)) for p in cikti.iterdir() if p.is_dir() and (m := re.match(r"^(\d{4})-", p.name))]
    return f"{(max(sayilar) + 1) if sayilar else 1:04d}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("plugin", help="Eklenti .py dosyası")
    ap.add_argument("--istek", required=True)
    ap.add_argument("--gerekce", required=True)
    ap.add_argument("--cikti", default="degisiklikler")
    ap.add_argument("--plugins-yolu", default=PLUGINS_YOLU)
    a = ap.parse_args()

    kaynak = Path(a.plugin)
    ham = kaynak.read_bytes()
    if b"\r" in ham:
        ham = ham.replace(b"\r\n", b"\n")
    ad = kaynak.stem
    cikti = Path(a.cikti)
    cikti.mkdir(parents=True, exist_ok=True)
    no = sonraki_no(cikti)
    simdi = datetime.now()
    ts = simdi.strftime("%Y-%m-%d %H:%M:%S")
    klasor = cikti / f"{no}-{simdi.strftime('%Y%m%d-%H%M%S')}-yetenek-{ad.replace('_', '-')}"
    (klasor / "sonraki" / "plugins").mkdir(parents=True)
    (klasor / "sonraki" / "plugins" / kaynak.name).write_bytes(ham)

    satirlar = ham.decode("utf-8").split("\n")
    if satirlar and satirlar[-1] == "":
        satirlar.pop()
    fark = f"--- /dev/null\n+++ sonraki/plugins/{kaynak.name}\n@@ -0,0 +1,{len(satirlar)} @@\n"
    fark += "".join("+" + s + "\n" for s in satirlar)
    (klasor / "fark.diff").write_bytes(crlf(fark).encode("utf-8"))

    yol = a.plugins_yolu.rstrip("\\") + "\\" + kaynak.name
    md = f"""# #{no} — yetenek: {ad}

- **Ne zaman:** {ts}
- **Tür:** yetenek
- **Kullanıcının isteği:** {a.istek}
- **Gerekçe:** {a.gerekce}

## Dosyalar
- `{yol}` (yeni dosya)

## Bu klasörde ne var
- `fark.diff`: satır satır ne değişti
- `onceki/`: değişmeden önceki dosyalar
- `sonraki/`: şimdiki dosyalar

## Bozulursa geri alma
`python -m jarvis.selfdev geri-al {no}` (ya da proje klasöründeki `geri_al.bat`).
Sorun çıkarsa JARVIS açılırken doğrulanmamış değişiklikleri kendisi de geri alır.
"""
    (klasor / "aciklama.md").write_bytes(crlf(md).encode("utf-8"))

    durum = {
        "id": no, "ts": ts, "kind": "yetenek", "title": f"yetenek: {ad}",
        "request": a.istek, "reason": a.gerekce, "status": "uygulandi", "verified": False, "boot": "",
        "files": [{"path": yol, "rel": f"plugins/{kaynak.name}", "existed": False,
                   "after": hashlib.sha256(ham).hexdigest()}],
        "tool": ad,
    }
    (klasor / "durum.json").write_bytes(crlf(json.dumps(durum, ensure_ascii=False, indent=1)).encode("utf-8"))

    gunluk = cikti / "GUNLUK.md"
    onceki = gunluk.read_bytes().decode("utf-8") if gunluk.exists() else ""
    if onceki and not onceki.endswith("\r\n"):
        onceki += "\r\n"
    satir = f'- [{ts}] #{no} yetenek: yetenek: {ad} — istek: "{a.istek}"\r\n'
    gunluk.write_bytes((onceki + satir).encode("utf-8"))

    print(f"Kayıt oluşturuldu: {klasor}")
    print(f"Eklentiyi şuraya da kopyala: {yol}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
