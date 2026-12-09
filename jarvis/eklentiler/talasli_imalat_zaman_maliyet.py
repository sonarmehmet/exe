"""Talaşlı imalat: devir, işleme süresi, kesme gücü, takım ömrü (Taylor) ve parça maliyeti (S040)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "talasli_imalat_zaman_maliyet",
    "description": (
        "Talaşlı imalat ön hesabı. islem=devir: kesme hızından devir ya da devirden kesme hızı. "
        "islem=sure: tornalama, frezeleme ya da delme için işleme süresi (tur=tornalama, frezeleme, delme). "
        "islem=guc: tornalama ya da frezeleme kesme gücü, talaş debisi ve gerekli motor gücü, özgül kesme kuvveti kc'den. "
        "islem=takim_omru: Taylor denklemi V T üzeri n = C ile takım ömrü, iki deneyden n ve C bulma, ya da istenen ömür için kesme hızı. "
        "islem=maliyet: parti için parça maliyeti (malzeme, hazırlık, işleme, yardımcı süre, takım payı). "
        "Örnekler: '100 m/dk kesme hızı 20 mm freze kaç devir', 'boy 100 mm, ilerleme 0,2 mm/dev, 1000 dev/dk, 2 paso tornalama süresi', 'Taylor C 300 n 0,25 hız 150 takım ömrü', '20 adetlik parti maliyeti'. "
        "Kesme hızı, ilerleme, kc, Taylor C ve n, saat ücreti, malzeme ve takım fiyatı kataloglardan ve kendi maliyetlerinden gelir, sen ver; uydurmam, vergi ve kâr eklenmez. "
        "Sonuç ön hesaptır, gerçek süre ivmelenme, takım değiştirme ve ölçüm sürelerine göre uzar."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["devir", "sure", "guc", "takim_omru", "maliyet"], "description": "Yapılacak hesap."},
            "tur": {"type": "string", "enum": ["tornalama", "frezeleme", "delme"], "description": "İşleme türü (sure ve guc için)."},
            "kesme_hizi_m_dk": {"type": "number", "description": "Kesme hızı Vc, m/dk."},
            "cap_mm": {"type": "number", "description": "İş parçası (tornalama) ya da takım (freze, matkap) çapı, mm."},
            "devir": {"type": "number", "description": "Mil devri n, dev/dk."},
            "boy_mm": {"type": "number", "description": "İşleme boyu (talaş yolu), mm. Delmede delik derinliği."},
            "yaklasma_mm": {"type": "number", "description": "Yaklaşma ve çıkış payı toplamı, mm. Varsayılan 0."},
            "paso_sayisi": {"type": "integer", "description": "Paso sayısı. Varsayılan 1."},
            "ilerleme_mm_dev": {"type": "number", "description": "İlerleme f, mm/dev (tornalama, delme)."},
            "dis_sayisi": {"type": "integer", "description": "Freze diş sayısı z."},
            "dis_basina_ilerleme_mm": {"type": "number", "description": "Diş başına ilerleme fz, mm."},
            "kesme_derinligi_mm": {"type": "number", "description": "Kesme derinliği ap, mm."},
            "kesme_genisligi_mm": {"type": "number", "description": "Radyal kesme genişliği ae, mm (frezeleme)."},
            "ozgul_kesme_kuvveti_n_mm2": {"type": "number", "description": "Özgül kesme kuvveti kc, N/mm2 (malzeme tablosundan)."},
            "verim": {"type": "number", "description": "Tezgah mekanik verimi (0-1). Varsayılan 0,8."},
            "taylor_c": {"type": "number", "description": "Taylor sabiti C (m/dk)."},
            "taylor_n": {"type": "number", "description": "Taylor üssü n."},
            "v1": {"type": "number", "description": "Birinci deney kesme hızı, m/dk."},
            "t1": {"type": "number", "description": "Birinci deney takım ömrü, dk."},
            "v2": {"type": "number", "description": "İkinci deney kesme hızı, m/dk."},
            "t2": {"type": "number", "description": "İkinci deney takım ömrü, dk."},
            "istenen_omur_dk": {"type": "number", "description": "İstenen takım ömrü, dk (kesme hızı bulmak için)."},
            "parti_adedi": {"type": "number", "description": "Parti adedi."},
            "malzeme_fiyati": {"type": "number", "description": "Parça başına ham malzeme maliyeti."},
            "hazirlik_dk": {"type": "number", "description": "Parti hazırlık süresi, dk."},
            "islem_dk": {"type": "number", "description": "Parça başına işleme (kesme) süresi, dk."},
            "yardimci_dk": {"type": "number", "description": "Parça başına bağlama, çözme, ölçme süresi, dk. Varsayılan 0."},
            "saat_ucreti": {"type": "number", "description": "Tezgah ve işçilik saat ücreti (para birimi/saat)."},
            "takim_fiyati": {"type": "number", "description": "Bir takım (ya da uç) fiyatı."},
            "takim_omru_dk": {"type": "number", "description": "Takımın toplam kesme ömrü, dk."},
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


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _sure_metni(dk: float) -> str:
    sn = dk * 60.0
    return f"{_f(dk, 3)} dk ({_f(sn, 0)} sn)"


def _devir(p: dict) -> str:
    d = _n(p, "cap_mm", "Çap", zorunlu=True, alt=0, ust=1e5)
    v = _n(p, "kesme_hizi_m_dk", "Kesme hızı", alt=0, ust=1e5)
    n = _n(p, "devir", "Devir", alt=0, ust=1e6)
    if v is not None:
        return f"Kesme hızı {_f(v, 1)} m/dk, çap {_f(d, 2)} mm: devir {_f(1000.0 * v / (math.pi * d), 0)} dev/dk. Makinenin yakın standart devrini seç. Ön hesaptır."
    if n is not None:
        return f"Devir {_f(n, 0)} dev/dk, çap {_f(d, 2)} mm: kesme hızı {_f(math.pi * d * n / 1000.0, 1)} m/dk. Ön hesaptır."
    raise _Hata("Kesme hızı ya da devir gerekli; hesap yapılamadı.")


def _tur(p: dict) -> str:
    t = str(p.get("tur") or "").strip().lower()
    if t not in ("tornalama", "frezeleme", "delme"):
        raise _Hata("Tür tornalama, frezeleme ya da delme olmalı; hesap yapılamadı.")
    return t


def _devir_al(p: dict) -> float:
    n = _n(p, "devir", "Devir", alt=0, ust=1e6)
    if n is not None:
        return n
    v = _n(p, "kesme_hizi_m_dk", "Devir ya da kesme hızı", zorunlu=True, alt=0, ust=1e5)
    d = _n(p, "cap_mm", "Çap", zorunlu=True, alt=0, ust=1e5)
    return 1000.0 * v / (math.pi * d)


def _sure(p: dict) -> str:
    t = _tur(p)
    L = _n(p, "boy_mm", "Boy", zorunlu=True, alt=0, ust=1e6)
    y = _n(p, "yaklasma_mm", "Yaklaşma payı", varsayilan=0.0, alt=-1, ust=1e6)
    paso = int(_n(p, "paso_sayisi", "Paso sayısı", varsayilan=1, alt=0, ust=1e4))
    n = _devir_al(p)
    if t == "frezeleme":
        fz = _n(p, "dis_basina_ilerleme_mm", "Diş başına ilerleme", zorunlu=True, alt=0, ust=100)
        z = int(_n(p, "dis_sayisi", "Diş sayısı", zorunlu=True, alt=0, ust=1000))
        vf = fz * z * n
        ac = f"masa ilerlemesi vf = fz x z x n = {_f(fz, 3)} x {z} x {_f(n, 0)} = {_f(vf, 1)} mm/dk"
    else:
        f = _n(p, "ilerleme_mm_dev", "İlerleme", zorunlu=True, alt=0, ust=100)
        vf = f * n
        ac = f"ilerleme hızı = f x n = {_f(f, 3)} x {_f(n, 0)} = {_f(vf, 1)} mm/dk"
    dk = (L + y) * paso / vf
    return (f"{t.capitalize()}: devir {_f(n, 0)} dev/dk, {ac}. Yol {_f(L + y, 1)} mm, {paso} paso: kesme süresi {_sure_metni(dk)}. "
            "Hızlı hareket, ivmelenme, takım değiştirme ve bağlama süreleri dahil değildir. Ön hesaptır.")


def _guc(p: dict) -> str:
    t = _tur(p)
    if t == "delme":
        raise _Hata("Güç hesabı tornalama ve frezeleme için; hesap yapılamadı.")
    ap = _n(p, "kesme_derinligi_mm", "Kesme derinliği", zorunlu=True, alt=0, ust=1e3)
    kc = _n(p, "ozgul_kesme_kuvveti_n_mm2", "Özgül kesme kuvveti kc", zorunlu=True, alt=0, ust=1e5)
    eta = _n(p, "verim", "Verim", varsayilan=0.8, alt=0, ust=1.0)
    if t == "tornalama":
        f = _n(p, "ilerleme_mm_dev", "İlerleme", zorunlu=True, alt=0, ust=100)
        v = _n(p, "kesme_hizi_m_dk", "Kesme hızı", zorunlu=True, alt=0, ust=1e5)
        q = ap * f * v
        pc = ap * f * v * kc / 60000.0
        ac = f"ap {_f(ap, 2)} mm, f {_f(f, 3)} mm/dev, Vc {_f(v, 1)} m/dk"
        fc = ap * f * kc
    else:
        ae = _n(p, "kesme_genisligi_mm", "Kesme genişliği ae", zorunlu=True, alt=0, ust=1e4)
        fz = _n(p, "dis_basina_ilerleme_mm", "Diş başına ilerleme", zorunlu=True, alt=0, ust=100)
        z = int(_n(p, "dis_sayisi", "Diş sayısı", zorunlu=True, alt=0, ust=1000))
        n = _devir_al(p)
        vf = fz * z * n
        q = ap * ae * vf / 1000.0
        pc = ap * ae * vf * kc / 60e6
        ac = f"ap {_f(ap, 2)} mm, ae {_f(ae, 2)} mm, vf {_f(vf, 1)} mm/dk"
        fc = None
    s = f"{t.capitalize()}, {ac}, kc {_f(kc, 0)} N/mm2: talaş debisi {_f(q, 2)} cm3/dk, kesme gücü {_f(pc, 3)} kW, verim {_f(eta, 2)} ile gerekli mil gücü {_f(pc / eta, 3)} kW. "
    if fc is not None:
        s += f"Ana kesme kuvveti yaklaşık {_f(fc, 0)} N. "
    return s + "kc değeri talaş kalınlığına ve takım geometrisine bağlıdır, tablodan seçilen değer ortalamadır. Ön hesaptır."


def _takim_omru(p: dict) -> str:
    v1, t1, v2, t2 = (_n(p, a, e, alt=0, ust=1e6) for a, e in (("v1", "V1"), ("t1", "T1"), ("v2", "V2"), ("t2", "T2")))
    c = _n(p, "taylor_c", "Taylor C", alt=0, ust=1e6)
    n = _n(p, "taylor_n", "Taylor n", alt=0, ust=1.0)
    s = ""
    if None not in (v1, t1, v2, t2):
        if t1 == t2 or v1 == v2:
            raise _Hata("İki deneyin hız ve ömürleri farklı olmalı; hesap yapılamadı.")
        n = math.log(v1 / v2) / math.log(t2 / t1)
        if n <= 0:
            raise _Hata("Hız arttıkça ömür azalmalı; deney değerlerini kontrol et. Hesap yapılamadı.")
        c = v1 * t1 ** n
        s += f"İki deneyden Taylor n {_f(n, 4)}, C {_f(c, 1)} m/dk. "
    if c is None or n is None:
        raise _Hata("Taylor C ve n (ya da iki deney: v1, t1, v2, t2) gerekli; hesap yapılamadı.")
    v = _n(p, "kesme_hizi_m_dk", "Kesme hızı", alt=0, ust=1e6)
    t = _n(p, "istenen_omur_dk", "İstenen ömür", alt=0, ust=1e8)
    if v is not None:
        return s + f"Vc {_f(v, 1)} m/dk, C {_f(c, 1)}, n {_f(n, 3)}: takım ömrü T = (C / Vc) üzeri (1/n) = {_f((c / v) ** (1.0 / n), 1)} dk. Sonuç deney koşullarına (malzeme, ilerleme, derinlik) bağlıdır. Ön hesaptır."
    if t is not None:
        return s + f"İstenen ömür {_f(t, 1)} dk, C {_f(c, 1)}, n {_f(n, 3)}: kesme hızı Vc = C / T üzeri n = {_f(c / t ** n, 1)} m/dk. Ön hesaptır."
    if s:
        return s + "Ömür ya da kesme hızı verirsen hesabını yaparım. Ön hesaptır."
    raise _Hata("Kesme hızı ya da istenen ömür gerekli; hesap yapılamadı.")


def _maliyet(p: dict) -> str:
    adet = _n(p, "parti_adedi", "Parti adedi", zorunlu=True, alt=0, ust=1e9)
    mal = _n(p, "malzeme_fiyati", "Malzeme maliyeti", zorunlu=True, alt=-1, ust=1e12)
    isl = _n(p, "islem_dk", "İşleme süresi", zorunlu=True, alt=0, ust=1e6)
    ucret = _n(p, "saat_ucreti", "Saat ücreti", zorunlu=True, alt=-1, ust=1e9)
    haz = _n(p, "hazirlik_dk", "Hazırlık süresi", varsayilan=0.0, alt=-1, ust=1e6)
    yar = _n(p, "yardimci_dk", "Yardımcı süre", varsayilan=0.0, alt=-1, ust=1e6)
    tf = _n(p, "takim_fiyati", "Takım fiyatı", varsayilan=0.0, alt=-1, ust=1e12)
    to = _n(p, "takim_omru_dk", "Takım ömrü", varsayilan=None, alt=0, ust=1e8)
    if tf and not to:
        raise _Hata("Takım fiyatı verildi, takım ömrü (dk) de gerekli; hesap yapılamadı.")
    haz_p = haz / adet
    sure = haz_p + isl + yar
    iscilik = sure / 60.0 * ucret
    takim = isl / to * tf if (to and tf) else 0.0
    toplam = mal + iscilik + takim
    return (f"Parti {_f(adet, 0)} adet: parça başına malzeme {_f(mal)}, hazırlık payı {_f(haz_p, 2)} dk, işleme {_f(isl, 2)} dk, yardımcı {_f(yar, 2)} dk, toplam tezgah süresi {_f(sure, 2)} dk, "
            f"tezgah ve işçilik {_f(iscilik)}, takım payı {_f(takim)}. Parça maliyeti {_f(toplam)}, parti toplamı {_f(toplam * adet)}. "
            "Tüm fiyat ve ücretler senin verdiğin değerlerdir; genel gider, kâr, vergi, fire ve fason işlemler eklenmedi. Ön hesaptır.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"devir": _devir, "sure": _sure, "guc": _guc, "takim_omru": _takim_omru, "maliyet": _maliyet}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: devir, sure, guc, takim_omru, maliyet."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
