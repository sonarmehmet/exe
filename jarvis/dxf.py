"""DXF okuyucu ve metraj çözümlemesi (ek paket gerekmez; ASCII DXF).

Okur: LINE, LWPOLYLINE (yay/bulge dahil), POLYLINE+VERTEX, ARC, CIRCLE, SPLINE (yalnız sayar), INSERT (blok), TEXT, MTEXT.
Yalnız model uzayını okur (kağıt uzayı ve blok tanımlarının içi atlanır). İç içe blokları açmaz: bir blok içindeki çizgi ve
bloklar sayılmaz (özet bunu belirtir). İkili (binary) DXF ve DWG okunmaz: DXF olarak kaydetmek gerekir.

Çıkarımlar yalnız çizimde yazılı olanı sayar: katman adı, blok adı, uzunluk. 'Bu boru DN50'dir' gibi anlamı ÇIKARMAZ.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

INSUNITS = {1: ("inç", 0.0254), 2: ("fit", 0.3048), 4: ("mm", 0.001), 5: ("cm", 0.01), 6: ("m", 1.0), 3: ("mil", 1609.344), 7: ("km", 1000.0), 14: ("dm", 0.1)}
UNIT_NAMES = {"mm": 0.001, "cm": 0.01, "m": 1.0, "metre": 1.0, "dm": 0.1, "inç": 0.0254, "inch": 0.0254, "in": 0.0254, "ft": 0.3048, "fit": 0.3048}
MAX_BYTES = 200 * 1024 * 1024


class DxfError(Exception):
    """Kullanıcıya söylenecek cümleyi taşır."""


def decode(raw: bytes) -> str:
    if raw.startswith(b"AutoCAD Binary DXF"):
        raise DxfError("Bu ikili (binary) bir DXF; okuyamıyorum. AutoCAD'de 'Farklı kaydet' ile ASCII DXF (örn. 2010/2013) olarak kaydedip tekrar dene.")
    if raw[:4] == b"AC10" or raw[:2] == b"AC":
        raise DxfError("Bu bir DWG dosyası; doğrudan okuyamıyorum. AutoCAD'de DXF olarak kaydet (SAVEAS → DXF) ya da ücretsiz ODA File Converter ile çevir.")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        m = re.search(rb"\$DWGCODEPAGE\s*\r?\n\s*3\s*\r?\n\s*([A-Za-z0-9_\-]+)", raw[:200000])
        page = m.group(1).decode("ascii", "ignore").upper() if m else ""
        enc = {"ANSI_1252": "cp1252", "ANSI_1254": "cp1254", "ANSI_1250": "cp1250", "ANSI_1251": "cp1251"}.get(page, "cp1254")
        return raw.decode(enc, "replace")


_MT_FONT = re.compile(r"\\[fFcCHhQqTtWwAa][^;]*;")
_MT_STACK = re.compile(r"\\S([^;^/#]*)[\^/#]([^;]*);")
_U_ESC = re.compile(r"\\U\+([0-9A-Fa-f]{4})")


def clean_text(s: str) -> str:
    s = _U_ESC.sub(lambda m: chr(int(m.group(1), 16)), s)
    s = _MT_STACK.sub(lambda m: f"{m.group(1)}/{m.group(2)}", s)
    s = _MT_FONT.sub("", s)
    s = s.replace("\\P", "\n").replace("\\~", " ").replace("\\\\", "\x00")
    s = re.sub(r"\\[LlOoKk]", "", s).replace("\x00", "\\")
    s = s.replace("{", "").replace("}", "")
    s = s.replace("%%c", "Ø").replace("%%C", "Ø").replace("%%d", "°").replace("%%D", "°").replace("%%p", "±").replace("%%P", "±")
    return re.sub(r"[ \t]+", " ", s).strip()


def bulge_length(x1: float, y1: float, x2: float, y2: float, b: float) -> float:
    chord = math.hypot(x2 - x1, y2 - y1)
    if abs(b) < 1e-12 or chord == 0:
        return chord
    theta = 4 * math.atan(abs(b))
    r = chord / (2 * math.sin(theta / 2))
    return abs(r * theta)


def poly_length(verts: list[tuple[float, float, float]], closed: bool) -> float:
    total = 0.0
    n = len(verts)
    for i in range(n - 1):
        total += bulge_length(verts[i][0], verts[i][1], verts[i + 1][0], verts[i + 1][1], verts[i][2])
    if closed and n > 2:
        total += bulge_length(verts[-1][0], verts[-1][1], verts[0][0], verts[0][1], verts[-1][2])
    return total


def _f(v: str) -> float:
    try:
        return float(v)
    except ValueError:
        return 0.0


def read_dxf(path: Path) -> dict[str, Any]:
    """Ham veri: {'units': insunits, 'layers': {...}, 'inserts': [...], 'texts': [...], 'skipped': {...}}"""
    if path.stat().st_size > MAX_BYTES:
        raise DxfError("Dosya çok büyük (200 MB üstü).")
    text = decode(path.read_bytes())
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(lines) < 10 or lines[0].strip() not in ("0", "999") and "SECTION" not in "".join(lines[:6]):
        raise DxfError("Bu dosya geçerli bir DXF'e benzemiyor.")
    layers: dict[str, dict[str, float]] = defaultdict(lambda: {"lines": 0, "length": 0.0, "inserts": 0, "texts": 0, "other": 0})
    inserts: list[tuple[str, str, float, float, int]] = []
    texts: list[tuple[str, str, float, float, float]] = []
    skipped = {"paperspace": 0, "spline": 0}
    units = 0
    section = ""
    n = len(lines) - 1
    i = 0
    ent: str | None = None
    cur: list[tuple[int, str]] = []
    poly: dict[str, Any] | None = None  # eski POLYLINE+VERTEX

    def flush(etype: str, data: list[tuple[int, str]]) -> None:
        nonlocal poly
        layer, paper = "0", False
        for c, v in data:
            if c == 8:
                layer = v.strip()
            elif c == 67 and v.strip() == "1":
                paper = True
        if etype == "VERTEX":
            if poly is not None:
                x = y = b = 0.0
                for c, v in data:
                    if c == 10:
                        x = _f(v)
                    elif c == 20:
                        y = _f(v)
                    elif c == 42:
                        b = _f(v)
                poly["verts"].append((x, y, b))
            return
        if etype == "SEQEND":
            if poly is not None and not poly["paper"]:
                L = layers[poly["layer"]]
                L["lines"] += 1
                L["length"] += poly_length(poly["verts"], poly["closed"])
            poly = None
            return
        if paper:
            skipped["paperspace"] += 1
            return
        L = layers[layer]
        if etype == "LINE":
            v = {c: _f(x) for c, x in data if c in (10, 20, 11, 21)}
            L["lines"] += 1
            L["length"] += math.hypot(v.get(11, 0) - v.get(10, 0), v.get(21, 0) - v.get(20, 0))
        elif etype == "LWPOLYLINE":
            verts: list[list[float]] = []
            closed = False
            for c, x in data:
                if c == 10:
                    verts.append([_f(x), 0.0, 0.0])
                elif c == 20 and verts:
                    verts[-1][1] = _f(x)
                elif c == 42 and verts:
                    verts[-1][2] = _f(x)
                elif c == 70:
                    closed = bool(int(_f(x)) & 1)
            L["lines"] += 1
            L["length"] += poly_length([(a, b, c) for a, b, c in verts], closed)
        elif etype == "POLYLINE":
            flags = 0
            for c, x in data:
                if c == 70:
                    flags = int(_f(x))
            poly = {"layer": layer, "paper": paper, "closed": bool(flags & 1), "verts": []}
            if flags & (16 | 32 | 64):  # 3B ağ / poligon ağı: uzunluk değil
                poly = None
                L["other"] += 1
        elif etype == "ARC":
            v = {c: _f(x) for c, x in data if c in (40, 50, 51)}
            sweep = (v.get(51, 0) - v.get(50, 0)) % 360 or 360
            L["lines"] += 1
            L["length"] += v.get(40, 0) * math.radians(sweep)
        elif etype == "INSERT":
            name, x, y, cols, rows = "", 0.0, 0.0, 1, 1
            for c, v in data:
                if c == 2:
                    name = v.strip()
                elif c == 10:
                    x = _f(v)
                elif c == 20:
                    y = _f(v)
                elif c == 70:
                    cols = max(1, int(_f(v)))
                elif c == 71:
                    rows = max(1, int(_f(v)))
            cnt = cols * rows
            inserts.append((name, layer, x, y, cnt))
            L["inserts"] += cnt
        elif etype in ("TEXT", "MTEXT"):
            body, extra, x, y, h = "", [], 0.0, 0.0, 0.0
            for c, v in data:
                if c == 1:
                    body = v
                elif c == 3:
                    extra.append(v)
                elif c == 10:
                    x = _f(v)
                elif c == 20:
                    y = _f(v)
                elif c == 40:
                    h = _f(v)
            t = clean_text("".join(extra) + body)
            if t:
                texts.append((layer, t, x, y, h))
            L["texts"] += 1
        elif etype == "SPLINE":
            skipped["spline"] += 1
            L["other"] += 1
        else:
            L["other"] += 1

    while i < n:
        code_s = lines[i].strip()
        val = lines[i + 1]
        i += 2
        try:
            code = int(code_s)
        except ValueError:
            continue
        if code == 0:
            if ent is not None and section == "ENTITIES":
                flush(ent, cur)
            v = val.strip()
            if v == "SECTION":
                ent = None
                cur = []
                section = ""
                continue
            if v == "ENDSEC":
                ent = None
                cur = []
                section = ""
                continue
            ent = v if section == "ENTITIES" else None
            cur = []
            continue
        if code == 2 and ent is None and not section:
            section = val.strip().upper()
            continue
        if section == "HEADER" and code == 9 and val.strip() == "$INSUNITS" and i + 1 < n:
            try:
                units = int(lines[i + 1].strip())
            except ValueError:
                pass
            i += 2
            continue
        if ent is not None:
            cur.append((code, val))
    if ent is not None and section == "ENTITIES":
        flush(ent, cur)
    return {"units": units, "layers": dict(layers), "inserts": inserts, "texts": texts, "skipped": skipped}


# ---- ölçek ----------------------------------------------------------------------------------------
def unit_scale(units_code: int, override: str = "") -> tuple[float, str, bool]:
    """(metreye çarpan, birim adı, varsayım mı). Bilinmiyorsa mm varsayılır ve bu söylenir."""
    o = (override or "").strip().lower()
    if o:
        if o in UNIT_NAMES:
            return (UNIT_NAMES[o], o, False)
        raise DxfError(f"'{override}' bilinen bir birim değil (mm, cm, m, inç, ft).")
    if units_code in INSUNITS:
        name, f = INSUNITS[units_code]
        return (f, name, False)
    return (0.001, "mm", True)


# ---- blok sıkışık küme (kolon şeması) sezgisi ---------------------------------------------------
def norm_block(name: str) -> str:
    """'...Vana1', '...Vana 2', '...vanasi 1' gibi varyantları aynı gruba toplamak için."""
    s = name.casefold()
    s = re.sub(r"[\s_\-\.]+", "", s)
    s = re.sub(r"\d+$", "", s)
    return s


def dense_cluster(points: list[tuple[float, float, int]], extent: float) -> tuple[int, int]:
    """(dağınık adet, sıkışık kümedeki adet). Şüpheli bir küme (örn. kolon şeması) yoksa (toplam, 0)."""
    total = sum(c for _, _, c in points)
    if total < 6 or extent <= 0:
        return (total, 0)
    cell = extent / 25.0
    grid: dict[tuple[int, int], int] = defaultdict(int)
    for x, y, c in points:
        grid[(int(x // cell), int(y // cell))] += c
    best, best_key = 0, None
    for (gx, gy) in list(grid):
        s = sum(grid.get((gx + dx, gy + dy), 0) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        if s > best:
            best, best_key = s, (gx, gy)
    if best >= 4 and best >= 0.25 * total and best < total:
        return (total - best, best)
    return (total, 0)


def analyze(path: Path, unit: str = "") -> dict[str, Any]:
    data = read_dxf(path)
    scale, uname, assumed = unit_scale(data["units"], unit)
    layers = {k: dict(v, length_m=v["length"] * scale) for k, v in data["layers"].items()}
    xs = [p[2] for p in data["inserts"]] + [t[2] for t in data["texts"]]
    ys = [p[3] for p in data["inserts"]] + [t[3] for t in data["texts"]]
    extent = max((max(xs) - min(xs)) if xs else 0, (max(ys) - min(ys)) if ys else 0)
    blocks: dict[tuple[str, str], dict[str, Any]] = {}
    for name, layer, x, y, cnt in data["inserts"]:
        b = blocks.setdefault((name, layer), {"block": name, "layer": layer, "count": 0, "pts": []})
        b["count"] += cnt
        b["pts"].append((x, y, cnt))
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for b in blocks.values():
        groups[norm_block(b["block"])].append(b)
    for g in groups.values():  # küme sezgisi, aynı gruptaki varyantları birlikte değerlendirir
        pts = [p for b in g for p in b["pts"]]
        spread, tight = dense_cluster(pts, extent)
        for b in g:
            b["group"] = norm_block(b["block"])
            b["group_spread"], b["group_tight"] = spread, tight
    return {
        "unit": uname, "unit_assumed": assumed, "scale": scale, "layers": layers, "blocks": sorted(blocks.values(), key=lambda b: -b["count"]),
        "texts": data["texts"], "skipped": data["skipped"], "extent": extent,
    }
