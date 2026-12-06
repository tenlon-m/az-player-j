import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core import lyric_fetch as lf
from core.search import get_lyric, platform_name

_CSS = """
QDialog { background: #14161c; }
QLabel { color: #e8f1ff; font-size: 13px; }
QLabel#title { color: #7fe3ff; font-size: 16px; font-weight: bold; }
QLabel#hint { color: #a9bdd6; font-size: 12px; }
QLabel#status { color: #8fe0ff; font-size: 12px; }
QLineEdit, QComboBox {
    background: #05080e; color: #ffffff; border: 1px solid #2f6f8f;
    border-radius: 5px; padding: 5px 8px; font-size: 13px;
}
QComboBox QAbstractItemView { background: #05080e; color: #ffffff; }
QTableWidget {
    background: #0d1017; color: #e8f1ff; gridline-color: #263140;
    border: 1px solid #2f6f8f; font-size: 12px;
}
QHeaderView::section {
    background: #1b2634; color: #a9d8ef; border: none; padding: 5px;
}
QPlainTextEdit {
    background: #05080e; color: #dff0ff; border: 1px solid #2f6f8f;
    border-radius: 5px; font-size: 12px;
}
QPushButton {
    background: #1b2634; color: #dcecff; border: 1px solid #33506a;
    border-radius: 5px; padding: 6px 12px; font-size: 12px;
}
QPushButton:hover { background: #26394f; border-color: #56d8ff; color: #ffffff; }
QPushButton:disabled { color: #6d7c8d; border-color: #263140; background: #131a24; }
QPushButton#primary {
    background: #10618a; color: #ffffff; border: 1px solid #56d8ff; font-weight: bold;
}
QPushButton#primary:hover { background: #1a7dae; }
"""


class _SearchThread(QThread):
    done = Signal(list, str)

    def __init__(self, title, artist, platforms, duration=0, alt_title="", keyword=""):
        super().__init__()
        self._title = title
        self._artist = artist
        self._platforms = platforms
        self._duration = duration
        self._alt = alt_title
        self._keyword = keyword

    def run(self):
        try:
            songs, err = lf.rank_candidates(
                self._title, self._artist, self._duration,
                platforms=self._platforms, alt_title=self._alt,
                keyword=self._keyword,
            )
        except Exception as exc:
            songs, err = [], f"搜索异常：{exc}"
        self.done.emit(songs, err)


class _FetchThread(QThread):
    done = Signal(str, str)

    def __init__(self, key, item):
        super().__init__()
        self._key = key
        self._item = item

    def run(self):
        try:
            text = get_lyric(self._item) or ""
        except Exception:
            text = ""
        self.done.emit(self._key, text)


class LyricDialog(QDialog):
    """手动搜索 / 更换歌词：按匹配度列候选，选中预览，下载到歌曲同目录。"""

    def __init__(self, parent, audio_path, title="", artist=""):
        super().__init__(parent)
        self.setWindowTitle("歌词搜索与下载")
        self.resize(760, 560)
        self.setStyleSheet(_CSS)
        self._path = audio_path
        self._meta = lf.local_meta(audio_path, title, artist)
        self._results = []
        self._cache = {}
        self._hint = ""
        self._searching = None
        self._fetching = None
        self.saved_path = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        head = QLabel("🎤 歌词搜索")
        head.setObjectName("title")
        layout.addWidget(head)

        info = QLabel(
            f"当前歌曲：{self._meta['title']} - {self._meta['artist'] or '未知歌手'}\n"
            f"保存位置：{os.path.dirname(audio_path)}\\"
            f"{os.path.splitext(os.path.basename(audio_path))[0]}.lrc"
        )
        info.setObjectName("hint")
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(info)

        top = QHBoxLayout()
        top.setSpacing(8)
        self._kw = QLineEdit(f"{self._meta['title']} {self._meta['artist']}".strip())
        self._kw.setMinimumHeight(28)
        self._kw.returnPressed.connect(self._search)
        top.addWidget(self._kw, 1)
        self._platform = QComboBox()
        self._platform.addItem("网易云 + 酷狗", ("netease", "kugou"))
        self._platform.addItem("仅网易云", ("netease",))
        self._platform.addItem("仅酷狗", ("kugou",))
        top.addWidget(self._platform)
        self._btn_search = QPushButton("搜索")
        self._btn_search.clicked.connect(self._search)
        top.addWidget(self._btn_search)
        layout.addLayout(top)

        self._status = QLabel("点「搜索」列出候选歌词；匹配度低于 85% 的建议先看预览再决定。")
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["匹配度", "歌名", "歌手", "平台"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.itemSelectionChanged.connect(self._on_select)
        layout.addWidget(self._table, 3)

        self._preview = QPlainTextEdit()
        self._preview.setReadOnly(True)
        self._preview.setPlaceholderText("选中上方候选后在这里预览歌词")
        layout.addWidget(self._preview, 2)

        bottom = QHBoxLayout()
        bottom.addStretch()
        self._btn_use = QPushButton("下载并应用")
        self._btn_use.setObjectName("primary")
        self._btn_use.setEnabled(False)
        self._btn_use.clicked.connect(self._use_selected)
        self._btn_close = QPushButton("关闭")
        self._btn_close.clicked.connect(self.reject)
        bottom.addWidget(self._btn_use)
        bottom.addWidget(self._btn_close)
        layout.addLayout(bottom)

    # ── 搜索 ──

    def _search(self):
        kw = self._kw.text().strip()
        if not kw:
            return
        platforms = self._platform.currentData()
        self._btn_search.setEnabled(False)
        self._btn_use.setEnabled(False)
        self._status.setText("搜索中...")
        self._table.setRowCount(0)
        self._results = []
        self._preview.clear()
        self._searching = _SearchThread(
            self._meta["title"], self._meta["artist"], platforms,
            duration=self._meta["duration"], alt_title=self._meta["file_title"],
            keyword=kw,
        )
        self._searching.done.connect(self._on_results)
        self._searching.start()

    def _on_results(self, songs, err):
        self._btn_search.setEnabled(True)
        self._results = songs
        if not songs:
            self._status.setText(f"⚠ {err or '没有搜到候选歌词'}")
            return
        self._hint = f"共 {len(songs)} 条候选，已按匹配度排序" + (f"（{err}）" if err else "")
        self._status.setText(self._hint)
        self._table.setRowCount(len(songs))
        for i, s in enumerate(songs):
            score = int(round(s.get("score", 0) * 100))
            it0 = QTableWidgetItem(f"{score}%")
            if score >= 85:
                it0.setForeground(Qt.GlobalColor.green)
            elif score < 60:
                it0.setForeground(Qt.GlobalColor.gray)
            self._table.setItem(i, 0, it0)
            self._table.setItem(i, 1, QTableWidgetItem(s.get("title", "")))
            self._table.setItem(i, 2, QTableWidgetItem(s.get("artist", "")))
            self._table.setItem(i, 3, QTableWidgetItem(platform_name(s.get("platform", ""))))
        self._table.selectRow(0)

    # ── 预览 ──

    def _current(self):
        row = self._table.currentRow()
        if 0 <= row < len(self._results):
            return self._results[row]
        return None

    def _key(self, item):
        return f"{item.get('platform')}:{item.get('song_id')}"

    def _on_select(self):
        item = self._current()
        if not item:
            return
        self._btn_use.setEnabled(True)
        key = self._key(item)
        cached = self._cache.get(key)
        if cached is not None:
            self._show_preview(cached)
            return
        self._preview.setPlainText("正在获取歌词...")
        self._fetching = _FetchThread(key, item)
        self._fetching.done.connect(self._on_fetched)
        self._fetching.start()

    def _on_fetched(self, key, text):
        self._cache[key] = text
        item = self._current()
        if item and self._key(item) == key:
            self._show_preview(text)

    _META_TAG = ("[ti:", "[ar:", "[al:", "[by:", "[offset:", "[re:", "[ve:", "[length:")

    def _show_preview(self, text):
        if not text:
            self._preview.setPlainText("（该候选没有返回歌词，换一个试试）")
            self._status.setText(self._hint + " · 该候选没有歌词")
            return
        lines = [
            ln.strip() for ln in text.splitlines()
            if ln.strip() and not ln.strip().lower().startswith(self._META_TAG)
        ]
        self._preview.setPlainText("\n".join(lines[:150]))
        self._status.setText(f"{self._hint} · 预览 {lf.count_lines(text)} 行时间轴歌词")

    # ── 应用 ──

    def _use_selected(self):
        item = self._current()
        if not item:
            return
        key = self._key(item)
        text = self._cache.get(key)
        if text is None:
            text = get_lyric(item) or ""
            self._cache[key] = text
        if not lf.is_useful(text):
            QMessageBox.warning(
                self, "歌词不可用",
                "这条候选没有带时间轴的歌词，播放时无法滚动。\n换一条候选再试。",
            )
            return
        if item.get("score", 0) < 0.6:
            ret = QMessageBox.question(
                self, "匹配度偏低",
                f"当前候选匹配度只有 {int(item['score'] * 100)}%，"
                f"（{item.get('title', '')} - {item.get('artist', '')}）。\n仍要保存到歌曲目录吗？",
            )
            if ret != QMessageBox.StandardButton.Yes:
                return
        try:
            path = lf.save_lyric(self._path, text)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", f"写入歌词文件失败：{exc}")
            return
        self.saved_path = path
        self.accept()
