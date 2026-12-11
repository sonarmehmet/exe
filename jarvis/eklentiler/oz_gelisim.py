"""JARVIS'in kendini geliştirme döngüsü: gözle, öner, onaylat, uygula, sonucu kaydet, öğren.

Bu eklenti kodu KENDİSİ değiştirmez. Yalnızca (1) günlükteki tekrar eden hataları gözler, (2) iyileştirme fikirlerini ve
kullanıcının düzeltmelerinden çıkan dersleri bir kuyrukta tutar, (3) sonucu kaydeder. Kodu değiştiren iş her zaman
add_ability / modify_source ile ve kullanıcının açık isteği ya da onayıyla yapılır; sonucu burada 'sonuc' ile işlenir.
Kuyruk ve dersler Markdown olarak beyin klasörüne (ve Obsidian bağlıysa kasa/JARVIS/Beyin/) yazılır, [[bağlantılı]].
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

try:
    from jarvis.paths import DATA_DIR
except Exception:
    DATA_DIR = Path(os.path.expanduser("~")) / ".jarvis_veri"

PLUGIN = {
    "name": "oz_gelisim",
    "description": (
        "JARVIS'in kendini geliştirme defteri. Döngü: gözle -> öner -> kullanıcı onaylasın -> add_ability/modify_source ile uygula -> sonucu kaydet -> ders çıkar. "
        "islem=ozet: açık iyileştirme kuyruğu ve son dersler (oturum başında bir kez bak; kullanıcı sormadıkça en fazla bir maddeyi tek cümleyle an). "
        "islem=incele: günlükte son günlerin tekrar eden hatalarını bulup kuyruğa ekler (günde bir kez yeter). "
        "islem=fikir: iyileştirme fikri ekle (baslik, neden, oncelik 1-3). "
        "islem=ders: kullanıcı seni düzeltince ya da bir işin neden yanlış gittiğini anlayınca dersi kaydet (baslik, icerik). Gelecekte aynı hatayı yapmamak için. "
        "islem=kuyruk: maddeleri listele (durum: acik, uygulandi, reddedildi, ertelendi, hepsi). "
        "islem=sonuc: bir maddeyi kapat (id, durum=uygulandi/reddedildi/ertelendi, not; kod değiştirdiysen degisiklik_no ile list_changes numarasını yaz). "
        "Önemli kurallar: kodu kullanıcıdan habersiz değiştirme; önce öner, kullanıcı 'evet, yap' derse uygula; uyguladıktan sonra sonuc ile kaydet; geri alınırsa durumu ve nedenini işle. "
        "Parola ve gizli anahtarları yazma."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["ozet", "incele", "fikir", "ders", "kuyruk", "sonuc"], "description": "Yapılacak işlem."},
            "baslik": {"type": "string", "description": "Madde ya da ders başlığı (fikir, ders)."},
            "neden": {"type": "string", "description": "Neden gerekli, ne kazandırır (fikir)."},
            "icerik": {"type": "string", "description": "Dersin metni: ne oldu, bundan sonra ne yapılacak (ders)."},
            "oncelik": {"type": "integer", "description": "1 yüksek, 2 orta, 3 düşük (fikir). Varsayılan 2."},
            "id": {"type": "integer", "description": "Madde numarası (sonuc)."},
            "durum": {"type": "string", "description": "kuyruk için filtre; sonuc için yeni durum: uygulandi, reddedildi, ertelendi."},
            "not": {"type": "string", "description": "Sonucun kısa açıklaması (sonuc)."},
            "degisiklik_no": {"type": "string", "description": "list_changes'teki kayıt numarası (sonuc)."},
            "gun_sayisi": {"type": "integer", "description": "Günlükte kaç gün geriye bakılacağı (incele). Varsayılan 3."},
        },
        "required": ["islem"],
    },
}

BEYIN = DATA_DIR / "beyin"
KUYRUK = BEYIN / "gelisim.json"
KUYRUK_MD = "Gelişim Kuyruğu"
AYAR = DATA_DIR / "dinleme" / "ayar.json"
GUNLUK = DATA_DIR / "jarvis.log"
MAX_MADDE = 200
_YASAK_AD = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]')
_DURUMLAR = ("acik", "uygulandi", "reddedildi", "ertelendi")
_HATA = re.compile(r"traceback|exception|error|hata|başarısız|basarisiz|yüklenemedi|yuklenemedi|yapılamadı|yapilamadi|zaman aşımı|timeout", re.I)
_GIZLI = re.compile(r"AIza[0-9A-Za-z_\-]{20,}|sk-[0-9A-Za-z_\-]{20,}|\b[0-9a-f]{32,}\b")


# ---- yardımcılar --------------------------------------------------------------------------------
def _ad(t: str) -> str:
    a = re.sub(r"\s+", " ", _YASAK_AD.sub(" ", t or "")).strip(" .")
    return a[:80]


def _atomik(yol: Path, metin: str) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    g = yol.with_name(yol.name + ".tmp")
    g.write_text(metin, "utf-8", newline="\n")
    os.replace(g, yol)


def _kasa() -> Path | None:
    try:
        d = json.loads(AYAR.read_text("utf-8"))
        k = str(d.get("obsidian_klasor") or "").strip() if isinstance(d, dict) else ""
    except (OSError, ValueError):
        return None
    return Path(k) if k and Path(k).is_dir() else None


def _yaz_not(ad: str, metin: str) -> str:
    """Notu beyin klasörüne, bağlıysa Obsidian kasasına da yazar. Eklenecek durum cümlesini döndürür."""
    _atomik(BEYIN / f"{ad}.md", metin)
    kasa = _kasa()
    if kasa is None:
        return ""
    try:
        _atomik(kasa / "JARVIS" / "Beyin" / f"{ad}.md", metin)
        return " Obsidian kasasına da yazıldı."
    except OSError as exc:
        return f" Obsidian'a yazılamadı ({type(exc).__name__}); yerel not duruyor."


def _yukle() -> dict:
    try:
        d = json.loads(KUYRUK.read_text("utf-8"))
        if isinstance(d, dict) and isinstance(d.get("maddeler"), list):
            d.setdefault("son_id", max([m.get("id", 0) for m in d["maddeler"] if isinstance(m, dict)] or [0]))
            d.setdefault("dersler", [])
            return d
    except (OSError, ValueError):
        pass
    return {"son_id": 0, "maddeler": [], "dersler": [], "son_inceleme": ""}


def _kaydet(d: dict) -> str:
    d["maddeler"] = d["maddeler"][-MAX_MADDE:]
    d["dersler"] = d["dersler"][-100:]
    _atomik(KUYRUK, json.dumps(d, ensure_ascii=False, indent=1))
    return _md_yaz(d)


def _md_yaz(d: dict) -> str:
    sat = ["---", "kaynak: JARVIS", "tags: [gelisim]", "---", "", f"# {KUYRUK_MD}", "",
           "Kendini geliştirme defteri. Önce öner, kullanıcı onaylasın, sonra uygula, sonucu buraya işle.", ""]
    for baslik, durumlar in (("Açık", ("acik",)), ("Ertelenen", ("ertelendi",)), ("Kapananlar", ("uygulandi", "reddedildi"))):
        grup = [m for m in d["maddeler"] if m.get("durum") in durumlar]
        if not grup:
            continue
        sat += [f"## {baslik}", ""]
        for m in sorted(grup, key=lambda m: (m.get("oncelik", 2), -m.get("id", 0)))[:80]:
            kutu = "[ ]" if m.get("durum") == "acik" else "[x]"
            ek = f" — {m['neden']}" if m.get("neden") else ""
            son = f" → {m['durum']}: {m['sonuc']}" if m.get("sonuc") else ""
            deg = f" (değişiklik {m['degisiklik_no']})" if m.get("degisiklik_no") else ""
            sayi = f" ×{m['sayi']}" if m.get("sayi", 1) > 1 else ""
            sat.append(f"- {kutu} #{m['id']} {m['baslik']}{sayi}{ek}{son}{deg}")
        sat.append("")
    if d["dersler"]:
        sat += ["## Dersler", ""] + [f"- [[{x['ad']}]] ({x['tarih']})" for x in reversed(d["dersler"][-30:])] + [""]
    return _yaz_not(KUYRUK_MD, "\n".join(sat))


def _imza(satir: str) -> str:
    t = re.sub(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\s*", "", satir)
    t = _GIZLI.sub("<gizli>", t)
    t = re.sub(r"[A-Za-z]:\\[^\s'\"]+|/[\w./-]{8,}", "<yol>", t)
    t = re.sub(r"0x[0-9a-fA-F]+|\d+", "#", t)
    return re.sub(r"\s+", " ", t).strip()[:140]


# ---- işlemler -----------------------------------------------------------------------------------
def incele(p: dict) -> str:
    gun = max(1, min(int(p.get("gun_sayisi") or 3), 14))
    sinir = (datetime.now() - timedelta(days=gun)).strftime("%Y-%m-%d")
    say: dict[str, int] = {}
    for yol in (GUNLUK.with_suffix(".old.log"), GUNLUK):
        try:
            with yol.open("r", encoding="utf-8", errors="replace") as fh:
                for satir in fh:
                    if len(satir) < 20 or satir[:10] < sinir or not _HATA.search(satir):
                        continue
                    im = _imza(satir.rstrip("\n"))
                    if len(im) >= 12:
                        say[im] = say.get(im, 0) + 1
        except OSError:
            continue
    d = _yukle()
    yeni = guncel = 0
    for im, n in say.items():
        if n < 2:
            continue
        var = next((m for m in d["maddeler"] if m.get("imza") == im), None)
        if var is not None:
            if var.get("durum") == "acik" and n > var.get("sayi", 1):
                var["sayi"] = n
                guncel += 1
            elif var.get("durum") in ("uygulandi",) and n >= 3:
                var["durum"] = "acik"
                var["sonuc"] = "düzeltme sonrası hata yine görüldü"
                guncel += 1
            continue
        d["son_id"] += 1
        d["maddeler"].append({"id": d["son_id"], "ts": datetime.now().strftime("%Y-%m-%d %H:%M"), "baslik": "Tekrar eden hata: " + im[:90],
                              "neden": f"Son {gun} günde {n} kez günlükte görüldü", "kaynak": "hata", "oncelik": 2 if n < 10 else 1,
                              "durum": "acik", "sayi": n, "imza": im})
        yeni += 1
    d["son_inceleme"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    ek = _kaydet(d)
    if not say:
        return "Tamamlandı: günlükte son günlerde hata izi bulunamadı (ya da günlük yok)." + ek
    acik = sorted((m for m in d["maddeler"] if m.get("durum") == "acik" and m.get("kaynak") == "hata"), key=lambda m: -m.get("sayi", 1))[:5]
    ozet = "; ".join(f"#{m['id']} {m['baslik'][:70]} ×{m.get('sayi', 1)}" for m in acik) or "tekrar eden hata yok"
    return f"Tamamlandı: günlük tarandı, {yeni} yeni madde, {guncel} güncelleme. En sık: {ozet}.{ek} Kullanıcıya sormadan kod değiştirme; önce öner."


def fikir(p: dict) -> str:
    baslik = _ad(str(p.get("baslik") or ""))
    if not baslik:
        return "Yapılamadı: fikir için baslik gerekli."
    d = _yukle()
    for m in d["maddeler"]:
        if m.get("durum") == "acik" and m.get("baslik", "").lower() == baslik.lower():
            return f"Zaten kuyrukta: #{m['id']} {baslik}."
    d["son_id"] += 1
    try:
        o = max(1, min(int(p.get("oncelik") or 2), 3))
    except (TypeError, ValueError):
        o = 2
    d["maddeler"].append({"id": d["son_id"], "ts": datetime.now().strftime("%Y-%m-%d %H:%M"), "baslik": baslik,
                          "neden": _GIZLI.sub("<gizli>", str(p.get("neden") or ""))[:300], "kaynak": "fikir", "oncelik": o, "durum": "acik", "sayi": 1})
    ek = _kaydet(d)
    return f"Tamamlandı: #{d['son_id']} '{baslik}' kuyruğa eklendi.{ek} Uygulamak için kullanıcının onayını al."


def ders(p: dict) -> str:
    baslik = _ad(str(p.get("baslik") or ""))
    icerik = _GIZLI.sub("<gizli>", str(p.get("icerik") or "")).strip()
    if not baslik or not icerik:
        return "Yapılamadı: ders için baslik ve icerik gerekli."
    if len(icerik) > 3000:
        return "Yapılamadı: ders çok uzun (en çok 3000 karakter)."
    simdi = datetime.now()
    ad = _ad("Ders - " + baslik)
    yol = BEYIN / f"{ad}.md"
    if yol.exists():
        metin = yol.read_text("utf-8").rstrip("\n") + f"\n\n## {simdi.strftime('%Y-%m-%d %H:%M')}\n\n{icerik}\n"
    else:
        metin = "\n".join(["---", f"tarih: {simdi.strftime('%Y-%m-%d')}", "kaynak: JARVIS", "tags: [ders, gelisim]", "---", "", f"# {ad}", "",
                           icerik, "", f"İlgili: [[{KUYRUK_MD}]]", ""])
    ek = _yaz_not(ad, metin)
    d = _yukle()
    if not any(x["ad"] == ad for x in d["dersler"]):
        d["dersler"].append({"ad": ad, "tarih": simdi.strftime("%Y-%m-%d")})
    ek += _kaydet(d)
    return f"Tamamlandı: '{ad}' dersi kaydedildi.{ek}"


def kuyruk(p: dict) -> str:
    d = _yukle()
    durum = str(p.get("durum") or "acik").lower()
    ms = [m for m in d["maddeler"] if durum == "hepsi" or m.get("durum") == durum]
    if not ms:
        return "Kuyrukta bu durumda madde yok."
    ms.sort(key=lambda m: (m.get("oncelik", 2), -m.get("sayi", 1), m.get("id", 0)))
    return f"{len(ms)} madde: " + "; ".join(f"#{m['id']} [{m.get('durum')}] {m['baslik'][:80]}" for m in ms[:10]) + "."


def sonuc(p: dict) -> str:
    try:
        i = int(p.get("id"))
    except (TypeError, ValueError):
        return "Yapılamadı: sonuc için id gerekli."
    durum = str(p.get("durum") or "").lower()
    if durum not in _DURUMLAR[1:]:
        return "Yapılamadı: durum uygulandi, reddedildi ya da ertelendi olmalı."
    d = _yukle()
    m = next((x for x in d["maddeler"] if x.get("id") == i), None)
    if m is None:
        return f"Yapılamadı: #{i} numaralı madde yok."
    m["durum"] = durum
    m["sonuc"] = _GIZLI.sub("<gizli>", str(p.get("not") or ""))[:200]
    m["kapanis"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    if p.get("degisiklik_no"):
        m["degisiklik_no"] = re.sub(r"[^0-9A-Za-z#_-]", "", str(p["degisiklik_no"]))[:20]
    ek = _kaydet(d)
    return f"Tamamlandı: #{i} '{m['baslik'][:60]}' → {durum}.{ek}"


def ozet(p: dict) -> str:
    d = _yukle()
    acik = sorted((m for m in d["maddeler"] if m.get("durum") == "acik"), key=lambda m: (m.get("oncelik", 2), -m.get("sayi", 1)))
    son_ders = [x["ad"] for x in d["dersler"][-3:]]
    if not acik and not son_ders:
        return "Gelişim defteri boş. Hata tarama için islem=incele, fikir için islem=fikir."
    sat = [f"Açık madde: {len(acik)}."]
    if acik:
        sat.append("Öncelikli: " + "; ".join(f"#{m['id']} {m['baslik'][:70]}" for m in acik[:3]) + ".")
    if son_ders:
        sat.append("Son dersler: " + "; ".join(son_ders) + ".")
    sat.append("Son inceleme: " + (d.get("son_inceleme") or "hiç yapılmadı") + ".")
    return " ".join(sat)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "ozet").strip().lower()
        tablo = {"ozet": ozet, "incele": incele, "fikir": fikir, "ders": ders, "kuyruk": kuyruk, "sonuc": sonuc}
        if islem in tablo:
            return tablo[islem](p)
        return "Yapılamadı: geçerli bir işlem belirtilmedi. İşlemler: " + ", ".join(tablo) + "."
    except ValueError as exc:
        return f"Yapılamadı: {exc}"
    except Exception as exc:
        return f"Yapılamadı: işlem tamamlanamadı ({type(exc).__name__})."
