from __future__ import annotations

import threading
import time
from dataclasses import replace

import pytest

from tapflow.config import ClickConfig, InputKind, IntervalUnit, SequencePoint, StopCondition, TargetMode
from tapflow.engine import ClickEngine, EngineState, interval_with_jitter
from tapflow.platform.base import ClickMode, MouseButton, Point
from tapflow.platform.mock_backend import MockMouseBackend


def run(mouse, **kwargs):
    engine = ClickEngine(mouse)
    cfg = replace(ClickConfig(interval_value=1, stop_condition=StopCondition.COUNT, max_clicks=3), **kwargs)
    assert engine.start(cfg)
    engine.join(2)
    snap = engine.snapshot()
    if snap.state != EngineState.IDLE:
        engine.stop()
        engine.join()
        pytest.fail("engine did not meet its stop condition")
    return snap


def test_follow_reads_cursor_for_each_action():
    class MovingCursor(MockMouseBackend):
        def position(self):
            return Point(100 + len(self.events), 40)
    mouse = MovingCursor()
    snap = run(mouse)
    assert snap.stop_reason == "count" and snap.click_count == 3
    assert [e.point.x for e in mouse.events if e.kind == "down"] == [100, 102, 104]
    assert [e.kind for e in mouse.events] == ["down", "up"] * 3


@pytest.mark.parametrize("button", list(MouseButton))
def test_fixed_double_click_sequence(button):
    mouse = MockMouseBackend()
    run(mouse, target_mode=TargetMode.FIXED, fixed_x=-350, fixed_y=400, button=button,
        click_mode=ClickMode.DOUBLE, max_clicks=1)
    assert [e.kind for e in mouse.events] == ["move", "down", "up", "down", "up"]
    assert [e.state for e in mouse.events[1:]] == [1, 1, 2, 2]
    assert all(e.point == Point(-350, 400) for e in mouse.events)
    assert all(e.button == button for e in mouse.events[1:])
    assert not mouse.pressed


def test_multipoint_loops_with_individual_waits_and_buttons():
    times = []
    class ClockMouse(MockMouseBackend):
        def move(self, point):
            times.append(time.perf_counter())
            super().move(point)
    mouse = ClockMouse()
    steps = [SequencePoint(41, 43, 30, MouseButton.MIDDLE, ClickMode.DOUBLE),
             SequencePoint(62, 64, 5, MouseButton.RIGHT)]
    snap = run(mouse, target_mode=TargetMode.SEQUENCE, sequence_points=steps, max_clicks=4)
    assert snap.click_count == 4
    assert [e.point for e in mouse.events if e.kind == "move"] == [Point(41,43), Point(62,64)] * 2
    assert [e.button for e in mouse.events if e.kind == "down"] == [MouseButton.MIDDLE]*2 + [MouseButton.RIGHT] + [MouseButton.MIDDLE]*2 + [MouseButton.RIGHT]
    assert times[1] - times[0] >= 0.025 and times[2] - times[1] >= 0.003


@pytest.mark.parametrize("safe", [True, False])
def test_interrupt_long_wait_and_release_hold(safe):
    ready = threading.Event()
    mouse = MockMouseBackend()
    engine = ClickEngine(mouse, on_progress=lambda _: ready.set())
    engine.start(ClickConfig(interval_value=10000, click_mode=ClickMode.HOLD, failsafe_enabled=safe))
    try:
        assert ready.wait(1)
        assert mouse.pressed == {MouseButton.LEFT}
        assert not engine.start(ClickConfig())
        start = time.perf_counter()
        engine.stop()
        engine.join(0.3)
        assert time.perf_counter() - start < 0.2
        assert engine.snapshot().stop_reason == "manual"
        assert [e.kind for e in mouse.events] == ["down", "up"]
        assert not mouse.pressed
    finally:
        engine.stop()
        engine.join()


@pytest.mark.parametrize("mode", [ClickMode.SINGLE, ClickMode.HOLD])
def test_duration_interrupts_wait(mode):
    mouse = MockMouseBackend()
    snap = run(mouse, click_mode=mode, interval_value=10000, stop_condition=StopCondition.DURATION,
               max_duration_sec=0.04)
    assert snap.stop_reason == "duration" and snap.click_count == 1
    assert 0.035 <= snap.elapsed_sec < 0.5 and not mouse.pressed


def test_hold_releases_even_if_down_and_subsequent_position_read_fail():
    class FailingMouse(MockMouseBackend):
        def press(self, button, point):
            super().press(button, point)
            raise OSError("injected down failure")

        def position(self):
            if self.pressed:
                raise OSError("injected read failure")
            return super().position()
    mouse = FailingMouse()
    errors = []
    engine = ClickEngine(mouse, on_error=errors.append)
    engine.start(ClickConfig(click_mode=ClickMode.HOLD))
    engine.join(1)
    assert engine.snapshot().stop_reason == "error"
    assert str(errors[0]) == "injected down failure"
    assert [e.kind for e in mouse.events] == ["down", "up"] and not mouse.pressed


def test_manual_interrupt_during_ten_second_click_interval():
    ready = threading.Event()
    mouse = MockMouseBackend()
    engine = ClickEngine(mouse, on_progress=lambda _: ready.set())
    engine.start(ClickConfig(interval_value=10, interval_unit=IntervalUnit.S, failsafe_enabled=False))
    try:
        assert ready.wait(1)
        engine.stop()
        engine.join(0.2)
        assert engine.snapshot().stop_reason == "manual"
        assert len(mouse.events) == 2
    finally:
        engine.stop()
        engine.join()


@pytest.mark.parametrize("during", ["hold", "wait", "countdown"])
def test_corner_stops_while_waiting(during):
    mouse = MockMouseBackend()
    ready = threading.Event()
    engine = ClickEngine(mouse, on_progress=lambda _: ready.set())
    engine.start(ClickConfig(interval_value=10000, click_mode=ClickMode.HOLD if during == "hold" else ClickMode.SINGLE,
                             start_delay_sec=10 if during == "countdown" else 0))
    try:
        assert ready.wait(1)
        mouse.move(Point(2, 2))
        engine.join(0.3)
        assert engine.snapshot().stop_reason == "failsafe" and not mouse.pressed
        assert engine.snapshot().click_count == (0 if during == "countdown" else 1)
    finally:
        engine.stop()
        engine.join()


def test_countdown_can_be_cancelled_without_any_click():
    mouse = MockMouseBackend()
    engine = ClickEngine(mouse)
    engine.start(ClickConfig(start_delay_sec=10))
    assert engine.snapshot().state == EngineState.COUNTDOWN
    engine.stop()
    engine.join(0.3)
    assert engine.snapshot().stop_reason == "manual" and not mouse.events


def test_countdown_then_timed_run_excludes_delay():
    start = time.perf_counter()
    snap = run(MockMouseBackend(), start_delay_sec=0.06, stop_condition=StopCondition.DURATION,
               max_duration_sec=0.03)
    assert time.perf_counter() - start >= 0.085
    assert 0.025 <= snap.elapsed_sec < 0.15


@pytest.mark.parametrize("value,expected", [(-1, 1), (0, 4), (1, 14)])
def test_jitter_range_and_minimum(monkeypatch, value, expected):
    monkeypatch.setattr("tapflow.engine.random.uniform", lambda low, high: low + (value + 1) / 2 * (high - low))
    assert interval_with_jitter(4, 10) == expected
    assert interval_with_jitter(5, 0) == 5


def test_fixed_corner_does_not_send_input():
    mouse = MockMouseBackend()
    assert run(mouse, target_mode=TargetMode.FIXED, fixed_x=1, fixed_y=2).stop_reason == "failsafe"
    assert not mouse.events
    assert run(mouse, target_mode=TargetMode.FIXED, fixed_x=1, fixed_y=2, failsafe_enabled=False).click_count == 3


@pytest.mark.parametrize("cfg", [ClickConfig(start_delay_sec=10.1), ClickConfig(start_delay_sec=-1),
                                 ClickConfig(target_mode=TargetMode.SEQUENCE),
                                 ClickConfig(click_mode=ClickMode.HOLD, stop_condition=StopCondition.COUNT, max_clicks=2)])
def test_invalid_run_refused_before_thread_creation(cfg):
    engine = ClickEngine(MockMouseBackend())
    with pytest.raises(ValueError):
        engine.start(cfg)
    assert engine.snapshot().state == EngineState.IDLE


@pytest.mark.parametrize("mode,taps", [(ClickMode.SINGLE, 1), (ClickMode.DOUBLE, 2)])
def test_keyboard_actions_use_global_interval_and_count(mode, taps, monkeypatch):
    delays = []

    def jitter(base, spread):
        delays.append((base, spread))
        return base

    monkeypatch.setattr("tapflow.engine.interval_with_jitter", jitter)
    mouse = MockMouseBackend()
    snap = run(mouse, input_kind="keyboard", key_name="return", click_mode=mode,
               target_mode=TargetMode.SEQUENCE, jitter_ms=2)
    assert snap.stop_reason == "count" and snap.click_count == 3
    assert mouse.key_events == [("down", "Enter"), ("up", "Enter")] * (3 * taps)
    assert delays == [(1, 2)] * 2 and not mouse.events and not mouse.pressed_keys


@pytest.mark.parametrize("mode", [ClickMode.HOLD, ClickMode.SINGLE])
@pytest.mark.parametrize("failure", ["down", "up"])
def test_keyboard_errors_stop_and_release(mode, failure):
    mouse = MockMouseBackend()
    errors = []
    engine = ClickEngine(mouse, on_error=errors.append)
    mouse.fail_next_key_down = failure == "down"
    mouse.fail_next_key_up = failure == "up"
    engine.start(ClickConfig(input_kind=InputKind.KEYBOARD, click_mode=mode,
                             stop_condition=StopCondition.COUNT, max_clicks=1))
    engine.join(1)
    assert engine.snapshot().stop_reason == "error"
    assert len(errors) == 1 and isinstance(errors[0], OSError)
    assert mouse.key_events == [("down", "Space")] + [("up", "Space")] * (2 if failure == "up" else 1)
    assert not mouse.pressed_keys


@pytest.mark.parametrize("mode", [ClickMode.SINGLE, ClickMode.HOLD])
def test_keyboard_duration_excludes_countdown_and_interrupts_long_wait(mode):
    mouse = MockMouseBackend()
    snap = run(mouse, input_kind=InputKind.KEYBOARD, click_mode=mode, start_delay_sec=0.04,
               max_duration_sec=0.03, interval_value=10000, stop_condition=StopCondition.DURATION)
    assert snap.stop_reason == "duration" and snap.click_count == 1 and snap.elapsed_sec >= 0.03
    assert mouse.key_events == [("down", "Space"), ("up", "Space")] and not mouse.pressed_keys


@pytest.mark.parametrize("corner", [False, True])
@pytest.mark.parametrize("countdown", [False, True])
def test_keyboard_interrupt_during_hold_or_countdown(corner, countdown):
    ready = threading.Event()
    mouse = MockMouseBackend()
    engine = ClickEngine(mouse, on_progress=lambda _: ready.set())
    engine.start(ClickConfig(input_kind="keyboard", click_mode=ClickMode.HOLD,
                             start_delay_sec=10 if countdown else 0, failsafe_enabled=corner))
    try:
        assert ready.wait(1)
        assert mouse.pressed_keys == (set() if countdown else {"Space"})
        if corner:
            mouse.move(Point(2, 2))
        else:
            engine.stop()
        engine.join(0.3)
        assert engine.snapshot().stop_reason == ("failsafe" if corner else "manual")
        assert mouse.key_events == ([] if countdown else [("down", "Space"), ("up", "Space")])
        assert not mouse.pressed_keys
    finally:
        engine.stop()
        engine.join()


def test_keyboard_checks_actual_corner_before_first_press():
    mouse = MockMouseBackend(Point(0, 0))
    snap = run(mouse, input_kind="keyboard", target_mode=TargetMode.FIXED)
    assert snap.stop_reason == "failsafe" and not mouse.key_events and not mouse.events


def test_keyboard_double_tap_honors_failsafe_between_taps():
    class MovingCursor(MockMouseBackend):
        def tap_key(self, key):
            super().tap_key(key)
            self.move(Point(0, 0))

    mouse = MovingCursor()
    snap = run(mouse, input_kind="keyboard", click_mode=ClickMode.DOUBLE)
    assert snap.stop_reason == "failsafe" and snap.click_count == 0
    assert mouse.key_events == [("down", "Space"), ("up", "Space")] and not mouse.pressed_keys


@pytest.mark.parametrize("changes", [dict(key_name="Ctrl+A"), dict(input_kind="unknown"),
                                     dict(click_mode="hold", stop_condition="count", target_mode="sequence")])
def test_invalid_keyboard_run_refused_before_thread_creation(changes, monkeypatch):
    cfg = replace(ClickConfig(input_kind=InputKind.KEYBOARD), **changes)
    monkeypatch.setattr(threading, "Thread", lambda **kw: pytest.fail("worker created"))
    with pytest.raises(ValueError):
        ClickEngine(MockMouseBackend()).start(cfg)
