"""全格式视频播放（基于 libVLC 3.x）。

只做两件事：找到 libvlc.dll 并包一层播放器接口给界面用。
不依赖系统安装 VLC——优先用 exe 同目录的 libvlc/win-x64（便携包），
其次 %LOCALAPPDATA%\\AzPlayerJ\\libvlc，最后才回退到已安装的 VLC。
"""

import os
import sys

VIDEO_EXTS = {
    ".mp4", ".m4v", ".mkv", ".avi", ".mov", ".flv", ".f4v", ".wmv", ".asf",
    ".ts", ".m2ts", ".mts", ".webm", ".rmvb", ".rm", ".mpg", ".mpeg",
    ".3gp", ".3g2", ".ogv", ".divx", ".vob", ".m3u8", ".m2v", ".mpv", ".xvid",
}

AUDIO_EXTS = {
    ".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".wma", ".ape",
    ".opus", ".aiff", ".aif", ".mid", ".midi", ".dsf", ".dff", ".tak",
}

_DLL = "libvlc.dll"
_vlc = None
_vlc_dir = None


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _candidate_dirs():
    local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    home = os.path.join(local, "AzPlayerJ")
    base = app_dir()
    cands = [
        os.environ.get("AZPLAYER_VLC_DIR", ""),
        os.path.join(base, "libvlc", "win-x64"),
        os.path.join(base, "libvlc"),
        os.path.join(home, "libvlc", "win-x64"),
        os.path.join(home, "libvlc"),
    ]
    for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        root = os.environ.get(env)
        if root:
            cands.append(os.path.join(root, "VideoLAN", "VLC"))
    try:
        import winreg

        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, r"Software\VideoLAN\VLC") as k:
                    cands.append(winreg.QueryValueEx(k, "InstallDir")[0])
            except OSError:
                pass
    except ImportError:
        pass
    return [c for c in cands if c]


def find_vlc_dir():
    """返回可用的 libvlc 目录（含 libvlc.dll 与 plugins），找不到返回 None。"""
    global _vlc_dir
    if _vlc_dir and os.path.isfile(os.path.join(_vlc_dir, _DLL)):
        return _vlc_dir
    for d in _candidate_dirs():
        try:
            if os.path.isfile(os.path.join(d, _DLL)) and os.path.isdir(
                os.path.join(d, "plugins")
            ):
                _vlc_dir = d
                return d
        except OSError:
            continue
    return None


def available():
    return find_vlc_dir() is not None


def requirement_hint():
    """没装 libvlc 时给用户看的说明。"""
    return (
        "未找到视频组件 libVLC。\n\n"
        "把 libvlc 便携包解压到程序目录下的 libvlc 文件夹即可，"
        "目录结构应为：\n"
        "  Az-Player-J.exe\n"
        "  libvlc\\win-x64\\libvlc.dll\n"
        "  libvlc\\win-x64\\plugins\\...\n\n"
        "也可以直接安装 VLC 播放器（64 位），程序会自动识别。"
    )


def load_vlc():
    """按需加载 python-vlc；失败抛 RuntimeError（带可读原因）。"""
    global _vlc
    if _vlc is not None:
        return _vlc
    d = find_vlc_dir()
    if not d:
        raise RuntimeError(requirement_hint())

    dll = os.path.join(d, _DLL)
    plugins = os.path.join(d, "plugins")
    # python-vlc 在 import 时就会按这两个环境变量找库，必须先设好
    os.environ["PYTHON_VLC_LIB_PATH"] = dll
    os.environ["PYTHON_VLC_MODULE_PATH"] = plugins
    try:
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(d)
    except OSError:
        pass
    try:
        import vlc  # noqa: WPS433  延迟导入，避免没装组件时启动就崩
    except Exception as exc:  # 位宽不匹配、缺 VC 运行库等
        raise RuntimeError(f"加载 libVLC 失败：{exc}") from exc
    _vlc = vlc
    return vlc


def version():
    """libVLC 版本字符串，取不到返回空串。"""
    try:
        vlc = load_vlc()
        return vlc.libvlc_get_version().decode("utf-8", "ignore")
    except Exception:
        return ""


def is_video(path):
    return os.path.splitext(str(path))[1].lower() in VIDEO_EXTS


def is_audio(path):
    return os.path.splitext(str(path))[1].lower() in AUDIO_EXTS


class VideoPlayer:
    """对 vlc.MediaPlayer 的薄封装：只管播放控制，界面自己轮询状态。"""

    def __init__(self):
        vlc = load_vlc()
        self._vlc = vlc
        self._inst = vlc.Instance(
            "--no-video-title-show",
            "--quiet",
            "--no-snapshot-preview",
        )
        if self._inst is None:
            raise RuntimeError("libVLC 初始化失败（Instance 为空）")
        self._mp = self._inst.media_player_new()
        self._media = None
        self._path = ""

    # ---- 窗口绑定 ----
    def attach(self, hwnd):
        try:
            self._mp.set_hwnd(int(hwnd))
        except Exception:
            pass

    # ---- 打开与播放 ----
    def open(self, path, autoplay=True):
        path = os.path.abspath(path)
        media = self._inst.media_new(path)
        # 网络卡顿时不至于一直转圈，同时开启硬解
        for opt in (
            "network-caching=1000",
            "file-caching=300",
            "hw-decoding=any",
        ):
            try:
                media.add_option(opt)
            except Exception:
                pass
        self._mp.set_media(media)
        self._media = media
        self._path = path
        if autoplay:
            self.play()
        return path

    def play(self):
        return self._mp.play() == 0

    def pause(self):
        self._mp.pause()

    def toggle(self):
        if self._mp.is_playing():
            self._mp.pause()
        else:
            self._mp.play()

    def stop(self):
        try:
            self._mp.stop()
        except Exception:
            pass

    def release(self):
        self.stop()
        try:
            self._mp.release()
        except Exception:
            pass
        try:
            self._inst.release()
        except Exception:
            pass
        self._mp = None
        self._inst = None

    # ---- 状态 ----
    def path(self):
        return self._path

    def is_playing(self):
        try:
            return bool(self._mp.is_playing())
        except Exception:
            return False

    def has_video(self):
        try:
            return bool(self._mp.has_vout())
        except Exception:
            return False

    def ended(self):
        try:
            return self._mp.get_state() == self._vlc.State.Ended
        except Exception:
            return False

    # ---- 进度 / 音量 / 速度 ----
    def length(self):
        try:
            v = self._mp.get_length()
            return max(0, int(v))
        except Exception:
            return 0

    def time(self):
        try:
            return max(0, int(self._mp.get_time()))
        except Exception:
            return 0

    def set_time(self, ms):
        try:
            self._mp.set_time(max(0, int(ms)))
        except Exception:
            pass

    def set_volume(self, vol):
        try:
            self._mp.audio_set_volume(max(0, min(150, int(vol))))
        except Exception:
            pass

    def volume(self):
        try:
            v = self._mp.audio_get_volume()
            return v if v >= 0 else 100
        except Exception:
            return 100

    def set_mute(self, on):
        try:
            self._mp.audio_set_mute(bool(on))
        except Exception:
            pass

    def is_mute(self):
        try:
            return bool(self._mp.audio_get_mute())
        except Exception:
            return False

    def set_rate(self, rate):
        try:
            self._mp.set_rate(float(rate))
        except Exception:
            pass

    def rate(self):
        try:
            return float(self._mp.get_rate()) or 1.0
        except Exception:
            return 1.0