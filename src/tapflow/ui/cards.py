from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QListWidget,
                               QVBoxLayout, QWidget)

from ..config import MAX_START_DELAY_SEC, ClickConfig, InputKind, IntervalUnit, SequencePoint, TargetMode
from ..platform.base import ClickMode, MouseButton
from .widgets import CadencePreview, Card, HotkeyRecorder, KeyRecorder, Segments, Switch, button, label, number, row

BUTTONS = [("left", "左键"), ("right", "右键"), ("middle", "中键")]
MODES = [("single", "单击"), ("double", "双击"), ("hold", "按住")]
MAX_MS = 86_400_000
INT_MAX = 2**31 - 1  # QSpinBox uses a signed C++ int.


class RhythmCard(Card):
    def __init__(self):
        super().__init__("点击节奏", "pulse")
        self.cps = label("", "cps")
        self.header.addWidget(self.cps)
        self.ms = 100.0
        line = row(self.box)
        self.interval_title = label("点击间隔", "muted")
        line.addWidget(self.interval_title)
        self.interval = number(1, MAX_MS, 100, decimals=8)
        self.interval.setObjectName("tempo")
        self.interval.setAccessibleName("点击间隔")
        self.interval.setMinimumWidth(75)
        line.addWidget(self.interval, 1)
        self.unit = Segments([("ms", "毫秒"), ("s", "秒"), ("min", "分钟")])
        line.addWidget(self.unit)
        self.preview = CadencePreview()
        self.box.addWidget(self.preview)
        self.quick = {}
        presets = row(self.box, 5)
        for ms, title in [(10, "10ms 极速"), (50, "50ms 高速"), (100, "100ms 常用"),
                          (500, "500ms 常规"), (1000, "1s 慢速")]:
            b = button(title, "quick", lambda _, v=ms: self.set_ms(v))
            b.setCheckable(True)
            b.setMinimumHeight(26)
            presets.addWidget(b, 1)
            self.quick[ms] = b
        self.disclose = button("", "disclosure")
        self.disclose.setCheckable(True)
        self.box.addWidget(self.disclose)
        self.details = QWidget()
        detail = QHBoxLayout(self.details)
        detail.setContentsMargins(0, 0, 0, 0)
        self.jitter = number(0, MAX_MS, 0, " ms", 3)
        self.delay = number(0, MAX_START_DELAY_SEC, 0, " s", 3)
        for title, field in [("随机抖动 ±", self.jitter), ("启动延迟", self.delay)]:
            detail.addWidget(label(title, "muted"))
            detail.addWidget(field)
            field.setAccessibleName(title)
            field.valueChanged.connect(self._timing_changed)
        self.box.addWidget(self.details)
        self.details.hide()
        self.disclose.toggled.connect(self._expand)
        self.interval.valueChanged.connect(self._edited)
        self.unit.changed.connect(lambda: self.set_ms(self.ms))
        self.set_ms(100)
        self._timing_changed()

    def _expand(self, visible):
        self.details.setVisible(visible)
        self._timing_changed()

    def _timing_changed(self):
        arrow = "▾" if self.disclose.isChecked() else "▸"
        text = f"{arrow}  抖动与延迟"
        if not self.disclose.isChecked():
            text += f"    ±{self.jitter.value():g} ms   ·   {self.delay.value():g} s"
        self.disclose.setText(text)
        self.changed.emit()

    def _edited(self, value):
        self.set_ms(max(1, value * self.interval_unit.milliseconds))

    @property
    def interval_unit(self) -> IntervalUnit:
        return IntervalUnit(self.unit.value())

    def set_ms(self, ms):
        self.ms = ms
        factor = self.interval_unit.milliseconds
        with QSignalBlocker(self.interval):
            self.interval.setRange(1 / factor, max(MAX_MS, ms) / factor)
            self.interval.setSingleStep(1 / factor if factor == 1 else 0.1)
            self.interval.setValue(ms / factor)
        self.cps.setText(f"{1000 / ms:.3g} CPS")
        self.cps.setToolTip("按当前间隔计算的每秒动作次数")
        for value, b in self.quick.items():
            b.setChecked(abs(value - ms) < 0.0001)
        self.changed.emit()

    def load(self, cfg: ClickConfig):
        self.unit.select(cfg.interval_unit)
        self.set_ms(cfg.interval_ms)
        self.jitter.setMaximum(max(MAX_MS, cfg.jitter_ms))
        self.jitter.setValue(cfg.jitter_ms)
        self.delay.setValue(cfg.start_delay_sec)


class StepDialog(QDialog):
    def __init__(self, step: SequencePoint, parent):
        super().__init__(parent)
        self.point_label = step.label
        self.setWindowTitle("编辑坐标")
        layout = QFormLayout(self)
        self.x = number(-INT_MAX - 1, INT_MAX, step.x)
        self.y = number(-INT_MAX - 1, INT_MAX, step.y)
        self.wait = number(0, INT_MAX, step.delay_ms, " ms")
        self.key, self.mode = Segments(BUTTONS), Segments(MODES[:2])
        self.key.select(step.button)
        self.mode.select(step.click_mode)
        for title, w in [("X", self.x), ("Y", self.y), ("点后等待", self.wait), ("按键", self.key), ("方式", self.mode)]:
            layout.addRow(title, w)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def step(self) -> SequencePoint:
        return SequencePoint(self.x.value(), self.y.value(), self.wait.value(),
                             MouseButton(self.key.value()), ClickMode(self.mode.value()), self.point_label)


class TargetCard(Card):
    pick = Signal()
    add = Signal()

    def __init__(self):
        super().__init__("点击目标", "target")
        self.input_kind = Segments([(InputKind.MOUSE, "鼠标点击"), (InputKind.KEYBOARD, "键盘按键")])
        self.header.addWidget(self.input_kind)
        self.target = Segments([("cursor", "跟随鼠标"), ("fixed", "固定坐标"), ("sequence", "多点循环")])
        self.box.addWidget(self.target)
        self.fixed_box = QWidget()
        fixed = QHBoxLayout(self.fixed_box)
        fixed.setContentsMargins(0, 0, 0, 0)
        self.x, self.y = (number(-INT_MAX - 1, INT_MAX, 100) for _ in range(2))
        for title, w in (("X", self.x), ("Y", self.y)):
            fixed.addWidget(label(title, "muted"))
            fixed.addWidget(w)
            w.setAccessibleName(title)
            w.valueChanged.connect(self.changed)
        fixed.addWidget(button("◎  拾取屏幕坐标", slot=lambda: self.pick.emit()))
        self.box.addWidget(self.fixed_box)

        self.keyboard_box = QWidget()
        keyboard = QVBoxLayout(self.keyboard_box)
        keyboard.setContentsMargins(0, 0, 0, 0)
        self.key_recorder = KeyRecorder()
        self.key_recorder.setMinimumHeight(30)
        self.key_recorder.changed.connect(self.changed)
        record = row(keyboard, 16)
        record.addWidget(label("目标按键", "muted"))
        record.addWidget(self.key_recorder, 1)
        quick = row(keyboard, 16)
        quick.addWidget(label("常用按键", "muted"))
        shortcuts = QHBoxLayout()
        shortcuts.setSpacing(5)
        quick.addLayout(shortcuts, 1)
        for name in ("Space", "Enter", "E", "Tab"):
            shortcut = button(name, "quick", lambda _, key=name: self.key_recorder.set_key(key))
            shortcuts.addWidget(shortcut, 1)
        self.box.addWidget(self.keyboard_box)

        self.single = QWidget()
        layout = QVBoxLayout(self.single)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.key, self.mode = Segments(BUTTONS), Segments(MODES)
        self.mouse_key_label = label("鼠标按键", "muted")
        for title, w in ((self.mouse_key_label, self.key), (label("点击方式", "muted"), self.mode)):
            line = row(layout, 16)
            line.addWidget(title)
            line.addWidget(w, 1)
            w.changed.connect(self.changed)
        self.box.addWidget(self.single)

        self.multi = QWidget()
        seq = QVBoxLayout(self.multi)
        seq.setContentsMargins(0, 0, 0, 0)
        picks = row(seq)
        picks.addWidget(button("◎  拾取屏幕坐标", slot=lambda: self.pick.emit()))
        picks.addWidget(button("＋ 手动添加", slot=lambda: self.add.emit()))
        picks.addStretch()
        self.preview_button = button("预览标号", "record")
        self.preview_button.setCheckable(True)
        picks.addWidget(self.preview_button)
        self.list = QListWidget()
        self.list.setAccessibleName("多点顺序，双击编辑")
        self.list.setFixedHeight(88)
        self.list.itemDoubleClicked.connect(lambda *_: self.edit_step())
        seq.addWidget(self.list)
        self.steps = []
        ops = row(seq, 4)
        self.ops = []
        for title, fn in [("上移", lambda: self.shift(-1)), ("下移", lambda: self.shift(1)),
                          ("编辑", self.edit_step), ("删除", self.remove), ("清空", self.clear)]:
            b = button(title, slot=fn)
            self.ops.append(b)
            ops.addWidget(b)
        self.list.currentRowChanged.connect(self._buttons)
        self.box.addWidget(self.multi)
        self.input_kind.changed.connect(self._mode)
        self.target.changed.connect(self._mode)
        self._mode()
        self._buttons()

    def _buttons(self):
        i, n = self.list.currentRow(), len(self.steps)
        for b, active in zip(self.ops, [i > 0, 0 <= i < n-1, i >= 0, i >= 0, n > 0]):
            b.setEnabled(active)

    @property
    def is_sequence(self):
        return self.input_kind.value() == InputKind.MOUSE and self.target.value() == TargetMode.SEQUENCE

    def _mode(self):
        keyboard = self.input_kind.value() == InputKind.KEYBOARD
        multi = self.is_sequence
        self.target.setVisible(not keyboard)
        self.fixed_box.setVisible(not keyboard and self.target.value() == TargetMode.FIXED)
        self.key.setVisible(not keyboard)
        self.mouse_key_label.setVisible(not keyboard)
        self.keyboard_box.setVisible(keyboard)
        self.mode.buttons[ClickMode.SINGLE].setText("单次" if keyboard else "单击")
        self.single.setVisible(not multi)
        self.multi.setVisible(multi)
        if not multi:
            self.preview_button.setChecked(False)
        self.changed.emit()

    def redraw(self, selected=0):
        self.list.clear()
        for i, s in enumerate(self.steps, 1):
            text = f"{i:02}    ({s.x}, {s.y})     {dict(BUTTONS)[s.button]}{dict(MODES)[s.click_mode]}     ·     {s.delay_ms:g} ms"
            self.list.addItem(text)
        self.list.setCurrentRow(min(len(self.steps) - 1, selected))
        self._buttons()
        self.changed.emit()

    def append(self, step):
        self.steps.append(step)
        self.redraw(len(self.steps) - 1)

    def edit_step(self):
        i = self.list.currentRow()
        if i >= 0:
            dlg = StepDialog(self.steps[i], self)
            if dlg.exec():
                self.steps[i] = dlg.step()
                self.redraw(i)

    def remove(self):
        i = self.list.currentRow()
        if i >= 0:
            self.steps.pop(i)
            self.redraw(i)

    def shift(self, delta):
        i = self.list.currentRow()
        j = i + delta
        if i >= 0 and 0 <= j < len(self.steps):
            self.steps[i], self.steps[j] = self.steps[j], self.steps[i]
            self.redraw(j)

    def clear(self):
        self.steps.clear()
        self.redraw()

    def load(self, cfg):
        self.input_kind.select(cfg.input_kind)
        self.key_recorder.set_key(cfg.key_name)
        self.target.select(cfg.target_mode)
        self.x.setValue(cfg.fixed_x)
        self.y.setValue(cfg.fixed_y)
        self.key.select(cfg.button)
        self.mode.select(cfg.click_mode)
        self.steps = list(cfg.sequence_points)
        self.redraw()


class StopCard(Card):
    def __init__(self):
        super().__init__("停止与快捷键", "control")
        self.stop = Segments([("manual", "手动停止"), ("count", "限定次数"), ("duration", "限定时长")])
        self.box.addWidget(self.stop)
        self.count = number(1, INT_MAX, 100, " 次")
        self.duration = number(0.001, 86400, 30, " 秒", 3)
        self.count.setAccessibleName("限定次数")
        self.duration.setAccessibleName("限定时长")
        for field in (self.count, self.duration):
            self.box.addWidget(field)
            field.valueChanged.connect(self.changed)
        line = row(self.box)
        line.addWidget(label("全局快捷键", "muted"))
        line.addStretch()
        self.recorder = HotkeyRecorder()
        self.recorder.setMinimumWidth(58)
        line.addWidget(self.recorder)
        safe = row(self.box)
        safe.addWidget(label("紧急停止", "muted"))
        safe.addWidget(label("鼠标移至屏幕左上角", "hint"))
        safe.addStretch()
        self.safe = Switch()
        self.safe.setAccessibleName("鼠标移至左上角紧急停止")
        self.safe.setToolTip("在倒计时、点击或按住期间移至左上角即可停止")
        self.safe.setFixedSize(34, 20)
        self.safe.setCursor(Qt.CursorShape.PointingHandCursor)
        self.safe.setChecked(True)
        safe.addWidget(self.safe)
        self.safe.toggled.connect(self.changed)
        self.stop.changed.connect(self._mode)
        self._mode()

    def _mode(self):
        self.count.setVisible(self.stop.value() == "count")
        self.duration.setVisible(self.stop.value() == "duration")
        self.changed.emit()

    def load(self, cfg):
        self.stop.select(cfg.stop_condition)
        self.count.setValue(cfg.max_clicks)
        self.duration.setMaximum(max(86400, cfg.max_duration_sec))
        self.duration.setValue(cfg.max_duration_sec)
        self.safe.setChecked(cfg.failsafe_enabled)
