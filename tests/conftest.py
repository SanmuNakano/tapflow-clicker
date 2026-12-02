from __future__ import annotations

import os
import sys

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"


@pytest.fixture(scope="session")
def app():
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication
    application = QApplication.instance() or QApplication([])
    family = {"darwin": "PingFang SC", "win32": "Microsoft YaHei UI"}.get(sys.platform, "DejaVu Sans")
    application.setFont(QFont(family, 10))
    application.setQuitOnLastWindowClosed(False)
    application.setStyle("Fusion")
    return application
