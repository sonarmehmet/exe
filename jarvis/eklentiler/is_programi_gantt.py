"""İş programı: CPM kritik yol, bolluk, bağımlılık, takvim tarihleri, PERT olasılığı ve metin Gantt (S060)."""

from __future__ import annotations

import datetime as _dt
import json
import math
import re
from statistics import NormalDist

PLUGIN = {
    "name": "is_programi_gantt",
    "description": (
        "İş programı ve kritik yol (CPM) hesaplar. islem=hesapla: işler [{id, ad, sure (gün) ya da {iyimser, olasi, kotumser}, onceller}] ; önceller iş kimlikleri listesidir, gecikme için {id, gecikme} (gün, eksi ise bindirme) yazılabilir (bitiş-başlangıç ilişkisi). "
        "En erken ve en geç başlangıç/bitiş, bolluk, kritik yol, proje süresi ve metin Gantt çubukları verir. "
        "baslangic_tarihi (YYYY-AA-GG) verilirse iş günü kaydırmasıyla gerçek takvim tarihleri üretilir; cumartesi ve pazar çalışılmaz (hafta_sonu_calisilir true ise çalışılır), tatiller listesi verilirse atlanır. "
        "Üç süreli (PERT) girdide beklenen süre (iyimser + 4 olası + kötümser) / 6 ve kritik yol sapması hesaplanır, hedef_sure verilirse tamamlanma olasılığı çıkar. "
        "Örnekler: 'kazı 5 gün, temel kazıdan sonra 10 gün, duvar temelden sonra 8 gün kritik yol', 'iş programı 1 Mart başlangıç'. "
        "Süreler ve ilişkiler sendendir; kaynak (işçi) kısıtı, kaynak dengeleme, hava koşulu ve resmi tatiller verilmedikçe hesaba katılmaz. Ön programdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["hesapla"], "description": "İşlem; yalnız hesapla (varsayılan)."},
            "isler": {"type": "array", "description": "İşler [{id, ad, sure, onceller}].", "items": {"type": "object"}},
            "baslangic_tarihi": {"type": "string", "description": "Proje başlangıç tarihi YYYY-AA-GG (isteğe bağlı)."},
            "hafta_sonu_calisilir": {"type": "boolean", "description": "Cumartesi ve pazar çalışılır mı. Varsayılan hayır."},
            "tatiller": {"type": "array", "description": "Çalışılmayacak tarihler YYYY-AA-GG listesi.", "items": {"type": "string"}},
            "hedef_sure": {"type": "number", "description": "PERT için hedef proje süresi (gün)."},
        },
        "required": [],
    },
}


class _Hata(Exception):
    pass


def _f(x: float, nd: int = 1) -> str:
    s = f"{x:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", ",")


def _n(v, etiket, *, alt=0.0, ust=1e6, alt_dahil=True):
    try:
        x = float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if isinstance(v, bool) or not math.isfinite(x) or x > ust or (x < alt if alt_dahil else x <= alt):
        raise _Hata(f"{etiket} geçerli aralıkta olmalı; hesap yapılamadı.")
    return x


def _t(v) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v if v is not None else "")).strip()[:50]


def _tarih(s, etiket):
    try:
        return _dt.date.fromisoformat(str(s).strip())
    except ValueError:
        raise _Hata(f"{etiket} YYYY-AA-GG biçiminde geçerli bir tarih olmalı; hesap yapılamadı.")


def _is_gunu_tarih(bas: _dt.date, gun: float, calisma, tatil):
    """bas tarihinden 'gun' iş günü sonraki tarih (0 = bas'ın ilk çalışma günü)."""
    d = bas
    while not calisma(d):
        d += _dt.timedelta(days=1)
    k = int(math.floor(gun + 1e-9))
    while k > 0:
        d += _dt.timedelta(days=1)
        if calisma(d):
            k -= 1
    return d


def _hesapla(p: dict) -> str:
    ham = p.get("isler")
    if isinstance(ham, str):
        try:
            ham = json.loads(ham)
        except ValueError:
            raise _Hata("İşler geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(ham, list) or not ham:
        raise _Hata("İşler listesi gerekli; hesap yapılamadı.")
    if len(ham) > 500:
        raise _Hata("En çok 500 iş girilebilir; hesap yapılamadı.")
    isler = {}
    sira = []
    pert = False
    for i, r in enumerate(ham, 1):
        if not isinstance(r, dict):
            raise _Hata(f"{i}. iş {{id, ad, sure, onceller}} biçiminde olmalı; hesap yapılamadı.")
        k = _t(r.get("id") if r.get("id") not in (None, "") else i)
        if k in isler:
            raise _Hata(f"{k} kimliği birden fazla iş için kullanılmış; hesap yapılamadı.")
        s = r.get("sure")
        var = 0.0
        if isinstance(s, dict):
            o = _n(s.get("iyimser"), f"{k} iyimser süre")
            m = _n(s.get("olasi"), f"{k} olası süre")
            kt = _n(s.get("kotumser"), f"{k} kötümser süre")
            if not (o <= m <= kt):
                raise _Hata(f"{k} için iyimser <= olası <= kötümser olmalı; hesap yapılamadı.")
            sure = (o + 4 * m + kt) / 6.0
            var = ((kt - o) / 6.0) ** 2
            pert = True
        else:
            sure = _n(s, f"{k} süre")
        onc = []
        for o in (r.get("onceller") or []):
            if isinstance(o, dict):
                onc.append((_t(o.get("id")), _n(o.get("gecikme", 0), f"{k} gecikme", alt=-1e5)))
            else:
                onc.append((_t(o), 0.0))
        isler[k] = {"ad": _t(r.get("ad")) or k, "sure": sure, "var": var, "onc": onc}
        sira.append(k)
    for k, v in isler.items():
        for o, _g in v["onc"]:
            if o not in isler:
                raise _Hata(f"{k} işinin öncülü {o} listede yok; hesap yapılamadı.")
            if o == k:
                raise _Hata(f"{k} işi kendi öncülü olamaz; hesap yapılamadı.")
    # topolojik sıra
    gelen = {k: len(v["onc"]) for k, v in isler.items()}
    ardil = {k: [] for k in isler}
    for k, v in isler.items():
        for o, g in v["onc"]:
            ardil[o].append((k, g))
    kuyruk = [k for k in sira if gelen[k] == 0]
    topo = []
    while kuyruk:
        k = kuyruk.pop(0)
        topo.append(k)
        for a, _g in ardil[k]:
            gelen[a] -= 1
            if gelen[a] == 0:
                kuyruk.append(a)
    if len(topo) != len(isler):
        kalan = [k for k in sira if k not in topo]
        raise _Hata("İşler arasında döngü var (" + ", ".join(kalan[:6]) + "); kritik yol hesaplanamadı.")
    es, ef = {}, {}
    for k in topo:
        v = isler[k]
        es[k] = max([0.0] + [ef[o] + g for o, g in v["onc"]])
        ef[k] = es[k] + v["sure"]
    T = max(ef.values())
    ls, lf = {}, {}
    for k in reversed(topo):
        lf[k] = min([T] + [ls[a] - g for a, g in ardil[k]])
        ls[k] = lf[k] - isler[k]["sure"]
    bol = {k: ls[k] - es[k] for k in isler}
    kritik = [k for k in topo if abs(bol[k]) < 1e-9]
    # kritik yol zinciri: kritik işlerden başlangıçtan bitişe uzanan
    zincir = [k for k in sira if k in kritik]
    zincir.sort(key=lambda k: (es[k], ef[k]))

    bas = None
    if p.get("baslangic_tarihi") not in (None, ""):
        bas = _tarih(p.get("baslangic_tarihi"), "Başlangıç tarihi")
    hs = bool(p.get("hafta_sonu_calisilir")) and str(p.get("hafta_sonu_calisilir")).lower() not in ("false", "hayır", "hayir", "0")
    tatil = set()
    for t in (p.get("tatiller") or []):
        tatil.add(_tarih(t, "Tatil tarihi"))
    calisma = lambda d: (hs or d.weekday() < 5) and d not in tatil

    olcek = 50.0 / T if T > 50 else 1.0
    satirlar = []
    for k in sorted(sira, key=lambda k: (es[k], ef[k])):
        v = isler[k]
        s = f"{k} {v['ad']}: süre {_f(v['sure'])}, erken {_f(es[k])}-{_f(ef[k])}, geç {_f(ls[k])}-{_f(lf[k])}, bolluk {_f(bol[k])}" + (" (kritik)" if k in kritik else "")
        if bas is not None and v["sure"] > 0:
            d1 = _is_gunu_tarih(bas, es[k], calisma, tatil)
            d2 = _is_gunu_tarih(bas, max(math.floor(es[k] + 1e-9), math.ceil(ef[k] - 1e-9) - 1), calisma, tatil)
            s += f", tarih {d1.strftime('%d.%m.%Y')} - {d2.strftime('%d.%m.%Y')}"
        satirlar.append(s)
    gantt = []
    for k in sorted(sira, key=lambda k: (es[k], ef[k])):
        a = int(round(es[k] * olcek))
        b = max(a + 1, int(round(ef[k] * olcek))) if isler[k]["sure"] > 0 else a + 1
        ch = "=" if k in kritik else "-"
        gantt.append(f"{k[:8]:<8} " + "." * a + ch * (b - a))
    cikti = f"Proje süresi {_f(T)} gün. Kritik yol: " + " > ".join(zincir) + ".\n" + "\n".join(satirlar)
    cikti += "\nGantt (= kritik, - kritik değil, bir birim " + (f"{_f(1 / olcek)} gün" if olcek != 1.0 else "1 gün") + "):\n" + "\n".join(gantt)
    if bas is not None:
        bitis = _is_gunu_tarih(bas, max(0, math.ceil(T - 1e-9) - 1), calisma, tatil)
        cikti += f"\nBaşlangıç {bas.strftime('%d.%m.%Y')}, tahmini bitiş {bitis.strftime('%d.%m.%Y')} ({'hafta sonu dahil' if hs else 'hafta sonu hariç'}, {len(tatil)} tatil)."
    if pert:
        sd = math.sqrt(sum(isler[k]["var"] for k in kritik))
        cikti += f"\nPERT: kritik yol standart sapması {_f(sd, 2)} gün."
        hd = p.get("hedef_sure")
        if hd not in (None, "") and sd > 0:
            hdf = _n(hd, "Hedef süre", alt=0.0, alt_dahil=False)
            cikti += f" {_f(hdf)} günde bitme olasılığı yüzde {_f(NormalDist(T, sd).cdf(hdf) * 100.0, 1)}."
    return cikti + "\nKaynak kısıtı ve resmi tatiller verilmedikçe hesaba katılmadı. Ön programdır."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        return _hesapla(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
