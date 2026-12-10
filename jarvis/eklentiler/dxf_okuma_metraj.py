"""DXF okuma ve metraj: katman bazında uzunluk, alan, daire ve blok (INSERT) sayımı; ASCII DXF, yalnızca standart kütüphane (S052)."""

from __future__ import annotations

import json
import math
from pathlib import Path

PLUGIN = {
    "name": "dxf_okuma_metraj",
    "description": (
        "ASCII DXF dosyasından metraj çıkarır; harici paket gerektirmez. "
        "islem=metraj: katman bazında çizgi, yay, polyline (açık ve kapalı) toplam uzunluğu, kapalı polyline alanı, daire sayısı ve blok yerleştirme (INSERT) sayısı. "
        "islem=katmanlar: katmanları ve eleman sayılarını listeler. islem=blok_sayimi: blok adına göre adet (dizilimli bloklar satır x sütun sayılır), isteğe bağlı katman filtresiyle. "
        "Örnekler: 'şu DXF dosyasının katman uzunlukları', 'BORU katmanındaki toplam uzunluk metre', 'armatür bloklarını say'. "
        "Dosya dosya_yolu ile verilir (ya da DXF metni dxf_metni ile). DXF birimsizdir: milimetre çiziminden metre almak için birim_carpan 0,001 ver; alan çarpan karesiyle ölçeklenir. "
        "Desteklenenler: LINE, ARC, CIRCLE, LWPOLYLINE, POLYLINE (bulge yaylı kenarlar dahil), INSERT, TEXT, MTEXT sayımı. Desteklenmeyenler: ikili DXF, SPLINE, ELLIPSE, HATCH, blok içindeki geometri, 3B yüzeyler; bunlar sayılır ama uzunluğa katılmaz ve çıktıda belirtilir. "
        "Sonuç metraj ön hesabıdır, kritik ihale metrajı CAD programında doğrulanmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["metraj", "katmanlar", "blok_sayimi"], "description": "Yapılacak iş."},
            "dosya_yolu": {"type": "string", "description": "Okunacak .dxf dosyasının yolu."},
            "dxf_metni": {"type": "string", "description": "Dosya yerine DXF metni."},
            "katman": {"type": "string", "description": "Yalnızca bu katmanı hesapla (büyük küçük harf duyarsız)."},
            "birim_carpan": {"type": "number", "description": "Uzunluk çarpanı (örn. mm'den m'ye 0,001). Alan bunun karesiyle çarpılır. Varsayılan 1."},
            "birim_adi": {"type": "string", "description": "Uzunluk birimi adı çıktıda yazılır (örn. m). Varsayılan: birim."},
        },
        "required": ["islem"],
    },
}

_INSUNITS = {0: "birimsiz", 1: "inç", 2: "fit", 3: "mil", 4: "mm", 5: "cm", 6: "metre", 7: "km", 8: "mikroinç", 9: "mil (1/1000 inç)", 10: "yarda", 14: "desimetre"}
_MAXBAYT = 80 * 1024 * 1024


class _Hata(Exception):
    pass


def _oku(p: dict) -> str:
    if p.get("dxf_metni"):
        return str(p["dxf_metni"])
    yol = str(p.get("dosya_yolu") or "").strip()
    if not yol:
        raise _Hata("dosya_yolu ya da dxf_metni gerekli; DXF okunamadı.")
    f = Path(yol)
    if not f.is_file():
        raise _Hata(f"Dosya bulunamadı: {yol}; DXF okunamadı.")
    if f.stat().st_size > _MAXBAYT:
        raise _Hata("Dosya 80 MB'tan büyük; DXF okunamadı.")
    ham = f.read_bytes()
    if ham[:18].startswith(b"AutoCAD Binary DXF"):
        raise _Hata("Bu ikili (binary) DXF; yalnızca ASCII DXF okunur. CAD programında ASCII DXF olarak kaydet. DXF okunamadı.")
    for kod in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return ham.decode(kod)
        except UnicodeDecodeError:
            continue
    raise _Hata("Dosya kodlaması çözülemedi; DXF okunamadı.")


def _cift(metin: str) -> list:
    satir = metin.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    for i in range(0, len(satir) - 1, 2):
        try:
            out.append((int(satir[i].strip()), satir[i + 1].strip()))
        except ValueError:
            raise _Hata(f"{i + 1}. satırda geçersiz grup kodu; dosya bozuk ya da DXF değil. DXF okunamadı.")
    return out


def _bolumler(cift: list) -> dict:
    b = {}
    i, n = 0, len(cift)
    while i < n:
        if cift[i] == (0, "SECTION") and i + 1 < n and cift[i + 1][0] == 2:
            ad = cift[i + 1][1].upper()
            j = i + 2
            while j < n and cift[j] != (0, "ENDSEC"):
                j += 1
            b[ad] = cift[i + 2:j]
            i = j
        i += 1
    return b


def _kayitlar(cift: list) -> list:
    kay, cur = [], None
    for k, v in cift:
        if k == 0:
            if cur is not None:
                kay.append(cur)
            cur = [(0, v.upper())]
        elif cur is not None:
            cur.append((k, v))
    if cur is not None:
        kay.append(cur)
    return kay


def _f(r, kod, varsayilan=0.0):
    for k, v in r:
        if k == kod:
            try:
                return float(v)
            except ValueError:
                return varsayilan
    return varsayilan


def _s(r, kod, varsayilan=""):
    for k, v in r:
        if k == kod:
            return v
    return varsayilan


def _seg(p1, p2, b):
    """(uzunluk, işaretli segment alanı) ; bulge b."""
    c = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if abs(b) < 1e-12 or c == 0:
        return c, 0.0
    th = 4.0 * math.atan(b)
    r = c / (2.0 * abs(math.sin(th / 2.0)))
    return r * abs(th), r * r / 2.0 * (th - math.sin(th))


def _poli(pts, kapali):
    """pts: [(x, y, bulge)] -> (uzunluk, alan veya None)."""
    n = len(pts)
    if n < 2:
        return 0.0, None
    uz = 0.0
    seg_alan = 0.0
    son = n if kapali else n - 1
    for i in range(son):
        a, b = pts[i], pts[(i + 1) % n]
        u, sa = _seg((a[0], a[1]), (b[0], b[1]), a[2])
        uz += u
        seg_alan += sa
    alan = None
    if kapali and n >= 2:
        s = 0.0
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            s += a[0] * b[1] - b[0] * a[1]
        alan = abs(s / 2.0 + seg_alan)
    return uz, alan


def _katman(d, ad):
    k = d.setdefault(ad, {"cizgi": 0, "yay": 0, "polyline": 0, "kapali": 0, "daire": 0, "yazi": 0, "blok": 0, "uzunluk": 0.0, "alan": 0.0, "daire_alan": 0.0, "blok_ad": {}, "diger": {}})
    return k


def _coz(metin: str) -> dict:
    cift = _cift(metin)
    if not cift or not any(c == (0, "SECTION") for c in cift):
        raise _Hata("DXF bölümleri bulunamadı; dosya DXF olmayabilir. DXF okunamadı.")
    bol = _bolumler(cift)
    if "ENTITIES" not in bol:
        raise _Hata("ENTITIES bölümü bulunamadı; çizimde eleman yok ya da dosya bozuk. DXF okunamadı.")
    birim = None
    h = bol.get("HEADER", [])
    for i, (k, v) in enumerate(h):
        if k == 9 and v == "$INSUNITS" and i + 1 < len(h):
            try:
                birim = int(h[i + 1][1])
            except ValueError:
                pass
    kat: dict = {}
    kay = _kayitlar(bol["ENTITIES"])
    i = 0
    while i < len(kay):
        r = kay[i]
        t = r[0][1]
        ad = _s(r, 8, "0")
        if t == "LINE":
            k = _katman(kat, ad)
            k["cizgi"] += 1
            k["uzunluk"] += math.dist((_f(r, 10), _f(r, 20), _f(r, 30)), (_f(r, 11), _f(r, 21), _f(r, 31)))
        elif t == "ARC":
            k = _katman(kat, ad)
            k["yay"] += 1
            dt = (_f(r, 51) - _f(r, 50)) % 360.0
            k["uzunluk"] += _f(r, 40) * math.radians(dt if dt else 360.0)
        elif t == "CIRCLE":
            k = _katman(kat, ad)
            k["daire"] += 1
            k["daire_alan"] += math.pi * _f(r, 40) ** 2
        elif t == "LWPOLYLINE":
            pts = []
            for kod, v in r:
                if kod == 10:
                    pts.append([float(v), 0.0, 0.0])
                elif kod == 20 and pts:
                    pts[-1][1] = float(v)
                elif kod == 42 and pts:
                    pts[-1][2] = float(v)
            kap = int(_f(r, 70)) & 1 == 1
            u, a = _poli([tuple(q) for q in pts], kap)
            k = _katman(kat, ad)
            k["polyline"] += 1
            k["uzunluk"] += u
            if kap and a is not None:
                k["kapali"] += 1
                k["alan"] += a
        elif t == "POLYLINE":
            fl = int(_f(r, 70))
            pts = []
            j = i + 1
            while j < len(kay) and kay[j][0][1] == "VERTEX":
                v = kay[j]
                if int(_f(v, 70)) & 16 == 0 or True:
                    pts.append((_f(v, 10), _f(v, 20), _f(v, 42)))
                j += 1
            if j < len(kay) and kay[j][0][1] == "SEQEND":
                j += 1
            k = _katman(kat, ad)
            if fl & (16 | 64):
                k["diger"]["3B ağ"] = k["diger"].get("3B ağ", 0) + 1
            else:
                kap = fl & 1 == 1
                u, a = _poli(pts, kap)
                k["polyline"] += 1
                k["uzunluk"] += u
                if kap and a is not None:
                    k["kapali"] += 1
                    k["alan"] += a
            i = j
            continue
        elif t == "INSERT":
            k = _katman(kat, ad)
            adet = max(1, int(_f(r, 70, 1))) * max(1, int(_f(r, 71, 1)))
            k["blok"] += adet
            bn = _s(r, 2, "?")
            k["blok_ad"][bn] = k["blok_ad"].get(bn, 0) + adet
        elif t in ("TEXT", "MTEXT"):
            _katman(kat, ad)["yazi"] += 1
        elif t in ("SPLINE", "ELLIPSE", "HATCH", "3DFACE", "SOLID", "DIMENSION", "LEADER"):
            k = _katman(kat, ad)
            k["diger"][t] = k["diger"].get(t, 0) + 1
        i += 1
    return {"kat": kat, "birim": birim}


def _fm(x: float, nd: int = 2) -> str:
    return f"{x:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _sec(kat: dict, filtre) -> dict:
    if not filtre:
        return kat
    f = str(filtre).strip().upper()
    s = {a: v for a, v in kat.items() if a.upper() == f}
    if not s:
        raise _Hata(f"'{filtre}' katmanı bulunamadı. Katmanlar: " + ", ".join(sorted(kat)) + ". Metraj çıkarılamadı.")
    return s


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem not in ("metraj", "katmanlar", "blok_sayimi"):
            return "Geçerli bir işlem belirlenemedi. İşlemler: metraj, katmanlar, blok_sayimi."
        try:
            c = float(str(p.get("birim_carpan") if p.get("birim_carpan") not in (None, "") else 1).replace(",", "."))
        except ValueError:
            raise _Hata("Birim çarpanı geçerli bir sayı olmalı; metraj çıkarılamadı.")
        if not (math.isfinite(c) and c > 0):
            raise _Hata("Birim çarpanı sıfırdan büyük olmalı; metraj çıkarılamadı.")
        bn = str(p.get("birim_adi") or "birim").strip()
        cs = f"{c:g}".replace(".", ",")
        sonuc = _coz(_oku(p))
        kat = _sec(sonuc["kat"], p.get("katman"))
        if not kat:
            return "Çizimin ENTITIES bölümünde okunabilir eleman yok."
        ub = _INSUNITS.get(sonuc["birim"]) if sonuc["birim"] is not None else None
        ub_not = f" Dosyanın kendi birim kodu: {ub}." if ub else ""
        diger = {}
        for v in kat.values():
            for a, n in v["diger"].items():
                diger[a] = diger.get(a, 0) + n
        dn = ("Uzunluğa ve alana katılmayan elemanlar: " + ", ".join(f"{a} {n}" for a, n in sorted(diger.items())) + ". ") if diger else ""
        if islem == "katmanlar":
            satir = [f"{a}: çizgi {v['cizgi']}, yay {v['yay']}, polyline {v['polyline']}, daire {v['daire']}, blok {v['blok']}, yazı {v['yazi']}" for a, v in sorted(kat.items())]
            return f"{len(kat)} katman. " + "; ".join(satir) + "." + ub_not
        if islem == "blok_sayimi":
            toplam: dict = {}
            for v in kat.values():
                for a, n in v["blok_ad"].items():
                    toplam[a] = toplam.get(a, 0) + n
            if not toplam:
                return "Seçilen kapsamda blok yerleştirmesi (INSERT) yok."
            sira = sorted(toplam.items(), key=lambda x: (-x[1], x[0]))
            return f"{len(toplam)} farklı blok, toplam {sum(toplam.values())} adet: " + "; ".join(f"{a} {n}" for a, n in sira) + ". Dizilimli bloklar satır x sütun olarak sayıldı, blok içindeki iç içe bloklar sayılmadı." + ub_not
        satir = []
        T = {"u": 0.0, "a": 0.0, "d": 0}
        for a, v in sorted(kat.items()):
            u = v["uzunluk"] * c
            al = v["alan"] * c * c
            T["u"] += u
            T["a"] += al
            T["d"] += v["daire"]
            parca = [f"uzunluk {_fm(u)} {bn}"]
            if v["kapali"]:
                parca.append(f"kapalı polyline {v['kapali']} adet, alan {_fm(al)} {bn}2")
            if v["daire"]:
                parca.append(f"daire {v['daire']} adet, toplam daire alanı {_fm(v['daire_alan'] * c * c)} {bn}2")
            if v["blok"]:
                parca.append("blok " + ", ".join(f"{k} {n}" for k, n in sorted(v["blok_ad"].items())))
            if v["yazi"]:
                parca.append(f"yazı {v['yazi']}")
            if len(parca) == 1 and v["uzunluk"] == 0:
                continue
            satir.append(f"{a}: " + ", ".join(parca))
        ek = f" Toplam uzunluk {_fm(T['u'])} {bn}, kapalı polyline alanı {_fm(T['a'])} {bn}2." if len(kat) > 1 else ""
        return (f"{len(kat)} katman. " + "; ".join(satir) + "." + ek + f" Çarpan {cs}.{ub_not} {dn}"
                "Uzunluk çizgi, yay ve polyline (kapalı olanların çevresi dahil) toplamıdır; bloklar içindeki geometri sayılmaz. Üst üste çizilen çift elemanlar iki kez sayılır. Ön metrajdır, CAD'de doğrula.").replace("  ", " ")
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
