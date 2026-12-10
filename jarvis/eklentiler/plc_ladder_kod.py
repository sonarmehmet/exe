"""PLC mantık üretimi: I/O adres tablosu ve IEC 61131-3 ST şablonları, ladder basamak açıklaması (S045)."""

from __future__ import annotations

import json
import re

PLUGIN = {
    "name": "plc_ladder_kod",
    "description": (
        "PLC programı için yardımcı. islem=io_listesi: sinyal listesinden (ad, tip DI/DO/AI/AO, açıklama) sıralı adres tablosu, tekrar eden ad ve tip hatası kontrolü; adres stili iec (%IX0.0, %QX0.0, %IW0) ya da siemens (I0.0, Q0.0, IW64). "
        "islem=st_kod: IEC 61131-3 Structured Text şablonu ve ladder basamaklarının metin karşılığı: motor_baslat_durdur (mühürleme), yildiz_ucgen, seviye_kontrol (histerezis, pompa), sayici, gecikme (açma gecikmesi), karsilikli_kilit (iki motor aynı anda çalışmaz). "
        "Örnekler: 'start stop butonu ve termik röleli motor için ST kodu', 'yıldız üçgen yol verme 5 saniye', '12 giriş 8 çıkış I/O listesi', 'tank seviye kontrolü pompa'. "
        "Değişken adlarını, süreleri ve sayaç değerini sen verirsin, verilmezse varsayılan ad ve süre kullanılır ve çıktıda yazar. "
        "Durdur butonu ve termik röle kontakları normalde kapalı (NC) bağlı varsayılır (sağlamken sinyal 1); farklıysa durdur_nc ve termik_nc ile belirt. "
        "Üretilen kod bir şablondur; hedef PLC yazılımında derlenip simülasyonda ve gerçek emniyet devreleriyle (acil durdurma donanımda) doğrulanmadan sahaya verilmemelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["io_listesi", "st_kod"], "description": "Yapılacak iş."},
            "sinyaller": {"type": "array", "description": "Sinyal listesi: [{ad, tip, aciklama}], tip DI, DO, AI ya da AO.", "items": {"type": "object"}},
            "adres_stili": {"type": "string", "enum": ["iec", "siemens"], "description": "Adres stili. Varsayılan iec."},
            "analog_baslangic": {"type": "number", "description": "Siemens analog başlangıç bayt adresi. Varsayılan 64."},
            "sablon": {"type": "string", "enum": ["motor_baslat_durdur", "yildiz_ucgen", "seviye_kontrol", "sayici", "gecikme", "karsilikli_kilit"], "description": "ST şablonu."},
            "motor_adi": {"type": "string", "description": "Motor ya da çıkış değişken adı. Varsayılan Motor_1."},
            "motor2_adi": {"type": "string", "description": "İkinci motor adı (karşılıklı kilit). Varsayılan Motor_2."},
            "baslat_adi": {"type": "string", "description": "Başlat girişi adı. Varsayılan Start_PB."},
            "durdur_adi": {"type": "string", "description": "Durdur girişi adı. Varsayılan Stop_PB."},
            "termik_adi": {"type": "string", "description": "Termik/aşırı akım giriş adı. Varsayılan Termik_OK."},
            "durdur_nc": {"type": "boolean", "description": "Durdur kontağı NC mi (sağlamken 1). Varsayılan evet."},
            "termik_nc": {"type": "boolean", "description": "Termik kontağı NC mi (sağlamken 1). Varsayılan evet."},
            "yildiz_suresi_s": {"type": "number", "description": "Yıldız süresi, s. Varsayılan 5."},
            "olu_sure_ms": {"type": "number", "description": "Yıldız ile üçgen arası ölü süre, ms. Varsayılan 100."},
            "alt_seviye_adi": {"type": "string", "description": "Alt seviye şamandırası adı (seviye 0 ise 1). Varsayılan Seviye_Alt."},
            "ust_seviye_adi": {"type": "string", "description": "Üst seviye şamandırası adı. Varsayılan Seviye_Ust."},
            "pompa_adi": {"type": "string", "description": "Pompa çıkış adı. Varsayılan Pompa."},
            "mod": {"type": "string", "enum": ["doldur", "bosalt"], "description": "Seviye kontrol yönü. Varsayılan doldur."},
            "sayac_hedefi": {"type": "number", "description": "Sayıcı hedef değeri PV. Varsayılan 10."},
            "pals_adi": {"type": "string", "description": "Sayıcı giriş darbe adı. Varsayılan Parca_Sensor."},
            "sifirla_adi": {"type": "string", "description": "Sayıcı sıfırlama girişi adı. Varsayılan Sayac_Reset."},
            "gecikme_suresi_s": {"type": "number", "description": "Açma gecikme süresi, s. Varsayılan 3."},
            "giris_adi": {"type": "string", "description": "Gecikme giriş adı. Varsayılan Giris."},
            "cikis_adi": {"type": "string", "description": "Gecikme çıkış adı. Varsayılan Cikis."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_AD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_YASAK = {"AND", "OR", "NOT", "XOR", "IF", "THEN", "ELSE", "END_IF", "TRUE", "FALSE", "VAR", "END_VAR", "TON", "TOF", "CTU", "MOD"}


def _ad(p: dict, ad: str, varsayilan: str) -> str:
    v = p.get(ad)
    if v is None or (isinstance(v, str) and not v.strip()):
        return varsayilan
    v = str(v).strip()
    if not _AD.match(v) or v.upper() in _YASAK:
        raise _Hata(f"'{v}' geçerli bir değişken adı değil (harf ya da alt çizgiyle başlamalı, yalnızca harf, rakam ve alt çizgi içermeli, ayrılmış sözcük olmamalı); kod üretilemedi.")
    return v


def _num(p: dict, ad: str, varsayilan: float, alt: float, ust: float, etiket: str) -> float:
    v = p.get(ad)
    if v is None or (isinstance(v, str) and not v.strip()):
        return varsayilan
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; kod üretilemedi.")
    if not (alt < x <= ust):
        raise _Hata(f"{etiket} {alt} değerinden büyük ve en çok {ust} olmalı; kod üretilemedi.")
    return x


def _bool(p: dict, ad: str, varsayilan: bool) -> bool:
    v = p.get(ad)
    if v is None or v == "":
        return varsayilan
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "evet", "var")


def _sure(sn: float) -> str:
    ms = int(round(sn * 1000))
    return f"T#{ms}ms" if ms % 1000 else f"T#{ms // 1000}s"


def _io(p: dict) -> str:
    v = p.get("sinyaller")
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata("Sinyaller geçerli bir liste olmalı; adres tablosu üretilemedi.")
    if not isinstance(v, list) or not v:
        raise _Hata("Sinyal listesi gerekli ([{ad, tip, aciklama}]); adres tablosu üretilemedi.")
    stil = str(p.get("adres_stili") or "iec").strip().lower()
    if stil not in ("iec", "siemens"):
        raise _Hata("Adres stili iec ya da siemens olmalı; adres tablosu üretilemedi.")
    ab = int(_num(p, "analog_baslangic", 64, -1, 65535, "Analog başlangıç adresi"))
    sayac = {"DI": 0, "DO": 0, "AI": 0, "AO": 0}
    gorulen = set()
    satirlar = []
    for i, s in enumerate(v, 1):
        if not isinstance(s, dict):
            raise _Hata(f"{i}. sinyal geçersiz; adres tablosu üretilemedi.")
        ad = str(s.get("ad") or "").strip()
        if not _AD.match(ad):
            raise _Hata(f"{i}. sinyalin adı geçerli değil ('{ad}'); harf ya da alt çizgiyle başlayan, yalnızca harf, rakam ve alt çizgi içeren ad ver. Adres tablosu üretilemedi.")
        if ad.lower() in gorulen:
            raise _Hata(f"'{ad}' adı birden fazla sinyalde kullanılmış; adlar benzersiz olmalı. Adres tablosu üretilemedi.")
        gorulen.add(ad.lower())
        tip = str(s.get("tip") or "").strip().upper()
        if tip not in sayac:
            raise _Hata(f"{ad} için tip DI, DO, AI ya da AO olmalı; adres tablosu üretilemedi.")
        k = sayac[tip]
        sayac[tip] += 1
        if tip in ("DI", "DO"):
            bayt, bit = divmod(k, 8)
            if stil == "iec":
                adr = f"%{'IX' if tip == 'DI' else 'QX'}{bayt}.{bit}"
            else:
                adr = f"{'I' if tip == 'DI' else 'Q'}{bayt}.{bit}"
        else:
            if stil == "iec":
                adr = f"%{'IW' if tip == 'AI' else 'QW'}{k}"
            else:
                adr = f"{'IW' if tip == 'AI' else 'QW'}{ab + 2 * k}"
        ac = str(s.get("aciklama") or "").strip()
        satirlar.append(f"{i}. {ad}; {tip}; {adr}" + (f"; {ac}" if ac else ""))
    toplam = f"DI {sayac['DI']}, DO {sayac['DO']}, AI {sayac['AI']}, AO {sayac['AO']}"
    ozet = (f"{len(v)} sinyal ({toplam}), adres stili {stil}. Adresler sırayla verildi; gerçek modül yerleşimine, kart başı kanal sayısına ve adres aralığına göre kontrol edilmeli. "
            + ("Analog adresler %IW ve %QW sıra numarasıdır. " if stil == "iec" else f"Analog adresler {ab} baytından başlayarak 2 bayt aralıkla verildi. ")
            + "Ad; tip; adres; açıklama:\n")
    return ozet + "\n".join(satirlar)


def _basamak(ad: str, kosul: str, cikti: str) -> str:
    return f"Basamak {ad}: {kosul} kontakları ardışık, sonda {cikti} bobini"


def _st(p: dict) -> str:
    sab = str(p.get("sablon") or "").strip().lower()
    if sab == "motor_baslat_durdur":
        m = _ad(p, "motor_adi", "Motor_1")
        b = _ad(p, "baslat_adi", "Start_PB")
        d = _ad(p, "durdur_adi", "Stop_PB")
        t = _ad(p, "termik_adi", "Termik_OK")
        dn = _bool(p, "durdur_nc", True)
        tn = _bool(p, "termik_nc", True)
        dk = d if dn else f"NOT {d}"
        tk = t if tn else f"NOT {t}"
        kod = [f"(* {m} başlat-durdur, mühürlemeli *)", f"{m} := ({b} OR {m}) AND {dk} AND {tk};"]
        bas = [f"Basamak 1: ({b} paralel {m} mühür kontağı) seri {dn and d + ' (NC, sağlamken 1)' or 'NOT ' + d} seri {tn and t + ' (NC, sağlamken 1)' or 'NOT ' + t}, sonda {m} bobini."]
        ac = f"Durdur {'NC' if dn else 'NO'}, termik {'NC' if tn else 'NO'} varsayıldı."
    elif sab == "yildiz_ucgen":
        run = _ad(p, "motor_adi", "Motor_1")
        b = _ad(p, "baslat_adi", "Start_PB")
        d = _ad(p, "durdur_adi", "Stop_PB")
        t = _ad(p, "termik_adi", "Termik_OK")
        dn = _bool(p, "durdur_nc", True)
        tn = _bool(p, "termik_nc", True)
        dk = d if dn else f"NOT {d}"
        tk = t if tn else f"NOT {t}"
        ys = _num(p, "yildiz_suresi_s", 5.0, 0, 600, "Yıldız süresi")
        ol = _num(p, "olu_sure_ms", 100.0, 0, 5000, "Ölü süre")
        kod = ["VAR T_Yildiz, T_Ucgen : TON; END_VAR", f"(* {run} yıldız-üçgen yol verme: K_Ana, K_Yildiz, K_Ucgen *)",
               f"{run}_Calis := ({b} OR {run}_Calis) AND {dk} AND {tk};",
               f"K_Ana := {run}_Calis;",
               f"T_Yildiz(IN := {run}_Calis, PT := {_sure(ys)});",
               f"T_Ucgen(IN := {run}_Calis, PT := {_sure(ys + ol / 1000.0)});",
               "K_Yildiz := K_Ana AND NOT T_Yildiz.Q;",
               "K_Ucgen := K_Ana AND T_Ucgen.Q AND NOT K_Yildiz;"]
        bas = ["Basamak 1: mühürlü çalıştır (başlat paralel mühür) seri durdur ve termik, sonda Calis bobini.",
               "Basamak 2: Calis, K_Ana bobini.",
               f"Basamak 3: Calis, T_Yildiz zamanlayıcısı ({_sure(ys)}) ve T_Ucgen zamanlayıcısı ({_sure(ys + ol / 1000.0)}).",
               "Basamak 4: K_Ana seri NOT T_Yildiz.Q, K_Yildiz bobini.",
               "Basamak 5: K_Ana seri T_Ucgen.Q seri NOT K_Yildiz, K_Ucgen bobini."]
        ac = (f"Yıldız süresi {_f(ys)} s, yıldız ile üçgen arası ölü süre {_f(ol, 0)} ms. K_Yildiz ve K_Ucgen arasında donanım (mekanik ya da yardımcı kontak) kilidi de bulunmalıdır; yazılım kilidi tek başına yeterli sayılmamalıdır.")
        return _cik(kod, bas, ac)
    elif sab == "seviye_kontrol":
        al = _ad(p, "alt_seviye_adi", "Seviye_Alt")
        us = _ad(p, "ust_seviye_adi", "Seviye_Ust")
        pm = _ad(p, "pompa_adi", "Pompa")
        t = _ad(p, "termik_adi", "Termik_OK")
        tn = _bool(p, "termik_nc", True)
        tk = t if tn else f"NOT {t}"
        mod = str(p.get("mod") or "doldur").strip().lower()
        if mod not in ("doldur", "bosalt"):
            raise _Hata("Mod doldur ya da bosalt olmalı; kod üretilemedi.")
        if mod == "doldur":
            kod = [f"(* Tank doldurma: {al}=1 seviye alt sınırın altında, {us}=1 üst sınıra ulaştı (şamandıra sinyalleri) *)",
                   f"{pm} := ({al} OR {pm}) AND NOT {us} AND {tk};"]
            bas = [f"Basamak 1: ({al} paralel {pm} mühür) seri NOT {us} seri {t}, sonda {pm} bobini."]
            ac = f"Doldurma: seviye alt sınıra inince pompa başlar, üst sınıra çıkınca durur (histerezis). {al} ve {us} sensörleri seviye sınıra ulaşınca 1 olur varsayıldı."
        else:
            kod = [f"(* Tank boşaltma: {us}=1 üst seviyeye ulaştı, {al}=1 alt sınıra indi (şamandıra sinyalleri) *)",
                   f"{pm} := ({us} OR {pm}) AND NOT {al} AND {tk};"]
            bas = [f"Basamak 1: ({us} paralel {pm} mühür) seri NOT {al} seri {t}, sonda {pm} bobini."]
            ac = f"Boşaltma: seviye üst sınıra çıkınca pompa başlar, alt sınıra inince durur (histerezis). {us} ve {al} sensörleri seviye sınıra ulaşınca 1 olur varsayıldı."
        ac += " Kuru çalışma ve taşma için bağımsız donanım korumaları gerekir."
        return _cik(kod, bas, ac)
    elif sab == "sayici":
        pals = _ad(p, "pals_adi", "Parca_Sensor")
        sf = _ad(p, "sifirla_adi", "Sayac_Reset")
        pv = int(_num(p, "sayac_hedefi", 10, 0, 32767, "Sayaç hedefi"))
        kod = ["VAR Sayac : CTU; END_VAR", "(* Parça sayıcı *)", f"Sayac(CU := {pals}, R := {sf}, PV := {pv});", "Hedef_Tamam := Sayac.Q;", "Mevcut_Deger := Sayac.CV;"]
        bas = [f"Basamak 1: {pals} yükselen kenarı Sayac (CTU) sayma girişi, {sf} sıfırlama girişi, hedef {pv}.", "Basamak 2: Sayac.Q, Hedef_Tamam bobini."]
        ac = f"Hedef {pv}; CTU yükselen kenarla sayar, hedefe ulaşınca Q 1 olur. Sayıcı değeri güç kesilince saklanmaz, kalıcı (retentive) yapılması gerekiyorsa PLC'de ayrıca ayarlanmalıdır."
        return _cik(kod, bas, ac)
    elif sab == "gecikme":
        g = _ad(p, "giris_adi", "Giris")
        c = _ad(p, "cikis_adi", "Cikis")
        s = _num(p, "gecikme_suresi_s", 3.0, 0, 86400, "Gecikme süresi")
        kod = ["VAR T_Gecikme : TON; END_VAR", f"(* {g} girişi {_f(s)} s gecikmeyle {c} çıkışını açar *)", f"T_Gecikme(IN := {g}, PT := {_sure(s)});", f"{c} := T_Gecikme.Q;"]
        bas = [f"Basamak 1: {g}, T_Gecikme (TON, {_sure(s)}) zamanlayıcısı.", f"Basamak 2: T_Gecikme.Q, {c} bobini."]
        ac = f"Açma gecikmeli (TON): giriş {_f(s)} s kesintisiz 1 kalırsa çıkış açılır, giriş 0 olunca çıkış hemen kapanır."
        return _cik(kod, bas, ac)
    elif sab == "karsilikli_kilit":
        m1 = _ad(p, "motor_adi", "Motor_1")
        m2 = _ad(p, "motor2_adi", "Motor_2")
        if m1 == m2:
            raise _Hata("İki motorun adı farklı olmalı; kod üretilemedi.")
        b1, d1 = f"{m1}_Start", f"{m1}_Stop"
        b2, d2 = f"{m2}_Start", f"{m2}_Stop"
        kod = [f"(* {m1} ve {m2} aynı anda çalışmaz; durdur girişleri NC (sağlamken 1) *)",
               f"{m1} := ({b1} OR {m1}) AND {d1} AND NOT {m2};",
               f"{m2} := ({b2} OR {m2}) AND {d2} AND NOT {m1};"]
        bas = [f"Basamak 1: ({b1} paralel {m1} mühür) seri {d1} seri NOT {m2}, sonda {m1} bobini.",
               f"Basamak 2: ({b2} paralel {m2} mühür) seri {d2} seri NOT {m1}, sonda {m2} bobini."]
        ac = ("Girişler adı verilen sabit adlarla üretildi, sahadaki adlarına göre değiştir. Aynı taramada iki başlat basılırsa ilk basamak öncelik kazanır; "
              "güç devresinde de (ör. ters çalışma kontaktörlerinde) donanım kilidi bulunmalıdır, yazılım kilidi tek başına emniyet sayılmaz.")
        return _cik(kod, bas, ac)
    else:
        raise _Hata("Şablon motor_baslat_durdur, yildiz_ucgen, seviye_kontrol, sayici, gecikme ya da karsilikli_kilit olmalı; kod üretilemedi.")
    return _cik(kod, bas, ac)


def _f(x: float, nd: int = 1) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _cik(kod: list, bas: list, ac: str) -> str:
    return (f"{ac} Genel bir ST şablonudur, hedef PLC'de derle, simüle et ve acil durdurmayı donanımda çöz. ST kodu:\n" + "\n".join(kod)
            + "\nLadder basamakları (metin):\n" + "\n".join(bas))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "io_listesi":
            return _io(p)
        if islem == "st_kod":
            return _st(p)
        return "Geçerli bir işlem belirlenemedi. İşlemler: io_listesi, st_kod."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
