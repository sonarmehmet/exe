# referans/

`decompile_basarisiz/` altında, derlenmiş programdan geri çıkarılırken **çözülemeyen** 47 kaynak dosyanın
kalıntıları (`*.py.broken`) durur. Yapı `jarvis/` ile aynıdır (ör. `jarvis/app.py.broken` →
`decompile_basarisiz/app.py.broken`).

Bunlar çalışmaz, derlenmez; yalnızca ilgili `jarvis/**/*.pyc` modülünü yeniden yazarken mantığı okumak
için referanstır. Paket bunlara bağımlı değildir.
