import hashlib
import json
import re
import time

import requests

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"


def _session():
    s = requests.Session()
    s.headers["User-Agent"] = _UA
    return s


# ────────────────────── 网易云 ──────────────────────

def search_netease(keyword, limit=30):
    s = _session()
    try:
        resp = s.post(
            "https://music.163.com/api/search/get",
            data={"s": keyword, "type": 1, "offset": 0, "limit": limit},
            headers={"Referer": "https://music.163.com/"},
            timeout=10,
        )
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
        ]
    except Exception:
        return []


def download_netease(song_id):
    s = _session()
    for br in (320000, 192000, 128000):
        try:
            resp = s.get(
                f"https://music.163.com/song/media/outer/url?id={song_id}",
                allow_redirects=True,
                stream=True,
                timeout=10,
            )
            if resp.status_code == 200 and "audio" in resp.headers.get("content-type", ""):
                return resp.url
        except Exception:
            pass
    try:
        resp = s.post(
            "https://music.163.com/api/song/enhance/player/url",
            data={"ids": f"[{song_id}]", "br": 320000},
            headers={"Referer": "https://music.163.com/"},
            timeout=10,
        )
        data = resp.json().get("data", [])
        if data and data[0].get("url"):
            return data[0]["url"]
    except Exception:
        pass
    return ""


def lyric_netease(song_id):
    s = _session()
    try:
        resp = s.get(
            "https://music.163.com/api/song/lyric",
            params={"id": song_id, "lv": 1, "kv": 1, "tv": -1},
            headers={"Referer": "https://music.163.com/"},
            timeout=10,
        )
        return resp.json().get("lrc", {}).get("lyric", "")
    except Exception:
        return ""


# ────────────────────── 酷狗 ──────────────────────

def search_kugou(keyword, limit=30):
    s = _session()
    try:
        resp = s.get(
            "https://mobiles.kugou.com/api/v3/search/song",
            params={"keyword": keyword, "page": 1, "pagesize": limit, "showtype": 10},
            timeout=10,
        )
        songs = resp.json().get("data", {}).get("info", [])
        return [
            {
                "platform": "kugou",
                "song_id": song["hash"],
                "title": song.get("songname", song.get("filename", "")).split("-")[-1].strip()
                if "-" in song.get("filename", "")
                else song.get("songname", song.get("filename", "")),
                "artist": song.get("singername", ""),
                "album": song.get("album_name", ""),
                "duration": song.get("duration", 0) * 1000,
            }
            for song in songs
        ]
    except Exception:
        return []


def download_kugou(song_hash):
    s = _session()
    try:
        resp = s.post(
            "https://music.lzmhhh.com/api/music/url",
            headers={"Referer": "https://music.lzmhhh.com/", "Origin": "https://music.lzmhhh.com"},
            data={"id": song_hash, "type": "kg"},
            timeout=10,
        )
        url = resp.json().get("data", "")
        if isinstance(url, str) and url.startswith("http"):
            return url
    except Exception:
        pass
    try:
        md5_key = hashlib.md5((song_hash + "kgcloudv2").encode()).hexdigest()
        resp = s.get(
            f"https://trackercdn.kugou.com/i/v2/?cmd=21&appid=1001&hash={song_hash}&key={md5_key}",
            timeout=10,
        )
        url = resp.json().get("url", "")
        if isinstance(url, list) and url:
            url = url[0]
        if isinstance(url, str) and url.startswith("http"):
            return url
    except Exception:
        pass
    return ""


def lyric_kugou(song_hash):
    s = _session()
    try:
        resp = s.get(
            f"https://krcs.kugou.com/search?ver=1&man=yes&client=mobi&hash={song_hash}",
            timeout=10,
        )
        candidates = resp.json().get("candidate", [])
        if not candidates:
            return ""
        lid = candidates[0]["id"]
        lver = candidates[0]["ver"]
        resp2 = s.get(
            f"https://lyrics.kugou.com/download?ver=1&client=pc&id={lid}&fmt=lrc&charset=utf8&lver={lver}",
            timeout=10,
        )
        return resp2.json().get("content", "")
    except Exception:
        return ""


# ────────────────────── 汽水 ──────────────────────

_QISHUI_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1"


def search_qishui(keyword, limit=30):
    s = _session()
    s.headers["User-Agent"] = "okhttp/3.10.0.1"
    s.headers["Accept"] = "application/json"
    try:
        params = {
            "device_platform": "android", "os": "android", "ssmix": "a",
            "aid": "386088", "app_name": "luna", "version_code": "100198030",
            "version_name": "19.8.0", "channel": "xiaomi_8478_64",
            "device_type": "ABR-AL80", "device_brand": "HUAWEI", "language": "zh",
            "os_api": "35", "os_version": "15", "device_id": "7422961390965491718",
            "iid": "4666143", "q": keyword, "count": str(limit),
            "cursor": "0", "_rticket": str(int(time.time() * 1000)),
        }
        resp = s.get("https://api.qishui.com/luna/search/track", params=params, timeout=10)
        groups = resp.json().get("result_groups", [])
        songs = []
        for group in groups:
            for item in group.get("data", []):
                track = item.get("entity", {}).get("track", {})
                songs.append(
                    {
                        "platform": "qishui",
                        "song_id": str(track.get("id", "")),
                        "title": track.get("name", ""),
                        "artist": " / ".join(
                            a.get("name", "") for a in track.get("artists", []) if isinstance(a, dict)
                        ),
                        "album": track.get("album", {}).get("name", "") if isinstance(track.get("album"), dict) else "",
                        "duration": int(float(track.get("duration", "0") or "0")),
                    }
                )
        return songs
    except Exception:
        return []


def download_qishui(track_id):
    s = _session()
    s.headers["User-Agent"] = _QISHUI_UA
    try:
        resp = s.get(
            f"https://music.douyin.com/qishui/share/track?track_id={track_id}",
            timeout=10,
        )
        m = re.search(r'_ROUTER_DATA\s*=\s*({.*?});', resp.text, re.S)
        if not m:
            return ""
        meta = json.loads(m.group(1))
        audio = (
            meta.get("loaderData", {})
            .get("track_page", {})
            .get("audioWithLyricsOption", {})
        )
        url = audio.get("url", "").replace("\\u002F", "/").replace("%7C", "|").replace("%3D", "=")
        return url if url.startswith("http") else ""
    except Exception:
        return ""


def lyric_qishui(track_id):
    s = _session()
    s.headers["User-Agent"] = _QISHUI_UA
    try:
        resp = s.get(
            f"https://music.douyin.com/qishui/share/track?track_id={track_id}",
            timeout=10,
        )
        m = re.search(r'_ROUTER_DATA\s*=\s*({.*?});', resp.text, re.S)
        if not m:
            return ""
        meta = json.loads(m.group(1))
        sentences = (
            meta.get("loaderData", {})
            .get("track_page", {})
            .get("audioWithLyricsOption", {})
            .get("lyrics", {})
            .get("sentences", [])
        )
        lines = []
        for sent in sentences:
            ms = int(sent.get("startMs", 0))
            text = "".join(w.get("text", "") for w in sent.get("words", []) if isinstance(w, dict))
            lines.append(f"[{ms // 60000:02d}:{(ms % 60000) // 1000:02d}.{ms % 1000:03d}]{text}")
        return "\n".join(lines)
    except Exception:
        return ""


# ────────────────────── 统一接口 ──────────────────────

_PLATFORMS = {
    "netease": (search_netease, download_netease, lyric_netease),
    "kugou": (search_kugou, download_kugou, lyric_kugou),
    "qishui": (search_qishui, download_qishui, lyric_qishui),
}

_PLATFORM_NAMES = {"netease": "网易云", "kugou": "酷狗", "qishui": "汽水"}


def search_all(keyword, platforms=None):
    platforms = platforms or list(_PLATFORMS.keys())
    results = []
    for p in platforms:
        if p in _PLATFORMS:
            results.extend(_PLATFORMS[p][0](keyword))
    return results


def search(platform, keyword):
    if platform in _PLATFORMS:
        return _PLATFORMS[platform][0](keyword)
    return []


def get_download_url(item):
    p = item.get("platform", "")
    if p in _PLATFORMS:
        return _PLATFORMS[p][1](item.get("song_id", ""))
    return ""


def get_lyric(item):
    p = item.get("platform", "")
    if p in _PLATFORMS:
        return _PLATFORMS[p][2](item.get("song_id", ""))
    return ""


def platform_name(key):
    return _PLATFORM_NAMES.get(key, key)