import json
import os

_DEFAULTS = {
    "download_dir": "",
    "library_dir": "",
    "volume": 70,
    "stay_on_top": False,
    "countdown_mode": False,
    "edge_hide": False,
    "main_window_x": -1,
    "main_window_y": -1,
    "lyric_window_x": -1,
    "lyric_window_y": -1,
    "lyric_opacity": 0.85,
    "lyric_font_size": 18,
    "lyric_font_family": "Microsoft YaHei",
    "lyric_color": "#FFFFFF",
    "lyric_highlight_color": "#FFD700",
    "lyric_bg_color": "#000000",
    "lyric_stay_on_top": True,
    "lyric_visible": False,
    "lyric_lines": 3,
    "window_opacity": 0.82,
    "neon_border": True,
    "neon_dot_mode": "static",
    "auto_lyric": True,
    "play_mode": "sequence",
    "recent_played": [],
    "library_songs": [],
    "library_ignored": [],
    "last_play_file": "",
    "last_play_position": 0,
    "library_window_x": -1,
    "library_window_y": -1,
    "qishui_sessionid": "",
    "qishui_x_helios": "",
    "qishui_x_medusa": "",
    "qq_cookie": "",
    # 音源：启用的平台、上次选择、规则自动更新
    "enabled_platforms": [],
    "last_platform": "netease",
    "rules_auto_update": True,
    "video_volume": 100,
    "video_rate": 1.0,
    "video_on_top": False,
    "video_dir": "",
    "video_window_x": -1,
    "video_window_y": -1,
    "video_window_w": 900,
    "video_window_h": 540,
    # 歌词逐字（卡拉 OK）高亮
    "lyric_karaoke": True,
    # 曲库：封面列、分组方式（none / artist / album）
    "library_cover": True,
    "library_group": "none",
    # 更新检查
    "update_auto_check": True,
    "update_last_check": 0,
    # 下载并发数
    "download_workers": 3,
}

# 曲库单独存 library.json，config.json 里不再保留这两个字段
_LIBRARY_KEYS = ("library_songs", "library_ignored")


class Config:
    _path = None
    _lib_path = None
    _data = {}
    _save_timer = None

    @classmethod
    def init(cls, app_dir):
        cls._path = os.path.join(app_dir, "config.json")
        cls._lib_path = os.path.join(app_dir, "library.json")

        if os.path.exists(cls._path):
            try:
                with open(cls._path, "r", encoding="utf-8") as f:
                    cls._data = json.load(f)
            except Exception:
                cls._data = {}

        legacy = {k: cls._data[k] for k in _LIBRARY_KEYS if k in cls._data}
        cls._data.pop("library_songs", None)
        cls._data.pop("library_ignored", None)

        songs, ignored = [], []
        if os.path.exists(cls._lib_path):
            try:
                with open(cls._lib_path, "r", encoding="utf-8") as f:
                    lib = json.load(f)
                songs = lib.get("songs") or []
                ignored = lib.get("ignored") or []
            except Exception:
                songs, ignored = [], []
        # 老版本把曲库塞在 config.json 里：一次性搬到 library.json
        if not songs and legacy.get("library_songs"):
            songs = legacy["library_songs"]
        if not ignored and legacy.get("library_ignored"):
            ignored = legacy["library_ignored"]

        cls._data["library_songs"] = songs
        cls._data["library_ignored"] = ignored

        for k, v in _DEFAULTS.items():
            cls._data.setdefault(k, v)
        if not cls._data.get("download_dir"):
            cls._data["download_dir"] = os.path.join(
                os.path.expanduser("~"), "Downloads", "AzPlayerJ"
            )
        if not cls._data.get("library_dir"):
            cls._data["library_dir"] = cls._data["download_dir"]
        cls.save()

    @classmethod
    def get(cls, key, default=None):
        return cls._data.get(key, default if default is not None else _DEFAULTS.get(key))

    @classmethod
    def set(cls, key, value):
        cls._data[key] = value
        cls._schedule_save()

    @classmethod
    def _schedule_save(cls):
        """防抖：500ms 内的多次修改合并为一次写盘（仅主线程调用时生效）。"""
        from PySide6.QtCore import QCoreApplication

        if QCoreApplication.instance() is None:
            cls.save()
            return
        if cls._save_timer is None:
            from PySide6.QtCore import QTimer

            cls._save_timer = QTimer()
            cls._save_timer.setSingleShot(True)
            cls._save_timer.timeout.connect(cls.save)
        cls._save_timer.start(500)

    @classmethod
    def flush(cls):
        """立即写盘（退出前调用）。"""
        if cls._save_timer is not None:
            cls._save_timer.stop()
        cls.save()

    @classmethod
    def save(cls):
        if cls._path:
            settings = {k: v for k, v in cls._data.items() if k not in _LIBRARY_KEYS}
            try:
                with open(cls._path, "w", encoding="utf-8") as f:
                    json.dump(settings, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
        if cls._lib_path:
            songs = cls._data.get("library_songs") or []
            library = {
                "version": 1,
                "count": len(songs),
                "songs": songs,
                "ignored": cls._data.get("library_ignored") or [],
            }
            try:
                with open(cls._lib_path, "w", encoding="utf-8") as f:
                    json.dump(library, f, ensure_ascii=False, indent=2)
            except Exception:
                pass

    @classmethod
    def path(cls):
        """config.json 的绝对路径（给界面提示用）。"""
        return cls._path or ""

    @classmethod
    def library_path(cls):
        """library.json（曲库）的绝对路径。"""
        return cls._lib_path or ""

    @classmethod
    def all(cls):
        return dict(cls._data)
