from __future__ import annotations

import logging
import math
import random
import threading
import time
from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from functools import partial
from typing import Callable, Optional, TypeVar

from .config import ClickConfig, InputKind, StopCondition, TargetMode
from .platform.base import ClickMode, MouseBackend, MouseButton, Point, release_key


class EngineState(str, Enum):
    IDLE = "idle"
    COUNTDOWN = "countdown"
    RUNNING = "running"


@dataclass(frozen=True)
class EngineSnapshot:
    state: EngineState
    click_count: int
    elapsed_sec: float
    countdown_remaining_sec: int
    stop_reason: str = ""  # manual, count, duration, failsafe or error


SnapshotListener = Callable[[EngineSnapshot], None]
ErrorListener = Callable[[Exception], None]
T = TypeVar("T")


def interval_with_jitter(base_ms: float, jitter_ms: float) -> float:
    offset = random.uniform(-1.0, 1.0) * jitter_ms if jitter_ms else 0.0
    return max(1.0, base_ms + offset)


class _Finished(Exception):
    """A normal stop, carrying the reason reported in the final snapshot."""


class ClickEngine:
    """One worker per run. Listeners run on the worker and should return promptly.

    A completed single click, double click or initial hold counts as one action.
    Countdown time is excluded from elapsed_sec and the duration limit.
    """

    def __init__(self, mouse: MouseBackend, *, on_state_change: Optional[SnapshotListener] = None,
                 on_progress: Optional[SnapshotListener] = None, on_error: Optional[ErrorListener] = None):
        self.mouse = mouse
        self._lock = threading.Lock()
        self._worker: Optional[threading.Thread] = None
        self._cancel = threading.Event()
        self._state = EngineState.IDLE
        self._reason = ""
        self._count = 0
        self._started_at = self._ready_at = self._elapsed = 0.0
        self._states: dict[object, SnapshotListener] = {}
        self._progress: dict[object, SnapshotListener] = {}
        self._errors: dict[object, ErrorListener] = {}
        if on_state_change is not None:
            self.on_state_change(on_state_change)
        if on_progress is not None:
            self.on_progress(on_progress)
        if on_error is not None:
            self.on_error(on_error)

    def _subscribe(self, listeners: dict[object, Callable[[T], None]],
                   callback: Callable[[T], None]) -> Callable[[], None]:
        token = object()
        with self._lock:
            listeners[token] = callback

        def unsubscribe() -> None:
            with self._lock:
                listeners.pop(token, None)
        return unsubscribe

    def on_state_change(self, callback: SnapshotListener) -> Callable[[], None]:
        """Subscribe to transitions, including the final idle snapshot. Returns unsubscribe."""
        return self._subscribe(self._states, callback)

    def on_progress(self, callback: SnapshotListener) -> Callable[[], None]:
        """Subscribe to countdown ticks and completed actions. Returns unsubscribe."""
        return self._subscribe(self._progress, callback)

    def on_error(self, callback: ErrorListener) -> Callable[[], None]:
        """Subscribe to backend or worker exceptions. Returns unsubscribe."""
        return self._subscribe(self._errors, callback)

    def _emit(self, listeners: dict[object, Callable[[T], None]], value: T) -> None:
        with self._lock:
            callbacks = tuple(listeners.values())
        for callback in callbacks:
            try:
                callback(value)
            except Exception:
                logging.getLogger(__name__).exception("TapFlow 监听器执行失败")

    def snapshot(self) -> EngineSnapshot:
        with self._lock:
            now = time.perf_counter()
            elapsed = now - self._started_at if self._state == EngineState.RUNNING else self._elapsed
            remaining = 0
            if self._state == EngineState.COUNTDOWN:
                remaining = max(0, math.ceil(self._ready_at - now))
            return EngineSnapshot(self._state, self._count, elapsed, remaining, self._reason)

    def start(self, config: ClickConfig) -> bool:
        """Start an isolated copy of config. Return False while the previous worker is active."""
        cfg = deepcopy(config)
        cfg.validate()
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return False
            self._cancel.clear()
            self._started_at = time.perf_counter()
            self._ready_at = self._started_at + cfg.start_delay_sec
            self._elapsed, self._count, self._reason = 0.0, 0, ""
            self._state = EngineState.COUNTDOWN if cfg.start_delay_sec else EngineState.RUNNING
            self._worker = threading.Thread(target=self._run, args=(cfg,), name="TapFlow-Clicker")
            try:
                self._worker.start()
            except Exception:
                self._state, self._reason, self._worker = EngineState.IDLE, "error", None
                raise
        return True

    def stop(self) -> None:
        """Wake the worker immediately. join() waits for release and final notification."""
        with self._lock:
            self._cancel.set()

    def join(self, timeout: Optional[float] = None) -> None:
        with self._lock:
            worker = self._worker
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout)

    @staticmethod
    def _check_corner(point: Point) -> None:
        if point.x <= 2 and point.y <= 2:
            raise _Finished("failsafe")

    def _check_stop(self, end: float) -> float:
        if self._cancel.is_set():
            raise _Finished("manual")
        now = time.perf_counter()
        if now >= end:
            raise _Finished("duration")
        return now

    def _wait_until(self, due: float, end: float, failsafe: bool) -> None:
        while self._check_stop(end) < due:
            if failsafe:
                self._check_corner(self.mouse.position())
            delay = min(due, end) - time.perf_counter()
            # Only cursor sampling requires a periodic wakeup. stop() signals every wait.
            if failsafe:
                delay = min(delay, 0.010)
            self._cancel.wait(min(delay, threading.TIMEOUT_MAX) if math.isfinite(delay) else None)

    def _countdown(self, cfg: ClickConfig) -> None:
        while True:
            self._check_stop(math.inf)
            snap = self.snapshot()
            remaining = snap.countdown_remaining_sec
            if not remaining:
                break
            self._emit(self._progress, snap)
            self._wait_until(self._ready_at - (remaining - 1), math.inf, cfg.failsafe_enabled)
        with self._lock:
            self._state, self._started_at = EngineState.RUNNING, time.perf_counter()
        self._emit(self._states, self.snapshot())

    def _target(self, cfg: ClickConfig, count: int) -> tuple[Point, MouseButton, ClickMode, float]:
        if cfg.target_mode == TargetMode.CURSOR:
            point = self.mouse.position()
            if cfg.failsafe_enabled:
                self._check_corner(point)
            return point, cfg.button, cfg.click_mode, cfg.interval_ms

        if cfg.failsafe_enabled:
            self._check_corner(self.mouse.position())
        if cfg.target_mode == TargetMode.SEQUENCE:
            step = cfg.sequence_points[count % len(cfg.sequence_points)]
            point, button, mode, delay = Point(step.x, step.y), step.button, step.click_mode, step.delay_ms
        else:
            point, button, mode, delay = Point(cfg.fixed_x, cfg.fixed_y), cfg.button, cfg.click_mode, cfg.interval_ms
        if cfg.failsafe_enabled:
            self._check_corner(point)
        self.mouse.move(point)
        return point, button, mode, delay

    def _release_mouse(self, button: MouseButton, point: Point) -> None:
        try:
            point = self.mouse.position()
        except Exception:
            pass  # Use the point of the press if the current position is unavailable.
        self.mouse.release(button, point)

    def _run(self, cfg: ClickConfig) -> None:
        release: Optional[Callable[[], None]] = None
        errors: list[Exception] = []
        reason = "error"
        try:
            self._emit(self._states, self.snapshot())
            if cfg.start_delay_sec:
                self._countdown(cfg)
            due = self._started_at
            end = due + cfg.max_duration_sec if cfg.stop_condition == StopCondition.DURATION else math.inf
            count = 0
            while True:
                self._wait_until(due, end, cfg.failsafe_enabled)
                if cfg.input_kind == InputKind.KEYBOARD:
                    delay = cfg.interval_ms
                    for _ in range(2 if cfg.click_mode == ClickMode.DOUBLE else 1):
                        if cfg.failsafe_enabled:
                            self._check_corner(self.mouse.position())
                        self._check_stop(end)
                        if cfg.click_mode == ClickMode.HOLD:
                            release = partial(release_key, self.mouse, cfg.key_name)
                            self.mouse.key_down(cfg.key_name)
                        else:
                            self.mouse.tap_key(cfg.key_name)
                else:
                    point, button, mode, delay = self._target(cfg, count)
                    self._check_stop(end)
                    if mode == ClickMode.HOLD:
                        release = partial(self._release_mouse, button, point)
                        self.mouse.press(button, point)
                    else:
                        self.mouse.click(button, mode, point)
                count += 1
                with self._lock:
                    self._count = count
                self._emit(self._progress, self.snapshot())
                if cfg.stop_condition == StopCondition.COUNT and count >= cfg.max_clicks:
                    raise _Finished("count")
                if release is not None:
                    self._wait_until(math.inf, end, cfg.failsafe_enabled)
                interval = interval_with_jitter(delay, cfg.jitter_ms) / 1000
                due += interval
                now = time.perf_counter()
                if due < now:
                    due = now + interval  # Skip missed deadlines without issuing catch-up clicks.
        except _Finished as exc:
            reason = str(exc)
        except Exception as exc:
            errors.append(exc)
        finally:
            if release is not None:
                try:
                    release()
                except Exception as exc:
                    reason = "error"
                    errors.append(exc)
            with self._lock:
                if self._state == EngineState.RUNNING:
                    self._elapsed = time.perf_counter() - self._started_at
                self._state, self._reason = EngineState.IDLE, reason
            for exc in errors:
                self._emit(self._errors, exc)
            self._emit(self._states, self.snapshot())
