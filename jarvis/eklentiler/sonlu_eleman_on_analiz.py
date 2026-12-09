"""Sonlu eleman ön analizi: 2B kafes ve kiriş çözümü, doğrudan rijitlik (matris) yöntemi (S038)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "sonlu_eleman_on_analiz",
    "description": (
        "Basit sonlu eleman ön analizi, doğrudan rijitlik yöntemiyle. islem=kafes: 2B kafes, düğüm yer değiştirmeleri, çubuk kuvvetleri (çekme artı, basma eksi), mesnet tepkileri ve gerilme. "
        "islem=kiris: tek doğru üzerindeki Euler-Bernoulli kiriş, düğüm çökmeleri ve dönmeleri, mesnet tepkileri, eleman uç kesme ve momentleri. "
        "Birimler N, mm, MPa uyumludur (E MPa, alan mm2, I mm4, kuvvet N, moment N mm, yayılı yük N/mm); başka birim kullanılacaksa hepsi tutarlı olmalı. "
        "Örnek: 'üç düğümlü üçgen kafes, ortadan 10 kN aşağı yük', 'boyu 1000 mm ankastre konsol, uçta 1000 N, EI 2e12'. "
        "Malzeme ve kesit değerlerini sen ver, uydurmam; E verilmezse 210000 MPa varsayılır ve belirtilir. "
        "Kafes: dugumler [{x,y}], elemanlar [{a,b,A_mm2,E_mpa}], mesnetler [{dugum,x,y}] (true ise o yönde tutulu), yukler [{dugum,fx,fy}] (fy yukarı pozitif). "
        "Kiriş: dugumler [{x}], elemanlar [{a,b,EI veya I_mm4 (ve E_mpa),q}] (q yayılı yük N/mm, aşağı pozitif), mesnetler [{dugum,w,teta}], yukler [{dugum,p,m}] (p aşağı pozitif). "
        "Sonuç ön boyutlandırmadır, gerçek projede yapı analiz yazılımıyla doğrulanmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["kafes", "kiris"], "description": "Çözüm türü."},
            "dugumler": {"type": "array", "description": "Düğüm koordinatları, mm. Kafes: x,y. Kiriş: x.", "items": {"type": "object"}},
            "elemanlar": {"type": "array", "description": "Eleman listesi (düğüm numaraları 1'den başlar).", "items": {"type": "object"}},
            "mesnetler": {"type": "array", "description": "Mesnet listesi.", "items": {"type": "object"}},
            "yukler": {"type": "array", "description": "Düğüm yükleri.", "items": {"type": "object"}},
            "elastiklik_mpa": {"type": "number", "description": "Varsayılan E, MPa. Varsayılan 210000."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _s(v, etiket: str, *, zorunlu: bool = True, varsayilan: float = 0.0) -> float:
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
    return x


def _f(x: float, nd: int = 2) -> str:
    if abs(x) < 0.5 * 10 ** (-nd):
        x = 0.0
    return f"{x:.{nd}f}".replace(".", ",")


def _liste(p: dict, ad: str, zorunlu: bool = True) -> list:
    v = p.get(ad)
    if v is None or v == "":
        if zorunlu:
            raise _Hata(f"{ad} listesi gerekli; hesap yapılamadı.")
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{ad} geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list) or any(not isinstance(i, dict) for i in v):
        raise _Hata(f"{ad} nesne listesi olmalı; hesap yapılamadı.")
    return v


def _bool(v) -> bool:
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "evet", "var", "x", "y")
    return bool(v)


def _coz(K: list, F: list, serbest: list) -> list:
    """Serbest serbestlik derecelerinde K u = F çözümü (kısmi pivotlu Gauss)."""
    n = len(serbest)
    A = [[K[i][j] for j in serbest] + [F[i]] for i in serbest]
    ref = max(abs(K[i][i]) for i in serbest) or 1.0
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(A[r][c]))
        if abs(A[piv][c]) < 1e-9 * ref:
            raise _Hata("Sistem kararsız (mekanizma): mesnetler yetersiz ya da bağlantısız düğüm var; hesap yapılamadı.")
        A[c], A[piv] = A[piv], A[c]
        for r in range(c + 1, n):
            m = A[r][c] / A[c][c]
            if m:
                for j in range(c, n + 1):
                    A[r][j] -= m * A[c][j]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (A[r][n] - sum(A[r][j] * x[j] for j in range(r + 1, n))) / A[r][r]
    u = [0.0] * len(F)
    for i, d in zip(serbest, x):
        u[i] = d
    return u


def _dugum_no(v, n: int, etiket: str) -> int:
    try:
        i = int(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} düğüm numarası geçersiz; hesap yapılamadı.")
    if i < 1 or i > n:
        raise _Hata(f"{etiket} düğüm numarası 1 ile {n} arasında olmalı; hesap yapılamadı.")
    return i - 1


def _kafes(p: dict) -> str:
    dug = _liste(p, "dugumler")
    ele = _liste(p, "elemanlar")
    mes = _liste(p, "mesnetler")
    yuk = _liste(p, "yukler", zorunlu=False)
    n = len(dug)
    if n < 2 or not ele:
        raise _Hata("En az iki düğüm ve bir eleman gerekli; hesap yapılamadı.")
    xy = [(_s(d.get("x"), f"{i + 1}. düğüm x"), _s(d.get("y"), f"{i + 1}. düğüm y")) for i, d in enumerate(dug)]
    E0 = _s(p.get("elastiklik_mpa"), "E", zorunlu=False, varsayilan=210000.0)
    N = 2 * n
    K = [[0.0] * N for _ in range(N)]
    bilgi = []
    for k, e in enumerate(ele, 1):
        a, b = _dugum_no(e.get("a"), n, f"{k}. eleman a"), _dugum_no(e.get("b"), n, f"{k}. eleman b")
        if a == b:
            raise _Hata(f"{k}. eleman aynı düğümü iki kez bağlıyor; hesap yapılamadı.")
        A = _s(e.get("A_mm2", e.get("alan_mm2")), f"{k}. eleman alanı")
        E = _s(e.get("E_mpa"), f"{k}. eleman E", zorunlu=False, varsayilan=E0)
        if A <= 0 or E <= 0:
            raise _Hata(f"{k}. eleman alanı ve E pozitif olmalı; hesap yapılamadı.")
        dx, dy = xy[b][0] - xy[a][0], xy[b][1] - xy[a][1]
        L = math.hypot(dx, dy)
        if L <= 0:
            raise _Hata(f"{k}. eleman boyu sıfır; hesap yapılamadı.")
        c, sn = dx / L, dy / L
        kk = E * A / L
        g = [2 * a, 2 * a + 1, 2 * b, 2 * b + 1]
        v = [c, sn, -c, -sn]
        for i in range(4):
            for j in range(4):
                K[g[i]][g[j]] += kk * v[i] * v[j]
        bilgi.append((a, b, c, sn, kk, A))
    tutulu = set()
    for m in mes:
        i = _dugum_no(m.get("dugum"), n, "Mesnet")
        if _bool(m.get("x")):
            tutulu.add(2 * i)
        if _bool(m.get("y")):
            tutulu.add(2 * i + 1)
    if len(tutulu) < 3:
        raise _Hata("Kafesin rijit hareketini önlemek için en az 3 mesnet bileşeni gerekli; hesap yapılamadı.")
    F = [0.0] * N
    for y in yuk:
        i = _dugum_no(y.get("dugum"), n, "Yük")
        F[2 * i] += _s(y.get("fx"), "fx", zorunlu=False)
        F[2 * i + 1] += _s(y.get("fy"), "fy", zorunlu=False)
    serbest = [i for i in range(N) if i not in tutulu]
    u = _coz(K, F, serbest) if serbest else [0.0] * N
    R = {i: sum(K[i][j] * u[j] for j in range(N)) - F[i] for i in tutulu}
    s = f"Kafes: {n} düğüm, {len(ele)} çubuk" + (f", E {_f(E0, 0)} MPa varsayıldı (verilmeyen elemanlar için)" if p.get("elastiklik_mpa") is None else "") + ". "
    s += "Düğüm yer değiştirmeleri (mm): " + "; ".join(f"{i + 1}. düğüm ux {_f(u[2 * i], 4)}, uy {_f(u[2 * i + 1], 4)}" for i in range(n)) + ". "
    cub = []
    for k, (a, b, c, sn, kk, A) in enumerate(bilgi, 1):
        nk = kk * ((u[2 * b] - u[2 * a]) * c + (u[2 * b + 1] - u[2 * a + 1]) * sn)
        tur = "çekme" if nk > 0.05 else ("basma" if nk < -0.05 else "sıfır")
        cub.append(f"{k}. çubuk {_f(nk, 1)} N ({tur}), gerilme {_f(nk / A, 2)} MPa")
    s += "Çubuk kuvvetleri: " + "; ".join(cub) + ". "
    s += "Mesnet tepkileri (N): " + "; ".join(f"{i // 2 + 1}. düğüm {'Rx' if i % 2 == 0 else 'Ry'} {_f(R[i], 1)}" for i in sorted(tutulu)) + ". "
    return s + "Çubuklar mafsallı ve yalnızca eksenel yüklü varsayıldı, burkulma ve birleşimler kontrol edilmedi. Ön hesaptır."


def _kiris(p: dict) -> str:
    dug = _liste(p, "dugumler")
    ele = _liste(p, "elemanlar")
    mes = _liste(p, "mesnetler")
    yuk = _liste(p, "yukler", zorunlu=False)
    n = len(dug)
    if n < 2 or not ele:
        raise _Hata("En az iki düğüm ve bir eleman gerekli; hesap yapılamadı.")
    x = [_s(d.get("x"), f"{i + 1}. düğüm x") for i, d in enumerate(dug)]
    E0 = _s(p.get("elastiklik_mpa"), "E", zorunlu=False, varsayilan=210000.0)
    N = 2 * n
    K = [[0.0] * N for _ in range(N)]
    F = [0.0] * N
    elk = []
    e_kullanildi = False
    for k, e in enumerate(ele, 1):
        a, b = _dugum_no(e.get("a"), n, f"{k}. eleman a"), _dugum_no(e.get("b"), n, f"{k}. eleman b")
        L = x[b] - x[a]
        if L <= 0:
            raise _Hata(f"{k}. eleman boyu pozitif olmalı (b düğümü a'nın sağında olmalı); hesap yapılamadı.")
        EI = _s(e.get("EI"), f"{k}. eleman EI", zorunlu=False)
        if EI <= 0:
            E = _s(e.get("E_mpa"), f"{k}. eleman E", zorunlu=False, varsayilan=E0)
            e_kullanildi = e_kullanildi or e.get("E_mpa") is None
            EI = E * _s(e.get("I_mm4"), f"{k}. eleman I (ya da EI)")
        if EI <= 0:
            raise _Hata(f"{k}. eleman EI değeri pozitif olmalı; hesap yapılamadı.")
        q = _s(e.get("q"), f"{k}. eleman q", zorunlu=False)
        c = EI / L ** 3
        ke = [[12 * c, 6 * L * c, -12 * c, 6 * L * c],
              [6 * L * c, 4 * L * L * c, -6 * L * c, 2 * L * L * c],
              [-12 * c, -6 * L * c, 12 * c, -6 * L * c],
              [6 * L * c, 2 * L * L * c, -6 * L * c, 4 * L * L * c]]
        fe = [q * L / 2.0, q * L * L / 12.0, q * L / 2.0, -q * L * L / 12.0]
        g = [2 * a, 2 * a + 1, 2 * b, 2 * b + 1]
        for i in range(4):
            F[g[i]] += fe[i]
            for j in range(4):
                K[g[i]][g[j]] += ke[i][j]
        elk.append((g, ke, fe))
    tutulu = set()
    for m in mes:
        i = _dugum_no(m.get("dugum"), n, "Mesnet")
        if _bool(m.get("w")):
            tutulu.add(2 * i)
        if _bool(m.get("teta")):
            tutulu.add(2 * i + 1)
    if not tutulu:
        raise _Hata("Mesnet gerekli; hesap yapılamadı.")
    for y in yuk:
        i = _dugum_no(y.get("dugum"), n, "Yük")
        F[2 * i] += _s(y.get("p"), "p", zorunlu=False)
        F[2 * i + 1] += _s(y.get("m"), "m", zorunlu=False)
    serbest = [i for i in range(N) if i not in tutulu]
    u = _coz(K, F, serbest) if serbest else [0.0] * N
    R = {i: sum(K[i][j] * u[j] for j in range(N)) - F[i] for i in tutulu}
    s = f"Kiriş: {n} düğüm, {len(ele)} eleman" + (f", E {_f(E0, 0)} MPa varsayıldı" if e_kullanildi else "") + ". Çökme aşağı yönde pozitif. "
    s += "Düğüm çökmeleri (mm) ve dönmeleri (rad): " + "; ".join(f"{i + 1}. düğüm w {_f(u[2 * i], 4)}, teta {_f(u[2 * i + 1], 6)}" for i in range(n)) + ". "
    s += "Mesnet tepkileri (aşağı pozitif, eksi işaret yukarı yönlü kuvvet demektir): " + "; ".join(f"{i // 2 + 1}. düğüm {'kuvvet ' if i % 2 == 0 else 'moment '}{_f(R[i], 1)} {'N' if i % 2 == 0 else 'N mm'}" for i in sorted(tutulu)) + ". "
    ek = []
    for k, (g, ke, fe) in enumerate(elk, 1):
        d = [u[j] for j in g]
        f_ = [sum(ke[i][j] * d[j] for j in range(4)) - fe[i] for i in range(4)]
        ek.append(f"{k}. eleman uç kuvvetleri: sol kesme {_f(f_[0], 1)} N, sol moment {_f(f_[1], 1)} N mm, sağ kesme {_f(f_[2], 1)} N, sağ moment {_f(f_[3], 1)} N mm")
    s += "; ".join(ek) + ". "
    return s + "Uç kuvvetleri düğümlerin elemana uyguladığı kuvvetlerdir (aşağı pozitif); yayılı yükte eleman içi en büyük moment ayrıca kontrol edilmeli. Ön hesaptır."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "kafes":
            return _kafes(p)
        if islem == "kiris":
            return _kiris(p)
        return "Geçerli bir işlem belirlenemedi. İşlemler: kafes, kiris."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
