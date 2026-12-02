from __future__ import annotations

import ctypes as C
import sys
import threading
from typing import Callable, Optional

from .base import HotkeyBackend, HotkeySpec, MouseBackend, MouseButton, Point, normalize_key_name

DWORD, LONG, WORD = C.c_uint32, C.c_int32, C.c_uint16
PTR = C.c_size_t
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
_ARROW_VKS = {"Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28}
_SPECIAL_VKS = {"Space": 0x20, "Enter": 0x0D, "Tab": 0x09, "Esc": 0x1B, "Backspace": 0x08}


def windows_key_vk(key: str) -> tuple[int, bool]:
    key = normalize_key_name(key)
    if key in _ARROW_VKS:
        return _ARROW_VKS[key], True
    if key in _SPECIAL_VKS:
        return _SPECIAL_VKS[key], False
    if len(key) == 1:
        return ord(key), False
    return 0x70 + int(key[1:]) - 1, False


class MOUSEINPUT(C.Structure):
    _fields_ = [("dx", LONG), ("dy", LONG), ("mouseData", DWORD),
                ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", PTR)]


class KEYBDINPUT(C.Structure):
    _fields_ = [("wVk", WORD), ("wScan", WORD), ("dwFlags", DWORD),
                ("time", DWORD), ("dwExtraInfo", PTR)]


class HARDWAREINPUT(C.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]


class InputUnion(C.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(C.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("type", DWORD), ("data", InputUnion)]


class POINT(C.Structure):
    _fields_ = [("x", LONG), ("y", LONG)]


class MSG(C.Structure):
    _fields_ = [("hwnd", C.c_void_p), ("message", DWORD), ("wParam", PTR),
                ("lParam", C.c_ssize_t), ("time", DWORD), ("pt", POINT), ("lPrivate", DWORD)]


def _dll(name):
    if sys.platform != "win32":
        raise OSError("此后端需要 Windows")
    return C.WinDLL(name, use_last_error=True)


def _bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


def enable_dpi_awareness() -> None:
    user = _dll("user32")
    try:
        if _bind(user, "SetProcessDpiAwarenessContext", LONG, C.c_void_p)(C.c_void_p(-4)):
            return
    except AttributeError:
        pass
    _bind(user, "SetProcessDPIAware", LONG)()


def normalize_point(point: Point, left: int, top: int, width: int, height: int) -> Point:
    def axis(value, origin, extent):
        if extent <= 0:
            raise ValueError("显示器尺寸无效")
        pixel = max(0, min(extent - 1, value - origin))
        if pixel == 0:
            return 0
        if pixel == extent - 1:
            return 65535
        # Aim at the pixel centre (Windows maps 65536 bins across the desktop).
        return min(65535, ((2 * pixel + 1) * 65536) // (2 * extent))
    return Point(axis(point.x, left, width), axis(point.y, top, height))


class WindowsMouseBackend(MouseBackend):
    def __init__(self):
        user = _dll("user32")
        self.get_pos = _bind(user, "GetCursorPos", LONG, C.POINTER(POINT))
        self.metric = _bind(user, "GetSystemMetrics", C.c_int, C.c_int)
        self.send = _bind(user, "SendInput", DWORD, DWORD, C.POINTER(INPUT), C.c_int)
        self.map_key = _bind(user, "MapVirtualKeyW", C.c_uint, C.c_uint, C.c_uint)

    def position(self) -> Point:
        p = POINT()
        if not self.get_pos(C.byref(p)):
            raise C.WinError(C.get_last_error())
        return Point(p.x, p.y)

    def _input(self, flags: int, x: int = 0, y: int = 0) -> None:
        item = INPUT()
        item.mi = MOUSEINPUT(x, y, 0, flags, 0, 0)
        if self.send(1, C.byref(item), C.sizeof(INPUT)) != 1:
            raise OSError("Windows 未能发送鼠标输入，请检查目标窗口的权限级别")

    def move(self, point: Point) -> None:
        pos = normalize_point(point, *(self.metric(i) for i in (76, 77, 78, 79)))
        self._input(0x0001 | 0x8000 | 0x4000, pos.x, pos.y)

    def button(self, button: MouseButton, down: bool, point: Point, state: int = 1) -> None:
        flags = {MouseButton.LEFT: (2, 4), MouseButton.RIGHT: (8, 16),
                 MouseButton.MIDDLE: (32, 64)}
        self._input(flags[button][0 if down else 1])

    def _key_event(self, key: str, flags: int) -> None:
        vk, extended = windows_key_vk(key)
        scan = self.map_key(vk, 0)  # MAPVK_VK_TO_VSC
        if extended:
            flags |= KEYEVENTF_EXTENDEDKEY
        item = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags))
        if self.send(1, C.byref(item), C.sizeof(INPUT)) != 1:
            raise OSError("Windows 未能发送键盘输入，请检查目标窗口的权限级别")

    def key_down(self, key: str) -> None:
        self._key_event(key, 0)

    def key_up(self, key: str) -> None:
        self._key_event(key, KEYEVENTF_KEYUP)


def windows_keycode(spec: HotkeySpec):
    key, _ = windows_key_vk(spec.key)
    modifiers = {"Alt": 1, "Ctrl": 2, "Shift": 4, "Cmd": 8}
    return key, sum(modifiers[mod] for mod in spec.modifiers)


class WindowsHotkeyBackend(HotkeyBackend):
    def __init__(self):
        user = _dll("user32")
        msg_args = (C.POINTER(MSG), C.c_void_p, DWORD, DWORD)
        self.peek = _bind(user, "PeekMessageW", LONG, *msg_args, DWORD)
        self.get = _bind(user, "GetMessageW", LONG, *msg_args)
        self.post = _bind(user, "PostThreadMessageW", LONG, DWORD, DWORD, PTR, C.c_ssize_t)
        self.bind_key = _bind(user, "RegisterHotKey", LONG, C.c_void_p, C.c_int, DWORD, DWORD)
        self.unbind_key = _bind(user, "UnregisterHotKey", LONG, C.c_void_p, C.c_int)
        self.current_tid = _bind(_dll("kernel32"), "GetCurrentThreadId", DWORD)
        self.thread: Optional[threading.Thread] = None
        self.tid = 0

    def register(self, spec: HotkeySpec, callback: Callable[[], None]) -> Optional[str]:
        self.unregister()
        key, mods = windows_keycode(spec)
        ready = threading.Event()
        errors = []

        def listen():
            registered = False
            try:
                msg = MSG()
                self.peek(C.byref(msg), None, 0, 0, 0)  # Create the thread message queue.
                self.tid = self.current_tid()
                registered = self.bind_key(None, 1, mods | 0x4000, key)
                if not registered:
                    errors.append("快捷键被占用或被系统保留，请重新录制")
                    return
                ready.set()
                while self.get(C.byref(msg), None, 0, 0) > 0:
                    if msg.message == 0x0312 and msg.wParam == 1:
                        callback()
            except Exception as exc:
                errors.append(str(exc))
            finally:
                if registered:
                    self.unbind_key(None, 1)
                ready.set()

        self.thread = threading.Thread(target=listen, name="TapFlow-Hotkey")
        self.thread.start()
        ready.wait()
        if errors:
            self.thread.join()
            self.thread, self.tid = None, 0
            return errors[0]
        return None

    def unregister(self) -> None:
        if self.thread:
            if self.thread.is_alive() and self.tid:
                if not self.post(self.tid, 0x0012, 0, 0) and self.thread.is_alive():
                    raise OSError("无法关闭 Windows 快捷键消息循环")
            self.thread.join()
            self.thread, self.tid = None, 0
