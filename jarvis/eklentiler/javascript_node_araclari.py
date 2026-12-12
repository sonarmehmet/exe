"""JavaScript ve Node araçları: package.json üretimi, Node betik şablonları, npm komut önerisi, sözdizimi denetimi (S087). Kod çalıştırmaz."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

PLUGIN = {
    "name": "javascript_node_araclari",
    "description": (
        "Node.js projeleri için yardımcı; üretilen kodu ÇALIŞTIRMAZ. islem=package_json: ad, surum, aciklama, giris, tur (module ya da commonjs), betikler {ad: komut}, bagimliliklar {paket: sürüm} ve gelistirme_bagimliliklari ile package.json metni üretir; sürüm verilmeyen paket için 'latest' yazılır (sürümleri sen belirle). "
        "islem=betik: hazır Node betik şablonu üretir; tur: dosya_oku, dosya_yaz, cli_arguman, http_sunucu, fetch_json, csv_oku, json_duzenle, klasor_tara (ES modülü biçimi, node 18+). "
        "islem=npm_komut: yapmak istediğini (kur, dev_kur, kaldir, guncelle, calistir, baslat, test, eski_paketler, guvenlik, temiz_kur, global_kur, surum) paket adıyla birlikte npm komutuna çevirir ve açıklar. "
        "islem=sozdizimi_kontrol: JavaScript kod metninin ya da dosyanın sözdizimini node --check ile denetler (kod çalıştırılmaz; node kurulu olmalı). "
        "hedef verilirse package_json ve betik çıktısı o dosyaya yazılır, ama var olanın üzerine yazılmaz (uzerine_yaz true gerekir). "
        "Örnekler: 'package.json oluştur proje adı demo', 'dosya okuyan node betiği', 'dev bağımlılığı olarak eslint kur', 'bu JS kodunda sözdizimi hatası var mı'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["package_json", "betik", "npm_komut", "sozdizimi_kontrol"], "description": "Yapılacak işlem."},
            "ad": {"type": "string", "description": "Paket adı (küçük harf, rakam, tire)."},
            "surum": {"type": "string", "description": "Proje sürümü, varsayılan 1.0.0."},
            "aciklama": {"type": "string", "description": "Proje açıklaması."},
            "giris": {"type": "string", "description": "Giriş dosyası, varsayılan index.js."},
            "tur": {"type": "string", "description": "package_json için module/commonjs; betik için şablon adı; npm_komut için istek türü."},
            "betikler": {"type": "object", "description": "npm betikleri {ad: komut}."},
            "bagimliliklar": {"type": "object", "description": "{paket: sürüm}."},
            "gelistirme_bagimliliklari": {"type": "object", "description": "{paket: sürüm}."},
            "paket": {"type": "string", "description": "npm_komut için paket adı."},
            "kod": {"type": "string", "description": "sozdizimi_kontrol için JavaScript metni."},
            "dosya": {"type": "string", "description": "sozdizimi_kontrol için .js/.mjs/.cjs dosyası."},
            "hedef": {"type": "string", "description": "Çıktının yazılacağı dosya yolu."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan hedefin üzerine yaz."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_PAKET_AD = re.compile(r"^(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*$")
_SURUM = re.compile(r"^(?:latest|next|[\^~<>=\s\d.xX*|-]+(?:-[\w.]+)?|[\w./:#@-]+)$")


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _hedefe_yaz(p: dict, metin: str) -> str:
    h = str(p.get("hedef") or "").strip()
    if not h:
        return ""
    d = Path(h).expanduser()
    if d.exists() and not _bool(p.get("uzerine_yaz")):
        raise _Hata("Hedef dosya zaten var; üzerine yazmak için uzerine_yaz true ver; işlem yapılmadı.")
    if not d.parent.is_dir():
        raise _Hata("Hedef klasör yok; işlem yapılmadı.")
    d.write_text(metin, encoding="utf-8", newline="\n")
    return f"\nDosyaya yazıldı: {d.name}."


def _deps(v, ad):
    if v in (None, ""):
        return {}
    if not isinstance(v, dict):
        raise _Hata(f"{ad} {{paket: sürüm}} biçiminde bir nesne olmalı; işlem yapılmadı.")
    o = {}
    for k, s in v.items():
        k = str(k).strip()
        if not _PAKET_AD.fullmatch(k):
            raise _Hata(f"Paket adı geçersiz: {k[:40]}; işlem yapılmadı.")
        s = str(s or "latest").strip() or "latest"
        if not _SURUM.fullmatch(s) or re.search(r"[\r\n\"]", s):
            raise _Hata(f"'{k}' için sürüm geçersiz; işlem yapılmadı.")
        o[k] = s
    return dict(sorted(o.items()))


def _package_json(p: dict) -> str:
    ad = str(p.get("ad") or "").strip().lower()
    if not _PAKET_AD.fullmatch(ad) or len(ad) > 214:
        raise _Hata("Paket adı (ad) küçük harf, rakam, tire, nokta ve alt çizgiden oluşmalı; işlem yapılmadı.")
    sur = str(p.get("surum") or "1.0.0").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[\w.]+)?", sur):
        raise _Hata("Sürüm 1.0.0 biçiminde olmalı; işlem yapılmadı.")
    giris = str(p.get("giris") or "index.js").strip()
    if re.search(r"[\"\\\r\n]|\.\.", giris):
        raise _Hata("Giriş dosyası adı geçersiz; işlem yapılmadı.")
    tur = str(p.get("tur") or "module").lower()
    if tur not in ("module", "commonjs"):
        raise _Hata("tur module ya da commonjs olmalı; işlem yapılmadı.")
    bet = p.get("betikler")
    if bet in (None, ""):
        bet = {"start": f"node {giris}", "test": "node --test"}
    if not isinstance(bet, dict) or any(re.search(r"[\r\n]", str(v)) for v in bet.values()):
        raise _Hata("betikler {ad: komut} biçiminde olmalı; işlem yapılmadı.")
    o = {"name": ad, "version": sur, "description": str(p.get("aciklama") or "")[:300], "main": giris, "type": tur,
         "scripts": {str(k): str(v) for k, v in bet.items()}, "license": "UNLICENSED", "private": True}
    d = _deps(p.get("bagimliliklar"), "bagimliliklar")
    dd = _deps(p.get("gelistirme_bagimliliklari"), "gelistirme_bagimliliklari")
    if d:
        o["dependencies"] = d
    if dd:
        o["devDependencies"] = dd
    metin = json.dumps(o, ensure_ascii=False, indent=2) + "\n"
    ek = ""
    if any(v == "latest" for v in list(d.values()) + list(dd.values())):
        ek = "\nNot: 'latest' olan paketlerin sürümünü npm install sonrası package-lock.json ile sabitlemek iyi olur."
    return "package.json:\n" + metin + ek + _hedefe_yaz(p, metin)


_BETIK = {
    "dosya_oku": ("Dosya okuma", "import { readFile } from 'node:fs/promises';\n\nconst yol = process.argv[2];\nif (!yol) {\n  console.error('Kullanım: node betik.js <dosya>');\n  process.exit(1);\n}\ntry {\n  const metin = await readFile(yol, 'utf8');\n  console.log(`${metin.split('\\n').length} satır, ${metin.length} karakter`);\n} catch (e) {\n  console.error('Dosya okunamadı:', e.message);\n  process.exit(1);\n}\n"),
    "dosya_yaz": ("Dosya yazma (var olanı ezmez)", "import { writeFile } from 'node:fs/promises';\n\nconst yol = process.argv[2];\nconst icerik = process.argv.slice(3).join(' ');\nif (!yol) {\n  console.error('Kullanım: node betik.js <dosya> <metin>');\n  process.exit(1);\n}\ntry {\n  await writeFile(yol, icerik + '\\n', { encoding: 'utf8', flag: 'wx' });\n  console.log('Yazıldı:', yol);\n} catch (e) {\n  console.error(e.code === 'EEXIST' ? 'Dosya zaten var, yazılmadı.' : 'Yazılamadı: ' + e.message);\n  process.exit(1);\n}\n"),
    "cli_arguman": ("Komut satırı argümanları (node:util parseArgs)", "import { parseArgs } from 'node:util';\n\nconst { values, positionals } = parseArgs({\n  allowPositionals: true,\n  options: {\n    ad: { type: 'string', short: 'a', default: 'dünya' },\n    cikti: { type: 'string', short: 'o' },\n    ayrintili: { type: 'boolean', short: 'v', default: false },\n  },\n});\n\nif (values.ayrintili) console.log('Argümanlar:', values, positionals);\nconsole.log(`Merhaba ${values.ad}`);\n"),
    "http_sunucu": ("Basit HTTP sunucusu (yalnız yerel makineden erişilir)", "import { createServer } from 'node:http';\n\nconst PORT = Number(process.env.PORT) || 3000;\nconst sunucu = createServer((istek, yanit) => {\n  if (istek.method === 'GET' && istek.url === '/') {\n    yanit.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });\n    yanit.end(JSON.stringify({ durum: 'tamam', zaman: new Date().toISOString() }));\n    return;\n  }\n  yanit.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });\n  yanit.end('Bulunamadı');\n});\nsunucu.listen(PORT, '127.0.0.1', () => console.log(`http://127.0.0.1:${PORT}`));\n"),
    "fetch_json": ("JSON adresinden veri çekme (Node 18+ yerleşik fetch)", "const adres = process.argv[2];\nif (!adres) {\n  console.error('Kullanım: node betik.js <adres>');\n  process.exit(1);\n}\ntry {\n  const yanit = await fetch(adres, { signal: AbortSignal.timeout(15000) });\n  if (!yanit.ok) throw new Error(`HTTP ${yanit.status}`);\n  console.log(JSON.stringify(await yanit.json(), null, 2));\n} catch (e) {\n  console.error('İstek başarısız:', e.message);\n  process.exit(1);\n}\n"),
    "csv_oku": ("CSV okuma (noktalı virgül ayırıcı, bağımlılıksız)", "import { readFile } from 'node:fs/promises';\n\nconst yol = process.argv[2];\nconst metin = await readFile(yol, 'utf8');\nconst [baslik, ...satirlar] = metin.trim().split(/\\r?\\n/).map((s) => s.split(';'));\nconst kayitlar = satirlar.map((s) => Object.fromEntries(baslik.map((b, i) => [b, s[i]])));\nconsole.log(`${kayitlar.length} kayıt`);\nconsole.table(kayitlar.slice(0, 10));\n"),
    "json_duzenle": ("JSON dosyası okuyup alan ekleme (yeni dosyaya yazar)", "import { readFile, writeFile } from 'node:fs/promises';\n\nconst [giris, cikti] = process.argv.slice(2);\nif (!giris || !cikti) {\n  console.error('Kullanım: node betik.js <giris.json> <cikti.json>');\n  process.exit(1);\n}\nconst veri = JSON.parse(await readFile(giris, 'utf8'));\nveri.guncelleme = new Date().toISOString();\nawait writeFile(cikti, JSON.stringify(veri, null, 2) + '\\n', { encoding: 'utf8', flag: 'wx' });\nconsole.log('Yazıldı:', cikti);\n"),
    "klasor_tara": ("Klasörü tarayıp dosya boyutlarını listeleme", "import { readdir, stat } from 'node:fs/promises';\nimport { join } from 'node:path';\n\nasync function tara(klasor) {\n  const sonuc = [];\n  for (const ad of await readdir(klasor)) {\n    if (ad === 'node_modules' || ad.startsWith('.')) continue;\n    const yol = join(klasor, ad);\n    const s = await stat(yol);\n    if (s.isDirectory()) sonuc.push(...(await tara(yol)));\n    else sonuc.push({ yol, boyut: s.size });\n  }\n  return sonuc;\n}\n\nconst liste = await tara(process.argv[2] || '.');\nliste.sort((a, b) => b.boyut - a.boyut);\nconsole.log(liste.slice(0, 20));\n"),
}


def _betik(p: dict) -> str:
    t = str(p.get("tur") or "").strip().lower()
    if t not in _BETIK:
        raise _Hata("tur şunlardan biri olmalı: " + ", ".join(_BETIK) + ". İşlem yapılmadı.")
    ac, kod = _BETIK[t]
    return f"{ac} (dosya .mjs olsun ya da package.json içinde type module olsun):\n{kod}" + _hedefe_yaz(p, kod)


def _npm(p: dict) -> str:
    t = str(p.get("tur") or "").strip().lower()
    pk = str(p.get("paket") or "").strip()
    if pk and not re.fullmatch(r"(?:@[a-z0-9._-]+/)?[a-z0-9][a-z0-9._-]*(?:@[\w.^~<>=*-]+)?", pk):
        raise _Hata("Paket adı geçersiz; işlem yapılmadı.")
    gerek = {"kur", "dev_kur", "kaldir", "guncelle", "global_kur", "calistir"}
    if t in gerek and not pk and t not in ("guncelle", "kur"):
        raise _Hata("Bu istek için paket (paket) gerekli; işlem yapılmadı.")
    tablo = {
        "kur": (f"npm install {pk}".strip(), "Paketi bağımlılık olarak kurar ve package.json a yazar; paket verilmezse package.json daki hepsini kurar."),
        "dev_kur": (f"npm install --save-dev {pk}", "Yalnız geliştirme sırasında gereken paket (test, lint, derleyici) olarak kurar."),
        "kaldir": (f"npm uninstall {pk}", "Paketi kaldırır ve package.json dan siler."),
        "guncelle": (f"npm update {pk}".strip(), "Paketleri package.json daki sürüm aralığı içinde günceller; büyük sürüme atlamak için npm install paket@latest."),
        "calistir": (f"npm run {pk}", "package.json scripts bölümündeki betiği çalıştırır."),
        "baslat": ("npm start", "scripts.start betiğini çalıştırır."),
        "test": ("npm test", "scripts.test betiğini çalıştırır."),
        "eski_paketler": ("npm outdated", "Güncel sürümü olan paketleri gösterir."),
        "guvenlik": ("npm audit", "Bağımlılıklardaki bilinen güvenlik açıklarını raporlar; otomatik düzeltme npm audit fix (büyük sürüm atlamaz)."),
        "temiz_kur": ("npm ci", "package-lock.json a birebir uyarak temiz kurulum yapar (node_modules u siler); CI için uygundur."),
        "global_kur": (f"npm install -g {pk}", "Paketi tüm sistemde komut olarak kurar."),
        "surum": ("node --version && npm --version", "Kurulu Node ve npm sürümlerini gösterir."),
    }
    if t not in tablo:
        raise _Hata("tur şunlardan biri olmalı: " + ", ".join(tablo) + ". İşlem yapılmadı.")
    k, a = tablo[t]
    return f"{k}\n{a} Komut çalıştırılmadı; terminalde proje klasöründe sen çalıştır."


def _kontrol(p: dict) -> str:
    node = shutil.which("node")
    if not node:
        raise _Hata("node bulunamadı (nodejs.org); sözdizimi denetlenemedi.")
    if p.get("dosya"):
        d = Path(str(p["dosya"])).expanduser()
        if not d.is_file():
            raise _Hata("Dosya bulunamadı; işlem yapılmadı.")
        hedef, gecici = str(d), None
    else:
        k = str(p.get("kod") or "")
        if not k.strip():
            raise _Hata("Kod (kod) ya da dosya (dosya) gerekli; işlem yapılmadı.")
        if len(k) > 500000:
            raise _Hata("Kod çok uzun; işlem yapılmadı.")
        gecici = tempfile.mkdtemp(prefix="jarvis_js_")
        hedef = os.path.join(gecici, "kontrol.mjs" if re.search(r"^\s*(import|export)\s", k, re.M) or "await " in k else "kontrol.js")
        Path(hedef).write_text(k, encoding="utf-8")
    try:
        r = subprocess.run([node, "--check", hedef], capture_output=True, timeout=20)
    finally:
        if gecici:
            shutil.rmtree(gecici, ignore_errors=True)
    if r.returncode == 0:
        return "Sözdizimi geçerli (node --check). Kod çalıştırılmadı; mantık ve çalışma zamanı hataları denetlenmez."
    hata = r.stderr.decode("utf-8", errors="replace").splitlines()
    konum = next((s for s in hata if re.search(r":\d+$", s.strip())), "")
    ms = next((s for s in hata if "Error" in s), hata[0] if hata else "bilinmeyen hata")
    satir = re.search(r":(\d+)$", konum.strip())
    return "Sözdizimi hatası" + (f", satır {satir.group(1)}" if satir else "") + ": " + re.sub(r"[|#*\t]+", " ", ms)[:150]


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"package_json": _package_json, "betik": _betik, "npm_komut": _npm, "sozdizimi_kontrol": _kontrol}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: package_json, betik, npm_komut, sozdizimi_kontrol."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "Denetim zaman aşımına uğradı."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
