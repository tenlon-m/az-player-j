import os

from PySide6.QtCore import QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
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
from core.library import read_cover, scan_directory

_COVER_CACHE = {}
_FOLDER_COVER_CACHE = {}
_COVER_SIZE = 32
_FOLDER_NAMES = ("cover", "folder", "front", "album", "专辑封面", "封面")


def _folder_cover(folder):
    """同目录下的 cover.jpg / folder.png 之类，作为无内嵌封面时的兜底。"""
    if folder in _FOLDER_COVER_CACHE:
        return _FOLDER_COVER_CACHE[folder]
    data = None
    try:
        names = {}
        for f in os.listdir(folder):
            names[os.path.splitext(f)[0].lower()] = f
        for base in _FOLDER_NAMES:
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                hit = names.get(base + ext)
                if hit:
                    with open(os.path.join(folder, hit), "rb") as fh:
                        data = fh.read()
                    break
            if data:
                break
    except OSError:
        data = None
    if len(_FOLDER_COVER_CACHE) > 400:
        _FOLDER_COVER_CACHE.clear()
    _FOLDER_COVER_CACHE[folder] = data
    return data


def _placeholder_pixmap():
    """没有封面时画一个淡色音符占位，避免整列空白。"""
    pm = QPixmap(_COVER_SIZE, _COVER_SIZE)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(120, 132, 148, 40))
    painter.drawRoundedRect(1, 1, _COVER_SIZE - 2, _COVER_SIZE - 2, 5, 5)
    # 画一个几何音符（不依赖字体字形，任何环境都能显示）
    note = QColor(96, 108, 124, 200)
    painter.setBrush(note)
    s = _COVER_SIZE / 32.0
    painter.drawEllipse(QRectF(9 * s, 19 * s, 8 * s, 6 * s))
    painter.drawRect(QRectF(16 * s, 9 * s, 1.8 * s, 11 * s))
    painter.drawRect(QRectF(17.4 * s, 8.5 * s, 5 * s, 1.8 * s))
    painter.end()
    return pm


def _cover_pixmap(path):
    """读取并缩放封面（内嵌 → 同目录图片 → 占位），结果按路径缓存。"""
    if path in _COVER_CACHE:
        return _COVER_CACHE[path]
    pm = None
    if Config.get("library_cover", True):
        data = read_cover(path)
        if not data:
            data = _folder_cover(os.path.dirname(path))
        if data:
            img = QImage.fromData(data)
            if not img.isNull():
                pm = QPixmap.fromImage(
                    img.scaled(
                        _COVER_SIZE,
                        _COVER_SIZE,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        if pm is None:
            pm = _placeholder_pixmap()
    if len(_COVER_CACHE) > 800:
        _COVER_CACHE.clear()
    _COVER_CACHE[path] = pm
    return pm


class _ScanThread(QThread):
    finished = Signal(list)

    def __init__(self, directory, cache=None):
        super().__init__()
        self._dir = directory
        self._cache = cache or {}

    def run(self):
        self.finished.emit(scan_directory(self._dir, cache=self._cache))


class LibraryWindow(QWidget):
    play_requested = Signal(str, list, int)
    batch_lyric_requested = Signal()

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
        self._cover_queue = []
        self._cover_timer = QTimer(self)
        self._cover_timer.setInterval(30)
        self._cover_timer.timeout.connect(self._fill_covers)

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

        # 分组 / 筛选行
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(QLabel("分组"))
        self._group = QComboBox()
        self._group.addItem("不分组", "none")
        self._group.addItem("按歌手", "artist")
        self._group.addItem("按专辑", "album")
        idx = self._group.findData(Config.get("library_group", "none"))
        self._group.setCurrentIndex(max(0, idx))
        self._group.setToolTip("按歌手 / 专辑把歌曲聚在一起显示（同组交替底色）")
        self._group.currentIndexChanged.connect(self._on_group_changed)
        bar.addWidget(self._group)

        bar.addWidget(QLabel("歌手"))
        self._artist_filter = QComboBox()
        self._artist_filter.setMinimumWidth(120)
        self._artist_filter.setToolTip("只看某个歌手的歌")
        self._artist_filter.currentIndexChanged.connect(self._apply_filter)
        bar.addWidget(self._artist_filter)

        bar.addWidget(QLabel("专辑"))
        self._album_filter = QComboBox()
        self._album_filter.setMinimumWidth(120)
        self._album_filter.setToolTip("只看某张专辑的歌")
        self._album_filter.currentIndexChanged.connect(self._apply_filter)
        bar.addWidget(self._album_filter)
        bar.addStretch()
        self._cover_cb = QPushButton("封面")
        self._cover_cb.setCheckable(True)
        self._cover_cb.setChecked(bool(Config.get("library_cover", True)))
        self._cover_cb.setToolTip("显示 / 隐藏内嵌封面缩略图")
        self._cover_cb.clicked.connect(self._toggle_cover)
        bar.addWidget(self._cover_cb)
        layout.addLayout(bar)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(["", "封面", "歌曲", "歌手", "专辑", "时长"])
        self._table.verticalHeader().setDefaultSectionSize(38)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        # 歌曲列可拖动调宽（Interactive），歌手/专辑占剩余空间（Stretch）
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setColumnWidth(0, 34)
        self._table.setColumnWidth(1, 44)
        self._table.setColumnWidth(2, self._title_width())
        header.setSectionsClickable(False)
        header.setToolTip("拖动「歌曲」列头上的分隔线可左右调节宽度，双击分隔线可自适应内容")
        header.sectionResized.connect(self._on_section_resized)
        self._table.setIconSize(QSize(_COVER_SIZE, _COVER_SIZE))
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
        self._refresh_choices()
        self._apply_filter()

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
        cache = {s["path"]: s for s in self._songs}
        self._thread = _ScanThread(d, cache)
        self._thread.finished.connect(self._on_scan_done)
        self._thread.start()

    def _on_scan_done(self, songs):
        ignored = set(Config.get("library_ignored", []))
        # 全量重建：自动剔除已删除的文件与屏蔽名单，避免"删了又回来"
        self._songs = [s for s in songs if s["path"] not in ignored]
        Config.set("library_songs", self._songs)
        self._btn_scan.setEnabled(True)
        self._checked &= {s["path"] for s in self._songs}
        self._refresh_choices()
        self._apply_filter()

    # ─── 分组 / 筛选 / 封面 ───

    def _title_width(self):
        """歌曲列宽度（记住用户拖动后的值）。"""
        try:
            w = int(Config.get("library_title_width", 280) or 280)
        except (TypeError, ValueError):
            w = 280
        return max(120, w)

    def _on_section_resized(self, index, _old, new):
        # 只记歌曲列（歌手/专辑是 Stretch，会随窗口变化，不记录）
        if index == 2 and new > 0:
            Config.set("library_title_width", int(new))

    def _fit_title_column(self):
        """歌曲列按当前内容自适应（不超过 520px）。"""
        self._table.resizeColumnToContents(2)
        if self._table.columnWidth(2) > 520:
            self._table.setColumnWidth(2, 520)
        Config.set("library_title_width", self._table.columnWidth(2))

    def _reset_title_column(self):
        self._table.setColumnWidth(2, 280)
        Config.set("library_title_width", 280)

    def _refresh_choices(self):
        for combo, field in (
            (self._artist_filter, "artist"),
            (self._album_filter, "album"),
        ):
            cur = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("全部")
            vals = sorted({(s.get(field) or "").strip() for s in self._songs} - {""})
            combo.addItems(vals)
            if cur and cur in vals:
                combo.setCurrentIndex(combo.findText(cur))
            combo.blockSignals(False)

    def _on_group_changed(self, _idx):
        Config.set("library_group", self._group.currentData() or "none")
        self._apply_filter()

    def _toggle_cover(self):
        on = self._cover_cb.isChecked()
        Config.set("library_cover", on)
        _COVER_CACHE.clear()
        self._cover_cb.setText("封面" if on else "封面(关)")
        self._apply_filter()

    def _group_of(self, song):
        group = Config.get("library_group", "none")
        if group == "artist":
            return song.get("artist") or "未知歌手"
        if group == "album":
            return song.get("album") or "未知专辑"
        return ""

    def _ordered(self, songs):
        """按当前分组方式排序；不分组时按歌手+标题。"""
        group = Config.get("library_group", "none")
        if group == "album":
            return sorted(
                songs,
                key=lambda s: (
                    s.get("album") or "未知专辑",
                    s.get("artist") or "",
                    s.get("title") or "",
                ),
            )
        return sorted(
            songs,
            key=lambda s: (
                s.get("artist") or "未知歌手",
                s.get("album") or "",
                s.get("title") or "",
            ),
        )

    def _populate(self, songs):
        self._cover_timer.stop()
        self._cover_queue = []
        songs = self._ordered(songs)
        self._visible = songs
        self._populating = True
        self._table.setRowCount(len(songs))
        group_mode = Config.get("library_group", "none") != "none"
        band_on = False
        last_group = None
        # 相邻两组交替底色（浅色表格上也柔和可辨）
        band_colors = (QColor(232, 243, 236), QColor(246, 246, 250))
        for i, s in enumerate(songs):
            g = self._group_of(s)
            if group_mode and g != last_group:
                band_on = not band_on
                last_group = g
            bg = band_colors[0 if band_on else 1] if group_mode else None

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

            cover = QTableWidgetItem("")
            cover.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self._table.setItem(i, 1, cover)

            self._table.setItem(i, 2, QTableWidgetItem(s.get("title", "")))
            self._table.setItem(i, 3, QTableWidgetItem(s.get("artist", "")))
            self._table.setItem(i, 4, QTableWidgetItem(s.get("album", "")))
            ms = s.get("duration", 0)
            dur = QTableWidgetItem(f"{ms // 60000}:{(ms % 60000) // 1000:02d}")
            dur.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self._table.setItem(i, 5, dur)

            if bg is not None:
                for col in range(6):
                    item = self._table.item(i, col)
                    if item is not None:
                        item.setData(Qt.ItemDataRole.UserRole + 1, QColor(bg))
                        item.setBackground(QBrush(bg))
        self._populating = False
        self._apply_current()
        self._refresh_count()
        self._update_buttons()
        # 封面分批加载，避免几百首卡住界面
        if Config.get("library_cover", True):
            self._cover_queue = [(i, s["path"]) for i, s in enumerate(songs)]
            if self._cover_queue:
                self._cover_timer.start()

    def _fill_covers(self):
        for _ in range(8):
            if not self._cover_queue:
                self._cover_timer.stop()
                return
            row, path = self._cover_queue.pop(0)
            if row >= self._table.rowCount():
                continue
            item = self._table.item(row, 1)
            if item is None:
                continue
            pm = _cover_pixmap(path)
            if pm is not None:
                item.setIcon(QIcon(pm))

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
            for col in range(6):
                item = self._table.item(i, col)
                if item is None:
                    continue
                font = item.font()
                if is_cur:
                    item.setBackground(QBrush(hl_bg))
                    font.setBold(col in (2, 3))
                    item.setForeground(QBrush(hl_fg) if col else QBrush())
                else:
                    saved = item.data(Qt.ItemDataRole.UserRole + 1)
                    item.setBackground(QBrush(saved) if isinstance(saved, QColor) else QBrush())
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
        if self._populating:
            return
        kw = self._filter.text().strip().lower()
        artist = self._artist_filter.currentText() if hasattr(self, "_artist_filter") else "全部"
        album = self._album_filter.currentText() if hasattr(self, "_album_filter") else "全部"
        songs = self._songs
        if artist and artist != "全部":
            songs = [s for s in songs if (s.get("artist") or "") == artist]
        if album and album != "全部":
            songs = [s for s in songs if (s.get("album") or "") == album]
        if kw:
            songs = [
                s
                for s in songs
                if kw in s.get("title", "").lower()
                or kw in s.get("artist", "").lower()
                or kw in s.get("album", "").lower()
            ]
        self._populate(songs)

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
        self._refresh_choices()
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
        self._refresh_choices()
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
        act_batch = menu.addAction("🎤 批量补齐缺失歌词…")
        act_batch.triggered.connect(self.batch_lyric_requested.emit)
        menu.addSeparator()
        m_col = menu.addMenu("列宽")
        m_col.addAction("歌曲列自适应内容", self._fit_title_column)
        m_col.addAction("歌曲列恢复默认宽度", self._reset_title_column)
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
