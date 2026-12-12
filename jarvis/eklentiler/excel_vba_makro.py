"""Excel VBA makro şablonları, formül önerisi (İngilizce/Türkçe adlarıyla) ve VBA kod denetimi (S090). Kod çalıştırmaz."""

from __future__ import annotations

import json
import re

PLUGIN = {
    "name": "excel_vba_makro",
    "description": (
        "Excel için VBA makro ve formül yardımcısı; hiçbir şeyi ÇALIŞTIRMAZ, metin üretir. "
        "islem=makro: hazır VBA makro şablonu; tur: bos_satir_sil, tekrar_sil, sayfalari_birlestir, pdf_kaydet, klasordeki_dosyalar, sutun_bicimle, kosullu_renk, satirlari_dolas, sayfa_yedekle, her_sayfaya_basliklar. "
        "Şablonlardaki sayfa adı, sütun ve aralıklar yer tutucudur; sayfa, sutun ve aralik parametreleri verilirse koda işlenir. Kullanım: Alt+F11, Insert > Module, yapıştır, .xlsm olarak kaydet. "
        "islem=formul: ihtiyaca göre formül önerir; tur: kosullu_toplam, kosullu_say, kosullu_ortalama, arama, coklu_arama, tarih_fark, metin_birlestir, eger_ic_ice, benzersiz_liste, yuvarla, bos_degilse, yuzde, sirala_filtre; aralik/kriter yer tutucuları parametreyle değiştirilir. "
        "Her formül hem İngilizce adlarıyla (virgüllü) hem Türkçe Excel adlarıyla (noktalı virgüllü) yazılır. "
        "islem=cevir: verilen İngilizce formülü Türkçe Excel yazımına (ya da tersine, yon=tr_en) çevirir. "
        "islem=kontrol: VBA kodunu statik denetler (Option Explicit, Sub/If/For/With blok dengesi, On Error Resume Next, Select/Activate kullanımı, sabit yol, tehlikeli çağrılar: Shell, Kill, WScript, URLDownloadToFile). "
        "Örnekler: 'boş satırları silen makro', 'koşullu toplam formülü', 'bu formülü Türkçe Excel e çevir', 'bu VBA koduna bak'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["makro", "formul", "cevir", "kontrol"], "description": "Yapılacak işlem."},
            "tur": {"type": "string", "description": "Makro ya da formül şablon adı."},
            "sayfa": {"type": "string", "description": "Sayfa adı."},
            "sutun": {"type": "string", "description": "Sütun harfi (ör. A)."},
            "aralik": {"type": "string", "description": "Aralık (ör. B2:B100)."},
            "kriter": {"type": "string", "description": "Formül kriteri hücresi ya da değeri."},
            "formul": {"type": "string", "description": "cevir için formül metni."},
            "yon": {"type": "string", "description": "en_tr (varsayılan) ya da tr_en."},
            "kod": {"type": "string", "description": "kontrol için VBA kodu."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _sayfa(p) -> str:
    s = str(p.get("sayfa") or "Sayfa1").strip()
    if re.search(r'["\r\n]', s) or len(s) > 31:
        raise _Hata("Sayfa adı en çok 31 karakter olmalı ve tırnak içermemeli; işlem yapılmadı.")
    return s


def _sutun(p) -> str:
    s = str(p.get("sutun") or "A").strip().upper()
    if not re.fullmatch(r"[A-Z]{1,3}", s):
        raise _Hata("Sütun harf olmalı (A, B, AA); işlem yapılmadı.")
    return s


def _aralik(p, varsayilan="A2:A100") -> str:
    s = str(p.get("aralik") or varsayilan).strip().upper().replace("$", "")
    if not re.fullmatch(r"[A-Z]{1,3}\d{1,7}(:[A-Z]{1,3}\d{1,7})?", s):
        raise _Hata("Aralık A2:A100 biçiminde olmalı; işlem yapılmadı.")
    return s


def _makro_kod(t: str, sayfa: str, sutun: str) -> tuple:
    S = sayfa
    if t == "bos_satir_sil":
        return ("Seçili sayfadaki tamamen boş satırları siler (aşağıdan yukarı döner)", f'''Option Explicit

Sub BosSatirlariSil()
    Dim ws As Worksheet, son As Long, i As Long, silinen As Long
    Set ws = ThisWorkbook.Worksheets("{S}")
    son = ws.UsedRange.Rows(ws.UsedRange.Rows.Count).Row
    Application.ScreenUpdating = False
    For i = son To 1 Step -1
        If Application.WorksheetFunction.CountA(ws.Rows(i)) = 0 Then
            ws.Rows(i).Delete
            silinen = silinen + 1
        End If
    Next i
    Application.ScreenUpdating = True
    MsgBox silinen & " boş satır silindi."
End Sub''')
    if t == "tekrar_sil":
        return (f"{sutun} sütununa göre tekrar eden satırları siler (ilk kayıt kalır). Önce dosyanın yedeğini al", f'''Option Explicit

Sub TekrarlariSil()
    Dim ws As Worksheet
    Set ws = ThisWorkbook.Worksheets("{S}")
    ws.UsedRange.RemoveDuplicates Columns:=ws.Range("{sutun}1").Column, Header:=xlYes
    MsgBox "Tekrarlar silindi."
End Sub''')
    if t == "sayfalari_birlestir":
        return ("Tüm sayfaları 'Birlesik' sayfasına alt alta ekler (başlık satırı ilk sayfadan alınır, tüm sayfaların aynı sütun düzeninde olduğu varsayılır)", '''Option Explicit

Sub SayfalariBirlestir()
    Dim ws As Worksheet, hedef As Worksheet, sonSatir As Long, ilk As Boolean
    Application.DisplayAlerts = False
    On Error Resume Next
    ThisWorkbook.Worksheets("Birlesik").Delete
    On Error GoTo 0
    Application.DisplayAlerts = True
    Set hedef = ThisWorkbook.Worksheets.Add(After:=ThisWorkbook.Worksheets(ThisWorkbook.Worksheets.Count))
    hedef.Name = "Birlesik"
    ilk = True
    For Each ws In ThisWorkbook.Worksheets
        If ws.Name <> "Birlesik" Then
            sonSatir = ws.Cells(ws.Rows.Count, 1).End(xlUp).Row
            If sonSatir >= 1 Then
                If ilk Then
                    ws.UsedRange.Copy hedef.Cells(1, 1)
                    ilk = False
                Else
                    ws.UsedRange.Offset(1, 0).Resize(ws.UsedRange.Rows.Count - 1).Copy _
                        hedef.Cells(hedef.Cells(hedef.Rows.Count, 1).End(xlUp).Row + 1, 1)
                End If
            End If
        End If
    Next ws
    MsgBox "Sayfalar birleştirildi."
End Sub''')
    if t == "pdf_kaydet":
        return ("Etkin sayfayı çalışma kitabının yanına PDF olarak kaydeder (var olan dosyanın üzerine yazar)", f'''Option Explicit

Sub SayfayiPdfKaydet()
    Dim yol As String
    yol = ThisWorkbook.Path & Application.PathSeparator & "{S}.pdf"
    ThisWorkbook.Worksheets("{S}").ExportAsFixedFormat Type:=xlTypePDF, Filename:=yol, Quality:=xlQualityStandard
    MsgBox "Kaydedildi: " & yol
End Sub''')
    if t == "klasordeki_dosyalar":
        return ("Seçtiğin klasördeki dosyaları (ad, boyut, tarih) yeni sayfaya listeler", '''Option Explicit

Sub KlasordekiDosyalariListele()
    Dim fd As FileDialog, klasor As String, dosya As String, ws As Worksheet, satir As Long
    Set fd = Application.FileDialog(msoFileDialogFolderPicker)
    If fd.Show <> -1 Then Exit Sub
    klasor = fd.SelectedItems(1) & Application.PathSeparator
    Set ws = ThisWorkbook.Worksheets.Add
    ws.Range("A1:C1").Value = Array("Ad", "Boyut (bayt)", "Değiştirilme")
    satir = 2
    dosya = Dir(klasor & "*.*")
    Do While dosya <> ""
        ws.Cells(satir, 1).Value = dosya
        ws.Cells(satir, 2).Value = FileLen(klasor & dosya)
        ws.Cells(satir, 3).Value = FileDateTime(klasor & dosya)
        satir = satir + 1
        dosya = Dir
    Loop
    ws.Columns("A:C").AutoFit
End Sub''')
    if t == "sutun_bicimle":
        return (f"{sutun} sütunundaki sayıları iki ondalıklı, binlik ayraçlı biçime çevirir ve başlığı kalın yapar", f'''Option Explicit

Sub SutunuBicimle()
    Dim ws As Worksheet, son As Long
    Set ws = ThisWorkbook.Worksheets("{S}")
    son = ws.Cells(ws.Rows.Count, "{sutun}").End(xlUp).Row
    ws.Range("{sutun}2:{sutun}" & son).NumberFormat = "#,##0.00"
    ws.Range("{sutun}1").Font.Bold = True
    ws.Columns("{sutun}").AutoFit
End Sub''')
    if t == "kosullu_renk":
        return (f"{sutun} sütununda 0'dan küçükleri kırmızı, büyükleri yeşil boyar (döngüyle, sabit renk)", f'''Option Explicit

Sub DegerlereGoreRenklendir()
    Dim ws As Worksheet, hucre As Range, son As Long
    Set ws = ThisWorkbook.Worksheets("{S}")
    son = ws.Cells(ws.Rows.Count, "{sutun}").End(xlUp).Row
    For Each hucre In ws.Range("{sutun}2:{sutun}" & son)
        If IsNumeric(hucre.Value) And Not IsEmpty(hucre.Value) Then
            If hucre.Value < 0 Then
                hucre.Interior.Color = RGB(255, 199, 206)
            ElseIf hucre.Value > 0 Then
                hucre.Interior.Color = RGB(198, 239, 206)
            End If
        End If
    Next hucre
End Sub''')
    if t == "satirlari_dolas":
        return ("Veri satırlarını tek tek dolaşan iskelet; işini döngü içine yaz", f'''Option Explicit

Sub SatirlariDolas()
    Dim ws As Worksheet, i As Long, son As Long
    Set ws = ThisWorkbook.Worksheets("{S}")
    son = ws.Cells(ws.Rows.Count, "{sutun}").End(xlUp).Row
    For i = 2 To son
        ' TODO: ws.Cells(i, 1).Value gibi hücrelerle işini yap
        Debug.Print i, ws.Cells(i, 1).Value
    Next i
End Sub''')
    if t == "sayfa_yedekle":
        return ("Çalışma kitabının yedeğini tarih ve saatle aynı klasöre kaydeder", '''Option Explicit

Sub KitabiYedekle()
    Dim yol As String
    yol = ThisWorkbook.Path & Application.PathSeparator & _
          Replace(ThisWorkbook.Name, ".xlsm", "") & "_yedek_" & Format(Now, "yyyymmdd_hhnnss") & ".xlsm"
    ThisWorkbook.SaveCopyAs yol
    MsgBox "Yedek alındı: " & yol
End Sub''')
    if t == "her_sayfaya_basliklar":
        return ("Her sayfanın ilk satırını başlık olarak kalın yapar, dondurur ve yazdırmada tekrarlar", '''Option Explicit

Sub BasliklariDuzenle()
    Dim ws As Worksheet
    For Each ws In ThisWorkbook.Worksheets
        ws.Rows(1).Font.Bold = True
        ws.PageSetup.PrintTitleRows = "$1:$1"
        ws.Activate
        ActiveWindow.FreezePanes = False
        ws.Range("A2").Select
        ActiveWindow.FreezePanes = True
    Next ws
End Sub''')
    return None


_MAKROLAR = ["bos_satir_sil", "tekrar_sil", "sayfalari_birlestir", "pdf_kaydet", "klasordeki_dosyalar", "sutun_bicimle", "kosullu_renk", "satirlari_dolas", "sayfa_yedekle", "her_sayfaya_basliklar"]


def _makro(p: dict) -> str:
    t = str(p.get("tur") or "").strip().lower()
    if t not in _MAKROLAR:
        raise _Hata("tur şunlardan biri olmalı: " + ", ".join(_MAKROLAR) + ". İşlem yapılmadı.")
    ac, kod = _makro_kod(t, _sayfa(p), _sutun(p))
    return f"{ac}.\nKullanım: Alt+F11, Insert > Module, yapıştır, dosyayı .xlsm kaydet; makrolar çalışmadan önce dosyanın yedeğini al.\n\n{kod}"


def _formul_sablon(t: str, a: str, k: str):
    aralik = a
    ilk = a.split(":")[0]
    x = {
        "kosullu_toplam": (f"=SUMIF({aralik},{k},C2:C100)", "Koşula uyan satırların C sütunundaki değerlerini toplar (toplam aralığı C2:C100 yer tutucudur, aynı uzunlukta olmalı). Birden çok koşul için SUMIFS."),
        "kosullu_say": (f"=COUNTIF({aralik},{k})", "Koşula uyan hücre sayısı. Birden çok koşul için COUNTIFS."),
        "kosullu_ortalama": (f"=AVERAGEIF({aralik},{k},C2:C100)", "Koşula uyanların ortalaması (C2:C100 yer tutucu)."),
        "arama": (f"=VLOOKUP({k},A2:D100,2,FALSE)", "Aranan değeri tablonun ilk sütununda tam eşleşmeyle bulur, 2. sütunu getirir. Yeni Excel'de XLOOKUP daha esnektir."),
        "coklu_arama": (f"=INDEX(C2:C100,MATCH(1,(A2:A100={k})*(B2:B100=\"x\"),0))", "İki koşulla arama (dizi formülü; eski Excel'de Ctrl+Shift+Enter). Yer tutucu sütunları kendine göre değiştir."),
        "tarih_fark": (f"=DATEDIF({ilk},TODAY(),\"d\")", "Hücredeki tarih ile bugün arasındaki gün sayısı; \"m\" ay, \"y\" yıl verir."),
        "metin_birlestir": (f"=TEXTJOIN(\" \",TRUE,{aralik})", "Aralıktaki dolu hücreleri boşlukla birleştirir (Excel 2019+). Eski sürümde & ile birleştir."),
        "eger_ic_ice": (f"=IF({ilk}>=90,\"A\",IF({ilk}>=70,\"B\",\"C\"))", "İç içe koşul; sınırları ve sonuçları kendine göre değiştir. Çok koşulda IFS düşün."),
        "benzersiz_liste": (f"=UNIQUE({aralik})", "Tekrarsız liste (Excel 365/2021). Eski sürümde Veri > Yinelenenleri Kaldır."),
        "yuvarla": (f"=ROUND({ilk},2)", "İki ondalığa yuvarlar; yukarı için ROUNDUP, aşağı için ROUNDDOWN."),
        "bos_degilse": (f"=IF({ilk}=\"\",\"\",{ilk}*2)", "Hücre boşsa boş bırakır, doluysa hesaplar (hata ve sıfır görünümünü önler). Hataları gizlemek için IFERROR."),
        "yuzde": (f"={ilk}/SUM({aralik})", "Hücrenin toplam içindeki payı; hücre biçimini yüzde yap."),
        "sirala_filtre": (f"=SORT(FILTER(A2:C100,B2:B100>0),3,-1)", "B>0 olan satırları süzer ve 3. sütuna göre büyükten küçüğe sıralar (Excel 365/2021)."),
    }
    return x.get(t)


_EN_TR = {
    "SUMIFS": "ÇOKETOPLA", "SUMIF": "ETOPLA", "COUNTIFS": "ÇOKEĞERSAY", "COUNTIF": "EĞERSAY", "AVERAGEIF": "EĞERORTALAMA", "AVERAGE": "ORTALAMA",
    "VLOOKUP": "DÜŞEYARA", "HLOOKUP": "YATAYARA", "XLOOKUP": "ÇAPRAZARA", "INDEX": "İNDİS", "MATCH": "KAÇINCI", "IFERROR": "EĞERHATA", "IFS": "ÇOKEĞER", "IF": "EĞER",
    "AND": "VE", "OR": "YADA", "NOT": "DEĞİL", "SUM": "TOPLA", "COUNTA": "BAĞ_DEĞ_DOLU_SAY", "COUNT": "BAĞ_DEĞ_SAY", "MAX": "MAK", "MIN": "MİN", "ROUNDUP": "YUKARIYUVARLA", "ROUNDDOWN": "AŞAĞIYUVARLA", "ROUND": "YUVARLA",
    "TODAY": "BUGÜN", "NOW": "ŞİMDİ", "DATEDIF": "ETARİHLİ", "DATE": "TARİH", "TEXTJOIN": "METİNBİRLEŞTİR", "CONCATENATE": "BİRLEŞTİR", "CONCAT": "BİRLEŞTİR", "LEFT": "SOL", "RIGHT": "SAĞ", "MID": "PARÇAAL", "LEN": "UZUNLUK",
    "TRIM": "KIRP", "UPPER": "BÜYÜKHARF", "LOWER": "KÜÇÜKHARF", "TEXT": "METNEÇEVİR", "VALUE": "SAYIYAÇEVİR", "SORT": "SIRALA", "FILTER": "FİLTRELE", "UNIQUE": "BENZERSİZ", "ISBLANK": "EBOŞSA", "ISNUMBER": "ESAYIYSA", "ISERROR": "EHATA", "ABS": "MUTLAK",
    "OFFSET": "KAYDIR", "INDIRECT": "DOLAYLI", "CHOOSE": "ELEMAN", "SUMPRODUCT": "TOPLA.ÇARPIM", "SUBSTITUTE": "YERİNEKOY", "FIND": "BUL", "SEARCH": "MBUL", "MEDIAN": "ORTANCA", "LARGE": "BÜYÜK", "SMALL": "KÜÇÜK", "RANK": "RANK", "YEAR": "YIL", "MONTH": "AY", "DAY": "GÜN",
    "WEEKDAY": "HAFTANINGÜNÜ", "EOMONTH": "SERİAY", "NETWORKDAYS": "TAMİŞGÜNÜ", "ROW": "SATIR", "COLUMN": "SÜTUN", "TRUE": "DOĞRU", "FALSE": "YANLIŞ", "PMT": "DEVRESEL_ÖDEME", "TRANSPOSE": "DEVRİK_DÖNÜŞÜM",
}
_TR_EN = {v: k for k, v in _EN_TR.items()}


def _cevir_f(f: str, yon: str) -> str:
    f = f.strip()
    if not f.startswith("="):
        f = "=" + f
    parcalar = re.split(r'("(?:[^"]|"")*")', f)
    tablo = _EN_TR if yon == "en_tr" else _TR_EN
    out = []
    for i, s in enumerate(parcalar):
        if i % 2 == 1:
            out.append(s)
            continue
        if yon == "en_tr":
            s = s.replace(";", "\u0001").replace(",", ";")
            s = s.replace("\u0001", ";")
        else:
            s = s.replace(",", "\u0001").replace(";", ",").replace("\u0001", ",")
        s = re.sub(r"(?<![\w.$!'])([A-Za-zÇĞİÖŞÜçğıöşü_][\w.ÇĞİÖŞÜçğıöşü]*)(?=\()", lambda m: tablo.get(m.group(1).upper().replace("i", "İ") if yon == "tr_en" else m.group(1).upper(), m.group(1)), s)
        s = re.sub(r"\b(TRUE|FALSE)\b" if yon == "en_tr" else r"\b(DOĞRU|YANLIŞ)\b", lambda m: tablo.get(m.group(1), m.group(1)), s)
        out.append(s)
    return "".join(out)


def _formul(p: dict) -> str:
    t = str(p.get("tur") or "").strip().lower()
    sablonlar = ["kosullu_toplam", "kosullu_say", "kosullu_ortalama", "arama", "coklu_arama", "tarih_fark", "metin_birlestir", "eger_ic_ice", "benzersiz_liste", "yuvarla", "bos_degilse", "yuzde", "sirala_filtre"]
    if t not in sablonlar:
        raise _Hata("tur şunlardan biri olmalı: " + ", ".join(sablonlar) + ". İşlem yapılmadı.")
    a = _aralik(p)
    k = str(p.get("kriter") or "\"kriter\"").strip()
    if re.search(r"[\r\n]", k) or len(k) > 60:
        raise _Hata("Kriter geçersiz; işlem yapılmadı.")
    f, ac = _formul_sablon(t, a, k)
    return f"İngilizce Excel: {f}\nTürkçe Excel: {_cevir_f(f, 'en_tr')}\n{ac} Aralıklar yer tutucudur; kendi hücrelerine göre düzenle."


def _cevir(p: dict) -> str:
    f = str(p.get("formul") or "").strip()
    if not f or len(f) > 2000:
        raise _Hata("Formül (formul) gerekli (en çok 2000 karakter); işlem yapılmadı.")
    yon = str(p.get("yon") or "en_tr").lower()
    if yon not in ("en_tr", "tr_en"):
        raise _Hata("yon en_tr ya da tr_en olmalı; işlem yapılmadı.")
    return ("Türkçe Excel yazımı: " if yon == "en_tr" else "İngilizce Excel yazımı: ") + _cevir_f(f, yon) + "\nYalnız işlev adları ve ayırıcılar çevrilir; ondalık ayırıcı ve tırnak içi metinler değişmez. Excel sürümüne göre bazı işlevler (ÇAPRAZARA, SIRALA) yoktur."


def _kontrol(p: dict) -> str:
    k = str(p.get("kod") or "")
    if not k.strip():
        raise _Hata("VBA kodu (kod) gerekli; işlem yapılmadı.")
    if len(k) > 300000:
        raise _Hata("Kod çok uzun; işlem yapılmadı.")
    satirlar = k.replace("\r", "").split("\n")
    temiz = []
    for s in satirlar:
        s2 = re.sub(r'"(?:[^"]|"")*"', '""', s)
        s2 = re.sub(r"\s'.*$|^'.*$", "", s2).strip()
        temiz.append(s2)
    bul = []
    if not re.search(r"^\s*Option\s+Explicit", k, re.I | re.M):
        bul.append("Option Explicit yok; yazım hatalı değişken adları sessizce yeni değişken olur. Modülün başına ekle.")
    sayac = {"Sub": 0, "Function": 0, "If": 0, "For": 0, "With": 0, "Select": 0, "Do": 0, "While": 0}
    for i, s in enumerate(temiz, 1):
        if re.match(r"^(Public\s+|Private\s+|Friend\s+)?(Static\s+)?Sub\s+\w+", s, re.I):
            sayac["Sub"] += 1
        elif re.match(r"^End\s+Sub\b", s, re.I):
            sayac["Sub"] -= 1
        if re.match(r"^(Public\s+|Private\s+|Friend\s+)?(Static\s+)?Function\s+\w+", s, re.I):
            sayac["Function"] += 1
        elif re.match(r"^End\s+Function\b", s, re.I):
            sayac["Function"] -= 1
        if re.match(r"^If\b.*\bThen\s*$", s, re.I) or re.match(r"^If\b.*\bThen\s*_$", s, re.I):
            sayac["If"] += 1
        elif re.match(r"^End\s+If\b", s, re.I):
            sayac["If"] -= 1
        if re.match(r"^For\b", s, re.I):
            sayac["For"] += 1
        elif re.match(r"^Next\b", s, re.I):
            sayac["For"] -= 1
        if re.match(r"^With\b", s, re.I):
            sayac["With"] += 1
        elif re.match(r"^End\s+With\b", s, re.I):
            sayac["With"] -= 1
        if re.match(r"^Select\s+Case\b", s, re.I):
            sayac["Select"] += 1
        elif re.match(r"^End\s+Select\b", s, re.I):
            sayac["Select"] -= 1
        if re.match(r"^Do\b", s, re.I):
            sayac["Do"] += 1
        elif re.match(r"^Loop\b", s, re.I):
            sayac["Do"] -= 1
        if re.match(r"^While\b", s, re.I):
            sayac["While"] += 1
        elif re.match(r"^Wend\b", s, re.I):
            sayac["While"] -= 1
        if re.search(r"On\s+Error\s+Resume\s+Next", s, re.I):
            bul.append(f"Satır {i}: On Error Resume Next tüm hataları gizler; yalnız dar bir bölgede kullan ve ardından On Error GoTo 0 yaz.")
        if re.search(r"\.(Select|Activate)\b", s) or re.match(r"^(Selection|ActiveCell|ActiveSheet)\b", s):
            bul.append(f"Satır {i}: Select/Activate/Selection yavaş ve kırılgandır; nesneyi doğrudan kullan (ws.Range(\"A1\").Value = ...).")
        if re.search(r"\b[A-Za-z]:\\", k.split("\n")[i - 1]) and "yol" not in s.lower()[:0]:
            bul.append(f"Satır {i}: koda yazılmış sabit dosya yolu; ThisWorkbook.Path ya da FileDialog kullan.")
        if re.search(r"\b(Shell|Kill|RmDir|SetAttr)\b\s*[\(\w\"]|CreateObject\s*\(\s*\"(WScript|Scripting\.FileSystem|MSXML|WinHttp)|URLDownloadToFile|\.Run\b.*cmd", k.split("\n")[i - 1], re.I):
            bul.append(f"Satır {i}: dosya silme/komut çalıştırma/ağ indirme çağrısı (Shell, Kill, WScript, URLDownloadToFile...); kaynağını bilmediğin makroda çalıştırma, bilerek yazdıysan kontrollü kullan.")
        if re.search(r"Application\.ScreenUpdating\s*=\s*False", s, re.I) and not re.search(r"ScreenUpdating\s*=\s*True", k, re.I):
            bul.append(f"Satır {i}: ScreenUpdating kapatılıp hiç açılmıyor; hata olursa ekran donmuş kalır. Sonda True yap.")
        if re.search(r"\bActiveWorkbook\b", s):
            bul.append(f"Satır {i}: ActiveWorkbook kullanıcı başka kitaba geçince yanlış kitabı gösterir; ThisWorkbook tercih et.")
    for ad, n in sayac.items():
        if n > 0:
            bul.append(f"{ad} bloğu kapatılmamış ({n} eksik).")
        elif n < 0:
            bul.append(f"Fazla kapanış: {ad} bloğu {-n} kez fazla kapatılmış.")
    if not re.search(r"^\s*(Public\s+|Private\s+)?(Sub|Function)\s+\w+", k, re.I | re.M):
        bul.append("Hiç Sub ya da Function bulunamadı.")
    gor, tek = set(), []
    for b in bul:
        if b not in gor:
            gor.add(b)
            tek.append(b)
    if not tek:
        return f"{len(satirlar)} satır VBA denetlendi: yaygın sorun bulunamadı. (Statik denetimdir; kod çalıştırılmadı, mantık hataları bulunmaz.)"
    return f"{len(satirlar)} satır denetlendi, {len(tek)} bulgu:\n" + "\n".join(f"{i}) {b}" for i, b in enumerate(tek[:25], 1)) + "\nStatik denetimdir; yanlış alarm olabilir, kod çalıştırılmadı."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"makro": _makro, "formul": _formul, "cevir": _cevir, "kontrol": _kontrol}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: makro, formul, cevir, kontrol."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
