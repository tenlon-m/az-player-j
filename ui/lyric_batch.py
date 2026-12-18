import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core import lyric_fetch as lf

_CSS = """
QDialog { background: #14161c; }
QLabel { color: #e8f1ff; font-size: 13px; }
QLabel#title { color: #7fe3ff; font-size: 16px; font-weight: bold; }
QLabel#hint { color: #a9bdd6; font-size: 12px; }
QLabel#status { color: #8fe0ff; font-size: 12px; }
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
QProgressBar {
    background: #0d1017; border: 1px solid #2f6f8f; border-radius: 5px;
    color: #e8f1ff; font-size: 12px; text-align: center; height: 18px;
}
QProgressBar::chunk { background: #10618a; border-radius: 4px; }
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


class BatchLyricDialog(QDialog):
    """批量补齐歌词：逐首搜索下载，结束时列出失败清单，可双击手动处理。"""

    lyric_updated = Signal(str)   # 每成功一首发一次（歌曲路径）

    def __init__(self, parent=None, songs=None, min_score=0.8):
        super().__init__(parent)
        self.setWindowTitle("批量补齐歌词")
        self.resize(780, 580)
        self.setStyleSheet(_CSS)
        self._songs = list(songs or [])
        self._min_score = min_score
        self._worker = None
        self._failures = []
        self._ok = 0
        self._running = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        head = QLabel("🎤 批量补齐歌词")
        head.setObjectName("title")
        layout.addWidget(head)

        info = QLabel(
            f"待处理 <b>{len(self._songs)}</b> 首（曲库里没有同名 .lrc 的歌曲）。"
            f"逐首搜索网易云 / 酷狗 / QQ音乐，匹配度 ≥ {int(self._min_score * 100)}% 才写入歌曲同目录的同名 .lrc。<br>"
            "网易云平台对短时间大量请求会限流，程序按顺序逐首处理，中途可随时取消，已下载的不会丢。"
        )
        info.setObjectName("hint")
        info.setWordWrap(True)
        info.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(info)

        self._bar = QProgressBar()
        self._bar.setRange(0, max(1, len(self._songs)))
        self._bar.setValue(0)
        self._bar.setFormat("%v / %m")
        layout.addWidget(self._bar)

        self._status = QLabel("准备开始…")
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setPlaceholderText("处理日志会显示在这里")
        self._log.setMinimumHeight(120)
        layout.addWidget(self._log, 2)

        fail_head = QLabel("失败清单（双击某行 → 打开手动搜索，自己挑一个版本）")
        fail_head.setObjectName("hint")
        layout.addWidget(fail_head)

        self._table = QTableWidget(0, 2)
        self._table.setHorizontalHeaderLabels(["歌曲", "原因"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.setColumnWidth(0, 260)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setWordWrap(False)
        self._table.doubleClicked.connect(lambda _i: self._manual_fix())
        layout.addWidget(self._table, 2)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self._btn_manual = QPushButton("手动搜索选中项")
        self._btn_manual.setEnabled(False)
        self._btn_manual.clicked.connect(self._manual_fix)
        self._btn_open = QPushButton("打开所在文件夹")
        self._btn_open.setEnabled(False)
        self._btn_open.clicked.connect(self._open_folder)
        self._btn_cancel = QPushButton("取消")
        self._btn_cancel.clicked.connect(self._cancel)
        self._btn_close = QPushButton("关闭")
        self._btn_close.setObjectName("primary")
        self._btn_close.clicked.connect(self.close)
        bottom.addWidget(self._btn_manual)
        bottom.addWidget(self._btn_open)
        bottom.addStretch()
        bottom.addWidget(self._btn_cancel)
        bottom.addWidget(self._btn_close)
        layout.addLayout(bottom)

        self._table.itemSelectionChanged.connect(
            lambda: (self._btn_manual.setEnabled(bool(self._current_failure())),
                     self._btn_open.setEnabled(bool(self._current_failure())))
        )

    # ── 启动 / 取消 ──

    def start(self):
        if self._running or not self._songs:
            return
        self._running = True
        self._ok = 0
        self._failures = []
        self._log.clear()
        self._table.setRowCount(0)
        self._btn_cancel.setEnabled(True)
        self._bar.setRange(0, len(self._songs))
        self._bar.setValue(0)
        self._status.setText(f"开始处理 {len(self._songs)} 首…")

        self._worker = lf.BatchLyricWorker(self._songs, self._min_score)
        self._worker.progress.connect(self._on_progress)
        self._worker.item_done.connect(self._on_item)
        self._worker.finished_all.connect(self._on_finished)
        self._worker.start()

    def _cancel(self):
        if self._worker is not None:
            self._worker.cancel()
            self._btn_cancel.setEnabled(False)
            self._status.setText("正在停止…已完成的歌词都保留。")

    # ── 回调 ──

    def _on_progress(self, index, total, title):
        self._bar.setMaximum(max(1, total))
        self._bar.setValue(index)
        self._status.setText(f"正在处理 {index}/{total}：{title}（已补 {self._ok} 首）")

    def _on_item(self, path, ok, message):
        name = os.path.splitext(os.path.basename(path))[0] if path else "?"
        if ok:
            self._ok += 1
            self._log.appendPlainText(f"✅ {name} → {message}")
            self.lyric_updated.emit(path)
        else:
            self._log.appendPlainText(f"❌ {name} → {message}")
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._table.setItem(row, 0, QTableWidgetItem(name))
            self._table.setItem(row, 1, QTableWidgetItem(message))
            self._table.item(row, 0).setData(Qt.ItemDataRole.UserRole, path)
            self._failures.append({"path": path, "title": name, "reason": message})
        self._log.verticalScrollBar().setValue(self._log.verticalScrollBar().maximum())

    def _on_finished(self, ok_count, fail_count, failures):
        self._running = False
        self._btn_cancel.setEnabled(False)
        total = len(self._songs)
        skipped = max(0, total - ok_count - fail_count)
        self._status.setText(
            f"完成：补全 {ok_count} 首，失败 {fail_count} 首"
            + (f"，跳过 {skipped} 首（期间已存在歌词或已取消）" if skipped else "")
            + "。失败项可双击打开手动搜索，或在歌词窗口右键「搜索 / 更换歌词」。"
        )
        self._bar.setValue(self._bar.maximum())

    # ── 失败项处理 ──

    def _current_failure(self):
        row = self._table.currentRow()
        if 0 <= row < self._table.rowCount():
            item = self._table.item(row, 0)
            path = item.data(Qt.ItemDataRole.UserRole) if item else ""
            if path:
                return {"path": path, "title": item.text()}
        return None

    def _manual_fix(self):
        target = self._current_failure()
        if not target:
            return
        from ui.lyric_dialog import LyricDialog

        path = target["path"]
        artist = ""
        for s in self._songs:
            if s.get("path") == path:
                artist = s.get("artist") or ""
                break
        dlg = LyricDialog(self, path, target["title"], artist)
        if dlg.exec() and dlg.saved_path:
            self.lyric_updated.emit(path)
            row = self._table.currentRow()
            if row >= 0:
                self._table.removeRow(row)
            self._log.appendPlainText(f"✅ {target['title']} → 手动补全 {os.path.basename(dlg.saved_path)}")

    def _open_folder(self):
        target = self._current_failure()
        if not target:
            return
        folder = os.path.dirname(target["path"])
        if os.path.isdir(folder):
            os.startfile(folder)  # noqa: S606 - Windows 资源管理器

    def closeEvent(self, event):
        if self._running and self._worker is not None:
            answer = QMessageBox.question(
                self, "仍在处理",
                "批量补齐还在进行，关闭会停止后续歌曲（已下载的歌词不会丢）。确定关闭？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._worker.cancel()
            self._worker.wait(3000)
        super().closeEvent(event)
