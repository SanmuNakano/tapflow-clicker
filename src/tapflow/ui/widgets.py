from __future__ import annotations

import sys
from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QEvent, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QButtonGroup, QCheckBox, QDoubleSpinBox, QFrame,
                               QHBoxLayout, QLabel, QPushButton, QScrollArea, QScroller, QSizePolicy,
                               QSpinBox, QVBoxLayout, QWidget)

from ..platform.base import HotkeySpec, normalize_key_name
from .visuals import icon, palette


def label(text, name=""):
    w = QLabel(text)
    w.setObjectName(name)
    return w


def button(text, name="", slot=None):
    w = QPushButton(text)
    w.setObjectName(name)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.setAutoDefault(False)
    if slot is not None:
        w.clicked.connect(slot)
    return w


def row(layout, spacing=8):
    line = QHBoxLayout()
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(spacing)
    layout.addLayout(line)
    return line


def refresh(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


class SmoothScrollArea(QScrollArea):
    def __init__(self):
        super().__init__()
        QScroller.grabGesture(self.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        self.animation = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self.animation.setDuration(140)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def wheelEvent(self, event):
        # Trackpads already provide smooth pixel deltas and native momentum.
        if not event.pixelDelta().isNull() or not event.angleDelta().y():
            self.animation.stop()
            return super().wheelEvent(event)
        bar = self.verticalScrollBar()
        running = self.animation.state() == QAbstractAnimation.State.Running
        origin = self.animation.endValue() if running else bar.value()
        target = max(bar.minimum(), min(bar.maximum(), origin - round(event.angleDelta().y() * 0.6)))
        self.animation.stop()
        self.animation.setStartValue(bar.value())
        self.animation.setEndValue(target)
        self.animation.start()
        event.accept()


class NumberBox(QDoubleSpinBox):
    def textFromValue(self, value):
        return f"{value:.{self.decimals()}f}".rstrip("0").rstrip(".") if self.decimals() else str(round(value))

    def valueFromText(self, text):
        try:
            return float(text.removesuffix(self.suffix()).strip())
        except ValueError:
            return super().valueFromText(text)


def number(low, high, value, suffix="", decimals=0):
    widget = NumberBox() if decimals else QSpinBox()
    if decimals:
        widget.setDecimals(decimals)
    widget.setRange(low, high)
    widget.setValue(value)
    widget.setSuffix(suffix)
    widget.setMinimumHeight(28)
    widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    widget.setKeyboardTracking(False)
    return widget


class Segments(QFrame):
    changed = Signal(str)

    def __init__(self, options):
        super().__init__()
        self.setObjectName("segments")
        self.group = QButtonGroup(self)
        self.buttons = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(1)
        for key, title in options:
            item = button(title, "segment")
            item.setCheckable(True)
            item.setMinimumHeight(24)
            item.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.group.addButton(item)
            self.buttons[key] = item
            layout.addWidget(item, 1)
            item.toggled.connect(lambda checked, k=key: self.changed.emit(k) if checked else None)
        next(iter(self.buttons.values())).setChecked(True)

    def value(self):
        return next(key for key, item in self.buttons.items() if item.isChecked())

    def select(self, key):
        self.buttons[key].setChecked(True)


class Card(QFrame):
    changed = Signal()

    def __init__(self, title, glyph):
        super().__init__()
        self.setObjectName("card")
        self.glyph = glyph
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(15, 12, 15, 12)
        self.box.setSpacing(9)
        self.header = row(self.box)
        self.tile = label("", "tile")
        self.tile.setFixedSize(26, 26)
        self.tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.header.addWidget(self.tile)
        self.header.addWidget(label(title, "cardTitle"))
        self.header.addStretch()
        self.recolor(False)

    def recolor(self, dark):
        self.tile.setPixmap(icon(self.glyph, palette(dark)["accent"]).pixmap(QSize(18, 18)))


class Switch(QCheckBox):
    def sizeHint(self):
        return QSize(34, 20)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#2563EB" if self.isChecked() else "#8491A4"))
        p.drawRoundedRect(1, 1, 32, 18, 9, 9)
        p.setBrush(QColor("white"))
        p.drawEllipse(17 if self.isChecked() else 3, 3, 14, 14)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor("#8EB4FF"))
            p.drawRoundedRect(0, 0, 33, 19, 9, 9)
        p.end()


def _letter_digit_or_function(key):
    if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
        return f"F{key - Qt.Key.Key_F1 + 1}"
    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z or Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
        return chr(key)
    return None


class _RecorderButton(QPushButton):
    listening = Signal(bool)

    def __init__(self, value, prompt):
        super().__init__()
        self.setObjectName("record")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.value = value
        self.prompt = prompt
        self.setText(self.value)
        self.toggled.connect(self._listen)

    def _listen(self, active):
        self.setText(self.prompt if active else self.value)
        if active:
            self.setFocus()
            QApplication.instance().installEventFilter(self)
        else:
            QApplication.instance().removeEventFilter(self)
        self.listening.emit(active)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonPress and isinstance(watched, QWidget) and watched is not self:
            self.setChecked(False)
        return False

    def focusOutEvent(self, event):
        self.setChecked(False)
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self.setChecked(False)
        super().hideEvent(event)


class KeyRecorder(_RecorderButton):
    changed = Signal(str)
    _special_keys = {
        Qt.Key.Key_Space: "Space", Qt.Key.Key_Return: "Enter", Qt.Key.Key_Enter: "Enter",
        Qt.Key.Key_Tab: "Tab", Qt.Key.Key_Escape: "Esc", Qt.Key.Key_Backspace: "Backspace",
        Qt.Key.Key_Up: "Up", Qt.Key.Key_Down: "Down", Qt.Key.Key_Left: "Left", Qt.Key.Key_Right: "Right",
    }

    def __init__(self):
        super().__init__("Space", "请按目标按键…")
        self.setAccessibleName("录制目标按键")
        self.setToolTip("点击录制单个按键，再次点击或点击外部取消")

    def set_key(self, value):
        key = normalize_key_name(value)
        changed = key != self.value
        self.value = key
        self.setChecked(False)
        self.setText(key)
        if changed:
            self.changed.emit(key)

    def event(self, event):
        # Intercept Tab before focus traversal. Finish on release so the global
        # hotkey stays suspended through auto-repeat of the recorded key.
        if self.isChecked():
            if event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
                event.accept()
                return True
            if event.type() == QEvent.Type.KeyRelease:
                mod = Qt.KeyboardModifier
                if not event.isAutoRepeat() and event.modifiers() in (mod.NoModifier, mod.KeypadModifier):
                    name = self._special_keys.get(event.key()) or _letter_digit_or_function(event.key())
                    if name:
                        self.set_key(name)
                return True
        return super().event(event)


class HotkeyRecorder(_RecorderButton):
    captured = Signal(str)
    invalid = Signal(str)

    def __init__(self):
        super().__init__("F6", "请按下快捷键…")
        self.setToolTip("录制全局快捷键，Esc 取消")

    def keyPressEvent(self, event):
        if not self.isChecked():
            return super().keyPressEvent(event)
        key = event.key()
        if event.isAutoRepeat():
            return
        if key == Qt.Key.Key_Escape:
            self.setChecked(False)
            return
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Meta, Qt.Key.Key_Shift, Qt.Key.Key_Alt):
            return
        keyname = _letter_digit_or_function(key)
        if keyname is None:
            self.invalid.emit("请选择 F1–F12、字母或数字键，可搭配修饰键")
            return
        ctrl, meta = "Ctrl", "Cmd"
        if sys.platform == "darwin":  # Qt maps the physical Command key to ControlModifier.
            ctrl, meta = meta, ctrl
        mod = Qt.KeyboardModifier
        parts = [name for flag, name in ((mod.ControlModifier, ctrl), (mod.MetaModifier, meta),
                                         (mod.AltModifier, "Alt"), (mod.ShiftModifier, "Shift"))
                 if event.modifiers() & flag]
        self.captured.emit(str(HotkeySpec.parse("+".join(parts + [keyname]))))
        self.setChecked(False)


class CadencePreview(QFrame):
    """Show the nominal click times across one second."""

    def __init__(self):
        super().__init__()
        self.intervals = (100,)
        self.dark = False
        self.setFixedHeight(33)
        self.setAccessibleName("一秒内的点击节奏预览")
        self.setToolTip("每条蓝线表示一次点击动作，按标称间隔预览一秒")

    def paintEvent(self, event):
        from PySide6.QtCore import QLineF, QRectF
        from PySide6.QtGui import QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = palette(self.dark)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c["tint"]))
        p.drawRoundedRect(QRectF(self.rect()), 7, 7)
        font = p.font()
        font.setPixelSize(10)
        p.setFont(font)
        p.setPen(QColor(c["muted"]))
        p.drawText(QRectF(9, 0, 47, self.height()), Qt.AlignmentFlag.AlignVCenter, "1 秒预览")
        left, end = 63, self.width()-12
        width = max(1, end-left)
        for i in range(21):
            x = left + width * i / 20
            p.setPen(QColor(c["soft"]))
            p.drawLine(QLineF(x, 24 if i % 5 else 21, x, 26))
        p.setPen(QColor(c["soft"]))
        p.drawLine(QLineF(left, 17, end, 17))
        pen = QPen(QColor(c["accent"]), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        if self.intervals:
            elapsed, i = 0.0, 0
            while elapsed < 1000:
                x = left + width * elapsed / 1000
                p.drawLine(QLineF(x, 8, x, 17))
                elapsed += max(1, self.intervals[i % len(self.intervals)])
                i += 1
        p.end()
