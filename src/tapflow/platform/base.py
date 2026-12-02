from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Callable, FrozenSet, Optional


class MouseButton(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    MIDDLE = "middle"


class ClickMode(str, Enum):
    SINGLE = "single"
    DOUBLE = "double"
    HOLD = "hold"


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


class HotkeyBackend(ABC):
    @abstractmethod
    def register(self, spec: HotkeySpec, callback: Callable[[], None]) -> Optional[str]:
        """Return None on success, or a displayable error."""

    @abstractmethod
    def unregister(self) -> None:
        ...
