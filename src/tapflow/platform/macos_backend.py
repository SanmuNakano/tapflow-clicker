from __future__ import annotations

import ctypes as C
import itertools
import subprocess
import sys
import threading
from functools import lru_cache
from typing import Callable, Optional

from .base import HotkeyBackend, HotkeySpec, MouseBackend, MouseButton, Point, normalize_key_name


class CGPoint(C.Structure):
    _fields_ = [("x", C.c_double), ("y", C.c_double)]


Ref = C.c_void_p
UInt = C.c_uint32
Status = C.c_int32
Handler = C.CFUNCTYPE(Status, Ref, Ref, Ref)


class EventTypeSpec(C.Structure):
    _fields_ = [("event_class", UInt), ("kind", UInt)]


class EventHotKeyID(C.Structure):
    _fields_ = [("signature", UInt), ("id", UInt)]


def _framework(name, path=None):
    if sys.platform != "darwin":
        raise OSError("此后端需要 macOS")
    path = path or (name + ".framework/" + name)
    return C.CDLL("/System/Library/Frameworks/" + path)


def _bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


@lru_cache()
def mouse_api():
    cg = _framework("CoreGraphics")
    _bind(cg, "CGEventCreate", Ref, Ref)
    _bind(cg, "CGEventGetLocation", CGPoint, Ref)
    _bind(cg, "CGEventCreateMouseEvent", Ref, Ref, UInt, CGPoint, UInt)
    _bind(cg, "CGEventCreateKeyboardEvent", Ref, Ref, C.c_uint16, C.c_bool)
    _bind(cg, "CGEventSetIntegerValueField", None, Ref, UInt, C.c_int64)
    _bind(cg, "CGEventPost", None, UInt, Ref)
    _bind(cg, "CGSessionCopyCurrentDictionary", Ref)
    release = _bind(_framework("CoreFoundation"), "CFRelease", None, Ref)
    trusted = _bind(_framework("ApplicationServices"), "AXIsProcessTrusted", C.c_bool)
    return cg, release, trusted


class MacOSMouseBackend(MouseBackend):
    def __init__(self):
        self.cg, self._cf_release, self.ax_trusted = mouse_api()

    def trusted(self) -> bool:
        return bool(self.ax_trusted())

    def open_settings(self) -> None:
        subprocess.Popen(["/usr/bin/open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])

    def position(self) -> Point:
        event = self.cg.CGEventCreate(None)
        if not event:
            raise OSError("无法读取鼠标位置")
        try:
            p = self.cg.CGEventGetLocation(event)
            return Point(round(p.x), round(p.y))
        finally:
            self._cf_release(event)

    def _post(self, kind, button, point, state):
        event = self.cg.CGEventCreateMouseEvent(None, kind, CGPoint(point.x, point.y), button)
        if not event:
            raise OSError("无法创建鼠标事件")
        try:
            if state:
                self.cg.CGEventSetIntegerValueField(event, 1, state)
                self.cg.CGEventSetIntegerValueField(event, 3, button)
            self.cg.CGEventPost(0, event)
        finally:
            self._cf_release(event)

    def move(self, point: Point) -> None:
        self._post(5, 0, point, 0)

    def button(self, button: MouseButton, down: bool, point: Point, state: int = 1) -> None:
        number, press, release = {MouseButton.LEFT: (0, 1, 2), MouseButton.RIGHT: (1, 3, 4),
                                  MouseButton.MIDDLE: (2, 25, 26)}[button]
        self._post(press if down else release, number, point, state)

    def _key_event(self, key: str, down: bool) -> None:
        event = self.cg.CGEventCreateKeyboardEvent(None, macos_key_keycode(key), down)
        if not event:
            raise OSError("无法创建键盘事件")
        try:
            self.cg.CGEventPost(0, event)  # kCGHIDEventTap
        finally:
            self._cf_release(event)

    def key_down(self, key: str) -> None:
        self._key_event(key, True)

    def key_up(self, key: str) -> None:
        self._key_event(key, False)


_KEYCODES = dict(zip("ASDFHGZXCVBQWERYT", (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17)))
_KEYCODES.update(dict(zip("123465", range(18, 24))))
_KEYCODES.update({"9": 25, "7": 26, "8": 28, "0": 29, "O": 31, "U": 32, "I": 34,
                  "P": 35, "L": 37, "J": 38, "K": 40, "N": 45, "M": 46})
_KEYCODES.update({"F" + str(i): code for i, code in
                  enumerate((122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111), 1)})
_KEYCODES.update({"Space": 49, "Enter": 36, "Tab": 48, "Esc": 53, "Backspace": 51,
                  "Up": 126, "Down": 125, "Left": 123, "Right": 124})


def macos_key_keycode(key: str) -> int:
    return _KEYCODES[normalize_key_name(key)]


def macos_keycode(spec: HotkeySpec):
    mods = {"Cmd": 1 << 8, "Shift": 1 << 9, "Alt": 1 << 11, "Ctrl": 1 << 12}
    return _KEYCODES[spec.key], sum(mods[m] for m in spec.modifiers)


@lru_cache()
def carbon_api():
    carbon = _framework("HIToolbox", "Carbon.framework/Frameworks/HIToolbox.framework/HIToolbox")
    _bind(carbon, "GetApplicationEventTarget", Ref)
    # InstallApplicationEventHandler is a C macro expanding to these two functions.
    _bind(carbon, "InstallEventHandler", Status, Ref, Handler, C.c_ulong,
          C.POINTER(EventTypeSpec), Ref, C.POINTER(Ref))
    _bind(carbon, "RegisterEventHotKey", Status, UInt, UInt, EventHotKeyID, Ref, UInt, C.POINTER(Ref))
    _bind(carbon, "UnregisterEventHotKey", Status, Ref)
    _bind(carbon, "RemoveEventHandler", Status, Ref)
    _bind(carbon, "GetEventParameter", Status, Ref, UInt, UInt, C.POINTER(UInt),
          C.c_ulong, C.POINTER(C.c_ulong), Ref)
    return carbon


def _fourcc(text):
    return int.from_bytes(text.encode("ascii"), "big")


class MacOSHotkeyBackend(HotkeyBackend):
    _ids = itertools.count(1)
    _installed = {}  # Retain native callback owners until Carbon has removed their handlers.

    def __init__(self):
        self._api = None
        self._handler, self._key = Ref(), Ref()
        self._proc = None

    def register(self, spec: HotkeySpec, callback: Callable[[], None]) -> Optional[str]:
        from PySide6.QtGui import QGuiApplication

        if threading.current_thread() is not threading.main_thread():
            return "快捷键需要在主线程注册"
        self.unregister()
        app = QGuiApplication.instance()
        if not isinstance(app, QGuiApplication) or app.platformName() != "cocoa":
            return "当前没有可注册全局快捷键的 macOS 桌面会话"
        try:
            cg, release, _ = mouse_api()
            session = cg.CGSessionCopyCurrentDictionary()
            if not session:
                return "当前无法连接 macOS 桌面会话"
            release(session)
            api = self._api = carbon_api()
            target = api.GetApplicationEventTarget()
            if not target:
                return "无法获取 macOS 应用事件目标"
            ident = EventHotKeyID(_fourcc("TpFl"), next(self._ids))
            event_type = EventTypeSpec(_fourcc("keyb"), 5)

            @Handler
            def dispatch(_next, event, _data):
                try:
                    found = EventHotKeyID()
                    result = api.GetEventParameter(event, _fourcc("----"), _fourcc("hkid"),
                                                   None, C.sizeof(found), None, C.byref(found))
                    if not result and (found.signature, found.id) == (ident.signature, ident.id):
                        callback()
                        return 0
                except Exception:
                    pass  # Python exceptions must never unwind through Carbon.
                return -9874

            self._proc = dispatch
            err = api.InstallEventHandler(target, dispatch, 1, C.byref(event_type), None, C.byref(self._handler))
            if not err:
                self._installed[id(self)] = self
                code, mods = macos_keycode(spec)
                err = api.RegisterEventHotKey(code, mods, ident, target, 0, C.byref(self._key))
            if err:
                self.unregister()
                return f"系统未能注册快捷键（{err}），请尝试其他组合"
            return None
        except (OSError, AttributeError, ValueError) as exc:
            self.unregister()
            return f"系统快捷键不可用（{exc}）"

    def unregister(self) -> None:
        if self._handler and threading.current_thread() is not threading.main_thread():
            raise RuntimeError("快捷键需要在主线程注销")
        if self._key:
            if self._api.UnregisterEventHotKey(self._key):
                raise OSError("无法注销 Carbon 快捷键")
            self._key = Ref()
        if self._handler:
            if self._api.RemoveEventHandler(self._handler):
                raise OSError("无法移除 Carbon 回调")
            self._handler = Ref()
        self._proc = None
        self._installed.pop(id(self), None)
