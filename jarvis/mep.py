"""Mekanik tesisat hesapları (ön boyutlandırma): boru çapı, basınç kaybı, pompa gücü, genleşme tankı, sprinkler hidroliği, kanal/fan.

Araçlar: pipe_size, pressure_drop, pump_calc, expansion_tank, sprinkler_calc, duct_size.

Saf formüller (Darcy-Weisbach, Swamee-Jain, Hazen-Williams, Kell suyun yoğunluğu). Her sonuç ön hesaptır; kullanılan varsayımlar cevapta söylenir.
Resmî proje, ihale ya da uygulama için sorumlu mühendis ve güncel standartla (TS EN 12845, NFPA 13, TS 825 vb.) doğrulanmalıdır.
"""

from __future__ import annotations

import math
from typing import Any

from .takeoff import _num

G = 9.80665

# ---- boru tabloları: DN -> iç çap (mm) ---------------------------------------------------------------
PIPES: dict[str, dict[str, Any]] = {
    "celik": {  # dikişli çelik boru, DIN 2440 / TS 301 orta seri
        "ad": "Çelik boru (orta seri)", "rough": 0.045,
        "id": {15: 16.0, 20: 21.6, 25: 27.2, 32: 35.9, 40: 41.8, 50: 53.0, 65: 68.8, 80: 80.8, 100: 105.3, 125: 130.0, 150: 158.6, 200: 207.3, 250: 260.4, 300: 309.7},
    },
    "sch40": {  # Schedule 40 (sprinkler hatlarında yaygın)
        "ad": "Çelik boru Sch40", "rough": 0.045,
        "id": {25: 26.6, 32: 35.1, 40: 40.9, 50: 52.5, 65: 62.7, 80: 77.9, 100: 102.3, 125: 128.2, 150: 154.1, 200: 202.7, 250: 254.5, 300: 303.2},
    },
    "ppr": {  # PPR PN20: dış çap (mm) -> iç çap
        "ad": "PPR PN20", "rough": 0.007,
        "id": {20: 13.2, 25: 16.6, 32: 21.2, 40: 26.6, 50: 33.2, 63: 42.0, 75: 50.0, 90: 60.0, 110: 73.2},
    },
    "bakir": {  # TS EN 1057: dış çap -> iç çap
        "ad": "Bakır boru", "rough": 0.0015,
        "id": {15: 13.0, 18: 16.0, 22: 20.0, 28: 25.0, 35: 32.0, 42: 39.0, 54: 50.0},
    },
}
_ALIAS = {"çelik": "celik", "celik": "celik", "steel": "celik", "siyah": "celik", "galvaniz": "celik", "sch40": "sch40", "sch 40": "sch40", "schedule 40": "sch40",
          "ppr": "ppr", "plastik": "ppr", "bakır": "bakir", "bakir": "bakir", "copper": "bakir"}

USAGE_VELOCITY = {"isitma_sogutma": 1.5, "kullanma_suyu": 1.5, "sprinkler": 6.0, "yangin": 6.0}  # m/s, yaygın tasarım sınırları (kullanıcı değiştirebilir)

MOTOR_KW = [0.18, 0.25, 0.37, 0.55, 0.75, 1.1, 1.5, 2.2, 3, 4, 5.5, 7.5, 11, 15, 18.5, 22, 30, 37, 45, 55, 75, 90, 110, 132, 160, 200, 250, 315, 355, 400, 450, 500]


class CalcError(Exception):
    """Kullanıcıya söylenecek cümleyi taşır."""


# ---- su özellikleri ----------------------------------------------------------------------------------
def water_density(t: float) -> float:
    """Kell (1975) formülü, kg/m³ (0-100 °C)."""
    return 1000.0 * (1 - (t + 288.9414) / (508929.2 * (t + 68.12963)) * (t - 3.9863) ** 2)


def water_viscosity(t: float) -> float:
    """Dinamik viskozite, Pa·s (Vogel denklemi)."""
    return 2.414e-5 * 10 ** (247.8 / (t + 273.15 - 140.0))


def friction_factor(re: float, rel_rough: float) -> float:
    if re <= 0:
        return 0.0
    if re < 2300:
        return 64.0 / re
    return 0.25 / math.log10(rel_rough / 3.7 + 5.74 / re**0.9) ** 2  # Swamee-Jain


def darcy_drop(flow_m3s: float, d_mm: float, length_m: float, rough_mm: float, temp: float, k_sum: float = 0.0, rho: float | None = None, mu: float | None = None) -> dict[str, float]:
    d = d_mm / 1000.0
    rho = rho if rho is not None else water_density(temp)
    mu = mu if mu is not None else water_viscosity(temp)
    area = math.pi * d * d / 4
    v = flow_m3s / area if area > 0 else 0.0
    re = rho * v * d / mu if mu > 0 else 0.0
    f = friction_factor(re, rough_mm / d_mm)
    dyn = rho * v * v / 2
    per_m = f / d * dyn
    return {"v": v, "re": re, "f": f, "pa_per_m": per_m, "dp_pa": per_m * length_m + k_sum * dyn, "rho": rho, "dyn": dyn}


# ---- girdi okuma -------------------------------------------------------------------------------------
def _pos(a: dict[str, Any], key: str, label: str, allow_zero: bool = False) -> float:
    v = _num(a.get(key))
    if v is None or v < 0 or (v == 0 and not allow_zero):
        raise CalcError(f"{label} geçersiz ya da eksik; hesap yapılamadı.")
    return v


def flow_m3s(a: dict[str, Any]) -> tuple[float, str]:
    """(m³/s, açıklama). Debi m3/h, L/s, L/dk ya da kW + ΔT ile verilebilir."""
    q = _num(a.get("flow_m3h"))
    if q is not None and q > 0:
        return (q / 3600.0, f"{_f(q)} m³/h")
    q = _num(a.get("flow_lps"))
    if q is not None and q > 0:
        return (q / 1000.0, f"{_f(q)} L/s")
    q = _num(a.get("flow_lpm"))
    if q is not None and q > 0:
        return (q / 60000.0, f"{_f(q)} L/dk")
    kw, dt = _num(a.get("power_kw")), _num(a.get("delta_t"))
    if kw is not None and kw > 0:
        if dt is None or dt <= 0:
            raise CalcError("Güçten debi için sıcaklık farkı (delta_t, °C) gerekli; hesap yapılamadı.")
        t = _num(a.get("temp")) or 20.0
        cp = 4186.0
        m = kw * 1000.0 / (cp * dt)  # kg/s
        return (m / water_density(t), f"{_f(kw)} kW, ΔT={_f(dt)} °C → {_f(m / water_density(t) * 3600)} m³/h")
    raise CalcError("Debi bulunamadı: flow_m3h, flow_lps, flow_lpm ya da power_kw ile delta_t ver; hesap yapılamadı.")


def _f(x: float, nd: int = 2) -> str:
    s = f"{x:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if "," in s:
        s = s.rstrip("0").rstrip(",")
    return s


def material(a: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    raw = str(a.get("material") or "celik").strip().casefold()
    key = _ALIAS.get(raw)
    if key is None:
        raise CalcError(f"'{a.get('material')}' bilinen bir boru türü değil (çelik, sch40, ppr, bakır); hesap yapılamadı.")
    return key, PIPES[key]


def _dn_inner(mat: dict[str, Any], dn: float) -> tuple[int, float]:
    """DN (ya da PPR/bakır için dış çap) -> (anma, iç çap mm). Tabloda yoksa hata."""
    for k, v in mat["id"].items():
        if abs(k - dn) < 0.01:
            return (k, v)
    raise CalcError(f"DN{_f(dn)} bu boru türünde yok. Mevcutlar: {', '.join(str(k) for k in mat['id'])}; hesap yapılamadı.")


# ---- araçlar -----------------------------------------------------------------------------------------
def _pipe_size(a: dict[str, Any], _ctx) -> str:
    try:
        q, qdesc = flow_m3s(a)
        key, mat = material(a)
        temp = _num(a.get("temp"))
        temp = 20.0 if temp is None else temp
        if not 0 <= temp <= 100:
            raise CalcError("Sıcaklık 0-100 °C arasında olmalı; hesap yapılamadı.")
        usage = str(a.get("usage") or "isitma_sogutma").strip().casefold()
        vmax = _num(a.get("max_velocity")) or USAGE_VELOCITY.get(usage)
        if vmax is None:
            raise CalcError(f"'{a.get('usage')}' bilinen bir kullanım değil ({', '.join(USAGE_VELOCITY)}) ya da max_velocity ver; hesap yapılamadı.")
        rows = []
        for dn, idm in mat["id"].items():
            r = darcy_drop(q, idm, 1.0, mat["rough"], temp)
            rows.append((dn, idm, r["v"], r["pa_per_m"]))
        ok = [r for r in rows if r[2] <= vmax]
        if not ok:
            return f"Bu debide ({qdesc}) {mat['ad']} en büyük çapında bile hız {vmax} m/s sınırını aşıyor; seçenek bulunamadı. Daha büyük boru ya da paralel hat gerekir."
        pick = ok[0]
        idx = rows.index(pick)
        show = rows[max(0, idx - 1): idx + 2]
        lines = [f"{'DN' if key in ('celik', 'sch40') else 'Ø'}{dn} (iç Ø{_f(idm, 1)} mm): hız {_f(v)} m/s, sürtünme kaybı {_f(pm, 0)} Pa/m ({_f(pm / 9.80665, 1)} mmSS/m)" for dn, idm, v, pm in show]
        lead = "" if key in ("celik", "sch40") else "Ø"
        warn = ""
        if pick[3] > 400:
            warn = " Not: birim kayıp yüksek (>400 Pa/m); bir üst çap düşün."
        return (
            f"Öneri: {lead or 'DN'}{pick[0]} {mat['ad']} ({qdesc}, {_f(temp, 0)} °C su, hız sınırı {_f(vmax)} m/s). Yakın çaplar: " + "; ".join(lines)
            + f".{warn} Bu ön boyutlandırmadır; hat uzunluğu ve armatür kayıpları için pressure_drop kullan."
        )
    except CalcError as exc:
        return str(exc)


def _pressure_drop(a: dict[str, Any], _ctx) -> str:
    try:
        q, qdesc = flow_m3s(a)
        key, mat = material(a)
        temp = _num(a.get("temp"))
        temp = 20.0 if temp is None else temp
        if not 0 <= temp <= 100:
            raise CalcError("Sıcaklık 0-100 °C arasında olmalı; hesap yapılamadı.")
        length = _pos(a, "length_m", "Boru boyu (length_m)")
        k_sum = _num(a.get("k_sum")) or 0.0
        eq = _num(a.get("equivalent_length_m")) or 0.0
        if k_sum < 0 or eq < 0:
            raise CalcError("K toplamı ve eşdeğer boy negatif olamaz; hesap yapılamadı.")
        idm_in = _num(a.get("inner_diameter_mm"))
        if idm_in is not None and idm_in > 0:
            d_mm, label = idm_in, f"iç Ø{_f(idm_in, 1)} mm"
        else:
            dn = _pos(a, "dn", "Boru çapı (dn)")
            nominal, d_mm = _dn_inner(mat, dn)
            label = f"{'DN' if key in ('celik', 'sch40') else 'Ø'}{nominal} (iç Ø{_f(d_mm, 1)} mm)"
        r = darcy_drop(q, d_mm, length + eq, mat["rough"], temp, k_sum)
        kpa = r["dp_pa"] / 1000
        warn = " Hız yüksek (>3 m/s): gürültü ve aşınma riski." if r["v"] > 3 else ""
        return (
            f"{label} {mat['ad']}, {qdesc}, {_f(length + eq, 1)} m (eşdeğer boy dahil), {_f(temp, 0)} °C su: hız {_f(r['v'])} m/s, "
            f"birim kayıp {_f(r['pa_per_m'], 0)} Pa/m, toplam kayıp {_f(kpa, 1)} kPa = {_f(kpa / 100, 3)} bar = {_f(r['dp_pa'] / (r['rho'] * G), 2)} mSS.{warn}"
            + (f" Yerel kayıplar için K toplamı {_f(k_sum)} alındı." if k_sum else "") + " (Boru pürüzlülüğü yeni boru içindir; yıllanmış boruda kayıp artar.)"
        )
    except CalcError as exc:
        return str(exc)


def motor_size(kw: float) -> float | None:
    for m in MOTOR_KW:
        if m >= kw:
            return m
    return None


def _pump_calc(a: dict[str, Any], _ctx) -> str:
    try:
        q, qdesc = flow_m3s(a)
        h = _num(a.get("head_m"))
        if h is None:
            bar, kpa = _num(a.get("head_bar")), _num(a.get("head_kpa"))
            temp0 = _num(a.get("temp")) or 20.0
            rho = water_density(temp0)
            h = bar * 1e5 / (rho * G) if bar else kpa * 1e3 / (rho * G) if kpa else None
        if h is None or h <= 0:
            raise CalcError("Basma yüksekliği bulunamadı: head_m (mSS), head_bar ya da head_kpa ver; hesap yapılamadı.")
        temp = _num(a.get("temp"))
        temp = 20.0 if temp is None else temp
        rho = water_density(temp)
        eff = _num(a.get("efficiency"))
        eff = 0.6 if eff is None else eff
        if not 0.1 <= eff <= 0.95:
            raise CalcError("Verim 0,1 ile 0,95 arasında olmalı; hesap yapılamadı.")
        margin = _num(a.get("margin"))
        margin = 1.15 if margin is None else margin
        if not 1.0 <= margin <= 2.0:
            raise CalcError("Emniyet payı çarpanı 1,0 ile 2,0 arasında olmalı; hesap yapılamadı.")
        hyd = rho * G * q * h / 1000.0  # kW
        shaft = hyd / eff
        motor = motor_size(shaft * margin)
        mtxt = f"{_f(motor)} kW" if motor else "standart motor serisini aşıyor (özel seçim)"
        return (
            f"{qdesc}, {_f(h, 1)} mSS ({_f(h * rho * G / 1e5, 2)} bar): hidrolik güç {_f(hyd, 2)} kW; verim %{_f(eff * 100, 0)} varsayımıyla mil gücü {_f(shaft, 2)} kW; "
            f"%{_f((margin - 1) * 100, 0)} paylı {_f(shaft * margin, 2)} kW → standart motor {mtxt}. Verim ve pay varsayımdır; gerçek seçim pompa eğrisi ve üretici kataloğundan yapılır."
        )
    except CalcError as exc:
        return str(exc)


def _expansion_tank(a: dict[str, Any], _ctx) -> str:
    try:
        vol = _pos(a, "system_volume_l", "Sistem su hacmi (system_volume_l)")
        t_fill = _num(a.get("fill_temp"))
        t_fill = 10.0 if t_fill is None else t_fill
        t_max = _pos(a, "max_temp", "En yüksek su sıcaklığı (max_temp)")
        if not 0 <= t_fill < t_max <= 100:
            raise CalcError("Sıcaklıklar 0 ≤ dolum < en yüksek ≤ 100 °C olmalı; hesap yapılamadı.")
        p0 = _pos(a, "fill_pressure_bar", "Tank ön basıncı / dolum basıncı (fill_pressure_bar, bar g)", allow_zero=True)
        pe = _pos(a, "max_pressure_bar", "En yüksek işletme basıncı (max_pressure_bar, bar g)")
        if pe <= p0:
            raise CalcError("En yüksek basınç, dolum basıncından büyük olmalı; hesap yapılamadı.")
        e = water_density(t_fill) / water_density(t_max) - 1.0
        reserve = max(3.0, vol * 0.005)  # su rezervi: %0,5 ya da en az 3 L
        vn = (vol * e + reserve) / (1 - (p0 + 1) / (pe + 1))
        return (
            f"Sistem {_f(vol, 0)} L, {_f(t_fill, 0)}→{_f(t_max, 0)} °C: genleşme {_f(e * 100, 2)}% = {_f(vol * e, 1)} L; su rezervi {_f(reserve, 1)} L; "
            f"ön basınç {_f(p0, 1)} bar, en yüksek basınç {_f(pe, 1)} bar (g) → gerekli tank hacmi ≈ {_f(vn, 0)} L. Bir üst standart hacmi seç. "
            "(Emniyet ventili basıncının %90'ı gibi bir en yüksek basınç al; kapalı devre ısıtma/soğutma için ön hesaptır.)"
        )
    except CalcError as exc:
        return str(exc)


# ---- sprinkler ---------------------------------------------------------------------------------------
# Tipik değerler (EN 12845 sınıfları için yaygın alıntılanan tasarım yoğunluğu / alan / baş başına azami alan). STANDARTTAN TEYİT ET.
HAZARDS = {
    "lh": {"ad": "Hafif (LH)", "density": 2.25, "area": 84.0, "head_area": 21.0},
    "oh1": {"ad": "Orta 1 (OH1)", "density": 5.0, "area": 72.0, "head_area": 12.0},
    "oh2": {"ad": "Orta 2 (OH2)", "density": 5.0, "area": 144.0, "head_area": 12.0},
    "oh3": {"ad": "Orta 3 (OH3)", "density": 5.0, "area": 216.0, "head_area": 12.0},
    "oh4": {"ad": "Orta 4 (OH4)", "density": 5.0, "area": 360.0, "head_area": 12.0},
}


def hazen_williams_bar_per_m(q_lpm: float, d_mm: float, c: float = 120.0) -> float:
    """p (bar/m) = 6.05e5 · Q^1.85 / (C^1.85 · d^4.87), Q L/dk, d mm (NFPA 13 / EN 12845 biçimi)."""
    return 6.05e5 * q_lpm**1.85 / (c**1.85 * d_mm**4.87)


def _sprinkler_calc(a: dict[str, Any], _ctx) -> str:
    try:
        action = str(a.get("action") or "demand").strip().casefold()
        if action in ("demand", "talep", "debi"):
            hz = str(a.get("hazard") or "").strip().casefold().replace(" ", "")
            dens, area, head_area = _num(a.get("density_mm_min")), _num(a.get("area_m2")), _num(a.get("head_area_m2"))
            note = ""
            if hz:
                if hz not in HAZARDS:
                    raise CalcError(f"'{a.get('hazard')}' bilinen bir tehlike sınıfı değil ({', '.join(HAZARDS)}); yoğunluk ve alanı kendin ver. Hesap yapılamadı.")
                h = HAZARDS[hz]
                dens = dens or h["density"]
                area = area or h["area"]
                head_area = head_area or h["head_area"]
                note = f" {h['ad']} için yoğunluk/alan değerleri tipik alıntılardır; güncel standarttan (TS EN 12845 / NFPA 13) teyit et."
            if not dens or not area or dens <= 0 or area <= 0:
                raise CalcError("Yoğunluk (density_mm_min) ve alan (area_m2) ya da hazard (lh, oh1…oh4) ver; hesap yapılamadı.")
            q = dens * area  # L/dk
            heads = math.ceil(area / head_area) if head_area and head_area > 0 else None
            kf = _num(a.get("k_factor"))
            extra = ""
            if heads and kf and kf > 0:
                per_head = q / heads
                p = (per_head / kf) ** 2
                extra = f" Baş başına ≈ {_f(per_head, 1)} L/dk; K={_f(kf, 1)} için gereken baş basıncı ≈ {_f(p, 2)} bar (en az bu; hidrolik olarak en uzak baş için)."
            return (
                f"Yoğunluk {_f(dens)} mm/dk × çalışma alanı {_f(area, 0)} m² → en az {_f(q, 0)} L/dk ({_f(q / 60, 1)} L/s, {_f(q * 0.06, 1)} m³/h) boru debisi."
                + (f" Baş başına azami {_f(head_area, 0)} m² ile ≈ {heads} baş çalışır." if heads else "") + extra + note
                + " Pompa/depo için ek (yangın dolabı, süre) talepleri ayrıca eklenir."
            )
        if action in ("head_pressure", "bas_basinci", "baş"):
            kf = _pos(a, "k_factor", "K faktörü (k_factor, L/dk/√bar)")
            q, p = _num(a.get("flow_lpm")), _num(a.get("pressure_bar"))
            if q and q > 0:
                return f"K={_f(kf, 1)}, {_f(q, 1)} L/dk için gereken baş basıncı {_f((q / kf) ** 2, 2)} bar (q = K·√p)."
            if p and p > 0:
                return f"K={_f(kf, 1)}, {_f(p, 2)} bar basınçta baş debisi {_f(kf * math.sqrt(p), 1)} L/dk (q = K·√p)."
            raise CalcError("flow_lpm ya da pressure_bar ver; hesap yapılamadı.")
        if action in ("pipe_loss", "boru_kaybi", "kayip"):
            q = _pos(a, "flow_lpm", "Debi (flow_lpm, L/dk)")
            length = _pos(a, "length_m", "Boru boyu (length_m)")
            c = _num(a.get("c_factor")) or 120.0
            key = "sch40"
            nominal, d = _dn_inner(PIPES[key], _pos(a, "dn", "Boru çapı (dn)"))
            pm = hazen_williams_bar_per_m(q, d, c)
            v = q / 60000.0 / (math.pi * d * d / 4e6)
            warn = " Hız 6 m/s üstü: yaygın sınırı aşıyor." if v > 6 else ""
            return f"DN{nominal} Sch40 (iç Ø{_f(d, 1)} mm), {_f(q, 0)} L/dk, C={_f(c, 0)}: hız {_f(v)} m/s, birim kayıp {_f(pm, 4)} bar/m, {_f(length, 1)} m'de {_f(pm * length, 3)} bar (Hazen-Williams; armatür ve kot farkı ayrıca).{warn}"
        raise CalcError("action: demand | head_pressure | pipe_loss olmalı; hesap yapılamadı.")
    except CalcError as exc:
        return str(exc)


# ---- kanal / fan ---------------------------------------------------------------------------------------
AIR_RHO, AIR_MU, DUCT_ROUGH_MM = 1.2, 1.81e-5, 0.09  # 20 °C hava, galvaniz sac


def _duct_size(a: dict[str, Any], _ctx) -> str:
    try:
        q = _num(a.get("airflow_m3h"))
        if q is None or q <= 0:
            raise CalcError("Hava debisi (airflow_m3h) geçersiz ya da eksik; hesap yapılamadı.")
        vt = _num(a.get("velocity_ms")) or 5.0
        if not 0.5 <= vt <= 25:
            raise CalcError("Hız 0,5-25 m/s arasında olmalı; hesap yapılamadı.")
        qs = q / 3600.0
        d_exact = math.sqrt(4 * qs / (math.pi * vt)) * 1000.0
        d = math.ceil(d_exact / 50.0) * 50.0 if d_exact > 100 else math.ceil(d_exact / 10.0) * 10.0  # standart yuvarlak ölçü
        r = darcy_drop(qs, d, 1.0, DUCT_ROUGH_MM, 20.0, rho=AIR_RHO, mu=AIR_MU)
        txt = f"{_f(q, 0)} m³/h hava, hedef {_f(vt)} m/s: yuvarlak kanal Ø{_f(d, 0)} mm (hız {_f(r['v'])} m/s, birim kayıp {_f(r['pa_per_m'], 2)} Pa/m)."
        h = _num(a.get("height_mm"))
        if h and h > 0:
            # Eşdeğer çap (Huebscher): De = 1.3 (a b)^0.625 / (a+b)^0.25 → verilen yükseklikte genişlik bulunur
            lo, hi = 50.0, 5000.0
            for _ in range(80):
                w = (lo + hi) / 2
                de = 1.3 * (w * h) ** 0.625 / (w + h) ** 0.25
                lo, hi = (w, hi) if de < d else (lo, w)
            w = math.ceil(hi / 50.0) * 50.0
            rr = darcy_drop(qs, 1.3 * (w * h) ** 0.625 / (w + h) ** 0.25, 1.0, DUCT_ROUGH_MM, 20.0, rho=AIR_RHO, mu=AIR_MU)
            txt += f" Dikdörtgen: {_f(w, 0)}×{_f(h, 0)} mm (eşdeğer çapla, hava hızı ≈ {_f(qs / (w * h / 1e6))} m/s; Pa/m ≈ {_f(rr['pa_per_m'], 2)})."
        dp, eff = _num(a.get("total_pressure_pa")), _num(a.get("efficiency"))
        if dp and dp > 0:
            eff = 0.6 if not eff else eff
            if not 0.1 <= eff <= 0.95:
                raise CalcError("Verim 0,1 ile 0,95 arasında olmalı; hesap yapılamadı.")
            shaft = qs * dp / eff / 1000.0
            m = motor_size(shaft * 1.15)
            txt += f" Fan: {_f(q, 0)} m³/h, {_f(dp, 0)} Pa toplam basınç, verim %{_f(eff * 100, 0)} → mil gücü {_f(shaft, 2)} kW, %15 paylı standart motor {_f(m) + ' kW' if m else 'özel'}."
        return txt + " (20 °C hava, galvaniz sac, düz kanal; dirsek/ek parça kayıpları ayrıca. Ön boyutlandırmadır.)"
    except CalcError as exc:
        return str(exc)


# ---- pratik kaba kurallar (teknikmuhendis.com rehberlerindeki değerler) ------------------------------
# Bunlar mühendislik hesabı değil, hızlı tahmin kurallarıdır; formüller gerçek ısı kaybı hesabının yerini tutmaz.
HP_W_PER_M2 = {  # iklim bölgesi -> (yeni/iyi yalıtım, eski/orta yalıtım, eski/çok kötü yalıtım) W/m²
    1: (60, 80, 100), 2: (70, 90, 120), 3: (90, 110, 130), 4: (100, 120, 150), 5: (110, 130, 150),
}
HP_ZONE_CITIES = {1: "Antalya, İzmir", 2: "İstanbul, Bursa, Çanakkale", 3: "Ankara, Bolu", 4: "Sivas, Kayseri", 5: "Erzurum, Kars"}
COMBI_KCAL_PER_M3 = {  # ara kat, -12 °C dış sıcaklık, kcal/h·m³
    "yalitimli_korunakli": 24, "yalitimli_acik": 34, "yalitimsiz_korunakli": 38, "yalitimsiz_acik": 46,
}
BOILER_TABLE = [("2 banyo, 3-4 kişi", "120-150 L"), ("3 banyo, 4-5 kişi", "150-200 L"), ("villa, 4+ banyo", "200-300 L ve üzeri")]
BTU_W = 0.29307107  # 1 BTU/h = W
AC_SIZES = [9000, 12000, 18000, 24000]  # yaygın klima kapasiteleri BTU/h (24000 sitede yok, piyasa standardı)


def _quick_estimate(a: dict[str, Any], _ctx) -> str:
    try:
        kind = str(a.get("kind") or "").strip().casefold()
        if kind in ("isi_pompasi", "ısı_pompası", "heat_pump"):
            area = _pos(a, "area_m2", "Isıtılacak alan (area_m2)")
            zone = int(_pos(a, "zone", "İklim bölgesi (zone, 1-5)"))
            if zone not in HP_W_PER_M2:
                raise CalcError("İklim bölgesi 1-5 arasında olmalı; hesap yapılamadı.")
            ins = {"iyi": 0, "yeni": 0, "orta": 1, "kotu": 2, "kötü": 2, "cok_kotu": 2}.get(str(a.get("insulation") or "orta").strip().casefold())
            if ins is None:
                raise CalcError("Yalıtım iyi, orta ya da kotu olmalı; hesap yapılamadı.")
            w = HP_W_PER_M2[zone][ins]
            kw = area * w / 1000.0
            label = ("yeni bina, iyi yalıtım", "eski bina, orta yalıtım", "eski bina, çok kötü yalıtım")[ins]
            return (
                f"{_f(area, 0)} m² × {w} W/m² ({zone}. bölge: {HP_ZONE_CITIES[zone]}; {label}) ≈ {_f(kw, 1)} kW ısıtma ihtiyacı. Kaba kuraldır, gerçek ısı kaybı hesabının yerini tutmaz; "
                "soğuk havada (-7 °C gibi) cihaz kapasitesi düştüğü için üretici verisine bak, sınırdaysa bir üst kapasiteyi düşün."
            )
        if kind in ("kombi", "kazan"):
            area = _pos(a, "area_m2", "Net alan (area_m2)")
            h = _num(a.get("ceiling_m")) or 2.7
            cond = str(a.get("condition") or "yalitimli_korunakli").strip().casefold()
            if cond not in COMBI_KCAL_PER_M3:
                raise CalcError(f"Ev durumu {', '.join(COMBI_KCAL_PER_M3)} olmalı; hesap yapılamadı.")
            tout = _num(a.get("outdoor_temp"))
            if tout is None and a.get("city"):
                tout = _city(a.get("city"))["winter_c"]
            tout = -12.0 if tout is None else tout
            if not -40 <= tout <= 15:
                raise CalcError("Dış tasarım sıcaklığı -40 ile 15 °C arasında olmalı; hesap yapılamadı.")
            k = COMBI_KCAL_PER_M3[cond] * (20.0 - tout) / 32.0  # katsayılar -12 °C içindir; iç-dış fark oranıyla ölçeklenir
            vol = area * h
            kcal = vol * k
            kw = kcal / 860.0
            margin = _num(a.get("margin_pct"))
            txt = f"Hacim {_f(vol, 0)} m³ × {_f(k, 1)} kcal/h·m³ ({cond.replace('_', ', ')}, dış {_f(tout, 0)} °C) = {_f(kcal, 0)} kcal/h ≈ {_f(kw, 1)} kW."
            if margin:
                txt += f" %{_f(margin, 0)} paylı {_f(kw * (1 + margin / 100), 1)} kW."
            fit = "24 kW" if kw <= 24 else "30 kW" if kw <= 30 else "35 kW" if kw <= 35 else "kombi aralığını aşıyor; kazan düşün"
            return txt + f" Isıtma açısından kombi sınıfı: {fit}. Asıl karar eşzamanlı sıcak su (banyo sayısı) ile verilir. Kaba kuraldır."
        if kind in ("klima_btu", "klima", "btu"):
            area = _pos(a, "area_m2", "Oda alanı (area_m2)")
            btu = area * 500.0
            pick = next((x for x in AC_SIZES if x >= btu), None)
            return (
                f"{_f(area, 0)} m² × 500 BTU/m² ≈ {_f(btu, 0)} BTU/h ({_f(btu * BTU_W / 1000, 1)} kW); yakın standart kapasite "
                + (f"{_f(pick, 0)} BTU/h ({_f(pick * BTU_W / 1000, 1)} kW)" if pick else "24.000 BTU/h üstü")
                + ". Güney/batı cephe, büyük cam, üst kat, kötü yalıtım, çok kişi ve mutfak ihtiyacı artırır; sınırdaysa bir üst kapasiteyi seç."
            )
        if kind in ("sicak_su", "sıcak_su", "hot_water"):
            kw = _pos(a, "power_kw", "Kombi gücü (power_kw)")
            dt = _num(a.get("delta_t")) or 35.0
            if dt <= 0:
                raise CalcError("Sıcaklık farkı pozitif olmalı; hesap yapılamadı.")
            lpm = kw * 860.0 / (60.0 * dt)
            return f"{_f(kw, 0)} kW, ΔT={_f(dt, 0)} °C: yaklaşık {_f(lpm, 1)} L/dk sıcak su (verim kaybı yok sayıldı). Bir duş başlığı yaklaşık 8-10 L/dk harcar."
        if kind in ("boyler",):
            return "Boyler hacmi (yaygın öneri): " + "; ".join(f"{k}: {v}" for k, v in BOILER_TABLE) + ". Hamam/jakuzi gibi ek alanlar projeye göre ayrıca hesaplanır. Günlük ayar 50-55 °C, haftada bir 60 °C üstü (lejyonella)."
        if kind in ("denge_kabi", "denge kabı"):
            dn = _pos(a, "pipe_dn", "Bağlantı borusu çapı (pipe_dn)")
            return f"Denge kabı çapı, bağlantı borusu çapının yaklaşık 3 katıdır: DN{_f(dn, 0)} boru için ≈ DN{_f(dn * 3, 0)}. Kesin boyutlandırma debiye göre proje mühendisince yapılır."
        if kind in ("kaskad",):
            load = _pos(a, "load_kw", "Toplam ısıtma ihtiyacı (load_kw)")
            unit = _num(a.get("unit_kw")) or 115.0
            if unit <= 0:
                raise CalcError("Kazan gücü pozitif olmalı; hesap yapılamadı.")
            n = math.ceil(load / unit)
            if n > 15:
                return f"{_f(load, 0)} kW için {_f(unit, 0)} kW'lık {n} kazan gerekir; duvar tipi kaskad en çok 15 kazanla (≈{_f(15 * unit, 0)} kW) yapılır, yer tipi kazan düşün."
            return f"{_f(load, 0)} kW ÷ {_f(unit, 0)} kW = {n} kazan (en çok 15'e kadar kaskad yapılır). Yedekleme (N+1) istenirse bir kazan ekle."
        raise CalcError("kind: isi_pompasi | kombi | klima_btu | sicak_su | boyler | denge_kabi | kaskad olmalı; hesap yapılamadı.")
    except CalcError as exc:
        return str(exc)


# ---- radyatör, ısı kaybı, kanal hattı, birim çevirme (genel mühendislik formülleri) -----------------------
RAD_N_DEFAULT = 1.3  # panel radyatörlerde TS EN 442 üssü genelde ~1,3; üretici kataloğundaki n değerini ver


def _rad_each(q_w: float, c_w: float, n: float, dt: float, safety: float) -> tuple[float, float, float]:
    """(birim çıkış W, gerekli W, gerekli adet/metre)"""
    out = c_w * (dt / 50.0) ** n
    need = q_w * (1 + safety / 100.0)
    return (out, need, need / out)


def _radiator_calc(a: dict[str, Any], _ctx) -> str:
    try:
        ts, tr = _num(a.get("supply_c")), _num(a.get("return_c"))
        ts = 70.0 if ts is None else ts
        tr = 50.0 if tr is None else tr
        room0 = _num(a.get("room_c"))
        room0 = 20.0 if room0 is None else room0
        if tr >= ts:
            raise CalcError("Dönüş sıcaklığı gidiş sıcaklığından düşük olmalı; hesap yapılamadı.")
        c_w = _pos(a, "catalog_w_at_dt50", "Radyatörün ΔT=50 K'daki ısı çıkışı (catalog_w_at_dt50; W/metre ya da W/parça, üretici kataloğundan)")
        n = _num(a.get("n"))
        n = RAD_N_DEFAULT if n is None else n
        if not 1.0 <= n <= 1.6:
            raise CalcError("Radyatör üssü n 1,0-1,6 arasında olmalı (genelde 1,25-1,35); hesap yapılamadı.")
        safety = _num(a.get("safety_pct"))
        safety = 10.0 if safety is None else safety
        if safety < 0 or safety > 100:
            raise CalcError("Emniyet payı 0-100 % arasında olmalı; hesap yapılamadı.")
        unit = str(a.get("unit") or "metre").strip()
        rooms = office_json(a.get("rooms"))
        if not rooms:
            rooms = [{"name": "Mahal", "q_w": _pos(a, "heat_loss_w", "Mahal ısı kaybı (heat_loss_w, W)"), "room_c": room0}]
        lines, total_need, total_units = [], 0.0, 0
        for r in rooms:
            if not isinstance(r, dict):
                continue
            q = _num(r.get("q_w"))
            if q is None or q <= 0:
                raise CalcError(f"'{r.get('name', '?')}' mahallinin ısı kaybı (q_w) geçersiz; hesap yapılamadı.")
            tr_room = _num(r.get("room_c"))
            troom = room0 if tr_room is None else tr_room
            dt = (ts + tr) / 2.0 - troom
            if dt <= 0:
                raise CalcError(f"'{r.get('name', '?')}': ortalama su sıcaklığı oda sıcaklığından yüksek olmalı (ΔT ≤ 0); hesap yapılamadı.")
            out, need, count = _rad_each(q, c_w, n, dt, safety)
            total_need += need
            if unit == "metre":
                lines.append(f"{r.get('name', 'Mahal')}: {_f(q, 0)} W → {_f(need, 0)} W; ΔT={_f(dt, 1)} K, birim çıkış {_f(out, 0)} W/m → {_f(count, 2)} m")
                total_units += count
            else:
                k = math.ceil(count - 1e-9)
                lines.append(f"{r.get('name', 'Mahal')}: {_f(q, 0)} W → {_f(need, 0)} W; ΔT={_f(dt, 1)} K, birim çıkış {_f(out, 0)} W → {k} {unit}")
                total_units += k
        tail = f"Toplam {_f(total_need, 0)} W; " + (f"{_f(total_units, 2)} m radyatör." if unit == "metre" else f"{int(total_units)} {unit}.")
        return (
            f"Radyatör seçimi ({_f(ts, 0)}/{_f(tr, 0)} °C, n={_f(n, 2)}, emniyet %{_f(safety, 0)}; E = C·(ΔT/50)^n): " + " | ".join(lines) + ". " + tail
            + " Çıkış değeri ve n katalogdan alınmalı; varsayılan n yaklaşık değerdir."
        )
    except CalcError as exc:
        return str(exc)


def office_json(v: Any) -> list[Any]:
    from .office import _json_arg

    v = _json_arg(v)
    return v if isinstance(v, list) else []


def _heat_loss(a: dict[str, Any], _ctx) -> str:
    """Mahal ısı kaybı: Q = Σ U·A·ΔT·(1+zam) + 0,34·n·V·ΔT. U değerleri kullanıcıdan gelir (uydurulmaz)."""
    try:
        t_in, t_out = _num(a.get("room_c")), _num(a.get("outdoor_c"))
        t_in = 20.0 if t_in is None else t_in
        city_note = ""
        if t_out is None and a.get("city"):
            c = _city(a.get("city"))
            t_out, city_note = c["winter_c"], f" Dış sıcaklık {c['name']} için tablo değeri {_f(c['winter_c'], 0)} °C."
        if t_out is None:
            raise CalcError("Dış tasarım sıcaklığı (outdoor_c) ya da şehir (city) gerekli; hesap yapılamadı.")
        els = office_json(a.get("elements"))
        vol, ach = _num(a.get("volume_m3")), _num(a.get("air_changes_per_h"))
        if not els and not (vol and ach):
            raise CalcError("Yapı elemanları (elements: name, u, area_m2) ya da hacim ve hava değişimi gerekli; hesap yapılamadı.")
        zam = _num(a.get("surcharge_pct"))
        zam = 0.0 if zam is None else zam
        safety = _num(a.get("safety_pct"))
        safety = 0.0 if safety is None else safety
        if min(zam, safety) < 0:
            raise CalcError("Zam ve emniyet payı negatif olamaz; hesap yapılamadı.")
        dt0 = t_in - t_out
        if dt0 <= 0:
            raise CalcError("İç sıcaklık dış sıcaklıktan yüksek olmalı; hesap yapılamadı.")
        lines, trans = [], 0.0
        for e in els:
            if not isinstance(e, dict):
                continue
            u, area = _num(e.get("u")), _num(e.get("area_m2"))
            if u is None or u <= 0 or area is None or area <= 0:
                raise CalcError(f"'{e.get('name', '?')}' elemanı için U (W/m²K) ve alan (m²) geçerli sayı olmalı; hesap yapılamadı.")
            dt = _num(e.get("dt"))
            dt = dt0 if dt is None else dt  # bitişik ısıtılmayan ortam için o elemana özel ΔT verilebilir
            q = u * area * dt
            trans += q
            lines.append(f"{e.get('name', 'Eleman')}: {_f(u, 2)}×{_f(area, 2)}×{_f(dt, 1)} = {_f(q, 0)} W")
        trans_z = trans * (1 + zam / 100.0)
        inf = 0.34 * ach * vol * dt0 if vol and ach and vol > 0 and ach >= 0 else 0.0
        total = (trans_z + inf) * (1 + safety / 100.0)
        parts = [f"İletim {_f(trans, 0)} W" + (f" (zamlı {_f(trans_z, 0)} W)" if zam else "")]
        if inf:
            parts.append(f"hava değişimi 0,34·{_f(ach, 2)}·{_f(vol, 1)}·{_f(dt0, 0)} = {_f(inf, 0)} W")
        return (
            f"ΔT={_f(dt0, 0)} K ({_f(t_in, 0)}/{_f(t_out, 0)} °C). " + "; ".join(lines) + (". " if lines else "") + " + ".join(parts)
            + f" → toplam {_f(total, 0)} W ≈ {_f(total / 1000, 2)} kW" + (f" (%{_f(safety, 0)} emniyet dahil)" if safety else "")
            + f".{city_note} U değerleri ve zamlar verdiğin değerlerdir; TS 825 / TS 2164 / TS EN 12831 resmî hesabının yerini tutmaz."
        )
    except CalcError as exc:
        return str(exc)


def _duct_pressure(a: dict[str, Any], _ctx) -> str:
    """Hava kanalı hat basınç kaybı: Darcy sürtünmesi + ζ·ρv²/2 + cihaz kayıpları + emniyet payı."""
    try:
        lines = office_json(a.get("sections"))
        if not lines:
            raise CalcError("Kanal kısımları (sections: flow_m3h, shape, w_cm/h_cm ya da d_cm, length_m, zeta_sum) gerekli; hesap yapılamadı.")
        equip = _num(a.get("equipment_pa")) or 0.0
        safety = _num(a.get("safety_pct"))
        safety = 10.0 if safety is None else safety
        if equip < 0 or safety < 0:
            raise CalcError("Cihaz kaybı ve emniyet payı negatif olamaz; hesap yapılamadı.")
        total, rows = 0.0, []
        for i, s in enumerate(lines, 1):
            if not isinstance(s, dict):
                continue
            q, length = _num(s.get("flow_m3h")), _num(s.get("length_m"))
            if q is None or q <= 0 or length is None or length < 0:
                raise CalcError(f"{i}. kısımda debi ve boy geçerli olmalı; hesap yapılamadı.")
            shape = str(s.get("shape") or "daire").strip().casefold()
            if shape in ("daire", "round", "circle"):
                d = _num(s.get("d_cm"))
                if d is None or d <= 0:
                    raise CalcError(f"{i}. kısımda daire kanal çapı (d_cm) gerekli; hesap yapılamadı.")
                area, deq = math.pi * (d / 100) ** 2 / 4, d * 10.0
                lab = f"Ø{_f(d, 0)} cm"
            else:
                w, h = _num(s.get("w_cm")), _num(s.get("h_cm"))
                if not w or not h or w <= 0 or h <= 0:
                    raise CalcError(f"{i}. kısımda kutu kanal eni ve boyu (w_cm, h_cm) gerekli; hesap yapılamadı.")
                area = w * h / 1e4
                wm, hm = w * 10.0, h * 10.0
                deq = 1.3 * (wm * hm) ** 0.625 / (wm + hm) ** 0.25
                lab = f"{_f(w, 0)}×{_f(h, 0)} cm"
            v = q / 3600.0 / area
            dyn = AIR_RHO * v * v / 2
            # sürtünme: eşdeğer çapla ama gerçek kesitteki hızla hesaplanır
            re = AIR_RHO * v * (deq / 1000) / AIR_MU
            f = friction_factor(re, DUCT_ROUGH_MM / deq)
            fr = f * length / (deq / 1000) * dyn
            zeta = _num(s.get("zeta_sum")) or 0.0
            loc = zeta * dyn
            total += fr + loc
            rows.append(f"{i}) {lab}, {_f(q, 0)} m³/h, v={_f(v)} m/s, sürtünme {_f(fr, 1)} Pa + ek parça {_f(loc, 1)} Pa")
        full = (total + equip) * (1 + safety / 100.0)
        return (
            " | ".join(rows) + f". Hat toplamı {_f(total, 1)} Pa; cihazlar (panjur/filtre/ısıtıcı) {_f(equip, 0)} Pa; %{_f(safety, 0)} emniyetle toplam {_f(full, 0)} Pa = {_f(full / 9.80665, 1)} mmSS. "
            "Fan seçimi için bu basınç ve toplam debi kullanılır. (20 °C hava, galvaniz sac; ζ değerlerini sen ver.)"
        )
    except CalcError as exc:
        return str(exc)


UNITS: dict[str, dict[str, float]] = {  # her kategori: birim -> temel birime çarpan
    "güç": {"w": 1.0, "kw": 1000.0, "mw": 1e6, "kcal/h": 1.163, "btu/h": 0.29307107, "btu": 0.29307107, "tr": 3516.8528, "hp": 745.69987},
    "basınç": {"pa": 1.0, "kpa": 1000.0, "bar": 1e5, "mbar": 100.0, "mmss": 9.80665, "mss": 9806.65, "psi": 6894.7573, "atm": 101325.0, "mmhg": 133.322},
    "debi": {"m3/h": 1.0, "l/s": 3.6, "l/dk": 0.06, "l/min": 0.06, "gpm": 0.2271247, "m3/s": 3600.0, "cfm": 1.699011},
    "uzunluk": {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0, "inç": 0.0254, "in": 0.0254, "ft": 0.3048},
    "enerji": {"j": 1.0, "kj": 1e3, "mj": 1e6, "kwh": 3.6e6, "kcal": 4186.8, "btu": 1055.056, "therm": 1.055056e8},
}
_ALIAS_U = {"kcal/saat": "kcal/h", "kcal/s": "kcal/h", "mss": "mss", "mmsu": "mmss", "mmh2o": "mmss", "mh2o": "mss", "ton": "tr", "lt/s": "l/s", "lt/dk": "l/dk", "lt/min": "l/min", "m³/h": "m3/h", "m³/s": "m3/s"}


def _unit_convert(a: dict[str, Any], _ctx) -> str:
    try:
        val = _num(a.get("value"))
        if val is None:
            raise CalcError("Çevrilecek sayı (value) geçersiz ya da eksik; çevrilemedi.")
        src = str(a.get("from") or "").strip().casefold().replace(" ", "")
        dst = str(a.get("to") or "").strip().casefold().replace(" ", "")
        src, dst = _ALIAS_U.get(src, src), _ALIAS_U.get(dst, dst)
        for cat, table in UNITS.items():
            if src in table and dst in table:
                out = val * table[src] / table[dst]
                return f"{_f(val, 4)} {a.get('from')} = {_f(out, 4)} {a.get('to')} ({cat})."
        known = sorted({u for t in UNITS.values() for u in t})
        raise CalcError(f"'{a.get('from')}' → '{a.get('to')}' çevrilemedi: birimler aynı türden ve tanıdık olmalı ({', '.join(known)}).")
    except CalcError as exc:
        return str(exc)



def _city(name: Any) -> dict[str, Any]:
    from . import climate_tr

    c = climate_tr.lookup(str(name))
    if c is None:
        raise CalcError(f"'{name}' diye bir il bulunamadı (tabloda 80 il var; Düzce yok); hesap yapılamadı. Dış sıcaklığı kendin ver.")
    return c


def _city_climate(a: dict[str, Any], _ctx) -> str:
    try:
        c = _city(a.get("city"))
        return (
            f"{c['name']}: kış dış tasarım sıcaklığı {_f(c['winter_c'], 0)} °C, yaz kuru termometre {_f(c['summer_dry_c'], 0)} °C, yaş termometre {_f(c['summer_wet_c'], 0)} °C, "
            f"rakım {_f(c['altitude_m'], 0)} m, enlem {_f(c['latitude'], 2)}°. (Tablo değerleri; resmî proje için TS 2164'teki güncel değerle doğrula.)"
        )
    except CalcError as exc:
        return str(exc)


# ---- şemalar -------------------------------------------------------------------------------------------
_FLOW = {
    "flow_m3h": {"type": "number", "description": "Debi m³/h"},
    "flow_lps": {"type": "number", "description": "Debi L/s"},
    "flow_lpm": {"type": "number", "description": "Debi L/dk"},
    "power_kw": {"type": "number", "description": "Isıl güç kW (debi yerine; delta_t ile birlikte)"},
    "delta_t": {"type": "number", "description": "Gidiş-dönüş sıcaklık farkı °C (power_kw ile)"},
    "temp": {"type": "number", "description": "Su sıcaklığı °C (varsayılan 20)"},
}
_MAT = {"type": "string", "description": "Boru türü: celik (varsayılan), sch40, ppr, bakir"}

SCHEMAS: dict[str, dict[str, Any]] = {
    "pipe_size": {
        "description": (
            "Verilen debiye (ya da kW + ΔT'ye) göre boru çapı önerir: hız sınırına uyan en küçük çap, hız ve Pa/m kaybıyla. "
            "'80 kW'lık hat için boru çapı ne olmalı', '20 m³/h için kaç çaplık boru' gibi isteklerde kullan. Kullanılan varsayımları (su sıcaklığı, "
            "hız sınırı, boru türü) kullanıcıya söyle. Ön boyutlandırmadır."
        ),
        "parameters": {"type": "object", "properties": {**_FLOW, "material": _MAT, "usage": {"type": "string", "description": "isitma_sogutma (1,5 m/s), kullanma_suyu (1,5), sprinkler (6), yangin (6)"}, "max_velocity": {"type": "number", "description": "Hız sınırı m/s (usage'ı geçersiz kılar)"}}},
        "handler": _pipe_size,
    },
    "pressure_drop": {
        "description": "Belirli çap ve boydaki borunun basınç kaybını hesaplar (Darcy-Weisbach): hız, Pa/m, toplam kPa/bar/mSS. Armatür kayıpları için k_sum (K toplamı) ya da equivalent_length_m ver.",
        "parameters": {
            "type": "object",
            "properties": {**_FLOW, "material": _MAT, "dn": {"type": "number", "description": "Anma çapı: çelik için DN, PPR/bakır için dış çap mm"}, "inner_diameter_mm": {"type": "number", "description": "İç çap mm (dn yerine)"}, "length_m": {"type": "number", "description": "Boru boyu m"}, "k_sum": {"type": "number", "description": "Yerel kayıp katsayıları toplamı"}, "equivalent_length_m": {"type": "number", "description": "Armatürlerin eşdeğer boyu m"}},
            "required": ["length_m"],
        },
        "handler": _pressure_drop,
    },
    "pump_calc": {
        "description": "Pompa gücü: debi ve basma yüksekliğinden hidrolik güç, mil gücü ve standart motor gücü. Verim (varsayılan %60) ve emniyet payı (1,15) varsayımdır; söyle.",
        "parameters": {"type": "object", "properties": {**_FLOW, "head_m": {"type": "number", "description": "Basma yüksekliği mSS"}, "head_bar": {"type": "number"}, "head_kpa": {"type": "number"}, "efficiency": {"type": "number", "description": "Pompa verimi 0,1-0,95 (varsayılan 0,6)"}, "margin": {"type": "number", "description": "Emniyet çarpanı (varsayılan 1,15)"}}},
        "handler": _pump_calc,
    },
    "expansion_tank": {
        "description": "Kapalı devre ısıtma/soğutma genleşme tankı hacmi: sistem su hacmi, dolum ve en yüksek sıcaklık, tank ön basıncı ve en yüksek basınçtan.",
        "parameters": {"type": "object", "properties": {"system_volume_l": {"type": "number", "description": "Sistemdeki toplam su hacmi L"}, "fill_temp": {"type": "number", "description": "Dolum sıcaklığı °C (varsayılan 10)"}, "max_temp": {"type": "number", "description": "En yüksek su sıcaklığı °C"}, "fill_pressure_bar": {"type": "number", "description": "Ön/dolum basıncı bar (g)"}, "max_pressure_bar": {"type": "number", "description": "En yüksek işletme basıncı bar (g)"}}, "required": ["system_volume_l", "max_temp", "fill_pressure_bar", "max_pressure_bar"]},
        "handler": _expansion_tank,
    },
    "sprinkler_calc": {
        "description": (
            "Sprinkler ön hidrolik hesabı. action=demand: tehlike sınıfı (lh, oh1-oh4) ya da yoğunluk×alandan gereken debi ve baş sayısı; "
            "action=head_pressure: K faktörü ile baş debisi/basıncı; action=pipe_loss: Sch40 boruda Hazen-Williams kaybı. Sınıf değerleri tipiktir, "
            "kullanıcıya TS EN 12845 / NFPA 13'ten teyit etmesini söyle; resmî hidrolik hesap yerine geçmez."
        ),
        "parameters": {"type": "object", "properties": {"action": {"type": "string", "description": "demand | head_pressure | pipe_loss"}, "hazard": {"type": "string", "description": "lh, oh1, oh2, oh3, oh4"}, "density_mm_min": {"type": "number"}, "area_m2": {"type": "number"}, "head_area_m2": {"type": "number", "description": "Baş başına azami alan"}, "k_factor": {"type": "number", "description": "L/dk/√bar (ör. 80)"}, "flow_lpm": {"type": "number"}, "pressure_bar": {"type": "number"}, "dn": {"type": "number"}, "length_m": {"type": "number"}, "c_factor": {"type": "number", "description": "Hazen-Williams C (varsayılan 120)"}}},
        "handler": _sprinkler_calc,
    },
    "quick_estimate": {
        "description": (
            "Hızlı kaba tahminler (teknikmuhendis.com rehberlerindeki pratik kurallar): kind=isi_pompasi (alan × W/m², iklim bölgesi 1-5 ve yalıtıma göre), "
            "kombi (hacim × kcal/h·m³ ÷ 860, dış sıcaklığa göre), klima_btu (m² × 500 BTU), sicak_su (kW'tan L/dk), boyler (hacim önerisi), denge_kabi (çap ≈ 3 × boru), "
            "kaskad (kaç kazan). 'Evim 120 m² kaç kW kombi', 'bu oda için kaç BTU klima' gibi isteklerde kullan. Bunlar proje hesabı değildir; "
            "gerçek ısı kaybı hesabının yerini tutmaz, kullanıcıya söyle."
        ),
        "parameters": {"type": "object", "properties": {
            "kind": {"type": "string", "description": "isi_pompasi | kombi | klima_btu | sicak_su | boyler | denge_kabi | kaskad"},
            "area_m2": {"type": "number"}, "zone": {"type": "integer", "description": "İklim bölgesi 1-5 (ısı pompası)"}, "insulation": {"type": "string", "description": "iyi | orta | kotu"},
            "ceiling_m": {"type": "number", "description": "Tavan yüksekliği (varsayılan 2,7)"}, "condition": {"type": "string", "description": "yalitimli_korunakli | yalitimli_acik | yalitimsiz_korunakli | yalitimsiz_acik"},
            "outdoor_temp": {"type": "number", "description": "Dış tasarım sıcaklığı °C (varsayılan -12)"}, "city": {"type": "string", "description": "İl adı: dış sıcaklık tablodan alınır (kombi)"}, "margin_pct": {"type": "number", "description": "Güvenlik payı %"},
            "power_kw": {"type": "number"}, "delta_t": {"type": "number", "description": "Sıcak su sıcaklık farkı °C (varsayılan 35)"}, "pipe_dn": {"type": "number"}, "load_kw": {"type": "number"}, "unit_kw": {"type": "number", "description": "Kazan gücü kW (varsayılan 115)"}},
            "required": ["kind"]},
        "handler": _quick_estimate,
    },
    "radiator_calc": {
        "description": (
            "Radyatör seçimi: mahal ısı kaybı (W) ve gidiş/dönüş sıcaklığından gereken radyatör uzunluğu ya da adedi (E = C·(ΔT/50)^n, ΔT = (Tg+Td)/2 − Toda; TS EN 442). "
            "Radyatörün ΔT=50 K'daki ısı çıkışı (W/m ya da W/parça) KATALOGDAN gerekir; kullanıcı vermediyse sor, uydurma. Birden çok mahal için rooms listesi ver."
        ),
        "parameters": {"type": "object", "properties": {
            "heat_loss_w": {"type": "number", "description": "Tek mahal ısı kaybı W"}, "rooms": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "q_w": {"type": "number"}, "room_c": {"type": "number"}}, "required": ["q_w"]}},
            "supply_c": {"type": "number", "description": "Gidiş °C (varsayılan 70)"}, "return_c": {"type": "number", "description": "Dönüş °C (varsayılan 50)"}, "room_c": {"type": "number", "description": "Oda sıcaklığı °C (varsayılan 20)"},
            "catalog_w_at_dt50": {"type": "number", "description": "Katalog ısı çıkışı ΔT=50 K'da (W/metre ya da W/parça)"}, "n": {"type": "number", "description": "Radyatör üssü (varsayılan 1,3)"},
            "safety_pct": {"type": "number", "description": "Emniyet payı % (varsayılan 10)"}, "unit": {"type": "string", "description": "metre (varsayılan) ya da adet/dilim/panel"}},
            "required": ["catalog_w_at_dt50"]},
        "handler": _radiator_calc,
    },
    "heat_loss": {
        "description": (
            "Mahal ısı kaybı: Q = Σ U·A·ΔT (+ zam %) + 0,34·n·V·ΔT (hava değişimi). U değerlerini (W/m²K) ve alanları kullanıcı verir; U uydurma. "
            "Sonuç ön hesaptır, TS 825 / TS 2164 / TS EN 12831 resmî hesabının yerini tutmaz."
        ),
        "parameters": {"type": "object", "properties": {
            "outdoor_c": {"type": "number", "description": "Dış tasarım sıcaklığı °C (yoksa city ver)"}, "city": {"type": "string", "description": "İl adı: dış sıcaklık tablodan alınır"}, "room_c": {"type": "number", "description": "İç sıcaklık °C (varsayılan 20)"},
            "elements": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "u": {"type": "number"}, "area_m2": {"type": "number"}, "dt": {"type": "number", "description": "Bitişik ısıtılmayan ortam için özel ΔT"}}, "required": ["u", "area_m2"]}},
            "volume_m3": {"type": "number"}, "air_changes_per_h": {"type": "number"}, "surcharge_pct": {"type": "number", "description": "Yön/kat/yükseklik zammı %"}, "safety_pct": {"type": "number"}},
            "required": []},
        "handler": _heat_loss,
    },
    "duct_pressure": {
        "description": "Hava kanalı hattı toplam basınç kaybı (fan seçimi için): her kısım için debi, daire ya da kutu ölçü, boy ve ek parça ζ toplamı; panjur/filtre/ısıtıcı kayıpları Pa olarak eklenir; %10 emniyet (ayarlanabilir). Sonuç Pa ve mmSS.",
        "parameters": {"type": "object", "properties": {
            "sections": {"type": "array", "items": {"type": "object", "properties": {"flow_m3h": {"type": "number"}, "shape": {"type": "string", "description": "daire | kutu"}, "d_cm": {"type": "number"}, "w_cm": {"type": "number"}, "h_cm": {"type": "number"}, "length_m": {"type": "number"}, "zeta_sum": {"type": "number", "description": "Ek parça kayıp katsayıları toplamı"}}, "required": ["flow_m3h", "length_m"]}},
            "equipment_pa": {"type": "number", "description": "Cihaz kayıpları toplamı Pa"}, "safety_pct": {"type": "number"}}, "required": ["sections"]},
        "handler": _duct_pressure,
    },
    "unit_convert": {
        "description": "Mühendislik birim çevirme: güç (W, kW, kcal/h, BTU/h, TR, hp), basınç (Pa, kPa, bar, mbar, mmSS, mSS, psi, atm), debi (m3/h, L/s, L/dk, gpm, cfm), uzunluk, enerji (kWh, MJ, kcal, BTU).",
        "parameters": {"type": "object", "properties": {"value": {"type": "number"}, "from": {"type": "string"}, "to": {"type": "string"}}, "required": ["value", "from", "to"]},
        "handler": _unit_convert,
    },
    "city_climate": {
        "description": "Türkiye illeri için iklim verisi: kış dış tasarım sıcaklığı (TS 2164 tarzı), yaz kuru/yaş termometre, rakım, enlem. 'Ankara'da dış sıcaklık kaç' gibi isteklerde kullan; ısı kaybı ve kombi hesapları için city vermen de yeterli.",
        "parameters": {"type": "object", "properties": {"city": {"type": "string", "description": "İl adı (Türkçe karakter şart değil)"}}, "required": ["city"]},
        "handler": _city_climate,
    },
    "duct_size": {
        "description": "Hava kanalı boyutlandırma: debiden yuvarlak kanal çapı (ve istenirse verilen yükseklikte dikdörtgen kanal), hız ve Pa/m; total_pressure_pa verilirse fan mil gücü ve motor.",
        "parameters": {"type": "object", "properties": {"airflow_m3h": {"type": "number"}, "velocity_ms": {"type": "number", "description": "Hedef hız m/s (varsayılan 5)"}, "height_mm": {"type": "number", "description": "Dikdörtgen kanal yüksekliği mm"}, "total_pressure_pa": {"type": "number", "description": "Fan toplam basıncı Pa"}, "efficiency": {"type": "number"}}, "required": ["airflow_m3h"]},
        "handler": _duct_size,
    },
}


def register(registry) -> None:
    from .tools.registry import Tool

    for name, spec in SCHEMAS.items():
        registry.add(Tool(name=name, description=spec["description"], parameters=spec["parameters"], mac=spec["handler"], win=spec["handler"]))
