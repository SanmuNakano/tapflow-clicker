from __future__ import annotations

import logging
from functools import partial
from typing import Optional

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QInputDialog, QLabel, QMainWindow,
                               QMenu, QSystemTrayIcon, QVBoxLayout, QWidget)

from ..config import ClickConfig, ConfigManager, InputKind, SequencePoint, StopCondition, TargetMode
from ..engine import ClickEngine, EngineState
from ..platform import native_backends
from ..platform.base import ClickMode, HotkeyBackend, HotkeySpec, MouseBackend, MouseButton, Point
from ..single_instance import SingleInstanceGuard
from .cards import RhythmCard, StepDialog, StopCard, TargetCard
from .overlays import MiniOverlay, PointMarkersOverlay, ScreenPicker, desktop_ui
from .visuals import icon, palette, style_app
from .widgets import SmoothScrollArea, button, label, refresh, row


class MainWindow(QMainWindow):
    hotkey_pressed = Signal(int)
    backend_error = Signal(str)
    state_changed = Signal()

    def __init__(self, mouse: Optional[MouseBackend] = None, hotkeys: Optional[HotkeyBackend] = None,
                 store: Optional[ConfigManager] = None, *, engine: Optional[ClickEngine] = None,
                 guard: Optional[SingleInstanceGuard] = None):
        super().__init__()
        if engine is not None:
            if mouse is not None and mouse is not engine.mouse:
                raise ValueError("主窗口与点击引擎须共用鼠标后端")
            mouse = engine.mouse
        if mouse is None or hotkeys is None:
            native_mouse, native_hotkeys = native_backends()
            mouse = native_mouse if mouse is None else mouse
            hotkeys = native_hotkeys if hotkeys is None else hotkeys
        self.mouse, self.hotkeys = mouse, hotkeys
        self.store = store if store is not None else ConfigManager()
        self.engine = engine if engine is not None else ClickEngine(self.mouse)
        self._loading, self._closed, self._dirty = True, False, False
        self._generation = 0
        self._bound = False
        self._pending_key = None
        self._phase = None
        self._mini_placed = False
        self.picker = None
        self.guard = guard
        self.point_markers = {}
        self.setWindowTitle("TapFlow 轻点连点器")
        self.resize(484, 700)
        self.setMinimumSize(438, 425)
        self.root = QWidget()
        self.root.setObjectName("root")
        self.setCentralWidget(self.root)
        outer = QVBoxLayout(self.root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._header(outer)
        self.scroll = SmoothScrollArea()
        self.scroll.setObjectName("scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page = QWidget()
        self.page.setObjectName("page")
        layout = QVBoxLayout(self.page)
        layout.setContentsMargins(18, 0, 18, 2)
        layout.setSpacing(10)
        self.permission = self._permission_banner()
        layout.addWidget(self.permission)
        self.rhythm, self.target, self.stopping = RhythmCard(), TargetCard(), StopCard()
        self._rhythm_title = self.rhythm.findChild(QLabel, "cardTitle")
        self.cards = [self.rhythm, self.target, self.stopping]
        for card in self.cards:
            layout.addWidget(card)
            card.changed.connect(self._edited)
        layout.addStretch()
        self.scroll.setWidget(self.page)
        outer.addWidget(self.scroll, 1)
        self._footer(outer)
        self.mini = MiniOverlay()
        self.mini.toggle_requested.connect(self.toggle)
        self.mini.restore_requested.connect(self.show_main)
        self.target.pick.connect(self.pick_coordinates)
        self.target.add.connect(self.add_manual)
        self.target.changed.connect(self._sync_markers)
        self.target.preview_button.toggled.connect(self._sync_markers)
        QApplication.instance().screenAdded.connect(self._sync_markers)
        QApplication.instance().screenRemoved.connect(self._sync_markers)
        self.target.key_recorder.listening.connect(self._recording)
        recorder = self.stopping.recorder
        recorder.listening.connect(self._recording)
        recorder.captured.connect(self._capture)
        recorder.invalid.connect(self.message)
        self.hotkey_pressed.connect(self._on_hotkey, Qt.ConnectionType.QueuedConnection)

        self.save_timer = QTimer(self, interval=280, singleShot=True)
        self.save_timer.timeout.connect(self._save)
        self.poll = QTimer(self, interval=80)
        self.poll.timeout.connect(self.sync)
        self.permission_poll = QTimer(self, interval=1500)
        self.permission_poll.timeout.connect(self.check_permission)

        self.load(self.store.settings.active_config)
        self.pin.setChecked(self.store.settings.always_on_top)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.store.settings.always_on_top)
        self._make_tray()
        self.apply_theme()
        self._loading = False
        self.backend_error.connect(self.message, Qt.ConnectionType.QueuedConnection)
        self.state_changed.connect(self.sync, Qt.ConnectionType.QueuedConnection)
        self._unsubscribe_error = self.engine.on_error(lambda exc: self.backend_error.emit(str(exc)))
        self._unsubscribe_state = self.engine.on_state_change(lambda _: self.state_changed.emit())
        self._bind(self.store.settings.hotkey)
        self.check_permission()
        self.permission_poll.start()
        if self.store.notice:
            self.message(self.store.notice)
        self.sync()
        if self.guard is not None:
            self.guard.activated.connect(self.show_main)
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def _header(self, outer):
        head = QHBoxLayout()
        head.setContentsMargins(19, 14, 15, 12)
        head.setSpacing(6)
        outer.addLayout(head)
        self.mark = label("")
        head.addWidget(self.mark)
        head.addSpacing(2)
        head.addWidget(label("TapFlow 轻点", "brandTitle"))
        self.status = label("●  待机", "status")
        head.addWidget(self.status)
        head.addStretch()
        self.tools = {}
        for key, title, slot in [("pin", "置顶窗口", self.toggle_pin), ("mini", "迷你悬浮条", self.show_mini),
                                 ("theme", "切换浅色或深色", self.toggle_theme), ("presets", "方案预设", self.presets_menu)]:
            b = button("", "tool", slot)
            b.setToolTip(title)
            b.setAccessibleName(title)
            b.setFixedSize(27, 28)
            b.setIconSize(QSize(18, 18))
            head.addWidget(b)
            self.tools[key] = b
        self.pin = self.tools["pin"]
        self.pin.setCheckable(True)

    def _permission_banner(self):
        w = QFrame()
        w.setObjectName("permission")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(11, 8, 11, 8)
        layout.addWidget(label("允许辅助功能后，TapFlow 才能发送鼠标点击和键盘按键"))
        line = row(layout)
        line.addWidget(button("打开系统设置", slot=self._open_settings))
        line.addWidget(button("重新检测", slot=self.check_permission))
        line.addStretch()
        w.hide()
        return w

    def _open_settings(self):
        try:
            self.mouse.open_settings()
        except OSError as exc:
            self.message(str(exc))

    def check_permission(self):
        needed = self.mouse.needs_permission()
        self.permission.setVisible(needed)
        return needed

    def _footer(self, outer):
        footer = QWidget()
        footer.setObjectName("footer")
        layout = QVBoxLayout(footer)
        layout.setSpacing(7)
        layout.setContentsMargins(19, 8, 19, 14)
        self.notice = label("", "notice")
        self.notice.setWordWrap(True)
        self.notice.hide()
        layout.addWidget(self.notice)
        self.action = button("开始连点 (F6)", "primary", self.toggle)
        self.action.setFixedHeight(44)
        layout.addWidget(self.action)
        line = row(layout)
        self.result = label("待机", "hint")
        self.stats = label("", "hint")
        line.addWidget(self.result)
        line.addStretch()
        line.addWidget(self.stats)
        outer.addWidget(footer)

    def _make_tray(self):
        self.tray = QSystemTrayIcon(self)
        self.tray.setToolTip("TapFlow 轻点")
        self.tray_menu = QMenu(self)
        self.tray_action = self.tray_menu.addAction("开始连点", self.toggle)
        self.tray_menu.addAction("显示主窗口", self.show_main)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("退出", self.close)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_activated)

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_main()

    @Slot(str)
    def message(self, text):
        if self._closed:
            return
        self.notice.setText(text)
        self.notice.setVisible(bool(text))
        if self.mini.isVisible() and text:
            self.show_main()

    def settings(self) -> ClickConfig:
        r, t, s = self.rhythm, self.target, self.stopping
        unit = r.interval_unit
        return ClickConfig(interval_value=r.ms / unit.milliseconds, interval_unit=unit,
                           jitter_ms=r.jitter.value(), start_delay_sec=r.delay.value(),
                           input_kind=InputKind(t.input_kind.value()), key_name=t.key_recorder.value,
                           target_mode=TargetMode(t.target.value()), fixed_x=t.x.value(), fixed_y=t.y.value(),
                           sequence_points=list(t.steps), button=MouseButton(t.key.value()),
                           click_mode=ClickMode(t.mode.value()), stop_condition=StopCondition(s.stop.value()),
                           max_clicks=s.count.value(), max_duration_sec=s.duration.value(), failsafe_enabled=s.safe.isChecked())

    def load(self, cfg: ClickConfig):
        previous = self._loading
        self._loading = True
        try:
            for card in self.cards:
                card.load(cfg)
        finally:
            self._loading = previous
        self._update_preview()
        self._sync_markers()
        self._edited()

    def _update_preview(self):
        multi = self.target.is_sequence
        intervals = tuple(max(1, s.delay_ms) for s in self.target.steps) if multi else (self.rhythm.ms,)
        r = self.rhythm
        action = "按键" if self.target.input_kind.value() == InputKind.KEYBOARD else "点击"
        self._rhythm_title.setText(f"{action}节奏")
        r.interval_title.setText("新点间隔" if multi else f"{action}间隔")
        r.interval.setAccessibleName(r.interval_title.text())
        r.preview.setAccessibleName(f"一秒内的{action}节奏预览")
        r.preview.setToolTip(f"每条蓝线表示一次{action}动作，按标称间隔预览一秒")
        r.preview.intervals = intervals
        r.preview.update()
        if intervals:
            cps = 1000 * len(intervals) / sum(intervals)
            r.cps.setText(f"{cps:.3g} CPS")
        else:
            r.cps.setText("— CPS")
        r.cps.setToolTip("按所有点后间隔计算的平均每秒动作数" if multi else "按当前间隔计算的每秒动作数")

    @Slot()
    def _sync_markers(self):
        if self._loading:
            return
        preview = (not self._closed and self.target.preview_button.isChecked() and self.target.is_sequence
                   and self.target.steps and not self.picker and not self.mini.isVisible()
                   and self.engine.snapshot().state == EngineState.IDLE)
        screens = QApplication.screens() if preview else []
        for screen in list(self.point_markers):
            if screen not in screens:
                self.point_markers.pop(screen).close()
        for screen in screens:
            if screen not in self.point_markers:
                self.point_markers[screen] = PointMarkersOverlay(screen)
            overlay = self.point_markers[screen]
            overlay.set_points(self.target.steps)
            overlay.show()

    def _edited(self):
        if not self._loading and not self._closed:
            self._update_preview()
            self.sync()
            self._dirty = True
            self.save_timer.start()

    def _save(self):
        if not self._dirty and self.store.path.exists():
            return
        self.store.settings.active_config = self.settings()
        try:
            self.store.save()
            self._dirty = False
        except (OSError, ValueError) as exc:
            if self._closed:
                logging.getLogger(__name__).error("保存配置失败 · %s", exc)
            else:
                self.message(f"保存配置失败 · {exc}")

    def apply_theme(self):
        dark = self.store.settings.theme == "dark"
        style_app(QApplication.instance(), dark)
        c = palette(dark)
        brand = icon("brand", c["accent"] if dark else None, 64)
        self.mark.setPixmap(brand.pixmap(QSize(36, 36)))
        self.setWindowIcon(brand)
        QApplication.setWindowIcon(brand)
        self.tray.setIcon(brand)
        if desktop_ui() and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self.rhythm.preview.dark = dark
        self.rhythm.preview.update()
        for key, w in self.tools.items():
            glyph = ("sun" if dark else "moon") if key == "theme" else key
            w.setIcon(icon(glyph, c["accent"] if key == "pin" and self.store.settings.always_on_top else c["muted"]))
        for card in self.cards:
            card.recolor(dark)
        self.stopping.recorder.setIcon(icon("keyboard", c["muted"]))
        self.target.key_recorder.setIcon(icon("keyboard", c["muted"]))
        self._phase = None
        self.sync()

    def toggle_theme(self):
        self.store.settings.theme = "dark" if self.store.settings.theme == "light" else "light"
        self.apply_theme()
        self._edited()

    def toggle_pin(self):
        self.store.settings.always_on_top = self.pin.isChecked()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.store.settings.always_on_top)
        self.show()
        c = palette(self.store.settings.theme == "dark")
        self.pin.setIcon(icon("pin", c["accent"] if self.store.settings.always_on_top else c["muted"]))
        self._edited()

    def presets_menu(self):
        menu = QMenu(self)
        for preset in self.store.settings.presets:
            name = preset.name
            menu.addAction(name, partial(self.load_preset, name))
        menu.addSeparator()
        menu.addAction("保存为新方案…", self._name_preset)
        removable = [p for p in self.store.settings.presets if not p.builtin]
        if removable:
            sub = QMenu("删除自定义方案", menu)
            menu.addMenu(sub)
            for preset in removable:
                name = preset.name
                sub.addAction(name, partial(self.delete_preset, name))
        anchor = self.tools["presets"]
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))
        menu.deleteLater()

    def _name_preset(self):
        name, ok = QInputDialog.getText(self, "保存新方案", "方案名称")
        if ok:
            self.save_preset(name)

    def save_preset(self, name):
        try:
            if any(p.name == name.strip() for p in self.store.settings.presets):
                raise ValueError("方案名称已存在，请使用其他名称")
            self.store.settings.active_config = self.settings()
            self.store.save_preset(name, self.store.settings.active_config)
            self.message("")
            self.result.setText(f"已保存 · {name.strip()}")
        except (OSError, ValueError) as exc:
            self.message(str(exc))

    def load_preset(self, name):
        try:
            self.load(self.store.load_preset(name))
            self.message("")
            self.result.setText(f"已载入 · {name}")
        except (OSError, KeyError, ValueError) as exc:
            self.message(str(exc))

    def delete_preset(self, name):
        try:
            self.store.delete_preset(name)
            self.message("")
            self.result.setText(f"已删除 · {name}")
        except (OSError, KeyError, ValueError) as exc:
            self.message(str(exc))

    def _unbind(self):
        self._generation += 1
        self._bound = False
        self._phase = None
        self.hotkeys.unregister()

    def _bind(self, value):
        self._generation += 1
        generation = self._generation
        try:
            error = self.hotkeys.register(HotkeySpec.parse(value), lambda: self.hotkey_pressed.emit(generation))
        except (OSError, RuntimeError, ValueError) as exc:
            error = str(exc)
        self._bound = not error
        recorder = self.stopping.recorder
        recorder.value = value
        recorder.setText(value if self._bound else value + " · 未注册")
        self._phase = None
        if error:
            self.message(error)
        return error

    def _capture(self, value):
        self._pending_key = value

    def _recording(self, active):
        if self._closed:
            return
        if active:
            self._unbind()
            self._pending_key = None
        else:
            old = self.store.settings.hotkey
            candidate = self._pending_key or old
            self._pending_key = None
            error = self._bind(candidate)
            if error and candidate != old:
                self._bind(old)
                self.message(error)
            elif not error:
                self.store.settings.hotkey = candidate
                self.message("")
                self._edited()
        self.sync()

    @Slot(int)
    def _on_hotkey(self, generation):
        if generation == self._generation and self._bound and not self._closed:
            self.toggle()

    def toggle(self):
        if self._closed:
            return
        if self.engine.snapshot().state != EngineState.IDLE:
            self.engine.stop()
        elif not (self.picker or self.stopping.recorder.isChecked() or self.target.key_recorder.isChecked()
                  or QApplication.activeModalWidget()):
            if self.check_permission():
                self.show_main()
                self.scroll.ensureWidgetVisible(self.permission)
                return
            try:
                self.target.preview_button.setChecked(False)
                self.engine.start(self.settings())
                self.message("")
            except (ValueError, OSError) as exc:
                self.message(str(exc))
        self.sync()

    @Slot()
    def sync(self):
        if self._closed:
            return
        state = self.engine.snapshot()
        active = state.state != EngineState.IDLE
        if active:
            self.target.preview_button.setChecked(False)
        if active and not self.poll.isActive():
            self.poll.start()
        elif not active:
            self.poll.stop()
        reason = {"manual": "手动停止", "failsafe": "触发左上角紧急停止", "duration": "已到限定时长",
                  "count": "已到限定次数", "error": "运行中止"}.get(state.stop_reason, "")
        if state.state == EngineState.COUNTDOWN:
            title = f"倒计时 {state.countdown_remaining_sec}s"
        elif active:
            title = "运行中"
        else:
            title = "待机"
        suffix = f" · {state.click_count}" if state.state == EngineState.RUNNING else ""
        keyboard = self.target.input_kind.value() == InputKind.KEYBOARD
        target = f"按键 {self.target.key_recorder.value}" if keyboard else "鼠标点击"
        if self.target.key_recorder.isChecked():
            status = "录制目标按键"
        elif self.stopping.recorder.isChecked():
            status = "录制全局快捷键"
        else:
            status = f"{title}{suffix} · {target}"
        self.status.setText("●  " + status)
        mini_title = "紧急停止" if state.stop_reason == "failsafe" else title
        if keyboard:
            mini_title += f" · {target}"
        self.mini.update_state(state.state.value, state.click_count, mini_title, self.store.settings.theme == "dark")
        text = "停止连点" if active else "开始连点"
        if self._phase != (state.state, reason):
            self._phase = (state.state, reason)
            self.status.setProperty("phase", state.state.value)
            refresh(self.status)
            self.action.setProperty("active", active)
            refresh(self.action)
            self.action.setIcon(icon("stop" if active else "play", "white", 16))
            self.action.setText(text + (f" ({self.store.settings.hotkey})" if self._bound else ""))
            for card in self.cards:
                card.setEnabled(not active)
            self.tools["presets"].setEnabled(not active)
            self.result.setText(reason or title)
            self.tray_action.setText(text)
            self.tray.setToolTip("TapFlow 轻点 · " + (reason or title))
        if state.state == EngineState.COUNTDOWN:
            self.result.setText(title)
        seconds = int(state.elapsed_sec)
        self.stats.setText(f"已执行  {state.click_count} 次     ·     运行  {seconds // 60:02}:{seconds % 60:02}")

    def show_mini(self):
        if self._closed or self.picker:
            return
        self.target.preview_button.setChecked(False)
        if not self._mini_placed:
            self.mini.move(self.frameGeometry().topLeft() + QPoint(10, 12))
            self._mini_placed = True
        self.mini.adjustSize()
        self.mini.show()
        self.hide()

    @Slot()
    def show_main(self):
        if self._closed:
            return
        if self.picker:
            self.picker.close()
            return
        self.showNormal()
        self.mini.hide()
        self._sync_markers()
        if desktop_ui():
            self.raise_()
            self.activateWindow()

    def _new_step(self, point):
        return SequencePoint(point.x, point.y, max(1, round(self.rhythm.ms)))

    def add_manual(self):
        dlg = StepDialog(self._new_step(Point(self.target.x.value(), self.target.y.value())), self)
        if dlg.exec():
            self.target.append(dlg.step())

    def pick_coordinates(self):
        if (self.picker or self.target.input_kind.value() != InputKind.MOUSE
                or self.engine.snapshot().state != EngineState.IDLE):
            return
        self.picker = ScreenPicker(self.mouse, self.target.is_sequence, self, points=self.target.steps)
        self._sync_markers()
        self.picker.picked.connect(self._picked)
        self.picker.finished.connect(self._end_pick)
        self.picker.failed.connect(self.message)
        self.hide()
        try:
            self.picker.show()
        except OSError as exc:
            self.picker.fail(str(exc))

    def _picked(self, point):
        if self.picker.multi:
            self.target.append(self._new_step(point))
        else:
            self.target.x.setValue(point.x)
            self.target.y.setValue(point.y)

    def _end_pick(self):
        if self.picker:
            self.picker.deleteLater()
            self.picker = None
        self.show_main()

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self.target.preview_button.setChecked(False)
        self._sync_markers()
        self.poll.stop()
        self.permission_poll.stop()
        self.save_timer.stop()
        self.engine.stop()
        self.engine.join()
        self._unsubscribe_state()
        self._unsubscribe_error()
        try:
            self._unbind()
        except (OSError, RuntimeError) as exc:
            logging.getLogger(__name__).error("注销快捷键失败 · %s", exc)
        if self.picker:
            self.picker.close()
        self.tray.hide()
        self.mini.hide()
        self._save()
        if self.guard is not None:
            self.guard.close()

    def closeEvent(self, event):
        self.shutdown()
        event.accept()
        QApplication.instance().quit()
