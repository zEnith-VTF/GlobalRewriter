"""Unified DeepL-inspired matte-charcoal squircle + hexagon emblem for floating badge, tray, and .exe."""

from __future__ import annotations

import struct
from pathlib import Path

from PyQt5.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def paint_brand_badge(
    p: QPainter,
    badge: QRectF,
    *,
    state: str = "idle",
    hovered: bool = False,
    pressed: bool = False,
    with_shadow: bool = False,
) -> None:
    """Paint the unified charcoal squircle + white hexagon emblem into `badge`."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)

    s = min(badge.width(), badge.height())
    radius = s * 0.25

    if with_shadow:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 36))
        p.drawRoundedRect(
            badge.adjusted(-s * 0.03, s * 0.006, s * 0.03, s * 0.055),
            radius + 1.0,
            radius + 1.0,
        )
        p.setBrush(QColor(0, 0, 0, 68))
        p.drawRoundedRect(
            badge.adjusted(-s * 0.006, s * 0.015, s * 0.006, s * 0.032),
            radius + 0.3,
            radius + 0.3,
        )

    if state == "paused":
        bg = QColor("#24262A")
        border = QColor("#3A3C42")
        emblem_fill = QColor("#848891")
    elif pressed:
        bg = QColor("#232427")
        border = QColor("#4A4D53")
        emblem_fill = QColor("#E2E4E8")
    elif hovered:
        bg = QColor("#36383C")
        border = QColor("#53565D")
        emblem_fill = QColor("#FFFFFF")
    else:
        bg = QColor("#2D2F33")
        border = QColor("#43454B")
        emblem_fill = QColor("#F2F3F5")

    border_w = max(1.0, s * 0.03)
    p.setBrush(bg)
    p.setPen(QPen(border, border_w))
    p.drawRoundedRect(badge, radius, radius)

    # White pointed-hexagon speech/translate shield
    cx = badge.center().x()
    cy = badge.center().y() - s * 0.015
    r = s * 0.252

    shield = QPainterPath()
    shield.moveTo(cx, cy - r)
    shield.lineTo(cx + r * 0.86, cy - r * 0.48)
    shield.lineTo(cx + r * 0.86, cy + r * 0.48)
    shield.lineTo(cx + r * 0.12, cy + r * 0.90)
    shield.lineTo(cx - r * 0.28, cy + r * 1.18)
    shield.lineTo(cx - r * 0.24, cy + r * 0.78)
    shield.lineTo(cx - r * 0.86, cy + r * 0.48)
    shield.lineTo(cx - r * 0.86, cy - r * 0.48)
    shield.closeSubpath()

    p.setPen(Qt.NoPen)
    p.setBrush(emblem_fill)
    p.drawPath(shield)

    # Dark geometric transform chevron + 3 nodes inside shield
    stroke_w = max(1.1, s * 0.043)
    inner_pen = QPen(bg, stroke_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(inner_pen)
    p.setBrush(Qt.NoBrush)

    p1 = QPointF(cx - r * 0.36, cy - r * 0.31)
    p2 = QPointF(cx + r * 0.31, cy)
    p3 = QPointF(cx - r * 0.29, cy + r * 0.33)
    p.drawLine(p1, p2)
    p.drawLine(p2, p3)

    node_r = max(0.95, s * 0.040)
    p.setPen(Qt.NoPen)
    p.setBrush(bg)
    for pt in (p1, p2, p3):
        p.drawEllipse(pt, node_r, node_r)

    # Subtle status badge dot at bottom-right for busy / paused tray states
    if state == "busy":
        dot_r = max(2.2, s * 0.15)
        dot_c = QPointF(badge.right() - dot_r * 0.95, badge.bottom() - dot_r * 0.95)
        p.setBrush(bg)
        p.setPen(Qt.NoPen)
        p.drawEllipse(dot_c, dot_r + max(1.0, s * 0.045), dot_r + max(1.0, s * 0.045))
        p.setBrush(QColor("#F59E0B"))
        p.drawEllipse(dot_c, dot_r, dot_r)
    elif state == "paused":
        dot_r = max(2.2, s * 0.15)
        dot_c = QPointF(badge.right() - dot_r * 0.95, badge.bottom() - dot_r * 0.95)
        p.setBrush(bg)
        p.setPen(Qt.NoPen)
        p.drawEllipse(dot_c, dot_r + max(1.0, s * 0.045), dot_r + max(1.0, s * 0.045))
        p.setBrush(QColor("#9CA3AF"))
        p.drawEllipse(dot_c, dot_r, dot_r)

    p.restore()


def render_brand_pixmap(size: int, state: str = "idle") -> QPixmap:
    """Render crisp transparent pixmap of the unified icon at any pixel resolution."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    margin = max(1.0, size * 0.04)
    rect = QRectF(margin, margin, size - 2.0 * margin, size - 2.0 * margin)
    paint_brand_badge(p, rect, state=state, with_shadow=False)
    p.end()
    return pm


def build_tray_icon(state: str = "idle") -> QIcon:
    """Create a multi-resolution QIcon for crisp rendering across all Windows DPI scales."""
    icon = QIcon()
    for sz in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_brand_pixmap(sz, state))
    return icon


def export_app_ico(ico_path: Path, sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)) -> Path:
    """Export a valid multi-resolution PNG-encoded Windows .ico file from the vector brand icon."""
    png_blobs: list[tuple[int, bytes]] = []
    for sz in sizes:
        pm = render_brand_pixmap(sz, state="idle")
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        pm.save(buf, "PNG")
        png_blobs.append((sz, bytes(buf.data())))
        buf.close()

    # ICONDIR header: reserved=0, type=1 (ICO), count=N
    count = len(png_blobs)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries: list[bytes] = []
    for sz, blob in png_blobs:
        dim = 0 if sz >= 256 else sz
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        offset += len(blob)

    ico_path.parent.mkdir(parents=True, exist_ok=True)
    ico_path.write_bytes(header + b"".join(entries) + b"".join(b for _, b in png_blobs))
    return ico_path
