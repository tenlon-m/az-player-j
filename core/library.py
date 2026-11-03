import os
import mutagen


def scan_directory(directory, exts=(".mp3", ".flac", ".wav", ".m4a", ".ogg")):
    if not directory or not os.path.isdir(directory):
        return []
    result = []
    for root, _, files in os.walk(directory):
        for f in files:
            if f.lower().endswith(exts):
                path = os.path.join(root, f)
                if os.path.getsize(path) < 10240:
                    continue
                try:
                    if mutagen.File(path) is None:
                        continue
                except Exception:
                    continue
                info = _read_tags(path)
                info["path"] = path
                result.append(info)
    return result


def _read_tags(path):
    filename = os.path.splitext(os.path.basename(path))[0]
    info = {"title": filename, "artist": "未知歌手", "album": "", "duration": 0, "path": ""}
    try:
        tag = mutagen.File(path, easy=True)
        if tag:
            info["title"] = tag.get("title", [""])[0] or filename
            info["artist"] = tag.get("artist", [""])[0] or "未知歌手"
            info["album"] = tag.get("album", [""])[0] or ""
            if tag.info.length:
                info["duration"] = int(tag.info.length * 1000)
    except Exception:
        pass
    return info