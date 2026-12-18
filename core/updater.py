"""版本号与在线更新检查。"""

import re
import threading
import time

import requests

from core import logger

__version__ = "1.6.1"
REPO = "tenlon-m/az-player-j"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"


def parse(tag):
    """把 v1.4.0 这类标签解析成可比较的元组。"""
    nums = re.findall(r"\d+", str(tag or ""))
    return tuple(int(n) for n in nums[:3]) if nums else (0,)


def is_newer(remote, local=None):
    remote_t = parse(remote)
    local_t = parse(local or __version__)
    # 补齐长度，避免 (1, 4) 与 (1, 4, 0) 比较出错
    size = max(len(remote_t), len(local_t))
    remote_t += (0,) * (size - len(remote_t))
    local_t += (0,) * (size - len(local_t))
    return remote_t > local_t


def latest(timeout=8):
    """返回 (tag, 下载页 url, 说明)；失败抛异常。"""
    headers = {"User-Agent": "Az-Player-J", "Accept": "application/vnd.github+json"}
    try:
        resp = requests.get(API, timeout=timeout, headers=headers)
    except requests.exceptions.SSLError:
        # 部分 Windows 缺根证书链：退回不校验（只读公开版本号，风险可控）
        import urllib3

        urllib3.disable_warnings()
        resp = requests.get(API, timeout=timeout, headers=headers, verify=False)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}")
    data = resp.json()
    return data.get("tag_name", ""), data.get("html_url") or PAGE, data.get("body") or ""


def check_async(callback, timeout=8):
    """后台检查，callback(ok, tag, url, message) 在主线程外调用。"""

    def worker():
        try:
            tag, url, notes = latest(timeout=timeout)
            if is_newer(tag):
                callback(True, tag, url, f"发现新版本 {tag}（当前 v{__version__}）")
            else:
                callback(False, tag, url, f"已是最新版本（v{__version__}）")
        except Exception as e:
            logger.warning("检查更新失败：%s", e)
            callback(False, "", PAGE, f"检查更新失败：{e}")

    t = threading.Thread(target=worker, daemon=True, name="update-check")
    t.start()
    return t


def should_auto_check(last_ts, interval=24 * 3600):
    try:
        return (time.time() - float(last_ts or 0)) > interval
    except (TypeError, ValueError):
        return True