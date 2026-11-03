import re


class Lyric:
    def __init__(self):
        self.lines = []

    def parse(self, text):
        self.lines = []
        if not text:
            return
        for m in re.finditer(r'\[(\d+):(\d+\.?\d*)\](.*?)(?=\[|$)', text, re.S):
            mm, ss, content = m.group(1), m.group(2), m.group(3).strip()
            if content:
                self.lines.append((int(mm) * 60000 + int(float(ss) * 1000), content))
        self.lines.sort(key=lambda x: x[0])

    def at_time(self, ms):
        idx = -1
        for i, (t, _) in enumerate(self.lines):
            if t <= ms:
                idx = i
            else:
                break
        return idx

    def is_empty(self):
        return len(self.lines) == 0