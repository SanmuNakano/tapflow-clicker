from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from typing import Callable, Optional

from .base import HotkeyBackend, HotkeySpec, MouseBackend, MouseButton, Point


@dataclass(frozen=True)
class MouseEvent:
    kind: str
    point: Point
    button: Optional[MouseButton] = None
    state: int = 0


class MockMouseBackend(MouseBackend):
    def __init__(self, point: Point = Point(120, 80)):
        self._position = point
        self._lock = Lock()
        self.events: list[MouseEvent] = []
        self.pressed: set[MouseButton] = set()

    def position(self) -> Point:
        with self._lock:
            return self._position

    def move(self, point: Point) -> None:
        with self._lock:
            self._position = point
            self.events.append(MouseEvent("move", point))

    def button(self, button: MouseButton, down: bool, point: Point, state: int = 1) -> None:
        with self._lock:
            if down:
                self.pressed.add(button)
            else:
                self.pressed.discard(button)
            self.events.append(MouseEvent("down" if down else "up", point, button, state))


class MockHotkeyBackend(HotkeyBackend):
    def __init__(self):
        self.spec: Optional[HotkeySpec] = None
        self.callback: Optional[Callable[[], None]] = None

    def register(self, spec: HotkeySpec, callback: Callable[[], None]) -> Optional[str]:
        self.spec, self.callback = spec, callback
        return None

    def unregister(self) -> None:
        self.spec = self.callback = None

    def trigger(self) -> None:
        if self.callback:
            self.callback()
