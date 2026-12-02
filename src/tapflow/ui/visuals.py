from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

LIGHT = dict(bg="#F4F6FA", card="#FFFFFF", line="#E4E8F0", text="#18243A", muted="#53647B",
             sub="#EFF3F8", accent="#2563EB", tint="#EAF1FF", soft="#D7E5FF", green="#087B59",
             mint="#E3F7EF", amber="#885610", warm="#FFF3D9", dot="#10B981")
DARK = dict(bg="#0F172A", card="#1E293B", line="#344258", text="#EDF3FC", muted="#B0BDD0",
            sub="#28364A", accent="#8EB4FF", tint="#263D61", soft="#415D85", green="#70E3B0",
            mint="#1C413C", amber="#F9CA76", warm="#433824", dot="#10B981")


def palette(dark):
    return DARK if dark else LIGHT


def icon(name, color=None, size=20):
    image = QPixmap(size * 2, size * 2)
    image.fill(Qt.GlobalColor.transparent)
    image.setDevicePixelRatio(2)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24, size / 24)
    pen = QPen(QColor(color or "#53647B"), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    def path(*points):
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))

    if name == "brand":
        grad = QLinearGradient(0, 0, 24, 24)
        grad.setColorAt(0, QColor(color or "#5287FF"))
        grad.setColorAt(1, QColor("#1E52DC"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawRoundedRect(QRectF(0, 0, 24, 24), 6.4, 6.4)
        pen.setColor(QColor("white"))
        pen.setWidthF(2.2)
        p.setPen(pen)
        path((4.4, 13.7), (7.7, 13.7), (10.7, 6.3), (13.2, 17.6), (16.2, 10.5), (19.6, 10.5))
    elif name == "pulse":
        path((2, 13), (7, 13), (10, 5), (14, 19), (17, 10), (22, 10))
    elif name == "target":
        p.drawEllipse(QRectF(5, 5, 14, 14))
        p.drawEllipse(QRectF(10, 10, 4, 4))
        for a, b in [((12, 2), (12, 6)), ((12, 18), (12, 22)), ((2, 12), (6, 12)), ((18, 12), (22, 12))]:
            path(a, b)
    elif name == "control":
        for y, x in [(7, 9), (16, 15)]:
            path((3, y), (x-3, y))
            path((x+3, y), (21, y))
            p.drawEllipse(QRectF(x-2.5, y-2.5, 5, 5))
    elif name == "pin":
        path((8, 4), (17, 4), (15, 7), (15, 11), (18, 14), (6, 14), (9, 11), (9, 7), (8, 4))
        path((12, 15), (12, 21))
    elif name in ("mini", "restore"):
        p.drawRoundedRect(QRectF(3, 4.5, 18, 15), 2.5, 2.5)
        p.setBrush(pen.color())
        p.drawRoundedRect(QRectF(11, 11, 7, 5.5), 1, 1)
    elif name == "moon":
        moon = QPainterPath()
        moon.moveTo(16.5, 3.8)
        moon.cubicTo(6, 1.5, 0.7, 15.8, 10, 20)
        moon.cubicTo(14.9, 22.3, 19.7, 19.7, 21, 15.5)
        moon.cubicTo(14, 17, 9.5, 9, 16.5, 3.8)
        p.drawPath(moon)
    elif name == "sun":
        p.drawEllipse(QRectF(7, 7, 10, 10))
        for _ in range(8):
            p.translate(12, 12)
            p.rotate(45)
            p.translate(-12, -12)
            path((12, 2), (12, 4))
    elif name == "presets":
        path((3, 8), (12, 3.5), (21, 8), (12, 12.5), (3, 8))
        path((3, 12), (12, 16.5), (21, 12))
        path((3, 16), (12, 20.5), (21, 16))
    elif name in ("play", "stop"):
        p.setBrush(pen.color())
        if name == "play":
            p.drawPolygon(QPolygonF([QPointF(7, 4.8), QPointF(18.8, 12), QPointF(7, 19.2)]))
        else:
            p.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
    elif name == "keyboard":
        p.drawRoundedRect(QRectF(2, 5, 20, 14), 3, 3)
        for x in (6, 10, 14, 18):
            p.drawPoint(QPointF(x, 9))
        path((7, 14), (17, 14))
    p.end()
    return QIcon(image)


def stylesheet(dark):
    c = palette(dark)
    return """
    QWidget { color: %(text)s; font-size: 13px; }
    QWidget#root, QScrollArea#scroll, QWidget#page, QWidget#footer { background: %(bg)s; }
    QScrollArea#scroll { border: none; }
    QFrame#card, QFrame#capsule { background: %(card)s; border: 1px solid %(line)s; border-radius: 14px; }
    QLabel { background: transparent; }
    QLabel#brandTitle { font-size: 22px; font-weight: 750; }
    QLabel#cardTitle { font-size: 16px; font-weight: 700; }
    QLabel#muted, QLabel#hint { color: %(muted)s; }
    QLabel#hint { font-size: 11px; }
    QLabel#tile { background: %(tint)s; border-radius: 7px; }
    QLabel#cps, QLabel#status { border-radius: 9px; padding: 3px 8px; font-weight: 600; font-size: 11px; }
    QLabel#cps { background: %(tint)s; color: %(accent)s; }
    QLabel#status { background: %(sub)s; color: %(muted)s; }
    QLabel#status[phase="running"] { background: %(mint)s; color: %(green)s; }
    QLabel#status[phase="countdown"], QLabel#notice, QFrame#permission { background: %(warm)s; color: %(amber)s; border-radius: 8px; }
    QLabel#notice { padding: 6px 10px; }
    QPushButton, QToolButton { background: %(card)s; border: 1px solid %(line)s; border-radius: 7px; padding: 3px 8px; }
    QPushButton:hover, QToolButton:hover { color: %(accent)s; background: %(tint)s; }
    QPushButton:focus, QToolButton:focus, QLineEdit:focus, QAbstractSpinBox:focus { border: 1px solid %(accent)s; }
    QPushButton:disabled, QToolButton:disabled { color: %(muted)s; }
    QPushButton#tool { background: transparent; border: 1px solid transparent; padding: 0; }
    QPushButton#tool:hover, QPushButton#tool:checked { background: %(tint)s; border-color: %(soft)s; }
    QFrame#segments { background: %(sub)s; border-radius: 8px; }
    QPushButton#segment { background: transparent; color: %(muted)s; border: 1px solid transparent; padding: 2px 5px; border-radius: 6px; }
    QPushButton#segment:checked { background: %(card)s; color: %(accent)s; border-color: %(line)s; font-weight: 600; }
    QPushButton#segment:focus { border-color: %(soft)s; }
    QPushButton#quick { font-size: 11px; padding: 3px 1px; color: %(muted)s; }
    QPushButton#quick:checked, QPushButton#record:checked { background: %(tint)s; color: %(accent)s; border-color: %(soft)s; }
    QPushButton#disclosure { color: %(muted)s; background: transparent; border: none; padding: 0; text-align: left; font-size: 12px; }
    QLineEdit, QAbstractSpinBox, QComboBox, QListWidget { background: %(card)s; border: 1px solid %(line)s; border-radius: 7px; padding: 3px 6px; selection-background-color: #2563EB; }
    QDoubleSpinBox#tempo { font-size: 22px; font-weight: 650; padding: 2px 10px; }
    QPushButton#primary { background: #2563EB; border: none; border-radius: 10px; color: white; font-weight: 650; font-size: 15px; }
    QPushButton#primary:hover { background: #1D53CD; }
    QPushButton#primary[active="true"] { background: #EF4444; }
    QPushButton#primary[active="true"]:hover { background: #D03939; }
    QMenu, QDialog { background-color: %(card)s; }
    QMenu { border: 1px solid %(line)s; padding: 5px; }
    QMenu::item { padding: 6px 14px; border-radius: 4px; }
    QMenu::item:selected, QListWidget::item:selected { background: %(tint)s; color: %(accent)s; }
    QScrollBar:vertical { width: 5px; background: transparent; }
    QScrollBar::handle:vertical { background: %(line)s; border-radius: 2px; min-height: 25px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    """ % c


def style_app(app, dark):
    import sys
    from PySide6.QtGui import QPalette
    c = palette(dark)
    pal = QPalette()
    for role, value in [(QPalette.Window, c["bg"]), (QPalette.Base, c["card"]),
                        (QPalette.Button, c["card"]), (QPalette.Highlight, "#2563EB"),
                        (QPalette.WindowText, c["text"]), (QPalette.Text, c["text"]),
                        (QPalette.ButtonText, c["text"]), (QPalette.HighlightedText, "#FFFFFF")]:
        pal.setColor(role, QColor(value))
    app.setPalette(pal)
    font = QFont()
    font.setFamilies(["PingFang SC", "Helvetica Neue"] if sys.platform == "darwin" else ["Microsoft YaHei UI", "Segoe UI"])
    app.setFont(font)
    app.setStyleSheet(stylesheet(dark))
