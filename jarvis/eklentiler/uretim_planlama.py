"""Üretim planlama: tezgah kapasitesi, tezgah yükü, seri hat akışı ve termin hesabı (S041)."""

from __future__ import annotations

import datetime as _dt
import json
import math

PLUGIN = {
    "name": "uretim_planlama",
    "description": (
        "Üretim planlama ön hesabı. islem=kapasite: tezgah sayısı, vardiya ve kullanım oranından aylık ya da günlük kapasite ve parça adedi. "
        "islem=tezgah_yuku: iş emirlerinden (adet, işleme dk, hazırlık dk, tezgah adı) tezgah başına yük saati, doluluk yüzdesi ve darboğaz. "
        "islem=hat_akisi: seri operasyon sürelerinden darboğaz, çevrim süresi, hat dengeleme verimi ve parti için toplam süre (parçaları tek tek ya da komple aktarma). "
        "islem=termin: parti için gerekli iş günü ve isteğe bağlı başlangıç tarihinden bitiş tarihi (hafta sonu ve verilen tatiller atlanır). "
        "Örnekler: '3 tezgah, iki vardiya, ayda 22 gün, parça 12 dakika, ayda kaç adet', 'operasyonlar 4, 6, 3 dakika 10 adetlik parti', '500 adet, 8 dk işleme, 90 dk hazırlık, 2 tezgah, termin'. "
        "Çalışma saatleri, kullanım oranı, süreler ve tatiller senin verdiğin değerlerdir; uydurmam. Varsayılanlar çıktıda yazar (günlük 8 saat, kullanım yüzde 85). "
        "Sonuç ön plandır; bakım, arıza, malzeme beklemesi ve gerçek sıralama (çizelgeleme) etkileri dahil değildir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["kapasite", "tezgah_yuku", "hat_akisi", "termin"], "description": "Yapılacak hesap."},
            "tezgah_sayisi": {"type": "number", "description": "Aynı işi yapan paralel tezgah sayısı."},
            "vardiya_sayisi": {"type": "number", "description": "Günlük vardiya sayısı. Varsayılan 1."},
            "vardiya_saati": {"type": "number", "description": "Vardiya süresi, saat. Varsayılan 8."},
            "gun_sayisi": {"type": "number", "description": "Ayda (ya da dönemde) çalışılan gün. Varsayılan 22."},
            "kullanim_orani": {"type": "number", "description": "Fiili kullanım (OEE benzeri), 0-1 arası ya da yüzde. Varsayılan 0,85."},
            "parca_dk": {"type": "number", "description": "Parça başına işleme süresi, dk (kapasiteyi adede çevirmek için)."},
            "isler": {
                "type": "array",
                "description": "İş emirleri: ad, adet, islem_dk, hazirlik_dk, tezgah.",
                "items": {"type": "object"},
            },
            "donem_saati": {"type": "number", "description": "Her tezgahın dönemdeki net mevcut saati (verilmezse vardiya ve gün bilgisinden hesaplanır)."},
            "operasyonlar_dk": {"type": "array", "description": "Seri operasyon süreleri, dk.", "items": {"type": "number"}},
            "parti_adedi": {"type": "number", "description": "Parti adedi."},
            "islem_dk": {"type": "number", "description": "Parça başına işleme süresi, dk (termin için)."},
            "hazirlik_dk": {"type": "number", "description": "Tezgah başına hazırlık süresi, dk. Varsayılan 0."},
            "baslangic": {"type": "string", "description": "Başlangıç tarihi YYYY-AA-GG (isteğe bağlı)."},
            "tatiller": {"type": "array", "description": "Çalışılmayan tarihler YYYY-AA-GG listesi.", "items": {"type": "string"}},
            "hafta_sonu_calisilir": {"type": "boolean", "description": "Cumartesi ve pazar çalışılıyor mu. Varsayılan hayır."},
            "gunluk_saat": {"type": "number", "description": "Termin için günlük toplam çalışma saati (verilmezse vardiya bilgisinden)."},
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


def _liste(p: dict, ad: str):
    v = p.get(ad)
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{ad} geçerli bir liste olmalı; hesap yapılamadı.")
    return v


def _kullanim(p: dict) -> float:
    k = _n(p, "kullanim_orani", "Kullanım oranı", varsayilan=0.85, alt=0, ust=100)
    return k / 100.0 if k > 1.0 else k


def _gunluk_saat(p: dict) -> tuple:
    v = _n(p, "vardiya_sayisi", "Vardiya sayısı", varsayilan=1.0, alt=0, ust=3)
    s = _n(p, "vardiya_saati", "Vardiya saati", varsayilan=8.0, alt=0, ust=24)
    return v * s, v, s


def _kapasite(p: dict) -> str:
    m = _n(p, "tezgah_sayisi", "Tezgah sayısı", zorunlu=True, alt=0, ust=1e5)
    gs, v, s = _gunluk_saat(p)
    gun = _n(p, "gun_sayisi", "Gün sayısı", varsayilan=22.0, alt=0, ust=366)
    k = _kullanim(p)
    if gs > 24:
        raise _Hata("Günlük toplam çalışma 24 saati aşamaz; hesap yapılamadı.")
    saat = m * gs * gun * k
    sonuc = (f"{_f(m, 0)} tezgah, günde {_f(v, 0)} vardiya x {_f(s, 1)} saat, dönemde {_f(gun, 0)} gün, kullanım yüzde {_f(k * 100, 1)}: "
             f"net kapasite {_f(saat, 1)} makine saati (günlük {_f(saat / gun, 2)} saat). ")
    pk = _n(p, "parca_dk", "Parça süresi", alt=0, ust=1e7)
    if pk is not None:
        sonuc += f"Parça süresi {_f(pk, 2)} dk ise dönemde en çok {_f(saat * 60.0 / pk, 0)} adet (hazırlık süreleri düşülmeden). "
    return sonuc + "Ön hesaptır."


def _yuk(p: dict) -> str:
    isler = _liste(p, "isler")
    if not isinstance(isler, list) or not isler:
        raise _Hata("İş emirleri listesi gerekli (ad, adet, islem_dk, hazirlik_dk, tezgah); hesap yapılamadı.")
    gs, _v, _s = _gunluk_saat(p)
    gun = _n(p, "gun_sayisi", "Gün sayısı", varsayilan=22.0, alt=0, ust=366)
    k = _kullanim(p)
    mevcut = _n(p, "donem_saati", "Dönem saati", varsayilan=gs * gun * k, alt=0, ust=1e6)
    yuk: dict = {}
    for i, e in enumerate(isler, 1):
        if not isinstance(e, dict):
            raise _Hata(f"{i}. iş emri geçersiz; hesap yapılamadı.")
        tz = str(e.get("tezgah") or "").strip()
        if not tz:
            raise _Hata(f"{i}. iş emri için tezgah adı gerekli; hesap yapılamadı.")
        adet = _n(e, "adet", f"{i}. iş adedi", zorunlu=True, alt=0, ust=1e9)
        t = _n(e, "islem_dk", f"{i}. iş işleme süresi", zorunlu=True, alt=0, ust=1e7)
        h = _n(e, "hazirlik_dk", f"{i}. iş hazırlık süresi", varsayilan=0.0, alt=-1, ust=1e7)
        yuk[tz] = yuk.get(tz, 0.0) + (adet * t + h) / 60.0
    parca = []
    for tz, sa in sorted(yuk.items(), key=lambda kv: -kv[1]):
        parca.append(f"{tz}: {_f(sa, 2)} saat, doluluk yüzde {_f(sa / mevcut * 100.0, 1)}")
    en = max(yuk.items(), key=lambda kv: kv[1])
    s = (f"Tezgah başına mevcut {_f(mevcut, 1)} saat (günde {_f(gs, 1)} saat, {_f(gun, 0)} gün, kullanım yüzde {_f(k * 100, 1)}). Yükler: " + "; ".join(parca) + f". En yüklü tezgah {en[0]}. ")
    asan = [tz for tz, sa in yuk.items() if sa > mevcut]
    if asan:
        s += "Kapasiteyi aşan tezgahlar: " + ", ".join(asan) + " (yüzde 100 üstü: fazla mesai, ek tezgah ya da termin kaydırma gerekir). "
    else:
        s += "Hiçbir tezgah kapasiteyi aşmıyor. "
    return s + "Toplam yük kapasiteyle kıyaslanır, iş sırası ve bekleme hesaba katılmadı. Ön hesaptır."


def _hat(p: dict) -> str:
    ops = _liste(p, "operasyonlar_dk")
    if not isinstance(ops, list) or len(ops) < 1:
        raise _Hata("Operasyon süreleri listesi gerekli; hesap yapılamadı.")
    try:
        t = [float(x) for x in ops]
    except (TypeError, ValueError):
        raise _Hata("Operasyon süreleri sayı olmalı; hesap yapılamadı.")
    if any((not math.isfinite(x)) or x <= 0 for x in t):
        raise _Hata("Operasyon süreleri sıfırdan büyük olmalı; hesap yapılamadı.")
    N = _n(p, "parti_adedi", "Parti adedi", alt=0, ust=1e9)
    top, tmax = sum(t), max(t)
    k = len(t)
    isaret = t.index(tmax) + 1
    verim = top / (k * tmax) * 100.0
    s = (f"{k} operasyon, toplam {_f(top, 2)} dk. Darboğaz {isaret}. operasyon ({_f(tmax, 2)} dk): hattın çevrim süresi {_f(tmax, 2)} dk, saatte en çok {_f(60.0 / tmax, 2)} parça. "
         f"Hat dengeleme verimi yüzde {_f(verim, 1)} (yüzde 100 mükemmel denge). ")
    if N is not None:
        seri = N * top
        boru = top + (N - 1) * tmax
        s += (f"{_f(N, 0)} adetlik parti: komple aktarmada (her operasyon tüm partiyi bitirir, sonra ilerler) {_f(seri, 1)} dk ({_f(seri / 60.0, 2)} saat); "
              f"parçaları tek tek aktarınca (hat akışı) {_f(boru, 1)} dk ({_f(boru / 60.0, 2)} saat). ")
    return s + "Tezgahlar arası bekleme, arıza ve hazırlık süreleri dahil değildir. Ön hesaptır."


def _tarih(v, ad: str) -> _dt.date:
    try:
        return _dt.date.fromisoformat(str(v).strip())
    except ValueError:
        raise _Hata(f"{ad} YYYY-AA-GG biçiminde olmalı; hesap yapılamadı.")


def _termin(p: dict) -> str:
    N = _n(p, "parti_adedi", "Parti adedi", zorunlu=True, alt=0, ust=1e9)
    t = _n(p, "islem_dk", "İşleme süresi", zorunlu=True, alt=0, ust=1e7)
    h = _n(p, "hazirlik_dk", "Hazırlık süresi", varsayilan=0.0, alt=-1, ust=1e7)
    m = _n(p, "tezgah_sayisi", "Tezgah sayısı", varsayilan=1.0, alt=0, ust=1e5)
    gs, v, s_ = _gunluk_saat(p)
    gsaat = _n(p, "gunluk_saat", "Günlük saat", varsayilan=gs, alt=0, ust=24)
    k = _kullanim(p)
    adet_tz = math.ceil(N / m)
    dk = h + adet_tz * t
    gunluk_net = gsaat * k * 60.0
    gun = math.ceil(dk / gunluk_net - 1e-9)
    s = (f"{_f(N, 0)} adet, {_f(m, 0)} tezgah (tezgah başına {adet_tz} adet), işleme {_f(t, 2)} dk, hazırlık {_f(h, 1)} dk: tezgah başına {_f(dk / 60.0, 2)} saat. "
         f"Günlük net {_f(gunluk_net / 60.0, 2)} saat (günde {_f(gsaat, 1)} saat, kullanım yüzde {_f(k * 100, 1)}): {gun} iş günü. ")
    b = p.get("baslangic")
    if b:
        d = _tarih(b, "Başlangıç tarihi")
        tat = _liste(p, "tatiller") or []
        if not isinstance(tat, list):
            raise _Hata("Tatiller bir liste olmalı; hesap yapılamadı.")
        tatil = {_tarih(x, "Tatil tarihi") for x in tat}
        hs = p.get("hafta_sonu_calisilir")
        hs = hs if isinstance(hs, bool) else str(hs).strip().lower() in ("1", "true", "evet")

        def calisir(g):
            return g not in tatil and (hs or g.weekday() < 5)

        kalan = gun
        g = d
        son = None
        for _ in range(3650):
            if calisir(g):
                kalan -= 1
                son = g
                if kalan == 0:
                    break
            g += _dt.timedelta(days=1)
        if kalan != 0:
            raise _Hata("Bitiş tarihi bulunamadı (tatil listesi çok uzun); hesap yapılamadı.")
        s += f"Başlangıç {d.isoformat()} (ilk gün dahil), hafta sonu {'çalışılıyor' if hs else 'çalışılmıyor'}, {len(tatil)} tatil: tahmini bitiş {son.isoformat()}. "
    return s + "Malzeme bekleme, arıza ve diğer işlerle çakışma dahil değildir. Ön hesaptır."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"kapasite": _kapasite, "tezgah_yuku": _yuk, "hat_akisi": _hat, "termin": _termin}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: kapasite, tezgah_yuku, hat_akisi, termin."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
