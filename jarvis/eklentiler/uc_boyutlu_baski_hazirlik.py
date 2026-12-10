"""3B baskı hazırlık: filament, süre, destek ve yön tahmini (STL okuma), tipik malzeme ayarları (S055). Yalnız standart kütüphane."""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

PLUGIN = {
    "name": "uc_boyutlu_baski_hazirlik",
    "description": (
        "3B yazıcı baskı hazırlığı için ön tahmin. islem=tahmin: STL dosyasından (ASCII ya da ikili, milimetre) ya da verilen hacimden filament hacmi, kütle, uzunluk, baskı süresi ve destek ihtiyacı; "
        "katman yüksekliği, nozul çapı, çevre sayısı, üst/alt katman sayısı, dolgu yüzdesi ve hız sendendir. "
        "islem=yon: STL için altı eksen yönünde destek gerektiren yüzey alanı, parça yüksekliği ve taban alanını karşılaştırıp yön önerir. "
        "islem=ayar: malzeme (PLA, PETG, ABS, TPU, ASA) için tipik nozul ve tabla sıcaklığı, fan, hız ve katman yüksekliği aralığı. "
        "Örnekler: 'model.stl 0,2 katman 20 dolgu baskı süresi', 'hacim 12 cm3 PLA ne kadar filament', 'STL yön önerisi', 'PETG ayarları'. "
        "Malzeme yoğunluğu tipik değerdir, sen verirsen onu kullanırım; filament fiyatı ve elektrik maliyeti verirsen maliyet de hesaplarım, fiyat uydurmam. "
        "Tahmin dilimleyici sonucundan yüzde 20 ile 40 sapabilir; destek hacmi yatak üstünden kolon varsayımıyla üst sınırdır. Gerçek süre için dilimleyici kullan."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["tahmin", "yon", "ayar"], "description": "Yapılacak işlem."},
            "stl_dosya": {"type": "string", "description": "STL dosya yolu (milimetre)."},
            "hacim_cm3": {"type": "number", "description": "STL yoksa parça hacmi, cm3."},
            "yuzey_cm2": {"type": "number", "description": "STL yoksa parça yüzey alanı, cm2 (kabuk hesabı için)."},
            "taban_cm2": {"type": "number", "description": "STL yoksa tabana izdüşüm alanı, cm2 (üst/alt katman için)."},
            "malzeme": {"type": "string", "description": "PLA, PETG, ABS, TPU, ASA. Varsayılan PLA."},
            "yogunluk": {"type": "number", "description": "Filament yoğunluğu g/cm3 (verilmezse tipik değer)."},
            "filament_capi": {"type": "number", "description": "Filament çapı mm. Varsayılan 1,75."},
            "katman": {"type": "number", "description": "Katman yüksekliği, mm. Varsayılan 0,2."},
            "nozul": {"type": "number", "description": "Nozul çapı, mm. Varsayılan 0,4."},
            "cevre": {"type": "number", "description": "Çevre (duvar) sayısı. Varsayılan 2."},
            "ust_alt_katman": {"type": "number", "description": "Üst ve alt katı katman sayısı (her biri). Varsayılan 4."},
            "dolgu": {"type": "number", "description": "Dolgu yüzdesi, 0 ile 100. Varsayılan 20."},
            "hiz": {"type": "number", "description": "Ortalama baskı hızı mm/s. Varsayılan 50."},
            "en_fazla_akis": {"type": "number", "description": "Nozulun en fazla eritme akışı mm3/s. Varsayılan 12."},
            "verimlilik": {"type": "number", "description": "Hızlanma, yön değiştirme ve hareket kayıplarını yansıtan oran 0,3 ile 1. Varsayılan 0,7."},
            "destek_acisi": {"type": "number", "description": "Dikeyden destek gereken sarkma açısı, derece. Varsayılan 45."},
            "destek_dolgu": {"type": "number", "description": "Destek yoğunluğu yüzdesi. Varsayılan 15."},
            "filament_fiyat_kg": {"type": "number", "description": "Filament fiyatı, kilogram başına (senin para biriminle)."},
            "guc_w": {"type": "number", "description": "Yazıcı ortalama gücü, W (isteğe bağlı)."},
            "elektrik_birim_fiyat": {"type": "number", "description": "Elektrik birim fiyatı, kWh başına (isteğe bağlı)."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_MALZEME = {
    # ad: (yoğunluk g/cm3, nozul C, tabla C, fan, notlar, hız mm/s)
    "pla": (1.24, "190-220", "50-60", "yüzde 100 (ilk katman kapalı)", "kolay baskı, çekme düşük, 55 C civarında yumuşar", "40-80"),
    "petg": (1.27, "230-250", "70-85", "yüzde 30 ile 50", "iplik çekmeye yatkın, geri çekme ayarı önemli, tabladan zor çıkabilir", "30-60"),
    "abs": (1.04, "230-260", "90-110", "kapalı ya da çok düşük", "kapalı kabin ister, çekme ve çatlama riski, buhar için havalandırma", "40-60"),
    "asa": (1.07, "240-260", "90-110", "kapalı ya da çok düşük", "ABS gibi ama UV dayanımı iyi, kabin önerilir", "40-60"),
    "tpu": (1.21, "210-230", "30-60", "yüzde 50 ile 100", "esnek, yavaş ve düşük geri çekme, tercihen doğrudan tahrik ekstruder", "15-30"),
}


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _n(p: dict, ad: str, etiket: str, *, varsayilan=None, alt=0.0, ust=1e9, alt_dahil=False, zorunlu=False):
    v = p.get(ad)
    if v is None or (isinstance(v, str) and not v.strip()):
        if zorunlu:
            raise _Hata(f"{etiket} gerekli; hesap yapılamadı.")
        return varsayilan
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if not math.isfinite(x) or x > ust or (x < alt if alt_dahil else x <= alt):
        raise _Hata(f"{etiket} geçerli aralıkta değil ({'en az ' + _f(alt, 2) if alt_dahil else 'sıfırdan büyük'}, en çok {_f(ust, 0)}); hesap yapılamadı.")
    return x


def _norm(s) -> str:
    return str(s or "").strip().lower().replace("ı", "i").replace("İ", "i")


def _stl_oku(yol: str):
    pth = Path(yol).expanduser()
    if not pth.is_file():
        raise _Hata("STL dosyası bulunamadı; okunamadı.")
    boyut = pth.stat().st_size
    if boyut > 300 * 1024 * 1024:
        raise _Hata("STL dosyası çok büyük (300 MB üstü); okunamadı.")
    veri = pth.read_bytes()
    tri = []
    if len(veri) >= 84:
        n = struct.unpack_from("<I", veri, 80)[0]
        if 84 + 50 * n == len(veri) and n > 0:
            if n > 3_000_000:
                raise _Hata("Üçgen sayısı çok fazla (3 milyon üstü); okunamadı.")
            for i in range(n):
                f = struct.unpack_from("<12f", veri, 84 + 50 * i)
                tri.append(((f[3], f[4], f[5]), (f[6], f[7], f[8]), (f[9], f[10], f[11])))
            return tri
    try:
        txt = veri.decode("ascii", errors="ignore")
    except Exception:
        raise _Hata("STL dosyası okunamadı.")
    pts = []
    for sat in txt.splitlines():
        s = sat.strip()
        if s.startswith("vertex"):
            parca = s.split()
            if len(parca) != 4:
                raise _Hata("STL dosyasında bozuk bir nokta satırı var; okunamadı.")
            try:
                pts.append((float(parca[1]), float(parca[2]), float(parca[3])))
            except ValueError:
                raise _Hata("STL dosyasında sayı okunamadı.")
    if not pts or len(pts) % 3:
        raise _Hata("Geçerli bir STL (ASCII ya da ikili) bulunamadı; okunamadı.")
    if len(pts) // 3 > 3_000_000:
        raise _Hata("Üçgen sayısı çok fazla; okunamadı.")
    return [(pts[i], pts[i + 1], pts[i + 2]) for i in range(0, len(pts), 3)]


def _geo(tri):
    vol = alan = 0.0
    izd = 0.0
    mn = [1e30] * 3
    mx = [-1e30] * 3
    for a, b, c in tri:
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        al = 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)
        alan += al
        izd += abs(nz) / 2.0
        for q in (a, b, c):
            for k in range(3):
                mn[k] = min(mn[k], q[k])
                mx[k] = max(mx[k], q[k])
    return vol, alan, izd / 2.0, mn, mx  # izd: toplam |nz| alanının yarısı = tek yönlü izdüşüm


def _asili(tri, mn_z, aci_deg, eksen_don=None):
    """Destek gereken yüzey alanı (mm2) ve destek kolon hacmi üst sınırı (mm3). eksen_don: noktalara uygulanacak dönüşüm."""
    esik = -math.cos(math.radians(aci_deg))  # nz < esik ise sarkma
    A = 0.0
    V = 0.0
    zmin = 1e30
    zmax = -1e30
    kutu = []
    for t in tri:
        q = [eksen_don(x) for x in t] if eksen_don else list(t)
        kutu.append(q)
        for x in q:
            zmin = min(zmin, x[2])
            zmax = max(zmax, x[2])
    for a, b, c in kutu:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        L = math.sqrt(nx * nx + ny * ny + nz * nz)
        if L < 1e-12:
            continue
        nzn = nz / L
        zc = (a[2] + b[2] + c[2]) / 3.0
        if nzn < esik and zc - zmin > 0.2:
            al = L / 2.0
            A += al
            V += al * abs(nzn) * (zc - zmin)
    return A, V, zmax - zmin


def _malzeme(p: dict):
    m = _norm(p.get("malzeme")) or "pla"
    if m not in _MALZEME:
        raise _Hata("Malzeme tanınmadı. Desteklenenler: PLA, PETG, ABS, ASA, TPU; hesap yapılamadı.")
    return m, _MALZEME[m]


def _tahmin(p: dict) -> str:
    m, mal = _malzeme(p)
    yog = _n(p, "yogunluk", "Yoğunluk", varsayilan=mal[0], alt=0.0, ust=30.0)
    fd = _n(p, "filament_capi", "Filament çapı", varsayilan=1.75, alt=0.5, ust=5.0)
    lh = _n(p, "katman", "Katman yüksekliği", varsayilan=0.2, alt=0.01, ust=2.0)
    nz = _n(p, "nozul", "Nozul çapı", varsayilan=0.4, alt=0.1, ust=3.0)
    if lh > 0.8 * nz + 1e-9:
        raise _Hata(f"Katman yüksekliği nozul çapının yüzde 80 inden ({_f(0.8 * nz, 2)} mm) büyük olmamalı; hesap yapılamadı.")
    cev = _n(p, "cevre", "Çevre sayısı", varsayilan=2.0, alt=0.0, alt_dahil=True, ust=20.0)
    ua = _n(p, "ust_alt_katman", "Üst/alt katman sayısı", varsayilan=4.0, alt=0.0, alt_dahil=True, ust=50.0)
    dolgu = _n(p, "dolgu", "Dolgu yüzdesi", varsayilan=20.0, alt=0.0, alt_dahil=True, ust=100.0)
    hiz = _n(p, "hiz", "Hız", varsayilan=50.0, alt=0.0, ust=1000.0)
    akis = _n(p, "en_fazla_akis", "En fazla akış", varsayilan=12.0, alt=0.0, ust=100.0)
    ver = _n(p, "verimlilik", "Verimlilik", varsayilan=0.7, alt=0.3, alt_dahil=True, ust=1.0)
    aci = _n(p, "destek_acisi", "Destek açısı", varsayilan=45.0, alt=0.0, ust=89.0)
    dd = _n(p, "destek_dolgu", "Destek yoğunluğu", varsayilan=15.0, alt=0.0, alt_dahil=True, ust=100.0)

    kaynak = ""
    destek_v = None
    asili_a = None
    stl = str(p.get("stl_dosya") or "").strip()
    if stl:
        tri = _stl_oku(stl)
        vol, alan, izd, mn, mx = _geo(tri)
        vol = abs(vol)
        asili_a, destek_v, _h = _asili(tri, mn[2], aci)
        kaynak = f"STL: {len(tri)} üçgen, sınır kutusu {_f(mx[0] - mn[0], 1)} x {_f(mx[1] - mn[1], 1)} x {_f(mx[2] - mn[2], 1)} mm. "
        yuz = alan
        taban = izd
        yuk = mx[2] - mn[2]
    else:
        hc = _n(p, "hacim_cm3", "Hacim", zorunlu=True)
        vol = hc * 1000.0
        yuz = _n(p, "yuzey_cm2", "Yüzey alanı", varsayilan=None)
        yuz = yuz * 100.0 if yuz is not None else None
        tb = _n(p, "taban_cm2", "Taban alanı", varsayilan=None)
        taban = tb * 100.0 if tb is not None else None
        yuk = None
        kaynak = "Hacim verildi" + ("" if yuz is not None else ", yüzey alanı verilmediği için kabuk ve üst/alt katman hesaba katılmadı, parça yalnız dolgu oranıyla bulundu") + ". "

    cizgi = nz * 1.1
    kabuk = (yuz * cizgi * cev) if yuz is not None else 0.0
    ustalt = (2.0 * taban * lh * ua) if taban is not None else 0.0
    if yuz is not None and kabuk + ustalt > vol:
        oran = vol / (kabuk + ustalt)
        kabuk *= oran
        ustalt *= oran
    ic = max(0.0, vol - kabuk - ustalt)
    dolgu_v = ic * dolgu / 100.0
    parca_v = kabuk + ustalt + dolgu_v
    destek_m = (destek_v or 0.0) * dd / 100.0
    toplam_v = parca_v + destek_m

    akim = min(cizgi * lh * hiz, akis) * ver  # mm3/s
    sure = toplam_v / akim if akim > 0 else float("inf")
    if not math.isfinite(sure):
        raise _Hata("Hız ya da akış sıfır görünüyor; süre hesaplanamadı.")
    alan_fil = math.pi * (fd / 2.0) ** 2
    uzun_m = toplam_v / alan_fil / 1000.0
    kutle = toplam_v / 1000.0 * yog
    sa = int(sure // 3600)
    dk = int(round((sure - sa * 3600) / 60.0))
    if dk == 60:
        sa, dk = sa + 1, 0
    s = (f"{kaynak}{m.upper()} yoğunluk {_f(yog, 2)} g/cm3, katman {_f(lh, 2)} mm, nozul {_f(nz, 2)} mm, {_f(cev, 0)} çevre, {_f(ua, 0)} üst/alt katman, dolgu yüzde {_f(dolgu, 0)}. "
         f"Parça hacmi {_f(vol / 1000.0, 2)} cm3; baskıya giren malzeme hacmi {_f(parca_v / 1000.0, 2)} cm3 (kabuk {_f(kabuk / 1000.0, 2)}, üst/alt {_f(ustalt / 1000.0, 2)}, dolgu {_f(dolgu_v / 1000.0, 2)}). ")
    if asili_a is not None:
        s += (f"Dikeyden {_f(aci, 0)} dereceden fazla sarkan yüzey {_f(asili_a / 100.0, 2)} cm2; "
              + (f"destek malzemesi üst sınırı {_f(destek_m / 1000.0, 2)} cm3 (yüzde {_f(dd, 0)} yoğunluk). " if asili_a > 1e-6 else "destek gerekmiyor görünüyor. "))
    s += (f"Toplam {_f(toplam_v / 1000.0, 2)} cm3: {_f(kutle, 1)} g, {_f(uzun_m, 1)} m filament ({_f(fd, 2)} mm). "
          f"Etkin akış {_f(akim, 2)} mm3/s, tahmini baskı süresi {sa} saat {dk} dakika. ")
    fiy = _n(p, "filament_fiyat_kg", "Filament fiyatı", varsayilan=None, alt=0.0, alt_dahil=True)
    if fiy is not None:
        s += f"Verdiğin filament fiyatıyla malzeme maliyeti {_f(kutle / 1000.0 * fiy, 2)}. "
    gw = _n(p, "guc_w", "Yazıcı gücü", varsayilan=None, alt=0.0)
    ef = _n(p, "elektrik_birim_fiyat", "Elektrik birim fiyatı", varsayilan=None, alt=0.0, alt_dahil=True)
    if gw is not None and ef is not None:
        s += f"Elektrik maliyeti {_f(gw / 1000.0 * sure / 3600.0 * ef, 2)} ({_f(gw / 1000.0 * sure / 3600.0, 2)} kWh). "
    elif gw is not None:
        s += f"Elektrik tüketimi {_f(gw / 1000.0 * sure / 3600.0, 2)} kWh. "
    return s + "Tahmin dilimleyici sonucundan yüzde 20 ile 40 sapabilir; köprü, eğim, ilk katman ve geri çekme eklenmedi. Ön hesaptır."


def _yon(p: dict) -> str:
    stl = str(p.get("stl_dosya") or "").strip()
    if not stl:
        raise _Hata("STL dosya yolu gerekli; yön analizi yapılamadı.")
    aci = _n(p, "destek_acisi", "Destek açısı", varsayilan=45.0, alt=0.0, ust=89.0)
    tri = _stl_oku(stl)
    _v, _a, _i, mn0, mx0 = _geo(tri)
    don = {
        "z+ (olduğu gibi)": lambda q: (q[0], q[1], q[2]),
        "z- (ters)": lambda q: (q[0], -q[1], -q[2]),
        "x yan (x ekseni yukarı)": lambda q: (q[1], q[2], q[0]),
        "x yan (x ekseni aşağı)": lambda q: (q[1], -q[2], -q[0]),
        "y yan (y ekseni yukarı)": lambda q: (q[2], q[0], q[1]),
        "y yan (y ekseni aşağı)": lambda q: (q[2], -q[0], -q[1]),
    }
    sonuc = []
    for ad, fn in don.items():
        A, V, h = _asili(tri, 0.0, aci, fn)
        # taban alanı: en alttaki (zmin yakını) aşağı bakan yüzeylerin alanı
        zmin = min(fn(q)[2] for t in tri for q in t)
        taban = 0.0
        for a, b, c in tri:
            qa, qb, qc = fn(a), fn(b), fn(c)
            ux, uy, uz = qb[0] - qa[0], qb[1] - qa[1], qb[2] - qa[2]
            vx, vy, vz = qc[0] - qa[0], qc[1] - qa[1], qc[2] - qa[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            L = math.sqrt(nx * nx + ny * ny + nz * nz)
            if L > 1e-12 and nz / L < -0.99 and max(qa[2], qb[2], qc[2]) - zmin < 0.01:
                taban += L / 2.0
        sonuc.append((ad, A, V, h, taban))
    sonuc.sort(key=lambda r: (round(r[1], 3), r[3]))
    en = sonuc[0]
    satirlar = []
    for ad, A, V, h, tb in sonuc:
        satirlar.append(f"{ad}: destek gereken yüzey {_f(A / 100.0, 2)} cm2, yükseklik {_f(h, 1)} mm, tabla temas alanı {_f(tb / 100.0, 2)} cm2")
    return ("Yön karşılaştırması (dikeyden " + _f(aci, 0) + " dereceden fazla sarkan yüzey, az olan iyi): " + "; ".join(satirlar) + ". "
            f"En az destek: {en[0]}, sarkan yüzey {_f(en[1] / 100.0, 2)} cm2. "
            "Seçerken ayrıca tabla temas alanı (yapışma), katman çizgilerinin yük yönüne göre durumu (katmanlar arası zayıf) ve yüzey kalitesi önemli. Yalnız eksen yönleri denendi, eğik yönler denenmedi. Ön bilgidir.")


def _ayar(p: dict) -> str:
    m, mal = _malzeme(p)
    nz = _n(p, "nozul", "Nozul çapı", varsayilan=0.4, alt=0.1, ust=3.0)
    return (f"{m.upper()} için tipik ayarlar: nozul sıcaklığı {mal[1]} C, tabla {mal[2]} C, parça fanı {mal[3]}, hız {mal[5]} mm/s, yoğunluk yaklaşık {_f(mal[0], 2)} g/cm3. "
            f"Not: {mal[4]}. {_f(nz, 2)} mm nozul için katman yüksekliği genelde {_f(0.25 * nz, 2)} ile {_f(0.75 * nz, 2)} mm arası seçilir; çizgi genişliği yaklaşık {_f(1.1 * nz, 2)} mm. "
            "Bunlar genel aralıklardır, filament etiketindeki üretici değerleri ve yazıcı tipin önceliklidir; ilk katmanda tabla bir miktar sıcak ve hız düşük tutulur.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"tahmin": _tahmin, "yon": _yon, "ayar": _ayar}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: tahmin, yon, ayar."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
