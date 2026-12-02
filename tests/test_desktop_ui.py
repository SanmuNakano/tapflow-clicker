from __future__ import annotations

import sys
import threading
import time

import pytest
from PySide6.QtCore import QPoint, Qt, QtMsgType, qInstallMessageHandler
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from tapflow.config import ConfigManager, SequencePoint
from tapflow.engine import EngineState
from tapflow.platform.base import HotkeySpec, Point
from tapflow.platform.mock_backend import MockHotkeyBackend, MockMouseBackend
from tapflow.ui import MainWindow, MiniOverlay


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    errors = []
    def qt_message(kind, context, message):
        if message.startswith("QFontDatabase: Cannot find font directory"):
            return
        if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            errors.append(message)
    old = qInstallMessageHandler(qt_message)
    monkeypatch.setattr(sys, "excepthook", lambda typ, error, tb: errors.append(repr(error)))
    w = None
    try:
        w = MainWindow(MockMouseBackend(), MockHotkeyBackend(), ConfigManager(tmp_path / "tapflow.json"))
        w.show()
        app.processEvents()
        yield w
    finally:
        if w is not None:
            w.close()
            app.processEvents()
        qInstallMessageHandler(old)
        assert errors == []


def until(app, condition, seconds=1):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.002)
    app.processEvents()
    assert condition()


def test_layout_target_stop_and_units(window, app):
    w = window
    assert not w.grab().isNull() and w.status.isVisible() and w.action.isVisible()
    assert not w.target.fixed_box.isVisible() and not w.target.multi.isVisible()
    w.rhythm.quick[50].click()
    assert w.rhythm.cps.text() == "20 CPS"
    w.rhythm.unit.buttons["s"].click()
    assert w.rhythm.interval.value() == pytest.approx(0.05)
    w.rhythm.unit.buttons["min"].click()
    assert w.settings().interval_ms == pytest.approx(50)
    w.rhythm.disclose.click()
    assert w.rhythm.jitter.isVisible() and w.rhythm.delay.maximum() == 10
    w.target.target.buttons["fixed"].click()
    assert w.target.fixed_box.isVisible()
    w.target.target.buttons["sequence"].click()
    assert w.target.multi.isVisible() and not w.target.single.isVisible()
    w.target.append(SequencePoint(11,22,25))
    w.target.append(SequencePoint(33,44,75))
    assert w.rhythm.cps.text() == "20 CPS"
    w.target.ops[0].click()
    assert w.target.steps[0].x == 33
    w.target.ops[1].click()
    assert w.target.steps[0].x == 11
    w.target.ops[3].click()
    assert len(w.target.steps) == 1
    w.target.ops[4].click()
    assert not w.target.steps
    for mode in ("count", "duration", "manual"):
        w.stopping.stop.buttons[mode].click()
        assert w.stopping.count.isVisible() == (mode == "count")
        assert w.stopping.duration.isVisible() == (mode == "duration")


def test_theme_pin_and_named_presets_persist(window, app):
    w = window
    w.tools["theme"].click()
    w.pin.click()
    assert w.store.settings.theme == "dark" and w.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    w.rhythm.quick[500].click()
    w.save_preset("办公")
    w.rhythm.quick[10].click()
    w.load_preset("办公")
    assert w.rhythm.ms == 500 and w.rhythm.quick[500].isChecked()
    w.delete_preset("办公")
    w.close()
    stored = ConfigManager(w.store.path).settings
    assert stored.theme == "dark" and stored.always_on_top and stored.active_config.interval_ms == 500
    assert "办公" not in [p.name for p in stored.presets]


def test_hotkey_record_cancel_rollback_and_background_dispatch(window, app, monkeypatch):
    w, recorder = window, window.stopping.recorder
    old_callback = w.hotkeys.callback
    recorder.click()
    assert w.hotkeys.spec is None and recorder.isChecked()
    QTest.keyClick(recorder, Qt.Key.Key_F8)
    assert str(w.hotkeys.spec) == "F8" and "(F8)" in w.action.text()
    old_callback()
    app.processEvents()
    assert w.engine.snapshot().state == EngineState.IDLE
    recorder.click()
    QTest.keyClick(recorder, Qt.Key.Key_Escape)
    assert w.hotkeys.spec == HotkeySpec.parse("F8")
    original = w.hotkeys.register
    monkeypatch.setattr(w.hotkeys, "register", lambda spec, cb: "已占用" if spec.key == "F9" else original(spec, cb))
    recorder.click()
    QTest.keyClick(recorder, Qt.Key.Key_F9)
    assert recorder.text() == "F8" and "已占用" in w.notice.text()
    recorder.click()
    QTest.keyClick(recorder, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    expected = "Cmd+Shift+S" if sys.platform == "darwin" else "Ctrl+Shift+S"
    assert str(w.hotkeys.spec) == expected
    w.rhythm.delay.setValue(0)
    t = threading.Thread(target=w.hotkeys.trigger)
    t.start()
    t.join()
    until(app, lambda: w.engine.snapshot().click_count > 0)
    w.show_mini()
    assert isinstance(w.mini, MiniOverlay) and w.mini.isVisible() and not w.isVisible()
    assert w.mini.action.toolTip() == w.tray_action.text() == "停止连点"
    w.mini.action.click()
    until(app, lambda: w.mini.action.toolTip() == "开始连点")
    assert w.mini.count.text() != "0 次"
    w.mini.restore.click()
    assert w.isVisible() and not w.mini.isVisible() and w.tray_action.text() == "开始连点"


def test_countdown_and_failsafe_visible_in_ui(window, app):
    w = window
    w.rhythm.delay.setValue(8)
    w.action.click()
    assert "倒计时" in w.status.text() and "停止连点" in w.action.text()
    assert not w.target.isEnabled()
    w.mouse.move(Point(1,1))
    until(app, lambda: "紧急停止" in w.result.text())
    assert "待机" in w.status.text() and w.target.isEnabled()


def test_permission_strip_rechecks_and_blocks_start(window, monkeypatch):
    w = window
    monkeypatch.setattr(w.mouse, "needs_permission", lambda: True)
    w.check_permission()
    w.action.click()
    assert w.permission.isVisible() and w.engine.snapshot().state == EngineState.IDLE
    monkeypatch.setattr(w.mouse, "needs_permission", lambda: False)
    w.check_permission()
    assert not w.permission.isVisible()


def test_picker_fixed_multiple_and_escape(window, app):
    w = window
    w.target.target.select("fixed")
    next(b for b in w.target.fixed_box.findChildren(QPushButton) if "拾取" in b.text()).click()
    assert not w.isVisible() and w.picker.surfaces
    w.mouse.move(Point(-592, 280))
    QTest.mouseClick(w.picker.surfaces[0], Qt.MouseButton.LeftButton, pos=QPoint(100, 80))
    assert (w.target.x.value(), w.target.y.value()) == (-592, 280)
    assert w.picker is None and w.isVisible()
    w.target.target.select("sequence")
    w.pick_coordinates()
    for point in (Point(100, 200), Point(300, 400)):
        w.mouse.move(point)
        QTest.mouseClick(w.picker.surfaces[0], Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.ShiftModifier, QPoint(90, 70))
    QTest.keyClick(w.picker.surfaces[0], Qt.Key.Key_Escape)
    assert w.picker is None and [(s.x,s.y) for s in w.target.steps] == [(100, 200), (300, 400)]
    assert not any(e.kind in ("down", "up") for e in w.mouse.events)


def test_exit_while_holding_releases_and_unregisters(window, app):
    w = window
    w.rhythm.delay.setValue(0)
    w.target.mode.select("hold")
    w.tray_action.trigger()
    until(app, lambda: bool(w.mouse.pressed))
    w.close()
    assert not w.mouse.pressed and w.hotkeys.spec is None
    assert w.engine.snapshot().state == EngineState.IDLE
