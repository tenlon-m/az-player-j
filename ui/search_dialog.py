import threading

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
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
from core.search import available_platforms, parse_qishui_track_id, platform_name, search_platform
from core.downloader import download_song
from ui.qishui_dialog import QishuiDialog
from ui.source_dialog import SourceDialog


class _SearchThread(QThread):
    finished = Signal(list, str)

    def __init__(self, platform, keyword):
        super().__init__()
        self._platform = platform
        self._keyword = keyword

    def run(self):
        songs, err = search_platform(self._platform, self._keyword)
        self.finished.emit(songs, err)


class _BatchDownloadThread(QThread):
    progress = Signal(int, int, str)
    done = Signal(int, int, list)

    def __init__(self, items, save_dir=None, workers=3):
        super().__init__()
        self._items = items
        self._save_dir = save_dir
        self._workers = max(1, int(workers or 3))

    def run(self):
        """并发下载：默认 3 路同时跑，进度按"已完成/总数"回报。"""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        total = len(self._items)
        ok = 0
        failures = []
        finished = 0
        lock = threading.Lock()

        def one(item):
            return item, download_song(item, save_dir=self._save_dir)

        with ThreadPoolExecutor(max_workers=self._workers, thread_name_prefix="dl") as pool:
            futures = [pool.submit(one, it) for it in self._items]
            for fut in as_completed(futures):
                try:
                    item, (path, reason) = fut.result()
                except Exception as e:  # 单首异常不影响其余
                    item, path, reason = {}, "", f"下载异常：{e}"
                with lock:
                    finished += 1
                    if path:
                        ok += 1
                    else:
                        failures.append(f"{item.get('title', '')}：{reason}")
                    self.progress.emit(finished, total, item.get("title", ""))
        self.done.emit(ok, total, failures)


class SearchDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("搜索下载")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.Window)
        self.resize(680, 460)
        self.results = []
        self._thread = None
        self._dl_thread = None
        self._populating_cols = True
        self._cols_manual = bool(Config.get("search_cols_manual", False))

        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        self._platform = QComboBox()
        self._fill_platforms()
        self._platform.currentIndexChanged.connect(lambda _=0: self._on_platform_changed())
        self._keyword = QLineEdit()
        self._keyword.setPlaceholderText("输入歌曲名或歌手名...")
        self._keyword.returnPressed.connect(self._do_search)
        self._btn_search = QPushButton("搜索")
        self._btn_search.setToolTip("按关键字搜索歌曲（回车也可触发）")
        self._btn_search.clicked.connect(self._do_search)
        self._btn_cred = QPushButton("凭证")
        self._btn_cred.setToolTip("汽水音乐登录凭证（sessionid / Cookie）")
        self._btn_cred.clicked.connect(self._open_cred)
        self._btn_cred.setVisible(False)
        self._btn_sources = QPushButton("音源")
        self._btn_sources.setToolTip("音源管理：启用平台、测试可用性、更新接口规则")
        self._btn_sources.clicked.connect(self._open_sources)
        top.addWidget(self._platform)
        top.addWidget(self._keyword, 1)
        top.addWidget(self._btn_search)
        top.addWidget(self._btn_cred)
        top.addWidget(self._btn_sources)
        layout.addLayout(top)

        self._status = QLabel("准备就绪")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        mid = QHBoxLayout()
        self._cb_all = QCheckBox("全选/反选")
        self._cb_all.stateChanged.connect(self._toggle_all)
        self._btn_link = QPushButton("链接下载")
        self._btn_link.setToolTip("粘贴汽水分享链接或 track_id 直接下载（搜索被风控时的兜底）")
        self._btn_link.clicked.connect(self._download_from_link)
        mid.addWidget(self._cb_all)
        mid.addStretch()
        mid.addWidget(self._btn_link)
        layout.addLayout(mid)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(["", "歌曲", "歌手", "专辑", "平台", "可下载"])
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(0, 30)
        # 歌曲 / 歌手 / 专辑：可拖动调宽（Interactive），宽度记住；内容超长时自动出横向滚动条
        for col, default in ((1, 240), (2, 120), (3, 150)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self._table.setColumnWidth(col, self._col_width(col, default))
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self._table.setColumnWidth(4, 70)
        self._table.setColumnWidth(5, 70)
        header.setSectionsClickable(False)
        header.setToolTip("拖动列头分隔线可左右调整列宽，双击分隔线自适应内容")
        header.sectionResized.connect(self._on_col_resized)
        self._table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._table.setWordWrap(False)
        self._table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._populating_cols = False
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
        self._on_platform_changed()

    # ─── 列宽 ───

    _COL_KEYS = {1: "search_col_title", 2: "search_col_artist", 3: "search_col_album"}

    def _col_width(self, col, default):
        try:
            return max(60, int(Config.get(self._COL_KEYS[col], default)))
        except (TypeError, ValueError):
            return default

    def _on_col_resized(self, col, _old, new):
        """用户拖动列宽时记住（程序自动定宽时忽略）。"""
        if self._populating_cols or col not in self._COL_KEYS or new <= 0:
            return
        Config.set(self._COL_KEYS[col], int(new))
        Config.set("search_cols_manual", True)
        self._cols_manual = True

    def _autofit_columns(self):
        """按内容自动定宽（用户手动调过列宽后不再自动改）。"""
        if self._cols_manual or self._table.rowCount() == 0:
            return
        fm = self._table.fontMetrics()
        self._populating_cols = True
        # 「平台 / 可下载」按内容收紧，并预留单元格内边距，避免被挤成省略号
        for col, floor in ((4, 74), (5, 74)):
            self._table.setColumnWidth(col, max(floor, self._table.sizeHintForColumn(col) + 26))
        # 再把这几列占用的宽度预留出来，剩下的给「歌曲 / 歌手 / 专辑」
        reserved = self._table.columnWidth(0) + self._table.columnWidth(4) + self._table.columnWidth(5)
        avail = max(320, self._table.viewport().width() - reserved - 16)
        need = {}
        for col, cap in ((1, 420), (2, 200), (3, 260)):
            width = 0
            for row in range(self._table.rowCount()):
                item = self._table.item(row, col)
                if item is not None:
                    width = max(width, fm.horizontalAdvance(item.text()))
            need[col] = min(cap, max(90, width + 28))
        total = sum(need.values())
        if total < avail:
            # 内容比窗口窄：剩余宽度补给「专辑」列，避免右侧留白
            need[3] += avail - total
        elif total > avail:
            # 略超窗口时优先压缩标题类列，尽量不立刻出滚动条；压到下限仍不够才滚动
            floors = {1: 170, 2: 80, 3: 100}
            over = total - avail
            for col in (1, 3, 2):
                cut = min(max(0, need[col] - floors[col]), over)
                need[col] -= cut
                over -= cut
                if over <= 0:
                    break
        for col, width in need.items():
            self._table.setColumnWidth(col, width)
        self._populating_cols = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "_table", None) is not None and not self._cols_manual:
            self._autofit_columns()

    # ─── 搜索 ───

    def _fill_platforms(self):
        current = self._platform.currentData() or Config.get("last_platform") or "netease"
        self._platform.blockSignals(True)
        self._platform.clear()
        for key, name in available_platforms():
            self._platform.addItem(name, key)
        idx = self._platform.findData(current)
        self._platform.setCurrentIndex(idx if idx >= 0 else 0)
        self._platform.blockSignals(False)

    def _open_sources(self):
        dlg = SourceDialog(self)
        dlg.exec()
        if dlg.changed():
            self._fill_platforms()
            self._on_platform_changed()
            self._status.setText("音源设置已更新")

    def _on_platform_changed(self):
        key = self._platform.currentData()
        if key:
            Config.set("last_platform", key)
        is_qishui = key == "qishui"
        is_qq = key == "qq"
        self._btn_cred.setVisible(is_qishui or is_qq)
        self._btn_cred.setText("QQ 凭证" if is_qq else "凭证")
        self._btn_cred.setToolTip(
            "QQ 音乐登录凭证（uin + qm_keyst 的 Cookie）"
            if is_qq
            else "汽水音乐登录凭证（sessionid / Cookie）"
        )
        self._btn_link.setVisible(is_qishui)
        if is_qishui and not (Config.get("qishui_sessionid") or "").strip():
            self._status.setText(
                "提示：汽水搜索需要登录凭证，点右侧「凭证」填写 sessionid；"
                "若接口仍空响应，可用「链接下载」直接粘分享链接。"
            )
        if is_qq and not (Config.get("qq_cookie") or "").strip():
            self._status.setText(
                "提示：QQ 音乐搜索不需要登录；下载整曲要点右侧「QQ 凭证」填 Cookie（uin + qm_keyst）。"
            )

    def _open_cred(self):
        if self._platform.currentData() == "qq":
            from ui.qq_dialog import QqDialog

            QqDialog(self).exec()
            self._on_platform_changed()
        else:
            QishuiDialog(self).exec()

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

    def _on_results(self, results, err):
        self.results = results
        self._btn_search.setEnabled(True)
        if err:
            self._status.setText(f"⚠ {err}")
        if results:
            self._status.setText(f"找到 {len(results)} 首歌曲" + (f"（{err}）" if err else ""))
        elif not err:
            self._status.setText("没有找到匹配的歌曲")
        if not results and err and self._platform.currentData() == "qishui":
            self._offer_qishui_fallback()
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
            self._table.setItem(i, 5, QTableWidgetItem(self._availability(item)))
        self._autofit_columns()

    def _offer_qishui_fallback(self):
        """汽水两条搜索通道都没出结果时，给两条能走通的路。"""
        box = QMessageBox(self)
        box.setWindowTitle("汽水搜索这次没结果")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(
            "综合搜索与歌曲接口都返回了空响应，多半是服务端临时风控（与 sessionid 是否过期无关）。\n\n"
            "① 「链接下载」粘汽水分享链接 / 整段分享文案（可一次粘多行批量下载）—— 不依赖登录，最稳；\n"
            "② 改用酷我 / QQ音乐 / 酷狗 搜同名歌曲；\n"
            "③ 稍等一两分钟再搜一次。"
        )
        btn_kugou = box.addButton("改用酷我搜索", QMessageBox.ButtonRole.AcceptRole)
        btn_link = box.addButton("链接下载", QMessageBox.ButtonRole.ActionRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is btn_kugou:
            idx = self._platform.findData("kuwo")
            if idx >= 0:
                self._platform.setCurrentIndex(idx)
            self._do_search()
        elif box.clickedButton() is btn_link:
            self._download_from_link()

    @staticmethod
    def _availability(item):
        p = item.get("platform")
        if p == "kugou":
            pay = item.get("pay_type")
            priv = item.get("privilege")
            if pay in (2, 3) or priv == 10:
                return "需付费"
            return "可下"
        if p == "kuwo":
            return "可下"
        if p == "qq":
            return "可下" if (Config.get("qq_cookie") or "").strip() else "需登录"
        return ""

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

    # ─── 链接下载（汽水兜底） ───

    def _download_from_link(self):
        text, ok = QInputDialog.getMultiLineText(
            self,
            "链接下载（支持多行批量）",
            "粘贴汽水音乐分享链接 / 分享文案 / track_id，一行一个：\n"
            "（例：https://music.douyin.com/qishui/share/track?track_id=6789508454059870209）\n"
            "整段分享文案也可以直接粘，程序会自动找出 track_id。",
            "",
        )
        if not ok or not (text or "").strip():
            return
        ids = []
        for line in text.splitlines():
            tid = parse_qishui_track_id(line)
            if tid and tid not in ids:
                ids.append(tid)
        if not ids:
            QMessageBox.warning(self, "链接下载", "没能从输入里识别出 track_id。")
            return

        items = [
            {
                "platform": "qishui",
                "song_id": tid,
                "title": f"汽水-{tid[-6:]}",
                "artist": "",
            }
            for tid in ids
        ]
        if len(items) == 1:
            self.selected_item = items[0]
            self._status.setText(f"已识别 track_id={ids[0]}，开始下载...")
            self.accept()
            return

        save_dir = QFileDialog.getExistingDirectory(
            self, "选择保存路径", Config.get("download_dir")
        )
        if not save_dir:
            return
        Config.set("download_dir", save_dir)
        Config.set("library_dir", save_dir)
        self._status.setText(f"识别到 {len(items)} 个 track_id，开始批量下载...")
        self._start_batch(items, save_dir)

    # ─── 下载 ───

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
        self._dl_thread = _BatchDownloadThread(
            items, save_dir, workers=Config.get("download_workers", 3)
        )
        self._dl_thread.progress.connect(
            lambda i, n, t: self._status.setText(f"下载 {i}/{n}: {t}")
        )
        self._dl_thread.done.connect(self._on_batch_done)
        self._dl_thread.start()

    def _on_batch_done(self, ok, total, failures):
        self._btn_download.setEnabled(True)
        self._btn_search.setEnabled(True)
        self._status.setText(f"完成: {ok}/{total} 成功")
        msg = f"完成: {ok}/{total} 首成功"
        if failures:
            preview = "\n".join(failures[:8])
            more = f"\n…另有 {len(failures) - 8} 首" if len(failures) > 8 else ""
            tip = ""
            joined = "\n".join(failures)
            if "凭证" in joined or "Cookie" in joined or "签名" in joined:
                tip = "\n\n提示：涉及登录凭证的失败，请点右上角凭证按钮重新填写。"
            QMessageBox.warning(self, "批量下载", f"{msg}\n\n失败明细：\n{preview}{more}{tip}")
        else:
            QMessageBox.information(self, "批量下载", msg)
