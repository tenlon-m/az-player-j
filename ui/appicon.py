from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)


def make_app_icon(size=64):
    """程序统一图标：霓虹渐变圆角方块 + 音符（与托盘图标一致）。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(0, 229, 255))
    grad.setColorAt(1.0, QColor(168, 85, 247))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(size * 0.06, size * 0.06, size * 0.88, size * 0.88,
                      size * 0.22, size * 0.22)
    p.setPen(QPen(QColor(30, 30, 46)))
    font = QFont("Segoe UI Emoji", int(size * 0.47))
    font.setBold(True)
    p.setFont(font)
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "♪")
    p.end()
    return QIcon(pm)
