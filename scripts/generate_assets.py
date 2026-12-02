from __future__ import annotations

import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
ICONS_DIR = ROOT / "assets" / "icons"
MSIX_ASSETS = ROOT / "packaging" / "msix" / "Assets"


def render_app_icon(size: int, margin_ratio: float = 0.08) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    pad = size * margin_ratio
    box = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
    radius = box.width() * 0.24

    gradient = QLinearGradient(box.topLeft(), box.bottomRight())
    gradient.setColorAt(0.0, QColor("#3B82F6"))
    gradient.setColorAt(1.0, QColor("#1D4ED8"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(box, radius, radius)

    # Subtle top inner highlight
    highlight = QLinearGradient(box.topLeft(), QPointF(box.left(), box.center().y()))
    highlight.setColorAt(0.0, QColor(255, 255, 255, 48))
    highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setBrush(highlight)
    painter.drawRoundedRect(box, radius, radius)

    # Pulse waveform matching TapFlow's in-app vector mark
    path = QPainterPath()
    pts = [
        (0.18, 0.54),
        (0.35, 0.54),
        (0.45, 0.27),
        (0.56, 0.74),
        (0.66, 0.44),
        (0.74, 0.54),
        (0.84, 0.54),
    ]
    for idx, (rx, ry) in enumerate(pts):
        pt = QPointF(box.left() + box.width() * rx, box.top() + box.height() * ry)
        if idx == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)

    pen = QPen(QColor("#FFFFFF"))
    pen.setWidthF(max(2.0, box.width() * 0.095))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)

    painter.end()
    return image


def render_wide_tile(width: int = 310, height: int = 150) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    bg = QLinearGradient(0, 0, width, height)
    bg.setColorAt(0.0, QColor("#1E3A8A"))
    bg.setColorAt(1.0, QColor("#2563EB"))
    painter.fillRect(QRectF(0, 0, width, height), bg)

    icon_img = render_app_icon(88, margin_ratio=0.05)
    painter.drawImage(QPointF(26, (height - 88) / 2), icon_img)

    painter.setPen(QColor("#FFFFFF"))
    title_font = QFont("PingFang SC" if sys.platform == "darwin" else "Segoe UI", 22)
    title_font.setBold(True)
    painter.setFont(title_font)
    painter.drawText(QRectF(126, 36, 170, 42), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "TapFlow")

    sub_font = QFont("PingFang SC" if sys.platform == "darwin" else "Segoe UI", 12)
    painter.setFont(sub_font)
    painter.setPen(QColor(255, 255, 255, 215))
    painter.drawText(QRectF(126, 78, 170, 32), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "轻点鼠标连点器")

    painter.end()
    return image


def image_to_png_bytes(image: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def write_ico(path: Path, sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)) -> None:
    frames = [(size, image_to_png_bytes(render_app_icon(size, margin_ratio=0.05))) for size in sizes]
    header = struct.pack("<HHH", 0, 1, len(frames))
    entries = bytearray()
    payload = bytearray()
    offset = 6 + 16 * len(frames)
    for size, png in frames:
        dim = 0 if size >= 256 else size
        entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset))
        payload.extend(png)
        offset += len(png)
    path.write_bytes(header + bytes(entries) + bytes(payload))


def write_icns(path: Path) -> None:
    if shutil.which("iconutil") is None:
        raise RuntimeError("iconutil not found; macOS is required to build .icns")
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "tapflow.iconset"
        iconset.mkdir()
        specs = [
            ("icon_16x16.png", 16),
            ("icon_16x16@2x.png", 32),
            ("icon_32x32.png", 32),
            ("icon_32x32@2x.png", 64),
            ("icon_128x128.png", 128),
            ("icon_128x128@2x.png", 256),
            ("icon_256x256.png", 256),
            ("icon_256x256@2x.png", 512),
            ("icon_512x512.png", 512),
            ("icon_512x512@2x.png", 1024),
        ]
        for filename, size in specs:
            render_app_icon(size, margin_ratio=0.09).save(str(iconset / filename), "PNG")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(path)], check=True)


def main() -> int:
    app = QApplication.instance() or QApplication([])
    _ = app
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    MSIX_ASSETS.mkdir(parents=True, exist_ok=True)

    render_app_icon(1024, margin_ratio=0.08).save(str(ICONS_DIR / "tapflow.png"), "PNG")
    write_ico(ICONS_DIR / "tapflow.ico")
    if sys.platform == "darwin" and shutil.which("iconutil"):
        write_icns(ICONS_DIR / "tapflow.icns")

    render_app_icon(50, margin_ratio=0.08).save(str(MSIX_ASSETS / "StoreLogo.png"), "PNG")
    render_app_icon(44, margin_ratio=0.06).save(str(MSIX_ASSETS / "Square44x44Logo.png"), "PNG")
    render_app_icon(150, margin_ratio=0.12).save(str(MSIX_ASSETS / "Square150x150Logo.png"), "PNG")
    render_wide_tile(310, 150).save(str(MSIX_ASSETS / "Wide310x150Logo.png"), "PNG")

    print("Generated assets in:", ICONS_DIR, "and", MSIX_ASSETS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
