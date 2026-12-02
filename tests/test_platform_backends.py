from __future__ import annotations

import ctypes as C
import sys

import pytest

from tapflow.platform import macos_backend as mac
from tapflow.platform import windows_backend as win
from tapflow.platform.base import HotkeySpec, Point


def test_hotkey_aliases_and_order_round_trip():
    spec = HotkeySpec.parse(" shift + option + coNTrol + Meta + z ")
    assert spec == HotkeySpec("Z", frozenset({"Cmd", "Ctrl", "Alt", "Shift"}))
    assert str(spec) == "Cmd+Ctrl+Alt+Shift+Z"
    assert HotkeySpec.parse(str(spec)) == spec


@pytest.mark.parametrize("text", [
    "Control+Ctrl+A", "Command+Win+F1", "Alt+Option+9",  # Duplicate aliases
    "+A", "A+Ctrl", "Hyper+J", "F01", "Ctrl+12", "Ctrl+！",
])
def test_reject_invalid_combinations(text):
    with pytest.raises(ValueError):
        HotkeySpec.parse(text)


# Windows VK values and the corresponding HIToolbox Events.h virtual key codes.
@pytest.mark.parametrize("keys,windows_codes,mac_codes", [
    (tuple(f"F{i}" for i in range(1, 13)), range(0x70, 0x7C),
     (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111)),
    ("ABCDEFGHIJKLMNOPQRSTUVWXYZ", range(0x41, 0x5B),
     (0, 11, 8, 2, 14, 3, 5, 4, 34, 38, 40, 37, 46,
      45, 31, 35, 12, 15, 1, 17, 32, 9, 13, 7, 16, 6)),
    ("0123456789", range(0x30, 0x3A), (29, 18, 19, 20, 21, 23, 22, 26, 28, 25)),
], ids=["function-keys", "letters", "digits"])
def test_native_keycodes(keys, windows_codes, mac_codes):
    for key, windows_code, mac_code in zip(keys, windows_codes, mac_codes):
        spec = HotkeySpec.parse(key)
        assert win.windows_keycode(spec) == (windows_code, 0), key
        assert mac.macos_keycode(spec) == (mac_code, 0), key
        assert win.windows_key_vk(key.lower()) == (windows_code, False), key
        assert mac.macos_key_keycode(key.lower()) == mac_code, key


@pytest.mark.parametrize("modifiers,windows_mask,mac_mask", [
    ("Alt", 1, 0x0800), ("Ctrl", 2, 0x1000), ("Shift", 4, 0x0200),
    ("Cmd", 8, 0x0100), ("Shift+Cmd+Alt+Ctrl", 15, 0x1B00),
])
def test_native_modifier_masks(modifiers, windows_mask, mac_mask):
    spec = HotkeySpec.parse(modifiers + "+F1")
    assert win.windows_keycode(spec) == (0x70, windows_mask)
    assert mac.macos_keycode(spec) == (122, mac_mask)


def test_input_layout_for_running_interpreter():
    pointer_size = C.sizeof(C.c_void_p)
    size, extra_offset = {4: (28, 20), 8: (40, 24)}[pointer_size]
    assert C.sizeof(win.INPUT) == size
    assert C.alignment(win.INPUT) == pointer_size
    assert win.INPUT.type.offset == 0
    assert win.INPUT.data.offset == pointer_size
    assert win.INPUT.mi.offset == win.INPUT.ki.offset == win.INPUT.hi.offset == pointer_size
    fields = ("dx", "dy", "mouseData", "dwFlags", "time", "dwExtraInfo")
    assert [getattr(win.MOUSEINPUT, name).offset for name in fields] == [0, 4, 8, 12, 16, extra_offset]


@pytest.mark.parametrize("point,expected", [
    (Point(-2048, -1024), Point(0, 0)),
    (Point(-1, -1), Point(32760, 32752)),
    (Point(0, 0), Point(32776, 32784)),
    (Point(2047, 1023), Point(65535, 65535)),
    (Point(3000, -3000), Point(65535, 0)),
])
def test_normalize_pixels_on_offset_virtual_desktop(point, expected):
    # Each interior pixel occupies 16 horizontal or 32 vertical absolute units.
    assert win.normalize_point(point, -2048, -1024, 4096, 2048) == expected


@pytest.mark.parametrize("width,height", [(-1, 1080), (1920, 0), (1920, -1)])
def test_normalize_rejects_invalid_extents(width, height):
    with pytest.raises(ValueError):
        win.normalize_point(Point(0, 0), -1920, 0, width, height)


@pytest.mark.skipif(sys.platform != "darwin", reason="requires the macOS system frameworks")
def test_mac_framework_bindings_and_read_only_queries():
    cg, release, trusted = mac.mouse_api()
    assert cg.CGEventCreateMouseEvent.argtypes == (mac.Ref, mac.UInt, mac.CGPoint, mac.UInt)
    assert cg.CGEventCreateKeyboardEvent.argtypes == (mac.Ref, C.c_uint16, C.c_bool)
    assert cg.CGEventCreateKeyboardEvent.restype is mac.Ref
    assert cg.CGEventPost.argtypes == (mac.UInt, mac.Ref)
    assert release.argtypes == (mac.Ref,)
    assert trusted.restype is C.c_bool

    carbon = mac.carbon_api()
    assert carbon.GetApplicationEventTarget.argtypes == ()
    assert carbon.GetEventParameter.restype is mac.Status
    assert carbon.UnregisterEventHotKey.argtypes == (mac.Ref,)

    mouse = mac.MacOSMouseBackend()
    assert isinstance(mouse.has_permission(), bool)
    point = mouse.position()
    assert isinstance(point, Point)
    assert isinstance(point.x, int) and isinstance(point.y, int)
