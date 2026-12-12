"""Çok sayfalı statik web sitesi üretici: sayfalar, menü, stil, iletişim formu, bağlantı doğrulama, yerel önizleme komutu (S088)."""

from __future__ import annotations

import html
import json
import os
import re
from pathlib import Path

PLUGIN = {
    "name": "web_sitesi_olusturma",
    "description": (
        "Çok sayfalı, bağımlılıksız statik web sitesi üretir (HTML + tek CSS dosyası, JavaScript yok). islem=olustur: klasor (yoksa oluşturulur, içinde site dosyaları yazılır), site_adi, sayfalar [{ad, baslik, icerik}] ile siteyi yazar. "
        "icerik basit biçim kullanır: '# ' başlık, '## ' alt başlık, '- ' madde, boş satırla ayrılmış paragraf; [yazı](adres) bağlantı; **kalın**. HTML etiketleri kaçırılır (güvenli). İlk sayfa index.html olur. "
        "form: {sayfa, eylem, alanlar:[{ad, etiket, tur(text/email/textarea)}]} ile iletişim formu eklenir; eylem verilmezse form yalnız görünür ve gönderim yapmaz (bir form servisi adresi ya da mailto:adres girmelisin). "
        "renk (ana renk #rrggbb), koyu (koyu tema true), dil (varsayılan tr), alt_metin ile görünüm ayarlanır. Var olan dosyaların üzerine yazılmaz (uzerine_yaz true gerekir). "
        "islem=dogrula: klasördeki HTML dosyalarında iç bağlantıların, stil dosyasının ve resimlerin var olup olmadığını, başlık ve alt metin eksiklerini denetler. "
        "islem=onizleme_komutu: siteyi yerelde görmek için çalıştırılacak komutu verir (sunucu başlatmaz). "
        "Örnekler: 'Anasayfa, Hakkımızda, İletişim sayfalı bir site yap', 'sitemde kırık bağlantı var mı', 'siteyi yerelde nasıl açarım'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["olustur", "dogrula", "onizleme_komutu"], "description": "Yapılacak işlem."},
            "klasor": {"type": "string", "description": "Site klasörü."},
            "site_adi": {"type": "string", "description": "Site adı (üst bölüm ve başlıkta görünür)."},
            "sayfalar": {"type": "array", "description": "Sayfalar: [{ad, baslik, icerik}]; ad menüde görünen ve dosya adını belirleyen kısa ad.", "items": {"type": "object"}},
            "form": {"type": "object", "description": "İletişim formu: {sayfa, eylem, alanlar}."},
            "renk": {"type": "string", "description": "Ana renk, #rrggbb."},
            "koyu": {"type": "boolean", "description": "Koyu tema."},
            "dil": {"type": "string", "description": "HTML dil kodu, varsayılan tr."},
            "alt_metin": {"type": "string", "description": "Sayfa altı metni."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan dosyaların üzerine yaz."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _slug(s: str) -> str:
    s = s.translate(_TR).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "sayfa"


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _satir(s: str) -> str:
    s = _e(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)

    def bag(m):
        adres = html.unescape(m.group(2)).strip()
        if not re.match(r"^(https?://|mailto:|tel:|#|[\w./-]+\.html?(#[\w-]*)?$)", adres, re.I):
            return m.group(0)
        return f'<a href="{_e(adres)}">{m.group(1)}</a>'

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", bag, s)


def _icerik(metin: str) -> str:
    out, par, liste = [], [], []

    def bosalt():
        nonlocal par, liste
        if par:
            out.append("<p>" + "<br>".join(_satir(x) for x in par) + "</p>")
            par = []
        if liste:
            out.append("<ul>" + "".join(f"<li>{_satir(x)}</li>" for x in liste) + "</ul>")
            liste = []

    for s in str(metin or "").splitlines():
        t = s.strip()
        if not t:
            bosalt()
        elif t.startswith("## "):
            bosalt()
            out.append(f"<h3>{_satir(t[3:])}</h3>")
        elif t.startswith("# "):
            bosalt()
            out.append(f"<h2>{_satir(t[2:])}</h2>")
        elif t.startswith("- "):
            if par:
                bosalt()
            liste.append(t[2:])
        else:
            if liste:
                bosalt()
            par.append(t)
    bosalt()
    return "\n".join(out)


def _css(renk: str, koyu: bool) -> str:
    bg, fg, kart, cizgi = ("#14161a", "#e8e8ea", "#1d2026", "#2e3239") if koyu else ("#ffffff", "#1c1e21", "#f5f6f8", "#dcdfe4")
    return f""":root {{ --ana: {renk}; --bg: {bg}; --fg: {fg}; --kart: {kart}; --cizgi: {cizgi}; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--fg); line-height: 1.65; }}
header {{ background: var(--kart); border-bottom: 1px solid var(--cizgi); }}
.kap {{ max-width: 860px; margin: 0 auto; padding: 0 16px; }}
header .kap {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 24px; padding-top: 14px; padding-bottom: 14px; }}
.marka {{ font-weight: 700; font-size: 1.15rem; color: var(--ana); text-decoration: none; }}
nav a {{ color: var(--fg); text-decoration: none; margin-right: 16px; padding: 4px 0; border-bottom: 2px solid transparent; }}
nav a:hover, nav a[aria-current="page"] {{ border-bottom-color: var(--ana); }}
main {{ padding: 32px 16px 48px; }}
h1 {{ font-size: 2rem; margin: 0 0 16px; }}
h2 {{ margin-top: 32px; }}
a {{ color: var(--ana); }}
ul {{ padding-left: 22px; }}
form {{ background: var(--kart); border: 1px solid var(--cizgi); border-radius: 10px; padding: 20px; margin-top: 24px; }}
label {{ display: block; font-weight: 600; margin: 12px 0 4px; }}
input, textarea {{ width: 100%; font: inherit; padding: 10px; color: var(--fg); background: var(--bg); border: 1px solid var(--cizgi); border-radius: 6px; }}
button {{ margin-top: 16px; font: inherit; padding: 10px 22px; border: 0; border-radius: 6px; background: var(--ana); color: #fff; cursor: pointer; }}
footer {{ border-top: 1px solid var(--cizgi); color: #888; font-size: .9rem; padding: 18px 0; text-align: center; }}
@media (max-width: 520px) {{ h1 {{ font-size: 1.6rem; }} nav a {{ display: inline-block; margin-right: 12px; }} }}
"""


def _renk(v) -> str:
    r = str(v or "#2563eb").strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", r):
        raise _Hata("renk #rrggbb biçiminde olmalı (ör. #2563eb); işlem yapılmadı.")
    return r


def _form_html(f: dict) -> str:
    alan = f.get("alanlar") or [{"ad": "ad", "etiket": "Adınız", "tur": "text"}, {"ad": "eposta", "etiket": "E-posta", "tur": "email"}, {"ad": "mesaj", "etiket": "Mesajınız", "tur": "textarea"}]
    eylem = str(f.get("eylem") or "").strip()
    if eylem and not re.match(r"^(https://|mailto:)", eylem, re.I):
        raise _Hata("form eylem adresi https:// ya da mailto: ile başlamalı; işlem yapılmadı.")
    govde = []
    for a in alan:
        ad = _slug(str(a.get("ad") or "alan")).replace("-", "_")
        et = _e(a.get("etiket") or ad)
        t = str(a.get("tur") or "text").lower()
        if t == "textarea":
            govde.append(f'<label for="{ad}">{et}</label><textarea id="{ad}" name="{ad}" rows="5" required></textarea>')
        else:
            t = t if t in ("text", "email", "tel") else "text"
            govde.append(f'<label for="{ad}">{et}</label><input id="{ad}" name="{ad}" type="{t}" required>')
    ac = f' action="{_e(eylem)}" method="post"' + (' enctype="text/plain"' if eylem.lower().startswith("mailto:") else "") if eylem else ' onsubmit="return false"'
    not_ = "" if eylem else '\n<p><small>Bu form henüz bir gönderim adresine bağlı değil; gönderim yapmaz.</small></p>'
    return f"<form{ac}>\n" + "\n".join(govde) + f'\n<button type="submit">Gönder</button>{not_}\n</form>'


def _sayfa(dil, site, baslik, govde, menu, aktif, alt):
    nav = " ".join(f'<a href="{d}"' + (' aria-current="page"' if d == aktif else "") + f">{_e(a)}</a>" for a, d in menu)
    return f"""<!DOCTYPE html>
<html lang="{_e(dil)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(baslik)} | {_e(site)}</title>
<link rel="stylesheet" href="stil.css">
</head>
<body>
<header><div class="kap"><a class="marka" href="{menu[0][1]}">{_e(site)}</a><nav>{nav}</nav></div></header>
<main class="kap">
<h1>{_e(baslik)}</h1>
{govde}
</main>
<footer><div class="kap">{_e(alt)}</div></footer>
</body>
</html>
"""


def _olustur(p: dict) -> str:
    k = str(p.get("klasor") or "").strip()
    if not k:
        raise _Hata("Klasör (klasor) gerekli; işlem yapılmadı.")
    site = str(p.get("site_adi") or "").strip()
    if not site:
        raise _Hata("Site adı (site_adi) gerekli; işlem yapılmadı.")
    sy = p.get("sayfalar")
    if not isinstance(sy, list) or not sy or len(sy) > 30 or not all(isinstance(x, dict) for x in sy):
        raise _Hata("sayfalar 1-30 öğeli [{ad, baslik, icerik}] listesi olmalı; işlem yapılmadı.")
    renk = _renk(p.get("renk"))
    dil = re.sub(r"[^A-Za-z-]", "", str(p.get("dil") or "tr"))[:10] or "tr"
    alt = str(p.get("alt_metin") or f"© {site}")
    menu, dosyalar, kullanilan = [], [], set()
    for i, s in enumerate(sy):
        ad = str(s.get("ad") or s.get("baslik") or "").strip()
        if not ad:
            raise _Hata(f"{i + 1}. sayfada ad ya da baslik yok; işlem yapılmadı.")
        dosya = "index.html" if i == 0 else _slug(ad) + ".html"
        n = 2
        while dosya in kullanilan or dosya == "stil.html":
            dosya = f"{_slug(ad)}-{n}.html"
            n += 1
        kullanilan.add(dosya)
        menu.append((ad, dosya))
        dosyalar.append((s, dosya))
    form = p.get("form") if isinstance(p.get("form"), dict) else None
    form_sayfa = None
    if form:
        fs = str(form.get("sayfa") or "").strip().lower()
        form_sayfa = next((d for (s, d), (a, _d) in zip(dosyalar, menu) if fs in (a.lower(), _slug(a), d.lower())), None) if fs else dosyalar[-1][1]
        if form_sayfa is None:
            raise _Hata("form.sayfa verilen sayfalar arasında yok; işlem yapılmadı.")
    kok = Path(k).expanduser()
    yaz = {}
    for s, d in dosyalar:
        baslik = str(s.get("baslik") or s.get("ad")).strip()
        govde = _icerik(s.get("icerik"))
        if form and d == form_sayfa:
            govde += "\n" + _form_html(form)
        yaz[d] = _sayfa(dil, site, baslik, govde, menu, d, alt)
    yaz["stil.css"] = _css(renk, _bool(p.get("koyu")))
    var = [d for d in yaz if (kok / d).exists()]
    if var and not _bool(p.get("uzerine_yaz")):
        raise _Hata(f"Klasörde zaten var: {', '.join(var[:5])}; üzerine yazmak için uzerine_yaz true ver; işlem yapılmadı.")
    kok.mkdir(parents=True, exist_ok=True)
    for d, m in yaz.items():
        (kok / d).write_text(m, encoding="utf-8", newline="\n")
    return (f"{len(dosyalar)} sayfalı site yazıldı: {', '.join(yaz)}. Menü: {', '.join(a for a, _d in menu)}. "
            "Yerelde görmek için islem=onizleme_komutu; yayınlamak için klasörü bir statik barındırmaya yükle.")


def _ayrisici():
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(s):
            super().__init__()
            s.baglar, s.imgler, s.baslik, s.h1, s.in_title, s.lang = [], [], "", 0, False, None

        def handle_starttag(s, t, a):
            a = dict(a)
            if t in ("a", "link") and a.get("href"):
                s.baglar.append(a["href"])
            elif t == "img":
                s.imgler.append((a.get("src"), a.get("alt")))
            elif t == "title":
                s.in_title = True
            elif t == "h1":
                s.h1 += 1
            elif t == "html":
                s.lang = a.get("lang")

        def handle_endtag(s, t):
            if t == "title":
                s.in_title = False

        def handle_data(s, d):
            if s.in_title:
                s.baslik += d

    return P()


def _dogrula(p: dict) -> str:
    k = str(p.get("klasor") or "").strip()
    kok = Path(k).expanduser() if k else None
    if not kok or not kok.is_dir():
        raise _Hata("Klasör (klasor) bulunamadı; işlem yapılmadı.")
    htmller = sorted(kok.glob("*.htm*")) + sorted(x for x in kok.glob("*/*.htm*"))
    if not htmller:
        return "Klasörde HTML dosyası yok."
    sorun = []
    for f in htmller[:200]:
        a = _ayrisici()
        a.feed(f.read_text(encoding="utf-8", errors="replace"))
        ad = f.relative_to(kok).as_posix()
        if not a.baslik.strip():
            sorun.append(f"{ad}: <title> yok ya da boş.")
        if a.h1 != 1:
            sorun.append(f"{ad}: {a.h1} adet h1 var (bir tane olmalı).")
        if not a.lang:
            sorun.append(f"{ad}: html lang özniteliği yok.")
        for src, alt in a.imgler:
            if alt is None:
                sorun.append(f"{ad}: resim alt metni yok ({str(src)[:50]}).")
        for h in a.baglar + [s for s, _al in a.imgler if s]:
            if re.match(r"^(https?:|mailto:|tel:|#|data:|//)", h, re.I) or not h:
                continue
            hedef = (f.parent / h.split("#")[0].split("?")[0])
            if not hedef.exists():
                sorun.append(f"{ad}: kırık bağlantı {h[:60]}")
    if not sorun:
        return f"{len(htmller)} HTML dosyası denetlendi: iç bağlantılar, başlık, h1, dil ve alt metinler sorunsuz."
    return f"{len(htmller)} dosya denetlendi, {len(sorun)} sorun:\n" + "\n".join(f"{i}) {x}" for i, x in enumerate(sorun[:40], 1))


def _onizleme(p: dict) -> str:
    k = str(p.get("klasor") or "").strip() or "."
    return (f'Klasöre gir ve yerel sunucuyu başlat: cd "{k}" ardından python -m http.server 8000 (Windows: py -m http.server 8000). '
            "Sonra tarayıcıda http://127.0.0.1:8000 adresini aç; durdurmak için terminalde Ctrl+C. Komut çalıştırılmadı. Basit siteler için index.html dosyasını çift tıklayıp açmak da yeterlidir.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"olustur": _olustur, "dogrula": _dogrula, "onizleme_komutu": _onizleme}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: olustur, dogrula, onizleme_komutu."
        return fn(p)
    except _Hata as e:
        return str(e)
    except OSError as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
