import math
import os
import time
import webbrowser

from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, QThread, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from core.config import Config
from core.player import Player
from core import updater
from core.updater import __version__
from core import logger
from core import lyric_fetch as lf
from core.search import get_lyric
from core.downloader import download_song
from ui.appicon import make_app_icon
from ui.lyric_window import LyricWindow
from ui.library_window import LibraryWindow
from ui.lyric_dialog import LyricDialog
from ui.lyric_batch import BatchLyricDialog
from ui.search_dialog import SearchDialog


class _UpdateThread(QThread):
    """后台查 GitHub 最新版本，结果回主线程。"""

    result = Signal(bool, str, str, str)  # 有新版本, tag, 页面, 文案

    def run(self):
        try:
            tag, url, _notes = updater.latest()
            newer = updater.is_newer(tag)
            msg = (
                f"发现新版本 {tag}（当前 v{__version__}）"
                if newer
                else f"已是最新版本（v{__version__}）"
            )
        except Exception as e:
            tag, url, newer = "", updater.PAGE, False
            msg = f"检查更新失败：{e}"
        self.result.emit(newer, tag, url, msg)


class _DLThread(QThread):
    """下载线程（模块级定义，避免每次下载重复创建类）。"""

    done = Signal(str, str)

    def __init__(self, item):
        super().__init__()
        self._item = item

    def run(self):
        path, reason = download_song(self._item)
        self.done.emit(path, reason)


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("main")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(200, 44)
        self._drag_pos = None
        self._press_pos = None
        self._dragging = False

        self.player = Player()
        self.player.set_volume(Config.get("volume"))
        self.player.set_play_mode(Config.get("play_mode", "sequence"))
        self.player.position_changed.connect(self._on_pos)
        self.player.duration_changed.connect(self._on_dur)
        self.player.state_changed.connect(self._on_state)
        self.player.track_changed.connect(self._on_track_changed)
        self.player.ended.connect(self._on_ended)
        self.player.error_occurred.connect(self._on_play_error)

        self._pending_title = ""
        self._lyric_tried = set()
        self._lyric_workers = []
        self._update_thread = None
        self._update_url = updater.PAGE

        self._lyric_window = LyricWindow(self.player)
        self._lyric_window.search_lyric_requested.connect(self._show_lyric_search)
        self._lyric_window.batch_lyric_requested.connect(self._show_batch_lyric)
        self._lyric_window.auto_lyric_toggled.connect(
            lambda on: Config.set("auto_lyric", bool(on))
        )
        self._library_window = LibraryWindow()
        self._library_window.play_requested.connect(self._on_library_play)
        self._library_window.batch_lyric_requested.connect(self._show_batch_lyric)
        self._video_window = None
        self.setAcceptDrops(True)

        self._build_ui()
        self._build_tray()
        self._apply_style()

        if Config.get("stay_on_top"):
            self.set_on_top(True)

        self._edge_hidden = False
        self._hidden_pos = None
        self._restore_position()
        self._install_drag_filter()

        # 霓虹边框呼吸动画
        self._glow_phase = 0.0
        self._glow_timer = QTimer(self)
        self._glow_timer.timeout.connect(self._pulse_glow)
        self._glow_timer.start(60)

        # 边框光点：static=静止在右上角，orbit=沿边框环绕（仅播放时）
        self._orbit_progress = 0.0
        self._sparkle_at = 0.0
        self._path_key = None
        self._border_path_cache = None
        self._home_pct = 0.0

        if Config.get("lyric_visible"):
            self._lyric_window.show()

        self._scroll_text = "准备就绪"
        self._scroll_offset = 0
        self._scroll_timer = QTimer(self)
        self._scroll_timer.timeout.connect(self._scroll_title)
        self._scroll_timer.start(250)

        # 恢复上次播放：续播位置 + 曲库播放列表（上一首/下一首立刻可用）
        last_file = self.player.restore_state()
        if last_file:
            lib_songs = Config.get("library_songs", [])
            lib = [s["path"] for s in lib_songs]
            name = next(
                (s.get("title") for s in lib_songs if s["path"] == last_file), ""
            ) or os.path.splitext(os.path.basename(last_file))[0]
            self._scroll_text = name
            if not self._load_lyric(last_file):
                self._auto_fetch_lyric(last_file, name)
            if last_file in lib:
                self.player.set_playlist(lib, lib.index(last_file), autoplay=False)
        self._library_window.set_current(last_file or "")

        # 边播边记位置：异常退出/断电也能从上次处续播
        self._pos_timer = QTimer(self)
        self._pos_timer.timeout.connect(self._persist_playback)
        self._pos_timer.start(10000)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 2, 5, 2)
        layout.setSpacing(2)

        row1 = QHBoxLayout()
        row1.setSpacing(4)
        self._title_label = QLabel("🎵 准备就绪")
        self._title_label.setStyleSheet("font-size: 10px;")
        self._title_label.setFixedHeight(13)
        self._title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row1.addWidget(self._title_label, 1)

        self._time_label = QLabel("0:00")
        self._time_label.setStyleSheet("font-size: 10px; color: #a6adc8;")
        self._time_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._time_label.setToolTip("点击切换正/倒计时")
        self._time_label.setFixedHeight(13)
        self._time_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._time_label.setFixedWidth(46)  # 可容纳 -102:34
        row1.addWidget(self._time_label)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(2)
        for icon, tip, slot in (
            ("⏮", "上一首", self.player.prev),
            ("▶", "播放 / 暂停", self._toggle_play),
            ("⏭", "下一首", self.player.next),
            ("☰", "打开曲库", self._show_library),
            ("⬇", "搜索下载歌曲", self._show_search),
        ):
            btn = QPushButton(icon)
            btn.setFixedSize(36, 24)
            # 统一用符号字体，避免 ⏮ ⏭ 被当成彩色 emoji、▶ 却缩成小三角
            btn.setStyleSheet(
                'font-family: "Segoe UI Symbol", "Segoe UI", sans-serif; font-size: 14px; padding: 0;'
            )
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            if icon == "▶":
                self._btn_play = btn
            row2.addWidget(btn)
        layout.addLayout(row2)

    def _build_tray(self):
        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(make_app_icon(64))
        self._tray.setToolTip("Az-Player-J")

        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #1e1e2e; color: #cdd6f4; border: 1px solid #45475a; padding: 4px; }"
            "QMenu::item { padding: 6px 22px 6px 14px; border-radius: 4px; }"
            "QMenu::item:selected { background: #45475a; }"
            "QMenu::separator { height: 1px; background: #45475a; margin: 4px 8px; }"
        )
        self._tray_menu = menu

        self._act_toggle = menu.addAction("隐藏主窗口", self._toggle_main_window)
        menu.addSeparator()

        menu.addAction("⏮ 上一首", self.player.prev)
        self._act_play = menu.addAction("▶ 播放 / 暂停", self._toggle_play)
        menu.addAction("⏭ 下一首", self.player.next)

        m_mode = menu.addMenu("🔁 播放模式")
        self._tray_mode_actions = {}
        for name, mode in (
            ("单一循环", "single"),
            ("列表循环", "loop"),
            ("顺序播放", "sequence"),
            ("随机播放", "random"),
        ):
            act = m_mode.addAction(name)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, m=mode: self._set_play_mode(m))
            self._tray_mode_actions[mode] = act

        menu.addSeparator()
        m_dot = menu.addMenu("✨ 边框光点")
        self._tray_dot_actions = {}
        for name, mode in (("静态", "static"), ("环绕（播放时转圈）", "orbit")):
            act = m_dot.addAction(name)
            act.setCheckable(True)
            act.triggered.connect(lambda checked=False, m=mode: self._set_dot_mode(m))
            self._tray_dot_actions[mode] = act

        menu.addAction("📚 曲库", self._show_library)
        menu.addAction("🔍 搜索下载", self._show_search)
        menu.addAction("🎬 打开视频…", self._open_video)
        menu.addAction("🎤 搜索歌词", self._show_lyric_search)
        menu.addAction("🎤 批量补齐缺失歌词…", self._show_batch_lyric)
        self._act_lyric = menu.addAction("🎤 歌词窗口")
        self._act_lyric.setCheckable(True)
        self._act_lyric.triggered.connect(self._toggle_lyric)
        menu.addSeparator()
        menu.addAction("⚙ 汽水登录凭证", self._show_qishui_cred)
        menu.addAction("🎵 QQ 音乐凭证", self._show_qq_cred)
        menu.addAction("🎛 音源管理", self._show_sources)
        menu.addAction("📖 用户手册", lambda: self._show_help())
        menu.addAction("🔄 检查更新", self._check_update_manual)
        menu.addAction(f"🧾 运行日志（v{__version__}）", self._open_log)
        menu.addSeparator()
        menu.addAction("退出", self._quit)

        menu.aboutToShow.connect(self._sync_tray_menu)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _sync_tray_menu(self):
        """展开托盘菜单前刷新勾选与文案。"""
        if not hasattr(self, "_tray_menu"):
            return
        self._act_toggle.setText("隐藏主窗口" if self.isVisible() else "显示主窗口")
        self._act_play.setText("⏸ 暂停" if self.player.is_playing() else "▶ 播放")
        current = Config.get("play_mode", "sequence")
        for mode, act in getattr(self, "_tray_mode_actions", {}).items():
            act.setChecked(mode == current)
        dot_mode = Config.get("neon_dot_mode", "static")
        for mode, act in getattr(self, "_tray_dot_actions", {}).items():
            act.setChecked(mode == dot_mode)
        self._act_lyric.setChecked(self._lyric_window.isVisible())

    def _toggle_main_window(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()

    def _apply_style(self):
        self.setStyleSheet("""
QLabel { color: #cdd6f4; }
QPushButton { background: rgba(49, 50, 68, 0.7); color: #cdd6f4; border: none; border-radius: 4px; }
QPushButton:hover { background: rgba(69, 71, 90, 0.9); }
QPushButton:pressed { background: rgba(88, 91, 112, 1.0); }
""")
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        radius = 10
        if self._edge_hidden:
            body = QColor(137, 180, 250, 200)
        else:
            opacity = Config.get("window_opacity", 0.82)
            body = QColor(30, 30, 46, int(opacity * 255))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(body)
        painter.drawRoundedRect(self.rect(), radius, radius)

        # 科技感霓虹渐变外边框（呼吸发光）
        if not self._edge_hidden and Config.get("neon_border", True):
            alpha = 140 + int(80 * (0.5 + 0.5 * math.sin(self._glow_phase)))
            grad = QLinearGradient(0, 0, w, h)
            for pos, r, g, b in (
                (0.0, 0, 229, 255),     # 青
                (0.35, 59, 130, 246),   # 蓝
                (0.7, 168, 85, 247),    # 紫
                (1.0, 0, 229, 255),     # 青
            ):
                c = QColor(r, g, b)
                c.setAlpha(alpha)
                grad.setColorAt(pos, c)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QBrush(grad), 2))
            painter.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), radius, radius)

            # 内圈细描边
            painter.setPen(QPen(QColor(0, 229, 255, int(alpha * 0.4)), 1))
            painter.drawRoundedRect(QRectF(3.5, 3.5, w - 7, h - 7), radius - 2, radius - 2)

            # 右上角高光点（静态 / 环绕两种模式）
            self._paint_dot(painter, alpha)

    def _pulse_glow(self):
        if not self.isVisible():
            return
        self._glow_phase += 0.07
        if self._dot_orbiting():
            self._orbit_progress += 0.006  # 约 10 秒绕一圈
            if self._orbit_progress >= 1.0:
                self._orbit_progress -= 1.0
                self._sparkle_at = time.monotonic()  # 回到原位，闪一次星光
        self.update()

    # ─── 边框光点 ───

    def _dot_orbiting(self):
        """光点是否在前进（播放中且选择了环绕模式）。"""
        return (
            Config.get("neon_dot_mode", "static") == "orbit"
            and self.player.is_playing()
            and not self._edge_hidden
        )

    def _dot_on_path(self):
        """光点是否沿边框定位（暂停时冻结在原处，不会跳回右上角）。"""
        return Config.get("neon_dot_mode", "static") == "orbit" and not self._edge_hidden

    def _border_geometry(self):
        """缓存圆角边框路径与"右上角原点"在路径上的百分比位置。"""
        key = (self.width(), self.height())
        if self._path_key == key and self._border_path_cache is not None:
            return self._border_path_cache, self._home_pct
        inset = 2.6
        radius = 8.6
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(inset, inset, self.width() - 2 * inset, self.height() - 2 * inset),
            radius,
            radius,
        )
        target = QPointF(self.width() - 4, 3)
        best_t, best_d = 0.0, float("inf")
        for i in range(240):
            t = i / 240.0
            p = path.pointAtPercent(t)
            d = (p.x() - target.x()) ** 2 + (p.y() - target.y()) ** 2
            if d < best_d:
                best_d, best_t = d, t
        self._border_path_cache = path
        self._home_pct = best_t
        self._path_key = key
        return path, best_t

    def _paint_dot(self, painter, alpha):
        home = QPointF(self.width() - 4, 3)
        if self._dot_on_path():
            path, home_pct = self._border_geometry()
            t = (home_pct + self._orbit_progress) % 1.0
            pos = path.pointAtPercent(t)
        else:
            pos = home
        orbiting = self._dot_orbiting()

        base = QColor(0, 229, 255)
        dot_alpha = min(255, alpha + 70)

        painter.setPen(Qt.PenStyle.NoPen)
        glow = QColor(base)
        glow.setAlpha(max(0, int(dot_alpha * 0.30)))
        painter.setBrush(glow)
        painter.drawEllipse(pos, 3.9, 3.9)

        core = QColor(base)
        core.setAlpha(dot_alpha)
        painter.setBrush(core)
        painter.drawEllipse(pos, 2.0, 2.0)

        # 转满一圈回到原点时，像星星一样闪一下
        if orbiting and self._sparkle_at:
            elapsed = time.monotonic() - self._sparkle_at
            duration = 0.55
            if 0 <= elapsed < duration:
                k = 1.0 - elapsed / duration          # 1 → 0
                fade = k ** 1.6
                length = 1.6 + 3.0 * fade
                star = QColor(255, 255, 255)
                star.setAlpha(int(246 * fade))
                pen = QPen(QPen(star, 1.0))
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawLine(
                    QPointF(pos.x(), pos.y() - length),
                    QPointF(pos.x(), pos.y() + length),
                )
                painter.drawLine(
                    QPointF(pos.x() - length, pos.y()),
                    QPointF(pos.x() + length, pos.y()),
                )
                d = length * 0.55
                painter.setPen(QPen(star, 0.8))
                painter.drawLine(
                    QPointF(pos.x() - d, pos.y() - d),
                    QPointF(pos.x() + d, pos.y() + d),
                )
                painter.drawLine(
                    QPointF(pos.x() + d, pos.y() - d),
                    QPointF(pos.x() - d, pos.y() + d),
                )
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(star)
                painter.drawEllipse(pos, 1.3 + 1.7 * fade, 1.3 + 1.7 * fade)

    def _set_dot_mode(self, mode):
        Config.set("neon_dot_mode", mode)
        self._orbit_progress = 0.0
        self._sparkle_at = 0.0
        self.update()

    # ─── 播放控制 ───

    def _toggle_play(self):
        if self.player.is_playing():
            self.player.pause()
        else:
            self.player.play()

    def _on_state(self, state):
        self._btn_play.setText("⏸" if state == "playing" else "▶")
        if state != "playing":
            self.player.save_state()   # 暂停/停止时把进度落盘

    def _on_track_changed(self, path):
        """换歌：同步标题文字、曲库高亮、最近播放与歌词。"""
        self._library_window.set_current(path)
        title = self._pending_title or self._title_for(path)
        self._set_title(title)
        self._record_recent(path, title)
        found = self._load_lyric(path)
        if not found:
            self._auto_fetch_lyric(path, title)
        if getattr(self, "_tray", None) is not None:
            self._tray.setToolTip(f"Az-Player-J · {title}")

    def _title_for(self, path):
        """曲库里查歌名，查不到退回文件名。"""
        for s in Config.get("library_songs", []):
            if s.get("path") == path:
                return s.get("title") or os.path.splitext(os.path.basename(path))[0]
        return os.path.splitext(os.path.basename(path))[0]

    def _artist_for(self, path):
        for s in Config.get("library_songs", []):
            if s.get("path") == path:
                return s.get("artist") or ""
        return ""

    def _auto_fetch_lyric(self, path, title):
        """缺歌词时后台自动搜一份写到歌曲目录（匹配度不够则不落地）。"""
        if not Config.get("auto_lyric", True) or not path or not os.path.exists(path):
            return
        if lf.find_lyric(path) or path in self._lyric_tried:
            return
        self._lyric_tried.add(path)
        worker = lf.AutoLyricWorker(path, title, self._artist_for(path))
        worker.done.connect(self._on_auto_lyric)
        self._lyric_workers.append(worker)
        worker.start()

    def _on_auto_lyric(self, path, ok, message):
        self._lyric_workers = [w for w in self._lyric_workers if w.isRunning()]
        if not ok:
            return
        if self.player.current_file() == path:
            self._load_lyric(path)
        if getattr(self, "_tray", None) is not None:
            self._tray.showMessage(
                "已自动下载歌词", message, QSystemTrayIcon.MessageIcon.Information, 2500
            )

    def _persist_playback(self):
        if self.player.is_playing():
            f = self.player.current_file()
            if f:
                Config.set("last_play_file", f)
                Config.set("last_play_position", self.player.position())

    def _on_pos(self, pos):
        dur = self.player.duration()
        if Config.get("countdown_mode") and dur > 0:
            remain = max(0, dur - pos)
            self._time_label.setText(f"-{remain // 60000}:{(remain % 60000) // 1000:02d}")
        else:
            self._time_label.setText(f"{pos // 60000}:{(pos % 60000) // 1000:02d}")

    def _on_dur(self, dur):
        self._on_pos(self.player.position())

    def _on_ended(self):
        if not self.player.next():
            self._btn_play.setText("▶")

    def play_file(self, path, title=""):
        self._pending_title = title
        try:
            self.player.play_file(path)   # 触发 _on_track_changed：标题/歌词/最近播放都在那里统一处理
        finally:
            self._pending_title = ""

    def _record_recent(self, path, title):
        """记录最近播放（去重，最多 30 条）。"""
        recents = [r for r in Config.get("recent_played", []) if r.get("path") != path]
        recents.insert(0, {"path": path, "title": title})
        Config.set("recent_played", recents[:30])

    def _on_play_error(self, msg):
        self._set_title(f"❌ {msg}")
        self._btn_play.setText("▶")
        if self._tray.isVisible():
            self._tray.showMessage("播放错误", msg, QSystemTrayIcon.MessageIcon.Warning, 3000)

    def _load_lyric(self, path):
        """加载同名 .lrc，返回是否找到。"""
        text = lf.read_lyric(path) if path else ""
        if text:
            self._lyric_window.set_lyric_text(text)
            return True
        self._lyric_window.clear_lyric()
        return False

    def _on_library_play(self, title, paths, index):
        if paths and 0 <= index < len(paths):
            self.player.set_playlist(paths, index, autoplay=False)
            self.play_file(paths[index], title)

    # ─── 横向滚动标题 ───

    def _scroll_title(self):
        text = self._scroll_text
        if len(text) <= 18:
            self._title_label.setText(f"🎵 {text}")
            return
        self._scroll_offset = (self._scroll_offset + 1) % (len(text) + 3)
        scrolled = text[self._scroll_offset:] + "   " + text[:self._scroll_offset]
        self._title_label.setText(f"🎵 {scrolled[:20]}")

    def _set_title(self, text):
        self._scroll_text = text
        self._scroll_offset = 0

    # ─── 窗口操作 ───

    def set_on_top(self, on):
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()
        Config.set("stay_on_top", on)

    def _show_library(self):
        self._library_window.show()
        self._library_window.raise_()

    def _locate_in_library(self):
        """打开曲库并滚动到正在播放的歌曲。"""
        self._library_window.show()
        self._library_window.raise_()
        self._library_window.activateWindow()
        self._library_window._locate_current()

    def _show_search(self):
        dlg = SearchDialog()
        if dlg.exec() and dlg.selected_item:
            self._download(dlg.selected_item)

    def _show_sources(self):
        from ui.source_dialog import SourceDialog

        SourceDialog(self).exec()

    def _show_qq_cred(self):
        from ui.qq_dialog import QqDialog

        QqDialog(self).exec()

    def _open_video(self, path=None):
        """打开视频弹窗；未指定路径时让用户选文件。"""
        from core import video as vlib

        if not vlib.available():
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            from PySide6.QtWidgets import QMessageBox

            box = QMessageBox(self)
            box.setWindowTitle("需要视频组件")
            box.setText("播放视频需要 libVLC 组件，当前未找到。")
            box.setInformativeText(vlib.requirement_hint())
            btn = box.addButton("打开下载页", QMessageBox.ButtonRole.ActionRole)
            box.addButton("知道了", QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            if box.clickedButton() is btn:
                QDesktopServices.openUrl(
                    QUrl("https://github.com/tenlon-m/az-player-j/releases/latest")
                )
            return

        if not path:
            start = Config.get("video_dir", "") or os.path.expanduser("~")
            exts = " ".join("*" + e for e in sorted(vlib.VIDEO_EXTS))
            path, _ = QFileDialog.getOpenFileName(
                self, "打开视频", start,
                f"视频文件 ({exts});;所有文件 (*.*)",
            )
            if not path:
                return
            Config.set("video_dir", os.path.dirname(path))

        if not os.path.exists(path):
            self._set_title("❌ 视频文件不存在")
            return

        # 避免音乐和视频两路声音叠在一起
        try:
            if self.player.is_playing():
                self.player.pause()
        except Exception:
            pass

        if self._video_window is None:
            from ui.video_window import VideoWindow

            self._video_window = VideoWindow()
        self._video_window.open_path(path)

    def dragEnterEvent(self, event):
        from core import video as vlib

        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if p and (vlib.is_video(p) or vlib.is_audio(p)):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event):
        from core import video as vlib

        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if not p:
                continue
            if vlib.is_video(p):
                self._open_video(p)
                event.acceptProposedAction()
                return
            if vlib.is_audio(p):
                self.play_file(p)
                event.acceptProposedAction()
                return

    def _show_lyric_search(self):
        """手动搜索/更换当前歌曲歌词。"""
        path = self.player.current_file()
        if not path or not os.path.exists(path):
            self._set_title("❌ 先播放一首歌再搜歌词")
            return
        title = self._title_for(path)
        artist = ""
        for s in Config.get("library_songs", []):
            if s.get("path") == path:
                artist = s.get("artist", "")
                break
        dlg = LyricDialog(self, path, title, artist)
        if dlg.exec() and dlg.saved_path:
            self._load_lyric(path)
            self._set_title(title)
            if self._tray.isVisible():
                self._tray.showMessage(
                    "歌词已更新", os.path.basename(dlg.saved_path),
                    QSystemTrayIcon.MessageIcon.Information, 2500,
                )

    def _show_batch_lyric(self):
        """批量补齐整个曲库中缺 .lrc 的歌曲。"""
        songs = Config.get("library_songs", []) or []
        if not songs:
            QMessageBox.information(self, "批量补齐歌词", "曲库还是空的，先在曲库窗口里扫描或添加歌曲。")
            return
        missing = []
        for s in songs:
            path = s.get("path") or ""
            if not path or not os.path.exists(path):
                continue
            if lf.find_lyric(path):
                continue
            missing.append({"path": path, "title": s.get("title") or "", "artist": s.get("artist") or ""})
        if not missing:
            QMessageBox.information(
                self, "批量补齐歌词",
                f"曲库里有歌词的共 {len(songs)} 首，全部已带 .lrc 歌词文件，无需补齐。",
            )
            return
        dlg = BatchLyricDialog(self, missing, min_score=0.8)
        dlg.lyric_updated.connect(self._on_batch_lyric_updated)
        dlg.start()
        dlg.exec()
        if self._tray.isVisible():
            self._tray.showMessage(
                "批量补齐歌词", f"本次补全 {dlg._ok} 首，失败 {len(dlg._failures)} 首",
                QSystemTrayIcon.MessageIcon.Information, 3000,
            )

    def _on_batch_lyric_updated(self, path):
        if path and path == self.player.current_file():
            self._load_lyric(path)

    def _download(self, item):
        self._set_title(f"⬇{item.get('title', '')}")
        self._dl_thread = _DLThread(item)
        self._dl_thread.done.connect(lambda p, r: self._on_dl_done(p, r, item))
        self._dl_thread.start()

    def _on_dl_done(self, path, reason, item):
        if path:
            self._set_title(f"✅{item.get('title', '')}")
            lrc = get_lyric(item)
            if lrc:
                base = os.path.splitext(path)[0]
                with open(base + ".lrc", "w", encoding="utf-8") as f:
                    f.write(lrc)
        else:
            self._set_title("❌下载失败")
            from PySide6.QtWidgets import QMessageBox

            plat = str(item.get("platform") or "")
            reason = reason or "未知原因"
            need_cred = ("凭证" in reason or "Cookie" in reason or "签名" in reason) and plat in (
                "qq",
                "qishui",
            )
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("下载失败")
            box.setText(f"{item.get('title', '')}（{plat}）\n\n{reason}")
            btn_cred = None
            if need_cred:
                btn_cred = box.addButton(
                    "去填 QQ 凭证" if plat == "qq" else "去填汽水凭证",
                    QMessageBox.ButtonRole.ActionRole,
                )
            box.addButton("知道了", QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            if btn_cred is not None and box.clickedButton() is btn_cred:
                if plat == "qq":
                    self._show_qq_cred()
                else:
                    self._show_qishui_cred()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._toggle_main_window()
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            # 双击固定显示，避免被单击的切换逻辑藏起来
            self.show()
            self.raise_()
            self.activateWindow()

    # ─── 拖拽（区分点击与拖动） ───

    def eventFilter(self, obj, event):
        et = event.type()
        if et == event.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            if obj == self._time_label:
                self._toggle_countdown()
                return True
            self._press_pos = event.globalPosition().toPoint()
            self._drag_pos = self._press_pos - self.pos()
            self._dragging = False
            return False  # 不吞事件，保留双击/tooltip 等行为；拖拽由窗口级处理
        elif et == event.Type.MouseMove and self._drag_pos:
            cur = event.globalPosition().toPoint()
            if not self._dragging and (cur - self._press_pos).manhattanLength() > 4:
                self._dragging = True
            if self._dragging:
                self.move(cur - self._drag_pos)
                self._check_edge_hide()
                return True
            return False
        elif et == event.Type.MouseButtonRelease:
            was_dragging = self._dragging
            self._drag_pos = None
            self._dragging = False
            if was_dragging:
                self._check_edge_snap()
                self._check_edge_hide_on_release()
                self._save_position()
                return True
            return False
        return False

    def _install_drag_filter(self):
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def _restore_position(self):
        mx, my = Config.get("main_window_x"), Config.get("main_window_y")
        if mx >= 0 and my >= 0:
            self.move(mx, my)

    def _save_position(self):
        Config.set("main_window_x", self.x())
        Config.set("main_window_y", self.y())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._drag_pos = self._press_pos - self.pos()
            self._dragging = False

    def mouseMoveEvent(self, event):
        if self._drag_pos:
            cur = event.globalPosition().toPoint()
            if not self._dragging and (cur - self._press_pos).manhattanLength() > 4:
                self._dragging = True
            if self._dragging:
                self.move(cur - self._drag_pos)
                self._check_edge_hide()

    def mouseReleaseEvent(self, event):
        if self._dragging:
            self._check_edge_snap()
            self._check_edge_hide_on_release()
            self._save_position()
        self._drag_pos = None
        self._dragging = False

    # ─── 靠边自动隐藏/吸附 ───

    def _check_edge_hide(self):
        if not Config.get("edge_hide", False):
            return
        from PySide6.QtWidgets import QApplication
        screen = QApplication.primaryScreen().geometry()
        pos = self.pos()
        if pos.x() <= -self.width() + 3:
            self.move(-self.width() + 2, pos.y())
            self._edge_hidden = True
        elif pos.x() + self.width() >= screen.width() + self.width() - 3:
            self.move(screen.width() - 2, pos.y())
            self._edge_hidden = True
        if pos.y() <= -self.height() + 3:
            self.move(pos.x(), -self.height() + 2)
            self._edge_hidden = True

    def _check_edge_hide_on_release(self):
        if not Config.get("edge_hide", False):
            return
        from PySide6.QtWidgets import QApplication
        screen = QApplication.primaryScreen().geometry()
        pos = self.pos()
        threshold = 5
        if pos.x() <= threshold:
            self._hidden_pos = pos
            self.move(-self.width() + 4, pos.y())
            self._edge_hidden = True
        elif pos.x() + self.width() >= screen.width() - threshold:
            self._hidden_pos = pos
            self.move(screen.width() - 4, pos.y())
            self._edge_hidden = True
        elif pos.y() <= threshold:
            self._hidden_pos = pos
            self.move(pos.x(), -self.height() + 4)
            self._edge_hidden = True

    def _check_edge_snap(self):
        from PySide6.QtWidgets import QApplication
        screen = QApplication.primaryScreen().geometry()
        pos = self.pos()
        nx, ny = pos.x(), pos.y()
        if abs(pos.x()) < 20:
            nx = 0
        if abs(pos.x() + self.width() - screen.width()) < 20:
            nx = screen.width() - self.width()
        if abs(pos.y()) < 20:
            ny = 0
        if nx != pos.x() or ny != pos.y():
            self.move(nx, ny)

    def enterEvent(self, event):
        if self._edge_hidden and self._hidden_pos is not None:
            self.move(self._hidden_pos)
            self._edge_hidden = False
            self._hidden_pos = None
        super().enterEvent(event)

    # ─── 右键菜单 ───

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet("QMenu { background: #1e1e2e; color: #cdd6f4; border: 1px solid #45475a; } QMenu::item:selected { background: #45475a; }")

        m_play = menu.addMenu("▶ 播放")
        m_play.addAction("上一首", self.player.prev)
        m_play.addAction("播放/暂停", self._toggle_play)
        m_play.addAction("下一首", self.player.next)

        recents = Config.get("recent_played", [])
        m_recent = m_play.addMenu("🕘 最近播放")
        if not recents:
            m_recent.addAction("(暂无记录)").setEnabled(False)
        else:
            for r in recents[:10]:
                act = m_recent.addAction(r.get("title", os.path.basename(r.get("path", ""))))
                act.triggered.connect(lambda checked=False, p=r.get("path"): self._play_recent(p))

        m_mode = m_play.addMenu("播放模式")
        current_mode = Config.get("play_mode", "sequence")
        for name, mode in (("单一循环", "single"), ("列表循环", "loop"), ("顺序播放", "sequence"), ("随机播放", "random")):
            act = m_mode.addAction(name)
            act.setCheckable(True)
            act.setChecked(current_mode == mode)
            act.triggered.connect(lambda checked=False, m=mode: self._set_play_mode(m))

        m_view = menu.addMenu("👁 显示")
        act_top = m_view.addAction("置顶", lambda: self.set_on_top(not Config.get("stay_on_top")))
        act_top.setCheckable(True)
        act_top.setChecked(Config.get("stay_on_top"))
        act_neon = m_view.addAction("科技感边框", self._toggle_neon)
        act_neon.setCheckable(True)
        act_neon.setChecked(Config.get("neon_border", True))
        m_dot = m_view.addMenu("边框光点")
        cur_dot = Config.get("neon_dot_mode", "static")
        for name, val in (("静态", "static"), ("环绕（播放时转圈）", "orbit")):
            act = m_dot.addAction(name)
            act.setCheckable(True)
            act.setChecked(cur_dot == val)
            act.triggered.connect(lambda checked=False, m=val: self._set_dot_mode(m))
        m_view.addAction("隐藏到托盘", self.hide)
        act_lyric = m_view.addAction("歌词窗口", self._toggle_lyric)
        act_lyric.setCheckable(True)
        act_lyric.setChecked(self._lyric_window.isVisible())
        act_cd = m_view.addAction("倒计时", self._toggle_countdown)
        act_cd.setCheckable(True)
        act_cd.setChecked(Config.get("countdown_mode"))
        act_edge = m_view.addAction("靠边自动隐藏", self._toggle_edge_hide)
        act_edge.setCheckable(True)
        act_edge.setChecked(Config.get("edge_hide", False))

        m_opacity = m_view.addMenu("背景透明度")
        current = Config.get("window_opacity", 0.82)
        for name, val in (("透明", 0.3), ("半透明", 0.82), ("不透明", 1.0)):
            act = m_opacity.addAction(name)
            act.setCheckable(True)
            act.setChecked(abs(current - val) < 0.01)
            act.triggered.connect(lambda checked=False, v=val: self._set_window_opacity(v))

        m_lib = menu.addMenu("📚 曲库")
        m_lib.addAction("打开曲库", self._show_library)
        m_lib.addAction("定位当前播放", self._locate_in_library)
        m_lib.addAction("设置曲库目录", self._set_library_dir)
        m_lib.addAction("扫描曲库", self._library_window._scan)

        menu.addAction("🔍 搜索下载", self._show_search)
        menu.addAction("🎬 打开视频…", self._open_video)

        m_set = menu.addMenu("⚙ 设置")
        m_set.addAction("下载目录", self._set_download_dir)
        m_set.addAction("🎤 搜索/更换歌词", self._show_lyric_search)
        act_auto = m_set.addAction("自动下载缺失歌词")
        act_auto.setCheckable(True)
        act_auto.setChecked(bool(Config.get("auto_lyric", True)))
        act_auto.toggled.connect(lambda on: Config.set("auto_lyric", bool(on)))
        m_set.addAction("汽水登录凭证", self._show_qishui_cred)
        m_set.addAction("🎵 QQ 音乐凭证", self._show_qq_cred)
        m_set.addAction("🎛 音源管理", self._show_sources)
        m_set.addAction("音量", self._show_volume_slider)

        m_help = menu.addMenu("📖 帮助")
        m_help.addAction("用户手册", lambda: self._show_help())
        m_help.addAction("汽水 session 怎么获取", lambda: self._show_help("qishui"))
        m_help.addAction(f"检查更新（当前 v{__version__}）", self._check_update_manual)
        m_help.addAction("查看运行日志", self._open_log)

        menu.addSeparator()
        menu.addAction("退出", self._quit)
        menu.exec(event.globalPos())

    def _play_recent(self, path):
        if path and os.path.exists(path):
            self.play_file(path)
        else:
            self._set_title("❌ 文件不存在")

    def _toggle_lyric(self):
        if self._lyric_window.isVisible():
            self._lyric_window.hide()
        else:
            self._lyric_window.show()
        Config.set("lyric_visible", self._lyric_window.isVisible())

    def _toggle_countdown(self):
        Config.set("countdown_mode", not Config.get("countdown_mode"))
        self._on_pos(self.player.position())

    def _set_play_mode(self, mode):
        Config.set("play_mode", mode)
        self.player.set_play_mode(mode)

    def _toggle_edge_hide(self):
        Config.set("edge_hide", not Config.get("edge_hide", False))

    def _toggle_neon(self):
        Config.set("neon_border", not Config.get("neon_border", True))
        self.update()

    def _set_window_opacity(self, val):
        Config.set("window_opacity", val)
        self._apply_style()

    def _set_download_dir(self):
        d = QFileDialog.getExistingDirectory(self, "下载目录", Config.get("download_dir"))
        if d:
            Config.set("download_dir", d)

    def _show_qishui_cred(self):
        from ui.qishui_dialog import QishuiDialog

        QishuiDialog(self).exec()

    def _show_help(self, section=None):
        from ui.help_dialog import HelpDialog

        HelpDialog(self, section).exec()

    # ─── 版本与更新 ───

    def _check_update_manual(self):
        self._check_update(manual=True)

    def _check_update(self, manual=False):
        if self._update_thread is not None and self._update_thread.isRunning():
            if manual:
                self._tray.showMessage(
                    "检查更新", "正在检查，请稍候…", QSystemTrayIcon.MessageIcon.Information, 2000
                )
            return
        self._update_thread = _UpdateThread()
        self._update_thread.result.connect(
            lambda newer, tag, url, msg: self._on_update_result(newer, tag, url, msg, manual)
        )
        self._update_thread.start()

    def _on_update_result(self, newer, tag, url, msg, manual):
        Config.set("update_last_check", time.time())
        if url:
            self._update_url = url
        if manual or newer:
            box = QMessageBox(self)
            box.setIcon(
                QMessageBox.Icon.Information if (newer or manual) else QMessageBox.Icon.Warning
            )
            box.setWindowTitle("检查更新")
            box.setText(msg)
            box.setInformativeText(f"当前版本 v{__version__}")
            if newer:
                btn_open = box.addButton("打开发布页", QMessageBox.ButtonRole.AcceptRole)
                box.addButton("稍后", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() is btn_open:
                    webbrowser.open(self._update_url)
            else:
                box.addButton("知道了", QMessageBox.ButtonRole.AcceptRole)
                box.exec()

    def maybe_auto_check_update(self):
        """启动时静默检查：一天一次，只在有新版本时提示。"""
        if not Config.get("update_auto_check", True):
            return
        if not updater.should_auto_check(Config.get("update_last_check", 0)):
            return
        self._check_update(manual=False)

    def _open_log(self):
        p = logger.path()
        if not p or not os.path.exists(p):
            QMessageBox.information(self, "运行日志", "还没有生成日志文件。")
            return
        try:
            os.startfile(p)  # noqa: S606 Windows 专用
        except Exception:
            QMessageBox.information(self, "运行日志", f"日志文件：\n{p}")

    def _set_library_dir(self):
        d = QFileDialog.getExistingDirectory(self, "曲库目录", Config.get("library_dir"))
        if d:
            Config.set("library_dir", d)
            self._library_window._dir_label.setText(d)

    def _show_volume_slider(self):
        from PySide6.QtWidgets import QSlider, QDialog, QVBoxLayout
        dlg = QDialog(self)
        dlg.setWindowTitle("音量")
        dlg.setFixedWidth(200)
        v = QVBoxLayout(dlg)
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(0, 100)
        sl.setValue(Config.get("volume"))
        sl.valueChanged.connect(self._on_volume)
        v.addWidget(sl)
        dlg.exec()

    def _on_volume(self, vol):
        self.player.set_volume(vol)
        Config.set("volume", vol)

    def _quit(self):
        self._save_position()
        self.player.save_state()
        Config.set("lyric_visible", self._lyric_window.isVisible())
        Config.set("lyric_window_x", self._lyric_window.x())
        Config.set("lyric_window_y", self._lyric_window.y())
        self._lyric_window.close()
        self._library_window.close()
        if self._video_window is not None:
            self._video_window.close()
        self._tray.hide()
        dl = getattr(self, "_dl_thread", None)
        if dl is not None and dl.isRunning():
            dl.wait(2000)  # 优雅等待下载线程收尾，不强制终止
        Config.flush()  # 立即写盘，防止防抖丢失
        from PySide6.QtWidgets import QApplication
        QApplication.quit()

    def closeEvent(self, event):
        event.ignore()
        self.hide()