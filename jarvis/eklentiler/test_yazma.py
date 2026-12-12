"""Test yazma yardımcısı: pytest taslağı, sınır durum listesi, örnek veri üretimi (S085). Kod çalıştırmaz."""

from __future__ import annotations

import ast
import json
import random
import re
from pathlib import Path

PLUGIN = {
    "name": "test_yazma",
    "description": (
        "Test yazmaya yardım eder; kodu ÇALIŞTIRMAZ. islem=taslak: Python kodundan (kod metni ya da dosya yolu) pytest test taslağı üretir: her genel işlev ve sınıf metodu için bir test işlevi, "
        "tür ipuçlarına göre sınır değerli pytest.mark.parametrize örnekleri, işlev raise içeriyorsa pytest.raises iskeleti. Beklenen değerler boş (TODO) bırakılır, çünkü doğru sonucu yalnız sen bilirsin. "
        "islem=sinir_durumlar: bir girdi türü için (int, float, str, list, dict, tarih, eposta, dosya_yolu, para, yuzde) denenmesi gereken sınır ve hatalı değerler listesi; kisit (en küçük, en büyük) verilebilir. "
        "islem=ornek_veri: sema ({alan: tür}) ve adet ile deterministik (tohum ile tekrarlanabilir) sahte test verisi üretir; türler: ad, soyad, eposta, telefon, tam_sayi, ondalik, metin, tarih, bool, sehir, secim:a|b|c; csv ya da json biçiminde. "
        "Gerçek kişi verisi değildir. Örnekler: 'bu fonksiyon için pytest yaz', 'int için sınır değerler', 'ad, eposta, yaş alanlı 20 satır test verisi'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["taslak", "sinir_durumlar", "ornek_veri"], "description": "Yapılacak işlem."},
            "kod": {"type": "string", "description": "Python kod metni."},
            "dosya": {"type": "string", "description": "Python dosya yolu (kod yerine)."},
            "modul": {"type": "string", "description": "Test dosyasında içe aktarılacak modül adı."},
            "tur": {"type": "string", "description": "sinir_durumlar için girdi türü."},
            "en_kucuk": {"type": "number", "description": "Sayı kısıtı alt sınırı."},
            "en_buyuk": {"type": "number", "description": "Sayı kısıtı üst sınırı."},
            "sema": {"type": "object", "description": "ornek_veri için {alan: tür} eşlemesi."},
            "adet": {"type": "number", "description": "Üretilecek satır sayısı (1-1000)."},
            "tohum": {"type": "number", "description": "Tekrarlanabilirlik için tohum (varsayılan 1)."},
            "bicim": {"type": "string", "description": "csv (varsayılan) ya da json."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_SINIR = {
    "int": ["0", "1", "-1", "çok büyük sayı (2**63)", "çok küçük sayı (-2**63)", "bool değeri True (int sayılır)", "ondalıklı sayı (3.5) ya da metin ('abc') ile tür hatası", "None"],
    "float": ["0.0", "-0.0", "çok küçük (1e-12)", "çok büyük (1e308)", "inf, -inf", "nan", "yuvarlama sınırı (0.1+0.2)", "None"],
    "str": ["boş metin ''", "yalnız boşluk '   '", "tek karakter", "çok uzun metin (10000+ karakter)", "Türkçe karakterler (İıĞğŞşÇçÖöÜü)", "emoji ve birleşik karakterler", "satır sonu ve sekme içeren metin", "tırnak, ters bölü, % ve { } içeren metin", "sayı gibi metin '007'", "None"],
    "list": ["boş liste []", "tek öğeli", "çok büyük liste", "tekrar eden öğeler", "iç içe liste", "farklı türlerde öğeler", "None öğesi içeren liste", "aynı listenin kendisini değiştirme (yan etki)", "None"],
    "dict": ["boş sözlük {}", "eksik zorunlu anahtar", "fazladan bilinmeyen anahtar", "değeri None olan anahtar", "iç içe sözlük", "anahtar türü metin değil", "None"],
    "tarih": ["29 Şubat (artık yıl ve artık olmayan yıl)", "31 Aralık / 1 Ocak geçişi", "ayın son günü", "yaz/kış saati geçişi", "çok eski (1900) ve çok ileri (9999) tarih", "geçersiz tarih (31 Nisan, 13. ay)", "saat dilimi olan ve olmayan değer", "metin biçimi gg.aa.yyyy / yyyy-aa-gg karışıklığı", "None"],
    "eposta": ["geçerli tipik adres", "@ işareti yok", "birden çok @", "alan adı noktasız", "boşluk içeren", "çok uzun (254+ karakter)", "Türkçe karakterli kullanıcı adı", "büyük/küçük harf farkı", "boş metin"],
    "dosya_yolu": ["var olan dosya", "olmayan dosya", "klasör (dosya yerine)", "boş yol", "Türkçe karakter ve boşluklu yol", "çok uzun yol (260+ karakter)", "izin verilmeyen dosya", "göreli yol ve .. içeren yol", "salt okunur dosya"],
    "para": ["0", "negatif tutar", "kuruş içeren (0.01)", "yuvarlama (0.005)", "çok büyük tutar", "binlik ayırıcılı metin ('1.234,56')", "float yerine Decimal kullanımı", "farklı para birimleri", "None"],
    "yuzde": ["0", "100", "100'den büyük", "negatif", "0 ile 1 arası oran ile 0-100 yüzde karışıklığı", "ondalıklı (33.333)", "None"],
}
_TAKMA = {"integer": "int", "sayi": "int", "tam_sayi": "int", "number": "float", "ondalik": "float", "string": "str", "metin": "str", "text": "str", "array": "list", "liste": "list", "dict": "dict", "sozluk": "dict", "date": "tarih", "datetime": "tarih", "email": "eposta", "path": "dosya_yolu", "yol": "dosya_yolu", "money": "para", "tutar": "para", "percent": "yuzde", "oran": "yuzde"}

_ORNEK_TUR = {
    "int": ["0, 1, -1", "2**31-1"],
    "float": ["0.0, 1.5, -2.5"],
    "str": ["'', 'a', 'Ahmet Çelik'"],
    "bool": ["True, False"],
    "list": ["[], [1, 2, 3]"],
    "dict": ["{}, {'a': 1}"],
}


def _t(v, n=80) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v))[:n]


def _kaynak(p: dict) -> str:
    if p.get("dosya"):
        d = Path(str(p["dosya"])).expanduser()
        if not d.is_file():
            raise _Hata("Dosya bulunamadı; işlem yapılmadı.")
        if d.stat().st_size > 1_000_000:
            raise _Hata("Dosya 1 MB'tan büyük; işlem yapılmadı.")
        return d.read_text(encoding="utf-8", errors="replace")
    k = str(p.get("kod") or "")
    if not k.strip():
        raise _Hata("Kod (kod) ya da dosya yolu (dosya) gerekli; işlem yapılmadı.")
    if len(k) > 1_000_000:
        raise _Hata("Kod çok uzun; işlem yapılmadı.")
    return k


def _ipucu_tur(a: ast.arg, varsayilan) -> str:
    if a.annotation is not None:
        s = ast.unparse(a.annotation).lower()
        for k in ("bool", "int", "float", "str", "list", "dict", "tuple", "set"):
            if k in s:
                return k
    if varsayilan is not None and isinstance(varsayilan, ast.Constant):
        v = varsayilan.value
        if isinstance(v, bool):
            return "bool"
        for t, k in ((int, "int"), (float, "float"), (str, "str")):
            if isinstance(v, t):
                return k
    ad = a.arg.lower()
    for anahtar, k in (("count|adet|sayi|num|n$|index|idx|yas|age", "int"), ("fiyat|price|tutar|amount|oran|rate|miktar", "float"), ("name|ad$|isim|text|metin|mesaj|msg|path|yol", "str"), ("items|liste|list|values", "list")):
        if re.search(anahtar, ad):
            return k
    return "?"


def _degerler(tur: str) -> list:
    return {
        "int": ["0", "1", "-1", "2**31"],
        "float": ["0.0", "1.5", "-2.5", "1e-9"],
        "str": ['""', '"a"', '"Çağlar Işık"', '"x" * 1000'],
        "bool": ["True", "False"],
        "list": ["[]", "[1]", "[1, 2, 3]"],
        "dict": ["{}", '{"a": 1}'],
        "tuple": ["()", "(1, 2)"],
        "set": ["set()", "{1, 2}"],
    }.get(tur, ["None"])


def _islevler(agac):
    for d in agac.body:
        if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef)) and not d.name.startswith("_"):
            yield None, d
        elif isinstance(d, ast.ClassDef) and not d.name.startswith("_"):
            for m in d.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and (not m.name.startswith("_") or m.name == "__init__"):
                    yield d, m


def _taslak(p: dict) -> str:
    kod = _kaynak(p)
    try:
        agac = ast.parse(kod)
    except SyntaxError as e:
        raise _Hata(f"Kod ayrıştırılamadı (satır {e.lineno}: {_t(e.msg)}); önce sözdizimini düzelt. İşlem yapılmadı.")
    mod = re.sub(r"[^\w.]", "", str(p.get("modul") or "")) or (Path(str(p["dosya"])).stem if p.get("dosya") else "modul")
    cikti = [f"import pytest", f"from {mod} import *  # gerekirse yalnız gereken adları içe aktar", ""]
    n = 0
    fixtureli = set()
    for sinif, f in _islevler(agac):
        if sinif is not None and f.name == "__init__":
            continue
        a = f.args
        tum = a.posonlyargs + a.args + a.kwonlyargs
        if sinif is not None and tum and tum[0].arg in ("self", "cls"):
            tum = tum[1:]
        pos = a.posonlyargs + a.args
        vars_ = {}
        for x, v in zip(reversed(pos), reversed(a.defaults)):
            vars_[x.arg] = v
        for x, v in zip(a.kwonlyargs, a.kw_defaults):
            if v is not None:
                vars_[x.arg] = v
        turler = [(x.arg, _ipucu_tur(x, vars_.get(x.arg))) for x in tum]
        raises = sorted({ast.unparse(r.exc.func if isinstance(r.exc, ast.Call) else r.exc) for r in ast.walk(f) if isinstance(r, ast.Raise) and r.exc is not None})
        ad = f"{sinif.name}_{f.name}" if sinif else f.name
        cagri = (f"obj.{f.name}" if sinif else f.name)
        if sinif is not None and sinif.name not in fixtureli:
            fixtureli.add(sinif.name)
            init = next((m for m in sinif.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
            gerek = []
            if init:
                ia = init.args.args[1:]
                kalan = len(ia) - len(init.args.defaults)
                gerek = ia[:max(kalan, 0)]
            cikti.append("@pytest.fixture\ndef obj():\n    return " + sinif.name + "(" + ", ".join("None" for _ in gerek) + ")  # TODO: gerçek yapıcı argümanları\n")
        if turler:
            basl = ", ".join(t[0] for t in turler)
            sat = []
            for i in range(3):
                deg = []
                for _ad, tur in turler:
                    d = _degerler(tur)
                    deg.append(d[i % len(d)])
                sat.append("        (" + ", ".join(deg) + ", None),  # TODO: beklenen")
            cikti.append(f'@pytest.mark.parametrize("{basl}, beklenen", [\n' + "\n".join(sat) + "\n])")
            cikti.append(f"def test_{ad}({basl}, beklenen{', obj' if sinif else ''}):\n    sonuc = {cagri}({', '.join(t[0] for t in turler)})\n    assert sonuc == beklenen  # TODO: gerçek beklenen değeri yaz")
        else:
            cikti.append(f"def test_{ad}({'obj' if sinif else ''}):\n    sonuc = {cagri}()\n    assert sonuc is not None  # TODO: gerçek beklenen değeri yaz")
        for r in raises[:3]:
            rad = re.sub(r"\W", "_", r).lower()
            parm = "obj" if sinif else ""
            nones = ", ".join("None" for _ in turler)
            cikti.append(f"def test_{ad}_{rad}_firlatir({parm}):\n    with pytest.raises({r}):\n        {cagri}({nones})  # TODO: hatayı tetikleyen girdi")
        n += 1
        cikti.append("")
    if n == 0:
        return "Testlenecek genel işlev ya da sınıf metodu bulunamadı."
    return f"{n} işlev/metot için pytest taslağı (kod çalıştırılmadı; TODO işaretli beklenen değerleri sen doldur, tür tahminleri ad ve ipuçlarından yapıldı):\n" + "\n".join(cikti).rstrip() + "\n"


def _sinir(p: dict) -> str:
    t = str(p.get("tur") or "").strip().lower()
    t = _TAKMA.get(t, t)
    if t not in _SINIR:
        raise _Hata("tur şunlardan biri olmalı: " + ", ".join(_SINIR) + ". İşlem yapılmadı.")
    l = list(_SINIR[t])
    lo, hi = p.get("en_kucuk"), p.get("en_buyuk")
    ek = []
    if t in ("int", "float", "para", "yuzde") and (lo not in (None, "") or hi not in (None, "")):
        def g(x):
            return f"{float(x):g}".replace(".", ",") if float(x) != int(float(x)) else str(int(float(x)))
        try:
            if lo not in (None, ""):
                ek += [f"alt sınır {g(lo)}", f"alt sınırın hemen altı ({g(float(lo) - 1 if t == 'int' else float(lo) - 0.01)})", f"alt sınırın hemen üstü ({g(float(lo) + 1 if t == 'int' else float(lo) + 0.01)})"]
            if hi not in (None, ""):
                ek += [f"üst sınır {g(hi)}", f"üst sınırın hemen altı ({g(float(hi) - 1 if t == 'int' else float(hi) - 0.01)})", f"üst sınırın hemen üstü ({g(float(hi) + 1 if t == 'int' else float(hi) + 0.01)})"]
        except ValueError:
            raise _Hata("Sınırlar sayı olmalı; işlem yapılmadı.")
    tum = ek + l
    return f"{t} için {len(tum)} sınır/hata durumu:\n" + "\n".join(f"{i}) {x}" for i, x in enumerate(tum, 1)) + "\nHer biri için beklenen sonucu (kabul, hata ya da dönüştürme) önceden belirleyip test et."


_AD = ["Ahmet", "Ayşe", "Mehmet", "Fatma", "Mustafa", "Zeynep", "Ali", "Elif", "Hasan", "Emine", "Burak", "Selin", "Can", "Deniz", "Ece", "Kerem"]
_SOYAD = ["Yılmaz", "Kaya", "Demir", "Çelik", "Şahin", "Yıldız", "Öztürk", "Aydın", "Arslan", "Doğan", "Kılıç", "Aslan"]
_SEHIR = ["İstanbul", "Ankara", "İzmir", "Bursa", "Antalya", "Adana", "Konya", "Trabzon", "Eskişehir", "Gaziantep"]
_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _ornek(p: dict) -> str:
    sema = p.get("sema")
    if not isinstance(sema, dict) or not sema or len(sema) > 30:
        raise _Hata("sema, {alan: tür} biçiminde 1-30 alanlı bir nesne olmalı; işlem yapılmadı.")
    try:
        n = int(float(str(p.get("adet") or 10).replace(",", ".")))
        tohum = int(float(str(p.get("tohum") or 1).replace(",", ".")))
    except ValueError:
        raise _Hata("adet ve tohum sayı olmalı; işlem yapılmadı.")
    if not 1 <= n <= 1000:
        raise _Hata("Adet 1 ile 1000 arasında olmalı; işlem yapılmadı.")
    bicim = str(p.get("bicim") or "csv").lower()
    if bicim not in ("csv", "json"):
        raise _Hata("bicim csv ya da json olmalı; işlem yapılmadı.")
    r = random.Random(tohum)
    alanlar = []
    for k, v in sema.items():
        if not re.fullmatch(r"\w{1,40}", str(k), re.U):
            raise _Hata("Alan adları harf, rakam ve alt çizgiden oluşmalı; işlem yapılmadı.")
        v = str(v).strip().lower()
        if not (v in ("ad", "soyad", "eposta", "telefon", "tam_sayi", "ondalik", "metin", "tarih", "bool", "sehir") or v.startswith("secim:")):
            raise _Hata(f"'{k}' için tür geçersiz: ad, soyad, eposta, telefon, tam_sayi, ondalik, metin, tarih, bool, sehir, secim:a|b|c olmalı; işlem yapılmadı.")
        alanlar.append((str(k), v))
    satirlar = []
    for i in range(n):
        ad, soyad = r.choice(_AD), r.choice(_SOYAD)
        s = {}
        for k, v in alanlar:
            if v == "ad":
                s[k] = ad
            elif v == "soyad":
                s[k] = soyad
            elif v == "eposta":
                s[k] = f"{ad}.{soyad}{i}".translate(_ASCII).lower() + "@example.com"
            elif v == "telefon":
                s[k] = f"05{r.randint(30, 59)} {r.randint(100, 999)} {r.randint(10, 99)} {r.randint(10, 99)}"
            elif v == "tam_sayi":
                s[k] = r.randint(0, 100)
            elif v == "ondalik":
                s[k] = round(r.uniform(0, 1000), 2)
            elif v == "metin":
                s[k] = " ".join(r.choice(["test", "örnek", "veri", "kayıt", "deneme", "alan"]) for _ in range(r.randint(2, 4)))
            elif v == "tarih":
                s[k] = f"{r.randint(2020, 2026)}-{r.randint(1, 12):02d}-{r.randint(1, 28):02d}"
            elif v == "bool":
                s[k] = r.random() < 0.5
            elif v == "sehir":
                s[k] = r.choice(_SEHIR)
            else:
                sec = [x for x in v[6:].split("|") if x]
                if not sec:
                    raise _Hata("secim için seçenekler a|b|c biçiminde verilmeli; işlem yapılmadı.")
                s[k] = r.choice(sec)
        satirlar.append(s)
    if bicim == "json":
        govde = json.dumps(satirlar, ensure_ascii=False, indent=1)
    else:
        def h(x):
            x = str(x).replace('"', '""')
            return f'"{x}"' if re.search(r'[;"\n]', x) else x
        govde = ";".join(k for k, _v in alanlar) + "\n" + "\n".join(";".join(h(s[k]) for k, _v in alanlar) for s in satirlar)
    if len(govde) > 8000:
        govde = govde[:8000] + "\n... (kısaltıldı; daha az adet iste)"
    return f"{n} satır sahte test verisi (tohum {tohum}, aynı tohumla aynı veri çıkar; gerçek kişi değildir):\n{govde}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"taslak": _taslak, "sinir_durumlar": _sinir, "ornek_veri": _ornek}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: taslak, sinir_durumlar, ornek_veri."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
