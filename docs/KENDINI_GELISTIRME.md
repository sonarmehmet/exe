# JARVIS: ikinci beyin ve kendini geliştirme sistemi

Amaç: JARVIS her gün biraz daha iyi olsun, öğrendiğini unutmasın, ama kullanıcının haberi olmadan kendi kodunu değiştirmesin.

## Döngü

```
 GÖZLE ──► ÖNER ──► ONAYLAT ──► UYGULA ──► DOĞRULA ──► KAYDET ──► ÖĞREN
   ▲                                                                │
   └────────────────────────────────────────────────────────────────┘
```

| Aşama | Kim yapar | Nasıl |
|---|---|---|
| Gözle | `oz_gelisim incele` | `jarvis.log` taranır, tekrar eden hatalar imzalanıp sayılır (≥2 kez) ve kuyruğa yazılır. Konuşmadaki "öyle değil" düzeltmeleri `ders` ile eklenir. |
| Öner | model | `oz_gelisim fikir` ile kuyruğa; günün ilk konuşmasında en önemli madde tek cümleyle anılır. |
| Onaylat | kullanıcı | "Evet, yap" demeden kod değişmez. `add_ability` zaten Windows onay penceresi açar. |
| Uygula | `selfdev` | `add_ability` (yeni eklenti), `modify_source` (kaynak). Her değişiklik kayıtlıdır, açılışta bozulursa kendiliğinden geri alınır. |
| Doğrula | model | Değişiklikten sonra işi bir kez dener; `list_changes` ile kaydı kontrol eder. |
| Kaydet | `oz_gelisim sonuc` | Madde `uygulandi / reddedildi / ertelendi` olur, değişiklik numarası yazılır. Uygulanan düzeltmeden sonra hata ≥3 kez görülürse madde yeniden açılır. |
| Öğren | `oz_gelisim ders`, `obsidian_beyin ogren` | Ders notu `Ders - …` olarak beyne yazılır; bir sonraki oturumda `ozet` ile görülür. |

## Beyin (Obsidian)

- Tek doğruluk kaynağı yerel klasördür: `DATA_DIR/beyin/*.md`. Obsidian bağlıysa (`obsidian_beyin bagla`) aynı notlar `<kasa>/JARVIS/Beyin/` altına da yazılır; JARVIS kasadaki diğer notlara dokunmaz.
- Her `ogren` notu otomatik bağlanır: metinde adı geçen eski notlara ve o günün dinleme notuna `[[bağlantı]]` eklenir; böylece Obsidian grafiği kendiliğinden örülür.
- `Gelişim Kuyruğu.md` kuyruğu ve dersleri bağlantılı gösterir (açık / ertelenen / kapananlar).
- `obsidian_beyin ac` Obsidian'ı kasada (istenirse belirli notta) açar. MCP gerekmez.
- Arama (`ara`) hem beyin notlarını hem arkada dinlenen konuşmaları tarar.

## Güvenlik sınırları

1. Gözlem ve öneri otomatik, **kod değişimi yalnız kullanıcı onayıyla**.
2. Dinleme ve beyin yerelde kalır; parola, anahtar ve hex/anahtar benzeri diziler günlük taramasında `<gizli>` olarak maskelenir.
3. Hata imzaları yol ve sayıları soyar; ham günlük satırı değil imza saklanır.
4. Kuyruk 200 madde, ders 100 kayıtla sınırlıdır.
5. Her değişiklik geri alınabilir (`revert_change`); bozulan değişiklik açılışta kendiliğinden geri alınır.

## Bilinen sınırlar

- Günlük taraması yalnızca günlüğe yazılan hataları görür; sessiz yanlışlar için kullanıcı düzeltmesi (`ders`) gerekir.
- Model kendi kodunu yalnızca kaynaktan çalışırken okuyabilir; çekirdek modüller `.pyc` olduğu için `read_source` onları okuyamaz.
- Obsidian'ı açma yalnızca Windows'ta ve Obsidian kuruluyken çalışır.
