from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from string import ascii_uppercase, digits
from typing import Callable, FrozenSet, Optional


class MouseButton(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    MIDDLE = "middle"


class ClickMode(str, Enum):
    SINGLE = "single"
    DOUBLE = "double"
    HOLD = "hold"


SUPPORTED_KEYS = frozenset((
    "Space", "Enter", "Tab", "Esc", "Backspace", "Up", "Down", "Left", "Right",
    *ascii_uppercase, *digits, *(f"F{i}" for i in range(1, 13)),
))
_KEY_NAMES = {key.lower(): key for key in SUPPORTED_KEYS}
_KEY_NAMES.update({"return": "Enter", "escape": "Esc", "spacebar": "Space",
                   "arrowup": "Up", "arrowdown": "Down", "arrowleft": "Left", "arrowright": "Right"})


def normalize_key_name(raw: str) -> str:
    if isinstance(raw, str):
        token = raw.strip()
        if token.isascii() and token.lower() in _KEY_NAMES:
            return _KEY_NAMES[token.lower()]
    raise ValueError(f"不支持的单键名称：{raw!r}")


@dataclass(frozen=True)
class Point:
    x: int
    y: int


@dataclass(frozen=True)
class HotkeySpec:
    key: str
    modifiers: FrozenSet[str] = frozenset()

    @classmethod
    def parse(cls, value: str) -> HotkeySpec:
        parts = [part.strip().upper() for part in value.split("+")]
        aliases = {"CTRL": "Ctrl", "CONTROL": "Ctrl", "SHIFT": "Shift",
                   "ALT": "Alt", "OPTION": "Alt", "CMD": "Cmd",
                   "COMMAND": "Cmd", "META": "Cmd", "WIN": "Cmd"}
        mods = set()
        for token in parts[:-1]:
            if token not in aliases or aliases[token] in mods:
                raise ValueError("快捷键包含未知或重复的修饰键")
            mods.add(aliases[token])
        if not re.fullmatch(r"F(?:[1-9]|1[0-2])|[A-Z0-9]", parts[-1]):
            raise ValueError("请选择 F1–F12、字母或数字键")
        return cls(parts[-1], frozenset(mods))

    def __str__(self) -> str:
        ordered = [mod for mod in ("Cmd", "Ctrl", "Alt", "Shift") if mod in self.modifiers]
        return "+".join(ordered + [self.key])


class MouseBackend(ABC):
    def trusted(self) -> bool:
        return True

    def has_permission(self) -> bool:
        return self.trusted()

    def needs_permission(self) -> bool:
        return not self.has_permission()

    def open_settings(self) -> None:
        raise OSError("当前平台没有辅助功能设置入口")

    @abstractmethod
    def position(self) -> Point:
        ...

    @abstractmethod
    def move(self, point: Point) -> None:
        ...

    @abstractmethod
    def button(self, button: MouseButton, down: bool, point: Point, state: int = 1) -> None:
        ...

    def press(self, button: MouseButton, point: Point) -> None:
        self.button(button, True, point)

    def release(self, button: MouseButton, point: Point) -> None:
        self.button(button, False, point)

    def click(self, button: MouseButton, mode: ClickMode, point: Point) -> None:
        if mode == ClickMode.HOLD:
            raise ValueError("持续按住请使用 button")
        for state in range(1, 3 if mode == ClickMode.DOUBLE else 2):
            try:
                self.button(button, True, point, state)
            finally:
                self.button(button, False, point, state)

    def key_down(self, key: str) -> None:
        raise NotImplementedError("当前后端不支持键盘输入")

    def key_up(self, key: str) -> None:
        raise NotImplementedError("当前后端不支持键盘输入")

    def tap_key(self, key: str) -> None:
        key = normalize_key_name(key)
        try:
            self.key_down(key)
        finally:
            release_key(self, key)


def release_key(backend: MouseBackend, key: str) -> None:
    """Retry one failed release, then surface the error so the engine stops."""
    try:
        backend.key_up(key)
    except Exception:
        backend.key_up(key)
        raise


class HotkeyBackend(ABC):
    @abstractmethod
    def register(self, spec: HotkeySpec, callback: Callable[[], None]) -> Optional[str]:
        """Return None on success, or a displayable error."""

    @abstractmethod
    def unregister(self) -> None:
        ...
