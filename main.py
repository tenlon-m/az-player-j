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
    app.setQuitOnLastWindowClosed(False)

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()