"""Kod dokümantasyonu: docstring taslağı, işlev özeti, README iskeleti (S086). Kaynak kodu değiştirmez."""

from __future__ import annotations

import ast
import json
import os
import re
from pathlib import Path

PLUGIN = {
    "name": "kod_dokumantasyon",
    "description": (
        "Python kodu için dokümantasyon üretir; kaynak dosyayı DEĞİŞTİRMEZ, sonucu metin olarak verir. "
        "islem=docstring: kod metni ya da dosya yolundaki her işlev, sınıf ve metot için Google biçiminde docstring taslağı (Args, Returns, Raises) üretir; tür ve varsayılanları imzadan alır, açıklamaları TODO bırakır; docstring'i olanlar atlanır. "
        "islem=ozet: dosyadaki sınıf ve işlevlerin imzalarıyla birlikte kısa listesi (varsa ilk docstring satırı) ve docstring eksik olanların sayısı. "
        "islem=readme: bir proje klasörünü tarayıp README.md iskeleti üretir (başlık, kurulum için requirements/pyproject varsa bağımlılıklar, klasör yapısı, çalıştırma noktaları, modül özetleri); yaz true ile README.md dosyasını yazar ama var olanın üzerine yazmaz (uzerine_yaz true gerekir). "
        "islem=kullanim_ornegi: kodun genel işlevleri için çağrı örneği iskeleti. Açıklamaları sen tamamlarsın; uydurma davranış yazmaz. "
        "Örnekler: 'bu fonksiyona docstring yaz', 'dosyanın özetini çıkar', 'proje klasörüne README taslağı yap'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["docstring", "ozet", "readme", "kullanim_ornegi"], "description": "Yapılacak işlem."},
            "kod": {"type": "string", "description": "Python kod metni."},
            "dosya": {"type": "string", "description": "Python dosya yolu."},
            "klasor": {"type": "string", "description": "readme için proje klasörü."},
            "yaz": {"type": "boolean", "description": "readme için dosyaya yaz."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan README.md üzerine yaz."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _t(v, n=100) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v)).strip()[:n]


def _kaynak(p: dict):
    if p.get("dosya"):
        d = Path(str(p["dosya"])).expanduser()
        if not d.is_file():
            raise _Hata("Dosya bulunamadı; işlem yapılmadı.")
        if d.stat().st_size > 1_000_000:
            raise _Hata("Dosya 1 MB'tan büyük; işlem yapılmadı.")
        return d.read_text(encoding="utf-8", errors="replace"), d.name
    k = str(p.get("kod") or "")
    if not k.strip():
        raise _Hata("Kod (kod) ya da dosya yolu (dosya) gerekli; işlem yapılmadı.")
    if len(k) > 1_000_000:
        raise _Hata("Kod çok uzun; işlem yapılmadı.")
    return k, "kod"


def _agac(kod: str):
    try:
        return ast.parse(kod)
    except SyntaxError as e:
        raise _Hata(f"Kod ayrıştırılamadı (satır {e.lineno}: {_t(e.msg)}); önce sözdizimini düzelt. İşlem yapılmadı.")


def _k(v, n=100) -> str:
    return re.sub(r"[\t\r\n]+", " ", str(v)).strip()[:n]


def _ann(n) -> str:
    return ast.unparse(n) if n is not None else ""


def _imza(f) -> str:
    a = f.args
    parcalar = []
    pos = a.posonlyargs + a.args
    vs = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    for x, v in zip(pos, vs):
        s = x.arg + (f": {_ann(x.annotation)}" if x.annotation else "")
        parcalar.append(s + ((" = " if x.annotation else "=") + ast.unparse(v) if v is not None else ""))
    if a.vararg:
        parcalar.append("*" + a.vararg.arg)
    elif a.kwonlyargs:
        parcalar.append("*")
    for x, v in zip(a.kwonlyargs, a.kw_defaults):
        s = x.arg + (f": {_ann(x.annotation)}" if x.annotation else "")
        parcalar.append(s + ((" = " if x.annotation else "=") + ast.unparse(v) if v is not None else ""))
    if a.kwarg:
        parcalar.append("**" + a.kwarg.arg)
    r = f" -> {_ann(f.returns)}" if f.returns else ""
    return f"{f.name}({', '.join(parcalar)}){r}"


def _ogeler(agac):
    for d in agac.body:
        if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield None, d
        elif isinstance(d, ast.ClassDef):
            yield d, d
            for m in d.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield d, m


def _arglar(f):
    a = f.args
    liste = a.posonlyargs + a.args + a.kwonlyargs
    out = [x for x in liste if x.arg not in ("self", "cls")]
    if a.vararg:
        out.append(a.vararg)
    if a.kwarg:
        out.append(a.kwarg)
    return out, a


def _doc_islev(f) -> str:
    args, a = _arglar(f)
    vars_ = {}
    pos = a.posonlyargs + a.args
    for x, v in zip(reversed(pos), reversed(a.defaults)):
        vars_[x.arg] = ast.unparse(v)
    for x, v in zip(a.kwonlyargs, a.kw_defaults):
        if v is not None:
            vars_[x.arg] = ast.unparse(v)
    sat = ['"""TODO: ' + (f.name.strip("_").replace("_", " ") or f.name) + ' işlevinin ne yaptığını tek cümleyle yaz.', ""]
    if args:
        sat.append("Args:")
        for x in args:
            ad = ("*" if x is a.vararg else "**" if x is a.kwarg else "") + x.arg
            tur = f" ({_ann(x.annotation)})" if x.annotation else ""
            vr = f" Varsayılan: {vars_[x.arg]}." if x.arg in vars_ else ""
            sat.append(f"    {ad}{tur}: TODO açıklama.{vr}")
        sat.append("")
    if any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(f)) or f.returns:
        r = _ann(f.returns)
        sat += ["Returns:", f"    {r + ': ' if r else ''}TODO ne döndürdüğünü yaz.", ""]
    rs = sorted({ast.unparse(n.exc.func if isinstance(n.exc, ast.Call) else n.exc) for n in ast.walk(f) if isinstance(n, ast.Raise) and n.exc is not None})
    if rs:
        sat.append("Raises:")
        sat += [f"    {r}: TODO hangi durumda fırlatıldığını yaz." for r in rs]
        sat.append("")
    while sat and sat[-1] == "":
        sat.pop()
    sat.append('"""')
    return "\n".join(sat)


def _docstring(p: dict) -> str:
    kod, _ad = _kaynak(p)
    agac = _agac(kod)
    cikti, n = [], 0
    for sinif, f in _ogeler(agac):
        if ast.get_docstring(f) is not None:
            continue
        n += 1
        if isinstance(f, ast.ClassDef):
            cikti.append(f"class {f.name}  (satır {f.lineno}):\n" + f'"""TODO: {f.name} sınıfının amacını yaz.\n\nAttributes:\n    TODO: öznitelikleri yaz.\n"""')
        else:
            ad = f"{sinif.name}.{f.name}" if sinif else f.name
            cikti.append(f"{ad}  (satır {f.lineno}):\n" + _doc_islev(f))
    if not n:
        return "Tüm sınıf ve işlevlerde docstring var; eklenecek bir şey yok."
    return f"{n} öğe için docstring taslağı (dosya değiştirilmedi; her taslağı ilgili tanımın ilk satırından hemen sonraya, girintisiyle yapıştır):\n\n" + "\n\n".join(cikti)


def _ozet(p: dict) -> str:
    kod, ad = _kaynak(p)
    agac = _agac(kod)
    sat, eksik, toplam = [], 0, 0
    md = ast.get_docstring(agac)
    for sinif, f in _ogeler(agac):
        if isinstance(f, ast.FunctionDef) and f.name.startswith("_") and f.name != "__init__":
            continue
        if isinstance(f, ast.ClassDef) and f.name.startswith("_"):
            continue
        toplam += 1
        d = ast.get_docstring(f)
        if d is None:
            eksik += 1
        ilk = _t(d.splitlines()[0], 90) if d else "(docstring yok)"
        if isinstance(f, ast.ClassDef):
            sat.append(f"sınıf {f.name}: {ilk}")
        else:
            sat.append(("  " if sinif else "") + ("metot " if sinif else "işlev ") + _k(_imza(f)) + f": {ilk}")
    if not sat:
        return "Genel sınıf ya da işlev bulunamadı."
    bas = f"{ad}: " + (_t(md.splitlines()[0]).rstrip(".") + ". " if md else "") + f"{toplam} genel öğe, {eksik} tanesinde docstring yok."
    return bas + "\n" + "\n".join(sat[:80])


def _readme(p: dict) -> str:
    k = str(p.get("klasor") or "").strip()
    if not k:
        raise _Hata("Proje klasörü (klasor) gerekli; işlem yapılmadı.")
    kok = Path(k).expanduser()
    if not kok.is_dir():
        raise _Hata("Klasör bulunamadı; işlem yapılmadı.")
    atla = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode", "dist", "build", ".pytest_cache"}
    dosyalar = []
    for d, alt, fs in os.walk(kok):
        alt[:] = sorted(a for a in alt if a not in atla and not a.startswith("."))
        goreli = Path(d).relative_to(kok)
        if len(goreli.parts) > 2:
            alt[:] = []
            continue
        for f in sorted(fs):
            dosyalar.append(goreli / f)
        if len(dosyalar) > 400:
            break
    pys = [f for f in dosyalar if f.suffix == ".py" and len(f.parts) <= 2][:25]
    bag = ""
    for ad in ("requirements.txt",):
        f = kok / ad
        if f.is_file():
            satir = [s.strip() for s in f.read_text(encoding="utf-8", errors="replace").splitlines() if s.strip() and not s.startswith("#")][:15]
            bag = "```\npip install -r requirements.txt\n```\nBağımlılıklar: " + ", ".join(satir) + "\n"
    if (kok / "package.json").is_file():
        bag += "```\nnpm install\n```\n"
    md = [f"# {kok.resolve().name}", "", "TODO: Projenin amacını bir iki cümleyle yaz.", "", "## Kurulum", ""]
    md.append(bag or "TODO: Kurulum adımlarını yaz.\n")
    md += ["## Kullanım", ""]
    girisler = [f for f in pys if f.name in ("main.py", "app.py", "__main__.py", "run.py", "cli.py")]
    md.append(("```\npython " + str(girisler[0]).replace("\\", "/") + "\n```\n") if girisler else "TODO: Çalıştırma komutunu ve örnekleri yaz.\n")
    md += ["## Klasör yapısı", "", "```"]
    md += [str(f).replace("\\", "/") for f in dosyalar[:40]]
    md += ["```", ""]
    modul = []
    for f in pys:
        try:
            ag = ast.parse((kok / f).read_text(encoding="utf-8", errors="replace"))
        except (SyntaxError, OSError):
            continue
        d = ast.get_docstring(ag)
        if d:
            modul.append(f"- `{str(f).replace(chr(92), '/')}`: {_t(d.splitlines()[0], 100)}")
    if modul:
        md += ["## Modüller", ""] + modul + [""]
    md += ["## Lisans", "", "TODO"]
    metin = "\n".join(md) + "\n"
    if _bool(p.get("yaz")):
        hedef = kok / "README.md"
        if hedef.exists() and not _bool(p.get("uzerine_yaz")):
            raise _Hata("README.md zaten var; üzerine yazmak için uzerine_yaz true ver; işlem yapılmadı.")
        hedef.write_text(metin, encoding="utf-8", newline="\n")
        return f"README.md yazıldı ({len(metin.splitlines())} satır); TODO satırlarını sen doldur."
    return "README.md iskeleti (dosya yazılmadı):\n" + metin


def _ornek(p: dict) -> str:
    kod, ad = _kaynak(p)
    agac = _agac(kod)
    mod = Path(ad).stem if ad != "kod" else "modul"
    sat = [f"from {mod} import *  # gerekirse yalnız gerekenleri içe aktar", ""]
    n = 0
    for sinif, f in _ogeler(agac):
        if isinstance(f, ast.ClassDef) or f.name.startswith("_"):
            continue
        args, a = _arglar(f)
        pos = a.posonlyargs + a.args
        zorunlu = [x.arg for x in pos if x.arg not in ("self", "cls")][: len([x for x in pos if x.arg not in ("self", "cls")]) - len(a.defaults)]
        cagri = ", ".join(f"{x}=..." for x in zorunlu)
        sat.append(f"# {(sinif.name + '.') if sinif else ''}{f.name}")
        sat.append(("nesne = " + sinif.name + "(...)  # TODO yapıcı argümanları\nsonuc = nesne." if sinif else "sonuc = ") + f"{f.name}({cagri})")
        sat.append("")
        n += 1
    if not n:
        return "Genel işlev bulunamadı."
    return "Kullanım örneği iskeleti (... yerine gerçek değerleri yaz):\n" + "\n".join(sat).rstrip()


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"docstring": _docstring, "ozet": _ozet, "readme": _readme, "kullanim_ornegi": _ornek}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: docstring, ozet, readme, kullanim_ornegi."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
