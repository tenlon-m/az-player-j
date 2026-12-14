"""音源接口规则（可远程更新）。

设计目的：各音乐平台的搜索 / 播放地址接口会不定期变更。把接口地址集中在
`rules/sources.json` 里，客户端启动时尝试拉取最新版本并缓存到本地；某个平台
失效后，只要仓库里改一行地址，用户点一次「更新规则」即可修好，不必重新打包。

注意能力边界：这里只能替换 **地址 / 参数模板**。如果平台把签名算法、加密参数
本身改了（例如汽水的 X-Medusa 签名、QQ 音乐的 vkey 签名），仍然需要人来逆向
更新代码，无法靠规则文件自动修复。
"""

import json
import os
import threading
import time

import requests

from core.config import Config

# 主源 + 备用源（GitHub 打不开时走 jsDelivr 镜像）
RULES_URLS = (
    "https://raw.githubusercontent.com/tenlon-m/az-player-j/master/rules/sources.json",
    "https://cdn.jsdelivr.net/gh/tenlon-m/az-player-j@master/rules/sources.json",
)

# 备用：GitHub API contents 接口（raw CDN 被墙时通常仍可用）
API_URL = (
    "https://api.github.com/repos/tenlon-m/az-player-j/contents/rules/sources.json?ref=master"
)

# 缓存有效期：一天
TTL = 24 * 3600

# 内置默认值（exe 里固化的兜底）
DEFAULT_ENDPOINTS = {
    # 网易云
    "netease_search": "https://music.163.com/api/search/get",
    "netease_song_outer": "https://music.163.com/song/media/outer/url",
    "netease_song_url_api": "https://music.163.com/api/song/enhance/player/url",
    "netease_lyric": "https://music.163.com/api/song/lyric",
    # 酷狗
    "kugou_search": "https://mobiles.kugou.com/api/v3/search/song",
    "kugou_play": "https://m.kugou.com/app/i/getSongInfo.php",
    "kugou_lyric_search": "https://krcs.kugou.com/search",
    "kugou_lyric_download": "https://lyrics.kugou.com/download",
    # 酷我
    "kuwo_search": "https://search.kuwo.cn/r.s",
    "kuwo_play": "https://antiserver.kuwo.cn/anti.s",
    # QQ 音乐
    "qq_search": "https://c.y.qq.com/soso/fcgi-bin/client_search_cp",
    "qq_vkey": "https://u.y.qq.com/cgi-bin/musicu.fcg",
    "qq_lyric": "https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg",
    # 汽水
    "qishui_search": "https://api.qishui.com/luna/pc/search/track",
    "qishui_search_all": "https://api.qishui.com/luna/pc/search/all",
    "qishui_share": "https://music.douyin.com/qishui/share/track",
}

_lock = threading.Lock()
_state = None  # {"endpoints": {...}, "version": int, "updated": str, "fetched_at": float, "source": str}


def _cache_path():
    conf = Config.path()
    base = os.path.dirname(conf) if conf else os.path.expanduser("~")
    return os.path.join(base, "rules_cache.json")


def _read_cache():
    path = _cache_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("endpoints"), dict):
            return data
    except Exception:
        pass
    return None


def _write_cache(data):
    try:
        with open(_cache_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _clean(value):
    """只接受字符串型端点，防止规则文件塞进奇怪的类型。"""
    return {str(k): str(v) for k, v in (value or {}).items() if isinstance(v, str) and v.strip()}


def load(force=False):
    """返回合并后的规则状态（内置默认 + 缓存/远程覆盖）。"""
    global _state
    with _lock:
        if _state is not None and not force:
            return _state
        cached = _read_cache() or {}
        endpoints = dict(DEFAULT_ENDPOINTS)
        endpoints.update(_clean(cached.get("endpoints")))
        _state = {
            "endpoints": endpoints,
            "version": int(cached.get("version") or 0),
            "updated": cached.get("updated") or "",
            "fetched_at": float(cached.get("fetched_at") or 0),
            "source": cached.get("source") or "内置",
        }
        return _state


def endpoint(key, default=""):
    """取一个接口地址，缺省时回落到内置默认值。"""
    return load()["endpoints"].get(key) or DEFAULT_ENDPOINTS.get(key) or default


def stale():
    return (time.time() - float(load().get("fetched_at") or 0)) > TTL


def _fetch(url, timeout):
    """先按正常证书校验请求；某些机器缺根证书链（GitHub 常见）时退回不校验。
    规则文件只有接口地址，不含任何可执行内容，退回不校验的风险可控。"""
    try:
        return requests.get(url, timeout=timeout, headers={"User-Agent": "Az-Player-J"})
    except requests.exceptions.SSLError:
        try:
            import urllib3

            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        except Exception:
            pass
        return requests.get(
            url, timeout=timeout, headers={"User-Agent": "Az-Player-J"}, verify=False
        )


def _try_url(url, timeout):
    resp = _fetch(url, timeout)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}")
    return resp.json()


def _try_github_api(timeout):
    """走 GitHub API 的 contents 接口取文件（国内 raw CDN 常被墙，API 往往能通）。"""
    import base64

    resp = _fetch(API_URL, timeout)
    if resp.status_code != 200:
        raise RuntimeError(f"API HTTP {resp.status_code}")
    content = (resp.json() or {}).get("content") or ""
    if not content:
        raise RuntimeError("API 未返回文件内容")
    return json.loads(base64.b64decode(content).decode("utf-8"))


def refresh(timeout=8):
    """从远程拉取最新规则。返回 (是否成功, 说明)。"""
    global _state
    errors = []
    sources = [(u, "远程") for u in RULES_URLS] + [(None, "远程(API)")]
    for url, source in sources:
        try:
            data = _try_github_api(timeout) if url is None else _try_url(url, timeout)
            ends = _clean(data.get("endpoints"))
            if not ends:
                errors.append("规则文件里没有 endpoints")
                continue
            payload = {
                "version": int(data.get("version") or 1),
                "updated": str(data.get("updated") or ""),
                "endpoints": ends,
                "fetched_at": time.time(),
                "source": source,
            }
            _write_cache(payload)
            with _lock:
                _state = None
            load(force=True)
            return True, f"规则已更新（版本 {payload['version']}，{len(ends)} 个接口）"
        except Exception as e:
            errors.append(f"{type(e).__name__}: {e}")
    return False, "更新失败：" + "；".join(errors[:2])


def maybe_refresh_async(done=None):
    """启动时后台尝试更新（不阻塞 UI）。done 回调在抓取结束后被调用。"""
    if not stale():
        return None

    def worker():
        ok, msg = refresh()
        if done:
            try:
                done(ok, msg)
            except Exception:
                pass

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    return t


def info():
    st = load()
    ts = st.get("fetched_at") or 0
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "从未更新"
    return {
        "version": st.get("version") or 0,
        "updated": st.get("updated") or "",
        "fetched_at": when,
        "source": st.get("source") or "内置",
        "count": len(st.get("endpoints") or {}),
        "stale": stale(),
    }