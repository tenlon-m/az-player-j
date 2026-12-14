from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from core.config import Config
from core.search import platform_name, probe_qishui_session

_CSS = """
QDialog {
    background: #0b0e14;
}
QLabel {
    color: #e8f1ff;
    font-size: 13px;
}
QLabel#title {
    color: #7fe3ff;
    font-size: 16px;
    font-weight: bold;
}
QLabel#hint {
    color: #a9bdd6;
    font-size: 12px;
}
QLabel#status {
    color: #8fe0ff;
    font-size: 12px;
    padding: 2px 0;
}
QLabel#path {
    color: #7f93aa;
    font-size: 11px;
}
QLineEdit {
    background: #05080e;
    color: #ffffff;
    border: 1px solid #2f6f8f;
    border-radius: 5px;
    padding: 6px 8px;
    font-size: 13px;
    selection-background-color: #1f6f96;
    selection-color: #ffffff;
}
QLineEdit:focus {
    border: 1px solid #56d8ff;
    background: #03060b;
}
QCheckBox {
    color: #a9bdd6;
    font-size: 12px;
}
QPushButton {
    background: #1b2634;
    color: #dcecff;
    border: 1px solid #33506a;
    border-radius: 5px;
    padding: 6px 12px;
    font-size: 12px;
}
QPushButton:hover {
    background: #26394f;
    border-color: #56d8ff;
    color: #ffffff;
}
QPushButton:pressed {
    background: #12202e;
}
QPushButton:disabled {
    color: #6d7c8d;
    border-color: #263140;
    background: #131a24;
}
QPushButton#primary {
    background: #10618a;
    color: #ffffff;
    border: 1px solid #56d8ff;
    font-weight: bold;
}
QPushButton#primary:hover {
    background: #1a7dae;
}
QFrame#sep {
    background: #1d2836;
    max-height: 1px;
}
"""


class _TestThread(QThread):
    done = Signal(list, str)

    def __init__(self, session_text, keyword):
        super().__init__()
        self._text = session_text
        self._keyword = keyword

    def run(self):
        songs, err = probe_qishui_session(self._text, self._keyword)
        self.done.emit(songs, err)


class QishuiDialog(QDialog):
    """汽水音乐登录凭证（sessionid / 整串 Cookie）设置。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("汽水音乐登录凭证")
        self.setMinimumWidth(600)
        self.setStyleSheet(_CSS)
        self._thread = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)

        title = QLabel("汽水音乐（抖音音乐）登录凭证")
        title.setObjectName("title")
        layout.addWidget(title)

        tip = QLabel(
            "汽水搜索接口要求官方客户端的「逐请求签名」（X-Helios / X-Medusa），"
            "该签名只能由汽水客户端里的 bdms.node 动态生成，程序无法离线复刻。\n"
            "所以：<b>即使粘贴刚登录拿到的 sessionid，搜索也会返回空</b>——这是签名限制，不是你的 Cookie 过期。\n"
            "想下汽水歌，请用搜索窗口的「链接下载」：在汽水 App / 网页复制分享链接或整段分享文案，"
            "一行一个，可批量下载（不需要登录也不需要签名）。\n"
            "这里的 sessionid 只在将来启用「本机签名器」时才会被用到，可以先留空。"
        )
        tip.setObjectName("hint")
        tip.setWordWrap(True)
        tip.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(tip)

        row = QHBoxLayout()
        row.setSpacing(8)
        lbl = QLabel("sessionid")
        row.addWidget(lbl)
        self._edit = QLineEdit(Config.get("qishui_sessionid") or "")
        self._edit.setPlaceholderText("粘贴 sessionid 的值，或整串 Cookie（含 = 号按整串处理）")
        self._edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._edit.setMinimumHeight(30)
        self._edit.textChanged.connect(self._on_text_changed)
        row.addWidget(self._edit, 1)
        self._btn_eye = QPushButton("显示")
        self._btn_eye.setCheckable(True)
        self._btn_eye.setFixedWidth(58)
        self._btn_eye.toggled.connect(
            lambda on: self._edit.setEchoMode(
                QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
            )
        )
        row.addWidget(self._btn_eye)
        layout.addLayout(row)

        # 进阶：LunaPC 风控签名（搜不到歌时再动，一般留空）
        self._adv_box = QCheckBox("进阶：自定义风控签名（X-Helios / X-Medusa，留空用内置默认）")
        self._adv_box.toggled.connect(self._toggle_adv)
        layout.addWidget(self._adv_box)

        self._adv_panel = QFrame()
        adv_layout = QVBoxLayout(self._adv_panel)
        adv_layout.setContentsMargins(0, 0, 0, 0)
        adv_layout.setSpacing(6)
        self._edit_helios = QLineEdit(Config.get("qishui_x_helios") or "")
        self._edit_helios.setPlaceholderText("X-Helios 的值（Base64 串）")
        self._edit_helios.textChanged.connect(
            lambda t: self._persist("qishui_x_helios", t.strip())
        )
        self._edit_medusa = QLineEdit(Config.get("qishui_x_medusa") or "")
        self._edit_medusa.setPlaceholderText("X-Medusa 的值（Base64 串，内含时间戳，过期会搜不到）")
        self._edit_medusa.textChanged.connect(
            lambda t: self._persist("qishui_x_medusa", t.strip())
        )
        adv_layout.addWidget(QLabel("X-Helios"))
        adv_layout.addWidget(self._edit_helios)
        adv_layout.addWidget(QLabel("X-Medusa"))
        adv_layout.addWidget(self._edit_medusa)
        self._adv_panel.setVisible(False)
        layout.addWidget(self._adv_panel)
        if self._edit_helios.text().strip() or self._edit_medusa.text().strip():
            self._adv_box.setChecked(True)

        self._status = QLabel("未读取。")
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        self._status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._status.setMinimumHeight(46)
        layout.addWidget(self._status)

        sep = QFrame()
        sep.setObjectName("sep")
        sep.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(sep)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self._btn_test = QPushButton("检测接口状态")
        self._btn_test.setToolTip("试搜一次，判断汽水搜索接口的签名是否可用（不保存）")
        self._btn_test.clicked.connect(self._test)
        self._btn_help = QPushButton("获取方法")
        self._btn_help.setToolTip("在用户手册里查看详细的获取步骤（F12 复制 / 整串 Cookie / App 抓包）")
        self._btn_help.clicked.connect(self._open_help)
        self._btn_clear = QPushButton("清除")
        self._btn_clear.clicked.connect(self._clear)
        self._btn_save = QPushButton("保存并关闭")
        self._btn_save.setObjectName("primary")
        self._btn_save.setDefault(True)
        self._btn_save.clicked.connect(self._save)

        bottom.addWidget(self._btn_test)
        bottom.addWidget(self._btn_help)
        bottom.addWidget(self._btn_clear)
        bottom.addStretch()
        bottom.addWidget(self._btn_save)
        layout.addLayout(bottom)

        self._path_lbl = QLabel(f"凭据保存在：{Config.path()}")
        self._path_lbl.setObjectName("path")
        self._path_lbl.setWordWrap(True)
        self._path_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._path_lbl)

        saved = (Config.get("qishui_sessionid") or "").strip()
        if saved:
            self._set_status(
                f"已载入上次保存的 sessionid：{self._mask(saved)}（来自 {Config.path()}）。"
            )
        self._persist_timer = QTimer(self)
        self._persist_timer.setSingleShot(True)
        self._persist_timer.timeout.connect(self._flush_session)

    # ── 即时保存 ──

    def _on_text_changed(self, text):
        self._persist_timer.start(700)

    def _persist(self, key, value):
        if str(Config.get(key) or "") != value:
            Config.set(key, value)
            Config.flush()

    def _flush_session(self):
        value = self._edit.text().strip()
        if str(Config.get("qishui_sessionid") or "") != value:
            Config.set("qishui_sessionid", value)
            Config.flush()

    def _toggle_adv(self, on):
        self._adv_panel.setVisible(on)
        self.adjustSize()

    def _set_status(self, text):
        self._status.setText(text)
        self.adjustSize()

    def _mask(self, value):
        if len(value) <= 14:
            return value[:4] + "…"
        return f"{value[:6]}…{value[-6:]}（{len(value)} 字符）"

    # ── 保存 / 清除 / 帮助 ──

    def _save(self):
        self._flush_session()
        Config.flush()
        self.accept()

    def _clear(self):
        self._edit.clear()
        Config.set("qishui_sessionid", "")
        Config.flush()
        self._set_status("已清除（config.json 中的 sessionid 已置空）。")

    def _open_help(self):
        from ui.help_dialog import HelpDialog

        HelpDialog(self, "qishui").exec()

    # ── 测试搜索 ──

    def _test(self):
        kw = "周杰伦"
        text = self._edit.text().strip()
        if not text:
            self._set_status(
                "⚠ 请先填写 sessionid 再检测。\n"
                "提示：搜索失败与 sessionid 无关（签名限制），检测结果多半会显示「签名不可用」。"
            )
            return
        self._btn_test.setEnabled(False)
        self._set_status(f"正在用 {platform_name('qishui')} 搜索接口探测「{kw}」...")
        self._thread = _TestThread(text, kw)
        self._thread.done.connect(self._on_tested)
        self._thread.start()

    def _on_tested(self, songs, err):
        self._btn_test.setEnabled(True)
        if songs:
            titles = " / ".join(s.get("title", "") for s in songs[:3])
            self._set_status(
                f"✅ 接口可用，返回 {len(songs)} 首：{titles}\n"
                "说明当前签名被服务端接受，可以直接在搜索窗口搜汽水歌。"
            )
            return
        if err and ("空响应" in err):
            self._set_status(
                "ℹ 服务端拒绝了这次请求（HTTP 200 空响应），原因是逐请求签名（X-Helios / X-Medusa）失效。\n"
                "这不是你的 sessionid 过期，重新登录复制也没用。请用「链接下载」："
                "复制汽水分享链接或整段分享文案粘贴，可批量下载。"
            )
            return
        self._set_status(f"❌ 失败：{err or '无结果'}")
        if err:
            QMessageBox.information(self, "检测结果", err)

    def closeEvent(self, event):
        self._flush_session()
        super().closeEvent(event)
