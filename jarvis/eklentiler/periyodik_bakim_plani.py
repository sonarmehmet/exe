"""Periyodik bakım planı: MTBF/MTTR ve hazır bulunurluk, bakım takvimi, yedek parça yeniden sipariş noktası (S049)."""

from __future__ import annotations

import datetime as _dt
import json
import math
from statistics import NormalDist

PLUGIN = {
    "name": "periyodik_bakim_plani",
    "description": (
        "Periyodik bakım planlama yardımcısı. islem=mtbf_mttr: arıza sayısı, toplam çalışma süresi ve onarım sürelerinden MTBF, MTTR, hazır bulunurluk (availability) ve verilen süre için güvenilirlik (üstel dağılım varsayımıyla). "
        "islem=takvim: bakım görevlerinin (ad, periyot gün ya da periyot saat, son yapılma tarihi) bir sonraki tarihini, kalan günü ve gecikmeyi verir; saat bazlı görevler günlük çalışma saatinden çevrilir. "
        "islem=yedek_parca: günlük tüketim, tedarik süresi ve hizmet seviyesinden emniyet stoğu ve yeniden sipariş noktası. "
        "Örnekler: '3 arıza, 1500 saat çalışma, onarımlar 4, 6, 5 saat MTBF', 'yağlama 30 günde bir son 20 Kasım takvim', 'parça günde 0,5 adet tedarik 14 gün yeniden sipariş noktası'. "
        "Süreler, periyotlar, tüketim ve hizmet seviyesi sendendir, üretici bakım kılavuzundan ve kendi kayıtlarından alınmalıdır; uydurmam. "
        "Üstel dağılım sabit arıza oranı varsayar, aşınan parçalarda geçerli değildir. Sonuç ön plandır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["mtbf_mttr", "takvim", "yedek_parca"], "description": "Yapılacak hesap."},
            "ariza_sayisi": {"type": "number", "description": "Dönemdeki arıza sayısı."},
            "calisma_suresi": {"type": "number", "description": "Dönemde toplam çalışma süresi (arıza süreleri hariç), saat."},
            "onarim_sureleri": {"type": "array", "description": "Her arızanın onarım süresi, saat.", "items": {"type": "number"}},
            "sure": {"type": "number", "description": "Güvenilirlik için süre, saat."},
            "gorevler": {"type": "array", "description": "Bakım görevleri: [{ad, periyot_gun veya periyot_saat, son_yapilan YYYY-AA-GG}].", "items": {"type": "object"}},
            "bugun": {"type": "string", "description": "Bugünün tarihi YYYY-AA-GG (verilmezse sistem tarihi)."},
            "gunluk_calisma_saati": {"type": "number", "description": "Saat bazlı periyotları güne çevirmek için günlük çalışma saati. Varsayılan 8."},
            "uyari_gun": {"type": "number", "description": "Yaklaşan olarak işaretlenecek kalan gün. Varsayılan 7."},
            "gunluk_tuketim": {"type": "number", "description": "Parçanın günlük ortalama tüketimi (adet/gün)."},
            "tuketim_sapmasi": {"type": "number", "description": "Günlük tüketimin standart sapması (verilmezse emniyet stoğu 0 sayılır)."},
            "tedarik_suresi_gun": {"type": "number", "description": "Tedarik süresi, gün."},
            "hizmet_seviyesi": {"type": "number", "description": "İstenen hizmet seviyesi, 0 ile 1 arası ya da yüzde. Varsayılan 0,95."},
            "mevcut_stok": {"type": "number", "description": "Mevcut stok, adet (isteğe bağlı kontrol)."},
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


def _mtbf(p: dict) -> str:
    n = _n(p, "ariza_sayisi", "Arıza sayısı", zorunlu=True, alt=0, ust=1e9)
    t = _n(p, "calisma_suresi", "Toplam çalışma süresi", zorunlu=True, alt=0, ust=1e12)
    on = p.get("onarim_sureleri")
    if isinstance(on, str):
        try:
            on = json.loads(on)
        except ValueError:
            raise _Hata("Onarım süreleri geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(on, list) or not on:
        raise _Hata("Onarım süreleri listesi gerekli; hesap yapılamadı.")
    try:
        on = [float(x) for x in on]
    except (TypeError, ValueError):
        raise _Hata("Onarım süreleri sayı olmalı; hesap yapılamadı.")
    if any((not math.isfinite(x)) or x < 0 for x in on):
        raise _Hata("Onarım süreleri sıfır ya da pozitif sayı olmalı; hesap yapılamadı.")
    if int(n) != n or len(on) != int(n):
        raise _Hata(f"Arıza sayısı ({_f(n, 0)}) ile onarım süresi sayısı ({len(on)}) uyuşmuyor; hesap yapılamadı.")
    mtbf = t / n
    mttr = sum(on) / n
    a = mtbf / (mtbf + mttr)
    lam = 1.0 / mtbf
    s = (f"{_f(n, 0)} arıza, toplam çalışma {_f(t, 1)} saat: MTBF {_f(mtbf, 1)} saat (arıza oranı {_f(lam, 5)} 1/saat). "
         f"Toplam onarım {_f(sum(on), 1)} saat: MTTR {_f(mttr, 2)} saat. Hazır bulunurluk MTBF / (MTBF + MTTR) = {_f(a, 5)} (yüzde {_f(a * 100.0, 3)}). ")
    sr = _n(p, "sure", "Güvenilirlik süresi", alt=0, ust=1e12)
    if sr is not None:
        s += f"{_f(sr, 1)} saat boyunca arızasız çalışma olasılığı (üstel dağılım) {_f(math.exp(-sr / mtbf), 4)}. "
    return s + "MTBF sabit arıza oranı varsayar; aşınma kaynaklı arızalarda süreye bağlı (Weibull) analiz gerekir. Ön hesaptır."


def _tarih(v, ad: str) -> _dt.date:
    try:
        return _dt.date.fromisoformat(str(v).strip())
    except ValueError:
        raise _Hata(f"{ad} YYYY-AA-GG biçiminde olmalı; hesap yapılamadı.")


def _takvim(p: dict) -> str:
    g = p.get("gorevler")
    if isinstance(g, str):
        try:
            g = json.loads(g)
        except ValueError:
            raise _Hata("Görevler geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(g, list) or not g:
        raise _Hata("Görev listesi gerekli ([{ad, periyot_gun, son_yapilan}]); hesap yapılamadı.")
    bugun = _tarih(p["bugun"], "Bugün") if p.get("bugun") else _dt.date.today()
    gs = _n(p, "gunluk_calisma_saati", "Günlük çalışma saati", varsayilan=8.0, alt=0, ust=24)
    uy = _n(p, "uyari_gun", "Uyarı günü", varsayilan=7.0, alt=-1, ust=3650)
    satir = []
    for i, t in enumerate(g, 1):
        if not isinstance(t, dict):
            raise _Hata(f"{i}. görev geçersiz; hesap yapılamadı.")
        ad = str(t.get("ad") or f"{i}. görev")
        pg = _n(t, "periyot_gun", f"{ad} periyodu (gün)", alt=0, ust=36500)
        ps = _n(t, "periyot_saat", f"{ad} periyodu (saat)", alt=0, ust=1e7)
        if pg is None and ps is None:
            raise _Hata(f"{ad}: periyot_gun ya da periyot_saat gerekli; hesap yapılamadı.")
        gun = pg if pg is not None else math.ceil(ps / gs - 1e-9)
        son = _tarih(t.get("son_yapilan"), f"{ad} son yapılma tarihi")
        sonraki = son + _dt.timedelta(days=int(gun))
        kalan = (sonraki - bugun).days
        satir.append((kalan, ad, int(gun), sonraki, pg is None))
    satir.sort(key=lambda x: x[0])
    parca = []
    for kalan, ad, gun, sonraki, saatli in satir:
        if kalan < 0:
            d = f"{-kalan} gün gecikmiş"
        elif kalan == 0:
            d = "bugün yapılmalı"
        elif kalan <= uy:
            d = f"{kalan} gün kaldı (yaklaşıyor)"
        else:
            d = f"{kalan} gün kaldı"
        parca.append(f"{ad}: periyot {gun} gün{' (saatten çevrildi)' if saatli else ''}, sonraki {sonraki.isoformat()}, {d}")
    gec = sum(1 for x in satir if x[0] < 0)
    return (f"Bugün {bugun.isoformat()}, {len(satir)} görev, {gec} gecikmiş. Tarihe göre sıralı: " + "; ".join(parca)
            + f". Saat bazlı periyotlar günlük {_f(gs, 1)} saat çalışmayla güne çevrildi, gerçek çalışma saati farklıysa sayaç değerine göre planla. Ön plandır.")


def _parca(p: dict) -> str:
    d = _n(p, "gunluk_tuketim", "Günlük tüketim", zorunlu=True, alt=0, ust=1e9)
    L = _n(p, "tedarik_suresi_gun", "Tedarik süresi", zorunlu=True, alt=0, ust=3650)
    sg = _n(p, "tuketim_sapmasi", "Tüketim sapması", varsayilan=0.0, alt=-1, ust=1e9)
    sl = _n(p, "hizmet_seviyesi", "Hizmet seviyesi", varsayilan=0.95, alt=0, ust=100)
    if sl > 1.0:
        sl /= 100.0
    if not 0.5 <= sl < 1.0:
        raise _Hata("Hizmet seviyesi 0,5 ile 1 arasında (ya da yüzde) olmalı; hesap yapılamadı.")
    z = NormalDist().inv_cdf(sl)
    ss = z * sg * math.sqrt(L)
    rop = d * L + ss
    s = (f"Günlük tüketim {_f(d, 3)}, tedarik süresi {_f(L, 0)} gün: tedarik süresi talebi {_f(d * L, 2)} adet. Hizmet seviyesi yüzde {_f(sl * 100.0, 1)} (z {_f(z, 3)}), günlük sapma {_f(sg, 3)}: "
         f"emniyet stoğu {_f(ss, 2)} adet, yeniden sipariş noktası {_f(rop, 2)} adet, yani stok {math.ceil(rop - 1e-9)} adede inince sipariş ver. ")
    ms = _n(p, "mevcut_stok", "Mevcut stok", alt=-1, ust=1e12)
    if ms is not None:
        s += (f"Mevcut stok {_f(ms, 0)} adet: " + ("yeniden sipariş noktasının altında, şimdi sipariş ver. " if ms <= rop else "yeniden sipariş noktasının üstünde. "))
    return s + "Tüketim normal dağılımlı ve tedarik süresi sabit varsayıldı; kritik parçada sapma ve tedarik belirsizliği için ek stok düşün. Ön hesaptır."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"mtbf_mttr": _mtbf, "takvim": _takvim, "yedek_parca": _parca}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: mtbf_mttr, takvim, yedek_parca."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
