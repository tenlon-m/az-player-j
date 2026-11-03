import os

import requests

from core.config import Config
from core.search import get_download_url


def download_song(item, on_progress=None, save_dir=None):
    url = get_download_url(item)
    if not url:
        return ""
    download_dir = save_dir or Config.get("download_dir")
    os.makedirs(download_dir, exist_ok=True)
    artist = item.get("artist", "未知")
    title = item.get("title", "未知")
    safe = f"{artist} - {title}".replace("\\", "").replace("/", "").replace(":", "").replace("*", "")
    safe = safe.replace("?", "").replace('"', "").replace("<", "").replace(">", "").replace("|", "")
    if len(safe) > 120:
        safe = safe[:120]
    ext = ".mp3"
    for e in (".flac", ".wav", ".m4a", ".ogg"):
        if url.lower().endswith(e):
            ext = e
            break
    path = os.path.join(download_dir, safe + ext)
    if os.path.exists(path):
        return path
    try:
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, stream=True, timeout=30)
        resp.raise_for_status()
        # 根据 content-type 修正扩展名（汽水音乐 URL 可能不含 .m4a 后缀）
        ctype = resp.headers.get("content-type", "").lower()
        if ("mp4" in ctype or "aac" in ctype) and ext == ".mp3":
            ext = ".m4a"
            path = os.path.join(download_dir, safe + ext)
            if os.path.exists(path):
                return path
        total = int(resp.headers.get("content-length", 0))
        done = 0
        with open(path, "wb") as f:
            for chunk in resp.iter_content(8192):
                if chunk:
                    f.write(chunk)
                    done += len(chunk)
                    if on_progress and total:
                        on_progress(done, total)
        return path
    except Exception:
        if os.path.exists(path):
            os.remove(path)
        return ""