"""SQLite veritabanı yardımcısı: şema, salt okunur sorgu, onaylı yazma, tablo oluşturma, CSV içe/dışa aktarma (S080)."""

from __future__ import annotations

import csv
import json
import re
import sqlite3
from pathlib import Path

PLUGIN = {
    "name": "sql_veritabani",
    "description": (
        "SQLite veritabanı dosyalarıyla çalışır (veritabani yolu gerekli). islem=sema: tablolar, sütunlar ve satır sayıları. "
        "islem=sorgu: tek bir SELECT (ya da WITH/PRAGMA okuma) sorgusu çalıştırır; veritabanı salt okunur açılır, en çok satir (varsayılan 50, en çok 500) gösterilir. "
        "islem=calistir: tek bir yazma komutu (INSERT, UPDATE, DELETE, CREATE, ALTER, DROP) çalıştırır; onay true verilmedikçe yalnız ne yapılacağını söyler. "
        "islem=tablo_olustur: tablo adı ve sutunlar (ör. 'ad TEXT, fiyat REAL') ile tablo açar; veritabanı yoksa olusturma true ile oluşturulur. "
        "islem=csv_ice_aktar: csv dosyasını tabloya aktarır (ilk satır başlık; tablo yoksa metin sütunlarıyla oluşturulur; ayirici ; , veya sekme otomatik). "
        "islem=csv_disa_aktar: sorgu sonucunu ya da tabloyu csv dosyasına yazar (var olanın üzerine yazmaz, uzerine_yaz true gerekir). "
        "Sorgularda değerleri parametre olarak ver (parametreler listesi, ? işaretleri için); tek komut kabul edilir. "
        "Örnekler: 'urunler.db şemasını göster', 'toplam satışı tablodan sorgula', 'fiyat.csv dosyasını malzeme tablosuna aktar', 'şu satırı sil onaylıyorum'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["sema", "sorgu", "calistir", "tablo_olustur", "csv_ice_aktar", "csv_disa_aktar"], "description": "Yapılacak işlem."},
            "veritabani": {"type": "string", "description": "SQLite dosya yolu."},
            "sql": {"type": "string", "description": "Tek SQL komutu."},
            "parametreler": {"type": "array", "description": "SQL içindeki ? işaretleri için değerler.", "items": {"type": ["string", "number", "null"]}},
            "tablo": {"type": "string", "description": "Tablo adı."},
            "sutunlar": {"type": "string", "description": "tablo_olustur için sütun tanımları."},
            "csv": {"type": "string", "description": "CSV dosya yolu (içe aktarma kaynağı ya da dışa aktarma hedefi)."},
            "satir": {"type": "number", "description": "Gösterilecek en çok satır."},
            "onay": {"type": "boolean", "description": "calistir için onay."},
            "olusturma": {"type": "boolean", "description": "Veritabanı yoksa oluştur."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan csv dosyasının üzerine yaz."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_AD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_OKU = ("select", "with", "pragma", "explain")
_YAZ = ("insert", "update", "delete", "create", "alter", "drop", "replace")


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _ad(v, ne="Ad") -> str:
    s = str(v or "").strip()
    if not _AD.fullmatch(s):
        raise _Hata(f"{ne} harf, rakam ve alt çizgiden oluşmalı ve harfle başlamalı; işlem yapılmadı.")
    return s


def _yol(p: dict, var_olmali=True) -> Path:
    s = str(p.get("veritabani") or "").strip()
    if not s:
        raise _Hata("Veritabanı yolu (veritabani) gerekli; işlem yapılmadı.")
    d = Path(s).expanduser()
    if var_olmali and not d.is_file():
        raise _Hata("Veritabanı dosyası bulunamadı; işlem yapılmadı.")
    return d


def _baglan(d: Path, salt_okunur: bool):
    if salt_okunur:
        return sqlite3.connect(f"{d.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
    return sqlite3.connect(str(d), timeout=10)


def _tek(sql: str) -> str:
    s = str(sql or "").strip().rstrip(";").strip()
    if not s:
        raise _Hata("SQL komutu (sql) gerekli; işlem yapılmadı.")
    if ";" in re.sub(r"'[^']*'|\"[^\"]*\"", "", s) or "--" in s or "/*" in s:
        raise _Hata("Yalnız tek bir SQL komutu ve yorumsuz metin kabul edilir; işlem yapılmadı.")
    return s


def _prm(p: dict):
    v = p.get("parametreler")
    if v in (None, ""):
        return []
    if not isinstance(v, list):
        raise _Hata("parametreler bir liste olmalı; işlem yapılmadı.")
    return v


def _h(v, n=60) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bytes):
        return f"<{len(v)} bayt>"
    if isinstance(v, float):
        return f"{v:g}".replace(".", ",")
    return re.sub(r"[|#*\t\r\n]+", " ", str(v))[:n]


def _sema(p: dict) -> str:
    d = _yol(p)
    with _baglan(d, True) as c:
        tablolar = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        if not tablolar:
            return "Veritabanında tablo yok."
        sat = []
        for t in tablolar:
            kol = c.execute(f'PRAGMA table_info("{t}")').fetchall()
            try:
                n = c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            except sqlite3.Error:
                n = "?"
            sat.append(f"{t} ({n} satır): " + ", ".join(f"{k[1]} {k[2] or 'ANY'}" + (" PK" if k[5] else "") for k in kol))
    return f"{len(tablolar)} tablo/görünüm:\n" + "\n".join(sat)


def _sorgu_sonuc(c, sql, prm, n):
    cur = c.execute(sql, prm)
    basl = [x[0] for x in cur.description] if cur.description else []
    satirlar = cur.fetchmany(n + 1)
    return basl, satirlar


def _sorgu(p: dict) -> str:
    d = _yol(p)
    sql = _tek(p.get("sql"))
    if not sql.lower().startswith(_OKU):
        raise _Hata("sorgu yalnız SELECT, WITH, PRAGMA ya da EXPLAIN kabul eder; yazma için islem=calistir kullan. İşlem yapılmadı.")
    n = 50
    if p.get("satir") not in (None, ""):
        try:
            n = max(1, min(500, int(float(str(p["satir"]).replace(",", ".")))))
        except ValueError:
            raise _Hata("Satır sayı olmalı; işlem yapılmadı.")
    with _baglan(d, True) as c:
        basl, rows = _sorgu_sonuc(c, sql, _prm(p), n)
    if not basl:
        return "Sorgu sonuç döndürmedi."
    fazla = len(rows) > n
    rows = rows[:n]
    if not rows:
        return "Sonuç yok (0 satır). Sütunlar: " + ", ".join(basl)
    govde = "\n".join(" ; ".join(_h(v) for v in r) for r in rows)
    return f"{len(rows)} satır" + (f" (daha fazlası var, ilk {n} gösterildi)" if fazla else "") + f"\nSütunlar: {' ; '.join(basl)}\n{govde}"


def _calistir(p: dict) -> str:
    d = _yol(p)
    sql = _tek(p.get("sql"))
    if not sql.lower().startswith(_YAZ):
        raise _Hata("calistir yalnız yazma komutlarını (INSERT, UPDATE, DELETE, CREATE, ALTER, DROP) kabul eder; okuma için islem=sorgu. İşlem yapılmadı.")
    risk = sql.lower().startswith(("drop", "delete", "update")) 
    if not _bool(p.get("onay")):
        ek = " Bu komut veri siler/değiştirir; önce veritabanının yedeğini almanı öneririm." if risk else ""
        return f"Önizleme (çalıştırılmadı): {sql[:200]}. Onaylıyorsan onay true ile tekrar iste.{ek}"
    c = _baglan(d, False)
    try:
        cur = c.execute(sql, _prm(p))
        n = cur.rowcount
        c.commit()
    finally:
        c.close()
    return f"Komut çalıştı" + (f", {n} satır etkilendi." if n is not None and n >= 0 else ".")


def _tablo_olustur(p: dict) -> str:
    d = _yol(p, var_olmali=False)
    if not d.is_file() and not _bool(p.get("olusturma")):
        raise _Hata("Veritabanı dosyası yok; oluşturmak için olusturma true ver; işlem yapılmadı.")
    t = _ad(p.get("tablo"), "Tablo adı")
    kol = str(p.get("sutunlar") or "").strip()
    if not kol or not re.fullmatch(r"[A-Za-z0-9_ ,()]+", kol):
        raise _Hata("Sütunlar (ör. 'ad TEXT, fiyat REAL') yalnız harf, rakam, boşluk, virgül ve parantez içermeli; işlem yapılmadı.")
    c = _baglan(d, False)
    try:
        c.execute(f'CREATE TABLE "{t}" ({kol})')
        c.commit()
    except sqlite3.OperationalError as e:
        raise _Hata("Tablo oluşturulamadı: " + _h(e, 100))
    finally:
        c.close()
    return f"{t} tablosu oluşturuldu."


def _csv_oku(yol: Path):
    ham = yol.read_bytes()
    for kod in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            metin = ham.decode(kod)
            break
        except UnicodeDecodeError:
            continue
    ilk = metin.splitlines()[0] if metin.strip() else ""
    ay = max([";", ",", "\t"], key=ilk.count)
    return list(csv.reader(metin.splitlines(), delimiter=ay))


def _ice(p: dict) -> str:
    d = _yol(p, var_olmali=False)
    k = Path(str(p.get("csv") or "").strip()).expanduser()
    if not str(p.get("csv") or "").strip() or not k.is_file():
        raise _Hata("CSV dosyası (csv) bulunamadı; işlem yapılmadı.")
    if not d.is_file() and not _bool(p.get("olusturma")):
        raise _Hata("Veritabanı dosyası yok; oluşturmak için olusturma true ver; işlem yapılmadı.")
    t = _ad(p.get("tablo"), "Tablo adı")
    satirlar = _csv_oku(k)
    if len(satirlar) < 2:
        raise _Hata("CSV başlık dışında veri içermiyor; işlem yapılmadı.")
    bas = []
    for i, b in enumerate(satirlar[0]):
        b = re.sub(r"\W+", "_", b.strip(), flags=re.U).strip("_") or f"sutun{i + 1}"
        if not b[0].isalpha() and b[0] != "_":
            b = "s_" + b
        while b.lower() in [x.lower() for x in bas]:
            b += "_2"
        bas.append(b)
    veri = [r + [""] * (len(bas) - len(r)) if len(r) < len(bas) else r[:len(bas)] for r in satirlar[1:] if any(x.strip() for x in r)]
    c = _baglan(d, False)
    try:
        var = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
        if not var:
            c.execute(f'CREATE TABLE "{t}" (' + ", ".join(f'"{b}" TEXT' for b in bas) + ")")
        else:
            mevcut = [r[1] for r in c.execute(f'PRAGMA table_info("{t}")')]
            if len(mevcut) != len(bas):
                raise _Hata(f"Tablodaki sütun sayısı ({len(mevcut)}) CSV ile ({len(bas)}) uyuşmuyor; işlem yapılmadı.")
        c.executemany(f'INSERT INTO "{t}" VALUES (' + ",".join("?" * len(bas)) + ")", veri)
        c.commit()
    finally:
        c.close()
    return f"{len(veri)} satır {t} tablosuna aktarıldı ({'var olan tabloya eklendi' if var else 'yeni tablo, tüm sütunlar metin'}). Sütunlar: {', '.join(bas)}."


def _disa(p: dict) -> str:
    d = _yol(p)
    hedef = str(p.get("csv") or "").strip()
    if not hedef:
        raise _Hata("Hedef CSV yolu (csv) gerekli; işlem yapılmadı.")
    h = Path(hedef).expanduser()
    if h.exists() and not _bool(p.get("uzerine_yaz")):
        raise _Hata("Hedef CSV zaten var; üzerine yazmak için uzerine_yaz true ver; işlem yapılmadı.")
    if p.get("sql"):
        sql = _tek(p["sql"])
        if not sql.lower().startswith(("select", "with")):
            raise _Hata("Dışa aktarma için SELECT sorgusu gerekir; işlem yapılmadı.")
    else:
        sql = f'SELECT * FROM "{_ad(p.get("tablo"), "Tablo adı")}"'
    with _baglan(d, True) as c:
        cur = c.execute(sql, _prm(p))
        basl = [x[0] for x in cur.description]
        rows = cur.fetchall()
    with open(h, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(basl)
        w.writerows(rows)
    return f"{len(rows)} satır CSV dosyasına yazıldı (ayırıcı ;, Excel uyumlu UTF-8)."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"sema": _sema, "sorgu": _sorgu, "calistir": _calistir, "tablo_olustur": _tablo_olustur, "csv_ice_aktar": _ice, "csv_disa_aktar": _disa}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: sema, sorgu, calistir, tablo_olustur, csv_ice_aktar, csv_disa_aktar."
        return fn(p)
    except _Hata as e:
        return str(e)
    except sqlite3.Error as e:
        return "Veritabanı hatası: " + _h(e, 150)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
