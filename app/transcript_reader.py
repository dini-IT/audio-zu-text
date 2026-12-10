# SPDX-License-Identifier: AGPL-3.0-only
"""Read noScribe's audio bookmarks without sending exported HTML to the browser."""
import re
from dataclasses import dataclass
from html.parser import HTMLParser


BOOKMARK = re.compile(r"ts_(\d{1,12})_(\d{1,12})_(.*)")
TIMESTAMP = re.compile(r"\[(\d{2,4}):([0-5]\d):([0-5]\d)\]")
HEADER = re.compile(
    r"\A(?:[^\n]+\n+)?(Transcribed with noScribe[^\n]*\n+Audio file:[^\n]*"
    r"(?:\n+\(Language:[^\n]*\))?)(?:\n+|$)"
)


@dataclass
class Cue:
    text: str
    start_ms: int | None


@dataclass
class Passage:
    cues: list[Cue]

    @property
    def start_ms(self):
        return self.cues[0].start_ms

    @property
    def label(self):
        if self.start_ms is None:
            return ""
        minutes, seconds = divmod(self.start_ms // 1000, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"


class Bookmarks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.passages = []
        self.parts = []
        self.bookmark = None
        self.new_paragraph = True
        self.speaker = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.bookmark = BOOKMARK.fullmatch(dict(attrs).get("name") or "")
            self.parts = []
        elif tag == "p":
            self.new_paragraph = True
        elif tag == "br" and self.bookmark:
            self.parts.append(" ")

    def handle_data(self, data):
        if self.bookmark:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag != "a" or not self.bookmark:
            return
        start, end, speaker = self.bookmark.groups()
        self.bookmark = None
        text = " ".join(TIMESTAMP.sub("", "".join(self.parts)).split())
        start = int(start)
        if not text or int(end) < start:
            return
        new_passage = self.new_paragraph or speaker != self.speaker or not self.passages
        if not new_passage:
            previous = self.passages[-1]
            elapsed = start - previous.start_ms
            new_passage = elapsed >= 50_000 or (elapsed >= 25_000 and previous.cues[-1].text.endswith((".", "!", "?")))
        if new_passage:
            self.passages.append(Passage([]))
        self.passages[-1].cues.append(Cue(text, start))
        self.speaker = speaker
        self.new_paragraph = False


def plain_passages(text):
    passages = []
    for line in text.splitlines():
        start = None
        offset = 0
        for stamp in TIMESTAMP.finditer(line):
            words = line[offset:stamp.start()].strip()
            if words:
                passages.append(Passage([Cue(words, start)]))
            hours, minutes, seconds = map(int, stamp.groups())
            start = ((hours * 60 + minutes) * 60 + seconds) * 1000
            offset = stamp.end()
        if words := line[offset:].strip():
            passages.append(Passage([Cue(words, start)]))
    return passages


def read_transcript(text, html):
    text = text.strip().replace("\r\n", "\n")
    header = HEADER.match(text)
    details = header[1] if header else ""
    body = text[header.end():] if header else text
    parser = Bookmarks()
    if html:
        parser.feed(html)
        parser.close()
    cues = [cue for passage in parser.passages for cue in passage.cues]
    # Some old exports mix bookmarked and unbookmarked speech. Prefer all the
    # words over partial, high-resolution timing in those recordings.
    if cues and all(a.start_ms <= b.start_ms for a, b in zip(cues, cues[1:])):
        words = "".join("".join(cue.text.split()) for cue in cues)
        if words == "".join(TIMESTAMP.sub("", body).split()):
            return parser.passages, details
    return plain_passages(body), details
