"""Isı yalıtımı ön hesapları: U değeri, ısı kaybı, gerekli yalıtım kalınlığı, yüzey sıcaklığı, yoğuşma kontrolü (S011)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "isi_yalitimi_hesabi",
    "description": (
        "Isı yalıtımı ön hesapları, katman katman. islem=u_degeri: katmanlardan U değeri ve R. islem=isi_kaybi: U x alan x sıcaklık farkı. "
        "islem=gerekli_kalinlik: hedef U için eklenecek yalıtım kalınlığı. islem=yuzey_sicakligi: iç yüzey sıcaklığı ve küf/yoğuşma riski. "
        "islem=yogusma: katman arası su buharı yoğuşma kontrolü (Glaser, basitleştirilmiş). "
        "Örnekler: '20 cm tuğla ve 5 cm EPS duvarın U değeri', 'U değeri 0,4 olsun kaç cm yalıtım', 'bu duvar küf yapar mı'. "
        "Her katmanın ısı iletkenliği (lambda) ve gerekirse buhar difüzyon direnci (mu) malzeme kataloğundan gelir, sen ver; uydurmam. "
        "Sonuç, TS 825 ya da resmî enerji kimlik belgesi hesabının yerine geçmez; ön boyutlandırmadır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["u_degeri", "isi_kaybi", "gerekli_kalinlik", "yuzey_sicakligi", "yogusma"], "description": "Yapılacak hesap."},
            "katmanlar": {
                "type": "array",
                "description": "İçten dışa katmanlar.",
                "items": {
                    "type": "object",
                    "properties": {
                        "ad": {"type": "string", "description": "Katman adı, örn. tuğla."},
                        "kalinlik_mm": {"type": "number", "description": "Kalınlık milimetre."},
                        "lambda_wmk": {"type": "number", "description": "Isı iletkenliği W/mK."},
                        "mu": {"type": "number", "description": "Buhar difüzyon direnç sayısı (yoğuşma için)."},
                    },
                    "required": ["kalinlik_mm", "lambda_wmk"],
                },
            },
            "yon": {"type": "string", "enum": ["duvar", "cati_yukari", "zemin_asagi"], "description": "Isı akış yönü: yüzey dirençlerini belirler. Varsayılan duvar."},
            "rsi": {"type": "number", "description": "İç yüzey direnci m2K/W (yon yerine)."},
            "rse": {"type": "number", "description": "Dış yüzey direnci m2K/W."},
            "alan_m2": {"type": "number", "description": "Yüzey alanı m2 (isi_kaybi)."},
            "ic_c": {"type": "number", "description": "İç sıcaklık °C."},
            "dis_c": {"type": "number", "description": "Dış sıcaklık °C."},
            "ic_nem_yuzde": {"type": "number", "description": "İç bağıl nem yüzde."},
            "dis_nem_yuzde": {"type": "number", "description": "Dış bağıl nem yüzde (yoğuşma için)."},
            "hedef_u": {"type": "number", "description": "Hedef U değeri W/m2K (gerekli_kalinlik)."},
            "yalitim_lambda": {"type": "number", "description": "Eklenecek yalıtım malzemesinin lambda değeri W/mK."},
        },
        "required": ["islem"],
    },
}

# ISO 6946 yüzey dirençleri (m2K/W): iç yüzey ısı akış yönüne göre, dış yüzey 0,04
YUZEY = {"duvar": (0.13, 0.04), "cati_yukari": (0.10, 0.04), "zemin_asagi": (0.17, 0.04)}


class _Hata(Exception):
    pass


def _n(p: dict, ad: str, etiket: str, *, zorunlu: bool = False, varsayilan: float | None = None, alt: float | None = None, ust: float | None = None) -> float | None:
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
    if (alt is not None and x < alt) or (ust is not None and x > ust):
        raise _Hata(f"{etiket} {alt} ile {ust} arasında olmalı; hesap yapılamadı.")
    return x


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _katmanlar(p: dict, mu_gerekli: bool = False, bos_ok: bool = False) -> list[dict]:
    ham = p.get("katmanlar")
    if isinstance(ham, str):
        try:
            ham = json.loads(ham)
        except ValueError:
            raise _Hata("Katmanlar geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(ham, list) or not ham:
        if bos_ok:
            return []
        raise _Hata("En az bir katman (kalinlik_mm ve lambda_wmk ile) gerekli; hesap yapılamadı.")
    out = []
    for i, k in enumerate(ham, 1):
        if not isinstance(k, dict):
            raise _Hata(f"{i}. katman geçerli değil; hesap yapılamadı.")
        d = _n(k, "kalinlik_mm", f"{i}. katman kalınlığı", zorunlu=True, alt=0.01, ust=5000)
        lam = _n(k, "lambda_wmk", f"{i}. katman ısı iletkenliği (lambda)", zorunlu=True, alt=0.005, ust=500)
        mu = _n(k, "mu", f"{i}. katman buhar direnç sayısı (mu)", zorunlu=mu_gerekli, alt=0.1, ust=1e7)
        out.append({"ad": str(k.get("ad") or f"{i}. katman")[:40], "d": d / 1000.0, "lam": lam, "mu": mu})
    return out


def _yuzey(p: dict) -> tuple[float, float]:
    yon = str(p.get("yon") or "duvar").strip().lower()
    if yon not in YUZEY:
        raise _Hata("Yön duvar, cati_yukari ya da zemin_asagi olmalı; hesap yapılamadı.")
    rsi, rse = YUZEY[yon]
    return _n(p, "rsi", "İç yüzey direnci", varsayilan=rsi, alt=0.0, ust=1), _n(p, "rse", "Dış yüzey direnci", varsayilan=rse, alt=0.0, ust=1)


def _psat(t: float) -> float:
    return 610.94 * math.exp(17.625 * t / (t + 243.04))


def _cigleme(t: float, rh: float) -> float:
    x = math.log(rh / 100.0 * _psat(t) / 610.94)
    return 243.04 * x / (17.625 - x)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem in ("u_degeri", "isi_kaybi", "yuzey_sicakligi", "yogusma"):
            kat = _katmanlar(p, mu_gerekli=(islem == "yogusma"))
            rsi, rse = _yuzey(p)
            rler = [k["d"] / k["lam"] for k in kat]
            r = rsi + sum(rler) + rse
            u = 1.0 / r
            satir = ", ".join(f"{k['ad']} R={_f(x, 3)}" for k, x in zip(kat, rler))
            if islem == "u_degeri":
                return f"Katmanlar: {satir}. Rsi {_f(rsi, 2)}, Rse {_f(rse, 2)}. Toplam R = {_f(r, 3)} m2K/W, U = {_f(u, 3)} W/m2K. Yüzey dirençleri ISO 6946 tipik değerleridir. Ön hesaptır."
            ic = _n(p, "ic_c", "İç sıcaklık", zorunlu=True, alt=-30, ust=50)
            dis = _n(p, "dis_c", "Dış sıcaklık", zorunlu=True, alt=-60, ust=60)
            if islem == "isi_kaybi":
                a = _n(p, "alan_m2", "Alan", zorunlu=True, alt=0.01, ust=10000000)
                q = u * a * (ic - dis)
                return f"U {_f(u, 3)} W/m2K, alan {_f(a, 1)} m2, sıcaklık farkı {_f(ic - dis, 1)} K: ısı kaybı {_f(q, 0)} W = {_f(q / 1000, 2)} kW. Ön hesaptır; köprüler ve hava sızıntısı dahil değildir."
            rh = _n(p, "ic_nem_yuzde", "İç bağıl nem", zorunlu=True, alt=1, ust=99)
            if ic <= dis:
                raise _Hata("İç sıcaklık dış sıcaklıktan yüksek olmalı; hesap yapılamadı.")
            if islem == "yuzey_sicakligi":
                tsi = ic - u * rsi * (ic - dis)
                td = _cigleme(ic, rh)
                frsi = (tsi - dis) / (ic - dis)
                durum = "yüzey çiğlenme noktasının üstünde, yüzey yoğuşması beklenmez" if tsi > td else "yüzey çiğlenme noktasının altında, yüzeyde yoğuşma ve küf riski var"
                return (
                    f"U {_f(u, 3)}, iç {_f(ic, 1)} °C yüzde {_f(rh, 0)} nem, dış {_f(dis, 1)} °C: iç yüzey sıcaklığı {_f(tsi, 1)} °C, çiğlenme noktası {_f(td, 1)} °C, sıcaklık faktörü {_f(frsi, 2)}; {durum}. "
                    "Küf riski için ayrıca yüzde 80 yüzey nemi ölçütü ve ısı köprüleri değerlendirilmelidir. Ön hesaptır."
                )
            reh = _n(p, "dis_nem_yuzde", "Dış bağıl nem", zorunlu=True, alt=1, ust=100)
            pi = rh / 100.0 * _psat(ic)
            pe = reh / 100.0 * _psat(dis)
            sd = [(k["mu"] * k["d"]) for k in kat]
            sdt = sum(sd)
            if sdt <= 0:
                raise _Hata("Buhar direnç sayıları geçersiz; hesap yapılamadı.")
            # arayüzlerdeki sıcaklık ve buhar basıncı (iç yüzeyden dışa)
            rc, sc, sorun = rsi, 0.0, []
            for i, k in enumerate(kat[:-1]):
                rc += rler[i]
                sc += sd[i]
                t_i = ic - (ic - dis) * rc / r
                p_i = pi - (pi - pe) * sc / sdt
                if p_i > _psat(t_i):
                    sorun.append(f"{k['ad']} ile {kat[i + 1]['ad']} arası")
            if not sorun:
                return (
                    f"Katman arası kontrol (Glaser, basitleştirilmiş): iç {_f(ic, 1)} °C yüzde {_f(rh, 0)}, dış {_f(dis, 1)} °C yüzde {_f(reh, 0)}. "
                    f"Katman arayüzlerinde buhar basıncı doymuş değeri aşmıyor, yoğuşma beklenmez. Toplam eşdeğer hava tabakası kalınlığı {_f(sdt, 1)} m. Yoğuşma miktarı ve yıllık denge hesaplanmadı. Ön hesaptır."
                )
            return (
                f"Yoğuşma riski var: buhar basıncı doymuş değeri aşıyor: {', '.join(sorun)}. Çözüm olarak sıcak tarafa buhar kesici koymak ya da yalıtımı dış tarafa almak düşünülebilir. "
                f"Basitleştirilmiş Glaser kontrolüdür; yoğuşan miktarı ve kuruma dengesini hesaplamaz, kesin karar için ayrıntılı hesap gerekir."
            )
        if islem == "gerekli_kalinlik":
            ut = _n(p, "hedef_u", "Hedef U", zorunlu=True, alt=0.01, ust=10)
            lam = _n(p, "yalitim_lambda", "Yalıtım lambda değeri", zorunlu=True, alt=0.005, ust=1)
            kat = _katmanlar(p, bos_ok=True)
            rsi, rse = _yuzey(p)
            mevcut = rsi + rse + sum(k["d"] / k["lam"] for k in kat)
            gerekli = 1.0 / ut - mevcut
            if gerekli <= 0:
                return f"Mevcut katmanlar ve yüzey dirençleri zaten R = {_f(mevcut, 3)} m2K/W (U = {_f(1 / mevcut, 3)}); hedef U {_f(ut, 3)} sağlanıyor, ek yalıtım gerekmez."
            d = gerekli * lam * 1000.0
            return (
                f"Hedef U {_f(ut, 3)} W/m2K için toplam R = {_f(1 / ut, 3)} gerekir; mevcut R {_f(mevcut, 3)}. Eksik R {_f(gerekli, 3)} m2K/W, lambda {_f(lam, 3)} ile "
                f"yaklaşık {_f(d, 1)} mm ({_f(d / 10, 1)} cm) yalıtım gerekir. Piyasadaki bir üst standart kalınlığa yuvarla. Ön hesaptır."
            )
        return "Geçerli bir işlem belirlenemedi. İşlemler: u_degeri, isi_kaybi, gerekli_kalinlik, yuzey_sicakligi, yogusma."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
