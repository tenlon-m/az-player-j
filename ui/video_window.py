"""视频弹窗：libVLC 承载画面 + 自绘控制条。

独立窗口，不和迷你播放条抢位置；支持拖入文件、双击全屏、
空格暂停、←/→ 快进退、↑/↓ 调音量、Esc 退出全屏。
"""

import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPalette, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core import video as vid
from core.config import Config


def _fmt(ms):
    total = max(0, int(ms)) // 1000
    h, m, s = total // 3600, (total % 3600) // 60, total % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


STYLE = """
QWidget#vwin { background: #0b0e14; }
QWidget#surface { background: #000000; }
QLabel { color: #dbe4f5; font-size: 12px; }
QPushButton {
    background: rgba(40, 46, 62, 0.9); color: #e8f1ff; border: 1px solid #2c3550;
    border-radius: 6px; padding: 4px 10px; font-size: 12px;
}
QPushButton:hover { background: #2f3a55; border-color: #3b82f6; }
QPushButton:pressed { background: #1d2436; }
QPushButton:checked { background: #1d4ed8; border-color: #3b82f6; }
QSlider::groove:horizontal { height: 5px; background-color: #263048; border-radius: 2px; }
QSlider::add-page:horizontal { background-color: #263048; border-radius: 2px; }
QSlider::sub-page:horizontal { background-color: #3b82f6; border-radius: 2px; }
QSlider::handle:horizontal {
    width: 12px; height: 12px; margin: -4px 0;
    border-radius: 6px; background-color: #e8f1ff;
}
QComboBox {
    background: #151b28; color: #dbe4f5; border: 1px solid #2c3550;
    border-radius: 6px; padding: 2px 6px; font-size: 12px;
}
QComboBox QAbstractItemView { background: #151b28; color: #dbe4f5; selection-background-color: #2f3a55; }
"""


class VideoWindow(QWidget):
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("vwin")
        self.setWindowTitle("Az-Player-J · 视频")
        self.setStyleSheet(STYLE)
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMinimumSize(560, 340)

        self._player = None
        self._seeking = False
        self._muted = False
        self._fs = False
        self._hide_ctl_timer = QTimer(self)
        self._hide_ctl_timer.setSingleShot(True)
        self._hide_ctl_timer.timeout.connect(self._auto_hide_controls)

        self._build_ui()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(250)

        self._restore_geometry()
        self._install_shortcuts()

    # ---------------- UI ----------------
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 画面承载：必须有自己的原生句柄
        self._surface = QWidget(self)
        self._surface.setObjectName("surface")
        self._surface.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        pal = self._surface.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        self._surface.setPalette(pal)
        self._surface.setAutoFillBackground(True)
        self._surface.mouseDoubleClickEvent = lambda e: self.toggle_fullscreen()

        s_lay = QVBoxLayout(self._surface)
        s_lay.setContentsMargins(0, 0, 0, 0)
        self._hint = QLabel("把视频文件拖到这里，或点下方「打开」", self._surface)
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setStyleSheet("color: #6b7a99; font-size: 13px;")
        s_lay.addWidget(self._hint)

        root.addWidget(self._surface, 1)

        # 控制条
        self._bar = QWidget(self)
        self._bar.setObjectName("bar")
        self._bar.setStyleSheet("QWidget#bar { background: #0f1420; }")
        bar = QHBoxLayout(self._bar)
        bar.setContentsMargins(8, 6, 8, 6)
        bar.setSpacing(8)

        self._btn_play = QPushButton("▶")
        self._btn_play.setFixedWidth(38)
        self._btn_play.setToolTip("播放 / 暂停（空格）")
        self._btn_play.clicked.connect(self.toggle_play)

        self._btn_stop = QPushButton("⏹")
        self._btn_stop.setFixedWidth(38)
        self._btn_stop.setToolTip("停止")
        self._btn_stop.clicked.connect(self.stop)

        self._lbl_cur = QLabel("0:00")
        self._lbl_cur.setFixedWidth(58)
        self._lbl_cur.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, 1000)
        self._slider.setValue(0)
        self._slider.sliderPressed.connect(self._on_seek_start)
        self._slider.sliderReleased.connect(self._on_seek_end)
        self._slider.valueChanged.connect(self._on_slider_moved)

        self._lbl_dur = QLabel("0:00")
        self._lbl_dur.setFixedWidth(58)

        self._btn_mute = QPushButton("🔊")
        self._btn_mute.setFixedWidth(38)
        self._btn_mute.setToolTip("静音（M）")
        self._btn_mute.clicked.connect(self.toggle_mute)

        self._vol = QSlider(Qt.Orientation.Horizontal)
        self._vol.setRange(0, 100)
        self._vol.setFixedWidth(76)
        self._vol.setValue(int(Config.get("video_volume", 100)))
        self._vol.valueChanged.connect(self._on_volume)

        self._rate = QComboBox()
        self._rate.setFixedWidth(66)
        for txt, val in (("0.5x", 0.5), ("0.75x", 0.75), ("1.0x", 1.0), ("1.25x", 1.25), ("1.5x", 1.5), ("2.0x", 2.0)):
            self._rate.addItem(txt, val)
        idx = self._rate.findData(float(Config.get("video_rate", 1.0)))
        self._rate.setCurrentIndex(idx if idx >= 0 else 2)
        self._rate.currentIndexChanged.connect(self._on_rate)

        self._btn_open = QPushButton("打开")
        self._btn_open.clicked.connect(lambda: self.browse())
        self._btn_top = QPushButton("置顶")
        self._btn_top.setCheckable(True)
        self._btn_top.setChecked(bool(Config.get("video_on_top", False)))
        self._btn_top.toggled.connect(self._on_top)
        self._btn_fs = QPushButton("全屏")
        self._btn_fs.clicked.connect(self.toggle_fullscreen)

        for w in (
            self._btn_play, self._btn_stop, self._lbl_cur, self._slider, self._lbl_dur,
            self._btn_mute, self._vol, self._rate, self._btn_open, self._btn_top, self._btn_fs,
        ):
            bar.addWidget(w)

        root.addWidget(self._bar)

        if bool(Config.get("video_on_top", False)):
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

    def _install_shortcuts(self):
        for seq, fn in (
            ("Space", self.toggle_play),
            ("F", self.toggle_fullscreen),
            ("Esc", self._on_esc),
            ("M", self.toggle_mute),
            ("Left", lambda: self.seek_by(-5000)),
            ("Right", lambda: self.seek_by(5000)),
            ("Up", lambda: self._nudge_volume(5)),
            ("Down", lambda: self._nudge_volume(-5)),
        ):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(fn)

    # ---------------- 播放控制 ----------------
    def _ensure_player(self):
        if self._player is not None:
            return self._player
        self._player = vid.VideoPlayer()
        self._player.attach(int(self._surface.winId()))
        self._player.set_volume(int(Config.get("video_volume", 100)))
        self._player.set_rate(float(Config.get("video_rate", 1.0)))
        return self._player

    def open_path(self, path):
        if not path or not os.path.exists(path):
            return False
        try:
            p = self._ensure_player()
        except RuntimeError as exc:
            QMessageBox.warning(self, "视频组件缺失", str(exc))
            return False
        p.stop()
        p.open(path, autoplay=True)
        self._hint.hide()
        self.setWindowTitle(f"Az-Player-J · {os.path.basename(path)}")
        self._slider.setValue(0)
        self._lbl_cur.setText("0:00")
        self._lbl_dur.setText("0:00")
        self.show()
        self.raise_()
        self.activateWindow()
        return True

    def browse(self):
        start = Config.get("video_dir", "") or os.path.expanduser("~")
        exts = " ".join("*" + e for e in sorted(vid.VIDEO_EXTS))
        path, _ = QFileDialog.getOpenFileName(
            self, "选择视频文件", start, f"视频文件 ({exts});;所有文件 (*.*)"
        )
        if path:
            Config.set("video_dir", os.path.dirname(path))
            self.open_path(path)

    def toggle_play(self):
        if self._player is None:
            self.browse()
            return
        self._player.toggle()

    def stop(self):
        if self._player is not None:
            self._player.stop()
        self._slider.setValue(0)
        self._lbl_cur.setText("0:00")
        self._btn_play.setText("▶")

    def seek_by(self, delta_ms):
        if self._player is None:
            return
        t = max(0, self._player.time() + delta_ms)
        dur = self._player.length()
        if dur:
            t = min(t, dur - 500)
        self._player.set_time(t)

    def toggle_mute(self):
        self._muted = not self._muted
        if self._player is not None:
            self._player.set_mute(self._muted)
        self._btn_mute.setText("🔇" if self._muted else "🔊")

    def toggle_fullscreen(self):
        if not self._fs:
            self._fs = True
            self._bar.hide()
            self.showFullScreen()
        else:
            self._fs = False
            self._bar.show()
            self.showNormal()

    def _on_esc(self):
        if self._fs:
            self.toggle_fullscreen()
        else:
            self.close()

    # ---------------- 事件 ----------------
    def _on_seek_start(self):
        self._seeking = True

    def _on_slider_moved(self, val):
        if self._player is None:
            return
        dur = self._player.length()
        if dur:
            self._lbl_cur.setText(_fmt(dur * val / 1000.0))

    def _on_seek_end(self):
        self._seeking = False
        if self._player is None:
            return
        dur = self._player.length()
        if dur:
            self._player.set_time(int(dur * self._slider.value() / 1000.0))

    def _on_volume(self, val):
        Config.set("video_volume", int(val))
        if self._player is not None:
            self._player.set_volume(int(val))
        if val == 0 and not self._muted:
            self._muted = True
            self._btn_mute.setText("🔇")
        elif val > 0 and self._muted:
            self._muted = False
            self._btn_mute.setText("🔊")
            if self._player is not None:
                self._player.set_mute(False)

    def _nudge_volume(self, delta):
        self._vol.setValue(max(0, min(100, self._vol.value() + delta)))

    def _on_rate(self, _idx):
        val = float(self._rate.currentData() or 1.0)
        Config.set("video_rate", val)
        if self._player is not None:
            self._player.set_rate(val)

    def _on_top(self, on):
        Config.set("video_on_top", bool(on))
        geo = self.geometry()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(on))
        self.setGeometry(geo)
        self.show()

    def _tick(self):
        if self._player is None:
            return
        dur = self._player.length()
        cur = self._player.time()
        if dur > 0:
            self._lbl_dur.setText(_fmt(dur))
            if not self._seeking:
                self._slider.blockSignals(True)
                self._slider.setValue(int(cur * 1000 / dur))
                self._slider.blockSignals(False)
                self._lbl_cur.setText(_fmt(cur))
        self._btn_play.setText("⏸" if self._player.is_playing() else "▶")

    def dragEnterEvent(self, event):
        for url in event.mimeData().urls():
            if vid.is_video(url.toLocalFile()):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if vid.is_video(p):
                self.open_path(p)
                event.acceptProposedAction()
                return

    def mouseMoveEvent(self, event):
        if self._fs:
            self._bar.show()
            self._hide_ctl_timer.start(2500)
        super().mouseMoveEvent(event)

    def _auto_hide_controls(self):
        if self._fs and not self._bar.underMouse():
            self._bar.hide()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._on_esc()
            return
        super().keyPressEvent(event)

    # ---------------- 位置记忆 ----------------
    def _restore_geometry(self):
        w = int(Config.get("video_window_w", 0) or 0)
        h = int(Config.get("video_window_h", 0) or 0)
        if w >= self.minimumWidth() and h >= self.minimumHeight():
            self.resize(w, h)
        else:
            self.resize(900, 540)
        x = int(Config.get("video_window_x", -1))
        y = int(Config.get("video_window_y", -1))
        if x >= 0 and y >= 0:
            self.move(x, y)

    def closeEvent(self, event):
        Config.set("video_window_x", self.x())
        Config.set("video_window_y", self.y())
        Config.set("video_window_w", self.width())
        Config.set("video_window_h", self.height())
        if self._player is not None:
            self._player.release()
            self._player = None
        self.closed.emit()
        super().closeEvent(event)