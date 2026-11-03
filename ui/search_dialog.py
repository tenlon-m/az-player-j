from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.config import Config
from core.search import search, platform_name
from core.downloader import download_song


class _SearchThread(QThread):
    finished = Signal(list)

    def __init__(self, platform, keyword):
        super().__init__()
        self._platform = platform
        self._keyword = keyword

    def run(self):
        self.finished.emit(search(self._platform, self._keyword))


class _BatchDownloadThread(QThread):
    progress = Signal(int, int, str)
    done = Signal(int, int)

    def __init__(self, items, save_dir=None):
        super().__init__()
        self._items = items
        self._save_dir = save_dir

    def run(self):
        ok = 0
        for i, item in enumerate(self._items):
            self.progress.emit(i + 1, len(self._items), item.get("title", ""))
            if download_song(item, save_dir=self._save_dir):
                ok += 1
        self.done.emit(ok, len(self._items))


class SearchDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("搜索下载")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.Window)
        self.resize(600, 420)
        self.results = []
        self._thread = None
        self._dl_thread = None

        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        self._platform = QComboBox()
        self._platform.addItem("网易云", "netease")
        self._platform.addItem("酷狗", "kugou")
        self._platform.addItem("汽水", "qishui")
        self._keyword = QLineEdit()
        self._keyword.setPlaceholderText("输入歌曲名或歌手名...")
        self._keyword.returnPressed.connect(self._do_search)
        self._btn_search = QPushButton("搜索")
        self._btn_search.setToolTip("按关键字搜索歌曲（回车也可触发）")
        self._btn_search.clicked.connect(self._do_search)
        top.addWidget(self._platform)
        top.addWidget(self._keyword, 1)
        top.addWidget(self._btn_search)
        layout.addLayout(top)

        self._status = QLabel("准备就绪")
        layout.addWidget(self._status)

        mid = QHBoxLayout()
        self._cb_all = QCheckBox("全选/反选")
        self._cb_all.stateChanged.connect(self._toggle_all)
        mid.addWidget(self._cb_all)
        mid.addStretch()
        layout.addLayout(mid)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["", "歌曲", "歌手", "专辑", "平台"])
        self._table.setColumnWidth(0, 30)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self._table.doubleClicked.connect(self._on_double_click)
        layout.addWidget(self._table)

        bottom = QHBoxLayout()
        bottom.addStretch()
        self._btn_download = QPushButton("下载")
        self._btn_download.setToolTip("下载勾选或选中的歌曲（未勾选时下载全部）")
        self._btn_download.clicked.connect(self._on_download)
        bottom.addWidget(self._btn_download)
        layout.addLayout(bottom)

        self.selected_item = None

    def _do_search(self):
        kw = self._keyword.text().strip()
        if not kw:
            return
        self._btn_search.setEnabled(False)
        self._status.setText("搜索中...")
        self._table.setRowCount(0)
        self._cb_all.setChecked(False)
        plat = self._platform.currentData()
        self._thread = _SearchThread(plat, kw)
        self._thread.finished.connect(self._on_results)
        self._thread.start()

    def _on_results(self, results):
        self.results = results
        self._btn_search.setEnabled(True)
        self._status.setText(f"找到 {len(results)} 首歌曲")
        self._table.setRowCount(len(results))
        for i, item in enumerate(results):
            cb_widget = QWidget()
            cb_layout = QHBoxLayout(cb_widget)
            cb_layout.addWidget(QCheckBox())
            cb_layout.setContentsMargins(0, 0, 0, 0)
            cb_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setCellWidget(i, 0, cb_widget)
            self._table.setItem(i, 1, QTableWidgetItem(item.get("title", "")))
            self._table.setItem(i, 2, QTableWidgetItem(item.get("artist", "")))
            self._table.setItem(i, 3, QTableWidgetItem(item.get("album", "")))
            self._table.setItem(i, 4, QTableWidgetItem(platform_name(item.get("platform", ""))))

    def _toggle_all(self, state):
        checked = state == Qt.CheckState.Checked.value
        for i in range(self._table.rowCount()):
            widget = self._table.cellWidget(i, 0)
            if widget:
                cb = widget.findChild(QCheckBox)
                if cb:
                    cb.setChecked(checked)

    def _get_checked_items(self):
        items = []
        for i in range(self._table.rowCount()):
            widget = self._table.cellWidget(i, 0)
            if widget:
                cb = widget.findChild(QCheckBox)
                if cb and cb.isChecked() and 0 <= i < len(self.results):
                    items.append(self.results[i])
        return items

    def _get_selected_items(self):
        rows = sorted({idx.row() for idx in self._table.selectedIndexes()})
        return [self.results[r] for r in rows if 0 <= r < len(self.results)]

    def _on_double_click(self):
        row = self._table.currentRow()
        if 0 <= row < len(self.results):
            self.selected_item = self.results[row]
            self.accept()

    def _on_download(self):
        items = self._get_checked_items()
        if not items:
            items = self._get_selected_items()
        if not items:
            items = list(self.results)
        if not items:
            return
        save_dir = QFileDialog.getExistingDirectory(
            self, "选择保存路径", Config.get("download_dir")
        )
        if not save_dir:
            return
        Config.set("download_dir", save_dir)
        Config.set("library_dir", save_dir)
        if len(items) == 1:
            self.selected_item = items[0]
            self.accept()
            return
        self._start_batch(items, save_dir)

    def _start_batch(self, items, save_dir=None):
        self._btn_download.setEnabled(False)
        self._btn_search.setEnabled(False)
        self._dl_thread = _BatchDownloadThread(items, save_dir)
        self._dl_thread.progress.connect(
            lambda i, n, t: self._status.setText(f"下载 {i}/{n}: {t}")
        )
        self._dl_thread.done.connect(self._on_batch_done)
        self._dl_thread.start()

    def _on_batch_done(self, ok, total):
        self._btn_download.setEnabled(True)
        self._btn_search.setEnabled(True)
        self._status.setText(f"完成: {ok}/{total} 成功")
        QMessageBox.information(self, "批量下载", f"完成: {ok}/{total} 首成功")