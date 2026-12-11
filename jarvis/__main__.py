"""`python -m jarvis` ile başlatır."""

import sys

try:  # kendi kendini geliştirme koruması: önceki açılış çöktüyse doğrulanmamış değişiklikleri geri alır
    from . import selfdev as _selfdev

    _selfdev.boot_check()
except Exception:
    pass

_dinleme = None


def _dinleme_kur():
    """Arkada dinleme ("Jarvis" çağrısı, uyu/uyan, yerel notlar). Uygulama içe aktarılmadan ÖNCE, tek-örnek denetiminden SONRA.
    Hata verirse hiçbir şey değişmez."""
    global _dinleme
    try:
        from . import dinleme as _d

        _d.install()
        _dinleme = _d
    except Exception:
        _dinleme = None


def _dinleme_bagla():
    try:
        if _dinleme is not None:
            _dinleme.app_baglan(sys.modules.get("jarvis.app"))
    except Exception:
        pass


if sys.platform != "win32":
    _dinleme_kur()
    from .app import main

    _dinleme_bagla()
    sys.exit(main())
try:
    from .ui import win_window

    if not win_window.single_instance():
        from .log import log

        log("JARVIS zaten açık: var olan pencere öne getirildi")
        sys.exit(0)
    if sys.stderr is None:
        win_window.attach_streams()
    _dinleme_kur()
    from .app import main

    _dinleme_bagla()
    code = main()
except Exception:
    from .ui.win_window import fatal

    fatal()
    code = 1
sys.exit(code)
