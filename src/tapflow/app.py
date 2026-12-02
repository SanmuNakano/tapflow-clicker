from __future__ import annotations

import argparse
import signal
import sys
from contextlib import closing, nullcontext
from typing import Optional

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .config import ConfigManager
from .engine import ClickEngine
from .platform import native_backends
from .single_instance import DEFAULT_SERVER_NAME, SingleInstanceGuard
from .ui import MainWindow


def main(argv: Optional[list[str]] = None, *, single_instance: bool = True,
         server_name: str = DEFAULT_SERVER_NAME) -> int:
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--no-single-instance", dest="single_instance", action="store_false",
                        default=single_instance)
    parser.add_argument("--server-name", default=server_name)
    options, qt_args = parser.parse_known_args(sys.argv if argv is None else argv)
    app = QApplication.instance()
    if app is None:
        if sys.platform == "win32":
            from .platform.windows_backend import enable_dpi_awareness
            enable_dpi_awareness()
        app = QApplication(qt_args)

    instance = closing(SingleInstanceGuard(options.server_name)) if options.single_instance else nullcontext()
    with instance as guard:
        try:
            if guard is not None and not guard.acquire():
                return 0
            mouse, hotkeys = native_backends()
        except OSError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        app.setFont(QFont("PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei UI", 10))
        app.setApplicationName("TapFlow 轻点")
        app.setQuitOnLastWindowClosed(False)
        app.setStyle("Fusion")
        window = MainWindow(mouse, hotkeys, ConfigManager(), engine=ClickEngine(mouse), guard=guard)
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
