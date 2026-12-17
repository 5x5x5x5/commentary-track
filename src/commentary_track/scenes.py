"""Split a film into chapters and find the quiet gaps where commentary fits."""

from __future__ import annotations

from dataclasses import dataclass, field

from .srt import Cue


@dataclass
class Gap:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class Chapter:
    index: int
    start: float
    end: float
    cues: list[Cue] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


def split_chapters(
    cues: list[Cue],
    target_minutes: float = 10.0,
    min_cut_gap: float = 2.0,
) -> list[Chapter]:
    """Split dialogue cues into roughly target-length chapters.

    A chapter boundary is only placed in a gap between cues of at least
    ``min_cut_gap`` seconds, so we never cut mid-exchange.
    """
    if not cues:
        return []
    if target_minutes <= 0:
        raise ValueError("target_minutes must be positive")
    target = target_minutes * 60
    chapters: list[Chapter] = []
    current: list[Cue] = [cues[0]]
    chapter_start = 0.0
    running_end = cues[0].end
    for cue in cues[1:]:
        gap = cue.start - running_end
        elapsed = running_end - chapter_start
        if elapsed >= target and gap >= min_cut_gap:
            boundary = running_end + gap / 2
            chapters.append(Chapter(len(chapters), chapter_start, boundary, current))
            chapter_start = boundary
            current = [cue]
            running_end = cue.end
        else:
            current.append(cue)
            if cue.end > running_end:
                running_end = cue.end
    chapters.append(Chapter(len(chapters), chapter_start, running_end, current))
    return chapters


def chapters_from_runtime(runtime_seconds: float, target_minutes: float = 10.0) -> list[Chapter]:
    """Chapters for a film with no subtitle file — evenly split the runtime."""
    if runtime_seconds <= 0:
        raise ValueError("runtime_seconds must be positive")
    if target_minutes <= 0:
        raise ValueError("target_minutes must be positive")
    target = target_minutes * 60
    count = max(1, round(runtime_seconds / target))
    length = runtime_seconds / count
    return [Chapter(i, i * length, (i + 1) * length) for i in range(count)]


def quiet_gaps(chapter: Chapter, min_gap: float = 4.0, max_gaps: int = 16) -> list[Gap]:
    """Windows within a chapter where nobody is talking.

    Includes the stretch before the first cue and after the last one, merging
    overlapping dialogue cues so nested lines never produce false quiet gaps.
    If the chapter has no dialogue at all, the whole chapter is one gap.
    Returns at most ``max_gaps`` gaps, keeping the longest in time order.
    """
    if not chapter.cues:
        return [Gap(chapter.start, chapter.end)]
    gaps: list[Gap] = []
    busy_end = chapter.start
    for cue in chapter.cues:
        cue_start = min(cue.start, chapter.end)
        if cue_start - busy_end >= min_gap:
            gaps.append(Gap(busy_end, cue_start))
        if cue.end > busy_end:
            busy_end = min(cue.end, chapter.end)
    if chapter.end - busy_end >= min_gap:
        gaps.append(Gap(busy_end, chapter.end))
    if len(gaps) > max_gaps:
        keep = set(
            id(g) for g in sorted(gaps, key=lambda g: g.duration, reverse=True)[:max_gaps]
        )
        gaps = [g for g in gaps if id(g) in keep]
    return gaps
