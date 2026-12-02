from __future__ import annotations

import sys


def native_backends():
    if sys.platform == "darwin":
        from .macos_backend import MacOSHotkeyBackend, MacOSMouseBackend
        return MacOSMouseBackend(), MacOSHotkeyBackend()
    if sys.platform == "win32":
        from .windows_backend import WindowsHotkeyBackend, WindowsMouseBackend
        return WindowsMouseBackend(), WindowsHotkeyBackend()
    raise OSError("TapFlow 桌面版支持 Windows 和 macOS")
