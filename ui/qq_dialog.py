"""QQ 音乐登录凭证：粘贴 Cookie，验证账号能否取到整曲直链。"""

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from core.config import Config
from core.search import download_qq, qq_credentials, search_qq

_CSS = """
QDialog { background: #0b0e14; }
QLabel { color: #e8f1ff; font-size: 13px; }
QLabel#title { color: #7fe3ff; font-size: 16px; font-weight: bold; }
QLabel#hint { color: #a9bdd6; font-size: 12px; }
QLabel#status { color: #8fe0ff; font-size: 12px; }
QLabel#path { color: #7f93aa; font-size: 11px; }
QPlainTextEdit {
    background: #05080e; color: #ffffff; border: 1px solid #2f6f8f;
    border-radius: 5px; padding: 6px; font-size: 12px;
    selection-background-color: #1f6f96;
}
QPushButton {
    background: #1b2634; color: #dcecff; border: 1px solid #33506a;
    border-radius: 5px; padding: 6px 14px; font-size: 12px;
}
QPushButton:hover { background: #26394f; border-color: #56d8ff; }
QPushButton#primary {
    background: #12435c; border-color: #3fa9cf; color: #c8f2ff; font-weight: bold;
}
"""


class _TestThread(QThread):
    done = Signal(str)

    def __init__(self, cookie_text):
        super().__init__()
        self._text = cookie_text

    def run(self):
        old = Config.get("qq_cookie") or ""
        Config.set("qq_cookie", self._text)
        try:
            songs, err = search_qq("周杰伦", limit=5)
            if not songs:
                self.done.emit(f"搜索失败：{err[:110]}")
                return
            url, derr = download_qq(songs[0].get("song_id", ""))
            if url:
                self.done.emit(f"✅ 凭证可用，已取到整曲直链（{songs[0]['title']}）")
            elif "试听" in derr:
                self.done.emit("⚠ 已登录，但只拿到试听：该曲需会员/购买，或 Cookie 已失效")
            else:
                self.done.emit(f"⚠ {derr[:110]}")
        finally:
            if not (self._text or "").strip():
                Config.set("qq_cookie", old)


class QqDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("QQ 音乐登录凭证")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.Window)
        self.resize(560, 470)
        self.setStyleSheet(_CSS)
        self._thread = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        title = QLabel("QQ 音乐登录凭证")
        title.setObjectName("title")
        layout.addWidget(title)

        hint = QLabel(
            "只有「下载整曲」需要这个凭证，搜索不需要。凭证就是你登录后的 Cookie：\n"
            "1) 浏览器打开 y.qq.com 并登录；\n"
            "2) 按 F12 → Application（应用）→ Cookies → https://y.qq.com；\n"
            "3) 找到 uin 和 qm_keyst（有的显示为 qqmusic_key），复制这两个值；\n"
            "4) 在下面按  uin=你的号码; qm_keyst=那一长串  的格式粘贴，保存。\n"
            "会员/已购歌曲需要账号本身有权限，凭证只证明「你是谁」，不能凭空给会员。"
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._edit = QPlainTextEdit()
        self._edit.setPlaceholderText("uin=123456789; qm_keyst=Q_H_L_xxxxxxxx")
        self._edit.setPlainText(Config.get("qq_cookie") or "")
        self._edit.setFixedHeight(90)
        layout.addWidget(self._edit)

        self._status = QLabel("")
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        row = QHBoxLayout()
        self._btn_test = QPushButton("保存并测试")
        self._btn_test.setToolTip("用这个 Cookie 搜一首并试着解析整曲直链")
        self._btn_test.clicked.connect(self._test)
        self._btn_clear = QPushButton("清空")
        self._btn_clear.clicked.connect(self._clear)
        row.addWidget(self._btn_test)
        row.addWidget(self._btn_clear)
        row.addStretch()
        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.accept)
        row.addWidget(btn_close)
        self._btn_save = QPushButton("保存")
        self._btn_save.setObjectName("primary")
        self._btn_save.clicked.connect(self._save)
        row.addWidget(self._btn_save)
        layout.addLayout(row)

        path = QLabel(f"保存位置：{Config.path() or 'config.json'}（字段 qq_cookie）")
        path.setObjectName("path")
        layout.addWidget(path)

        self._refresh_hint()

    def _refresh_hint(self):
        uin, key = qq_credentials()
        if not key:
            self._status.setText("当前未保存凭证：可以搜索，下载会提示需要 Cookie。")
        elif not uin:
            self._status.setText("已保存凭证，但缺少 uin：请把 uin=数字 一起粘进来。")
        else:
            self._status.setText(f"已保存凭证：uin={uin}，可直接下载有权限的歌曲。")

    def _save(self):
        text = self._edit.toPlainText().strip()
        Config.set("qq_cookie", text)
        Config.flush()
        self._refresh_hint()
        QMessageBox.information(self, "已保存", "凭证已写入 config.json，搜索窗口即可直接下载。")

    def _clear(self):
        self._edit.setPlainText("")
        Config.set("qq_cookie", "")
        Config.flush()
        self._refresh_hint()

    def _test(self):
        text = self._edit.toPlainText().strip()
        if not text:
            QMessageBox.information(self, "提示", "请先粘贴 Cookie")
            return
        Config.set("qq_cookie", text)
        Config.flush()
        self._btn_test.setEnabled(False)
        self._status.setText("正在验证：搜索 + 解析直链…")
        self._thread = _TestThread(text)
        self._thread.done.connect(self._on_done)
        self._thread.start()

    def _on_done(self, msg):
        self._btn_test.setEnabled(True)
        self._status.setText(msg)