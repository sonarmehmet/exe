"""Kod inceleme ve hata ayıklama: hata izi okuma, olası neden ve düzeltme önerisi, Python kod taraması (S084). Kod çalıştırmaz."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

PLUGIN = {
    "name": "kod_inceleme_hata_ayikla",
    "description": (
        "Hata mesajlarını ve kodu inceler; kodu ÇALIŞTIRMAZ. islem=hata_izi: Python traceback, JavaScript/Node, Java ya da C#/.NET hata metnini okur; hata türünü, hatanın oluştuğu dosya ve satırı (kullanıcı kodundaki son çerçeve), olası nedenleri ve düzeltme önerilerini söyler (iz). "
        "islem=kod_tara: Python kodunu (kod metni ya da dosya yolu) ayrıştırır: sözdizimi hatası satırı, ayrıca yaygın tuzaklar (değiştirilebilir varsayılan argüman, çıplak except, == None, kullanılmayan import, tanımsız olabilecek değişken, eval/exec, kapatılmayan open, shell=True, sabit parola görünümlü atama) ve işlev uzunluğu. "
        "Diğer diller için yalnız parantez/tırnak dengesi kontrol edilir (dil: js, java, c, cpp, cs). "
        "islem=karsilastir: iki kod parçası arasındaki satır farkını özetler (kod, kod2). "
        "Örnekler: 'bu traceback ne demek', 'KeyError nedeni', 'bu Python kodunda sorun var mı', 'TypeError: undefined is not a function'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["hata_izi", "kod_tara", "karsilastir"], "description": "Yapılacak işlem."},
            "iz": {"type": "string", "description": "Hata mesajı ya da yığın izi."},
            "kod": {"type": "string", "description": "Kod metni."},
            "kod2": {"type": "string", "description": "karsilastir için ikinci kod."},
            "dosya": {"type": "string", "description": "Okunacak kod dosyasının yolu (kod yerine)."},
            "dil": {"type": "string", "description": "python (varsayılan), js, java, c, cpp, cs."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


# (desen, açıklama, olası nedenler/çözüm)
_BILGI = [
    (r"ModuleNotFoundError: No module named '([\w.]+)'|ImportError: No module named", "Python modülü bulunamadı.", "Paket kurulu değil ya da başka bir Python ortamında kurulu: pip install <paket> (aynı Python ile: python -m pip install ...). Dosya adın modül adıyla çakışıyor olabilir (ör. random.py). Sanal ortam etkin mi kontrol et."),
    (r"KeyError: (.+)", "Sözlükte olmayan anahtar istendi.", "Anahtar yazımı ya da veri yapısı beklediğinden farklı. d.get(anahtar, varsayılan) kullan ya da önce 'anahtar in d' ile denetle; veriyi print ile gözle."),
    (r"IndexError: (list|tuple|string) index out of range", "Listede olmayan sıra numarası istendi.", "Liste boş ya da kısa olabilir; döngüde sınır bir fazla olabilir (range(len(x)) ya da -1 kullan). Erişimden önce len() ile denetle."),
    (r"TypeError: '?NoneType'? object is not (subscriptable|iterable|callable)|AttributeError: 'NoneType'", "None değeri üzerinde işlem yapıldı.", "Bir işlev değer döndürmemiş (return eksik) ya da arama/eşleşme boş dönmüş (ör. re.match None). Değeri kullanmadan önce 'is None' kontrolü ekle; hangi çağrının None döndürdüğünü bul."),
    (r"TypeError: unsupported operand type|TypeError: can only concatenate|TypeError: must be str, not", "Uyumsuz türler birlikte işlendi.", "Genellikle metin ile sayıyı toplamak: int(), str() ya da f-string ile dönüştür. input() her zaman metin döndürür."),
    (r"TypeError: .* takes \d+ positional arguments? but \d+ (?:was|were) given|TypeError: .* missing \d+ required", "İşleve yanlış sayıda argüman verildi.", "İşlev tanımı ile çağrıyı karşılaştır; sınıf metotlarında self unutulmuş ya da fazladan verilmiş olabilir."),
    (r"AttributeError: (?:module|'[\w.]+' object) has no attribute '(\w+)'", "Nesnede böyle bir özellik/metot yok.", "Yazım hatası, farklı kütüphane sürümü ya da nesne beklediğin türden değil. dir(nesne) ve type(nesne) ile bak; dosya adın kütüphane adıyla çakışıyorsa (ör. requests.py) yeniden adlandır."),
    (r"NameError: name '(\w+)' is not defined", "Tanımlanmamış değişken ya da işlev kullanıldı.", "Yazım hatası, tanımdan önce kullanım, import eksikliği ya da kapsam (scope) sorunu."),
    (r"IndentationError|TabError|unexpected indent|expected an indented block", "Girinti hatası.", "Satır başlarında boşluk ve sekme karışmış olabilir; hepsini 4 boşluğa çevir. İki nokta (:) sonrası blok içeriği girintili olmalı."),
    (r"SyntaxError", "Sözdizimi hatası.", "Belirtilen satırdan önceki satırda kapanmamış parantez/tırnak, eksik iki nokta ya da = yerine == olabilir."),
    (r"ZeroDivisionError", "Sıfıra bölme.", "Bölen sıfır olabiliyor; bölmeden önce denetle ya da boş veri durumunu ele al."),
    (r"ValueError: invalid literal for int|ValueError: could not convert string to float", "Metin sayıya çevrilemedi.", "Boşluk, virgül (Türkçe ondalık 3,5 → 3.5) ya da boş metin olabilir. strip() ve replace(',', '.') dene; try/except ile kullanıcıya uyarı ver."),
    (r"ValueError: too many values to unpack|ValueError: not enough values to unpack", "Açma (unpack) sayıları uyuşmuyor.", "Sağdaki değer sayısı soldaki değişken sayısından farklı; veriyi yazdırıp uzunluğunu kontrol et."),
    (r"FileNotFoundError|No such file or directory|ENOENT", "Dosya ya da klasör bulunamadı.", "Yol yanlış ya da çalışma klasörü beklediğinden farklı. Mutlak yol kullan; Windows'ta r'C:\\\\yol' ya da / ile yaz."),
    (r"PermissionError|EACCES|Access is denied|EPERM", "Erişim izni yok.", "Dosya başka programda açık, salt okunur ya da yönetici izni gerekiyor. Dosyayı kapat; farklı klasör dene."),
    (r"UnicodeDecodeError|UnicodeEncodeError", "Karakter kodlaması uyuşmuyor.", "Dosyayı open(..., encoding='utf-8') ile aç; Türkçe Windows dosyaları cp1254 olabilir (encoding='cp1254'). Konsol için PYTHONUTF8=1."),
    (r"RecursionError|Maximum call stack size exceeded", "Sonsuz ya da çok derin özyineleme.", "Özyinelemenin bitiş koşulu yok ya da hiç sağlanmıyor; döngüye çevir veya koşulu düzelt."),
    (r"MemoryError|JavaScript heap out of memory|OutOfMemoryError|ENOMEM", "Bellek yetmedi.", "Veriyi parça parça işle (okuma/yazma akışı), gereksiz kopyaları sil; Node için --max-old-space-size, Java için -Xmx artırılabilir."),
    (r"ConnectionRefusedError|ECONNREFUSED|Connection refused", "Hedef sunucu bağlantıyı reddetti.", "Servis çalışmıyor, port ya da adres yanlış. Sunucunun açık olduğunu ve güvenlik duvarını kontrol et."),
    (r"TimeoutError|ETIMEDOUT|timed out|SocketTimeoutException", "Zaman aşımı.", "Ağ yavaş ya da hedef yanıt vermiyor; zaman aşımını artır, yeniden deneme ekle, adresi kontrol et."),
    (r"JSONDecodeError|Unexpected token .* in JSON|SyntaxError: JSON", "JSON okunamadı.", "Gelen veri JSON değil (HTML hata sayfası, boş yanıt ya da tek tırnaklı metin olabilir); ham metni yazdırıp bak."),
    (r"ReferenceError: (\w+) is not defined", "JavaScript: tanımsız değişken.", "Yazım hatası, import/require eksik ya da tanım kapsam dışında; ES modüllerinde dosya uzantısını da yaz."),
    (r"TypeError: Cannot read propert(?:y|ies) of (undefined|null)|TypeError: undefined is not|is not a function", "JavaScript: tanımsız (undefined/null) değer üzerinde özellik okundu ya da işlev olmayan çağrıldı.", "Nesne henüz yüklenmemiş ya da alan adı yanlış. Opsiyonel zincir (a?.b) ve varsayılan (a ?? b) kullan; çağrılan değerin gerçekten işlev olduğunu console.log ile gör."),
    (r"Cannot find module '([^']+)'|ERR_MODULE_NOT_FOUND", "Node modülü bulunamadı.", "npm install çalıştır, paket adını ve yolunu (./ ile göreli) kontrol et; package.json içinde bağımlılık var mı bak."),
    (r"EADDRINUSE", "Port zaten kullanımda.", "Aynı portu başka program kullanıyor; onu kapat ya da farklı port seç."),
    (r"NullPointerException", "Java: null nesne üzerinde işlem.", "Atanmamış değişken ya da null dönen çağrı; kullanmadan önce null kontrolü yap, Optional düşün. İzdeki ilk kendi sınıfın satırına bak."),
    (r"ClassNotFoundException|NoClassDefFoundError", "Java: sınıf bulunamadı.", "Classpath ya da bağımlılık eksik; jar dosyasının derleme ve çalışma yoluna eklendiğini kontrol et."),
    (r"ArrayIndexOutOfBoundsException|IndexOutOfBoundsException", "Java: dizi sınırı aşıldı.", "Döngü sınırı (<= yerine <) ya da boş koleksiyon; length/size ile denetle."),
    (r"NullReferenceException", "C#: null nesne başvurusu.", "Başlatılmamış nesne ya da null dönen çağrı; null kontrolü (?. ve ??) ekle."),
    (r"InvalidCastException|FormatException", "C#: dönüşüm ya da biçim hatası.", "TryParse kullan; kültür ayarını (virgül/nokta) belirt."),
    (r"segmentation fault|Segmentation fault|SIGSEGV", "C/C++: geçersiz bellek erişimi.", "Boş (NULL) ya da serbest bırakılmış gösterici, dizi taşması. Derlemeyi -g ile yapıp gdb ya da -fsanitize=address ile çalıştır."),
    (r"undefined reference to|unresolved external symbol", "C/C++: bağlayıcı (linker) sembolü bulamadı.", "İşlevin tanımı derlenmiyor ya da kütüphane eksik (-l bayrağı, kaynak dosya listesi)."),
    (r"error: expected ';'|expected ';' before", "C/C++: noktalı virgül ya da sözdizimi eksik.", "Bildirilen satırdan önceki satırı kontrol et (eksik ; ya da kapanmamış parantez)."),
]


def _metin(p: dict, ad: str, sinir=100000) -> str:
    m = str(p.get(ad) or "")
    if not m.strip():
        raise _Hata(f"Metin ({ad}) gerekli; işlem yapılmadı.")
    if len(m) > sinir:
        raise _Hata("Metin çok uzun; işlem yapılmadı.")
    return m


def _t(v, n=140) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v)).strip()[:n]


def _izden_konum(iz: str):
    py = re.findall(r'File "([^"]+)", line (\d+)(?:, in (\S+))?', iz)
    if py:
        kullanici = [x for x in py if not re.search(r"site-packages|dist-packages|[\\/]lib[\\/]python|<frozen|importlib", x[0])]
        f, l, fn = (kullanici or py)[-1]
        return f"{_t(f, 100)} satır {l}" + (f", işlev {fn}" if fn else "") + (" (sizin kodunuzdaki son çerçeve)" if kullanici else " (yalnız kütüphane çerçeveleri var; çağrıyı yapan satırı yukarıda ara)")
    js = re.findall(r"\(?((?:[A-Za-z]:)?[^\s()]+\.(?:js|mjs|ts|tsx|jsx)):(\d+):(\d+)\)?", iz)
    if js:
        k = [x for x in js if "node_modules" not in x[0] and not x[0].startswith("node:")]
        f, l, c = (k or js)[0]
        return f"{_t(f, 100)} satır {l}, sütun {c}"
    ja = re.findall(r"at ([\w.$<>]+)\(([\w$]+\.java):(\d+)\)", iz)
    if ja:
        k = [x for x in ja if not x[0].startswith(("java.", "javax.", "sun.", "jdk."))]
        m, f, l = (k or ja)[0]
        return f"{f} satır {l}, metot {_t(m, 80)}"
    cs = re.findall(r" in ([^\n]+?):line (\d+)", iz)
    if cs:
        return f"{_t(cs[0][0], 100)} satır {cs[0][1]}"
    return ""


def _hata_izi(p: dict) -> str:
    iz = _metin(p, "iz")
    sonuc = []
    for rx, ac, cozum in _BILGI:
        m = re.search(rx, iz)
        if m and not any(ac == s[0] for s in sonuc):
            sonuc.append((ac, cozum, m.group(0)))
    ana = ""
    for s in reversed(iz.strip().splitlines()):
        if re.match(r"\s*[\w.]*(?:Error|Exception|Warning|Fault)\b", s) or re.match(r"\s*(?:fatal|error)\b", s, re.I):
            ana = s.strip()
            break
    out = []
    if ana:
        out.append("Hata satırı: " + _t(ana))
    kon = _izden_konum(iz)
    if kon:
        out.append("Konum: " + kon + ".")
    if not sonuc:
        out.append("Bu hata bilgi tabanımda yok. Hata satırının tamamını, ilgili kod parçasını (kendi satırının çevresi) ve kullandığın sürümü verirsen daha somut bakarım. Genel yöntem: hatanın oluştuğu satırdaki değişkenleri yazdır, en küçük örnekle yeniden üret.")
        return "\n".join(out)
    for i, (ac, cozum, _g) in enumerate(sonuc[:3], 1):
        out.append(f"{i}) {ac} {cozum}")
    out.append("Bu öneriler kalıp eşleştirmeye dayanır; kodu görmeden kesin neden söylenemez.")
    return "\n".join(out)


def _dengele(kod: str):
    yig, satir, i, n = [], 1, 0, len(kod)
    cift = {")": "(", "]": "[", "}": "{"}
    while i < n:
        c = kod[i]
        if c == "\n":
            satir += 1
        elif c in "\"'`":
            q = c
            s0 = satir
            i += 1
            while i < n and kod[i] != q:
                if kod[i] == "\\":
                    i += 1
                if i < n and kod[i] == "\n":
                    satir += 1
                    if q != "`":
                        return f"Satır {s0}: kapanmamış {q} tırnağı."
                i += 1
            if i >= n:
                return f"Satır {s0}: kapanmamış {q} tırnağı."
        elif kod.startswith("//", i):
            while i < n and kod[i] != "\n":
                i += 1
            continue
        elif kod.startswith("/*", i):
            j = kod.find("*/", i + 2)
            if j < 0:
                return f"Satır {satir}: kapanmamış /* yorumu."
            satir += kod.count("\n", i, j)
            i = j + 1
        elif c in "([{":
            yig.append((c, satir))
        elif c in ")]}":
            if not yig or yig[-1][0] != cift[c]:
                return f"Satır {satir}: fazla ya da eşleşmeyen '{c}'."
            yig.pop()
        i += 1
    if yig:
        return f"Satır {yig[-1][1]}: kapanmamış '{yig[-1][0]}'."
    return ""


def _py_tara(kod: str) -> list:
    bul = []
    try:
        agac = ast.parse(kod)
    except SyntaxError as e:
        return [f"Sözdizimi hatası: satır {e.lineno}: {_t(e.msg, 100)}. Önceki satırda kapanmamış parantez/tırnak olabilir."]
    ice, kullanilan = {}, set()
    for d in ast.walk(agac):
        if isinstance(d, ast.Import):
            for a in d.names:
                ice[(a.asname or a.name).split(".")[0]] = d.lineno
        elif isinstance(d, ast.ImportFrom):
            for a in d.names:
                if a.name != "*":
                    ice[a.asname or a.name] = d.lineno
        elif isinstance(d, ast.Name):
            kullanilan.add(d.id)
        if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for v in d.args.defaults + [x for x in d.args.kw_defaults if x]:
                if isinstance(v, (ast.List, ast.Dict, ast.Set)):
                    bul.append(f"Satır {d.lineno}: '{d.name}' işlevinde değiştirilebilir varsayılan argüman (liste/sözlük); çağrılar arasında paylaşılır. None kullanıp içeride oluştur.")
            uz = (getattr(d, "end_lineno", d.lineno) or d.lineno) - d.lineno + 1
            if uz > 60:
                bul.append(f"Satır {d.lineno}: '{d.name}' {uz} satır; parçalamayı düşün.")
        elif isinstance(d, ast.ExceptHandler):
            if d.type is None:
                bul.append(f"Satır {d.lineno}: çıplak 'except:' her şeyi (Ctrl+C dahil) yutar; except Exception as e yaz ve hatayı kaydet.")
            elif len(d.body) == 1 and isinstance(d.body[0], ast.Pass):
                bul.append(f"Satır {d.lineno}: hata sessizce yutuluyor (except ... pass).")
        elif isinstance(d, ast.Compare):
            for op, c in zip(d.ops, d.comparators):
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(c, ast.Constant) and c.value is None:
                    bul.append(f"Satır {d.lineno}: None ile karşılaştırma için 'is None' / 'is not None' kullan.")
        elif isinstance(d, ast.Call):
            f = d.func
            ad = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
            if isinstance(f, ast.Name) and ad in ("eval", "exec"):
                bul.append(f"Satır {d.lineno}: {ad}() güvensiz; dışarıdan gelen metinle asla kullanma (ast.literal_eval gibi güvenli yol ara).")
            for k in d.keywords:
                if k.arg == "shell" and isinstance(k.value, ast.Constant) and k.value.value is True:
                    bul.append(f"Satır {d.lineno}: shell=True komut enjeksiyonuna açıktır; argümanları liste olarak ver.")
        elif isinstance(d, ast.Assign):
            if isinstance(d.value, ast.Constant) and isinstance(d.value.value, str) and len(d.value.value) >= 6:
                for t in d.targets:
                    if isinstance(t, ast.Name) and re.search(r"pass(word)?|parola|sifre|secret|token|api_?key", t.id, re.I):
                        bul.append(f"Satır {d.lineno}: '{t.id}' koda yazılmış gizli bilgi gibi görünüyor; ortam değişkeni ya da ayar dosyası kullan.")
    ac_with = {id(i.context_expr) for w in ast.walk(agac) if isinstance(w, ast.With) for i in w.items}
    for d in ast.walk(agac):
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "open" and id(d) not in ac_with:
            bul.append(f"Satır {d.lineno}: open() 'with' olmadan kullanılmış; dosya kapatılmayabilir.")
    for ad, l in sorted(ice.items(), key=lambda x: x[1]):
        if ad not in kullanilan and not re.search(r"\b" + re.escape(ad) + r"\.", re.sub(r"^\s*(?:import|from)\s.*$", "", kod, flags=re.M)) and ad != "annotations":
            bul.append(f"Satır {l}: '{ad}' içe aktarılmış ama kullanılmıyor.")
    # Tanımsız ad: modül düzeyinde bilinmeyen isimler (basit)
    import builtins
    tanimli = set(dir(builtins)) | set(ice)
    for d in ast.walk(agac):
        if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            tanimli.add(d.name)
        if isinstance(d, ast.arg):
            tanimli.add(d.arg)
        if isinstance(d, ast.Name) and isinstance(d.ctx, (ast.Store, ast.Del)):
            tanimli.add(d.id)
        if isinstance(d, ast.ExceptHandler) and d.name:
            tanimli.add(d.name)
        if isinstance(d, ast.alias):
            tanimli.add((d.asname or d.name).split(".")[0])
        if isinstance(d, (ast.Global, ast.Nonlocal)):
            tanimli.update(d.names)
        if isinstance(d, ast.MatchAs) and d.name:
            tanimli.add(d.name)
    tanimli |= {"__file__", "__name__", "__doc__"}
    gor = set()
    for d in ast.walk(agac):
        if isinstance(d, ast.Name) and isinstance(d.ctx, ast.Load) and d.id not in tanimli and d.id not in gor:
            gor.add(d.id)
            bul.append(f"Satır {d.lineno}: '{d.id}' hiçbir yerde tanımlanmamış görünüyor (yazım hatası ya da eksik import olabilir).")
    return bul


def _oku(p: dict) -> str:
    if p.get("dosya"):
        d = Path(str(p["dosya"])).expanduser()
        if not d.is_file():
            raise _Hata("Dosya bulunamadı; işlem yapılmadı.")
        if d.stat().st_size > 1_000_000:
            raise _Hata("Dosya 1 MB'tan büyük; işlem yapılmadı.")
        return d.read_text(encoding="utf-8", errors="replace")
    return _metin(p, "kod", 1_000_000)


def _kod_tara(p: dict) -> str:
    kod = _oku(p)
    dil = str(p.get("dil") or "").lower() or ("python" if p.get("dosya") is None or str(p.get("dosya")).endswith(".py") else "")
    if not dil:
        dil = {"js": "js", "mjs": "js", "ts": "js", "java": "java", "c": "c", "cpp": "cpp", "cs": "cs"}.get(Path(str(p["dosya"])).suffix.lstrip("."), "")
    if dil in ("python", "py"):
        b = _py_tara(kod)
        n = len(kod.splitlines())
        if not b:
            return f"{n} satır Python kodu tarandı: sözdizimi geçerli, yaygın tuzak bulunamadı. (Mantık hataları ve çalışma zamanı hataları taranmaz; kod çalıştırılmadı.)"
        return f"{n} satır tarandı, {len(b)} bulgu:\n" + "\n".join(f"{i}) {x}" for i, x in enumerate(b[:25], 1)) + "\nKod çalıştırılmadı; bulgular statik taramadır, yanlış alarm olabilir."
    if dil in ("js", "java", "c", "cpp", "cs"):
        s = _dengele(kod)
        return ("Parantez ve tırnak dengesi sorunsuz görünüyor (başka denetim yapılmadı)." if not s else "Denge sorunu: " + s)
    raise _Hata("dil python, js, java, c, cpp ya da cs olmalı; işlem yapılmadı.")


def _karsilastir(p: dict) -> str:
    import difflib
    a, b = _metin(p, "kod").splitlines(), _metin(p, "kod2").splitlines()
    fark = [x for x in difflib.unified_diff(a, b, "once", "sonra", lineterm="", n=0) if not x.startswith(("---", "+++"))]
    ek = sum(1 for x in fark if x.startswith("+") and not x.startswith("@@"))
    sil = sum(1 for x in fark if x.startswith("-"))
    if not fark:
        return "İki kod aynı."
    return f"{ek} satır eklendi, {sil} satır silindi:\n" + "\n".join(_t(x, 120) if not x.startswith("@@") else x for x in fark[:60])


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"hata_izi": _hata_izi, "kod_tara": _kod_tara, "karsilastir": _karsilastir}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: hata_izi, kod_tara, karsilastir."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
