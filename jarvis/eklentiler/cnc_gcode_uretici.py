"""CNC G-kod üretimi ve kontrolü: delik delme, dikdörtgen cep, kontur (S039)."""

from __future__ import annotations

import json
import math
import re

PLUGIN = {
    "name": "cnc_gcode_uretici",
    "description": (
        "CNC freze için genel (Fanuc/Mach3/LinuxCNC tarzı) G-kod üretir ve kontrol eder. "
        "islem=delik: verilen X,Y noktalarında delme, gagalı (G83) ya da düz (G81) çevrim. "
        "islem=cep: dikdörtgen cep, kademeli derinlik, zikzak tarama ve son kontur paso. "
        "islem=kontur: verilen noktaları izleyen kontur, kademeli derinlik, isteğe bağlı kapalı kontur ve G41/G42 kompanzasyon. "
        "islem=kontrol: verilen G-kod metnini tarar (birim, devir, ilerleme, program sonu, hızlı harekette malzemeye dalma), koordinat sınırlarını ve tahmini kesme süresini verir. "
        "Örnekler: '(10,10) ve (50,10) noktalarına 8 mm delik, derinlik 15', '40x30 cep, derinlik 6, 8 mm freze', 'bu G-kodu kontrol et'. "
        "Kesme hızı, ilerleme, devir ve paso derinliği malzeme ve takıma bağlıdır, sen ver; uydurmam. "
        "Varsayılanlar çıktıda yazar: milimetre, mutlak koordinat, Z üstü 0, güvenli yükseklik 5 mm, yaklaşma yüksekliği (R) 2 mm. "
        "Üretilen kod genel bir dildir; makinenin post-prosesörüne ve kontrol birimine göre ve simülasyonda doğrulanmadan tezgaha verilmemelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["delik", "cep", "kontur", "kontrol"], "description": "Yapılacak iş."},
            "noktalar": {"type": "array", "description": "Delik noktaları ya da kontur köşeleri: [{x,y}], mm.", "items": {"type": "object"}},
            "derinlik_mm": {"type": "number", "description": "Toplam derinlik, mm (pozitif, malzeme üstünden aşağı)."},
            "paso_mm": {"type": "number", "description": "Paso (gaga) derinliği, mm. Verilmezse delikte tek seferde, cep ve konturda tek pasoda."},
            "ilerleme_mm_dk": {"type": "number", "description": "Kesme ilerlemesi, mm/dk."},
            "dalma_ilerleme_mm_dk": {"type": "number", "description": "Dalma ilerlemesi, mm/dk. Verilmezse kesme ilerlemesinin yarısı."},
            "devir": {"type": "number", "description": "Mil devri, dev/dk."},
            "takim_capi_mm": {"type": "number", "description": "Takım çapı, mm (cep ve kontur için)."},
            "guvenli_z_mm": {"type": "number", "description": "Güvenli (hızlı hareket) yüksekliği Z, mm. Varsayılan 5."},
            "yaklasma_z_mm": {"type": "number", "description": "Delme çevriminde R düzlemi Z, mm. Varsayılan 2."},
            "cep_x_mm": {"type": "number", "description": "Cep sol alt köşe X."},
            "cep_y_mm": {"type": "number", "description": "Cep sol alt köşe Y."},
            "cep_genislik_mm": {"type": "number", "description": "Cep X yönü boyu."},
            "cep_yukseklik_mm": {"type": "number", "description": "Cep Y yönü boyu."},
            "yanal_adim_mm": {"type": "number", "description": "Tarama yanal adımı, mm. Varsayılan takım çapının yarısı."},
            "kapali": {"type": "boolean", "description": "Kontur kapalı mı (son noktadan ilke dönülür)."},
            "kompanzasyon": {"type": "string", "enum": ["yok", "sol", "sag"], "description": "Kontur takım yarıçapı kompanzasyonu G41 (sol) ya da G42 (sağ). Varsayılan yok: noktalar takım merkezi yoludur."},
            "gcode": {"type": "string", "description": "Kontrol edilecek G-kod metni."},
            "hizli_mm_dk": {"type": "number", "description": "Süre tahmini için hızlı hareket hızı, mm/dk (verilmezse hızlılar sürede sayılmaz)."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _n(p: dict, ad: str, etiket: str, *, zorunlu: bool = False, varsayilan=None, alt=None, ust=None):
    v = p.get(ad)
    if v is None or (isinstance(v, str) and not v.strip()):
        if zorunlu:
            raise _Hata(f"{etiket} gerekli; hesap yapılamadı.")
        return varsayilan
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if not math.isfinite(x):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if (alt is not None and x <= alt) or (ust is not None and x > ust):
        raise _Hata(f"{etiket} {alt} değerinden büyük ve en çok {ust} olmalı; hesap yapılamadı.")
    return x


def _v(x: float) -> str:
    s = f"{x:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _tr(x: float, nd: int = 1) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _noktalar(p: dict, en_az: int) -> list:
    v = p.get("noktalar")
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata("Noktalar geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list) or len(v) < en_az:
        raise _Hata(f"En az {en_az} nokta gerekli ({{x, y}} listesi); hesap yapılamadı.")
    out = []
    for i, d in enumerate(v, 1):
        if isinstance(d, (list, tuple)) and len(d) == 2:
            d = {"x": d[0], "y": d[1]}
        if not isinstance(d, dict):
            raise _Hata(f"{i}. nokta geçersiz; hesap yapılamadı.")
        out.append((_n(d, "x", f"{i}. nokta X", zorunlu=True), _n(d, "y", f"{i}. nokta Y", zorunlu=True)))
    return out


def _ortak(p: dict) -> dict:
    return {
        "f": _n(p, "ilerleme_mm_dk", "Kesme ilerlemesi", zorunlu=True, alt=0, ust=1e5),
        "s": _n(p, "devir", "Mil devri", zorunlu=True, alt=0, ust=1e5),
        "gz": _n(p, "guvenli_z_mm", "Güvenli Z", varsayilan=5.0, alt=0, ust=1e4),
    }


def _derinlikler(toplam: float, paso) -> list:
    if not paso or paso >= toplam:
        return [-toplam]
    k = math.ceil(toplam / paso - 1e-9)
    return [-min(toplam, paso * i) for i in range(1, k + 1)]


def _baslik(ad: str, o: dict) -> list:
    return [f"({ad})", "G21 G90 G17 G40 G49 G54", f"S{_v(o['s'])} M3", f"G0 Z{_v(o['gz'])}"]


def _son() -> list:
    return ["M5", "M30"]


def _delik(p: dict) -> str:
    o = _ortak(p)
    pts = _noktalar(p, 1)
    der = _n(p, "derinlik_mm", "Derinlik", zorunlu=True, alt=0, ust=1e4)
    paso = _n(p, "paso_mm", "Gaga derinliği", alt=0, ust=1e4)
    r = _n(p, "yaklasma_z_mm", "Yaklaşma Z", varsayilan=2.0, alt=0, ust=1e4)
    if r > o["gz"]:
        raise _Hata("Yaklaşma Z, güvenli Z'den büyük olamaz; hesap yapılamadı.")
    kod = _baslik("DELIK DELME", o)
    ilk = pts[0]
    kod.append(f"G0 X{_v(ilk[0])} Y{_v(ilk[1])}")
    if paso and paso < der:
        kod.append(f"G98 G83 X{_v(ilk[0])} Y{_v(ilk[1])} Z{_v(-der)} R{_v(r)} Q{_v(paso)} F{_v(o['f'])}")
        tur = f"gagalı (G83, gaga {_tr(paso)} mm)"
    else:
        kod.append(f"G98 G81 X{_v(ilk[0])} Y{_v(ilk[1])} Z{_v(-der)} R{_v(r)} F{_v(o['f'])}")
        tur = "düz (G81)"
    for x, y in pts[1:]:
        kod.append(f"X{_v(x)} Y{_v(y)}")
    kod += ["G80", f"G0 Z{_v(o['gz'])}"] + _son()
    ozet = (f"{len(pts)} delik, derinlik {_tr(der)} mm, {tur}, ilerleme {_tr(o['f'], 0)} mm/dk, devir {_tr(o['s'], 0)}. Z üstü 0, mutlak koordinat, milimetre, güvenli Z {_tr(o['gz'])} mm, R {_tr(r)} mm. "
            "Delme derinliği uç boyu ve açısı hesaba katılmadan nominal delik derinliğidir. ")
    return _cikti(ozet, kod)


def _cep(p: dict) -> str:
    o = _ortak(p)
    d = _n(p, "takim_capi_mm", "Takım çapı", zorunlu=True, alt=0, ust=1e3)
    x0 = _n(p, "cep_x_mm", "Cep X", zorunlu=True)
    y0 = _n(p, "cep_y_mm", "Cep Y", zorunlu=True)
    w = _n(p, "cep_genislik_mm", "Cep genişliği", zorunlu=True, alt=0, ust=1e5)
    h = _n(p, "cep_yukseklik_mm", "Cep yüksekliği", zorunlu=True, alt=0, ust=1e5)
    der = _n(p, "derinlik_mm", "Derinlik", zorunlu=True, alt=0, ust=1e4)
    paso = _n(p, "paso_mm", "Paso derinliği", alt=0, ust=1e4)
    fz = _n(p, "dalma_ilerleme_mm_dk", "Dalma ilerlemesi", varsayilan=o["f"] / 2.0, alt=0, ust=1e5)
    adim = _n(p, "yanal_adim_mm", "Yanal adım", varsayilan=d / 2.0, alt=0, ust=d)
    r = d / 2.0
    if w < d or h < d:
        raise _Hata("Cep, takım çapından küçük; bu takımla açılamaz, hesap yapılamadı.")
    xa, xb, ya, yb = x0 + r, x0 + w - r, y0 + r, y0 + h - r
    # tarama çizgileri Y'de, kenarlardan r kadar içeride (son kontur paso kalan payı alır)
    ys = [ya]
    while ys[-1] < yb - 1e-9:
        ys.append(min(ys[-1] + adim, yb))
    kod = _baslik("DIKDORTGEN CEP", o)
    for z in _derinlikler(der, paso):
        kod.append(f"(Z {_v(z)})")
        kod.append(f"G0 X{_v(xa)} Y{_v(ya)}")
        kod.append("G0 Z1" if o["gz"] >= 1 else f"G0 Z{_v(o['gz'])}")
        kod.append(f"G1 Z{_v(z)} F{_v(fz)}")
        sag = True
        for i, y in enumerate(ys):
            if i == 0:
                kod.append(f"G1 X{_v(xb)} F{_v(o['f'])}")
            else:
                kod.append(f"G1 Y{_v(y)}")
                kod.append(f"G1 X{_v(xb if sag else xa)}")
            if i > 0:
                sag = not sag
            else:
                sag = False
        # son kontur paso
        kod += [f"G1 X{_v(xa)} Y{_v(ya)}", f"G1 X{_v(xb)}", f"G1 Y{_v(yb)}", f"G1 X{_v(xa)}", f"G1 Y{_v(ya)}", f"G0 Z{_v(o['gz'])}"]
    kod += _son()
    kat = len(_derinlikler(der, paso))
    ozet = (f"Cep {_tr(w)} x {_tr(h)} mm, sol alt köşe ({_tr(x0)}, {_tr(y0)}), derinlik {_tr(der)} mm, {kat} kademe, takım {_tr(d)} mm, yanal adım {_tr(adim)} mm, "
            f"ilerleme {_tr(o['f'], 0)}, dalma {_tr(fz, 0)} mm/dk, devir {_tr(o['s'], 0)}. Takım merkezi yolu kenarlardan yarıçap kadar içeriden gider ve her kademede son kontur paso atılır. "
            "Dalma düz iner; merkez kesmeyen takımla helis ya da rampa dalışı gerekir. ")
    return _cikti(ozet, kod)


def _kontur(p: dict) -> str:
    o = _ortak(p)
    pts = _noktalar(p, 2)
    der = _n(p, "derinlik_mm", "Derinlik", zorunlu=True, alt=0, ust=1e4)
    paso = _n(p, "paso_mm", "Paso derinliği", alt=0, ust=1e4)
    fz = _n(p, "dalma_ilerleme_mm_dk", "Dalma ilerlemesi", varsayilan=o["f"] / 2.0, alt=0, ust=1e5)
    komp = str(p.get("kompanzasyon") or "yok").strip().lower()
    if komp not in ("yok", "sol", "sag"):
        raise _Hata("Kompanzasyon yok, sol ya da sag olmalı; hesap yapılamadı.")
    kapali = p.get("kapali")
    kapali = kapali if isinstance(kapali, bool) else str(kapali).strip().lower() in ("1", "true", "evet")
    if kapali and len(pts) < 3:
        raise _Hata("Kapalı kontur için en az 3 nokta gerekli; hesap yapılamadı.")
    d = _n(p, "takim_capi_mm", "Takım çapı", zorunlu=komp != "yok", alt=0, ust=1e3)
    kod = _baslik("KONTUR", o)
    for z in _derinlikler(der, paso):
        kod.append(f"(Z {_v(z)})")
        kod.append(f"G0 X{_v(pts[0][0])} Y{_v(pts[0][1])}")
        kod.append("G0 Z1" if o["gz"] >= 1 else f"G0 Z{_v(o['gz'])}")
        kod.append(f"G1 Z{_v(z)} F{_v(fz)}")
        if komp != "yok":
            kod.append(f"G{41 if komp == 'sol' else 42} D1 X{_v(pts[1][0])} Y{_v(pts[1][1])} F{_v(o['f'])}")
            rest = pts[2:]
        else:
            kod.append(f"G1 X{_v(pts[1][0])} Y{_v(pts[1][1])} F{_v(o['f'])}")
            rest = pts[2:]
        for x, y in rest:
            kod.append(f"G1 X{_v(x)} Y{_v(y)}")
        if kapali:
            kod.append(f"G1 X{_v(pts[0][0])} Y{_v(pts[0][1])}")
        if komp != "yok":
            kod.append("G40")
        kod.append(f"G0 Z{_v(o['gz'])}")
    kod += _son()
    kat = len(_derinlikler(der, paso))
    ozet = (f"{len(pts)} noktalı {'kapalı ' if kapali else ''}kontur, derinlik {_tr(der)} mm, {kat} kademe, ilerleme {_tr(o['f'], 0)}, dalma {_tr(fz, 0)} mm/dk, devir {_tr(o['s'], 0)}. ")
    if komp == "yok":
        ozet += "Kompanzasyon yok: verilen noktalar takım merkezi yolu olarak alındı, takım yarıçapı payını sen vermelisin. "
    else:
        ozet += (f"G{41 if komp == 'sol' else 42} kompanzasyon D1 ile kullanıldı, takım çapı {_tr(d)} mm'yi makinedeki D1 aşınma tablosuna girmelisin; "
                 "giriş hareketi ilk doğru üzerinde yapılır, giriş için yeterli boşluk bırakılmalı. ")
    return _cikti(ozet, kod)


def _cikti(ozet: str, kod: list) -> str:
    return ozet + "Genel G-kod, makine post-prosesörü ve simülasyonla doğrulanmadan çalıştırılmamalı. Satır sayısı " + str(len(kod)) + ". G-kod:\n" + "\n".join(kod)


_SATIR = re.compile(r"\(.*?\)|;.*$")
_KELIME = re.compile(r"([A-Za-z])\s*([-+]?\d*\.?\d+)")


def _kontrol(p: dict) -> str:
    g = p.get("gcode")
    if not isinstance(g, str) or not g.strip():
        raise _Hata("Kontrol edilecek G-kod metni gerekli; hesap yapılamadı.")
    hizli_v = _n(p, "hizli_mm_dk", "Hızlı hareket hızı", alt=0, ust=1e6)
    pos = {"X": 0.0, "Y": 0.0, "Z": 0.0}
    mutlak, birim, mod = True, None, None
    f = None
    mil = False
    sinir = {k: [None, None] for k in "XYZ"}
    kesme = 0.0
    hizli = 0.0
    sure = 0.0
    uyari = []
    bitti = False
    nsat = 0
    for no, ham in enumerate(g.splitlines(), 1):
        t = _SATIR.sub("", ham).strip().upper()
        if not t:
            continue
        nsat += 1
        t = re.sub(r"^N\d+\s*", "", t)
        sozcuk = [(a, float(b)) for a, b in _KELIME.findall(t)]
        gs = [v for a, v in sozcuk if a == "G"]
        ms = [v for a, v in sozcuk if a == "M"]
        for v in gs:
            if v == 21:
                birim = "mm"
            elif v == 20:
                birim = "inç"
            elif v == 90:
                mutlak = True
            elif v == 91:
                mutlak = False
            elif v in (0, 1, 2, 3):
                mod = int(v)
        for v in ms:
            if v in (3, 4):
                mil = True
            elif v == 5:
                mil = False
            elif v in (2, 30):
                bitti = True
        for a, v in sozcuk:
            if a == "F":
                f = v
        yeni = dict(pos)
        degisti = False
        for a, v in sozcuk:
            if a in pos:
                yeni[a] = v if mutlak else pos[a] + v
                degisti = True
        if degisti and not any(v in (80, 81, 82, 83, 84, 85, 86) for v in gs):
            if mod is None:
                uyari.append(f"satır {no}: hareket komutu öncesi G0/G1 tanımlı değil")
            if birim is None:
                uyari.append(f"satır {no}: hareketten önce G20 ya da G21 yok")
                birim = "?"
            dist = math.dist(pos.values(), yeni.values())
            if mod == 0:
                hizli += dist
                xy_degisti = yeni["X"] != pos["X"] or yeni["Y"] != pos["Y"]
                if xy_degisti and yeni["Z"] < 0 and pos["Z"] < 0:
                    uyari.append(f"satır {no}: hızlı harekette Z negatif iken XY değişiyor (malzemeye çarpma riski)")
                if hizli_v:
                    sure += dist / hizli_v
            elif mod in (1, 2, 3):
                kesme += dist
                if not mil:
                    uyari.append(f"satır {no}: mil dönmeden kesme hareketi")
                if f is None:
                    uyari.append(f"satır {no}: ilerleme (F) tanımlanmadan kesme hareketi")
                elif f > 0:
                    sure += dist / f
            for a in "XYZ":
                if a in [x for x, _ in sozcuk]:
                    lo, hi = sinir[a]
                    sinir[a] = [yeni[a] if lo is None else min(lo, yeni[a]), yeni[a] if hi is None else max(hi, yeni[a])]
            pos = yeni
        elif degisti:
            for a in "XYZ":
                if a in [x for x, _ in sozcuk]:
                    lo, hi = sinir[a]
                    sinir[a] = [yeni[a] if lo is None else min(lo, yeni[a]), yeni[a] if hi is None else max(hi, yeni[a])]
            pos = yeni
    if not bitti:
        uyari.append("program sonu (M30 ya da M2) yok")
    if not mil and kesme == 0 and not any(u.startswith("satır") for u in uyari):
        pass
    s = f"{nsat} satır tarandı, birim {birim or 'belirtilmemiş'}, {'mutlak' if mutlak else 'artımlı'} koordinat. "
    for a in "XYZ":
        lo, hi = sinir[a]
        if lo is not None:
            s += f"{a} aralığı {_tr(lo, 3)} ile {_tr(hi, 3)}; "
    s += f"toplam kesme yolu {_tr(kesme, 1)} mm, hızlı yol {_tr(hizli, 1)} mm"
    s += (f", tahmini süre {_tr(sure, 2)} dakika (hızlı hareket dahil, ivmelenme sayılmadı)" if hizli_v else f", kesme süresi yaklaşık {_tr(sure, 2)} dakika (hızlı hareket ve ivmelenme sayılmadı)") + ". "
    if uyari:
        s += f"{len(uyari)} uyarı: " + "; ".join(uyari[:8]) + (" ve diğerleri. " if len(uyari) > 8 else ". ")
    else:
        s += "Temel kontrollerde sorun görülmedi. "
    return s + "Bu yalnızca sözdizimi ve basit güvenlik taramasıdır; sabit çevrimler (G81, G83) yol hesabına katılmadı. Simülasyonla doğrula."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "delik":
            return _delik(p)
        if islem == "cep":
            return _cep(p)
        if islem == "kontur":
            return _kontur(p)
        if islem == "kontrol":
            return _kontrol(p)
        return "Geçerli bir işlem belirlenemedi. İşlemler: delik, cep, kontur, kontrol."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
