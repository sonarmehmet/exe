"""Araç kaydı: `from jarvis.tools import registry`."""

from .builtin import build
from .registry import Registry, Tool, ToolContext, looks_like_error

registry: Registry = build()

# Bilgisayara müdahale araçları (dosyada/ekranda yazı değiştirme, yazma, kısayol, kaydırma). Kaynak .py olarak
# durur, .pyc modüllerine dokunmaz. Yüklenemezse uygulama bu araçlar olmadan açılır.
try:
    from .. import computer as _computer

    _computer.register(registry)
except Exception as _exc:  # pragma: no cover
    from ..log import log as _log

    _log("bilgisayar araçları yüklenemedi:", repr(_exc))

# Kendi kendini geliştirme (yetenek ekleme, kaynak düzenleme, geri alma) ve kullanıcının eklentileri (DATA_DIR/plugins).
try:
    from .. import selfdev as _selfdev

    _selfdev.register(registry)
except Exception as _exc:  # pragma: no cover
    from ..log import log as _log2

    _log2("selfdev araçları yüklenemedi:", repr(_exc))

# Ekran kart paneli (haber, son dosyalar, genel kartlar) ve sesle gezinme.
try:
    from .. import cards as _cards

    _cards.register(registry)
except Exception as _exc:  # pragma: no cover
    from ..log import log as _log3

    _log3("kart paneli araçları yüklenemedi:", repr(_exc))

# Office: Word / Excel / PowerPoint oluşturma, okuma, düzenleme (ek paket gerekmez).
try:
    from .. import office as _office

    _office.register(registry)
except Exception as _exc:  # pragma: no cover
    from ..log import log as _log4

    _log4("office araçları yüklenemedi:", repr(_exc))

# Metraj ve teklif: DXF özeti / yazıları / metraj Excel'i, birim fiyatlı teklif, fiyat listesi.
try:
    from .. import takeoff as _takeoff

    _takeoff.register(registry)
except Exception as _exc:  # pragma: no cover
    from ..log import log as _log5

    _log5("metraj araçları yüklenemedi:", repr(_exc))

# Mekanik tesisat hesapları: boru çapı, basınç kaybı, pompa, genleşme tankı, sprinkler hidroliği, kanal/fan.
try:
    from .. import mep as _mep

    _mep.register(registry)
except Exception as _exc:  # pragma: no cover
    from ..log import log as _log6

    _log6("tesisat hesap araçları yüklenemedi:", repr(_exc))

# Ekran form paneli: "ısı pompası hesabı yap" → kartta seçimler ve sayı kutuları.
try:
    from .. import forms as _forms

    _forms.register(registry)
except Exception as _exc:  # pragma: no cover
    from ..log import log as _log7

    _log7("form paneli araçları yüklenemedi:", repr(_exc))

__all__ = ["registry", "Registry", "Tool", "ToolContext", "looks_like_error"]
