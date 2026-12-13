import difflib
import os
import re
import time

from PySide6.QtCore import QThread, Signal

from core.library import _read_tags
from core.search import get_lyric, platform_name, search_platform

_PUNCT = re.compile(r"[\s\-_·、,，.。!！?？:：;；'\"“”‘’()（）\[\]【】<>《》/\\|+&~`^*]+")
_BRACKET = re.compile(r"[\(（\[【].*?[\)）\]】]")
_YEAR = re.compile(r"(?:19|20)\d{2}")
_TIME_TAG = re.compile(r"\[\d{1,2}:\d{1,2}(?:[.:]\d{1,3})?\]")


def normalize(text):
    return _PUNCT.sub("", str(text or "").lower())


def _variants(text):
    """同一首歌名/歌手的多种写法：原样、去括号、去年份、两者都去。"""
    raw = str(text or "")
    out = []
    for candidate in (
        raw,
        _BRACKET.sub(" ", raw),
        _YEAR.sub(" ", raw),
        _YEAR.sub(" ", _BRACKET.sub(" ", raw)),
    ):
        norm = normalize(candidate)
        if norm and norm not in out:
            out.append(norm)
    if "/" in raw:
        first = normalize(raw.split("/")[0])
        if first and first not in out:
            out.append(first)
    return out or [""]


def similar(a, b):
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def best_similar(a, b):
    """取多种写法里最相似的一对。"""
    return max((similar(x, y) for x in _variants(a) for y in _variants(b)), default=0.0)


def lyric_path_for(audio_path):
    return os.path.splitext(audio_path)[0] + ".lrc"


def find_lyric(audio_path):
    base = os.path.splitext(audio_path)[0]
    for ext in (".lrc", ".LRC"):
        p = base + ext
        if os.path.exists(p) and os.path.getsize(p) > 20:
            return p
    return ""


def read_lyric(audio_path):
    p = find_lyric(audio_path)
    if not p:
        return ""
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            with open(p, "r", encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
        except OSError:
            return ""
    return ""


def count_lines(text):
    """带时间轴的歌词行数。"""
    return len(_TIME_TAG.findall(text or ""))


def is_useful(text, min_lines=5):
    return count_lines(text) >= min_lines


def save_lyric(audio_path, text):
    """把歌词写到歌曲同目录的同名 .lrc，返回路径。"""
    path = lyric_path_for(audio_path)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.strip() + "\n")
    return path


def local_meta(audio_path, title="", artist=""):
    """收集用于搜索的歌名/歌手/时长：界面传入、文件标签、文件名三路兜底。"""
    try:
        info = _read_tags(audio_path)
    except Exception:
        info = {}
    fname = os.path.splitext(os.path.basename(audio_path))[0]
    file_artist, file_title = "", fname
    if " - " in fname:
        file_artist, file_title = fname.split(" - ", 1)
    tag_title = info.get("title") or ""
    tag_artist = info.get("artist") or ""
    if tag_title == fname:
        tag_title = ""
    if tag_artist in ("", "未知歌手"):
        tag_artist = ""

    raw_title = title or tag_title or file_title
    raw_artist = artist if artist not in ("未知歌手", "未知") else (tag_artist or file_artist)
    return {
        "title": raw_title,
        "artist": raw_artist,
        "file_title": file_title,
        "file_artist": file_artist,
        "duration": int(info.get("duration") or 0),
    }


def score_candidate(title, artist, cand, duration=0):
    t_sim = best_similar(title, cand.get("title"))
    if not artist:
        score = t_sim
    else:
        a_sim = best_similar(artist, cand.get("artist"))
        score = t_sim * 0.78 + a_sim * 0.22
        if a_sim < 0.34:
            score *= 0.82
    if duration and cand.get("duration"):
        diff = abs(int(cand["duration"]) - int(duration)) / 1000.0
        if diff <= 3:
            score += 0.05
        elif diff > 25:
            score -= 0.08
    return round(max(0.0, min(1.0, score)), 3)


def rank_candidates(title, artist, duration=0, platforms=("netease", "kugou", "qq"), limit=30,
                    alt_title="", keyword=""):
    """按关键词在各平台搜索并按匹配度排序，返回 (歌曲列表, 错误信息)。

    keyword 只用于给平台下搜索词，打分仍用 title / artist，避免把关键词拆错。
    """
    keyword = keyword.strip() or (f"{title} {artist}".strip() if artist else title)
    out, errors, seen = [], [], set()
    for p in platforms:
        songs, err = search_platform(p, keyword)
        if err and not songs:
            errors.append(f"{platform_name(p)}：{err}")
            continue
        for s in songs:
            key = (p, s.get("song_id"))
            if key in seen:
                continue
            seen.add(key)
            s = dict(s)
            s["score"] = score_candidate(title, artist, s, duration)
            if alt_title and alt_title != title:
                s["score"] = max(s["score"], score_candidate(alt_title, artist, s, duration))
            out.append(s)
    out.sort(key=lambda x: -x["score"])
    return out[:limit], "；".join(errors)


class AutoLyricWorker(QThread):
    """换歌时后台找歌词：搜索 → 校验 → 写入同名 .lrc。"""

    done = Signal(str, bool, str)

    def __init__(self, audio_path, title="", artist="", min_score=0.8):
        super().__init__()
        self._path = audio_path
        self._title = title
        self._artist = artist
        self._min_score = min_score

    def run(self):
        try:
            meta = local_meta(self._path, self._title, self._artist)
            cands, _err = rank_candidates(
                meta["title"], meta["artist"], meta["duration"], alt_title=meta["file_title"]
            )
            if not cands:
                self.done.emit(self._path, False, "未搜到候选歌词")
                return
            best = cands[0]
            if best["score"] < self._min_score:
                self.done.emit(
                    self._path, False,
                    f"最佳匹配仅 {int(best['score'] * 100)}%（{best.get('title', '')} - "
                    f"{best.get('artist', '')}），未自动使用",
                )
                return
            # 前几名匹配度常并列（同曲多版本/多平台），逐条取歌词，第一条有完整时间轴的采用。
            # 平台侧偶发空响应（限流），整轮失败后再退避重试一轮。
            for attempt in range(2):
                for cand in cands[:5]:
                    if cand["score"] < self._min_score:
                        break
                    text = get_lyric(cand) or ""
                    if not is_useful(text):
                        time.sleep(0.4)
                        text = get_lyric(cand) or ""
                    if not is_useful(text):
                        continue
                    save_lyric(self._path, text)
                    self.done.emit(
                        self._path, True,
                        f"{platform_name(cand.get('platform', ''))}《{cand.get('title', '')}》"
                        f" {int(cand['score'] * 100)}%",
                    )
                    return
                if attempt == 0:
                    time.sleep(1.5)
            self.done.emit(self._path, False, "候选曲目都没有可用的时间轴歌词（可能被平台限流，稍后可在菜单里重试）")
        except Exception as exc:
            self.done.emit(self._path, False, f"歌词下载异常：{exc}")
