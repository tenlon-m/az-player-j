"""全局日志：崩溃/异常落到 azplayer.log，方便排查。

- 文件放在 config.json 同目录（exe 目录），超过 1MB 自动滚动为 azplayer.log.1
- 同时接管 sys.excepthook、threading.excepthook 与 Qt 的 qWarning
- 崩溃时除了写日志，还会弹窗告诉用户日志在哪
"""

import logging
import logging.handlers
import os
import sys
import threading
import traceback

_LOG_NAME = "azplayer.log"
_logger = None
_path = ""


def setup(app_dir, level=logging.INFO):
    """初始化日志，返回日志文件路径。重复调用只生效一次。"""
    global _logger, _path
    if _logger is not None:
        return _path
    _path = os.path.join(app_dir or os.getcwd(), _LOG_NAME)
    logger = logging.getLogger("azplayer")
    logger.setLevel(level)
    logger.propagate = False
    try:
        handler = logging.handlers.RotatingFileHandler(
            _path, maxBytes=1024 * 1024, backupCount=1, encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(threadName)s %(message)s")
        )
        logger.addHandler(handler)
    except Exception:
        pass
    _logger = logger
    _logger.info("==== Az-Player-J 启动 ====")
    return _path


def get():
    global _logger
    if _logger is None:
        _logger = logging.getLogger("azplayer")
    return _logger


def path():
    return _path


def info(msg, *args):
    get().info(msg, *args)


def warning(msg, *args):
    get().warning(msg, *args)


def exception(msg, *args):
    get().exception(msg, *args)


def _format(exc_type, exc, tb):
    return "".join(traceback.format_exception(exc_type, exc, tb))


def install_hooks(on_crash=None):
    """接管未捕获异常。on_crash(text) 用于额外提示（如弹窗）。"""

    def handle(exc_type, exc, tb):
        text = _format(exc_type, exc, tb)
        try:
            get().error("未捕获异常：\n%s", text)
        except Exception:
            pass
        if on_crash:
            try:
                on_crash(text)
            except Exception:
                pass

    sys.excepthook = handle

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        text = _format(args.exc_type, args.exc_value, args.exc_traceback)
        try:
            get().error("线程 %s 未捕获异常：\n%s", getattr(args.thread, "name", "?"), text)
        except Exception:
            pass
        if on_crash:
            try:
                on_crash(text)
            except Exception:
                pass

    threading.excepthook = thread_hook

    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler

        levels = {
            QtMsgType.QtDebugMsg: logging.DEBUG,
            QtMsgType.QtInfoMsg: logging.INFO,
            QtMsgType.QtWarningMsg: logging.WARNING,
            QtMsgType.QtCriticalMsg: logging.ERROR,
            QtMsgType.QtFatalMsg: logging.CRITICAL,
        }

        def qt_handler(mode, context, message):
            try:
                get().log(levels.get(mode, logging.INFO), "Qt: %s", message)
            except Exception:
                pass

        qInstallMessageHandler(qt_handler)
    except Exception:
        pass