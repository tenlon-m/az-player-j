"""音源管理：启用平台、接口健康自检、规则更新、汽水凭证。"""

import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QHeaderView,
)

from core import rules
from core.config import Config
from core.search import all_platforms, cookie_from_text, platform_name, probe_qishui_session

_CSS = """
QDialog { background: #0b0e14; }
QLabel { color: #e8f1ff; font-size: 13px; }
QLabel#title { color: #7fe3ff; font-size: 16px; font-weight: bold; }
QLabel#hint { color: #a9bdd6; font-size: 12px; }
QLabel#status { color: #8fe0ff; font-size: 12px; }
QPlainTextEdit {
    background: #05080e; color: #ffffff; border: 1px solid #2f6f8f;
    border-radius: 5px; padding: 6px; font-size: 12px;
}
QTableWidget {
    background: #070b12; color: #dcecff; border: 1px solid #22445c;
    gridline-color: #16283a; font-size: 12px;
}
QHeaderView::section {
    background: #13202d; color: #8fd8ff; border: none;
    padding: 5px; font-size: 12px;
}
QCheckBox { color: #cfe2f5; font-size: 12px; }
QPushButton {
    background: #1b2634; color: #dcecff; border: 1px solid #33506a;
    border-radius: 5px; padding: 6px 12px; font-size: 12px;
}
QPushButton:hover { background: #26394f; border-color: #56d8ff; }
QPushButton:disabled { color: #6b7d90; border-color: #22313f; }
QPushButton#primary {
    background: #12435c; border-color: #3fa9cf; color: #c8f2ff; font-weight: bold;
}
"""


class _TestThread(QThread):
    """逐个平台跑搜索 + 首条直链解析。"""

    one = Signal(dict)
    done = Signal()

    def __init__(self, platforms):
        super().__init__()
        self._platforms = platforms

    def run(self):
        for p in self._platforms:
            from core.search import test_platform

            self.one.emit(test_platform(p))
        self.done.emit()


class _RulesThread(QThread):
    done = Signal(bool, str)

    def run(self):
        ok, msg = rules.refresh()
        self.done.emit(ok, msg)


class _CookieThread(QThread):
    done = Signal(int, str)

    def __init__(self, text):
        super().__init__()
        self._text = text

    def run(self):
        songs, err = probe_qishui_session(self._text)
        self.done.emit(len(songs), err or "")


class SourceDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("音源管理")
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.resize(620, 560)
        self.setStyleSheet(_CSS)
        self._thread = None
        self._changed = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        title = QLabel("音源管理")
        title.setObjectName("title")
        layout.addWidget(title)

        hint = QLabel(
            "勾选要用的平台（搜索窗口按此顺序显示）。「测试」会各搜一首并尝试解析直链，"
            "能解析出直链才算真正可下载。"
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["启用", "平台", "状态"])
        self._table.verticalHeader().setVisible(False)
        self._table.setColumnWidth(0, 56)
        self._table.setColumnWidth(1, 110)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setFixedHeight(150)
        layout.addWidget(self._table)

        row = QHBoxLayout()
        self._btn_test = QPushButton("测试全部")
        self._btn_test.setToolTip("对已勾选的平台各搜索一次，并解析首条结果的下载直链")
        self._btn_test.clicked.connect(self._test_all)
        self._btn_rules = QPushButton("更新接口规则")
        self._btn_rules.setToolTip("从 GitHub 拉取最新接口地址（换接口后不用重装程序）")
        self._btn_rules.clicked.connect(self._update_rules)
        btn_open = QPushButton("打开规则目录")
        btn_open.clicked.connect(self._open_rules_dir)
        row.addWidget(self._btn_test)
        row.addWidget(self._btn_rules)
        row.addWidget(btn_open)
        row.addStretch()
        layout.addLayout(row)

        self._rules_label = QLabel("")
        self._rules_label.setObjectName("hint")
        self._rules_label.setWordWrap(True)
        layout.addWidget(self._rules_label)

        sep = QLabel("汽水音乐凭证（Cookie / sessionid）")
        sep.setObjectName("title")
        sep.setStyleSheet("font-size: 13px;")
        layout.addWidget(sep)

        ck_hint = QLabel(
            "登录 music.douyin.com / qishui.com 后，F12 → Application → Cookies，"
            "把 sessionid 的值或整串 Cookie 粘到下面。只粘 sessionid 也能用。"
        )
        ck_hint.setObjectName("hint")
        ck_hint.setWordWrap(True)
        layout.addWidget(ck_hint)

        self._cookie = QPlainTextEdit()
        self._cookie.setFixedHeight(84)
        self._cookie.setPlaceholderText("sessionid=...  或  sessionid=xxxxx")
        self._cookie.setPlainText(Config.get("qishui_sessionid") or "")
        layout.addWidget(self._cookie)

        ck_row = QHBoxLayout()
        self._btn_ck_test = QPushButton("保存并测试")
        self._btn_ck_test.clicked.connect(self._test_cookie)
        ck_row.addWidget(self._btn_ck_test)
        self._ck_status = QLabel("")
        self._ck_status.setObjectName("status")
        self._ck_status.setWordWrap(True)
        ck_row.addWidget(self._ck_status, 1)
        layout.addLayout(ck_row)

        self._status = QLabel("")
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        bottom = QHBoxLayout()
        bottom.addStretch()
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.accept)
        self._btn_save = QPushButton("保存")
        self._btn_save.setObjectName("primary")
        self._btn_save.clicked.connect(self._save)
        bottom.addWidget(btn_close)
        bottom.addWidget(self._btn_save)
        layout.addLayout(bottom)

        self._auto = QCheckBox("启动时自动检查接口规则更新")
        self._auto.setChecked(bool(Config.get("rules_auto_update", True)))
        layout.insertWidget(layout.count() - 1, self._auto)

        self._build_rows()
        self._refresh_rules_label()

    # ─── 表格 ───

    def _build_rows(self):
        enabled = Config.get("enabled_platforms") or []
        if not isinstance(enabled, list) or not enabled:
            enabled = [k for k, _ in all_platforms()]
        self._table.setRowCount(0)
        for key, name in all_platforms():
            r = self._table.rowCount()
            self._table.insertRow(r)
            cb = QCheckBox()
            cb.setChecked(key in enabled)
            cb.setToolTip(f"{name}：{'启用' if key in enabled else '停用'}")
            holder = QHBoxLayout()
            holder.setContentsMargins(0, 0, 0, 0)
            holder.addWidget(cb)
            holder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            wrap = QLabel()
            wrap.setLayout(holder)
            self._table.setCellWidget(r, 0, wrap)
            item = QTableWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self._table.setItem(r, 1, item)
            self._table.setItem(r, 2, QTableWidgetItem("未测试"))

    def _checked_platforms(self):
        keys = []
        for r in range(self._table.rowCount()):
            cell = self._table.cellWidget(r, 0)
            cb = cell.findChild(QCheckBox) if cell else None
            item = self._table.item(r, 1)
            if cb and cb.isChecked() and item:
                keys.append(item.data(Qt.ItemDataRole.UserRole))
        return keys

    def _set_row_status(self, platform, text):
        for r in range(self._table.rowCount()):
            item = self._table.item(r, 1)
            if item and item.data(Qt.ItemDataRole.UserRole) == platform:
                self._table.setItem(r, 2, QTableWidgetItem(text))
                return

    # ─── 动作 ───

    def _test_all(self):
        keys = self._checked_platforms()
        if not keys:
            QMessageBox.information(self, "提示", "至少勾选一个平台")
            return
        self._btn_test.setEnabled(False)
        self._status.setText("正在测试，请稍候（每平台一次搜索 + 一次直链解析）…")
        for k in keys:
            self._set_row_status(k, "测试中…")
        self._thread = _TestThread(keys)
        self._thread.one.connect(self._on_test_one)
        self._thread.done.connect(self._on_test_done)
        self._thread.start()

    def _on_test_one(self, res):
        name = platform_name(res.get("platform", ""))
        if res.get("ok"):
            self._set_row_status(
                res["platform"], f"✅ 可用 · {res['count']} 首 · {res['cost']}s · 直链正常"
            )
        else:
            self._set_row_status(
                res["platform"],
                f"⚠ {res.get('count', 0)} 首 / {res.get('cost', 0)}s · {res.get('msg', '')[:40]}",
            )
        self._status.setText(f"{name} 测试完成")

    def _on_test_done(self):
        self._btn_test.setEnabled(True)
        self._status.setText("测试完成。标记 ⚠ 的平台可能需凭证或接口已变更，可点「更新接口规则」后再测。")

    def _update_rules(self):
        self._btn_rules.setEnabled(False)
        self._status.setText("正在从 GitHub 拉取最新规则…")
        self._thread = _RulesThread()
        self._thread.done.connect(self._on_rules_done)
        self._thread.start()

    def _on_rules_done(self, ok, msg):
        self._btn_rules.setEnabled(True)
        self._status.setText(msg)
        self._refresh_rules_label()
        if ok:
            self._test_all()

    def _refresh_rules_label(self):
        info = rules.info()
        stale = "（已过期，建议更新）" if info["stale"] else ""
        self._rules_label.setText(
            f"规则：版本 {info['version']} · {info['count']} 个接口 · 来源 {info['source']} · "
            f"更新于 {info['fetched_at']}{stale}"
        )

    def _open_rules_dir(self):
        path = os.path.dirname(Config.path() or os.path.expanduser("~"))
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _test_cookie(self):
        text = self._cookie.toPlainText().strip()
        if not text:
            self._ck_status.setText("请先粘贴 sessionid 或 Cookie")
            return
        Config.set("qishui_sessionid", text)
        self._ck_status.setText("已保存，正在用搜「周杰伦」验证…")
        self._btn_ck_test.setEnabled(False)
        self._thread = _CookieThread(text)
        self._thread.done.connect(self._on_cookie_done)
        self._thread.start()

    def _on_cookie_done(self, count, err):
        self._btn_ck_test.setEnabled(True)
        if count:
            self._ck_status.setText(f"✅ 凭证可用，搜索返回 {count} 首")
        else:
            self._ck_status.setText(f"⚠ 未取到结果：{err[:110]}")

    def _save(self):
        keys = self._checked_platforms()
        if not keys:
            QMessageBox.information(self, "提示", "至少启用一个平台")
            return
        Config.set("enabled_platforms", keys)
        Config.set("qishui_sessionid", self._cookie.toPlainText().strip())
        Config.set("rules_auto_update", self._auto.isChecked())
        Config.flush()
        self._changed = True
        self._status.setText("已保存。搜索窗口的平台列表已同步。")
        self.accept()

    def changed(self):
        return self._changed