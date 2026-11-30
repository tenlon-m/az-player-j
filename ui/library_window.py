import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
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
        self.resize(760, 520)
        self._songs = []
        self._visible = []
        self._checked = set()      # 按 path 记录勾选，切换过滤后不丢
        self._thread = None
        self._populating = False
        self._current_path = ""     # 正在播放的歌曲路径，用于高亮/定位

        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        self._dir_label = QLabel(Config.get("library_dir"))
        self._dir_label.setToolTip(Config.get("library_dir"))
        self._btn_dir = QPushButton("选择文件夹")
        self._btn_dir.setToolTip("选择曲库所在文件夹")
        self._btn_dir.clicked.connect(self._choose_dir)
        self._btn_scan = QPushButton("扫描")
        self._btn_scan.setToolTip("扫描曲库目录：新增新歌，同时剔除已失效的记录")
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

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["", "歌曲", "歌手", "时长"])
        self._table.setColumnWidth(0, 34)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.doubleClicked.connect(self._on_play)
        self._table.itemChanged.connect(self._on_item_changed)
        self._table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._show_menu)
        self._table.setToolTip("勾选可批量操作，双击播放；右键可删除")
        layout.addWidget(self._table)

        bottom = QHBoxLayout()
        self._cb_all = QPushButton("全选")
        self._cb_all.setCheckable(True)
        self._cb_all.setToolTip("勾选/取消当前列表中的全部歌曲")
        self._cb_all.clicked.connect(self._toggle_all)
        self._btn_play = QPushButton("播放选中")
        self._btn_play.setToolTip("从选中歌曲开始，整个曲库进入播放列表")
        self._btn_play.clicked.connect(self._on_play)
        self._btn_play_all = QPushButton("播放全部")
        self._btn_play_all.setToolTip("播放全部歌曲（按当前播放模式）")
        self._btn_play_all.clicked.connect(self._on_play_all)
        self._btn_locate = QPushButton("定位当前")
        self._btn_locate.setToolTip("滚动到正在播放的歌曲并高亮它")
        self._btn_locate.setEnabled(False)
        self._btn_locate.clicked.connect(self._locate_current)
        self._btn_delete = QPushButton("删除选中")
        self._btn_delete.setToolTip("批量移出曲库，或同时删除磁盘文件")
        self._btn_delete.clicked.connect(self._on_delete)
        self._btn_clear = QPushButton("清空曲库")
        self._btn_clear.setToolTip("清空曲库列表；可选择同时屏蔽，避免扫描后又被加回来")
        self._btn_clear.clicked.connect(self._on_clear)
        self._count_label = QLabel("")
        bottom.addWidget(self._cb_all)
        bottom.addWidget(self._btn_play)
        bottom.addWidget(self._btn_play_all)
        bottom.addWidget(self._btn_locate)
        bottom.addWidget(self._btn_delete)
        bottom.addWidget(self._btn_clear)
        bottom.addStretch()
        bottom.addWidget(self._count_label)
        layout.addLayout(bottom)

        saved = Config.get("library_songs", [])
        if saved:
            self._songs = list(saved)
            self._populate(self._songs)

        # 表格有焦点时也能用 Delete 删除、Esc 关闭
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self, activated=self._on_delete)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.close)

    # ─── 基础操作 ───

    def _choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择曲库文件夹", Config.get("library_dir"))
        if d:
            Config.set("library_dir", d)
            self._dir_label.setText(d)
            self._dir_label.setToolTip(d)

    def _scan(self):
        d = Config.get("library_dir")
        if not d or not os.path.isdir(d):
            QMessageBox.warning(self, "扫描", f"曲库目录不存在：\n{d or '(未设置)'}")
            return
        self._btn_scan.setEnabled(False)
        self._thread = _ScanThread(d)
        self._thread.finished.connect(self._on_scan_done)
        self._thread.start()

    def _on_scan_done(self, songs):
        ignored = set(Config.get("library_ignored", []))
        # 全量重建：自动剔除已删除的文件与屏蔽名单，避免"删了又回来"
        self._songs = [s for s in songs if s["path"] not in ignored]
        self._songs.sort(key=lambda s: (s.get("artist", ""), s.get("title", "")))
        Config.set("library_songs", self._songs)
        self._btn_scan.setEnabled(True)
        self._checked &= {s["path"] for s in self._songs}
        self._apply_filter()

    def _populate(self, songs):
        self._visible = songs
        self._populating = True
        self._table.setRowCount(len(songs))
        for i, s in enumerate(songs):
            cb = QTableWidgetItem("")
            cb.setFlags(
                Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
            )
            cb.setCheckState(
                Qt.CheckState.Checked if s["path"] in self._checked else Qt.CheckState.Unchecked
            )
            self._table.setItem(i, 0, cb)
            self._table.setItem(i, 1, QTableWidgetItem(s.get("title", "")))
            self._table.setItem(i, 2, QTableWidgetItem(s.get("artist", "")))
            ms = s.get("duration", 0)
            dur = QTableWidgetItem(f"{ms // 60000}:{(ms % 60000) // 1000:02d}")
            dur.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self._table.setItem(i, 3, dur)
        self._populating = False
        self._apply_current()
        self._refresh_count()
        self._update_buttons()

    # ─── 当前播放定位 ───

    def set_current(self, path):
        """记录正在播放的歌曲路径并刷新高亮（由主窗口在换歌时调用）。"""
        self._current_path = path or ""
        self._apply_current()

    def _current_row(self):
        if not self._current_path:
            return -1
        for i, s in enumerate(self._visible):
            if s["path"] == self._current_path:
                return i
        return -1

    def _apply_current(self):
        """把当前播放行标成亮色加粗，其余行恢复默认。"""
        if self._table is None:
            return
        row = self._current_row()
        was = self._populating
        self._populating = True
        hl_bg = QColor(28, 105, 145)
        hl_fg = QColor(255, 255, 255)
        for i in range(self._table.rowCount()):
            is_cur = i == row
            for col in range(4):
                item = self._table.item(i, col)
                if item is None:
                    continue
                font = item.font()
                if is_cur:
                    item.setBackground(QBrush(hl_bg))
                    font.setBold(col in (1, 2))
                    item.setForeground(QBrush(hl_fg) if col else QBrush())
                else:
                    item.setBackground(QBrush())
                    font.setBold(False)
                    item.setForeground(QBrush())
                item.setFont(font)
        self._populating = was
        if hasattr(self, "_btn_locate"):
            self._btn_locate.setEnabled(row >= 0)

    def _locate_current(self):
        row = self._current_row()
        if row < 0 and self._filter.text().strip():
            self._filter.clear()  # 被过滤条件挡住时先清过滤
            row = self._current_row()
        if row < 0:
            QMessageBox.information(self, "定位当前", "当前播放的歌曲不在曲库里（可能来自搜索下载或已移出曲库）。")
            return
        self._table.selectRow(row)
        item = self._table.item(row, 1)
        if item is not None:
            self._table.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_current()
        row = self._current_row()
        item = self._table.item(row, 1) if row >= 0 else None
        if item is not None:
            self._table.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _refresh_count(self):
        total = len(self._songs)
        shown = len(self._visible)
        text = f"共 {total} 首" if shown == total else f"{shown}/{total} 首"
        self._count_label.setText(text)

    def _update_buttons(self):
        n = len(self._checked)
        self._btn_delete.setText(f"删除选中({n})" if n else "删除选中")
        self._btn_delete.setEnabled(bool(n))
        has_songs = bool(self._songs)
        self._btn_clear.setEnabled(has_songs)
        self._btn_play_all.setEnabled(bool(self._visible))
        self._cb_all.setEnabled(bool(self._visible))
        if not self._visible:
            self._cb_all.setChecked(False)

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

    # ─── 勾选 ───

    def _on_item_changed(self, item):
        if self._populating or item.column() != 0:
            return
        row = item.row()
        if not (0 <= row < len(self._visible)):
            return
        path = self._visible[row]["path"]
        if item.checkState() == Qt.CheckState.Checked:
            self._checked.add(path)
        else:
            self._checked.discard(path)
        self._update_buttons()

    def _toggle_all(self):
        check = self._cb_all.isChecked()
        self._populating = True
        for i in range(self._table.rowCount()):
            item = self._table.item(i, 0)
            if item is None:
                continue
            item.setCheckState(Qt.CheckState.Checked if check else Qt.CheckState.Unchecked)
            if 0 <= i < len(self._visible):
                if check:
                    self._checked.add(self._visible[i]["path"])
                else:
                    self._checked.discard(self._visible[i]["path"])
        self._populating = False
        self._update_buttons()

    def _target_paths(self):
        """优先用勾选；没有勾选时用当前选中的行。"""
        if self._checked:
            return [p for p in (s["path"] for s in self._songs) if p in self._checked]
        rows = sorted({idx.row() for idx in self._table.selectedIndexes()})
        return [self._visible[r]["path"] for r in rows if 0 <= r < len(self._visible)]

    # ─── 删除 / 清空 ───

    def _on_delete(self):
        paths = self._target_paths()
        if not paths:
            QMessageBox.information(self, "删除", "请先勾选或选中要删除的歌曲。")
            return
        box = QMessageBox(self)
        box.setWindowTitle("删除歌曲")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"已选择 {len(paths)} 首，请选择处理方式：")
        box.setInformativeText("“移出曲库”只删记录，不影响磁盘文件；\n“删除文件”会永久删除本地音频（含同名 .lrc）。")
        btn_remove = box.addButton("移出曲库", QMessageBox.ButtonRole.AcceptRole)
        btn_purge = box.addButton("删除文件", QMessageBox.ButtonRole.DestructiveRole)
        btn_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(btn_remove)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_cancel or clicked is None:
            return
        if clicked is btn_purge:
            confirm = QMessageBox.question(
                self, "确认删除文件",
                f"将永久删除 {len(paths)} 个本地音频文件，无法恢复。确定继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return
            removed, failed = self._remove_from_library(paths, delete_files=True)
        else:
            removed, failed = self._remove_from_library(paths, delete_files=False)

        msg = f"已处理 {removed} 首。"
        if failed:
            msg += f"\n{len(failed)} 首删除文件失败（已移出曲库）：\n" + "\n".join(failed[:5])
        QMessageBox.information(self, "删除完成", msg)

    def _remove_from_library(self, paths, delete_files=False):
        """把指定路径移出曲库（可选删文件）。返回 (处理条数, 删文件失败信息)。"""
        paths = list(dict.fromkeys(paths))
        ignored = set(Config.get("library_ignored", []))
        failed = []
        for p in paths:
            if delete_files:
                try:
                    if os.path.exists(p):
                        os.remove(p)
                    lrc = os.path.splitext(p)[0] + ".lrc"
                    if os.path.exists(lrc):
                        os.remove(lrc)
                except OSError as e:
                    # 删不掉就加进屏蔽名单，避免下次扫描又冒出来
                    failed.append(f"{os.path.basename(p)}：{e}")
                    ignored.add(p)
            else:
                ignored.add(p)

        keep = set(paths)
        removed = len([s for s in self._songs if s["path"] in keep])
        self._songs = [s for s in self._songs if s["path"] not in keep]
        self._checked -= keep
        Config.set("library_songs", self._songs)
        Config.set("library_ignored", sorted(ignored))
        self._apply_filter()
        return removed, failed

    def _on_clear(self):
        if not self._songs:
            return
        box = QMessageBox(self)
        box.setWindowTitle("清空曲库")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"曲库当前有 {len(self._songs)} 首，清空后列表为空。")
        box.setInformativeText("“仅清空列表”：磁盘文件保留，下次扫描会重新加入；\n“清空并屏蔽”：把这些歌加入屏蔽名单，扫描不再加回。")
        btn_list = box.addButton("仅清空列表", QMessageBox.ButtonRole.AcceptRole)
        btn_shield = box.addButton("清空并屏蔽", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_list:
            self._clear_library(shield=False)
        elif clicked is btn_shield:
            self._clear_library(shield=True)

    def _clear_library(self, shield=False):
        if shield:
            ignored = set(Config.get("library_ignored", []))
            ignored.update(s["path"] for s in self._songs)
            Config.set("library_ignored", sorted(ignored))
        self._songs = []
        self._checked.clear()
        Config.set("library_songs", [])
        self._apply_filter()

    # ─── 播放 / 菜单 ───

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

    def _show_menu(self, pos):
        row = self._table.rowAt(pos.y())
        if row >= 0:
            self._table.selectRow(row)
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #1e1e2e; color: #cdd6f4; border: 1px solid #45475a; } "
            "QMenu::item:selected { background: #45475a; }"
        )
        act_play = menu.addAction("▶ 播放")
        act_play.triggered.connect(self._on_play)
        menu.addSeparator()
        act_remove = menu.addAction("移出曲库（保留文件）")
        act_remove.triggered.connect(self._delete_remove_only)
        act_purge = menu.addAction("删除文件并从曲库移除")
        act_purge.triggered.connect(self._delete_with_files)
        menu.addSeparator()
        act_open = menu.addAction("打开所在文件夹")
        act_open.triggered.connect(self._open_folder)
        menu.exec(self._table.viewport().mapToGlobal(pos))

    def _open_folder(self):
        row = self._table.currentRow()
        if not (0 <= row < len(self._visible)):
            return
        path = self._visible[row]["path"]
        folder = os.path.dirname(path)
        if os.path.isdir(folder):
            os.startfile(folder)  # noqa: S606 - Windows 资源管理器

    def _delete_remove_only(self):
        paths = self._target_paths()
        if paths:
            removed, failed = self._remove_from_library(paths, delete_files=False)
            if failed:
                QMessageBox.warning(self, "删除", "\n".join(failed[:5]))

    def _delete_with_files(self):
        paths = self._target_paths()
        if not paths:
            return
        confirm = QMessageBox.question(
            self, "确认删除文件",
            f"将永久删除 {len(paths)} 个本地音频文件（含同名 .lrc），无法恢复。确定继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        removed, failed = self._remove_from_library(paths, delete_files=True)
        msg = f"已删除 {removed} 首。"
        if failed:
            msg += f"\n{len(failed)} 首删除失败（已移出曲库）：\n" + "\n".join(failed[:5])
        QMessageBox.information(self, "删除完成", msg)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() == Qt.Key.Key_Delete:
            self._on_delete()
        else:
            super().keyPressEvent(event)
