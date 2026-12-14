import ast
import base64
import html
import json
import re
import time
import uuid

import requests

from core import rules
from core.config import Config

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"


def _session(ua=None):
    s = requests.Session()
    s.headers["User-Agent"] = ua or _UA
    return s


# ────────────────────── 网易云 ──────────────────────

def search_netease(keyword, limit=30):
    s = _session()
    try:
        resp = s.post(
            rules.endpoint("netease_search"),
            data={"s": keyword, "type": 1, "offset": 0, "limit": limit},
            headers={"Referer": "https://music.163.com/"},
            timeout=10,
        )
        if resp.status_code != 200:
            return [], f"网易云接口返回 HTTP {resp.status_code}"
        songs = resp.json().get("result", {}).get("songs", [])
        return [
            {
                "platform": "netease",
                "song_id": str(song["id"]),
                "title": song["name"],
                "artist": " / ".join(a["name"] for a in song.get("artists", [])),
                "album": song.get("album", {}).get("name", ""),
                "duration": song.get("duration", 0),
            }
            for song in songs
        ], ""
    except Exception as e:
        return [], f"网易云接口异常：{e}"


def download_netease(song_id):
    s = _session()
    reason = "网易云未返回可用地址"
    for br in (320000, 192000, 128000):
        try:
            resp = s.get(
                f"{rules.endpoint('netease_song_outer')}?id={song_id}",
                allow_redirects=True,
                stream=True,
                timeout=10,
            )
            ctype = resp.headers.get("content-type", "")
            if resp.status_code == 200 and "audio" in ctype:
                url = resp.url
                resp.close()
                return url, ""
            reason = f"网易云直链 HTTP {resp.status_code}（{ctype or '无 content-type'}）"
            resp.close()
        except Exception as e:
            reason = f"网易云直链异常：{e}"
    try:
        resp = s.post(
            rules.endpoint("netease_song_url_api"),
            data={"ids": f"[{song_id}]", "br": 320000},
            headers={"Referer": "https://music.163.com/"},
            timeout=10,
        )
        data = resp.json().get("data", [])
        if data and data[0].get("url"):
            return data[0]["url"], ""
        reason = "网易云版权限制：该曲无版权或需会员"
    except Exception as e:
        reason = f"网易云播放地址接口异常：{e}"
    return "", reason


def lyric_netease(song_id):
    s = _session()
    try:
        resp = s.get(
            rules.endpoint("netease_lyric"),
            params={"id": song_id, "lv": 1, "kv": 1, "tv": -1},
            headers={"Referer": "https://music.163.com/"},
            timeout=10,
        )
        return resp.json().get("lrc", {}).get("lyric", "")
    except Exception:
        return ""


# ────────────────────── 酷狗 ──────────────────────

_KUGOU_MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 12; Pixel 5) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36"
)


def search_kugou(keyword, limit=30):
    s = _session()
    try:
        resp = s.get(
            rules.endpoint("kugou_search"),
            params={"keyword": keyword, "page": 1, "pagesize": limit, "showtype": 10},
            timeout=10,
        )
        if resp.status_code != 200:
            return [], f"酷狗接口返回 HTTP {resp.status_code}"
        info = resp.json().get("data", {}).get("info", [])
        songs = []
        for song in info:
            title = song.get("songname") or ""
            filename = song.get("filename") or ""
            if not title and "-" in filename:
                title = filename.split("-")[-1].strip()
            songs.append(
                {
                    "platform": "kugou",
                    "song_id": song["hash"],
                    "title": title or filename,
                    "artist": song.get("singername", ""),
                    "album": song.get("album_name", ""),
                    "duration": song.get("duration", 0) * 1000,
                    # 免费=0/8，付费/会员=10；仅用于界面提示可下载性
                    "privilege": song.get("privilege"),
                    "pay_type": song.get("pay_type"),
                }
            )
        return songs, ""
    except Exception as e:
        return [], f"酷狗接口异常：{e}"


def download_kugou(song_hash):
    """酷狗官方移动端播放信息接口（无需签名），免费曲目返回直链。"""
    s = _session(_KUGOU_MOBILE_UA)
    try:
        resp = s.get(
            rules.endpoint("kugou_play"),
            params={"cmd": "playInfo", "hash": song_hash},
            headers={"Referer": "https://m.kugou.com/"},
            timeout=10,
        )
        if resp.status_code != 200:
            return "", f"酷狗接口返回 HTTP {resp.status_code}"
        data = resp.json()
    except Exception as e:
        return "", f"酷狗接口异常：{e}"

    url = data.get("url") or ""
    if isinstance(url, list):
        url = url[0] if url else ""
    if isinstance(url, str) and url.startswith("http"):
        return url, ""

    err = (data.get("error") or "").strip()
    pay_type = data.get("pay_type")
    if "付费" in err or pay_type in (2, 3):
        return "", "酷狗版权限制：该曲需付费/会员，无法直接下载"
    return "", err or "酷狗未返回播放地址"


def _decode_kugou_lyric(content):
    """酷狗歌词接口返回 base64 的 lrc，少数情况直接返回明文。"""
    if not content:
        return ""
    if content.lstrip().startswith("["):
        return content
    try:
        dec = base64.b64decode(content).decode("utf-8", "ignore")
    except Exception:
        return ""
    return dec if "[" in dec else ""


def lyric_kugou(song_hash):
    s = _session(_KUGOU_MOBILE_UA)
    try:
        resp = s.get(
            rules.endpoint("kugou_lyric_search"),
            params={"ver": 1, "man": "yes", "client": "mobi", "hash": song_hash},
            timeout=10,
        )
        candidates = (resp.json() or {}).get("candidates") or []
        if not candidates:
            return ""
        best = candidates[0]
        params = {
            "ver": "1",
            "client": "pc",
            "fmt": "lrc",
            "charset": "utf8",
            "id": best.get("id") or "",
        }
        if best.get("accesskey"):
            params["accesskey"] = best["accesskey"]
        else:
            params["lver"] = best.get("ver") or 0
        resp2 = s.get(rules.endpoint("kugou_lyric_download"), params=params, timeout=10)
        return _decode_kugou_lyric((resp2.json() or {}).get("content") or "")
    except Exception:
        return ""


# ────────────────────── 汽水 ──────────────────────

_QISHUI_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"


def qishui_cookie():
    """把配置里的 sessionid 还原成 Cookie 头。

    支持两种填法：只填 sessionid 的值，或直接粘贴整串 Cookie（含 "=" 即视为整串）。
    """
    return cookie_from_text(Config.get("qishui_sessionid") or "")


def cookie_from_text(text):
    """把用户输入转成 Cookie 头；空输入返回空串。"""
    raw = (text or "").strip()
    if not raw:
        return ""
    if "=" in raw:
        return raw
    return f"sessionid={raw}"


def _qishui_headers(cookie=None):
    cookie = qishui_cookie() if cookie is None else cookie
    headers = {"Accept": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    return headers


# ── 汽水：综合搜索通道（免签名）+ 分享页免登录下载 ──
# 关键结论（实测 2026-12）：
#   · /luna/pc/search/track 需要 App 逐请求签名（X-Helios / X-Medusa），无签名一律 HTTP 200 + 空 body；
#   · /luna/pc/search/all（综合搜索）只要 device_platform=web + pc_web + Chrome UA 就返回明文 JSON，
#     无需签名、无需 Cookie，歌曲在 result_groups[].data[].entity.track 里；
#   · 下载仍走 music.douyin.com 分享页 _ROUTER_DATA 的明文直链，同样免登录、免签名。

_QISHUI_WEB_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)
_QISHUI_WEB_FIXED = {
    "aid": "386088",
    "device_platform": "web",
    "channel": "pc_web",
    "search_method": "input",
}

_QISHUI_LUNA_UA = "LunaPC/3.5.1(408871041)"
_QISHUI_SHARE_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
)
_QISHUI_DEFAULT_HELIOS = "SicAACJWDNiSHEX4DSBVXo3+TNXAHXt9Af6CkPaMTmSX1Jcg"
_QISHUI_DEFAULT_MEDUSA = (
    "AidhAmA6OC02VjQ5N2M3ZThlYi00YTNmLTk5ZTctMmI5N2VhY2M4ZjA1LTFiYz"
    "AtNDQ4Yi1hNjNmLWQ4YzIyNzU5Mzg4Mi0xNzQ5MjU0MDAwLjA="
)
_QISHUI_DEVICE_ID = "7422961390965491718"
_QISHUI_LUNA_FIXED = {
    "aid": "386088",
    "app_name": "luna_pc",
    "iid": "27960026095955",
    "version_name": "3.5.1",
    "version_code": "30050100",
    "channel": "official",
    "build_mode": "master",
    "ac": "wifi",
    "tz_name": "Asia/Shanghai",
    "device_platform": "windows",
    "device_type": "Windows",
    "region": "cn",
    "geo_region": "cn",
    "os_region": "cn",
}


def _qishui_sign_headers(cookie=None):
    """LunaPC 接口请求头（含风控签名，可在凭证窗口自定义覆盖）。"""
    headers = {
        "User-Agent": _QISHUI_LUNA_UA,
        "X-Helios": (Config.get("qishui_x_helios") or "").strip() or _QISHUI_DEFAULT_HELIOS,
        "X-Medusa": (Config.get("qishui_x_medusa") or "").strip() or _QISHUI_DEFAULT_MEDUSA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.qishui.com/",
        "Origin": "https://www.qishui.com",
    }
    if cookie:
        headers["Cookie"] = cookie
    return headers


def _qishui_empty_hint(cookie):
    """所有汽水搜索通道都没拿到数据时的提示。"""
    head = "汽水搜索没有返回数据"
    if not cookie:
        head += "（当前也没填写凭证）"
    return (
        head
        + "。程序依次试了两条通道：\n"
        "① 综合搜索 /luna/pc/search/all（免签名，通常可用）；\n"
        "② 旧歌曲接口 /luna/pc/search/track（要求 App 逐请求签名，服务端基本都拒）。\n"
        "两条都空说明服务端临时风控或接口变动，稍后重试即可——这不代表 sessionid 过期。\n"
        "兜底方式：\n"
        "① 「链接下载」：在汽水 App / 网页复制分享链接或整段分享文案，一行一个，可批量下载（最稳）；\n"
        "② 改用酷我 / QQ音乐 / 酷狗 搜同名歌曲。"
    )


def _qishui_track_item(track):
    """把汽水 track 实体转成本程序的歌曲 dict。"""
    if not isinstance(track, dict):
        return None
    tid = str(track.get("id") or "")
    if not tid:
        return None
    artists = [a for a in (track.get("artists") or []) if isinstance(a, dict)]
    album = track.get("album") if isinstance(track.get("album"), dict) else {}
    album_name = album.get("name")
    return {
        "platform": "qishui",
        "song_id": tid,
        "title": track.get("name") or "未知歌曲",
        "artist": "、".join(
            a.get("simple_display_name") or a.get("name") or "" for a in artists
        )
        or "未知歌手",
        "album": album_name if isinstance(album_name, str) else "",
        "duration": int(float(track.get("duration") or 0)),
    }


def _qishui_collect(groups):
    """从 result_groups 里抽出所有 track（综合搜索与歌曲搜索结构一致）。"""
    songs, seen = [], set()
    for group in groups or []:
        for item in (group or {}).get("data") or []:
            entity = (item or {}).get("entity") or {}
            song = _qishui_track_item(entity.get("track"))
            if song and song["song_id"] not in seen:
                seen.add(song["song_id"])
                songs.append(song)
    return songs


def _qishui_search_all(keyword, limit, cookie):
    """综合搜索通道：免签名、免 Cookie，一次约返回 6 首最相关的歌。"""
    params = dict(_QISHUI_WEB_FIXED)
    params.update(
        {
            "q": keyword,
            "keyword": keyword,
            "cursor": "0",
            "count": str(max(20, min(50, int(limit or 20)))),
            "search_id": str(uuid.uuid4()),
            "device_id": _QISHUI_DEVICE_ID,
            "iid": "27960026095955",
        }
    )
    headers = {"Accept": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    resp = _session(_QISHUI_WEB_UA).get(
        rules.endpoint("qishui_search_all", "https://api.qishui.com/luna/pc/search/all"),
        params=params,
        headers=headers,
        timeout=15,
    )
    if resp.status_code != 200:
        return [], f"综合搜索 HTTP {resp.status_code}"
    if not (resp.text or "").strip():
        return [], "综合搜索空响应"
    try:
        data = resp.json()
    except ValueError:
        return [], "综合搜索返回非 JSON"
    if data.get("status_code") not in (0, None):
        return [], f"综合搜索错误码 {data.get('status_code')}"
    return _qishui_collect(data.get("result_groups"))[: max(1, int(limit or 30))], ""


def _qishui_search_signed(keyword, limit, cookie):
    """旧歌曲接口（要求 App 逐请求签名，通常被判空，留作回退与兼容）。"""
    params = dict(_QISHUI_LUNA_FIXED)
    params.update(
        {
            "device_id": _QISHUI_DEVICE_ID,
            "search_id": "",
            "search_method": "input_search",
            "q": keyword,
            "limit": str(max(1, int(limit))),
            "cursor": "0",
        }
    )
    resp = _session(_QISHUI_LUNA_UA).get(
        rules.endpoint("qishui_search"),
        params=params,
        headers=_qishui_sign_headers(cookie),
        timeout=15,
    )
    if resp.status_code != 200:
        return [], f"歌曲接口 HTTP {resp.status_code}"
    if not (resp.text or "").strip():
        return [], "歌曲接口空响应（签名被拒）"
    try:
        data = resp.json()
    except ValueError:
        return [], "歌曲接口返回非 JSON"
    if data.get("status_code") not in (0, None):
        return [], f"歌曲接口错误码 {data.get('status_code')}"
    return _qishui_collect(data.get("result_groups"))[: max(1, int(limit or 30))], ""


def search_qishui(keyword, limit=30, cookie=None):
    keyword = (keyword or "").strip()
    if not keyword:
        return [], "关键词为空"
    cookie = qishui_cookie() if cookie is None else cookie
    reasons = []
    for name, fn in (("综合搜索", _qishui_search_all), ("歌曲接口", _qishui_search_signed)):
        try:
            songs, err = fn(keyword, limit, cookie)
        except Exception as e:
            songs, err = [], f"{name}请求失败：{e}"
        if songs:
            return songs, ""
        if err:
            reasons.append(err)
    if any("空响应" in r for r in reasons):
        return [], _qishui_empty_hint(cookie)
    return [], "；".join(reasons) or "汽水未返回匹配歌曲"


def probe_qishui_session(text, keyword="周杰伦"):
    """用给定 session 文本测试汽水搜索，不写配置；返回 (歌曲列表, 失败原因)。"""
    return search_qishui(keyword, cookie=cookie_from_text(text))


def _restore_media_url(url):
    """分享页里的 url 是转义过的，还原成可直链下载的形式。"""
    if not url:
        return ""
    return (
        url.replace("\\u002F", "/")
        .replace("%7C", "|")
        .replace("%3D", "=")
        .replace("\\/", "/")
    )


def _as_millis(value):
    """分享页的 duration 有时是秒、有时是毫秒，统一成毫秒。"""
    try:
        num = float(value or 0)
    except (TypeError, ValueError):
        return 0
    return int(num * 1000) if 0 < num < 10000 else int(num)


def qishui_share_page(track_id):
    """解析汽水分享页，返回 (meta, error)。

    meta: title / artist / album / cover / duration(ms) / url / lyric
    免登录、免签名；url 为明文 m4a 直链，可直接下载。
    """
    tid = str(track_id or "").strip()
    if not tid:
        return None, "缺少 track_id"
    headers = {
        "User-Agent": _QISHUI_SHARE_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.qishui.com/",
    }
    try:
        resp = _session(_QISHUI_SHARE_UA).get(
            f"{rules.endpoint('qishui_share')}?track_id={tid}",
            headers=headers,
            timeout=15,
        )
    except Exception as e:
        return None, f"汽水分享页请求失败：{e}"
    if resp.status_code != 200:
        return None, f"汽水分享页返回 HTTP {resp.status_code}"
    m = re.search(r"_ROUTER_DATA\s*=\s*(\{.*?\});", resp.text or "", re.S)
    if not m:
        return None, "汽水分享页结构变化，未找到 _ROUTER_DATA"
    try:
        page = (json.loads(m.group(1)).get("loaderData") or {}).get("track_page") or {}
    except ValueError:
        return None, "汽水分享页 _ROUTER_DATA 解析失败"

    audio = page.get("audioWithLyricsOption") or {}
    info = page.get("trackInfo") or {}
    artists = [a for a in (info.get("artists") or []) if isinstance(a, dict)]
    album = info.get("album") if isinstance(info.get("album"), dict) else {}

    lyric_lines = []
    for sent in (page.get("sentences") or (audio.get("lyrics") or {}).get("sentences") or []):
        if not isinstance(sent, dict):
            continue
        ms = int(sent.get("startMs", 0) or 0)
        text = "".join(
            (w.get("text") or "") for w in (sent.get("words") or []) if isinstance(w, dict)
        )
        if text:
            lyric_lines.append(f"[{ms // 60000:02d}:{(ms % 60000) // 1000:02d}.{ms % 1000:03d}]{text}")

    meta = {
        "title": info.get("name") or audio.get("trackName") or page.get("name") or "",
        "artist": "、".join(
            a.get("simple_display_name") or a.get("name") or "" for a in artists
        )
        or audio.get("artistName")
        or "",
        "album": album.get("name", ""),
        "cover": _restore_media_url(info.get("cover") or audio.get("coverURL") or ""),
        "duration": _as_millis(info.get("duration") or audio.get("duration")),
        "url": _restore_media_url(audio.get("url") or ""),
        "lyric": "\n".join(lyric_lines),
        "status": audio.get("status_code"),
        "copyright": audio.get("hasCopyright"),
    }
    return meta, ""


def download_qishui(track_id):
    meta, err = qishui_share_page(track_id)
    if meta is None:
        return "", f"{err}（分享链接可能已失效：在汽水 App 里重新分享一次，或换酷我 / QQ音乐搜同名歌）"
    if meta["url"].startswith("http"):
        return meta["url"], ""
    if meta.get("copyright") is False:
        return "", f"汽水版权限制：该曲在汽水不可播放/下载（status={meta.get('status')}）"
    return "", f"汽水未返回音频地址（status={meta.get('status')}）：可在汽水 App 里试听确认该曲是否仍可播放"


def lyric_qishui(track_id):
    meta, _ = qishui_share_page(track_id)
    return (meta or {}).get("lyric", "")


def parse_qishui_track_id(text):
    """从分享链接或纯 ID 中取出 track_id。"""
    t = (text or "").strip()
    if not t:
        return ""
    m = re.search(r"track_id[=/](\d{6,})", t)
    if m:
        return m.group(1)
    m = re.search(r"(\d{15,})", t)
    if m:
        return m.group(1)
    return ""


# ────────────────────── 酷我 ──────────────────────
# 搜索走 search.kuwo.cn/r.s（老接口，返回单引号风格的数据，用 ast.literal_eval 解析）；
# 播放地址走 antiserver 的 convert_url 接口，免登录、免签名，返回 128k mp3 直链。
# 酷我新版 web 歌词接口已封（返回 "The request is illegal!"），歌词改由酷狗兜底。

_KUWO_HEADERS = {"Referer": "https://www.kuwo.cn/"}


def _kuwo_text(value):
    return html.unescape(str(value or "")).replace("\xa0", " ").strip()


def search_kuwo(keyword, limit=30):
    keyword = (keyword or "").strip()
    if not keyword:
        return [], "关键词为空"
    s = _session()
    try:
        resp = s.get(
            rules.endpoint("kuwo_search"),
            params={
                "all": keyword,
                "ft": "music",
                "itemset": "web_2013",
                "client": "kt",
                "pn": 0,
                "rn": max(1, int(limit)),
                "rformat": "json",
                "encoding": "utf8",
            },
            headers=_KUWO_HEADERS,
            timeout=10,
        )
        if resp.status_code != 200:
            return [], f"酷我接口返回 HTTP {resp.status_code}"
        text = (resp.text or "").strip()
    except Exception as e:
        return [], f"酷我接口异常：{e}"

    data = None
    try:
        data = json.loads(text)
    except ValueError:
        try:
            data = ast.literal_eval(text)
        except Exception:
            return [], "酷我搜索返回格式无法解析（接口可能已变更）"

    songs = []
    for it in data.get("abslist") or []:
        if not isinstance(it, dict):
            continue
        rid = _kuwo_text(it.get("MUSICRID")).replace("MUSIC_", "")
        if not rid:
            continue
        try:
            duration = int(float(it.get("DURATION") or 0)) * 1000
        except (TypeError, ValueError):
            duration = 0
        songs.append(
            {
                "platform": "kuwo",
                "song_id": rid,
                "title": _kuwo_text(it.get("SONGNAME")) or "未知歌曲",
                "artist": _kuwo_text(it.get("ARTIST")) or "未知歌手",
                "album": _kuwo_text(it.get("ALBUM")),
                "duration": duration,
            }
        )
    if not songs:
        return [], "酷我未返回匹配歌曲"
    return songs, ""


def download_kuwo(song_id):
    rid = str(song_id or "").strip()
    if not rid:
        return "", "缺少酷我歌曲 id"
    if not rid.upper().startswith("MUSIC_"):
        rid = "MUSIC_" + rid
    s = _session()
    try:
        resp = s.get(
            rules.endpoint("kuwo_play"),
            params={"type": "convert_url", "format": "mp3", "response": "url", "rid": rid},
            headers=_KUWO_HEADERS,
            timeout=10,
        )
        if resp.status_code != 200:
            return "", f"酷我播放接口返回 HTTP {resp.status_code}"
        url = (resp.text or "").strip()
    except Exception as e:
        return "", f"酷我播放接口异常：{e}"
    if url.startswith("http"):
        return url, ""
    if "res not found" in url.lower() or "not found" in url.lower():
        return "", "酷我版权限制：该曲无版权或需会员"
    return "", url or "酷我未返回播放地址"


def lyric_kuwo(song_id):
    """酷我歌词接口已封，返回空串交由 lyric_by_keyword 用酷狗兜底。"""
    return ""


def lyric_by_keyword(title, artist=""):
    """按「歌名 + 歌手」到酷狗找歌词（给没有歌词接口的平台兜底）。"""
    title = (title or "").strip()
    if not title:
        return ""
    keyword = f"{title} {artist}".strip() if artist else title
    songs, _reason = search_kugou(keyword, limit=5)
    for song in songs[:3]:
        try:
            text = lyric_kugou(song.get("song_id", ""))
        except Exception:
            text = ""
        if (text or "").strip():
            return text
    return ""


# ────────────────────── QQ 音乐 ──────────────────────
# 搜索接口免签名；播放地址走 musicu.fcg 的 vkey 模块，也不需要额外算签名，
# 但必须带登录 Cookie（uin + qm_keyst），服务端按账号权益决定给不给整曲。

_QQ_HEADERS = {"Referer": "https://y.qq.com/portal/player.html"}
_QQ_GUID = "10000"


def qq_credentials():
    """从配置里的 Cookie 里解析出 (uin, qm_keyst)。"""
    raw = (Config.get("qq_cookie") or "").strip()
    if not raw:
        return "", ""
    if "=" not in raw:
        # 只粘了一串 key：能识别，但缺 uin，调用处会提示补全
        return "", raw
    uin = ""
    m = re.search(r"(?:^|;\s*)uin=o?(\d+)", raw)
    if m:
        uin = m.group(1)
    m2 = re.search(r"(?:qm_keyst|qqmusic_key)=([^;\s]+)", raw)
    key = m2.group(1).strip() if m2 else ""
    return uin, key


def cookie_from_qq_text(text):
    """把用户粘贴的内容规整成 Cookie 头：只有 key 时补 uin 提示。"""
    raw = (text or "").strip()
    if not raw:
        return ""
    if "=" in raw:
        return raw
    return f"qm_keyst={raw}"


def search_qq(keyword, limit=30):
    keyword = (keyword or "").strip()
    if not keyword:
        return [], "关键词为空"
    s = _session()
    try:
        resp = s.get(
            rules.endpoint("qq_search"),
            params={"p": 1, "n": max(1, int(limit)), "w": keyword, "format": "json", "t": 0},
            headers=_QQ_HEADERS,
            timeout=10,
        )
        if resp.status_code != 200:
            return [], f"QQ 音乐搜索返回 HTTP {resp.status_code}"
        data = resp.json()
    except Exception as e:
        return [], f"QQ 音乐搜索异常：{e}"

    songs = []
    for it in ((data.get("data") or {}).get("song") or {}).get("list") or []:
        mid = str(it.get("songmid") or "")
        if not mid:
            continue
        singers = it.get("singer") or []
        songs.append(
            {
                "platform": "qq",
                "song_id": mid,
                "title": html.unescape(it.get("songname") or "未知歌曲"),
                "artist": "、".join(s.get("name", "") for s in singers if isinstance(s, dict))
                or "未知歌手",
                "album": html.unescape(it.get("albumname") or ""),
                "duration": int(float(it.get("interval") or 0)) * 1000,
                "pay": it.get("pay", {}).get("pay_play") if isinstance(it.get("pay"), dict) else None,
            }
        )
    if not songs:
        return [], "QQ 音乐未返回匹配歌曲"
    return songs, ""


def download_qq(song_id):
    """用登录 Cookie 换 vkey，拼出整曲直链。"""
    mid = str(song_id or "").strip()
    if not mid:
        return "", "缺少 QQ 音乐歌曲 mid"
    uin, key = qq_credentials()
    if not key:
        return "", "QQ 音乐需要登录凭证：请在「QQ 凭证」里粘贴含 uin 和 qm_keyst 的 Cookie"
    if not uin:
        return "", "Cookie 里没找到 uin：请把 uin=数字 一起粘进来"

    payload = {
        "req_0": {
            "module": "vkey.GetVkeyServer",
            "method": "CgiGetVkey",
            "param": {
                "guid": _QQ_GUID,
                "songmid": [mid],
                "songtype": [0],
                "uin": uin,
                "loginflag": 1,
                "platform": "20",
            },
        },
        "comm": {
            "uin": int(uin) if uin.isdigit() else 0,
            "format": "json",
            "ct": 24,
            "cv": 0,
            "authst": key,
        },
    }
    headers = dict(_QQ_HEADERS)
    headers["Cookie"] = f"uin={uin}; qm_keyst={key}"
    s = _session()
    try:
        resp = s.get(
            rules.endpoint("qq_vkey"),
            params={"format": "json", "data": json.dumps(payload, separators=(",", ":"))},
            headers=headers,
            timeout=15,
        )
        if resp.status_code != 200:
            return "", f"QQ 音乐播放接口返回 HTTP {resp.status_code}"
        data = resp.json()
    except Exception as e:
        return "", f"QQ 音乐播放接口异常：{e}"

    info = ((data.get("req_0") or {}).get("data") or {})
    urls = info.get("midurlinfo") or []
    purl = (urls[0] or {}).get("purl") if urls else ""
    if purl:
        sip = (info.get("sip") or [""])[0]
        return (sip or "http://dl.stream.qqmusic.qq.com/") + purl, ""
    if info.get("testfile2g") or info.get("testfilewg"):
        return "", "QQ 音乐：只拿到试听片段——该曲需会员/购买，或 Cookie 已失效（重新复制 qm_keyst）"
    return "", "QQ 音乐未返回播放地址：Cookie 可能已过期，请重新获取 qm_keyst"


def lyric_qq(song_id):
    s = _session()
    try:
        resp = s.get(
            rules.endpoint("qq_lyric"),
            params={"songmid": str(song_id or ""), "format": "json", "nobase64": 1, "g_tk": 5381},
            headers=_QQ_HEADERS,
            timeout=10,
        )
        text = (resp.json() or {}).get("lyric") or ""
        if text and "[" not in text:
            try:
                text = base64.b64decode(text).decode("utf-8", "ignore")
            except Exception:
                pass
        return text
    except Exception:
        return ""


# ────────────────────── 统一接口 ──────────────────────

_PLATFORM_ORDER = ["netease", "kugou", "kuwo", "qq", "qishui"]

_PLATFORM_NAMES = {
    "netease": "网易云",
    "kugou": "酷狗",
    "kuwo": "酷我",
    "qq": "QQ音乐",
    "qishui": "汽水",
}

# (搜索, 解析直链, 歌词) —— 后两者接收整条歌曲 dict，方便带额外字段
_PLATFORMS = {
    "netease": (
        search_netease,
        lambda item: download_netease(item.get("song_id", "")),
        lambda item: lyric_netease(item.get("song_id", "")),
    ),
    "kugou": (
        search_kugou,
        lambda item: download_kugou(item.get("song_id", "")),
        lambda item: lyric_kugou(item.get("song_id", "")),
    ),
    "kuwo": (
        search_kuwo,
        lambda item: download_kuwo(item.get("song_id", "")),
        lambda item: lyric_kuwo(item.get("song_id", "")),
    ),
    "qq": (
        search_qq,
        lambda item: download_qq(item.get("song_id", "")),
        lambda item: lyric_qq(item.get("song_id", "")),
    ),
    "qishui": (
        search_qishui,
        lambda item: download_qishui(item.get("song_id", "")),
        lambda item: lyric_qishui(item.get("song_id", "")),
    ),
}


def all_platforms():
    """全部平台 [(key, 中文名)]，按界面展示顺序。"""
    return [(k, _PLATFORM_NAMES[k]) for k in _PLATFORM_ORDER]


def enabled_platforms():
    """用户在「音源管理」里勾选启用的平台；未设置则全部启用。"""
    saved = Config.get("enabled_platforms") or []
    if not isinstance(saved, list) or not saved:
        saved = list(_PLATFORM_ORDER)
    return [k for k in _PLATFORM_ORDER if k in saved]


def available_platforms():
    return [(k, _PLATFORM_NAMES[k]) for k in enabled_platforms()]


def search_platform(platform, keyword):
    """返回 (歌曲列表, 失败原因)。"""
    if platform in _PLATFORMS:
        try:
            return _PLATFORMS[platform][0](keyword)
        except Exception as e:
            return [], f"搜索异常：{e}"
    return [], "未知平台"


def search_all(keyword, platforms=None):
    platforms = platforms or enabled_platforms()
    results = []
    for p in platforms:
        results.extend(search_platform(p, keyword)[0])
    return results


def search(platform, keyword):
    return search_platform(platform, keyword)[0]


def resolve_download(item):
    """返回 (直链, 失败原因)。"""
    p = item.get("platform", "")
    if p in _PLATFORMS:
        try:
            return _PLATFORMS[p][1](item)
        except Exception as e:
            return "", f"解析异常：{e}"
    return "", f"未知平台：{p or '空'}"


def get_download_url(item):
    return resolve_download(item)[0]


def get_lyric(item):
    """取歌词；平台自身没有歌词接口时用酷狗按歌名兜底。"""
    p = item.get("platform", "")
    text = ""
    if p in _PLATFORMS:
        try:
            text = _PLATFORMS[p][2](item) or ""
        except Exception:
            text = ""
    if (text or "").strip():
        return text
    if p != "kugou":
        return lyric_by_keyword(item.get("title", ""), item.get("artist", ""))
    return ""


def platform_name(key):
    return _PLATFORM_NAMES.get(key, key)


def test_platform(platform, keyword="周杰伦"):
    """健康自检：搜索 + 解析直链（前 3 首里有一首能解析就算可用）。"""
    start = time.time()
    songs, err = search_platform(platform, keyword)
    if not songs:
        return {
            "platform": platform,
            "ok": False,
            "count": 0,
            "cost": round(time.time() - start, 1),
            "msg": err or "没有搜索结果",
        }
    last_err = ""
    for song in songs[:3]:
        url, derr = resolve_download(song)
        if url:
            return {
                "platform": platform,
                "ok": True,
                "count": len(songs),
                "cost": round(time.time() - start, 1),
                "msg": "",
                "sample": f"{song.get('title', '')} - {song.get('artist', '')}",
            }
        last_err = derr
    return {
        "platform": platform,
        "ok": False,
        "count": len(songs),
        "cost": round(time.time() - start, 1),
        "msg": last_err or "前 3 首均解析不到直链",
        "sample": f"{songs[0].get('title', '')} - {songs[0].get('artist', '')}",
    }
