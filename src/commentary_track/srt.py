"""Parsing and writing of SubRip (.srt) and WebVTT (.vtt) subtitle files.

Timestamps are handled internally as float seconds from the start of the film.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_TIMESTAMP_RE = re.compile(
    r"(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2})[,.](?P<ms>\d{1,3})"
)
_ARROW_RE = re.compile(
    r"(?P<start>\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(?P<end>\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})"
)
_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>|\{\\[^}]*\}")


@dataclass
class Cue:
    start: float  # seconds
    end: float    # seconds
    text: str

    @property
    def duration(self) -> float:
        return self.end - self.start


def parse_timestamp(value: str) -> float:
    m = _TIMESTAMP_RE.fullmatch(value.strip())
    if not m:
        raise ValueError(f"invalid timestamp: {value!r}")
    ms = int(m.group("ms").ljust(3, "0"))
    return int(m.group("h")) * 3600 + int(m.group("m")) * 60 + int(m.group("s")) + ms / 1000.0


def format_timestamp(seconds: float, *, vtt: bool = False) -> str:
    if seconds < 0:
        seconds = 0.0
    total_ms = round(seconds * 1000)
    h, rem = divmod(total_ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    sep = "." if vtt else ","
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def parse_srt(text: str) -> list[Cue]:
    """Parse .srt content into cues. Tolerates missing index lines and BOMs."""
    text = text.lstrip("﻿")
    cues: list[Cue] = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln.strip("\r") for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        arrow_idx = next((i for i, ln in enumerate(lines) if _ARROW_RE.search(ln)), None)
        if arrow_idx is None:
            continue
        m = _ARROW_RE.search(lines[arrow_idx])
        assert m is not None
        body = " ".join(lines[arrow_idx + 1:])
        body = _TAG_RE.sub("", body).strip()
        if not body:
            continue
        cues.append(Cue(parse_timestamp(m.group("start")), parse_timestamp(m.group("end")), body))
    cues.sort(key=lambda c: c.start)
    return cues


def format_srt(cues: list[Cue]) -> str:
    blocks = []
    for i, cue in enumerate(cues, start=1):
        blocks.append(
            f"{i}\n{format_timestamp(cue.start)} --> {format_timestamp(cue.end)}\n{cue.text}"
        )
    return "\n\n".join(blocks) + "\n"


def format_vtt(cues: list[Cue]) -> str:
    blocks = ["WEBVTT"]
    for cue in cues:
        blocks.append(
            f"{format_timestamp(cue.start, vtt=True)} --> {format_timestamp(cue.end, vtt=True)}\n{cue.text}"
        )
    return "\n\n".join(blocks) + "\n"
