"""Yapılacaklar, takvim notları ve günlük ajanda: kalıcı liste, tarih/saat, öncelik, etiket, tamamlama (S070). Bildirim için gorev_zamanlayici kullanılır."""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
from pathlib import Path

PLUGIN = {
    "name": "hatirlatici_ajanda",
    "description": (
        "Kişisel yapılacaklar listesi, takvim notları ve günlük ajanda (kalıcı kayıt). "
        "islem=ekle: baslik, isteğe bağlı tarih (bugün, yarın, haftaya, pazartesi, 25.12.2026, 2026-12-25, +3 gün), saat (14:30), tur (gorev, etkinlik, not), oncelik (yuksek, orta, dusuk), etiket. "
        "islem=listele: durum (acik, tamam, hepsi), kapsam (bugun, yarin, hafta, gecikmis, tarihsiz, ya da tarih), etiket, ara ile süzer; tarihe, saate ve önceliğe göre sıralı verir. "
        "islem=ajanda: bir günün (varsayılan bugün) saatli etkinlikleri, görevleri, notları ve gecikmiş açık işleri. "
        "islem=tamamla, geri_ac, sil, guncelle (id ile; baslik, tarih, saat, oncelik, etiket değişir). islem=temizle_tamamlanan: tamamlanmış kayıtları siler (onay: true gerekir). "
        "Örnekler: 'yarın 14:30 diş randevusu etkinlik ekle', 'yapılacaklara fatura öde ekle yüksek öncelik', 'bugünkü ajandam', 'gecikmiş işlerim', '3 numaralıyı tamamla', 'bugün için not: toplantıda bütçe konuşulacak'. "
        "Bu eklenti hatırlatma sesi ya da bildirim üretmez; zamanı gelince uyarı için gorev_zamanlayici ile ayrıca rutin kur. Kayıtlar yalnızca bu bilgisayardaki asistan veri klasöründe tutulur."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["ekle", "listele", "ajanda", "tamamla", "geri_ac", "sil", "guncelle", "temizle_tamamlanan"], "description": "Yapılacak işlem."},
            "baslik": {"type": "string", "description": "Kayıt metni."},
            "tarih": {"type": "string", "description": "Tarih: bugün, yarın, haftaya, gün adı, GG.AA.YYYY, YYYY-AA-GG, +N gün."},
            "saat": {"type": "string", "description": "Saat SS:DD."},
            "tur": {"type": "string", "enum": ["gorev", "etkinlik", "not"], "description": "Kayıt türü. Varsayılan gorev."},
            "oncelik": {"type": "string", "enum": ["yuksek", "orta", "dusuk"], "description": "Öncelik. Varsayılan orta."},
            "etiket": {"type": "string", "description": "Kısa etiket, ör. iş, ev, fatura."},
            "id": {"type": "number", "description": "Kayıt numarası (tamamla, geri_ac, sil, guncelle)."},
            "durum": {"type": "string", "enum": ["acik", "tamam", "hepsi"], "description": "listele durum süzgeci. Varsayılan acik."},
            "kapsam": {"type": "string", "description": "listele: bugun, yarin, hafta, gecikmis, tarihsiz ya da bir tarih."},
            "ara": {"type": "string", "description": "Başlıkta aranacak sözcük."},
            "onay": {"type": "boolean", "description": "Toplu silme için onay."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


MAKS_KAYIT = 5000
_GUNLER = {"pazartesi": 0, "sali": 1, "çarşamba": 2, "carsamba": 2, "persembe": 3, "cuma": 4, "cumartesi": 5, "pazar": 6, "salı": 1, "perşembe": 3}
_ONCELIK = {"yuksek": 0, "orta": 1, "dusuk": 2}
_TUR = {"gorev": "görev", "etkinlik": "etkinlik", "not": "not"}


def _veri_dizini() -> Path:
    try:
        from jarvis import paths

        return Path(paths.DATA_DIR)
    except Exception:
        return Path(os.environ.get("JARVIS_DATA_DIR") or (Path.home() / ".jarvis_veri"))


def _dosya() -> Path:
    return _veri_dizini() / "ajanda.json"


def _yukle() -> dict:
    try:
        d = json.loads(_dosya().read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("kayitlar"), list):
            return d
    except (OSError, ValueError):
        pass
    return {"son_id": 0, "kayitlar": []}


def _kaydet(d: dict) -> None:
    y = _dosya()
    y.parent.mkdir(parents=True, exist_ok=True)
    g = y.with_name(y.name + ".kismi")
    g.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    os.replace(g, y)


def _bugun(p: dict) -> _dt.date:
    b = p.get("bugun")  # yalnız sınama için
    if b:
        try:
            return _dt.date.fromisoformat(str(b))
        except ValueError:
            pass
    return _dt.date.today()


def _norm(s) -> str:
    return str(s or "").strip().lower().replace("İ", "i").replace("ı", "i").replace("ş", "s").replace("ğ", "g").replace("ü", "u").replace("ö", "o").replace("ç", "c")


def _tarih(s, bugun: _dt.date, etiket="Tarih"):
    if s in (None, ""):
        return None
    t = _norm(s)
    if t in ("bugun", "bu gun"):
        return bugun
    if t in ("yarin",):
        return bugun + _dt.timedelta(days=1)
    if t in ("ertesi gun", "obur gun"):
        return bugun + _dt.timedelta(days=2)
    if t in ("haftaya", "gelecek hafta"):
        return bugun + _dt.timedelta(days=7)
    m = re.fullmatch(r"\+(\d{1,4})\s*(gun)?", t)
    if m:
        return bugun + _dt.timedelta(days=int(m.group(1)))
    if t in {_norm(k) for k in _GUNLER}:
        hd = next(v for k, v in _GUNLER.items() if _norm(k) == t)
        fark = (hd - bugun.weekday()) % 7 or 7
        return bugun + _dt.timedelta(days=fark)
    try:
        if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", t):
            y, a, g = (int(x) for x in t.split("-"))
            return _dt.date(y, a, g)
        m = re.fullmatch(r"(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?", t)
        if m:
            g, a = int(m.group(1)), int(m.group(2))
            y = int(m.group(3)) if m.group(3) else bugun.year
            if y < 100:
                y += 2000
            d = _dt.date(y, a, g)
            if not m.group(3) and d < bugun:
                d = _dt.date(y + 1, a, g)
            return d
    except ValueError:
        pass
    raise _Hata(f"{etiket} anlaşılamadı (bugün, yarın, haftaya, gün adı, 25.12.2026, 2026-12-25 ya da +3 gün yaz); işlem yapılmadı.")


def _saat(s):
    if s in (None, ""):
        return None
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", str(s).strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise _Hata("Saat SS:DD biçiminde (ör. 14:30) olmalı; işlem yapılmadı.")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _t(v, n=120) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v or "")).strip()[:n]


def _oncelik(v):
    o = _norm(v) or "orta"
    if o not in _ONCELIK:
        raise _Hata("Öncelik yuksek, orta ya da dusuk olmalı; işlem yapılmadı.")
    return o


def _tur(v):
    o = _norm(v) or "gorev"
    if o not in _TUR:
        raise _Hata("Tür gorev, etkinlik ya da not olmalı; işlem yapılmadı.")
    return o


def _tr(d: _dt.date) -> str:
    gun = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"][d.weekday()]
    return f"{d.strftime('%d.%m.%Y')} {gun}"


def _satir(k: dict, bugun: _dt.date) -> str:
    s = f"{k['id']}. "
    if k["tur"] == "etkinlik":
        s += "[etkinlik] "
    elif k["tur"] == "not":
        s += "[not] "
    s += k["baslik"]
    if k.get("tarih"):
        d = _dt.date.fromisoformat(k["tarih"])
        s += f" ({_tr(d)}" + (f" {k['saat']}" if k.get("saat") else "") + ")"
    elif k.get("saat"):
        s += f" (saat {k['saat']})"
    if k["oncelik"] != "orta":
        s += f", öncelik {'yüksek' if k['oncelik'] == 'yuksek' else 'düşük'}"
    if k.get("etiket"):
        s += f", etiket {k['etiket']}"
    if k["tur"] == "gorev":
        if k["durum"] == "tamam":
            s += ", tamamlandı"
        elif k.get("tarih") and _dt.date.fromisoformat(k["tarih"]) < bugun:
            s += f", {(bugun - _dt.date.fromisoformat(k['tarih'])).days} gün gecikmiş"
    return s


def _anahtar(k):
    return (k.get("tarih") or "9999-12-31", k.get("saat") or "99:99", _ONCELIK.get(k["oncelik"], 1), k["id"])


def _bul(d: dict, p: dict):
    try:
        i = int(float(str(p.get("id")).replace(",", ".")))
    except (TypeError, ValueError):
        raise _Hata("Kayıt numarası (id) gerekli; işlem yapılmadı.")
    for k in d["kayitlar"]:
        if k["id"] == i:
            return k
    raise _Hata(f"{i} numaralı kayıt bulunamadı; işlem yapılmadı.")


def _ekle(p: dict) -> str:
    bugun = _bugun(p)
    baslik = _t(p.get("baslik"), 200)
    if not baslik:
        raise _Hata("Kayıt metni (baslik) gerekli; işlem yapılmadı.")
    tur = _tur(p.get("tur"))
    tarih = _tarih(p.get("tarih"), bugun)
    saat = _saat(p.get("saat"))
    if tur == "etkinlik" and tarih is None:
        raise _Hata("Etkinlik için tarih gerekli; işlem yapılmadı.")
    if saat and tarih is None:
        tarih = bugun
    d = _yukle()
    if len(d["kayitlar"]) >= MAKS_KAYIT:
        raise _Hata(f"Kayıt sınırına ({MAKS_KAYIT}) ulaşıldı; tamamlananları temizle; işlem yapılmadı.")
    d["son_id"] = int(d.get("son_id", 0)) + 1
    k = {"id": d["son_id"], "baslik": baslik, "tur": tur, "tarih": tarih.isoformat() if tarih else None, "saat": saat, "oncelik": _oncelik(p.get("oncelik")),
         "etiket": _t(p.get("etiket"), 30) or None, "durum": "acik", "olusturma": _dt.datetime.now().strftime("%Y-%m-%d %H:%M")}
    d["kayitlar"].append(k)
    _kaydet(d)
    ek = ""
    if tarih and saat and tur != "not":
        ek = " Zamanı gelince uyarı için gorev_zamanlayici ile ayrıca hatırlatma kurabilirsin."
    return f"Eklendi: {_satir(k, bugun)}." + ek


def _suz(d: dict, p: dict, bugun: _dt.date):
    durum = _norm(p.get("durum")) or "acik"
    if durum not in ("acik", "tamam", "hepsi"):
        raise _Hata("Durum acik, tamam ya da hepsi olmalı; işlem yapılmadı.")
    kap = _norm(p.get("kapsam"))
    et = _norm(p.get("etiket"))
    ara = _norm(p.get("ara"))
    sonuc = []
    hafta_bas, hafta_son = bugun, bugun + _dt.timedelta(days=6)
    hedef = None
    if kap and kap not in ("bugun", "yarin", "hafta", "gecikmis", "tarihsiz", "hepsi"):
        hedef = _tarih(p.get("kapsam"), bugun, "Kapsam")
    for k in d["kayitlar"]:
        if durum == "acik" and k["durum"] != "acik":
            continue
        if durum == "tamam" and k["durum"] != "tamam":
            continue
        td = _dt.date.fromisoformat(k["tarih"]) if k.get("tarih") else None
        if kap == "bugun" and td != bugun:
            continue
        if kap == "yarin" and td != bugun + _dt.timedelta(days=1):
            continue
        if kap == "hafta" and not (td and hafta_bas <= td <= hafta_son):
            continue
        if kap == "gecikmis" and not (td and td < bugun and k["durum"] == "acik" and k["tur"] == "gorev"):
            continue
        if kap == "tarihsiz" and td is not None:
            continue
        if hedef is not None and td != hedef:
            continue
        if et and _norm(k.get("etiket")) != et:
            continue
        if ara and ara not in _norm(k["baslik"]):
            continue
        sonuc.append(k)
    return sorted(sonuc, key=_anahtar)


def _listele(p: dict) -> str:
    bugun = _bugun(p)
    d = _yukle()
    s = _suz(d, p, bugun)
    if not s:
        return "Eşleşen kayıt yok."
    lim = 40
    gor = [_satir(k, bugun) for k in s[:lim]]
    return f"{len(s)} kayıt:\n" + "\n".join(gor) + (f"\n(İlk {lim} kayıt gösterildi.)" if len(s) > lim else "")


def _ajanda(p: dict) -> str:
    bugun = _bugun(p)
    gun = _tarih(p.get("tarih"), bugun) or bugun
    d = _yukle()
    gunluk = [k for k in d["kayitlar"] if k.get("tarih") == gun.isoformat() and k["durum"] == "acik"]
    sat = sorted([k for k in gunluk if k.get("saat")], key=lambda k: k["saat"])
    saatsiz = sorted([k for k in gunluk if not k.get("saat")], key=_anahtar)
    gec = sorted([k for k in d["kayitlar"] if k["tur"] == "gorev" and k["durum"] == "acik" and k.get("tarih") and _dt.date.fromisoformat(k["tarih"]) < gun], key=_anahtar) if gun == bugun else []
    cikti = [f"Ajanda {_tr(gun)}:"]
    if sat:
        cikti.append("Saatli: " + "; ".join(f"{k['saat']} {_satir(k, bugun)}" for k in sat))
    if saatsiz:
        cikti.append("Gün içi: " + "; ".join(_satir(k, bugun) for k in saatsiz))
    if gec:
        cikti.append(f"Gecikmiş {len(gec)} açık görev: " + "; ".join(_satir(k, bugun) for k in gec[:10]))
    if len(cikti) == 1:
        cikti.append("Bu gün için kayıt yok.")
    return "\n".join(cikti)


def _tamamla(p: dict, geri=False) -> str:
    d = _yukle()
    k = _bul(d, p)
    k["durum"] = "acik" if geri else "tamam"
    _kaydet(d)
    return ("Yeniden açıldı: " if geri else "Tamamlandı: ") + _satir(k, _bugun(p)) + "."


def _sil(p: dict) -> str:
    d = _yukle()
    k = _bul(d, p)
    d["kayitlar"] = [x for x in d["kayitlar"] if x["id"] != k["id"]]
    _kaydet(d)
    return f"Silindi: {k['id']}. {k['baslik']}."


def _guncelle(p: dict) -> str:
    bugun = _bugun(p)
    d = _yukle()
    k = _bul(d, p)
    degisen = []
    if p.get("baslik") not in (None, ""):
        k["baslik"] = _t(p.get("baslik"), 200)
        degisen.append("başlık")
    if p.get("tarih") not in (None, ""):
        k["tarih"] = _tarih(p.get("tarih"), bugun).isoformat()
        degisen.append("tarih")
    if p.get("saat") not in (None, ""):
        k["saat"] = _saat(p.get("saat"))
        if not k.get("tarih"):
            k["tarih"] = bugun.isoformat()
        degisen.append("saat")
    if p.get("oncelik") not in (None, ""):
        k["oncelik"] = _oncelik(p.get("oncelik"))
        degisen.append("öncelik")
    if p.get("etiket") not in (None, ""):
        k["etiket"] = _t(p.get("etiket"), 30) or None
        degisen.append("etiket")
    if not degisen:
        raise _Hata("Değiştirilecek alan (baslik, tarih, saat, oncelik, etiket) verilmedi; işlem yapılmadı.")
    _kaydet(d)
    return f"Güncellendi ({', '.join(degisen)}): {_satir(k, bugun)}."


def _temizle(p: dict) -> str:
    d = _yukle()
    tam = [k for k in d["kayitlar"] if k["durum"] == "tamam"]
    if not tam:
        return "Tamamlanmış kayıt yok."
    if not (p.get("onay") is True or str(p.get("onay")).strip().lower() in ("true", "evet", "1")):
        return f"{len(tam)} tamamlanmış kayıt silinecek. Onaylıyorsan onay true ile tekrar iste; şimdilik hiçbir şey silinmedi."
    d["kayitlar"] = [k for k in d["kayitlar"] if k["durum"] != "tamam"]
    _kaydet(d)
    return f"{len(tam)} tamamlanmış kayıt silindi."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"ekle": _ekle, "listele": _listele, "ajanda": _ajanda, "tamamla": _tamamla, "geri_ac": lambda q: _tamamla(q, True), "sil": _sil, "guncelle": _guncelle, "temizle_tamamlanan": _temizle}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: ekle, listele, ajanda, tamamla, geri_ac, sil, guncelle, temizle_tamamlanan."
        return fn(p)
    except _Hata as e:
        return str(e)
    except OSError as exc:
        return f"Kayıt dosyası işlenemedi: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
