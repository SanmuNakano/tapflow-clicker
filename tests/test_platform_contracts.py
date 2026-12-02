from __future__ import annotations

import ctypes as C
import importlib.util
import queue
import sys
import threading
from unittest.mock import Mock, call

import pytest

from tapflow.platform import macos_backend as mac
from tapflow.platform import windows_backend as win
from tapflow.platform.base import ClickMode, HotkeySpec, MouseButton, Point, SUPPORTED_KEYS, normalize_key_name


@pytest.mark.parametrize("name,canonical,vk,extended,code", [
    (" spaceBAR ", "Space", 0x20, False, 49), ("Return", "Enter", 0x0D, False, 36),
    ("TAB", "Tab", 0x09, False, 48), ("eScApE", "Esc", 0x1B, False, 53),
    ("Backspace", "Backspace", 0x08, False, 51), ("up", "Up", 0x26, True, 126),
    ("ArrowDown", "Down", 0x28, True, 125), ("LEFT", "Left", 0x25, True, 123),
    ("Right", "Right", 0x27, True, 124),
])
def test_single_key_names_and_native_codes(name, canonical, vk, extended, code):
    assert canonical in SUPPORTED_KEYS
    assert normalize_key_name(name) == canonical
    assert win.windows_key_vk(name) == (vk, extended)
    assert mac.macos_key_keycode(name) == code


def test_supported_single_key_set():
    specials = "Space Enter Tab Esc Backspace Up Down Left Right".split()
    expected = set(specials) | set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") | {f"F{i}" for i in range(1, 13)}
    assert SUPPORTED_KEYS == expected
    assert all(normalize_key_name(key.swapcase()) == key for key in expected)


@pytest.mark.parametrize("raw", ["", " ", "F0", "F13", "Ctrl+A", "Delete", None, 1])
def test_invalid_single_keys(raw):
    for convert in (normalize_key_name, mac.macos_key_keycode, win.windows_key_vk):
        with pytest.raises(ValueError):
            convert(raw)


@pytest.mark.parametrize("key,vk,scan,flags", [("up", 0x26, 0x48, 1), ("return", 0x0D, 0x1C, 0)])
def test_sendinput_keyboard_contract(monkeypatch, key, vk, scan, flags):
    user = Mock()
    monkeypatch.setattr(win, "_dll", lambda name: user)
    events = []

    def send(n, ptr, size):
        assert n == 1 and size == C.sizeof(win.INPUT)
        item = C.cast(ptr, C.POINTER(win.INPUT)).contents
        assert item.type == 1 and (item.ki.time, item.ki.dwExtraInfo) == (0, 0)
        events.append((item.ki.wVk, item.ki.wScan, item.ki.dwFlags))
        return 1

    user.MapVirtualKeyW.return_value = scan
    user.SendInput.side_effect = send
    backend = win.WindowsMouseBackend()
    backend.tap_key(key)
    assert user.MapVirtualKeyW.call_args_list == [call(vk, 0)] * 2
    assert events == [(vk, scan, flags), (vk, scan, flags | 2)]
    user.SendInput.side_effect = None
    user.SendInput.return_value = 0
    with pytest.raises(OSError):
        backend.key_up(key)


def test_quartz_keyboard_contract(monkeypatch):
    cg, release = Mock(), Mock()
    cg.CGEventCreateKeyboardEvent.side_effect = [51, 52, 53, None]
    monkeypatch.setattr(mac, "mouse_api", lambda: (cg, release, lambda: True))
    backend = mac.MacOSMouseBackend()
    backend.tap_key("Escape")
    cg.CGEventPost.side_effect = OSError("post failed")
    with pytest.raises(OSError, match="post failed"):
        backend.key_down("Space")
    with pytest.raises(OSError, match="创建键盘事件"):
        backend.key_up("Space")
    assert cg.CGEventCreateKeyboardEvent.call_args_list == [
        call(None, 53, True), call(None, 53, False), call(None, 49, True), call(None, 49, False),
    ]
    assert cg.CGEventPost.call_args_list == [call(0, event) for event in (51, 52, 53)]
    assert release.call_args_list == [call(event) for event in (51, 52, 53)]


@pytest.mark.parametrize("text,canonical,win_code,mac_code", [
    ("f6", "F6", (0x75, 0), (97, 0)),
    ("ctrl + shift + s", "Ctrl+Shift+S", (83, 6), (1, 0x1200)),
    ("Cmd+Shift+S", "Cmd+Shift+S", (83, 12), (1, 0x300)),
    ("Option+9", "Alt+9", (57, 1), (25, 0x800)),
    ("win+F12", "Cmd+F12", (0x7B, 8), (111, 0x100)),
    ("Control+A", "Ctrl+A", (65, 2), (0, 0x1000))])
def test_hotkey_parse_and_native_codes(text, canonical, win_code, mac_code):
    spec = HotkeySpec.parse(text)
    assert str(spec) == canonical
    assert win.windows_keycode(spec) == win_code
    assert mac.macos_keycode(spec) == mac_code


@pytest.mark.parametrize("text", ["", "F0", "F13", "Ctrl", "A+B", "Alt+", "Shift+Shift+A", "Cmd++A", "Home"])
def test_invalid_hotkeys(text):
    with pytest.raises(ValueError):
        HotkeySpec.parse(text)


def test_entire_supported_key_range_is_mapped():
    names = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") + [f"F{i}" for i in range(1, 13)]
    specs = [HotkeySpec.parse(name) for name in names]
    assert len({mac.macos_keycode(s) for s in specs}) == len(names)
    assert len({win.windows_keycode(s) for s in specs}) == len(names)


@pytest.mark.parametrize("pointer,size,offset,extra", [(C.c_uint32, 28, 4, 20), (C.c_uint64, 40, 8, 24)])
def test_windows_input_layout_for_both_abis(monkeypatch, pointer, size, offset, extra):
    # Execute the production declarations against each Windows pointer width.
    spec = importlib.util.spec_from_file_location("tapflow.platform._test_win_abi", win.__file__)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(C, "c_size_t", pointer)
    spec.loader.exec_module(module)
    assert C.sizeof(module.INPUT) == size
    assert module.INPUT.type.offset == 0 and module.INPUT.data.offset == offset
    assert [name for name, _ in module.InputUnion._fields_] == ["mi", "ki", "hi"]
    assert C.sizeof(module.HARDWAREINPUT) == 8
    assert module.MOUSEINPUT.dwFlags.offset == 12 and module.MOUSEINPUT.dwExtraInfo.offset == extra
    assert module.KEYBDINPUT.dwExtraInfo.offset == (16 if size == 40 else 12)


def test_virtual_desktop_normalization_and_pixel_roundtrip():
    x, y, width, height = -1920, -900, 5760, 3060
    assert win.normalize_point(Point(x, y), x, y, width, height) == Point(0, 0)
    assert win.normalize_point(Point(x+width, y+height), x, y, width, height) == Point(65535, 65535)
    for px in range(width):
        p = Point(x + px, y + px % height)
        scaled = win.normalize_point(p, x, y, width, height)
        assert Point(x + scaled.x * width // 65536, y + scaled.y * height // 65536) == p
    assert win.normalize_point(Point(-10, -20), 0, 0, 1, 1) == Point(0, 0)
    with pytest.raises(ValueError):
        win.normalize_point(Point(0,0), 0, 0, 0, 50)


def test_windows_sendinput_flags_and_sizes():
    mouse = win.WindowsMouseBackend.__new__(win.WindowsMouseBackend)
    mouse.metric = {76: -1920, 77: 0, 78: 3840, 79: 1080}.__getitem__
    events = []
    def send(n, item, size):
        assert n == 1 and size == C.sizeof(win.INPUT)
        item = C.cast(item, C.POINTER(win.INPUT)).contents
        assert item.type == 0
        events.append((item.mi.dx, item.mi.dy, item.mi.dwFlags))
        return 1
    mouse.send = send
    p = Point(-100, 500)
    mouse.move(p)
    mouse.click(MouseButton.MIDDLE, ClickMode.DOUBLE, p)
    assert events[0][2] == 0xC001
    assert [e[2] for e in events[1:]] == [32,64,32,64]
    mouse.send = lambda *_: 0
    with pytest.raises(OSError):
        mouse.button(MouseButton.LEFT, True, p)


def test_win32_hotkey_loop_dispatch_rebind_failure_and_quit():
    hk = win.WindowsHotkeyBackend.__new__(win.WindowsHotkeyBackend)
    messages, log = queue.Queue(), []
    hk.thread, hk.tid = None, 0
    hk.current_tid = lambda: 321
    hk.peek = lambda *_: 0
    hk.bind_key = lambda _, ident, mods, key: log.append(("reg", ident, mods, key)) or (key != ord("X"))
    hk.unbind_key = lambda _, ident: log.append(("unreg", ident))
    def get(address, *_):
        msg = messages.get(timeout=2)
        ref = C.cast(address, C.POINTER(win.MSG)).contents
        ref.message, ref.wParam = msg, 1
        return int(msg != 0x0012)
    hk.get = get
    def post(tid, msg, *_):
        assert tid == 321 and msg == 0x0012
        messages.put(msg)
        return 1
    hk.post = post
    hit = threading.Event()
    try:
        assert hk.register(HotkeySpec.parse("F6"), hit.set) is None
        messages.put(0x0312)
        assert hit.wait(1)
        assert hk.register(HotkeySpec.parse("Ctrl+J"), hit.set) is None
        assert hk.register(HotkeySpec.parse("X"), hit.set)
    finally:
        hk.unregister()
    assert log == [("reg",1,0x4000,0x75), ("unreg",1), ("reg",1,0x4002,ord("J")),
                   ("unreg",1), ("reg",1,0x4000,ord("X"))]
    assert hk.thread is None


class QuartzSpy:
    def __init__(self):
        self.events = []
        self.released = []
        self.fail_post = False

    def CGEventCreate(self, source):
        return 99

    def CGEventGetLocation(self, event):
        assert event == 99
        return mac.CGPoint(-20, 350)

    def CGEventCreateMouseEvent(self, source, kind, point, number):
        self.events.append([kind, point.x, point.y, number, {}])
        return len(self.events)

    def CGEventSetIntegerValueField(self, ref, key, value):
        self.events[ref-1][4][key] = value

    def CGEventPost(self, target, ref):
        assert target == 0 and ref == len(self.events)
        if self.fail_post:
            raise OSError("cannot post")


@pytest.mark.parametrize("button,number,down,up", [(MouseButton.LEFT,0,1,2), (MouseButton.RIGHT,1,3,4),
                                                   (MouseButton.MIDDLE,2,25,26)])
def test_quartz_posts_double_click_state_and_releases_all_refs(monkeypatch, button, number, down, up):
    cg = QuartzSpy()
    monkeypatch.setattr(mac, "mouse_api", lambda: (cg, cg.released.append, lambda: False))
    mouse = mac.MacOSMouseBackend()
    assert not mouse.trusted()
    p = mouse.position()
    assert p == Point(-20,350)
    mouse.move(p)
    mouse.click(button, ClickMode.DOUBLE, p)
    assert [e[0] for e in cg.events] == [5,down,up,down,up]
    assert [e[4] for e in cg.events[1:]] == [{1:v, 3:number} for v in (1,1,2,2)]
    assert all(e[1:3] == [-20,350] for e in cg.events)
    cg.fail_post = True
    with pytest.raises(OSError):
        mouse.move(p)
    assert cg.released == [99,1,2,3,4,5,6]


def test_carbon_offscreen_and_non_main_thread_fail_cleanly(app, monkeypatch):
    monkeypatch.setattr(mac, "carbon_api", lambda: pytest.fail("headless registration touched Carbon"))
    hk = mac.MacOSHotkeyBackend()
    assert "桌面会话" in hk.register(HotkeySpec.parse("F6"), lambda: None)
    errors = []
    thread = threading.Thread(target=lambda: errors.append(hk.register(HotkeySpec.parse("F6"), lambda: None)))
    thread.start()
    thread.join()
    assert "主线程" in errors[0]
    hk.unregister()


def test_framework_symbols_have_explicit_abis_or_report_unsupported_host():
    if sys.platform != "darwin":
        with pytest.raises(OSError):
            mac.mouse_api()
        with pytest.raises(OSError):
            mac.carbon_api()
        return
    cg, release, trusted = mac.mouse_api()
    assert cg.CGEventCreate.restype == C.c_void_p
    assert cg.CGEventGetLocation.restype is mac.CGPoint
    assert cg.CGEventSetIntegerValueField.argtypes[-1] is C.c_int64
    assert release.restype is None and trusted.argtypes == ()
    api = mac.carbon_api()
    assert api.GetApplicationEventTarget.restype is C.c_void_p
    assert api.RegisterEventHotKey.argtypes[2] is mac.EventHotKeyID
    assert api.InstallEventHandler.argtypes[1] is mac.Handler
    assert api.RemoveEventHandler.argtypes == (C.c_void_p,)


def test_carbon_installs_filters_callbacks_and_cleans_up_after_conflict(app, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    log = []

    class CarbonSpy:
        conflict = False
        delivered_id = None

        def GetApplicationEventTarget(self):
            return 110

        def InstallEventHandler(self, target, proc, count, types, data, out):
            assert target == 110 and count == 1
            kind = C.cast(types, C.POINTER(mac.EventTypeSpec)).contents
            assert kind.event_class == int.from_bytes(b"keyb", "big") and kind.kind == 5
            self.proc = proc
            C.cast(out, C.POINTER(mac.Ref))[0] = 111
            log.append("install")
            return 0

        def RegisterEventHotKey(self, key, mods, ident, target, options, out):
            log.append("register")
            if self.conflict:
                return -9878
            assert (key, mods, target) == (97, 0, 110)
            self.ident = ident
            C.cast(out, C.POINTER(mac.Ref))[0] = 112
            return 0

        def GetEventParameter(self, event, name, desired, _type, size, _actual, out):
            assert (name, desired) == (int.from_bytes(b"----", "big"), int.from_bytes(b"hkid", "big"))
            assert size == C.sizeof(mac.EventHotKeyID)
            C.cast(out, C.POINTER(mac.EventHotKeyID))[0] = self.delivered_id or self.ident
            return 0

        def RemoveEventHandler(self, ref):
            assert ref.value == 111
            log.append("remove")
            return 0

        def UnregisterEventHotKey(self, ref):
            assert ref.value == 112
            log.append("unregister")
            return 0

    api = CarbonSpy()
    class Session:
        def CGSessionCopyCurrentDictionary(self):
            return 17
    refs = []
    monkeypatch.setattr(QGuiApplication, "platformName", lambda *_: "cocoa")
    monkeypatch.setattr(mac, "mouse_api", lambda: (Session(), refs.append, lambda: True))
    monkeypatch.setattr(mac, "carbon_api", lambda: api)
    hk = mac.MacOSHotkeyBackend()
    hits = []
    try:
        assert hk.register(HotkeySpec.parse("F6"), lambda: hits.append(1)) is None
        assert hk._proc is not None and api.proc(None, 10, None) == 0
        api.delivered_id = mac.EventHotKeyID(1000, 4321)
        assert api.proc(None, 10, None) == -9874
        assert hits == [1]
        api.conflict = True
        assert "-9878" in hk.register(HotkeySpec.parse("F6"), lambda: None)
        assert hk._proc is None and not hk._key and not hk._handler
    finally:
        hk.unregister()
    assert log == ["install", "register", "unregister", "remove", "install", "register", "remove"]
    assert refs == [17,17]


@pytest.mark.parametrize("result,expected", [(True, ["v2"]), (False, ["v2", "legacy"]), (None, ["legacy"])])
def test_dpi_initialization_and_fallback(monkeypatch, result, expected):
    log = []
    class User32:
        pass
    api = User32()
    if result is not None:
        def set_context(ctx):
            assert ctx.value == C.c_void_p(-4).value
            log.append("v2")
            return result
        api.SetProcessDpiAwarenessContext = set_context
    api.SetProcessDPIAware = lambda: log.append("legacy") or 1
    monkeypatch.setattr(win, "_dll", lambda _: api)
    win.enable_dpi_awareness()
    assert log == expected
