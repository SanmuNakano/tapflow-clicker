from __future__ import annotations

import signal
import sys
from typing import Optional

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .config import ConfigManager
from .engine import ClickEngine
from .platform import native_backends
from .ui import MainWindow


def main(argv: Optional[list[str]] = None) -> int:
    app = QApplication.instance()
    if app is None:
        if sys.platform == "win32":
            from .platform.windows_backend import enable_dpi_awareness
            enable_dpi_awareness()
        app = QApplication(sys.argv if argv is None else argv)
    app.setFont(QFont("PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei UI", 10))
    app.setApplicationName("TapFlow 轻点")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")

    store = ConfigManager()
    try:
        mouse, hotkeys = native_backends()
    except OSError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    window = MainWindow(mouse, hotkeys, store, engine=ClickEngine(mouse))
    window.show()
    # Terminal interrupts should follow the same release path as the tray's Exit.
    def quit_from_signal(_signum, _frame):
        app.quit()

    handlers = {sig: signal.signal(sig, quit_from_signal) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        return app.exec()
    finally:
        for sig, previous in handlers.items():
            signal.signal(sig, previous)
        window.shutdown()
