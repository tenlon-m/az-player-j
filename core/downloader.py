import os

import requests

from core.config import Config
from core.search import qishui_share_page, resolve_download

# 汽水/CDN 对 UA 有校验：先用浏览器 UA，被拒再退到 libcurl（与 MusicDown 一致）
_UA_LIST = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36",
    "libcurl-agent/1.0",
)


def _safe_name(text):
    for ch in '\\/:*?"<>|':
        text = text.replace(ch, "")
    return text.strip()[:120] or "未知"


def _adopt_qishui_meta(item):
    """链接下载时标题可能只是「汽水-xxxxxx」，用分享页元信息补全文件名。"""
    tid = str(item.get("song_id") or "")
    title = str(item.get("title") or "")
    artist = str(item.get("artist") or "")
    if not tid or (artist and artist != "未知" and not title.startswith("汽水-")):
        return
    meta, _ = qishui_share_page(tid)
    if not meta:
        return
    if meta.get("title") and title.startswith("汽水-"):
        item["title"] = meta["title"]
    if meta.get("artist"):
        item["artist"] = meta["artist"]


def _open_stream(url):
    """依次用不同 UA 尝试打开音频流，返回 (response, 错误说明)。"""
    last = ""
    for ua in _UA_LIST:
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": ua, "Referer": "https://music.douyin.com/"},
                stream=True,
                timeout=30,
            )
        except Exception as e:  # 网络层错误换 UA 也没用，直接返回
            return None, f"连接音频服务器失败：{e}"
        ctype = (resp.headers.get("content-type") or "").lower()
        if resp.status_code == 200 and "text/html" not in ctype:
            return resp, ""
        last = f"HTTP {resp.status_code}" + ("（返回网页）" if "text/html" in ctype else "")
        resp.close()
    return None, f"音频直链无法访问：{last or '未知原因'}"


def download_song(item, on_progress=None, save_dir=None):
    """下载一首歌。

    返回 (本地路径, 失败原因)；成功时原因为空字符串。
    """
    if str(item.get("platform") or "") == "qishui":
        _adopt_qishui_meta(item)

    url, reason = resolve_download(item)
    if not url:
        return "", reason or "未能解析到下载地址"

    download_dir = save_dir or Config.get("download_dir")
    os.makedirs(download_dir, exist_ok=True)
    safe = _safe_name(f"{item.get('artist', '未知')} - {item.get('title', '未知')}")
    ext = ".mp3"
    for e in (".flac", ".wav", ".m4a", ".ogg"):
        if url.lower().split("?")[0].endswith(e):
            ext = e
            break
    path = os.path.join(download_dir, safe + ext)
    if os.path.exists(path) and os.path.getsize(path) > 10240:
        return path, ""

    resp, err = _open_stream(url)
    if resp is None:
        return "", err

    try:
        ctype = (resp.headers.get("content-type") or "").lower()
        # 汽水直链通常没有扩展名，靠 content-type 定后缀
        if ("mp4" in ctype or "aac" in ctype) and ext == ".mp3":
            ext = ".m4a"
            path = os.path.join(download_dir, safe + ext)
            if os.path.exists(path) and os.path.getsize(path) > 10240:
                return path, ""

        total = int(resp.headers.get("content-length", 0) or 0)
        done = 0
        with open(path, "wb") as f:
            for chunk in resp.iter_content(8192):
                if chunk:
                    f.write(chunk)
                    done += len(chunk)
                    if on_progress and total:
                        on_progress(done, total)
        if done < 10240:
            os.remove(path)
            return "", f"服务器返回内容过小（{done} 字节），疑似鉴权失败"
        return path, ""
    except Exception as e:
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
        return "", f"下载失败：{e}"
    finally:
        resp.close()
