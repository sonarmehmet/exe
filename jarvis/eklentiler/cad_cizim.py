"""CAD çizim köprüsü: AutoCAD (ve COM uyumlu klonlar) için sabit, güvenli çizim işlemleri; Blender, Rhino, FreeCAD vb. için onaylı köprü soketi.

Uyarlama: ayoubmep/omnibridge-mcp registry.py, runners/com.py, runners/_common.py, wincapture.py, bridges/_core/omnibridge_core.py, docs/protocol.md, skills/autocad.md (MIT);
değişiklikler: modelin yazdığı kodu çalıştıran sunucu kısmı atıldı (bu eklentide eval/exec yok); AutoCAD için kod yerine sabit işlem seti (katman, çizgi, polyline, daire, yay,
metin, dikdörtgen, boru hattı) ve doğrulayıcılar eklendi; COM "meşgul" yeniden denemesi çağrı başına yapılıyor (el yapımı IMessageFilter yok); köprü protokolü yalnız istemci
tarafıyla ve 'degistir' için gerçek Windows MessageBox onayıyla kullanılıyor; pencere yakalama DATA_DIR/cad_ekran altına PNG yazıyor; çıktılar Türkçe düz metin.
SOLIDWORKS, Revit, Archicad, Tekla, Navisworks, Inventor, CATIA, Unreal çalıştırıcıları taşınmadı.

MIT License. Copyright (c) 2026 OmniBridge contributors.
Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, subject to the
conditions of the MIT License: the above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path

from jarvis.paths import DATA_DIR

PLUGIN = {
    "name": "cad_cizim",
    "description": (
        "AutoCAD'de (ve BricsCAD, ZWCAD, GstarCAD, nanoCAD'de) çizim yapar ve çizimi okur; Blender, Rhino, FreeCAD, SketchUp vb. için köprü kuruluysa onaylı kod çalıştırır. "
        "islem=uygulamalar: açık ve ulaşılabilir CAD uygulamalarını listeler. "
        "islem=rehber: uygulamanın nasıl kullanılacağını ve köprü kurulum adımlarını anlatır. "
        "islem=oku: AutoCAD'de eylem=ozet_oku (katmanlar, varlık sayıları, çizim birimi, çizim adı) ya da eylem=varliklari_oku (tür ve katman süzgeçli, uzunluk ve alan ile). Köprülü uygulamada kod ile salt okuma. "
        "islem=degistir: AutoCAD'de eylem=katman_olustur, cizgi, polyline, daire, yay, metin, dikdortgen, boru_hatti. Her çizimden sonra varlık sayısı geri okunur. Köprülü uygulamada kod parametresi, Windows onay kutusuyla. "
        "islem=cizgi_ciz: kolay yol, x1,y1,x2,y2 ile tek çizgi. "
        "islem=ekran_goruntusu: uygulama penceresini PNG olarak kaydeder. "
        "Örnekler: 'AutoCAD'e 0,0 dan 5000,0 a çizgi çiz', 'BORU katmanında bu noktalardan boru hattı çiz', 'çizimde kaç varlık var', 'AutoCAD ekran görüntüsü al'. "
        "Koordinatlar çizimin biriminde girilir; birimi sonuç metni söyler, mm ve m karışıklığını varsayma, önce oku ve kullanıcıya söyle. "
        "Noktalar noktalar parametresinde 'x,y; x,y; x,y' biçiminde yazılır (nokta ayırıcı noktalı virgül, ondalık ayırıcı nokta). "
        "Silme, kaydetme, kapatma, PURGE ve komut satırı çalıştırma yoktur. Tek çağrıda en çok 500 varlık. Yalnız Windows."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["uygulamalar", "rehber", "oku", "degistir", "ekran_goruntusu", "cizgi_ciz"], "description": "Yapılacak işlem."},
            "uygulama": {"type": "string", "description": "Uygulama adı: autocad (varsayılan), bricscad, zwcad, gstarcad, nanocad, blender, rhino, 3dsmax, sketchup, freecad, maya, fusion, c4d, houdini, qgis."},
            "eylem": {
                "type": "string",
                "enum": ["katman_olustur", "cizgi", "polyline", "daire", "yay", "metin", "dikdortgen", "boru_hatti", "ozet_oku", "varliklari_oku"],
                "description": "AutoCAD işlemi. degistir için çizim eylemleri, oku için ozet_oku (varsayılan) ya da varliklari_oku.",
            },
            "katman": {"type": "string", "description": "Katman adı (harf, rakam, alt çizgi, tire, dolar). Çizimde yoksa oluşturulur. varliklari_oku için süzgeçtir."},
            "renk": {"type": "integer", "description": "AutoCAD renk numarası 1-255 (ACI). Katman oluştururken katmana, çizerken varlığa uygulanır."},
            "noktalar": {"type": "string", "description": "Nokta listesi 'x,y; x,y; x,y' (ya da 'x,y,z; ...'). Ondalık için nokta kullan. cizgi: ardışık parçalar, polyline ve boru_hatti: köşeler, daire: merkezler, dikdortgen: iki karşı köşe."},
            "x1": {"type": "number", "description": "Başlangıç ya da birinci köşe X, çizim biriminde."},
            "y1": {"type": "number", "description": "Başlangıç ya da birinci köşe Y."},
            "x2": {"type": "number", "description": "Bitiş ya da ikinci köşe X."},
            "y2": {"type": "number", "description": "Bitiş ya da ikinci köşe Y."},
            "z": {"type": "number", "description": "Kot (Z), varsayılan 0."},
            "merkez_x": {"type": "number", "description": "Daire/yay merkezi ya da metin konumu X."},
            "merkez_y": {"type": "number", "description": "Daire/yay merkezi ya da metin konumu Y."},
            "yaricap": {"type": "number", "description": "Daire ya da yay yarıçapı, çizim biriminde (0'dan büyük)."},
            "baslangic_acisi": {"type": "number", "description": "Yay başlangıç açısı, derece (saat yönünün tersi, X ekseninden)."},
            "bitis_acisi": {"type": "number", "description": "Yay bitiş açısı, derece."},
            "metin": {"type": "string", "description": "Yazılacak metin (en çok 500 karakter)."},
            "yukseklik": {"type": "number", "description": "Metin yüksekliği, çizim biriminde (0'dan büyük)."},
            "kapali": {"type": "boolean", "description": "Polyline kapalı mı. Varsayılan false (dikdörtgen her zaman kapalı)."},
            "tur": {"type": "string", "description": "varliklari_oku süzgeci: cizgi, polyline, daire, yay, metin, blok ya da AutoCAD sınıf adı parçası."},
            "liste_sayisi": {"type": "integer", "description": "varliklari_oku: sesli okunacak varlık sayısı, 1-200, varsayılan 10."},
            "kod": {"type": "string", "description": "Yalnız köprülü uygulamalar için: uygulamanın kendi dilinde betik (Blender için Python). degistir'de onay kutusu çıkar."},
            "ozet": {"type": "string", "description": "degistir ile kod gönderirken onay kutusunda gösterilecek kısa amaç cümlesi."},
            "port": {"type": "integer", "description": "Köprülü uygulamanın ikinci/üçüncü kopyası için port (isteğe bağlı)."},
        },
        "required": ["islem"],
    },
}

ISLEMLER = ("uygulamalar", "rehber", "oku", "degistir", "ekran_goruntusu", "cizgi_ciz")
CIZIM_EYLEMLERI = ("katman_olustur", "cizgi", "polyline", "daire", "yay", "metin", "dikdortgen", "boru_hatti")
OKUMA_EYLEMLERI = ("ozet_oku", "varliklari_oku")

MAX_VARLIK = 500
MAX_NOKTA = 501
MAX_KOORDINAT = 1e8
MAX_KOD = 100000
KOPRU_PORT_ARALIGI = 5
TARAMA_SINIRI = 20000

# (kimlik): ad, tür, COM progid listesi ya da köprü portu, işlem adları, takma adlar, kurulum notu
UYGULAMALAR = {
    "autocad": {"ad": "AutoCAD", "tur": "com", "progid": ("AutoCAD.Application",), "surec": ("acad.exe",), "takma": ("acad", "civil3d", "plant3d", "autocadmep", "c3d")},
    "bricscad": {"ad": "BricsCAD", "tur": "com", "progid": ("BricscadApp.AcadApplication",), "surec": ("bricscad.exe",), "takma": ()},
    "zwcad": {"ad": "ZWCAD", "tur": "com", "progid": ("ZWCAD.Application",), "surec": ("zwcad.exe",), "takma": ()},
    "gstarcad": {"ad": "GstarCAD", "tur": "com", "progid": ("GCAD.Application",), "surec": ("gcad.exe",), "takma": ()},
    "nanocad": {"ad": "nanoCAD", "tur": "com", "progid": ("nanoCAD.Application",), "surec": ("ncad.exe",), "takma": ()},
    "blender": {"ad": "Blender", "tur": "soket", "port": 47810, "dil": "Python (bpy)", "surec": ("blender.exe",), "takma": ()},
    "rhino": {"ad": "Rhino", "tur": "soket", "port": 47820, "dil": "Python (RhinoCommon, rhinoscriptsyntax)", "surec": ("rhino.exe",), "takma": ("rhino3d", "grasshopper")},
    "3dsmax": {"ad": "3ds Max", "tur": "soket", "port": 47830, "dil": "Python (pymxs) ve MAXScript", "surec": ("3dsmax.exe",), "takma": ("max", "3dmax")},
    "sketchup": {"ad": "SketchUp", "tur": "soket", "port": 47840, "dil": "Ruby (SketchUp API)", "surec": ("sketchup.exe",), "takma": ("su",)},
    "freecad": {"ad": "FreeCAD", "tur": "soket", "port": 47850, "dil": "Python (FreeCAD)", "surec": ("freecad.exe",), "takma": ()},
    "maya": {"ad": "Maya", "tur": "soket", "port": 47860, "dil": "Python (maya.cmds)", "surec": ("maya.exe",), "takma": ()},
    "fusion": {"ad": "Autodesk Fusion", "tur": "soket", "port": 47870, "dil": "Python (adsk)", "surec": ("fusion360.exe", "fusion.exe"), "takma": ("fusion360",)},
    "c4d": {"ad": "Cinema 4D", "tur": "soket", "port": 47880, "dil": "Python (c4d)", "surec": ("cinema 4d.exe",), "takma": ("cinema4d",)},
    "houdini": {"ad": "Houdini", "tur": "soket", "port": 47890, "dil": "Python (hou)", "surec": ("houdini.exe", "houdinifx.exe", "houdinicore.exe"), "takma": ()},
    "qgis": {"ad": "QGIS", "tur": "soket", "port": 47900, "dil": "Python (PyQGIS)", "surec": ("qgis-bin.exe", "qgis-ltr-bin.exe"), "takma": ()},
}

INSUNITS = {
    0: "birimsiz", 1: "inç", 2: "fit", 3: "mil", 4: "milimetre", 5: "santimetre", 6: "metre", 7: "kilometre", 8: "mikroinç", 9: "mil (1/1000 inç)",
    10: "yarda", 11: "angström", 12: "nanometre", 13: "mikron", 14: "desimetre", 15: "dekametre", 16: "hektometre", 17: "gigametre",
    18: "astronomik birim", 19: "ışık yılı", 20: "parsek",
}

TUR_SUZGEC = {
    "cizgi": ("acdbline",), "line": ("acdbline",),
    "polyline": ("polyline",), "lwpolyline": ("polyline",), "boru": ("polyline",),
    "daire": ("acdbcircle",), "circle": ("acdbcircle",),
    "yay": ("acdbarc",), "arc": ("acdbarc",),
    "metin": ("acdbtext", "acdbmtext"), "text": ("acdbtext", "acdbmtext"),
    "blok": ("acdbblockreference",), "block": ("acdbblockreference",),
}

# oku modunda köprü kodu gerçekten salt okunur DEĞİLDİR (köprü yalnız geri alma grubunu atlar); bu yüzden yazma/dış etki belirtileri elenir
_OKU_RISKLERI = (
    "import os", "from os", "subprocess", "system(", "popen", "shutil", "rmtree", "remove(", "unlink", "rename(", "open(", ".write", "writelines", "save", "export",
    "delete", "erase", "purge", "kill", "exec(", "eval(", "__import__", "importlib", "socket", "urllib", "requests", "bpy.ops", "cmds.delete", "cmds.file(",
    ".ops.", "setattr", "os.path", "os.environ", "os.listdir", "sys.exit", "quit", "shell", "winreg",
)


class _Hata(Exception):
    pass


# --------------------------------------------------------------------------- saf yardımcılar (Linux'ta test edilir)
def _f(x, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _windows() -> bool:
    return sys.platform == "win32"


def uygulama_coz(ad):
    """Takma adlar dahil uygulama kimliğini bulur; bulunamazsa None."""
    s = str(ad or "autocad").strip().lower().replace(" ", "").replace("-", "")
    if s in UYGULAMALAR:
        return s
    for kimlik, bilgi in UYGULAMALAR.items():
        if s in bilgi["takma"]:
            return kimlik
    return None


def sayi_oku(deger, etiket: str, *, zorunlu: bool = True, varsayilan=None, alt=None, ust=None, kesin_alt: bool = False) -> float:
    """Sayıyı doğrular: NaN, sonsuz, aşırı büyük değer ve mantıksal değer reddedilir."""
    if deger is None or (isinstance(deger, str) and not deger.strip()):
        if zorunlu:
            raise _Hata(f"{etiket} gerekli.")
        return varsayilan
    if isinstance(deger, bool):
        raise _Hata(f"{etiket} sayı olmalı.")
    try:
        x = float(deger.strip().replace(",", ".")) if isinstance(deger, str) else float(deger)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı.")
    if not math.isfinite(x):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı (sonsuz ya da tanımsız olamaz).")
    if abs(x) > MAX_KOORDINAT:
        raise _Hata(f"{etiket} çok büyük; en çok {int(MAX_KOORDINAT)} olabilir.")
    if alt is not None and (x <= alt if kesin_alt else x < alt):
        raise _Hata(f"{etiket} {'sıfırdan büyük' if kesin_alt and alt == 0 else str(alt) + ' değerinden büyük ya da eşit'} olmalı.")
    if ust is not None and x > ust:
        raise _Hata(f"{etiket} en çok {ust} olabilir.")
    return x


def katman_temizle(ad):
    """(temiz_ad, degisti_mi). Boşluk alt çizgi olur; harf, rakam, _ - $ dışındakiler atılır; en çok 60 karakter."""
    ham = str(ad or "").strip()
    cikis = []
    for ch in ham:
        if ch == " ":
            cikis.append("_")
        elif ch.isalnum() or ch in "_-$":
            cikis.append(ch)
    temiz = "".join(cikis)[:60]
    return (temiz, temiz != ham)


def noktalari_ayristir(veri, *, en_az: int = 1, en_cok: int = MAX_NOKTA, etiket: str = "Noktalar"):
    """'x,y; x,y' metnini, [[x,y],..] listesini, [{'x':..,'y':..}] listesini ya da düz sayı listesini nokta listesine çevirir.
    Dönüş: [(x, y, z_ya_da_None), ...]. Ondalık ayırıcı nokta olmalı (virgül koordinat ayırıcıdır)."""
    if veri is None or (isinstance(veri, str) and not veri.strip()):
        raise _Hata(f"{etiket} gerekli.")
    ham = []
    if isinstance(veri, str):
        metin = veri.strip().replace("\r", "\n")
        if ";" in metin or "\n" in metin:
            parcalar = [p for p in metin.replace("\n", ";").split(";") if p.strip()]
        else:
            belirtec = metin.split()
            if any("," in b for b in belirtec):
                parcalar = belirtec
            else:
                parcalar = None
        if parcalar is not None:
            for p in parcalar:
                sayilar = [t for t in p.replace(",", " ").split() if t]
                ham.append(sayilar)
        else:
            sayilar = metin.split()
            if len(sayilar) % 2:
                raise _Hata(f"{etiket} çift sayıda sayı içermeli (x y x y ...).")
            ham = [sayilar[i:i + 2] for i in range(0, len(sayilar), 2)]
    elif isinstance(veri, (list, tuple)):
        if veri and all(not isinstance(v, (list, tuple, dict)) for v in veri):
            if len(veri) % 2:
                raise _Hata(f"{etiket} çift sayıda sayı içermeli.")
            ham = [list(veri[i:i + 2]) for i in range(0, len(veri), 2)]
        else:
            for v in veri:
                if isinstance(v, dict):
                    ham.append([v.get("x"), v.get("y")] + ([v.get("z")] if v.get("z") is not None else []))
                elif isinstance(v, (list, tuple)):
                    ham.append(list(v))
                else:
                    raise _Hata(f"{etiket} biçimi anlaşılamadı.")
    else:
        raise _Hata(f"{etiket} biçimi anlaşılamadı.")
    if len(ham) > en_cok:
        raise _Hata(f"{etiket} en çok {en_cok} nokta içerebilir; {len(ham)} verildi.")
    if len(ham) < en_az:
        raise _Hata(f"{etiket} en az {en_az} nokta içermeli.")
    sonuc = []
    for i, k in enumerate(ham, 1):
        if len(k) not in (2, 3):
            raise _Hata(f"{i}. nokta 2 ya da 3 sayıdan oluşmalı.")
        x = sayi_oku(k[0], f"{i}. noktanın X değeri")
        y = sayi_oku(k[1], f"{i}. noktanın Y değeri")
        z = sayi_oku(k[2], f"{i}. noktanın Z değeri") if len(k) == 3 else None
        sonuc.append((x, y, z))
    return sonuc


def plan_olustur(eylem: str, p: dict) -> dict:
    """Çizim isteğini doğrulayıp uygulanacak öğe listesine çevirir. COM'a dokunmaz.
    ogeler: ('cizgi', a, b) ('lwpoly', [(x,y),..], kapali, kot) ('poly3d', [(x,y,z),..], kapali) ('daire', c, r) ('yay', c, r, a0, a1) ('metin', s, konum, h)"""
    if eylem not in CIZIM_EYLEMLERI:
        raise _Hata("Geçerli bir çizim eylemi belirtilmedi.")
    katman = None
    katman_notu = ""
    if str(p.get("katman") or "").strip():
        katman, degisti = katman_temizle(p.get("katman"))
        if not katman:
            raise _Hata("Katman adı geçerli karakter içermiyor; harf, rakam, alt çizgi, tire ve dolar kullanılabilir.")
        if degisti:
            katman_notu = f"Katman adı '{katman}' olarak düzeltildi."
    elif eylem == "boru_hatti":
        katman = "BORU"
        katman_notu = "Katman belirtilmediği için BORU katmanı kullanıldı."
    elif eylem == "katman_olustur":
        raise _Hata("Katman adı gerekli.")
    renk = None
    if p.get("renk") not in (None, ""):
        r = sayi_oku(p.get("renk"), "Renk numarası", alt=1, ust=255)
        if r != int(r):
            raise _Hata("Renk numarası tam sayı olmalı.")
        renk = int(r)
    z = sayi_oku(p.get("z"), "Kot (Z)", zorunlu=False, varsayilan=0.0)
    ogeler = []
    if eylem == "katman_olustur":
        pass
    elif eylem == "cizgi":
        if str(p.get("noktalar") or "").strip() or isinstance(p.get("noktalar"), (list, tuple)):
            pts = noktalari_ayristir(p.get("noktalar"), en_az=2)
        else:
            pts = [(sayi_oku(p.get("x1"), "x1"), sayi_oku(p.get("y1"), "y1"), None), (sayi_oku(p.get("x2"), "x2"), sayi_oku(p.get("y2"), "y2"), None)]
        for a, b in zip(pts[:-1], pts[1:]):
            ogeler.append(("cizgi", (a[0], a[1], a[2] if a[2] is not None else z), (b[0], b[1], b[2] if b[2] is not None else z)))
    elif eylem in ("polyline", "boru_hatti"):
        pts = noktalari_ayristir(p.get("noktalar"), en_az=2)
        kapali = bool(p.get("kapali")) if isinstance(p.get("kapali"), bool) else str(p.get("kapali")).strip().lower() in ("true", "evet", "1")
        if any(q[2] is not None for q in pts):
            ogeler.append(("poly3d", [(q[0], q[1], q[2] if q[2] is not None else z) for q in pts], kapali))
        else:
            ogeler.append(("lwpoly", [(q[0], q[1]) for q in pts], kapali, z))
    elif eylem == "dikdortgen":
        if str(p.get("noktalar") or "").strip():
            pts = noktalari_ayristir(p.get("noktalar"), en_az=2, en_cok=2)
            (xa, ya, _), (xb, yb, _) = pts[0], pts[1]
        else:
            xa, ya, xb, yb = (sayi_oku(p.get(k), k) for k in ("x1", "y1", "x2", "y2"))
        if xa == xb or ya == yb:
            raise _Hata("Dikdörtgenin genişliği ve yüksekliği sıfırdan büyük olmalı.")
        ogeler.append(("lwpoly", [(xa, ya), (xb, ya), (xb, yb), (xa, yb)], True, z))
    elif eylem in ("daire", "yay"):
        r = sayi_oku(p.get("yaricap"), "Yarıçap", alt=0, kesin_alt=True)
        if str(p.get("noktalar") or "").strip():
            merkezler = noktalari_ayristir(p.get("noktalar"), en_az=1, en_cok=MAX_VARLIK, etiket="Merkez noktaları")
            merkezler = [(m[0], m[1], m[2] if m[2] is not None else z) for m in merkezler]
        else:
            merkezler = [(sayi_oku(p.get("merkez_x"), "Merkez X"), sayi_oku(p.get("merkez_y"), "Merkez Y"), z)]
        if eylem == "daire":
            ogeler = [("daire", m, r) for m in merkezler]
        else:
            if len(merkezler) != 1:
                raise _Hata("Yay için tek merkez verilmeli.")
            a0 = sayi_oku(p.get("baslangic_acisi"), "Başlangıç açısı")
            a1 = sayi_oku(p.get("bitis_acisi"), "Bitiş açısı")
            if a0 == a1:
                raise _Hata("Başlangıç ve bitiş açısı farklı olmalı.")
            ogeler = [("yay", merkezler[0], r, math.radians(a0), math.radians(a1))]
    elif eylem == "metin":
        s = "".join(ch for ch in str(p.get("metin") or "") if ch.isprintable() or ch == " ").strip()
        if not s:
            raise _Hata("Metin gerekli.")
        if len(s) > 500:
            raise _Hata("Metin en çok 500 karakter olabilir.")
        h = sayi_oku(p.get("yukseklik"), "Metin yüksekliği", alt=0, kesin_alt=True)
        ogeler.append(("metin", s, (sayi_oku(p.get("merkez_x"), "Konum X"), sayi_oku(p.get("merkez_y"), "Konum Y"), z), h))
    adet = len(ogeler)
    if adet > MAX_VARLIK:
        raise _Hata(f"Tek çağrıda en çok {MAX_VARLIK} varlık çizilebilir; {adet} istendi.")
    return {"eylem": eylem, "katman": katman, "katman_notu": katman_notu, "renk": renk, "ogeler": ogeler, "adet": adet}


def kopru_istegi_olustur(token: str, op: str, kod=None, mod: str = "read", zaman_asimi: int = 120, etiket: str = "JARVIS") -> dict:
    """Köprü protokolü isteği (docs/protocol.md): tek satır JSON olarak gönderilecek sözlük."""
    istek = {"token": str(token), "op": op}
    if op == "exec":
        istek["code"] = str(kod or "")
        istek["mode"] = "modify" if mod == "modify" else "read"
        istek["timeout"] = int(max(5, min(300, zaman_asimi)))
        istek["label"] = str(etiket)[:100]
    return istek


def onay_metni(uygulama_adi: str, kod: str, ozet: str = "") -> str:
    kod = str(kod or "")
    ilk = kod[:600]
    kalan = len(kod) - len(ilk)
    s = f"JARVIS, {uygulama_adi} içinde aşağıdaki kodu ÇALIŞTIRMAK istiyor. Kod açık dosyayı değiştirebilir.\n\n"
    if str(ozet or "").strip():
        s += f"Amaç: {str(ozet).strip()[:200]}\n\n"
    s += f"Kod (ilk 600 karakter):\n{ilk}"
    if kalan > 0:
        s += f"\n[... {kalan} karakter daha var]"
    s += "\n\nÇalıştırılsın mı?"
    return s


def oku_kodu_riskli_mi(kod: str):
    """Köprünün 'read' modu kodu engellemez; bu yüzden bariz yazma/dış etki belirtileri olan kod 'oku' ile gönderilmez. Sezgisel bir süzgeçtir."""
    low = str(kod or "").lower()
    for belirti in _OKU_RISKLERI:
        if belirti in low:
            return belirti
    return None


def token_yolu() -> Path:
    """omnibridge_core.home_dir(): OMNIBRIDGE_HOME ya da ~/.omnibridge; token dosyasının adı 'token'."""
    ev = os.environ.get("OMNIBRIDGE_HOME") or os.path.join(os.path.expanduser("~"), ".omnibridge")
    return Path(ev) / "token"


def token_oku():
    """Belirteci okur; yoksa None. Dosya oluşturulmaz (kurulum omnibridge install işidir)."""
    env = os.environ.get("OMNIBRIDGE_TOKEN")
    if env and env.strip():
        return env.strip()
    try:
        t = token_yolu().read_text("utf-8").strip()
        return t or None
    except (OSError, ValueError):
        return None


def birim_adi(kod) -> str:
    try:
        k = int(kod)
    except (TypeError, ValueError):
        return "okunamadı"
    return INSUNITS.get(k, f"bilinmeyen (INSUNITS {k})")


def birim_cumlesi(kod) -> str:
    ad = birim_adi(kod)
    if ad == "okunamadı":
        return "Çizim birimi okunamadı, ölçeği kullanıcıdan teyit et."
    if ad == "birimsiz":
        return "Çizim birimi tanımsız (INSUNITS 0); koordinatların mm mi m mi olduğunu kullanıcıdan teyit et."
    return f"Çizim birimi: {ad}."


def png_olustur(genislik: int, yukseklik: int, rgb: bytes) -> bytes:
    def parca(tur: bytes, veri: bytes) -> bytes:
        return struct.pack(">I", len(veri)) + tur + veri + struct.pack(">I", zlib.crc32(tur + veri) & 0xFFFFFFFF)

    adim = genislik * 3
    satirlar = bytearray()
    for y in range(yukseklik):
        satirlar.append(0)
        satirlar += rgb[y * adim:(y + 1) * adim]
    return b"\x89PNG\r\n\x1a\n" + parca(b"IHDR", struct.pack(">IIBBBBB", genislik, yukseklik, 8, 2, 0, 0, 0)) + parca(b"IDAT", zlib.compress(bytes(satirlar), 6)) + parca(b"IEND", b"")


def kopru_yanit_metni(yanit) -> str:
    if yanit is None:
        return "Köprü yanıt vermedi; uygulama meşgul olabilir ya da köprü bu isteği tanımadı."
    if not isinstance(yanit, dict):
        return "Köprüden anlaşılmayan bir yanıt geldi."
    if not yanit.get("ok"):
        hata = str(yanit.get("error") or "bilinmeyen hata")
        if "bad token" in hata:
            return "Köprü belirteci reddetti; token dosyası uygulamanın kullandığıyla uyuşmuyor. Köprüyü yeniden kurup uygulamayı yeniden başlat."
        return f"Uygulama hata verdi: {hata[:400]}"
    parcalar = []
    if yanit.get("result") is not None:
        try:
            parcalar.append("Sonuç: " + json.dumps(yanit.get("result"), ensure_ascii=False)[:1500])
        except (TypeError, ValueError):
            parcalar.append("Sonuç: " + str(yanit.get("result"))[:1500])
    if str(yanit.get("stdout") or "").strip():
        parcalar.append("Çıktı: " + str(yanit.get("stdout")).strip()[:1500])
    return " ".join(parcalar) if parcalar else "Tamamlandı, uygulama bir değer döndürmedi."


# --------------------------------------------------------------------------- onay kutusu ve soket (mock'lanır)
def _onay_sor(metin: str) -> bool:
    """Gerçek Windows MessageBox (Evet/Hayır, uyarı simgesi, en üstte). Windows dışında ya da hata olursa False."""
    if not _windows():
        return False
    try:
        import ctypes

        sonuc = ctypes.windll.user32.MessageBoxW(None, str(metin)[:1800], "JARVIS CAD onayı", 0x04 | 0x30 | 0x100 | 0x40000)
        return sonuc == 6
    except Exception:
        return False


def _kopru_gonder(port: int, istek: dict, zaman_asimi: float = 10.0):
    """127.0.0.1 soketine tek satır JSON gönderir, tek satır yanıt okur. Yanıt yoksa None."""
    import socket

    with socket.create_connection(("127.0.0.1", int(port)), timeout=zaman_asimi) as s:
        s.settimeout(zaman_asimi)
        s.sendall(json.dumps(istek).encode("utf-8") + b"\n")
        veri = b""
        while b"\n" not in veri:
            parca = s.recv(65536)
            if not parca:
                break
            veri += parca
            if len(veri) > 4 * 1024 * 1024:
                break
    satir = veri.split(b"\n", 1)[0]
    if not satir.strip():
        return None
    return json.loads(satir.decode("utf-8"))


def _kopru_bul(bilgi: dict, token: str, port=None):
    """Canlı köprü portunu bulur (ping). Dönüş: (port, ping_sonucu)."""
    taban = bilgi["port"]
    adaylar = [taban + i for i in range(KOPRU_PORT_ARALIGI)]
    if port is not None:
        if int(port) not in adaylar:
            raise _Hata(f"Port {taban} ile {taban + KOPRU_PORT_ARALIGI - 1} arasında olmalı.")
        adaylar = [int(port)]
    reddedildi = False
    for a in adaylar:
        try:
            y = _kopru_gonder(a, kopru_istegi_olustur(token, "ping"), 1.5)
        except (OSError, ValueError):
            continue
        if isinstance(y, dict) and y.get("ok"):
            return (a, y.get("result") or {})
        if isinstance(y, dict) and "bad token" in str(y.get("error")):
            reddedildi = True
    if reddedildi:
        raise _Hata(kopru_yanit_metni({"ok": False, "error": "bad token"}))
    raise _Hata(f"{bilgi['ad']} köprüsüne ulaşılamadı; uygulama kapalı ya da köprü kurulu değil. Kurulum için islem=rehber.")


def _kopru_calistir(kimlik: str, p: dict, mod: str) -> str:
    bilgi = UYGULAMALAR[kimlik]
    kod = p.get("kod")
    if not isinstance(kod, str) or not kod.strip():
        raise _Hata(f"{bilgi['ad']} için kod gerekli ({bilgi['dil']}). Kullanım için islem=rehber.")
    if len(kod) > MAX_KOD:
        raise _Hata(f"Kod en çok {MAX_KOD} karakter olabilir.")
    token = token_oku()
    if not token:
        return f"Köprü kurulu değil: {token_yolu()} dosyası okunamadı. Kurulum adımları için islem=rehber."
    if mod == "read":
        risk = oku_kodu_riskli_mi(kod)
        if risk:
            return f"Bu kod yazma ya da dış etki belirtisi içeriyor ('{risk}'); oku ile gönderilmedi. Değişiklik gerekiyorsa islem=degistir kullan, onay kutusu çıkar."
    port, _ping = _kopru_bul(bilgi, token, p.get("port"))
    if mod == "modify":
        if not _onay_sor(onay_metni(bilgi["ad"], kod, str(p.get("ozet") or ""))):
            return "Onaylanmadı; hiçbir şey gönderilmedi, uygulamada değişiklik yapılmadı."
    etiket = "JARVIS: " + (str(p.get("ozet") or "").strip() or "betik")
    istek = kopru_istegi_olustur(token, "exec", kod, mod, 120, etiket)
    yanit = _kopru_gonder(port, istek, 125.0)
    govde = kopru_yanit_metni(yanit)
    if mod == "modify" and isinstance(yanit, dict) and yanit.get("ok"):
        return f"{bilgi['ad']} içinde kod çalıştırıldı (geri alma adımı olarak kaydedildi, uygulamada geri alınabilir). {govde}"
    return govde


# --------------------------------------------------------------------------- COM (AutoCAD ve klonları)
_MESGUL = (-2147418111, -2147417846, -2147417836)  # CALL_REJECTED, SERVERCALL_RETRYLATER, RETRYLATER


def _mesgul_mu(exc) -> bool:
    kod = getattr(exc, "hresult", None)
    if kod is None and getattr(exc, "args", None):
        kod = exc.args[0]
    return kod in _MESGUL


def _dene(fn, toplam_sn: float = 30.0):
    """Uygulama 'yükleniyor/meşgul' derse (reddedilen çağrı hiç işlenmemiştir) kısa aralıklarla yeniden dener."""
    bitis = time.time() + toplam_sn
    while True:
        try:
            return fn()
        except Exception as exc:
            if _mesgul_mu(exc) and time.time() < bitis:
                time.sleep(0.4)
                continue
            raise


def _doubles(degerler):
    """AutoCAD COM'un beklediği çift dizisi."""
    import pythoncom
    from win32com.client import VARIANT

    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(v) for v in degerler])


def _com_baglan(kimlik: str):
    """(uygulama, belge) döndürür. Hata mesajları kullanıcıya okunur Türkçe."""
    bilgi = UYGULAMALAR[kimlik]
    try:
        import pythoncom
        import pywintypes
        import win32com.client
    except ImportError:
        raise _Hata("pywin32 paketi kurulu olmalı (pip install pywin32); AutoCAD'e bağlanılamadı.")
    app = None
    kayitli = False
    for progid in bilgi["progid"]:
        try:
            pywintypes.IID(progid)
        except Exception:
            continue
        kayitli = True
        try:
            app = _dene(lambda pid=progid: win32com.client.GetActiveObject(pid))
            break
        except Exception:
            continue
    if app is None:
        if not kayitli:
            raise _Hata(f"{bilgi['ad']} bu bilgisayarda kurulu görünmüyor ya da COM arayüzü yok (AutoCAD LT'de COM yoktur).")
        raise _Hata(f"{bilgi['ad']} çalışmıyor ya da yanıt vermiyor. Uygulamayı açıp bir çizim aç, sonra tekrar iste.")
    try:
        doc = _dene(lambda: app.ActiveDocument)
    except Exception:
        doc = None
    if doc is None:
        raise _Hata(f"{bilgi['ad']} açık ama açık bir çizim yok; bir çizim aç.")
    return app, doc


def _dene_oku(getter, varsayilan=None):
    try:
        return _dene(getter, 10.0)
    except Exception:
        return varsayilan


def _insunits(doc):
    return _dene_oku(lambda: doc.GetVariable("INSUNITS"))


def _katman_adlari(doc, sinir: int = 5000):
    adlar = []
    n = _dene(lambda: doc.Layers.Count)
    for i in range(min(int(n), sinir)):
        adlar.append(str(_dene(lambda i=i: doc.Layers.Item(i).Name)))
    return adlar


def _katman_hazirla(doc, ad, renk):
    """Katmanı oluşturur (varsa aynısını döndürür); renk verilmişse katmana uygular."""
    k = _dene(lambda: doc.Layers.Add(ad))
    if renk is not None:
        _dene(lambda: setattr(k, "color", int(renk)))
    return k


def _varlik_ayarla(v, katman, renk):
    if katman:
        _dene(lambda: setattr(v, "Layer", katman))
    if renk is not None:
        _dene(lambda: setattr(v, "color", int(renk)))


def _uygula(doc, ms, plan: dict) -> int:
    """Plan öğelerini çizer; çizilen varlık sayısını döndürür. Hata olursa _YarimKaldi fırlatır."""
    katman, renk = plan["katman"], plan["renk"]
    cizilen = 0
    try:
        if katman:
            _katman_hazirla(doc, katman, renk if plan["eylem"] == "katman_olustur" else None)
        for o in plan["ogeler"]:
            t = o[0]
            if t == "cizgi":
                v = _dene(lambda: ms.AddLine(_doubles(o[1]), _doubles(o[2])))
            elif t == "lwpoly":
                duz = [c for q in o[1] for c in q]
                v = _dene(lambda: ms.AddLightWeightPolyline(_doubles(duz)))
                _dene(lambda: setattr(v, "Closed", bool(o[2])))
                if o[3]:
                    _dene(lambda: setattr(v, "Elevation", float(o[3])))
            elif t == "poly3d":
                duz = [c for q in o[1] for c in q]
                v = _dene(lambda: ms.Add3DPoly(_doubles(duz)))
                if o[2]:
                    _dene(lambda: setattr(v, "Closed", True))
            elif t == "daire":
                v = _dene(lambda: ms.AddCircle(_doubles(o[1]), float(o[2])))
            elif t == "yay":
                v = _dene(lambda: ms.AddArc(_doubles(o[1]), float(o[2]), float(o[3]), float(o[4])))
            elif t == "metin":
                v = _dene(lambda: ms.AddText(o[1], _doubles(o[2]), float(o[3])))
            else:
                continue
            _varlik_ayarla(v, katman, renk if plan["eylem"] != "katman_olustur" else None)
            cizilen += 1
    except Exception as exc:
        raise _YarimKaldi(cizilen, exc)
    return cizilen


class _YarimKaldi(Exception):
    def __init__(self, cizilen, neden):
        Exception.__init__(self, str(neden))
        self.cizilen = cizilen
        self.neden = neden


def autocad_degistir(kimlik: str, eylem: str, p: dict) -> str:
    plan = plan_olustur(eylem, p)  # önce doğrula: COM'a hiç dokunmadan reddedilebilir
    app, doc = _com_baglan(kimlik)
    ms = _dene(lambda: doc.ModelSpace)
    ad = UYGULAMALAR[kimlik]["ad"]
    birim = birim_cumlesi(_insunits(doc))
    once = _dene_oku(lambda: int(ms.Count))
    geri_alma = False
    try:
        _dene(doc.StartUndoMark, 10.0)
        geri_alma = True
    except Exception:
        geri_alma = False
    hata = None
    cizilen = 0
    try:
        cizilen = _uygula(doc, ms, plan)
    except _YarimKaldi as y:
        hata = y
        cizilen = y.cizilen
    finally:
        if geri_alma:
            try:
                _dene(doc.EndUndoMark, 10.0)
            except Exception:
                pass
    sonra = _dene_oku(lambda: int(ms.Count))
    ek = (" " + plan["katman_notu"]) if plan["katman_notu"] else ""
    undo = " Tüm işlem tek geri alma adımıdır (Ctrl+Z)." if geri_alma else " Geri alma grubu kurulamadı; geri almak için Ctrl+Z birden çok kez gerekebilir."
    if hata is not None:
        return f"Çizim yarıda kaldı: {cizilen} varlık çizildikten sonra hata: {type(hata.neden).__name__}. {birim}{undo}{ek}"
    if eylem == "katman_olustur":
        var = plan["katman"] in _dene_oku(lambda: _katman_adlari(doc), [])
        if var:
            return f"Tamamlandı: {plan['katman']} katmanı hazır{(', renk ' + str(plan['renk'])) if plan['renk'] else ''}. {birim}{ek}"
        return f"Doğrulanamadı: {plan['katman']} katmanı oluşturuldu mu okunamadı. {birim}{ek}"
    if once is None or sonra is None:
        return f"Doğrulanamadı: çizim sonrası varlık sayısı okunamadı; {plan['adet']} varlık gönderildi. {birim}{undo}{ek}"
    eklenen = sonra - once
    uyari = "" if eklenen == plan["adet"] else f" Dikkat: {plan['adet']} varlık planlandı, sayım farkı {eklenen}."
    kt = f" Katman: {plan['katman']}." if plan["katman"] else ""
    return f"Tamamlandı: {eklenen} varlık eklendi, çizimde toplam {sonra}. {ad} model uzayına çizildi.{kt} {birim}{uyari}{undo}{ek}"


def _nesne_ozeti(v, ad_tr: str):
    """Tek varlık için (özet cümle, uzunluk, alan)."""
    on = str(_dene_oku(lambda: v.ObjectName, "") or "")
    low = on.lower()
    katman = _dene_oku(lambda: v.Layer, "?")
    uz = alan = None
    if "acdbline" in low:
        uz = _dene_oku(lambda: float(v.Length))
        tur = "çizgi"
    elif "polyline" in low:
        uz = _dene_oku(lambda: float(v.Length))
        kapali = _dene_oku(lambda: bool(v.Closed), False)
        alan = _dene_oku(lambda: float(v.Area)) if kapali else None
        tur = "kapalı polyline" if kapali else "polyline"
    elif "acdbcircle" in low:
        uz = _dene_oku(lambda: float(v.Circumference))
        alan = _dene_oku(lambda: float(v.Area))
        tur = "daire"
    elif "acdbarc" in low:
        uz = _dene_oku(lambda: float(v.ArcLength))
        tur = "yay"
    elif "text" in low:
        tur = "metin"
    elif "blockreference" in low:
        tur = "blok"
    else:
        tur = on[4:] if on.lower().startswith("acdb") else (on or "bilinmeyen")
    s = f"{tur}, katman {katman}"
    if uz is not None:
        s += f", uzunluk {_f(uz)}"
    if alan is not None:
        s += f", alan {_f(alan)}"
    if tur == "metin":
        s += f", yazı {str(_dene_oku(lambda: v.TextString, ''))[:40]}"
    return (s, uz, alan)


def autocad_oku(kimlik: str, eylem: str, p: dict) -> str:
    app, doc = _com_baglan(kimlik)
    ms = _dene(lambda: doc.ModelSpace)
    ad = UYGULAMALAR[kimlik]["ad"]
    birim = birim_cumlesi(_insunits(doc))
    belge = _dene_oku(lambda: str(doc.Name), "adsız")
    toplam = _dene_oku(lambda: int(ms.Count))
    if toplam is None:
        raise _Hata("Doğrulanamadı: varlık sayısı okunamadı; AutoCAD meşgul olabilir (açık bir pencere ya da komut varsa Esc'ye bas).")
    if eylem == "ozet_oku":
        katmanlar = _dene_oku(lambda: _katman_adlari(doc), [])
        sayim = {}
        taranan = min(toplam, TARAMA_SINIRI)
        for i in range(taranan):
            on = _dene_oku(lambda i=i: str(ms.Item(i).ObjectName), "?")
            on = on[4:] if on.lower().startswith("acdb") else on
            sayim[on] = sayim.get(on, 0) + 1
        s = f"Çizim: {belge}. Model uzayında {toplam} varlık, {len(katmanlar)} katman var. {birim}"
        if sayim:
            en = sorted(sayim.items(), key=lambda kv: -kv[1])[:8]
            s += " Türler: " + ", ".join(f"{n} adet {t}" for t, n in en) + "."
        if taranan < toplam:
            s += f" Yalnız ilk {taranan} varlık sayıldı."
        if katmanlar:
            s += " Katmanlar: " + ", ".join(katmanlar[:30]) + ("." if len(katmanlar) <= 30 else f" ve {len(katmanlar) - 30} katman daha.")
        return s
    tur = str(p.get("tur") or "").strip().lower()
    anahtarlar = TUR_SUZGEC.get(tur) or ((tur.replace(" ", ""),) if tur else ())
    katman_s = katman_temizle(p.get("katman"))[0].lower() if str(p.get("katman") or "").strip() else ""
    sinir = int(sayi_oku(p.get("liste_sayisi"), "Liste sayısı", zorunlu=False, varsayilan=10, alt=1, ust=200))
    eslesen = []
    taranan = min(toplam, TARAMA_SINIRI)
    for i in range(taranan):
        v = _dene_oku(lambda i=i: ms.Item(i))
        if v is None:
            continue
        on = str(_dene_oku(lambda: v.ObjectName, "") or "").lower()
        if anahtarlar and not any(a in on for a in anahtarlar):
            continue
        if katman_s and str(_dene_oku(lambda: v.Layer, "")).lower() != katman_s:
            continue
        eslesen.append(v)
        if len(eslesen) >= 200:
            break
    satirlar, top_uz, top_alan = [], 0.0, 0.0
    for sira, v in enumerate(eslesen, 1):
        ozet, uz, alan = _nesne_ozeti(v, tur)
        top_uz += uz or 0.0
        top_alan += alan or 0.0
        if sira <= sinir:
            satirlar.append(f"{sira}: {ozet}")
    s = f"{len(eslesen)} varlık bulundu{' (en çok 200 gösterilir, daha fazlası olabilir)' if len(eslesen) >= 200 else ''}. {birim}"
    if eslesen:
        s += f" Toplam uzunluk {_f(top_uz)}, toplam alan {_f(top_alan)}."
        s += " " + "; ".join(satirlar) + "."
        if len(eslesen) > sinir:
            s += f" İlk {sinir} tanesi sayıldı."
    if taranan < toplam:
        s += f" Yalnız ilk {taranan} varlık tarandı."
    return s


# --------------------------------------------------------------------------- pencere görüntüsü
def _surec_idleri(surecler):
    import subprocess

    cikti = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.decode("mbcs", "replace")
    aranan = {s.lower() for s in surecler}
    bulunan = set()
    for satir in cikti.splitlines():
        h = [c.strip('"') for c in satir.split('","')]
        if len(h) > 1 and h[0].lower() in aranan:
            try:
                bulunan.add(int(h[1]))
            except ValueError:
                pass
    return bulunan


def _pencere_png(surecler, en_genislik: int = 1600, en_yukseklik: int = 1000) -> bytes:
    """Uygulamanın en büyük görünür penceresini PrintWindow ile yakalar (omnibridge wincapture.py uyarlaması)."""
    if not _windows():
        raise _Hata("Bu özellik yalnız Windows'ta çalışır.")
    import ctypes
    from ctypes import wintypes

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    for ad, rt, at in (
        ("GetDC", wintypes.HDC, [wintypes.HWND]), ("ReleaseDC", ctypes.c_int, [wintypes.HWND, wintypes.HDC]),
        ("PrintWindow", wintypes.BOOL, [wintypes.HWND, wintypes.HDC, wintypes.UINT]),
        ("GetWindowRect", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]),
        ("IsWindowVisible", wintypes.BOOL, [wintypes.HWND]), ("IsIconic", wintypes.BOOL, [wintypes.HWND]),
        ("GetWindow", wintypes.HWND, [wintypes.HWND, wintypes.UINT]),
        ("GetWindowThreadProcessId", wintypes.DWORD, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
    ):
        f = getattr(user32, ad)
        f.restype, f.argtypes = rt, at
    for ad, rt, at in (
        ("CreateCompatibleDC", wintypes.HDC, [wintypes.HDC]),
        ("CreateCompatibleBitmap", wintypes.HBITMAP, [wintypes.HDC, ctypes.c_int, ctypes.c_int]),
        ("SelectObject", wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]), ("DeleteObject", wintypes.BOOL, [wintypes.HGDIOBJ]),
        ("DeleteDC", wintypes.BOOL, [wintypes.HDC]), ("SetStretchBltMode", ctypes.c_int, [wintypes.HDC, ctypes.c_int]),
        ("StretchBlt", wintypes.BOOL, [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.DWORD]),
        ("GetDIBits", ctypes.c_int, [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]),
    ):
        f = getattr(gdi32, ad)
        f.restype, f.argtypes = rt, at
    pids = _surec_idleri(surecler)
    if not pids:
        raise _Hata("Uygulama çalışmıyor.")
    en = {"hwnd": None, "alan": 0, "kucuk": False}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def gez(hwnd, _lp):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in pids or not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):
            return True
        if user32.IsIconic(hwnd):
            en["kucuk"] = True
            return True
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        alan = max(0, r.right - r.left) * max(0, r.bottom - r.top)
        if alan > en["alan"]:
            en.update(hwnd=hwnd, alan=alan)
        return True

    user32.EnumWindows(gez, 0)
    hwnd = en["hwnd"]
    if not hwnd:
        raise _Hata("Uygulamanın penceresi simge durumunda; öne getirip tekrar iste." if en["kucuk"] else "Uygulamanın görünür penceresi yok.")
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0:
        raise _Hata("Pencerenin boyutu yok.")
    olcek = min(1.0, en_genislik / w, en_yukseklik / h)
    ow, oh = max(1, int(w * olcek)), max(1, int(h * olcek))
    ekran = user32.GetDC(None)
    dc1, bm1 = gdi32.CreateCompatibleDC(ekran), gdi32.CreateCompatibleBitmap(ekran, w, h)
    dc2, bm2 = gdi32.CreateCompatibleDC(ekran), gdi32.CreateCompatibleBitmap(ekran, ow, oh)
    try:
        eski1 = gdi32.SelectObject(dc1, bm1)
        if not user32.PrintWindow(hwnd, dc1, 2):
            raise _Hata("Windows pencereyi yakalamayı reddetti.")
        eski2 = gdi32.SelectObject(dc2, bm2)
        gdi32.SetStretchBltMode(dc2, 4)
        gdi32.StretchBlt(dc2, 0, 0, ow, oh, dc1, 0, 0, w, h, 0x00CC0020)
        gdi32.SelectObject(dc2, eski2)
        gdi32.SelectObject(dc1, eski1)
        baslik = struct.pack("<IiiHHIIiiII", 40, ow, -oh, 1, 32, 0, 0, 0, 0, 0, 0)
        bilgi = ctypes.create_string_buffer(baslik, 52)
        piksel = ctypes.create_string_buffer(ow * oh * 4)
        if not gdi32.GetDIBits(dc2, bm2, 0, oh, piksel, bilgi, 0):
            raise _Hata("Yakalanan görüntü okunamadı.")
    finally:
        gdi32.DeleteObject(bm1)
        gdi32.DeleteObject(bm2)
        gdi32.DeleteDC(dc1)
        gdi32.DeleteDC(dc2)
        user32.ReleaseDC(None, ekran)
    bgra = piksel.raw
    rgb = bytearray(ow * oh * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    return png_olustur(ow, oh, bytes(rgb))


def ekran_goruntusu(kimlik: str) -> str:
    bilgi = UYGULAMALAR[kimlik]
    png = _pencere_png(bilgi["surec"])
    klasor = Path(DATA_DIR) / "cad_ekran"
    klasor.mkdir(parents=True, exist_ok=True)
    yol = klasor / f"{kimlik}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    yol.write_bytes(png)
    return f"{bilgi['ad']} penceresinin görüntüsü kaydedildi: {yol}"


# --------------------------------------------------------------------------- listeleme ve rehber
def _com_var_mi(bilgi) -> str:
    try:
        import pywintypes
        import win32com.client
    except ImportError:
        return "pywin32 yok"
    kayitli = False
    for progid in bilgi["progid"]:
        try:
            pywintypes.IID(progid)
        except Exception:
            continue
        kayitli = True
        try:
            win32com.client.GetActiveObject(progid)
            return "açık, ulaşılabilir"
        except Exception:
            continue
    return "kurulu ama kapalı" if kayitli else "kurulu değil"


def uygulamalar_listesi() -> str:
    satirlar = []
    token = token_oku()
    for kimlik, b in UYGULAMALAR.items():
        if b["tur"] == "com":
            durum = _com_var_mi(b)
            if durum == "kurulu değil":
                continue
            satirlar.append(f"{b['ad']}: {durum} (doğrudan çizim işlemleri)")
        else:
            if not token:
                continue
            try:
                port, _ = _kopru_bul(b, token)
                satirlar.append(f"{b['ad']}: köprü açık, port {port} (kod ile)")
            except _Hata:
                continue
    if not satirlar:
        ek = "" if token else " Köprü belirteci bulunamadı, köprülü uygulamalar aranmadı."
        return f"Ulaşılabilir CAD uygulaması bulunamadı. AutoCAD için uygulamayı aç.{ek}"
    return "Ulaşılabilir uygulamalar. " + "; ".join(satirlar) + "."


_KURULUM = (
    "Köprü kurulumu bu eklentide yok, bir kez elle yapılır. "
    "Bir: omnibridge-mcp paketini kur (uv tool install git+https://github.com/ayoubmep/omnibridge-mcp ya da depoyu indirip pip install -e .). "
    "İki: komut satırında 'omnibridge install {kimlik}' çalıştır. "
    "Üç: uygulamayı yeniden başlat (Blender'da Tercihler, Eklentiler'den OmniBridge eklentisini aç). "
    "Dört: köprü ~/.omnibridge/token dosyasındaki belirteci kullanır; JARVIS bu dosyayı okur. "
    "Sonra islem=uygulamalar ile köprünün açık olduğunu doğrula."
)


def rehber_metni(kimlik) -> str:
    if kimlik is None or UYGULAMALAR[kimlik]["tur"] == "com":
        ad = UYGULAMALAR[kimlik]["ad"] if kimlik else "AutoCAD"
        return (
            f"{ad} için kurulum gerekmez: uygulamayı aç, bir çizim aç, pywin32 paketi kurulu olsun (AutoCAD LT'de COM yoktur). "
            "Önce islem=oku ile eylem=ozet_oku çağır; çizim birimini (milimetre, metre vb.) söyler, birimi varsayma ve gerekirse kullanıcıya sor. "
            "Çizmek için islem=degistir ile eylem şunlardan biri: katman_olustur, cizgi, polyline, daire, yay, metin, dikdortgen, boru_hatti. "
            "Tek çizgi için islem=cizgi_ciz ile x1, y1, x2, y2 yeterli. "
            "Noktalar 'x,y; x,y' biçiminde, ondalık ayırıcı nokta. Katman adında harf, rakam, alt çizgi, tire, dolar kullan. "
            "Tek çağrıda en çok 500 varlık. Silme, kaydetme, kapatma, PURGE ve komut satırı yok. "
            "Her çizim tek geri alma adımıdır (Ctrl+Z), sonuçta eklenen varlık sayısı geri okunarak doğrulanır. "
            "islem=ekran_goruntusu çizimin penceresini PNG olarak kaydeder."
        )
    b = UYGULAMALAR[kimlik]
    return (
        f"{b['ad']} köprü ile çalışır; betik dili {b['dil']}. kod parametresine betiği yaz; sonuç için 'result' değişkenini ata ya da son satıra bir ifade koy. "
        "islem=oku ile gönderilen kod yazma ya da dış etki içeremez; islem=degistir ile gönderilen kod için ekranda Evet/Hayır onay kutusu çıkar ve ilk 600 karakteri gösterilir, onay yoksa hiçbir şey gönderilmez. "
        + _KURULUM.replace("{kimlik}", kimlik)
    )


# --------------------------------------------------------------------------- giriş noktası
def _yalnizca_windows() -> str:
    return "Bu özellik yalnız Windows'ta çalışır."


def run(parameters, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        if islem not in ISLEMLER:
            return "Geçerli bir işlem belirlenemedi. İşlemler: uygulamalar, rehber, oku, degistir, ekran_goruntusu, cizgi_ciz."
        kimlik = uygulama_coz(p.get("uygulama"))
        if kimlik is None:
            return "Bu uygulama desteklenmiyor. Desteklenenler: " + ", ".join(b["ad"] for b in UYGULAMALAR.values()) + "."
        if islem == "rehber":
            return rehber_metni(kimlik if p.get("uygulama") else None)
        if not _windows():
            return _yalnizca_windows()
        b = UYGULAMALAR[kimlik]
        eylem = str(p.get("eylem") or "").strip().lower()
        if islem == "uygulamalar":
            return uygulamalar_listesi()
        if islem == "ekran_goruntusu":
            return ekran_goruntusu(kimlik)
        if islem == "cizgi_ciz":
            if b["tur"] != "com":
                return f"cizgi_ciz yalnız AutoCAD ve uyumlu CAD uygulamalarında çalışır; {b['ad']} için kod kullan."
            q = dict(p)
            q.pop("noktalar", None)
            return autocad_degistir(kimlik, "cizgi", q)
        if islem == "oku":
            if b["tur"] == "com":
                eylem = eylem or "ozet_oku"
                if eylem not in OKUMA_EYLEMLERI:
                    return "oku için eylem ozet_oku ya da varliklari_oku olmalı; çizmek için islem=degistir kullan."
                return autocad_oku(kimlik, eylem, p)
            return _kopru_calistir(kimlik, p, "read")
        # degistir
        if b["tur"] == "com":
            if p.get("kod"):
                return "AutoCAD'de kod çalıştırılmaz; sabit çizim eylemlerinden birini kullan. Eylemler: " + ", ".join(CIZIM_EYLEMLERI) + "."
            if eylem not in CIZIM_EYLEMLERI:
                return "degistir için eylem şunlardan biri olmalı: " + ", ".join(CIZIM_EYLEMLERI) + "."
            return autocad_degistir(kimlik, eylem, p)
        return _kopru_calistir(kimlik, p, "modify")
    except _Hata as exc:
        return str(exc) if str(exc).endswith((".", "!", "?")) else str(exc) + "."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
