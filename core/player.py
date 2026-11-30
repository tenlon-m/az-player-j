import os

from PySide6.QtCore import QUrl, QObject, Signal
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput

import random as _random

from core.config import Config


class Player(QObject):
    state_changed = Signal(str)
    position_changed = Signal(int)
    duration_changed = Signal(int)
    ended = Signal()
    track_changed = Signal(str)
    error_occurred = Signal(str)

    def __init__(self):
        super().__init__()
        self._player = QMediaPlayer()
        self._audio = QAudioOutput()
        self._player.setAudioOutput(self._audio)
        self._player.positionChanged.connect(self._on_pos)
        self._player.durationChanged.connect(self._on_dur)
        self._player.playingChanged.connect(self._on_playing)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._playlist = []
        self._index = -1
        self._play_mode = "sequence"
        self._current_file = ""
        self._restore_pos = 0
        self._history = []  # 播放历史栈（随机模式下的"上一首"）
        self._player.errorOccurred.connect(self._on_error)

    def _on_pos(self, pos):
        self.position_changed.emit(pos)

    def _on_dur(self, dur):
        self.duration_changed.emit(dur)

    def _on_playing(self, playing):
        self.state_changed.emit("playing" if playing else "paused")

    def _on_status(self, status):
        if status == QMediaPlayer.MediaStatus.LoadedMedia and self._restore_pos > 0:
            self._player.setPosition(self._restore_pos)
            self._restore_pos = 0
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.ended.emit()

    def _on_error(self, err, err_str):
        if err != QMediaPlayer.Error.NoError:
            self.error_occurred.emit(err_str or "播放错误")

    def set_volume(self, vol):
        self._audio.setVolume(vol / 100.0)

    def play_file(self, path):
        self._current_file = path
        self._player.setSource(QUrl.fromLocalFile(path))
        self._player.play()
        # 换歌即落盘，异常退出也能从新歌续上
        Config.set("last_play_file", path)
        Config.set("last_play_position", 0)
        self.track_changed.emit(path)

    def play(self):
        self._player.play()

    def pause(self):
        self._player.pause()

    def stop(self):
        self._player.stop()

    def is_playing(self):
        return self._player.isPlaying()

    def position(self):
        return self._player.position()

    def duration(self):
        return self._player.duration()

    def set_position(self, pos):
        self._player.setPosition(pos)

    def set_playlist(self, files, index=0, autoplay=True):
        self._playlist = list(files)
        self._index = index
        if autoplay and 0 <= index < len(files):
            self.play_file(files[index])

    def set_play_mode(self, mode):
        self._play_mode = mode

    def next(self):
        if not self._playlist:
            return False
        if 0 <= self._index < len(self._playlist):
            self._history.append(self._index)
            if len(self._history) > 200:
                self._history.pop(0)
        if self._play_mode == "single":
            if 0 <= self._index < len(self._playlist):
                self.play_file(self._playlist[self._index])
                return True
            return False
        elif self._play_mode == "random":
            if len(self._playlist) == 1:
                self._index = 0
            else:
                new_idx = _random.randint(0, len(self._playlist) - 1)
                while new_idx == self._index:
                    new_idx = _random.randint(0, len(self._playlist) - 1)
                self._index = new_idx
            self.play_file(self._playlist[self._index])
            return True
        else:  # sequence / loop
            if self._index < len(self._playlist) - 1:
                self._index += 1
            elif self._play_mode == "loop":
                self._index = 0
            else:
                return False
            self.play_file(self._playlist[self._index])
            return True

    def prev(self):
        if self._play_mode == "random" and self._history:
            self._index = self._history.pop()
            self.play_file(self._playlist[self._index])
            return True
        if self._playlist and self._index > 0:
            self._index -= 1
            self.play_file(self._playlist[self._index])
            return True
        return False

    def current_file(self):
        if self._current_file:
            return self._current_file
        if 0 <= self._index < len(self._playlist):
            return self._playlist[self._index]
        return ""

    def save_state(self, path=None):
        f = path or self.current_file()
        if not f:
            return
        pos = self.position()
        dur = self.duration()
        if dur and pos >= dur - 1500:
            pos = 0  # 已经放到结尾，下次从头开始，而不是一按就结束
        Config.set("last_play_file", f)
        Config.set("last_play_position", pos)

    def restore_state(self):
        f = Config.get("last_play_file", "")
        pos = Config.get("last_play_position", 0)
        if f and os.path.exists(f):
            self._current_file = f
            self._restore_pos = pos
            self._player.setSource(QUrl.fromLocalFile(f))
            return f
        return ""