import os
import sys

from PySide6.QtWidgets import QApplication

from core.config import Config
from ui.appicon import make_app_icon
from ui.main_window import MainWindow


def main():
    if getattr(sys, "frozen", False):
        # PyInstaller 打包后：配置文件与 exe 同目录，避免写入临时解压目录丢失
        app_dir = os.path.dirname(os.path.abspath(sys.executable))
    else:
        app_dir = os.path.dirname(os.path.abspath(__file__))
    Config.init(app_dir)

    app = QApplication(sys.argv)
    app.setApplicationName("Az-Player-J")
    app.setWindowIcon(make_app_icon(256))  # 任务栏 / Alt+Tab 统一图标
    # 悬停提示（tooltip）统一放大字号，默认 9pt 太小看不清
    app.setStyleSheet("""
QToolTip {
    color: #cdd6f4;
    background-color: #1e1e2e;
    border: 1px solid #45475a;
    padding: 5px 8px;
    font-family: "Microsoft YaHei";
    font-size: 14px;
}
""")
    app.setQuitOnLastWindowClosed(False)

    window = MainWindow()
    window.show()

    # 后台检查音源接口规则是否有更新（一天一次，失败静默，不影响启动）
    try:
        if Config.get("rules_auto_update", True):
            from PySide6.QtCore import QTimer

            from core import rules

            QTimer.singleShot(4000, lambda: rules.maybe_refresh_async())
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

    sys.exit(app.exec())


if __name__ == "__main__":
    main()