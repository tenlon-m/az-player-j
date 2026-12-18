from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QMenu,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.config import Config
from core.lyric import Lyric


class KaraokeLabel(QWidget):
    """当前行：支持卡拉 OK 逐字填充高亮（按该行时间线性推进）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._progress = 0.0
        self._font = QFont("Microsoft YaHei", 20)
        self._font.setBold(True)
        self._base = QColor("#FFFFFF")
        self._hl = QColor("#FFD700")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    # 保持和 QLabel 一致的调用方式
    def setText(self, text):
        text = text or ""
        if text != self._text:
            self._text = text
            self.updateGeometry()
            self.update()

    def text(self):
        return self._text

    def setAlignment(self, *_args):
        """自绘控件始终居中，保留接口以兼容 QLabel 调用方式。"""

    def set_progress(self, p):
        p = max(0.0, min(1.0, float(p)))
        if abs(p - self._progress) > 0.004:
            self._progress = p
            self.update()

    def set_style(self, font, base_color, highlight_color):
        self._font = font
        self._base = QColor(base_color)
        self._hl = QColor(highlight_color)
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        fm = QFontMetrics(self._font)
        return QSize(max(1, fm.horizontalAdvance(self._text)), fm.height() + 4)

    def paintEvent(self, event):
        if not self._text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(self._font)
        fm = QFontMetrics(self._font)
        width = fm.horizontalAdvance(self._text)
        rect = self.rect()
        x = rect.center().x() - width / 2.0
        baseline = (rect.height() - fm.height()) / 2.0 + fm.ascent()
        # 底层：整句用普通色
        painter.setPen(self._base)
        painter.drawText(int(x), int(baseline), self._text)
        # 上层：按进度裁剪出已唱部分
        if self._progress > 0:
            painter.save()
            painter.setClipRect(QRectF(x, 0, width * self._progress, rect.height()))
            painter.setPen(self._hl)
            painter.drawText(int(x), int(baseline), self._text)
            painter.restore()
        painter.end()


class LyricWindow(QWidget):
    search_lyric_requested = Signal()
    batch_lyric_requested = Signal()
    auto_lyric_toggled = Signal(bool)

    def __init__(self, player):
        super().__init__()
        self._player = player
        self._lyric = Lyric()
        self._lines = []
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if Config.get("lyric_stay_on_top"):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(600)
        self.setFixedHeight(80)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)

        self._prev_label = QLabel("")
        self._prev_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._curr_label = KaraokeLabel()
        self._curr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._next_label = QLabel("")
        self._next_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self._prev_label)
        layout.addWidget(self._curr_label)
        layout.addWidget(self._next_label)

        self._apply_style()
        # 仅由播放进度信号驱动刷新，避免定时器双驱动重复计算
        self._player.position_changed.connect(self._on_pos_changed)
        # 逐字高亮需要更细的刷新节奏（80ms），不开逐字时这个 tick 几乎无开销
        self._kara_timer = QTimer(self)
        self._kara_timer.setInterval(80)
        self._kara_timer.timeout.connect(self._tick)
        self._kara_timer.start()

        lx, ly = Config.get("lyric_window_x"), Config.get("lyric_window_y")
        if lx >= 0 and ly >= 0:
            self.move(lx, ly)

        self._drag_pos = None
        self._install_drag_filter()

    def _apply_style(self):
        opacity = Config.get("lyric_opacity")
        bg = Config.get("lyric_bg_color")
        color = Config.get("lyric_color")
        hl = Config.get("lyric_highlight_color")
        size = Config.get("lyric_font_size")
        family = Config.get("lyric_font_family")
        lines = Config.get("lyric_lines", 3)
        self.setWindowOpacity(float(opacity))
        font = QFont(family, size)
        self._prev_label.setFont(font)
        cur_font = QFont(family, size + 2)
        cur_font.setBold(True)
        self.setStyleSheet(f"background-color: {bg}; border-radius: 8px;")
        self._prev_label.setStyleSheet(f"color: {color};")
        self._curr_label.set_style(cur_font, QColor(color), QColor(hl))
        self._next_label.setStyleSheet(f"color: {color};")
        self._prev_label.setVisible(lines >= 3)
        self._next_label.setVisible(lines >= 2)
        fm = QFontMetrics(cur_font)
        line_h = fm.height() + 4
        self.setFixedHeight(line_h * lines + 10)
        self._update()

    def _on_pos_changed(self, _pos):
        self._update()

    def _tick(self):
        """逐字高亮定时器：只在开了逐字且窗口可见时刷新。"""
        if Config.get("lyric_karaoke", True) and self.isVisible():
            self._update()

    def set_lyric_text(self, text):
        self._lyric.parse(text)
        self._update()

    def clear_lyric(self):
        self._lyric = Lyric()
        self._prev_label.setText("")
        self._curr_label.setText("")
        self._next_label.setText("")

    def _update(self):
        if self._lyric.is_empty():
            return
        ms = self._player.position()
        idx = self._lyric.at_time(ms)
        if idx < 0:
            return
        lines = self._lyric.lines
        self._curr_label.setText(lines[idx][1])
        self._prev_label.setText(lines[idx - 1][1] if idx > 0 else "")
        self._next_label.setText(
            lines[idx + 1][1] if idx + 1 < len(lines) else ""
        )
        # 卡拉 OK：用本行到下一行的时间段做线性推进，逐字填充高亮
        if Config.get("lyric_karaoke", True):
            start = lines[idx][0]
            end = lines[idx + 1][0] if idx + 1 < len(lines) else start + 5000
            span = max(1, end - start)
            self._curr_label.set_progress((ms - start) / span)
        else:
            self._curr_label.set_progress(1.0)

    def contextMenuEvent(self, event):
        self._build_context_menu().exec(event.globalPos())

    def _build_context_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #1e1e2e; color: #cdd6f4; border: 1px solid #45475a; }"
            "QMenu::item:selected { background: #45475a; }"
        )

        act_hide = menu.addAction("隐藏歌词窗口")
        act_hide.triggered.connect(self.hide)

        menu.addSeparator()

        m_lyric = menu.addMenu("🎤 歌词")
        act_search = m_lyric.addAction("搜索 / 更换歌词…")
        act_search.triggered.connect(self.search_lyric_requested.emit)
        act_batch = m_lyric.addAction("批量补齐整个曲库的歌词…")
        act_batch.triggered.connect(self.batch_lyric_requested.emit)
        act_auto = m_lyric.addAction("自动下载缺失歌词")
        act_auto.setCheckable(True)
        act_auto.setChecked(bool(Config.get("auto_lyric", True)))
        act_auto.toggled.connect(self.auto_lyric_toggled.emit)
        act_kara = m_lyric.addAction("逐字高亮（卡拉 OK）")
        act_kara.setCheckable(True)
        act_kara.setChecked(bool(Config.get("lyric_karaoke", True)))
        act_kara.toggled.connect(self._toggle_karaoke)

        menu.addSeparator()

        m_lines = menu.addMenu("显示行数")
        current_lines = Config.get("lyric_lines", 3)
        for name, ln in (("1行", 1), ("2行", 2), ("3行", 3)):
            act = m_lines.addAction(name)
            act.setCheckable(True)
            act.setChecked(current_lines == ln)
            act.triggered.connect(lambda _, l=ln: self._set_lines(l))

        m_opacity = menu.addMenu("透明度")
        current_opacity = Config.get("lyric_opacity")
        for val in (30, 50, 70, 85, 100):
            act = m_opacity.addAction(f"{val}%")
            act.setCheckable(True)
            act.setChecked(abs(current_opacity - val / 100.0) < 0.01)
            act.triggered.connect(lambda _, v=val: self._set_opacity(v))

        m_font = menu.addMenu("字体大小")
        current_size = Config.get("lyric_font_size")
        for sz in (9, 10, 12, 14, 16, 18, 20, 24, 28):
            act = m_font.addAction(f"{sz}px")
            act.setCheckable(True)
            act.setChecked(current_size == sz)
            act.triggered.connect(lambda _, s=sz: self._set_font_size(s))

        m_color = menu.addMenu("高亮颜色")
        current_hl = Config.get("lyric_highlight_color")
        for name, color in (("白色", "#FFFFFF"), ("金色", "#FFD700"),
                             ("青色", "#00FFFF"), ("绿色", "#00FF00"),
                             ("粉色", "#FF69B4")):
            act = m_color.addAction(name)
            act.setCheckable(True)
            act.setChecked(current_hl == color)
            act.triggered.connect(lambda _, c=color: self._set_color(c))

        m_normal = menu.addMenu("普通颜色")
        current_color = Config.get("lyric_color")
        for name, color in (("白色", "#FFFFFF"), ("灰色", "#a6adc8"),
                             ("青色", "#00FFFF"), ("绿色", "#00FF00"),
                             ("粉色", "#FF69B4")):
            act = m_normal.addAction(name)
            act.setCheckable(True)
            act.setChecked(current_color == color)
            act.triggered.connect(lambda _, c=color: self._set_normal_color(c))

        m_bg = menu.addMenu("背景颜色")
        current_bg = Config.get("lyric_bg_color")
        for name, color in (("黑色", "#000000"), ("深蓝", "#1e1e2e"),
                             ("深灰", "#333333"), ("白色", "#FFFFFF")):
            act = m_bg.addAction(name)
            act.setCheckable(True)
            act.setChecked(current_bg == color)
            act.triggered.connect(lambda _, c=color: self._set_bg_color(c))

        menu.addSeparator()
        act_top = menu.addAction("始终置顶")
        act_top.setCheckable(True)
        act_top.setChecked(bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))
        act_top.toggled.connect(self._toggle_top)

        return menu

    def _set_lines(self, lines):
        Config.set("lyric_lines", lines)
        self._apply_style()

    def _toggle_karaoke(self, on):
        Config.set("lyric_karaoke", bool(on))
        self._update()

    def _set_opacity(self, val):
        Config.set("lyric_opacity", val / 100.0)
        self.setWindowOpacity(val / 100.0)

    def _set_font_size(self, sz):
        Config.set("lyric_font_size", sz)
        self._apply_style()

    def _set_color(self, color):
        Config.set("lyric_highlight_color", color)
        self._apply_style()

    def _set_normal_color(self, color):
        Config.set("lyric_color", color)
        self._apply_style()

    def _set_bg_color(self, color):
        Config.set("lyric_bg_color", color)
        self._apply_style()

    def _toggle_top(self, on):
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()
        Config.set("lyric_stay_on_top", on)

    def _install_drag_filter(self):
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def eventFilter(self, obj, event):
        et = event.type()
        if et == event.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.pos()
            return True
        elif et == event.Type.MouseMove and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            return True
        elif et == event.Type.MouseButtonRelease and self._drag_pos is not None:
            Config.set("lyric_window_x", self.x())
            Config.set("lyric_window_y", self.y())
            self._drag_pos = None
            return True
        return False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event):
        if self._drag_pos is not None:
            Config.set("lyric_window_x", self.x())
            Config.set("lyric_window_y", self.y())
            self._drag_pos = None