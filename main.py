import os
import sys

from PySide6.QtWidgets import QApplication

from core import logger
from core.config import Config
from ui.appicon import make_app_icon
from ui.main_window import MainWindow

SINGLE_KEY = "Az-Player-J-SingleInstance-v1"


def _app_dir():
    if getattr(sys, "frozen", False):
        # PyInstaller 打包后：配置文件与 exe 同目录，避免写入临时解压目录丢失
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _notify_running_instance():
    """已有实例在跑：让它把窗口叫到前台，自己退出。"""
    try:
        from PySide6.QtNetwork import QLocalSocket

        sock = QLocalSocket()
        sock.connectToServer(SINGLE_KEY)
        if sock.waitForConnected(400):
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(400)
            sock.disconnectFromServer()
            return True
    except Exception as e:
        logger.warning("唤醒已有实例失败：%s", e)
    return False


def _start_single_instance_server(window):
    """监听单实例通道，第二实例启动时激活本窗口。"""
    try:
        from PySide6.QtNetwork import QLocalServer

        QLocalServer.removeServer(SINGLE_KEY)
        server = QLocalServer()
        if not server.listen(SINGLE_KEY):
            logger.warning("单实例监听失败：%s", server.errorString())
            return None

        def activate():
            try:
                window.showNormal()
                window.raise_()
                window.activateWindow()
            except Exception:
                pass

        def on_new_connection():
            while server.hasPendingConnections():
                conn = server.nextPendingConnection()
                conn.readyRead.connect(lambda c=conn: (c.readAll(), activate()))
                conn.disconnected.connect(conn.deleteLater)

        server.newConnection.connect(on_new_connection)
        return server
    except Exception as e:
        logger.warning("单实例服务启动失败：%s", e)
        return None


def _crash_dialog(text):
    try:
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("程序出错")
        box.setText("程序遇到了一个错误，详细信息已写入日志：")
        box.setInformativeText(logger.path() or "(日志文件未创建)")
        box.setDetailedText((text or "")[-4000:])
        box.exec()
    except Exception:
        pass


def main():
    app_dir = _app_dir()
    logger.setup(app_dir)
    logger.install_hooks(_crash_dialog)
    Config.init(app_dir)
    logger.info("版本检查与日志已就绪，配置文件：%s", Config.path())

    app = QApplication(sys.argv)
    app.setApplicationName("Az-Player-J")
    app.setWindowIcon(make_app_icon(256))  # 任务栏 / Alt+Tab 统一图标
    # 悬停提示（tooltip）统一放大字号，默认 9pt 太小看不清
    # QMessageBox 也统一按深色底 + 浅色字，否则主窗口的浅色字会落到系统浅色弹窗上，糊成一片
    app.setStyleSheet("""
QToolTip {
    color: #cdd6f4;
    background-color: #1e1e2e;
    border: 1px solid #45475a;
    padding: 5px 8px;
    font-family: "Microsoft YaHei";
    font-size: 14px;
}
QMessageBox {
    background-color: #1e1e2e;
}
QMessageBox QLabel {
    color: #e4e8f5;
    font-family: "Microsoft YaHei";
    font-size: 13px;
    background: transparent;
}
QMessageBox QLabel#qt_msgbox_label {
    color: #ffffff;
    font-size: 14px;
    font-weight: bold;
}
QMessageBox QLabel#qt_msgbox_informativelabel {
    color: #b8c4dc;
    font-size: 13px;
}
QMessageBox QTextEdit {
    background-color: #11111b;
    color: #cdd6f4;
    border: 1px solid #45475a;
}
QMessageBox QPushButton {
    background-color: #313244;
    color: #e4e8f5;
    border: 1px solid #45475a;
    border-radius: 5px;
    padding: 5px 18px;
    min-width: 76px;
    font-family: "Microsoft YaHei";
    font-size: 13px;
}
QMessageBox QPushButton:hover {
    background-color: #45475a;
    border-color: #89b4fa;
    color: #ffffff;
}
QMessageBox QPushButton:default {
    border: 1px solid #89b4fa;
}
QMessageBox QPushButton:pressed {
    background-color: #585b70;
}
""")
    app.setQuitOnLastWindowClosed(False)

    # 单实例：同一台电脑只允许运行一个本程序
    if _notify_running_instance():
        logger.info("检测到程序已在运行，已唤醒已有窗口并退出本次启动")
        return 0

    window = MainWindow()
    window.show()
    server = _start_single_instance_server(window)  # noqa: F841 保活引用

    # 后台检查音源接口规则是否有更新（一天一次，失败静默，不影响启动）
    try:
        if Config.get("rules_auto_update", True):
            from PySide6.QtCore import QTimer

            from core import rules

            QTimer.singleShot(4000, lambda: rules.maybe_refresh_async())
    except Exception:
        pass

    # 后台检查程序新版本（一天一次，失败静默）
    try:
        window.maybe_auto_check_update()
    except Exception:
        pass

    # 支持命令行/文件关联打开：Az-Player-J.exe "D:\video.mp4" / "D:\song.mp3"
    if len(sys.argv) > 1:
        target = sys.argv[1].strip('"').strip()
        if os.path.isfile(target):
            from core import video as vlib

            if vlib.is_video(target):
                window._open_video(target)
            else:
                window.play_file(target)

    code = app.exec()
    try:
        if server is not None:
            server.close()
    except Exception:
        pass
    Config.flush()
    logger.info("程序退出，code=%s", code)
    return code


if __name__ == "__main__":
    sys.exit(main())