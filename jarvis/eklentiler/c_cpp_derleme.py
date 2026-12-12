"""C/C++ derleme yardımcısı: derleme denemesi, derleyici hatası okuma, Makefile ve CMake taslağı (S089). Derlenen programı ÇALIŞTIRMAZ."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

PLUGIN = {
    "name": "c_cpp_derleme",
    "description": (
        "C ve C++ için derleme yardımcısı. Derlenen programı ASLA çalıştırmaz. islem=derle: kaynaklar (.c, .cpp, .cc, .cxx dosya yolları listesi) bilgisayardaki derleyiciyle (gcc/g++, clang ya da Windows'ta MinGW) derlenir; "
        "varsayılan olarak yalnız denetim yapılır (hata ve uyarı listesi, çıktı dosyası üretilmez); olustur true verilirse cikti yoluna program yazılır (var olan üzerine yazılmaz, uzerine_yaz gerekir). "
        "standart (c11, c17, c++17, c++20 vb.), uyari (true: -Wall -Wextra), optimizasyon (0, 1, 2, 3, s), tanimlar (liste), include_yollari, kutuphaneler (liste) ayarlanır. "
        "islem=hata_oku: derleyici çıktısını (metin) okuyup hata ve uyarıları dosya:satır ile ayıklar, sık hataların nedenini ve çözümünü Türkçe açıklar. "
        "islem=makefile: kaynaklardan Makefile taslağı üretir; islem=cmake: CMakeLists.txt taslağı üretir (proje, hedef, standart, kaynaklar, kutuphaneler ile). "
        "islem=derleyici_bilgi: kurulu derleyicileri ve sürümlerini gösterir. Derleyici yoksa bunu söyler (Windows için MinGW-w64 ya da MSYS2 önerilir). "
        "Örnekler: 'main.c dosyasını derle, hata var mı', 'bu derleyici hatası ne demek', 'Makefile taslağı yap', 'CMake dosyası oluştur'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["derle", "hata_oku", "makefile", "cmake", "derleyici_bilgi"], "description": "Yapılacak işlem."},
            "kaynaklar": {"type": "array", "description": "Kaynak dosya yolları.", "items": {"type": "string"}},
            "standart": {"type": "string", "description": "c11, c17, c++17, c++20 ...", },
            "uyari": {"type": "boolean", "description": "-Wall -Wextra aç."},
            "optimizasyon": {"type": "string", "description": "0, 1, 2, 3 ya da s."},
            "tanimlar": {"type": "array", "description": "-D tanımları (AD ya da AD=DEĞER).", "items": {"type": "string"}},
            "include_yollari": {"type": "array", "description": "-I klasörleri.", "items": {"type": "string"}},
            "kutuphaneler": {"type": "array", "description": "-l kütüphane adları (m, pthread ...).", "items": {"type": "string"}},
            "olustur": {"type": "boolean", "description": "Program dosyası üret (aksi halde yalnız denetim)."},
            "cikti": {"type": "string", "description": "Program dosyası yolu."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan çıktının üzerine yaz."},
            "metin": {"type": "string", "description": "hata_oku için derleyici çıktısı."},
            "proje": {"type": "string", "description": "makefile/cmake için proje ve hedef adı."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_STD = re.compile(r"^(c|gnu|c\+\+|gnu\+\+)(\d\d|\dx|\d[a-z])$")


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _liste(p, ad, rx=None, kisa=100):
    v = p.get(ad)
    if v in (None, ""):
        return []
    if isinstance(v, str):
        v = [x.strip() for x in v.split(",") if x.strip()]
    if not isinstance(v, list) or len(v) > 200:
        raise _Hata(f"{ad} bir liste olmalı; işlem yapılmadı.")
    o = []
    for x in v:
        x = str(x).strip()
        if not x or x.startswith("-") and ad != "tanimlar" or len(x) > kisa or re.search(r"[\r\n\"]", x) or (rx and not re.fullmatch(rx, x)):
            raise _Hata(f"{ad} içinde geçersiz değer: {x[:40]}; işlem yapılmadı.")
        o.append(x)
    return o


def _derleyici(dil: str):
    adaylar = ["gcc", "clang", "cc"] if dil == "c" else ["g++", "clang++", "c++"]
    for a in adaylar:
        y = shutil.which(a)
        if y:
            return y
    return None


def _surum(yol: str) -> str:
    try:
        r = subprocess.run([yol, "--version"], capture_output=True, timeout=10)
        return r.stdout.decode("utf-8", errors="replace").splitlines()[0][:80]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return "sürüm okunamadı"


def _bilgi(p: dict) -> str:
    sat = []
    for ad in ("gcc", "g++", "clang", "clang++", "cl", "make", "mingw32-make", "cmake"):
        y = shutil.which(ad)
        if y:
            sat.append(f"{ad}: {_surum(y) if ad != 'cl' else 'bulundu'}")
    if not sat:
        return "Kurulu C/C++ derleyicisi bulunamadı. Windows için MSYS2 ya da MinGW-w64 (winget install MSYS2.MSYS2) ya da Visual Studio Build Tools kur."
    return "Kurulu araçlar:\n" + "\n".join(sat)


_ACIKLAMA = [
    (r"expected ['‘]?;['’]?|expected ';'", "Noktalı virgül eksik; bildirilen satırın bir önceki satırına bak."),
    (r"undeclared|was not declared|undeclared identifier|not declared in this scope", "Tanımlanmamış ad: yazım hatası ya da ilgili #include / değişken tanımı eksik."),
    (r"implicit declaration of function", "İşlev bildirilmeden çağrıldı: ilgili başlık dosyasını #include et (ör. printf için stdio.h, strlen için string.h)."),
    (r"undefined reference to|unresolved external", "Bağlayıcı sembolü bulamadı: işlevin tanımının olduğu .c/.cpp dosyasını derlemeye ekle ya da kütüphaneyi -l ile bağla (ör. -lm)."),
    (r"No such file or directory|cannot open source file|fatal error: .*: No such", "Başlık dosyası bulunamadı: yazım, -I include yolu ya da kütüphane kurulumu."),
    (r"multiple definition of", "Aynı sembol birden çok dosyada tanımlı: tanımı başlık dosyasında değil .c dosyasında yap; başlıkta yalnız bildirim (extern) olsun."),
    (r"incompatible pointer type|incompatible types|cannot convert", "Tür uyuşmazlığı: gösterici ve değer türlerini, const durumunu ve gerekirse dönüşümü kontrol et."),
    (r"format ['‘]%\w+['’] expects|format .* expects", "printf/scanf biçim belirteci ile argüman türü uyuşmuyor (%d int, %ld long, %f double, %s metin)."),
    (r"control reaches end of non-void function|no return statement", "Değer döndürmesi gereken işlev her yolda return etmiyor."),
    (r"unused variable|unused parameter", "Kullanılmayan değişken/parametre: gerekmiyorsa sil ya da (void)ad; ile işaretle."),
    (r"redefinition of|redeclaration of", "Aynı ad iki kez tanımlandı; başlık dosyalarında #pragma once ya da include koruması (#ifndef) kullan."),
    (r"expected declaration or statement at end of input|expected ['‘]\}['’]|expected '}' at end", "Süslü parantez kapanmamış; { ve } sayısını denetle."),
    (r"stray ['‘]\\\d+['’]|stray '\\", "Koda yanlış karakter girmiş (genelde kopyalanmış akıllı tırnak ya da görünmez karakter); silip yeniden yaz."),
    (r"use of undeclared|has no member named|no member named", "Yapı/sınıfta böyle bir üye yok: alan adını ve yapının tanımını kontrol et."),
    (r"segmentation|stack smashing", "Çalışma zamanı sorunu (derleme değil): geçersiz bellek erişimi; -g -fsanitize=address ile derleyip çalıştır."),
]


def _ayikla(metin: str):
    bul = []
    for s in metin.replace("\r", "").splitlines():
        m = re.match(r"^(.*?):(\d+)(?::(\d+))?:\s*(fatal error|error|warning|note):\s*(.*)$", s)
        if m:
            bul.append((m.group(4), m.group(1), m.group(2), m.group(5)))
            continue
        m = re.match(r"^(.*?)\((\d+)(?:,\d+)?\):\s*(fatal error|error|warning)\s*\w*:\s*(.*)$", s)  # MSVC
        if m:
            bul.append((m.group(3), m.group(1), m.group(2), m.group(4)))
            continue
        m = re.match(r"^(.*?):\s*(undefined reference to .*|multiple definition of .*)$", s)
        if m:
            bul.append(("error", m.group(1).split(":")[0], "-", m.group(2)))
    return bul


def _t(v, n=160) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v)).strip()[:n]


def _ozet(metin: str) -> str:
    b = _ayikla(metin)
    if not b:
        return "Hata ya da uyarı satırı bulunamadı." if not re.search(r"error|hata", metin, re.I) else "Hata var ama dosya:satır biçiminde ayrıştırılamadı; ilk satırlar: " + _t(metin, 200)
    hata = [x for x in b if x[0] in ("error", "fatal error")]
    uyari = [x for x in b if x[0] == "warning"]
    sat = []
    gor = set()
    for tur, f, l, m in (hata + uyari)[:15]:
        yer = "bağlayıcı" if l == "-" else f"{os.path.basename(f)}:{l}"
        sat.append(f"{'HATA' if tur != 'warning' else 'uyarı'} {yer}: {_t(m)}")
    aciklama = []
    for rx, a in _ACIKLAMA:
        if re.search(rx, metin, re.I) and a not in gor:
            gor.add(a)
            aciklama.append(a)
    s = f"{len(hata)} hata, {len(uyari)} uyarı:\n" + "\n".join(sat)
    if aciklama:
        s += "\nOlası nedenler:\n" + "\n".join(f"{i}) {a}" for i, a in enumerate(aciklama[:5], 1))
    if hata:
        s += "\nİpucu: ilk hatayı düzelt ve yeniden derle; sonraki hatalar çoğunlukla onun yan etkisidir."
    return s


def _hata_oku(p: dict) -> str:
    m = str(p.get("metin") or "")
    if not m.strip():
        raise _Hata("Derleyici çıktısı (metin) gerekli; işlem yapılmadı.")
    return _ozet(m[:200000])


def _kaynaklar(p: dict) -> list:
    k = p.get("kaynaklar")
    if isinstance(k, str):
        k = [x.strip() for x in k.split(",") if x.strip()]
    if not isinstance(k, list) or not k or len(k) > 100:
        raise _Hata("kaynaklar (en çok 100 dosya yolu listesi) gerekli; işlem yapılmadı.")
    out = []
    for x in k:
        d = Path(str(x)).expanduser()
        if d.suffix.lower() not in (".c", ".cpp", ".cc", ".cxx"):
            raise _Hata(f"Kaynak uzantısı .c, .cpp, .cc ya da .cxx olmalı: {d.name[:40]}; işlem yapılmadı.")
        if not d.is_file():
            raise _Hata(f"Kaynak bulunamadı: {d.name[:40]}; işlem yapılmadı.")
        out.append(d)
    return out


def _bayrak(p: dict, cpp: bool) -> list:
    b = []
    st = str(p.get("standart") or "").strip().lower()
    if st:
        if not _STD.fullmatch(st) or (cpp and not st.endswith(("++11", "++14", "++17", "++20", "++23", "++98", "++03", "++0x", "++1y", "++1z", "++2a", "++2b")) and "++" not in st) or (not cpp and "++" in st):
            raise _Hata("standart dil türüne uygun olmalı (C için c11, c17; C++ için c++17, c++20); işlem yapılmadı.")
        b.append(f"-std={st}")
    if _bool(p.get("uyari")):
        b += ["-Wall", "-Wextra"]
    o = str(p.get("optimizasyon") or "").strip().lower()
    if o:
        if o not in ("0", "1", "2", "3", "s"):
            raise _Hata("optimizasyon 0, 1, 2, 3 ya da s olmalı; işlem yapılmadı.")
        b.append("-O" + o)
    for t in _liste(p, "tanimlar", r"[A-Za-z_]\w*(=[\w.\"'-]*)?"):
        b.append("-D" + t)
    for i in _liste(p, "include_yollari"):
        b.append("-I" + i)
    return b


def _derle(p: dict) -> str:
    kay = _kaynaklar(p)
    cpp = any(k.suffix.lower() != ".c" for k in kay)
    if cpp and any(k.suffix.lower() == ".c" for k in kay):
        cpp = True
    cc = _derleyici("cpp" if cpp else "c")
    if not cc:
        raise _Hata("C/C++ derleyicisi bulunamadı (gcc/g++, clang); derleyici_bilgi ile bak. Windows için MSYS2 ya da MinGW-w64 kur. Derlenemedi.")
    bay = _bayrak(p, cpp)
    lib = ["-l" + x for x in _liste(p, "kutuphaneler", r"[A-Za-z0-9_+.-]+")]
    uret = _bool(p.get("olustur"))
    gecici = None
    try:
        if uret:
            c = str(p.get("cikti") or "").strip()
            if not c:
                raise _Hata("olustur için cikti yolu gerekli; işlem yapılmadı.")
            cp = Path(c).expanduser()
            if cp.exists() and not _bool(p.get("uzerine_yaz")):
                raise _Hata("Çıktı dosyası zaten var; üzerine yazmak için uzerine_yaz true ver; işlem yapılmadı.")
            if not cp.parent.is_dir():
                raise _Hata("Çıktı klasörü yok; işlem yapılmadı.")
            cmd = [cc] + bay + [str(k) for k in kay] + ["-o", str(cp)] + lib
        else:
            gecici = tempfile.mkdtemp(prefix="jarvis_cc_")
            cmd = [cc] + bay + ["-fsyntax-only"] + [str(k) for k in kay]
        r = subprocess.run(cmd, capture_output=True, timeout=180, cwd=str(kay[0].parent))
    finally:
        if gecici:
            shutil.rmtree(gecici, ignore_errors=True)
    cikti = (r.stdout + b"\n" + r.stderr).decode("utf-8", errors="replace")
    ozet = _ozet(cikti) if _ayikla(cikti) else ""
    ad = os.path.basename(cc)
    if r.returncode == 0:
        s = f"{ad} ile derleme başarılı" + (f"; program yazıldı: {cp.name}" if uret else " (yalnız denetim, çıktı dosyası üretilmedi)")
        s += ". Program çalıştırılmadı."
        return s + ("\n" + ozet if ozet else "")
    return f"{ad} ile derleme BAŞARISIZ.\n" + (ozet or _t(cikti, 400))


def _ad(p: dict) -> str:
    a = re.sub(r"[^A-Za-z0-9_-]", "", str(p.get("proje") or "program")) or "program"
    return a


def _makefile(p: dict) -> str:
    kay = _kaynaklar_ad(p)
    cpp = any(not k.endswith(".c") for k in kay)
    std = str(p.get("standart") or ("c++17" if cpp else "c11")).lower()
    if not _STD.fullmatch(std):
        raise _Hata("standart geçersiz; işlem yapılmadı.")
    lib = " ".join("-l" + x for x in _liste(p, "kutuphaneler", r"[A-Za-z0-9_+.-]+"))
    cc, uz = ("g++", "CXX") if cpp else ("gcc", "CC")
    fl = "CXXFLAGS" if cpp else "CFLAGS"
    obj = " ".join(re.sub(r"\.(c|cpp|cc|cxx)$", ".o", k) for k in kay)
    ad = _ad(p)
    return (f"{uz} = {cc}\n{fl} = -std={std} -Wall -Wextra -O2\nLDLIBS = {lib}\nHEDEF = {ad}\nNESNELER = {obj}\n\n"
            f"all: $(HEDEF)\n\n$(HEDEF): $(NESNELER)\n\t$({uz}) $(NESNELER) -o $@ $(LDLIBS)\n\n"
            f"%.o: %.{'cpp' if cpp else 'c'}\n\t$({uz}) $({fl}) -c $< -o $@\n\nclean:\n\trm -f $(NESNELER) $(HEDEF)\n\n.PHONY: all clean\n"
            "\nNot: girintiler SEKME (tab) olmalıdır. Başlık dosyası bağımlılıkları için -MMD -MP ekleyebilirsin.")


def _kaynaklar_ad(p: dict) -> list:
    k = p.get("kaynaklar")
    if isinstance(k, str):
        k = [x.strip() for x in k.split(",") if x.strip()]
    if not isinstance(k, list) or not k:
        raise _Hata("kaynaklar (dosya adı listesi) gerekli; işlem yapılmadı.")
    out = []
    for x in k:
        x = str(x).strip().replace("\\", "/")
        if not re.fullmatch(r"[\w./-]+\.(c|cpp|cc|cxx)", x) or ".." in x:
            raise _Hata(f"Kaynak adı geçersiz: {x[:40]}; işlem yapılmadı.")
        out.append(x)
    return out


def _cmake(p: dict) -> str:
    kay = _kaynaklar_ad(p)
    cpp = any(not k.endswith(".c") for k in kay)
    std = str(p.get("standart") or ("c++17" if cpp else "c11")).lower()
    if not _STD.fullmatch(std):
        raise _Hata("standart geçersiz; işlem yapılmadı.")
    sayi = re.sub(r"\D", "", std.replace("c++", "").replace("gnu++", "").replace("gnu", "").replace("c", ""))[:2] or "17"
    ad = _ad(p)
    lib = _liste(p, "kutuphaneler", r"[A-Za-z0-9_+.-]+")
    s = (f"cmake_minimum_required(VERSION 3.16)\nproject({ad} {'CXX' if cpp else 'C'})\n\n"
         f"set(CMAKE_{'CXX' if cpp else 'C'}_STANDARD {sayi})\nset(CMAKE_{'CXX' if cpp else 'C'}_STANDARD_REQUIRED ON)\n\n"
         f"add_executable({ad}\n" + "".join(f"    {k}\n" for k in kay) + ")\n")
    if lib:
        s += f"target_link_libraries({ad} PRIVATE {' '.join(lib)})\n"
    s += f"\nif(MSVC)\n    target_compile_options({ad} PRIVATE /W4)\nelse()\n    target_compile_options({ad} PRIVATE -Wall -Wextra)\nendif()\n"
    s += "\nNot: derleme için: cmake -S . -B build ardından cmake --build build"
    return s


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"derle": _derle, "hata_oku": _hata_oku, "makefile": _makefile, "cmake": _cmake, "derleyici_bilgi": _bilgi}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: derle, hata_oku, makefile, cmake, derleyici_bilgi."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "Derleme zaman aşımına uğradı."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
