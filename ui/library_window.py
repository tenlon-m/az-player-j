import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.config import Config
from core.library import scan_directory


class _ScanThread(QThread):
    finished = Signal(list)

    def __init__(self, directory):
        super().__init__()
        self._dir = directory

    def run(self):
        self.finished.emit(scan_directory(self._dir))


class LibraryWindow(QWidget):
    play_requested = Signal(str, list, int)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("曲库")
        self.resize(700, 500)
        self._songs = []
        self._visible = []
        self._thread = None

        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        self._dir_label = QLabel(Config.get("library_dir"))
        self._btn_dir = QPushButton("选择文件夹")
        self._btn_dir.setToolTip("选择曲库所在文件夹")
        self._btn_dir.clicked.connect(self._choose_dir)
        self._btn_scan = QPushButton("扫描")
        self._btn_scan.setToolTip("扫描曲库目录，添加新歌曲")
        self._btn_scan.clicked.connect(self._scan)
        self._filter = QLineEdit()
        self._filter.setPlaceholderText("过滤...")
        self._filter.setToolTip("输入关键字过滤歌曲（按标题或歌手）")
        self._filter.textChanged.connect(self._apply_filter)
        top.addWidget(self._dir_label, 1)
        top.addWidget(self._btn_dir)
        top.addWidget(self._btn_scan)
        top.addWidget(self._filter)
        layout.addLayout(top)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["歌曲", "歌手", "时长"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.doubleClicked.connect(self._on_play)
        self._table.setToolTip("双击播放；后续播放将按当前播放模式（顺序/循环/随机等）继续")
        layout.addWidget(self._table)

        bottom = QHBoxLayout()
        self._btn_play = QPushButton("播放选中")
        self._btn_play.setToolTip("从选中歌曲开始，整个曲库进入播放列表")
        self._btn_play.clicked.connect(self._on_play)
        self._btn_play_all = QPushButton("播放全部")
        self._btn_play_all.setToolTip("播放全部歌曲（按当前播放模式）")
        self._btn_play_all.clicked.connect(self._on_play_all)
        bottom.addWidget(self._btn_play)
        bottom.addWidget(self._btn_play_all)
        bottom.addStretch()
        layout.addLayout(bottom)

        saved = Config.get("library_songs", [])
        if saved:
            self._songs = saved
            self._populate(saved)

    def _choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择曲库文件夹", Config.get("library_dir"))
        if d:
            Config.set("library_dir", d)
            self._dir_label.setText(d)

    def _scan(self):
        d = Config.get("library_dir")
        if not d or not os.path.isdir(d):
            return
        self._btn_scan.setEnabled(False)
        self._thread = _ScanThread(d)
        self._thread.finished.connect(self._on_scan_done)
        self._thread.start()

    def _on_scan_done(self, songs):
        existing_paths = {s["path"] for s in self._songs}
        new_songs = [s for s in songs if s["path"] not in existing_paths]
        self._songs.extend(new_songs)
        # 按歌手、标题排序，保证播放顺序可预期
        self._songs.sort(key=lambda s: (s.get("artist", ""), s.get("title", "")))
        Config.set("library_songs", self._songs)
        self._btn_scan.setEnabled(True)
        self._populate(self._songs)

    def _populate(self, songs):
        self._visible = songs
        self._table.setRowCount(len(songs))
        for i, s in enumerate(songs):
            self._table.setItem(i, 0, QTableWidgetItem(s.get("title", "")))
            self._table.setItem(i, 1, QTableWidgetItem(s.get("artist", "")))
            ms = s.get("duration", 0)
            self._table.setItem(i, 2, QTableWidgetItem(f"{ms // 60000}:{(ms % 60000) // 1000:02d}"))

    def _apply_filter(self):
        kw = self._filter.text().strip().lower()
        if not kw:
            self._populate(self._songs)
            return
        filtered = [
            s for s in self._songs
            if kw in s.get("title", "").lower() or kw in s.get("artist", "").lower()
        ]
        self._populate(filtered)

    def _on_play(self):
        row = self._table.currentRow()
        if row < 0 or row >= len(self._visible):
            return
        title = self._visible[row].get("title", "")
        paths = [s["path"] for s in self._visible]
        self.play_requested.emit(title, paths, row)

    def _on_play_all(self):
        if not self._visible:
            return
        paths = [s["path"] for s in self._visible]
        self.play_requested.emit("全部", paths, 0)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)