"""Git yardımcısı: durum, fark özeti, geçmiş, dallar, onaylı commit/dal/gönder, hata ayıklama bilgi tabanı (S079). Yıkıcı komut yok: force push, reset --hard, clean çalıştırılmaz."""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

PLUGIN = {
    "name": "git_github_yardimcisi",
    "description": (
        "Git depoları için yardımcı (git programı gerekir). islem=durum: dal, uzak dala göre önde/geride, hazırlanmış, değişmiş, izlenmeyen ve çakışmalı dosyalar. "
        "islem=fark: değişikliklerin özeti (dosya başına eklenen/silinen satır); hazirlanmis true ise commit edilecekler, taban (ör. main) verilirse taban...HEAD farkı. "
        "islem=gecmis: son commit ler (adet, varsayılan 10). islem=dallar: yerel dallar ve izledikleri uzak dallar. "
        "islem=commit: mesaj ile commit; dosyalar listesi ya da hepsi true ile eklenir; onay true verilmedikçe yalnız ne commit edileceğini gösterir (önizleme); .env, anahtar ve sertifika gibi hassas dosya adlarını reddeder. "
        "islem=dal_olustur / dal_gec: ad ile (onay gerekmez, yerel işlemdir; çalışma ağacında çakışma varsa git reddeder). "
        "islem=gonder: yeni commit leri uzak depoya iter (git push, zorla itme yok); onay true gerekir. "
        "islem=hata_ayikla: git hata mesajını (metin) yorumlar: birleştirme çakışması, reddedilen push, kimlik doğrulama, detached HEAD, depo değil, kilit dosyası vb. nedenleri ve güvenli çözüm adımlarını söyler. "
        "Hiçbir zaman force push, reset --hard, clean, checkout ile dosya geri alma ya da dal silme çalıştırmaz; bunları gerekiyorsa komutu yazar, sen çalıştırırsın. "
        "Örnekler: 'depo durumu', 'son 5 commit', 'değişikliklerin özeti', 'ekle ve commit et: login hatası düzeltildi', 'yeni dal feature-x aç', 'rejected non-fast-forward hatası ne demek'. "
        "depo yolu verilmezse işlem yapılmaz; GitHub API ya da pull request işlemleri yoktur."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["durum", "fark", "gecmis", "dallar", "commit", "dal_olustur", "dal_gec", "gonder", "hata_ayikla"], "description": "Yapılacak işlem."},
            "depo": {"type": "string", "description": "Git deposunun klasör yolu."},
            "mesaj": {"type": "string", "description": "commit mesajı."},
            "dosyalar": {"type": "array", "description": "commit için eklenecek dosya yolları (depoya göre).", "items": {"type": "string"}},
            "hepsi": {"type": "boolean", "description": "commit için tüm değişiklikleri ekle (izlenmeyenler dahil)."},
            "onay": {"type": "boolean", "description": "commit ve gonder için açık onay."},
            "ad": {"type": "string", "description": "Dal adı."},
            "adet": {"type": "number", "description": "gecmis için commit sayısı (1-50)."},
            "hazirlanmis": {"type": "boolean", "description": "fark için yalnız hazırlanmış (staged) değişiklikler."},
            "taban": {"type": "string", "description": "fark için karşılaştırılacak dal, ör. main."},
            "hata_metni": {"type": "string", "description": "hata_ayikla için git çıktısı ya da hata mesajı."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_HASSAS = ["*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", ".env", ".env.*", "*.keystore", "*.jks", "credentials*.json", "*secret*", "*.kdbx", "*.ppk"]


def _git_exe() -> str:
    g = shutil.which("git")
    if g:
        return g
    for y in (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files (x86)\Git\cmd\git.exe"):
        if Path(y).is_file():
            return y
    raise _Hata("git programı bulunamadı; kurulu olmalı (https://git-scm.com); işlem yapılmadı.")


def _git(depo: Path, args, timeout=60):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_PAGER="cat", LC_ALL="C.UTF-8", LANG="C.UTF-8", GIT_OPTIONAL_LOCKS="0")
    r = subprocess.run([_git_exe(), "-c", "core.quotepath=false", "-C", str(depo)] + args, capture_output=True, timeout=timeout, env=env)
    return r.returncode, r.stdout.decode("utf-8", errors="replace"), r.stderr.decode("utf-8", errors="replace")


def _depo(p: dict) -> Path:
    s = str(p.get("depo") or "").strip()
    if not s:
        raise _Hata("Depo klasörü (depo) gerekli; işlem yapılmadı.")
    d = Path(s).expanduser()
    if not d.is_dir():
        raise _Hata("Depo klasörü bulunamadı; işlem yapılmadı.")
    rc, out, _e = _git(d, ["rev-parse", "--show-toplevel"])
    if rc != 0:
        raise _Hata("Bu klasör bir git deposu değil (git init ya da git clone gerekir); işlem yapılmadı.")
    return Path(out.strip())


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _ozet(l, n=12):
    return ", ".join(l[:n]) + (f" ve {len(l) - n} dosya daha" if len(l) > n else "")


def _t(v, n=200) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v or "")).strip()[:n]


def _durum_ayrisr(depo: Path):
    rc, out, err = _git(depo, ["status", "--porcelain=v1", "-b", "-uall"])
    if rc != 0:
        raise _Hata("git durumu okunamadı: " + _t(err, 120))
    satirlar = out.splitlines()
    dal = "bilinmiyor"
    iz = ""
    if satirlar and satirlar[0].startswith("##"):
        b = satirlar[0][3:]
        m = re.match(r"(.+?)(?:\.\.\.(\S+))?(?: \[(.+)\])?$", b)
        if b.startswith("No commits yet on "):
            dal = b.replace("No commits yet on ", "") + " (henüz commit yok)"
        elif b.startswith("HEAD (no branch)"):
            dal = "detached HEAD (dal yok)"
        elif m:
            dal = m.group(1)
            iz = (m.group(2) or "") + ((" [" + m.group(3) + "]") if m.group(3) else "")
    hazir, degis, izlen, cakisma = [], [], [], []
    for s in satirlar[1:]:
        if len(s) < 4:
            continue
        x, y, yol = s[0], s[1], s[3:]
        if x == "?" and y == "?":
            izlen.append(yol)
        elif (x, y) in {("U", "U"), ("A", "A"), ("D", "D"), ("A", "U"), ("U", "A"), ("D", "U"), ("U", "D")}:
            cakisma.append(yol)
        else:
            if x not in (" ", "?"):
                hazir.append(yol)
            if y not in (" ", "?"):
                degis.append(yol)
    return dal, iz, hazir, degis, izlen, cakisma


def _durum(p: dict) -> str:
    depo = _depo(p)
    dal, iz, hazir, degis, izlen, cak = _durum_ayrisr(depo)
    s = f"Depo {depo.name}: dal {dal}"
    if iz:
        iz_tr = iz.replace("ahead", "önde").replace("behind", "geride").replace("gone", "uzakta silinmiş")
        s += f", izlediği uzak dal {iz_tr}"
    s += ". "
    if not (hazir or degis or izlen or cak):
        return s + "Çalışma ağacı temiz."
    s += f"Hazırlanmış {len(hazir)}, değişmiş {len(degis)}, izlenmeyen {len(izlen)}, çakışmalı {len(cak)}. "
    if cak:
        s += f"ÇAKIŞMA: {_ozet(cak)}; çözmeden commit edilemez. "
    if hazir:
        s += f"Hazırlanmış: {_ozet(hazir)}. "
    if degis:
        s += f"Değişmiş: {_ozet(degis)}. "
    if izlen:
        s += f"İzlenmeyen: {_ozet(izlen)}. "
    return s.strip()


def _fark(p: dict) -> str:
    depo = _depo(p)
    taban = _t(p.get("taban"), 100)
    args = ["diff", "--numstat"]
    if taban:
        if not re.fullmatch(r"[\w./-]+", taban):
            raise _Hata("Taban dal adı geçersiz; işlem yapılmadı.")
        args += [f"{taban}...HEAD"]
        et = f"{taban} ile HEAD arası"
    elif _bool(p.get("hazirlanmis")):
        args += ["--cached"]
        et = "hazırlanmış (commit edilecek)"
    else:
        et = "çalışma ağacı (henüz hazırlanmamış)"
    rc, out, err = _git(depo, args)
    if rc != 0:
        raise _Hata("Fark alınamadı: " + _t(err, 120))
    satir = [s.split("\t") for s in out.splitlines() if s.count("\t") >= 2]
    if not satir:
        return f"Fark yok: {et}."
    ek = sil = 0
    ikili = 0
    liste = []
    for a, b, yol in satir:
        if a == "-":
            ikili += 1
            liste.append((0, yol + " (ikili)"))
            continue
        ek += int(a)
        sil += int(b)
        liste.append((int(a) + int(b), f"{yol} (+{a} -{b})"))
    liste.sort(key=lambda x: -x[0])
    s = f"Fark ({et}): {len(satir)} dosya, {ek} satır eklendi, {sil} satır silindi" + (f", {ikili} ikili dosya" if ikili else "") + ". "
    s += "En çok değişenler: " + ", ".join(x[1] for x in liste[:8]) + (f" ve {len(liste) - 8} dosya daha" if len(liste) > 8 else "") + "."
    if not taban and not _bool(p.get("hazirlanmis")):
        _d, _i, _h, _dg, izlen, _c = _durum_ayrisr(depo)
        if izlen:
            s += f" İzlenmeyen {len(izlen)} dosya farka dahil değildir."
    return s


def _gecmis(p: dict) -> str:
    depo = _depo(p)
    try:
        n = int(float(str(p.get("adet") or 10).replace(",", ".")))
    except ValueError:
        raise _Hata("Adet geçerli bir sayı olmalı; işlem yapılmadı.")
    n = max(1, min(n, 50))
    rc, out, err = _git(depo, ["log", f"-n{n}", "--pretty=format:%h%x09%an%x09%ad%x09%s", "--date=short"])
    if rc != 0:
        return "Henüz commit yok." if "does not have any commits" in err or "bad default revision" in err else "Geçmiş okunamadı: " + _t(err, 120)
    gor = []
    for s in out.splitlines():
        c = s.split("\t")
        if len(c) >= 4:
            gor.append(f"{c[0]} {c[2]} {_t(c[1], 30)}: {_t(c[3], 100)}")
    return f"Son {len(gor)} commit:\n" + "\n".join(gor)


def _dallar(p: dict) -> str:
    depo = _depo(p)
    rc, out, err = _git(depo, ["branch", "-vv", "--no-color"])
    if rc != 0:
        raise _Hata("Dallar okunamadı: " + _t(err, 120))
    if not out.strip():
        return "Henüz dal yok (ilk commit yapılmamış)."
    sat = []
    for s in out.splitlines():
        akt = s.startswith("*")
        m = re.match(r"[* ] (\S+)\s+(\w+)\s*(?:\[([^\]]+)\])?\s*(.*)", s.replace("(HEAD detached", "HEAD-detached(").strip() and s)
        if not m:
            sat.append(_t(s, 100))
            continue
        ad, h, iz, msg = m.groups()
        sat.append(("(aktif) " if akt else "") + f"{ad} {h}" + (f" izler {iz}" if iz else "") + f": {_t(msg, 60)}")
    return f"{len(sat)} yerel dal:\n" + "\n".join(sat)


def _hassas(yol: str) -> bool:
    ad = yol.replace("\\", "/").split("/")[-1].lower()
    return any(fnmatch.fnmatch(ad, g) for g in _HASSAS)


def _commit(p: dict) -> str:
    depo = _depo(p)
    mesaj = _t(p.get("mesaj"), 300)
    if not mesaj:
        raise _Hata("Commit mesajı (mesaj) gerekli; işlem yapılmadı.")
    dal, _iz, _h, _d, _i, cak = _durum_ayrisr(depo)
    if cak:
        raise _Hata(f"Çözülmemiş çakışma var ({_ozet(cak, 5)}); önce çöz; commit yapılmadı.")
    dosyalar = p.get("dosyalar")
    if isinstance(dosyalar, str):
        dosyalar = [x.strip() for x in dosyalar.split(",") if x.strip()]
    hepsi = _bool(p.get("hepsi"))
    onay = _bool(p.get("onay"))
    if not dosyalar and not hepsi:
        _d, _iz2, hazir, _dg, _iz3, _c = _durum_ayrisr(depo)
        if not hazir:
            raise _Hata("Commit edilecek hazırlanmış değişiklik yok; dosyalar listesi ya da hepsi true ver; işlem yapılmadı.")
    if dosyalar:
        if not isinstance(dosyalar, list) or len(dosyalar) > 200:
            raise _Hata("Dosyalar en çok 200 yollu bir liste olmalı; işlem yapılmadı.")
        for d in dosyalar:
            d = str(d)
            if d.startswith("-") or ".." in d.replace("\\", "/").split("/"):
                raise _Hata("Dosya yolu geçersiz; işlem yapılmadı.")
    # Eklenecekleri belirle (önizleme için hazırlamadan)
    if hepsi:
        _d, _iz, hazir, degis, izlen, _c = _durum_ayrisr(depo)
        eklenecek = sorted(set(hazir + degis + izlen))
    elif dosyalar:
        _d, _iz, hazir, degis, izlen, _c = _durum_ayrisr(depo)
        adaylar = set(hazir + degis + izlen)
        eklenecek = sorted(set(hazir) | {a for a in adaylar if any(a == str(d).replace("\\", "/") or a.startswith(str(d).replace("\\", "/").rstrip("/") + "/") for d in dosyalar)})
        if not eklenecek:
            raise _Hata("Verilen dosyalarda değişiklik bulunamadı; işlem yapılmadı.")
    else:
        _d, _iz, eklenecek, _dg, _i, _c = _durum_ayrisr(depo)
    hassas = [x for x in eklenecek if _hassas(x)]
    if hassas:
        raise _Hata(f"Hassas görünen dosya(lar) var ({_ozet(hassas, 5)}); commit edilmedi. Bunları .gitignore a ekle ya da dosyalar listesinden çıkar.")
    if not onay:
        return (f"Önizleme (commit yapılmadı): dal {dal}, mesaj '{mesaj}', {len(eklenecek)} dosya commit edilecek: {_ozet(eklenecek)}. "
                "Onaylıyorsan onay true ile tekrar iste.")
    if dosyalar or hepsi:
        rc, _o, err = _git(depo, ["add", "-A", "--"] + (["."] if hepsi else [str(d) for d in dosyalar]))
        if rc != 0:
            raise _Hata("Dosyalar eklenemedi: " + _t(err, 150))
    rc, out, err = _git(depo, ["commit", "-m", mesaj])
    if rc != 0:
        if "nothing to commit" in out + err:
            raise _Hata("Commit edilecek değişiklik yok.")
        if "Please tell me who you are" in err or "unable to auto-detect email" in err:
            raise _Hata("git kullanıcı adı ve e-posta ayarlı değil: git config --global user.name ve user.email komutlarını çalıştır; commit yapılmadı.")
        raise _Hata("Commit başarısız: " + _t(err or out, 200))
    _rc, h, _e = _git(depo, ["rev-parse", "--short", "HEAD"])
    return f"Commit yapıldı: {h.strip()} dal {dal}, {len(eklenecek)} dosya, mesaj '{mesaj}'. Uzak depoya göndermek için islem=gonder (onay ile)."


def _dal_adi(p: dict) -> str:
    a = _t(p.get("ad"), 100)
    if not a or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", a) or ".." in a or a.endswith((".lock", "/", ".")):
        raise _Hata("Dal adı harf, rakam, tire, alt çizgi, nokta ve eğik çizgiden oluşmalı (ör. feature-x); işlem yapılmadı.")
    return a


def _dal_olustur(p: dict) -> str:
    depo = _depo(p)
    ad = _dal_adi(p)
    rc, out, err = _git(depo, ["switch", "-c", ad])
    if rc != 0:
        raise _Hata("Dal oluşturulamadı: " + _t(err, 150))
    return f"Yeni dal {ad} oluşturuldu ve geçildi (mevcut commit üzerinden)."


def _dal_gec(p: dict) -> str:
    depo = _depo(p)
    ad = _dal_adi(p)
    rc, out, err = _git(depo, ["switch", ad])
    if rc != 0:
        raise _Hata("Dala geçilemedi: " + _t(err, 200) + " (kaydedilmemiş değişiklikler engel olabilir: önce commit et ya da stash kullan.)")
    return f"{ad} dalına geçildi."


def _gonder(p: dict) -> str:
    depo = _depo(p)
    dal, iz, _h, _d, _i, _c = _durum_ayrisr(depo)
    if dal.startswith("detached") or "henüz commit yok" in dal:
        raise _Hata("Gönderilecek bir dal yok (detached HEAD ya da commit yok); işlem yapılmadı.")
    rc, uzak, _e = _git(depo, ["remote"])
    if rc != 0 or not uzak.strip():
        raise _Hata("Tanımlı uzak depo (remote) yok; işlem yapılmadı. git remote add origin <adres> ile ekle.")
    if not _bool(p.get("onay")):
        return f"Önizleme (gönderilmedi): dal {dal}" + (f", izlenen {iz}" if iz else ", izlenen uzak dal yok (ilk gönderimde oluşturulur)") + ". Onaylıyorsan onay true ile tekrar iste; zorla itme (force) yapılmaz."
    args = ["push"] if iz else ["push", "-u", uzak.split()[0], dal]
    rc, out, err = _git(depo, args, timeout=120)
    if rc != 0:
        raise _Hata("Gönderilemedi: " + _t(err, 250) + " Nedeni için islem=hata_ayikla ile bu mesajı sorabilirsin.")
    return f"{dal} dalı uzak depoya gönderildi. " + _t(err or out, 150)


_BILGI = [
    (r"not a git repository", "Bu klasör git deposu değil. Doğru klasörde olduğundan emin ol; yeni depo için git init, var olanı indirmek için git clone <adres>."),
    (r"CONFLICT|Automatic merge failed|fix conflicts|Unmerged paths", "Birleştirme çakışması: aynı satırlar iki yerde değişmiş. Çakışan dosyaları aç, <<<<<<<, =======, >>>>>>> işaretli bölümleri elle düzenle, sonra git add <dosya> ve git commit (rebase ise git rebase --continue). Vazgeçmek için git merge --abort (ya da git rebase --abort)."),
    (r"non-fast-forward|rejected.*fetch first|Updates were rejected", "Push reddedildi: uzak dalda sende olmayan commit ler var. Önce git pull --rebase (ya da git pull) ile değişiklikleri al, çakışma olursa çöz, sonra tekrar push et. Zorla itmeyi (--force) yalnız ne yaptığını biliyorsan ve ekip onaylıyorsa kullan."),
    (r"Authentication failed|could not read Username|Permission denied \(publickey\)|403|Invalid username or password", "Kimlik doğrulama hatası. GitHub parolayla push kabul etmez: kişisel erişim belirteci (PAT) ya da SSH anahtarı kullan; Windows'ta Git Credential Manager eski kayıtlı kimliği tutuyor olabilir (Kimlik Bilgileri Yöneticisi'nden sil). Depoya yazma izninin olduğunu da kontrol et."),
    (r"detached HEAD", "Detached HEAD: bir dalda değil, belirli bir commit tasındasın. Çalışmanı korumak için git switch -c yeni-dal ile dal aç; dala dönmek için git switch main."),
    (r"index\.lock|Unable to create .*\.lock", "Kilit dosyası hatası: başka bir git işlemi çalışıyor ya da yarıda kesilmiş. Çalışan git programı yoksa .git/index.lock dosyasını sil (önce hiçbir git işleminin sürmediğinden emin ol)."),
    (r"Please tell me who you are|user\.email|empty ident", "git kimliği ayarlı değil: git config --global user.name \"Adın\" ve git config --global user.email \"mail@ornek.com\"."),
    (r"nothing to commit|no changes added to commit", "Commit edilecek hazırlanmış değişiklik yok. git status ile bak; değişiklikleri git add <dosya> ile hazırla (izlenmeyen dosyalar için de git add gerekir)."),
    (r"would be overwritten by (checkout|merge)|Your local changes", "Kaydedilmemiş yerel değişikliklerin, geçmeye çalıştığın dal ya da çekilen değişiklikle çakışıyor. Önce commit et ya da git stash ile kenara al, işlemi yap, sonra git stash pop."),
    (r"refusing to merge unrelated histories", "İki depo ortak geçmişe sahip değil. Doğru depoyu çektiğinden emin ol; bilinçli birleştirecekse git pull --allow-unrelated-histories."),
    (r"src refspec .* does not match|no upstream branch|has no upstream", "Dal için uzak karşılık yok ya da hiç commit yok. İlk commit i yap; ilk push için git push -u origin <dal-adı>."),
    (r"LF will be replaced by CRLF|CRLF", "Satır sonu uyarısı (Windows LF/CRLF) zararsızdır. Sabitlemek için depoda .gitattributes (ör. * text=auto) kullanılır."),
    (r"file .* is too large|exceeds GitHub's file size limit|remote: error: GH001", "Dosya GitHub sınırını (100 MB) aşıyor. Büyük dosyayı git lfs ile izle ya da depodan çıkar; zaten commit edildiyse geçmişten temizlemek (git filter-repo) gerekir."),
    (r"dubious ownership|safe\.directory", "Klasör sahibi farklı olduğu için git güvenlik uyarısı verdi. Klasörün senin olduğundan eminsen: git config --global --add safe.directory <klasör yolu>."),
    (r"fatal: unable to access|Could not resolve host|SSL|timed out", "Ağ ya da sertifika hatası: internet bağlantını, vekil (proxy) ayarını ve güvenlik duvarını kontrol et; şirket ağında SSL denetimi varsa sertifikayı git config http.sslCAInfo ile tanıt."),
]


def _hata_ayikla(p: dict) -> str:
    m = str(p.get("hata_metni") or "").strip()
    if not m:
        raise _Hata("Yorumlanacak hata metni (hata_metni) gerekli; işlem yapılmadı.")
    m = m[:4000]
    bulunan = [b for rx, b in _BILGI if re.search(rx, m, re.I)]
    if not bulunan:
        return "Bu hata mesajını bilgi tabanımda bulamadım. Mesajın ilk 'fatal:' ya da 'error:' satırını git status çıktısıyla birlikte ver; bu arada git status ve git log --oneline -5 ile durumu kontrol edebilirsin."
    return " ".join(f"{i}) {b}" for i, b in enumerate(bulunan[:3], 1)) + " Yıkıcı komutlardan (reset --hard, clean -fd, push --force) önce çalışmanı commit ya da stash ile yedekle."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"durum": _durum, "fark": _fark, "gecmis": _gecmis, "dallar": _dallar, "commit": _commit, "dal_olustur": _dal_olustur, "dal_gec": _dal_gec, "gonder": _gonder, "hata_ayikla": _hata_ayikla}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: durum, fark, gecmis, dallar, commit, dal_olustur, dal_gec, gonder, hata_ayikla."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "git işlemi zaman aşımına uğradı."
    except OSError as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
