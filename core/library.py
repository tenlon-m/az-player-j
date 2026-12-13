import os

import mutagen


def scan_directory(directory, exts=(".mp3", ".flac", ".wav", ".m4a", ".ogg"), cache=None):
    """扫描曲库目录。

    cache: {path: {title, artist, album, duration, _sig:[mtime,size]}}
    同一文件修改时间/大小没变时直接复用旧标签，只读新增或改动过的文件。
    """
    if not directory or not os.path.isdir(directory):
        return []
    cache = cache or {}
    result = []
    for root, _, files in os.walk(directory):
        for f in files:
            if f.lower().endswith(exts):
                path = os.path.join(root, f)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                if st.st_size < 10240:
                    continue
                sig = [int(st.st_mtime), st.st_size]
                old = cache.get(path)
                if old and old.get("_sig") == sig and old.get("title"):
                    info = {
                        "title": old.get("title", ""),
                        "artist": old.get("artist", "未知歌手"),
                        "album": old.get("album", ""),
                        "duration": old.get("duration", 0),
                        "_sig": sig,
                    }
                    info["path"] = path
                    result.append(info)
                    continue
                try:
                    if mutagen.File(path) is None:
                        continue
                except Exception:
                    continue
                info = _read_tags(path)
                info["path"] = path
                info["_sig"] = sig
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


def read_cover(path):
    """读取内嵌封面，返回原始图片 bytes；没有则 None。"""
    try:
        audio = mutagen.File(path)
        if audio is None:
            return None
        # MP3 / WAV：ID3 APIC
        tags = getattr(audio, "tags", None)
        if tags is not None:
            getall = getattr(tags, "getall", None)
            if getall:
                try:
                    apics = tags.getall("APIC")
                    if apics:
                        return bytes(apics[0].data)
                except Exception:
                    pass
            try:
                covr = tags.get("covr")
                if covr:
                    return bytes(covr[0])
            except Exception:
                pass
            try:
                for key in ("metadata_block_picture", "METADATA_BLOCK_PICTURE"):
                    vals = tags.get(key)
                    if vals:
                        import base64

                        raw = base64.b64decode(vals[0])
                        # FLAC 图片块：类型(4) + 长度(4) + mime...，直接交给 Qt 解析整块不可靠
                        idx = raw.find(b"\xff\xd8\xff")
                        if idx < 0:
                            idx = raw.find(b"\x89PNG")
                        if idx >= 0:
                            return raw[idx:]
            except Exception:
                pass
        # FLAC：pictures
        pics = getattr(audio, "pictures", None)
        if pics:
            return bytes(pics[0].data)
    except Exception:
        return None
    return None