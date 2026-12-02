from __future__ import annotations

import sys

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from ..platform.base import Point
from .visuals import icon, palette
from .widgets import button, label, refresh


def desktop_ui():
    return QGuiApplication.platformName() not in ("offscreen", "minimal")


def _draw_markers(painter, screen, points):
    geometry = screen.geometry()
    # GetCursorPos uses physical pixels on Windows. Qt keeps each monitor's
    # native origin but scales its size. Quartz already reports logical points.
    scale = screen.devicePixelRatio() if sys.platform == "win32" else 1.0
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = painter.font()
    font.setBold(True)
    font.setPixelSize(13)
    painter.setFont(font)
    painter.setBrush(QColor(37, 99, 235, 238))
    painter.setPen(QPen(QColor("white"), 1.5))
    for index, point in enumerate(points, 1):
        x = (point.x - geometry.x()) / scale
        y = (point.y - geometry.y()) / scale
        if 0 <= x < geometry.width() and 0 <= y < geometry.height():
            number = str(index)
            diameter = max(26, painter.fontMetrics().horizontalAdvance(number) + 8)
            badge = QRectF(x - diameter / 2, y - diameter / 2, diameter, diameter)
            painter.drawEllipse(badge)
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, number)
    painter.restore()


class PointMarkersOverlay(QWidget):
    """One input-transparent surface per screen, including mixed-DPI desktops."""

    def __init__(self, screen):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                 | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        super().__init__(None, flags)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        screen.geometryChanged.connect(self.setGeometry)
        for attribute in (Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                          Qt.WidgetAttribute.WA_TranslucentBackground, Qt.WidgetAttribute.WA_ShowWithoutActivating,
                          Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, Qt.WidgetAttribute.WA_DeleteOnClose):
            self.setAttribute(attribute)
        self.points = ()

    def set_points(self, points):
        self.points = tuple(points)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        _draw_markers(painter, self.screen(), self.points)
        painter.end()


class PickSurface(QWidget):
    def __init__(self, picker, screen):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        if desktop_ui():
            flags |= Qt.WindowType.BypassWindowManagerHint | Qt.WindowType.Tool
        super().__init__(None, flags)
        self.picker = picker
        self.setScreen(screen)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setGeometry(screen.geometry())
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.pos_local = self.mapFromGlobal(QCursor.pos())
        self.native = None

    def mouseMoveEvent(self, event):
        self.pos_local = event.position().toPoint()
        try:
            self.native = self.picker.mouse.position()
        except OSError as exc:
            self.picker.fail(str(exc))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(17, 30, 55, 74))
        pos = self.pos_local
        if self.rect().contains(pos):
            p.setPen(QPen(QColor(255, 255, 255, 150), 1))
            p.drawLine(0, pos.y(), self.width(), pos.y())
            p.drawLine(pos.x(), 0, pos.x(), self.height())
            p.drawEllipse(pos, 9, 9)
            width = 258 if self.picker.multi else 196
            box = QRectF(max(0, min(pos.x()+18, self.width()-width)),
                         max(0, min(pos.y()+18, self.height()-65)), width, 60)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(15, 23, 42, 239))
            p.drawRoundedRect(box, 10, 10)
            p.setPen(QColor("white"))
            font = p.font()
            font.setPixelSize(18)
            font.setBold(True)
            p.setFont(font)
            native = self.native
            p.drawText(box.adjusted(12, 5, -8, -25), Qt.AlignmentFlag.AlignVCenter,
                       f"({native.x}, {native.y})" if native else "拾取坐标")
            font.setPixelSize(11)
            font.setBold(False)
            p.setFont(font)
            tip = "点击选取    Esc 取消"
            if self.picker.multi:
                tip = "点击添加    Shift + 点击连续添加    Esc 结束"
            p.drawText(box.adjusted(12, 31, -5, -4), Qt.AlignmentFlag.AlignVCenter, tip)
        if self.picker.multi:
            _draw_markers(p, self.screen(), self.picker.points)
        p.end()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            try:
                point = self.picker.mouse.position()
            except OSError as exc:
                self.picker.fail(str(exc))
                return
            self.picker.record_pick(point)
            if not (self.picker.multi and event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self.picker.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.picker.close()


class ScreenPicker(QObject):
    picked = Signal(object)
    finished = Signal()
    failed = Signal(str)

    def __init__(self, mouse, multi, parent, points=()):
        super().__init__(parent)
        self.mouse, self.multi = mouse, multi
        self.points = [Point(p.x, p.y) for p in points] if multi else []
        self.surfaces = []

    def record_pick(self, point):
        if self.multi:
            self.points.append(point)
            for surface in self.surfaces:
                surface.update()
        self.picked.emit(point)

    def show(self):
        current = QGuiApplication.screenAt(QCursor.pos())
        active = None
        for screen in QGuiApplication.screens():
            w = PickSurface(self, screen)
            self.surfaces.append(w)
            w.native = self.mouse.position()
            w.show()
            if current == screen:
                active = w
        if active and desktop_ui():
            active.activateWindow()
            active.setFocus()
        if not self.surfaces:
            self.fail("没有可拾取坐标的屏幕")

    def fail(self, message):
        self.failed.emit(message)
        self.close()

    def close(self):
        for w in self.surfaces:
            w.close()
            w.deleteLater()
        self.surfaces.clear()
        self.finished.emit()


class MiniOverlay(QWidget):
    toggle_requested = Signal()
    restore_requested = Signal()

    def __init__(self):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        if desktop_ui():
            flags |= Qt.WindowType.Tool
        super().__init__(None, flags)
        self.setWindowTitle("TapFlow 迷你悬浮条")
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        capsule = QFrame()
        capsule.setObjectName("capsule")
        outer.addWidget(capsule)
        layout = QHBoxLayout(capsule)
        layout.setContentsMargins(12, 5, 6, 5)
        layout.setSpacing(7)
        self.status = label("●  待机", "status")
        self.count = label("0 次")
        self.action = button("", "tool", lambda: self.toggle_requested.emit())
        self.restore = button("", "tool", lambda: self.restore_requested.emit())
        self.restore.setToolTip("返回主窗口")
        self.restore.setAccessibleName("返回主窗口")
        for w in (self.action, self.restore):
            w.setFixedSize(28, 28)
        self.status.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.count.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        for w in (self.status, self.count, self.action, self.restore):
            layout.addWidget(w)
        self.offset = None
        self._icons = None
        self.setFixedHeight(40)
        self.update_state("idle", 0, "待机", False)

    def update_state(self, phase, count, title, dark):
        active = phase != "idle"
        self.count.setText(f"{count} 次")
        self.status.setText("●  " + title)
        if self._icons != (phase, dark):
            self._icons = (phase, dark)
            self.status.setProperty("phase", phase)
            refresh(self.status)
            c = palette(dark)
            self.action.setIcon(icon("stop" if active else "play", "#EF4444" if active else c["accent"]))
            self.action.setToolTip("停止连点" if active else "开始连点")
            self.action.setAccessibleName(self.action.toolTip())
            self.restore.setIcon(icon("restore", c["muted"]))
        if self.isVisible():
            self.adjustSize()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self.offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.offset)

    def mouseReleaseEvent(self, event):
        self.offset = None

    def closeEvent(self, event):
        self.restore_requested.emit()
        event.accept()
