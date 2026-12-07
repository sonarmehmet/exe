"""Ekran form paneli: "ısı pompası hesabı yap" → ekranda kart açılır, seçimler ve sayılar orada girilir, sonuç aynı kartta çıkar.

Kart panelinin (cards.py) bir türüdür: haber kartı gibi gezilir; farkı kartın içinde seçim düğmeleri ve sayı kutuları olmasıdır.

Güvenlik: sayfa yalnızca alanları gösterir ve girilen değerleri geri yollar. Hangi aracın çalışacağı, sabit değerler, izinli seçenekler ve
sınırlar BURADAKİ katalogdan gelir; sayfadan gelen her değer burada yeniden doğrulanır (seçenek listede mi, sayı sınırda mı).
Formlar yalnızca salt hesap araçlarını çalıştırır (dosya yazmaz, bilgisayarı değiştirmez). Model keyfî form tanımlayamaz; katalogdan seçer.

Yeni form eklemek: FORMS'a bir kayıt ekle (alanlar + araç adı). Eklentiler de `forms.register_form(id, spec)` çağırabilir.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable

from .log import log

MAX_TEXT = 60
GROUPS = ("Isıtma", "Soğutma ve havalandırma", "Boru ve pompa", "Yangın", "Genel")


def _sel(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"v": v, "l": l} for v, l in pairs]


def _province_options() -> list[dict[str, str]]:
    try:
        from . import climate_tr

        names = sorted({ln.rsplit(None, 5)[0] for ln in climate_tr._RAW.strip().splitlines() if ln.strip()}, key=lambda s: climate_tr.fold(s))
    except Exception:  # pragma: no cover
        return []
    return [{"v": "", "l": "— seçme —"}] + [{"v": n, "l": n} for n in names]


def _num(name: str, label: str, *, unit: str = "", value: str = "", lo: float | None = None, hi: float | None = None, required: bool = False, hint: str = "") -> dict[str, Any]:
    return {"name": name, "label": label, "type": "number", "unit": unit, "value": value, "min": lo, "max": hi, "required": required, "hint": hint}


def _choice(name: str, label: str, options: list[dict[str, str]], value: str = "", required: bool = False, hint: str = "") -> dict[str, Any]:
    return {"name": name, "label": label, "type": "select", "options": options, "value": value or (options[0]["v"] if options else ""), "required": required, "hint": hint}


def _text(name: str, label: str, value: str = "", required: bool = False, hint: str = "") -> dict[str, Any]:
    return {"name": name, "label": label, "type": "text", "value": value, "required": required, "hint": hint}


# ---- yardımcı: birden çok alandan liste kuran biçimlendiriciler -------------------------------------
def _build_heat_loss(v: dict[str, Any]) -> dict[str, Any]:
    els = []
    for key, name in (("wall", "Dış duvar"), ("win", "Pencere"), ("roof", "Tavan/çatı"), ("floor", "Döşeme")):
        u, a = v.get(f"{key}_u"), v.get(f"{key}_a")
        if (u is None) != (a is None):
            raise ValueError(f"{name} için hem U değerini hem alanı gir.")
        if u is not None:
            els.append({"name": name, "u": u, "area_m2": a})
    out: dict[str, Any] = {"elements": els}
    for k in ("city", "outdoor_c", "room_c", "volume_m3", "air_changes_per_h", "surcharge_pct", "safety_pct"):
        if v.get(k) not in (None, ""):
            out[k] = v[k]
    if not els:
        raise ValueError("En az bir yapı elemanı (duvar, pencere, tavan ya da döşeme) için U ve alan gir.")
    return out


def _build_radiator(v: dict[str, Any]) -> dict[str, Any]:
    return {k: v[k] for k in ("heat_loss_w", "supply_c", "return_c", "room_c", "catalog_w_at_dt50", "n", "safety_pct", "unit") if v.get(k) not in (None, "")}


def _build_unit(v: dict[str, Any]) -> dict[str, Any]:
    return {"value": v.get("value"), "from": v.get("from"), "to": v.get("to")}


BUILDERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {"heat_loss": _build_heat_loss, "radiator": _build_radiator, "unit": _build_unit}

_MAT = _sel(("celik", "Çelik (DIN 2440)"), ("sch40", "Sch40 çelik"), ("ppr", "PPR"), ("bakir", "Bakır"))
_INS = _sel(("iyi", "İyi (yeni bina)"), ("orta", "Orta"), ("kotu", "Kötü (eski bina)"))
_ZONE = _sel(("1", "1. bölge (Antalya, İzmir)"), ("2", "2. bölge (İstanbul, Bursa)"), ("3", "3. bölge (Ankara, Bolu)"), ("4", "4. bölge (Sivas, Kayseri)"), ("5", "5. bölge (Erzurum, Kars)"))
_COND = _sel(("yalitimli_korunakli", "Yalıtımlı, korunaklı"), ("yalitimli_acik", "Yalıtımlı, açık"), ("yalitimsiz_korunakli", "Yalıtımsız, korunaklı"), ("yalitimsiz_acik", "Yalıtımsız, açık"))
_USAGE = _sel(("isitma_sogutma", "Isıtma / soğutma"), ("kullanma_suyu", "Kullanma suyu"), ("sprinkler", "Sprinkler"), ("yangin", "Yangın dolabı"))
_UNITS = _sel(("kw", "kW"), ("w", "W"), ("kcal/h", "kcal/h"), ("btu/h", "BTU/h"), ("tr", "TR"), ("bar", "bar"), ("kpa", "kPa"), ("mss", "mSS"), ("mmss", "mmSS"), ("psi", "psi"), ("m3/h", "m³/h"), ("l/s", "L/s"), ("l/dk", "L/dk"), ("gpm", "gpm"), ("cfm", "cfm"))

FORMS: dict[str, dict[str, Any]] = {
    "isi_pompasi": {
        "title": "Isı pompası kapasitesi", "group": "Isıtma", "tool": "quick_estimate", "fixed": {"kind": "isi_pompasi"},
        "blurb": "Alan, iklim bölgesi ve yalıtıma göre kaba ısıtma ihtiyacı (kW). Proje hesabı değildir.",
        "keywords": "ısı pompası isi pompasi heat pump",
        "fields": [_num("area_m2", "Isıtılacak alan", unit="m²", lo=5, hi=20000, required=True), _choice("zone", "İklim bölgesi", _ZONE, "3"), _choice("insulation", "Yalıtım", _INS, "orta")],
    },
    "kombi": {
        "title": "Kombi / kazan gücü", "group": "Isıtma", "tool": "quick_estimate", "fixed": {"kind": "kombi"},
        "blurb": "Hacim ve bina durumuna göre kaba kombi gücü. İl seçersen dış sıcaklık tablodan alınır.",
        "keywords": "kombi kazan kaç kw",
        "fields": [_num("area_m2", "Net alan", unit="m²", lo=5, hi=5000, required=True), _num("ceiling_m", "Tavan yüksekliği", unit="m", value="2.7", lo=2, hi=8), _choice("condition", "Bina durumu", _COND, "yalitimli_korunakli"), _choice("city", "İl (dış sıcaklık için)", _province_options()), _num("outdoor_temp", "Ya da dış sıcaklık", unit="°C", lo=-40, hi=15, hint="İl seçtiysen boş bırak"), _num("margin_pct", "Güvenlik payı", unit="%", lo=0, hi=100)],
    },
    "klima": {
        "title": "Klima kapasitesi (BTU)", "group": "Soğutma ve havalandırma", "tool": "quick_estimate", "fixed": {"kind": "klima_btu"},
        "blurb": "Oda alanından kaba BTU ve yakın standart klima kapasitesi.", "keywords": "klima btu",
        "fields": [_num("area_m2", "Oda alanı", unit="m²", lo=3, hi=1000, required=True)],
    },
    "sicak_su": {
        "title": "Kombi sıcak su debisi", "group": "Isıtma", "tool": "quick_estimate", "fixed": {"kind": "sicak_su"},
        "blurb": "Kombi gücü ve sıcaklık farkından yaklaşık L/dk sıcak su.", "keywords": "sıcak su debi kombi",
        "fields": [_num("power_kw", "Kombi gücü", unit="kW", lo=1, hi=2000, required=True), _num("delta_t", "Sıcaklık farkı", unit="°C", value="35", lo=5, hi=80)],
    },
    "kaskad": {
        "title": "Kaskad kazan sayısı", "group": "Isıtma", "tool": "quick_estimate", "fixed": {"kind": "kaskad"},
        "blurb": "Toplam ısı ihtiyacı ve kazan gücünden kazan adedi.", "keywords": "kaskad kazan",
        "fields": [_num("load_kw", "Toplam ısıtma ihtiyacı", unit="kW", lo=1, hi=20000, required=True), _num("unit_kw", "Kazan gücü", unit="kW", value="115", lo=5, hi=2000)],
    },
    "isi_kaybi": {
        "title": "Mahal ısı kaybı", "group": "Isıtma", "tool": "heat_loss", "build": "heat_loss",
        "blurb": "Q = ΣU·A·ΔT + hava değişimi. U değerlerini (W/m²K) sen girersin; uydurmam. Boş bıraktığın eleman hesaba girmez.",
        "keywords": "ısı kaybı isi kaybi mahal",
        "fields": [_choice("city", "İl (dış sıcaklık için)", _province_options()), _num("outdoor_c", "Ya da dış sıcaklık", unit="°C", lo=-40, hi=15), _num("room_c", "İç sıcaklık", unit="°C", value="20", lo=5, hi=35),
                   _num("wall_u", "Dış duvar U", unit="W/m²K", lo=0.05, hi=6), _num("wall_a", "Dış duvar alanı", unit="m²", lo=0, hi=100000),
                   _num("win_u", "Pencere U", unit="W/m²K", lo=0.05, hi=8), _num("win_a", "Pencere alanı", unit="m²", lo=0, hi=100000),
                   _num("roof_u", "Tavan/çatı U", unit="W/m²K", lo=0.05, hi=6), _num("roof_a", "Tavan/çatı alanı", unit="m²", lo=0, hi=100000),
                   _num("floor_u", "Döşeme U", unit="W/m²K", lo=0.05, hi=6), _num("floor_a", "Döşeme alanı", unit="m²", lo=0, hi=100000),
                   _num("volume_m3", "Oda hacmi", unit="m³", lo=1, hi=100000), _num("air_changes_per_h", "Hava değişimi", unit="1/h", value="0.5", lo=0, hi=20),
                   _num("safety_pct", "Emniyet payı", unit="%", lo=0, hi=100)],
    },
    "radyator": {
        "title": "Radyatör seçimi", "group": "Isıtma", "tool": "radiator_calc", "build": "radiator",
        "blurb": "Mahal ısı kaybından gereken radyatör uzunluğu / adedi. Katalog değeri (ΔT=50 K'daki W/m ya da W/parça) üretici kataloğundan gelir; uydurmam.",
        "keywords": "radyatör radyator",
        "fields": [_num("heat_loss_w", "Mahal ısı kaybı", unit="W", lo=10, hi=500000, required=True), _num("catalog_w_at_dt50", "Katalog ısı çıkışı (ΔT=50)", unit="W/birim", lo=10, hi=100000, required=True),
                   _choice("unit", "Birim", _sel(("metre", "Metre başına"), ("adet", "Parça/dilim başına"), ("panel", "Panel başına"))),
                   _num("supply_c", "Gidiş", unit="°C", value="70", lo=30, hi=110), _num("return_c", "Dönüş", unit="°C", value="50", lo=25, hi=100), _num("room_c", "Oda sıcaklığı", unit="°C", value="20", lo=5, hi=35),
                   _num("n", "Radyatör üssü n", value="1.3", lo=1, hi=1.8), _num("safety_pct", "Emniyet payı", unit="%", value="10", lo=0, hi=100)],
    },
    "boru_capi": {
        "title": "Boru çapı", "group": "Boru ve pompa", "tool": "pipe_size",
        "blurb": "Debiden (ya da kW ve ΔT'den) hız sınırına uyan en küçük çap. Debi VEYA güç gir.",
        "keywords": "boru çapı boru capi dn",
        "fields": [_num("flow_m3h", "Debi", unit="m³/h", lo=0.01, hi=100000), _num("power_kw", "Ya da güç", unit="kW", lo=0.1, hi=1000000), _num("delta_t", "Sıcaklık farkı (güçle)", unit="°C", value="20", lo=1, hi=100),
                   _choice("material", "Boru türü", _MAT), _choice("usage", "Kullanım", _USAGE)],
    },
    "basinc_kaybi": {
        "title": "Boru basınç kaybı", "group": "Boru ve pompa", "tool": "pressure_drop",
        "blurb": "Verilen çap ve boydaki borunun basınç kaybı (Darcy-Weisbach).", "keywords": "basınç kaybı basinc kaybi",
        "fields": [_num("flow_m3h", "Debi", unit="m³/h", lo=0.01, hi=100000, required=True), _choice("material", "Boru türü", _MAT), _num("dn", "Anma çapı (DN / dış çap mm)", lo=6, hi=1200, required=True),
                   _num("length_m", "Boru boyu", unit="m", lo=0.1, hi=100000, required=True), _num("k_sum", "Yerel kayıp K toplamı", lo=0, hi=1000), _num("equivalent_length_m", "Ya da eşdeğer boy", unit="m", lo=0, hi=100000)],
    },
    "pompa": {
        "title": "Pompa gücü", "group": "Boru ve pompa", "tool": "pump_calc",
        "blurb": "Debi ve basma yüksekliğinden hidrolik güç, mil gücü ve standart motor.", "keywords": "pompa motor gücü",
        "fields": [_num("flow_m3h", "Debi", unit="m³/h", lo=0.01, hi=100000, required=True), _num("head_m", "Basma yüksekliği", unit="mSS", lo=0.1, hi=2000, required=True), _num("efficiency", "Pompa verimi", value="0.6", lo=0.1, hi=0.95), _num("margin", "Emniyet çarpanı", value="1.15", lo=1, hi=2)],
    },
    "genlesme": {
        "title": "Genleşme tankı", "group": "Boru ve pompa", "tool": "expansion_tank",
        "blurb": "Kapalı devre ısıtma/soğutma genleşme tankı hacmi.", "keywords": "genleşme tankı genlesme",
        "fields": [_num("system_volume_l", "Sistem su hacmi", unit="L", lo=1, hi=10000000, required=True), _num("fill_temp", "Dolum sıcaklığı", unit="°C", value="10", lo=0, hi=40), _num("max_temp", "En yüksek su sıcaklığı", unit="°C", value="80", lo=20, hi=130, required=True),
                   _num("fill_pressure_bar", "Ön/dolum basıncı", unit="bar", value="1.5", lo=0.1, hi=20, required=True), _num("max_pressure_bar", "En yüksek işletme basıncı", unit="bar", value="3", lo=0.2, hi=40, required=True)],
    },
    "kanal": {
        "title": "Hava kanalı boyutu", "group": "Soğutma ve havalandırma", "tool": "duct_size",
        "blurb": "Debiden yuvarlak çap ve istenirse verilen yükseklikte dikdörtgen kanal; fan basıncı verirsen fan gücü.", "keywords": "kanal hava kanalı fan",
        "fields": [_num("airflow_m3h", "Hava debisi", unit="m³/h", lo=10, hi=1000000, required=True), _num("velocity_ms", "Hedef hız", unit="m/s", value="5", lo=1, hi=25), _num("height_mm", "Kanal yüksekliği", unit="mm", lo=50, hi=3000), _num("total_pressure_pa", "Fan toplam basıncı", unit="Pa", lo=10, hi=10000)],
    },
    "sprinkler": {
        "title": "Sprinkler debisi", "group": "Yangın", "tool": "sprinkler_calc", "fixed": {"action": "demand"},
        "blurb": "Tehlike sınıfından gereken debi ve baş sayısı. Sınıf değerleri tipiktir; TS EN 12845 / NFPA 13'ten teyit et.", "keywords": "sprinkler yangın",
        "fields": [_choice("hazard", "Tehlike sınıfı", _sel(("lh", "LH (hafif)"), ("oh1", "OH1"), ("oh2", "OH2"), ("oh3", "OH3"), ("oh4", "OH4")), "oh1"), _num("area_m2", "Koruma alanı (isteğe bağlı)", unit="m²", lo=1, hi=1000000), _num("head_area_m2", "Baş başına alan", unit="m²", lo=1, hi=30)],
    },
    "iklim": {
        "title": "İl iklim verisi", "group": "Genel", "tool": "city_climate",
        "blurb": "Kış dış tasarım sıcaklığı, yaz sıcaklıkları, rakım ve enlem.", "keywords": "iklim şehir dış sıcaklık",
        "fields": [_choice("city", "İl", _province_options()[1:], required=True)],
    },
    "birim": {
        "title": "Birim çevirme", "group": "Genel", "tool": "unit_convert", "build": "unit",
        "blurb": "Güç, basınç, debi, uzunluk ve enerji birimleri.", "keywords": "birim çevir",
        "fields": [_num("value", "Değer", required=True, lo=-1e12, hi=1e12), _choice("from", "Şundan", _UNITS, "kw"), _choice("to", "Şuna", _UNITS, "kcal/h")],
    },
}


def register_form(form_id: str, spec: dict[str, Any]) -> None:
    """Eklentiler için: kendi formunu kataloğa ekler. spec: title, tool, fields, (group, blurb, fixed, build)."""
    if not re.fullmatch(r"[a-z0-9_]{2,30}", form_id) or "tool" not in spec or "fields" not in spec:
        raise ValueError("Geçersiz form tanımı.")
    FORMS[form_id] = {"group": "Genel", "blurb": "", "title": form_id, **spec}


# ---- doğrulama -------------------------------------------------------------------------------------
_NUM_OK = re.compile(r"^[+-]?\d+(\.\d+)?$")


def parse_number(raw: Any) -> float | None:
    """'1.250,5' / '1250.5' / '12,5' → float; geçersizse None."""
    s = str(raw if raw is not None else "").strip().replace(" ", "").replace(" ", "")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    if not _NUM_OK.match(s):
        return None
    x = float(s)
    return x if math.isfinite(x) else None


def _one(f: dict[str, Any], raw: Any) -> tuple[Any, str]:
    """Tek alanı doğrular → (değer | None (boş), hata cümlesi)."""
    if raw is None or str(raw).strip() == "":
        return (None, f"'{f['label']}' gerekli; hesap yapılamadı." if f.get("required") else "")
    if f["type"] == "select":
        if str(raw) not in {o["v"] for o in f["options"]}:
            return (None, f"'{f['label']}' için listedeki seçeneklerden birini seç; hesap yapılamadı.")
        return (str(raw), "")
    if f["type"] == "number":
        x = parse_number(raw)
        if x is None:
            return (None, f"'{f['label']}' geçerli bir sayı olmalı; hesap yapılamadı.")
        lo, hi = f.get("min"), f.get("max")
        if (lo is not None and x < lo) or (hi is not None and x > hi):
            return (None, f"'{f['label']}' {lo} ile {hi} arasında olmalı; hesap yapılamadı.")
        return (x, "")
    return (re.sub(r"\s+", " ", str(raw)).strip()[:MAX_TEXT], "")


def clean_values(form_id: str, values: Any) -> tuple[dict[str, Any], str]:
    """Sayfadan gelen değerleri katalogdaki alanlara göre doğrular → ({alan: değer}, hata cümlesi)."""
    spec = FORMS.get(form_id)
    if spec is None:
        return ({}, "Bilinmeyen form.")
    vals = values if isinstance(values, dict) else {}
    out: dict[str, Any] = {}
    for f in spec["fields"]:
        v, err = _one(f, vals.get(f["name"]))
        if err:
            return ({}, err)
        if v is None and f["type"] == "select" and f.get("value"):
            v = f["value"]  # seçim alanı boş geldiyse (sesle doldurulmadı) kartın varsayılanı
        if v is not None:
            out[f["name"]] = v
    return (out, "")


def build_args(form_id: str, values: dict[str, Any]) -> dict[str, Any]:
    spec = FORMS[form_id]
    if spec.get("build"):
        return {**spec.get("fixed", {}), **BUILDERS[spec["build"]](values)}
    args = dict(spec.get("fixed", {}))
    for k, v in values.items():
        args[k] = int(v) if k == "zone" else v
    return args


def submit(form_id: str, values: Any) -> tuple[str, bool]:
    """Formu çalıştırır → (sonuç metni, başarılı mı). Yalnızca katalogdaki aracı çağırır."""
    spec = FORMS.get(form_id)
    if spec is None:
        return ("Bilinmeyen form; hesap yapılamadı.", False)
    vals, err = clean_values(form_id, values)
    if err:
        return (err, False)
    try:
        args = build_args(form_id, vals)
    except ValueError as exc:
        return (f"{exc} Hesap yapılamadı.", False)
    from .tools import ToolContext, registry

    text, ok = registry.call(spec["tool"], args, ToolContext())
    return (text or "Tamam.", ok)


# ---- sayfaya giden tanım ----------------------------------------------------------------------------
def page_spec(form_id: str, prefill: dict[str, Any] | None = None) -> dict[str, Any] | None:
    spec = FORMS.get(form_id)
    if spec is None:
        return None
    pre: dict[str, Any] = {}
    for f in spec["fields"]:
        if prefill and f["name"] in prefill:
            v, err = _one(f, prefill[f["name"]])
            if v is not None and not err:
                pre[f["name"]] = v
    fields = []
    for f in spec["fields"]:
        item = {k: f.get(k) for k in ("name", "label", "type", "unit", "hint", "required")}
        val = pre.get(f["name"], f.get("value", ""))
        item["value"] = ("" if val is None else (str(int(val)) if isinstance(val, float) and val == int(val) else str(val)))
        if f["type"] == "select":
            item["options"] = f["options"]
        fields.append(item)
    return {"id": form_id, "fields": fields, "submit": "HESAPLA"}


def field_help(form_id: str) -> str:
    spec = FORMS.get(form_id)
    if spec is None:
        return ""
    parts = []
    for f in spec["fields"]:
        extra = ""
        if f["type"] == "select":
            extra = " [" + ", ".join(o["v"] for o in f["options"][:8]) + ("…" if len(f["options"]) > 8 else "") + "]"
        parts.append(f"{f['name']} ({f['label']}{extra})")
    return "; ".join(parts)


# ---- kartlar ---------------------------------------------------------------------------------------
def form_card(form_id: str, prefill: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = FORMS[form_id]
    return {
        "title": spec["title"], "subtitle": spec.get("group", "Genel").upper() + " · HESAP PANELİ", "body": spec.get("blurb", ""), "badge": "FORM",
        "form": {"id": form_id, "prefill": prefill or {}},
        "actions": [{"label": "MENÜ", "kind": "form", "id": "menu"}],
    }


def menu_cards() -> list[dict[str, Any]]:
    cards = []
    for g in GROUPS:
        for fid, spec in FORMS.items():
            if spec.get("group", "Genel") != g:
                continue
            cards.append({"title": spec["title"], "subtitle": g.upper(), "body": spec.get("blurb", ""), "badge": "HESAP", "actions": [{"label": "AÇ", "kind": "form", "id": fid}]})
    return cards


def find_form(query: str) -> str | None:
    q = re.sub(r"\s+", " ", str(query or "").strip().casefold())
    if not q:
        return None
    if q in FORMS:
        return q
    for fid, spec in FORMS.items():
        hay = (spec["title"] + " " + spec.get("keywords", "") + " " + fid).casefold()
        if q in hay or any(w and w in q for w in spec.get("keywords", "").casefold().split()):
            return fid
    return None


def open_form(form_id: str, prefill: dict[str, Any] | None = None) -> str:
    from . import cards

    if form_id == "menu":
        return cards.present("HESAP MENÜSÜ", menu_cards(), trusted=True)
    if form_id not in FORMS:
        return "Böyle bir form bulunamadı."
    return cards.present(FORMS[form_id]["title"].upper(), [form_card(form_id, prefill)], trusted=True)


# ---- araç ------------------------------------------------------------------------------------------
def tool_form(a: dict[str, Any], _ctx) -> str:
    raw = str(a.get("form") or "menu").strip()
    fid = "menu" if raw.casefold() in ("menu", "menü", "liste", "hepsi") else find_form(raw)
    if fid is None:
        return "Bu konuda hazır form bulunamadı. Formlar: " + ", ".join(f"{k} ({v['title']})" for k, v in FORMS.items()) + "."
    pre = a.get("values")
    if isinstance(pre, str):
        try:
            import json

            pre = json.loads(pre)
        except ValueError:
            pre = None
    msg = open_form(fid, pre if isinstance(pre, dict) else None)
    if fid != "menu" and msg.startswith(f"1 kart"):
        return f"'{FORMS[fid]['title']}' formu ekranda. Kullanıcı seçimleri ve sayıları ekranda girer, HESAPLA'ya basar (ya da sesle doldurtur: cards_control fill/calculate). Alanlar: {field_help(fid)}."
    return msg


SCHEMAS: dict[str, dict[str, Any]] = {
    "open_form": {
        "description": (
            "Ekranda HESAP/GİRİŞ FORMU kartı açar: seçim düğmeleri ve sayı kutuları olan bir panel; kullanıcı orada seçer, sayıları girer, HESAPLA'ya basar, sonuç aynı kartta çıkar. "
            "Kullanıcı 'ısı pompası hesabı yap', 'kombi kaç kW olmalı', 'boru çapı hesapla', 'radyatör seç', 'ısı kaybı hesapla' gibi bir hesap isterse ve gereken verileri HENÜZ vermediyse "
            "soru sormak yerine bunu aç; bildiği verileri values ile önceden doldur (ör. {\"area_m2\": 120}). Kullanıcı tüm verileri sözle verdiyse formu açma, doğrudan hesap aracını çağır. "
            "form: isi_pompasi, kombi, klima, sicak_su, kaskad, isi_kaybi, radyator, boru_capi, basinc_kaybi, pompa, genlesme, kanal, sprinkler, iklim, birim; "
            "'menu' ya da 'hesaplar' tüm hesapların kartlarını gösterir. Katalogda olmayan hesap için bu aracı kullanma."
        ),
        "parameters": {"type": "object", "properties": {
            "form": {"type": "string", "description": "Form kimliği ya da konu (isi_pompasi, kombi, boru_capi… ya da 'menu')"},
            "values": {"type": "string", "description": "Önceden doldurulacak alanlar, JSON metni: {\"area_m2\": 120, \"zone\": \"3\"}"},
        }, "required": ["form"]},
        "handler": tool_form,
    },
}


def register(registry) -> None:
    from .tools.registry import Tool

    for name, spec in SCHEMAS.items():
        registry.add(Tool(name=name, description=spec["description"], parameters=spec["parameters"], mac=spec["handler"], win=spec["handler"]))
    log("forms:", len(FORMS), "form kayıtlı")
