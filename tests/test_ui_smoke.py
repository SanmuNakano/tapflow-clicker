from __future__ import annotations

from time import monotonic
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt
from PySide6.QtGui import QPalette
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QLabel, QMenu

from tapflow.config import ConfigManager, InputKind, SequencePoint, TargetMode
from tapflow.engine import EngineState
from tapflow.platform.base import HotkeySpec, MouseButton, Point
from tapflow.platform.mock_backend import MockHotkeyBackend, MockMouseBackend, MouseEvent
from tapflow.single_instance import SingleInstanceGuard
from tapflow.ui import MainWindow, PointMarkersOverlay, main_window


@pytest.fixture
def window(app, tmp_path):
    assert app.platformName() == "offscreen"
    store = ConfigManager(tmp_path / "config.json")
    win = MainWindow(MockMouseBackend(), MockHotkeyBackend(), store, guard=SingleInstanceGuard())
    try:
        win.show()
        app.processEvents()
        yield win
    finally:
        win.shutdown()
        win.hide()
        win.mini.deleteLater()
        win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def wait_for_text(label, expected):
    deadline = monotonic() + 3
    while label.text() != expected and monotonic() < deadline:
        QTest.qWait(10)
    assert label.text() == expected


def test_initial_window_theme_and_pin(window, app):
    assert window.isVisible()
    assert window.windowTitle() == "TapFlow 轻点连点器"
    assert window.hotkeys.spec == HotkeySpec.parse("F6")
    assert window.action.text() == "开始连点 (F6)"
    assert window.status.property("phase") == "idle"
    assert not window.permission.isVisible()
    assert window.settings() == window.store.settings.active_config

    assert window.store.settings.theme == "light"
    light = app.palette().color(QPalette.ColorRole.Window)
    window.tools["theme"].click()
    assert window.store.settings.theme == "dark"
    assert app.palette().color(QPalette.ColorRole.Window).lightness() < light.lightness()
    window.tools["theme"].click()
    assert window.store.settings.theme == "light"
    assert app.palette().color(QPalette.ColorRole.Window) == light

    flag = Qt.WindowType.WindowStaysOnTopHint
    assert not window.windowFlags() & flag
    for pinned in (True, False):
        window.pin.click()
        assert window.store.settings.always_on_top is pinned
        assert bool(window.windowFlags() & flag) is pinned
        assert window.isVisible()


def test_target_mode_controls_follow_selection(window):
    card = window.target
    for mode in (TargetMode.CURSOR, TargetMode.FIXED, TargetMode.SEQUENCE, TargetMode.CURSOR):
        card.target.buttons[mode].click()
        assert window.settings().target_mode == mode
        assert card.fixed_box.isVisible() == (mode == TargetMode.FIXED)
        assert card.single.isVisible() == (mode != TargetMode.SEQUENCE)
        assert card.multi.isVisible() == (mode == TargetMode.SEQUENCE)
        title = "新点间隔" if mode == TargetMode.SEQUENCE else "点击间隔"
        assert window.rhythm.interval_title.text() == title


def test_record_target_key_and_run_three_keypresses(window, app):
    card = window.target
    card.target.buttons[TargetMode.SEQUENCE].click()
    card.append(SequencePoint(31, 42, 250))
    card.input_kind.buttons[InputKind.KEYBOARD].click()
    assert card.keyboard_box.isVisible() and not card.multi.isVisible()
    rhythm_title = window.rhythm.findChild(QLabel, "cardTitle")
    assert rhythm_title.text() == "按键节奏"
    assert window.rhythm.interval_title.text() == "按键间隔"
    assert window.rhythm.preview.intervals == (window.rhythm.ms,)
    assert "按键 Space" in window.status.text()

    recorder = card.key_recorder
    previous_hotkey = window.hotkeys.callback
    recorder.click()
    assert "录制目标按键" in window.status.text()
    assert window.hotkeys.spec is None
    previous_hotkey()
    app.processEvents()
    assert window.engine.snapshot().state == EngineState.IDLE
    QTest.keyClick(recorder, Qt.Key.Key_E)
    assert recorder.text() == "E" and "按键 E" in window.status.text()
    assert window.hotkeys.spec == HotkeySpec.parse("F6")

    window.rhythm.delay.setValue(0)
    window.stopping.stop.buttons["count"].click()
    window.stopping.count.setValue(3)
    assert QSignalSpy(window.save_timer.timeout).wait(3000)
    saved = ConfigManager(window.store.path).settings.active_config
    assert saved == window.settings()
    assert (saved.input_kind, saved.key_name) == (InputKind.KEYBOARD, "E")

    window.action.click()
    wait_for_text(window.result, "已到限定次数")
    assert window.mouse.key_events == [("down", "E"), ("up", "E")] * 3
    assert not window.mouse.pressed_keys and not window.mouse.events
    assert "3 次" in window.stats.text()

    card.input_kind.buttons[InputKind.MOUSE].click()
    assert "鼠标点击" in window.status.text()
    assert rhythm_title.text() == "点击节奏"
    assert window.rhythm.interval_title.text() == "新点间隔"
    assert window.rhythm.preview.intervals == (250,)


def test_numbered_preview_tracks_list_and_picker(window, app):
    card = window.target
    card.target.buttons[TargetMode.SEQUENCE].click()
    card.preview_button.click()
    assert not window.point_markers

    first, second = SequencePoint(20, 30), SequencePoint(40, 50)
    card.append(first)
    assert set(window.point_markers) == set(app.screens())
    overlays = list(window.point_markers.values())
    assert all(isinstance(o, PointMarkersOverlay) and o.isVisible() and o.points == (first,) for o in overlays)
    card.append(second)
    assert all(o.points == (first, second) for o in overlays)
    card.ops[0].click()  # Move the selected second point up to number one.
    assert all(o.points == (second, first) for o in overlays)

    card.pick.emit()
    assert not window.point_markers and all(not o.isVisible() for o in overlays)
    picker = window.picker
    assert picker.points == [Point(40, 50), Point(20, 30)]
    third = Point(60, 70)
    window.mouse.move(third)
    QTest.mouseClick(picker.surfaces[0], Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.ShiftModifier, QPoint(60, 70))
    assert picker.points == [Point(40, 50), Point(20, 30), third]
    assert not window.point_markers
    QTest.keyClick(picker.surfaces[0], Qt.Key.Key_Escape)
    assert window.picker is None and window.isVisible()
    assert set(window.point_markers) == set(app.screens())
    assert all(o.isVisible() and o.points == (second, first, SequencePoint(60, 70))
               for o in window.point_markers.values())
    card.preview_button.click()
    assert not window.point_markers
    card.preview_button.click()
    card.ops[4].click()  # Clearing the last points also clears the preview.
    assert not window.point_markers


@pytest.mark.parametrize("leave_preview", [
    pytest.param(lambda w: w.action.click(), id="start"),
    pytest.param(lambda w: w.target.target.buttons[TargetMode.CURSOR].click(), id="cursor"),
    pytest.param(lambda w: w.target.input_kind.buttons[InputKind.KEYBOARD].click(), id="keyboard"),
    pytest.param(lambda w: w.tools["mini"].click(), id="mini"),
    pytest.param(lambda w: w.shutdown(), id="shutdown"),
])
def test_leaving_preview_releases_marker_windows(window, leave_preview):
    window.target.target.buttons[TargetMode.SEQUENCE].click()
    window.target.append(SequencePoint(100, 120))
    window.target.preview_button.click()
    destroyed = [QSignalSpy(overlay.destroyed) for overlay in window.point_markers.values()]
    assert destroyed
    leave_preview(window)
    assert not window.target.preview_button.isChecked()
    assert not window.point_markers
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert all(spy.count() == 1 for spy in destroyed)


def test_instance_activation_restores_and_raises_main_window(window, monkeypatch):
    window.tools["mini"].click()
    monkeypatch.setattr(main_window, "desktop_ui", lambda: True)
    raise_window, activate = Mock(), Mock()
    monkeypatch.setattr(window, "raise_", raise_window)
    monkeypatch.setattr(window, "activateWindow", activate)
    window.guard.activated.emit()
    assert window.isVisible() and not window.mini.isVisible()
    raise_window.assert_called_once_with()
    activate.assert_called_once_with()
    window.showMinimized()
    window.guard.activated.emit()
    assert window.isVisible() and not window.isMinimized()


def test_preset_menu_save_switch_and_delete(window, monkeypatch):
    # Keep the menu actions and their signal connections, bypass the modal wait.
    menus = []

    class PresetMenu(QMenu):
        def exec(self, *_):
            menus.append(self)

    monkeypatch.setattr(main_window, "QMenu", PresetMenu)
    name = "固定点双击"
    monkeypatch.setattr(main_window, "QInputDialog", Mock(getText=Mock(return_value=(name, True))))

    def open_menu():
        window.tools["presets"].click()
        return menus.pop()

    def action(menu, title):
        return next(item for item in menu.actions() if item.text() == title)

    window.target.target.buttons["fixed"].click()
    window.target.x.setValue(-320)
    window.target.mode.buttons["double"].click()
    window.rhythm.quick[500].click()
    custom = window.settings()
    action(open_menu(), "保存为新方案…").trigger()
    saved = ConfigManager(window.store.path).settings
    assert next(p.config for p in saved.presets if p.name == name) == custom

    builtin = next(p for p in saved.presets if p.builtin)
    action(open_menu(), builtin.name).trigger()
    assert window.settings() == builtin.config
    assert not window.target.fixed_box.isVisible()
    action(open_menu(), name).trigger()
    assert window.settings() == custom
    assert window.target.fixed_box.isVisible()
    assert ConfigManager(window.store.path).settings.active_config == custom

    menu = open_menu()
    delete_action = action(menu, "删除自定义方案")
    action(delete_action.menu(), name).trigger()
    assert name not in [item.text() for item in open_menu().actions()]
    assert name not in [p.name for p in ConfigManager(window.store.path).settings.presets]


def test_three_clicks_from_mini_overlay_then_restore(window):
    window.rhythm.delay.setValue(0)
    window.stopping.stop.buttons["count"].click()
    window.stopping.count.setValue(3)
    point = window.mouse.position()

    window.tools["mini"].click()
    assert window.mini.isVisible() and not window.isVisible()
    assert window.mini.count.text() == "0 次"
    window.mini.action.click()
    wait_for_text(window.result, "已到限定次数")

    snapshot = window.engine.snapshot()
    assert (snapshot.state, snapshot.click_count, snapshot.stop_reason) == (EngineState.IDLE, 3, "count")
    assert window.mouse.events == [
        MouseEvent(kind, point, MouseButton.LEFT, 1)
        for _ in range(3) for kind in ("down", "up")
    ]
    assert window.mini.count.text() == "3 次"
    assert "待机" in window.mini.status.text()
    assert window.mini.action.toolTip() == "开始连点"
    window.mini.restore.click()
    assert window.isVisible() and not window.mini.isVisible()
    assert "3 次" in window.stats.text()
    assert window.status.property("phase") == "idle"
    assert window.action.text() == "开始连点 (F6)"
    assert all(card.isEnabled() for card in window.cards)
    assert not window.poll.isActive()


def test_shutdown_releases_active_hold_and_flushes_settings(window):
    window.rhythm.delay.setValue(0)
    window.target.mode.buttons["hold"].click()
    window.tools["mini"].click()
    window.hotkeys.trigger()
    wait_for_text(window.mini.count, "1 次")
    assert window.mini.status.property("phase") == "running"
    assert window.mouse.pressed == {MouseButton.LEFT}
    window.shutdown()
    window.shutdown()  # The application can request cleanup again on exit.

    assert window.engine.snapshot().state == EngineState.IDLE
    assert window.engine.snapshot().stop_reason == "manual"
    assert [event.kind for event in window.mouse.events] == ["down", "up"]
    assert not window.mouse.pressed
    assert window.hotkeys.callback is None and window.hotkeys.spec is None
    assert not any(timer.isActive() for timer in (window.poll, window.permission_poll, window.save_timer))
    assert not window.mini.isVisible() and not window.tray.isVisible()
    assert ConfigManager(window.store.path).settings.active_config == window.settings()
