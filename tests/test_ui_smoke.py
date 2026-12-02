from __future__ import annotations

from time import monotonic
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

from tapflow.config import ConfigManager, TargetMode
from tapflow.engine import EngineState
from tapflow.platform.base import HotkeySpec, MouseButton
from tapflow.platform.mock_backend import MockHotkeyBackend, MockMouseBackend, MouseEvent
from tapflow.ui import MainWindow, main_window


@pytest.fixture
def window(app, tmp_path):
    assert app.platformName() == "offscreen"
    store = ConfigManager(tmp_path / "config.json")
    win = MainWindow(MockMouseBackend(), MockHotkeyBackend(), store)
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
