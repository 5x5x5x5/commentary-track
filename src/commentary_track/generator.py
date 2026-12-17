"""Commentary generation, provider-agnostic.

Two-pass design: one call sketches the whole track (voice, themes, running
bits) so chapters stay coherent; then one call per chapter writes timed cues.
All model access goes through a Backend (see backends.py), so any registered
inference provider can drive it.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass

from .backends import AnthropicBackend, Backend
from .models import ChapterCommentary, CommentaryCue, Usage  # noqa: F401  (re-exported)
from .personas import PERSONAS
from .scenes import Chapter, Gap, quiet_gaps
from .srt import Cue, format_timestamp

DEFAULT_MODEL = "claude-opus-4-8"

# Comfortable commentary speaking rate, used to size cues to their gaps.
WORDS_PER_SECOND = 2.5
CHARS_PER_SECOND = 4.5  # for non-space-delimited scripts (CJK, Thai)
_CHAR_PACED_LANGUAGES = {"chinese", "japanese", "thai"}
_NO_SPACE_CHAR_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\u0e00-\u0e7f]")


def estimate_speech_seconds(text: str) -> float:
    """Estimate spoken duration in seconds for space- and non-space-delimited text."""
    cjk_chars = len(_NO_SPACE_CHAR_RE.findall(text))
    words = len(_NO_SPACE_CHAR_RE.sub(" ", text).split())
    return words / WORDS_PER_SECOND + cjk_chars / CHARS_PER_SECOND


@dataclass
class MovieInfo:
    title: str
    director: str | None = None
    year: int | None = None
    notes: str | None = None


class CommentaryGenerator:
    def __init__(
        self,
        movie: MovieInfo,
        persona: str,
        model: str = DEFAULT_MODEL,
        effort: str = "high",
        continuous: bool = False,
        language: str | None = None,
        client=None,
        backend: Backend | None = None,
    ):
        if persona not in PERSONAS:
            raise ValueError(f"unknown persona {persona!r}; choose from {sorted(PERSONAS)}")
        self.movie = movie
        self.persona = persona
        self.continuous = continuous
        self.language = language  # English name of the target language, or None
        self.backend = backend or AnthropicBackend(model, effort=effort, client=client)
        self.model = self.backend.model
        self.outline: str | None = None
        self.last_chapter_failed: bool = False

    # -- prompts ------------------------------------------------------------

    def _movie_brief(self) -> str:
        parts = [f"Film: {self.movie.title}"]
        if self.movie.year:
            parts.append(f"Year: {self.movie.year}")
        if self.movie.director:
            parts.append(f"Director: {self.movie.director}")
        return "\n".join(parts)

    def _system(self) -> str:
        text = (
            "You write commentary tracks for films that never got one.\n\n"
            f"{PERSONAS[self.persona]}\n\n"
            f"{self._movie_brief()}\n\n"
            "Ground rules:\n"
            "- This is a creative, clearly-fictional commentary. Draw on what is publicly "
            "known about the film, its production, and its reception; where you invent "
            "anecdotes, keep them plausible and in the spirit of the real production — never "
            "invent damaging or embarrassing claims about real people.\n"
            "- Write spoken language: contractions, incomplete sentences, asides. No headers, "
            "no lists, no stage directions.\n"
        )
        if self.continuous:
            text += (
                "- The film's audio is MUTED. You are a replacement soundtrack, not a "
                "companion: renarrate the action and paraphrase the dialogue in your own "
                "voice, wall to wall. The subtitle excerpts are your scene map for what "
                "happens when.\n"
                "- Keep momentum — a beat of silence is fine for effect, but the listener "
                "should never wonder if the track has stopped.\n"
            )
        else:
            text += (
                "- React to what is on screen at that timestamp; the dialogue excerpts tell "
                "you where you are in the film.\n"
                "- Vary the rhythm like a real commentary: sometimes dense, sometimes a "
                "single line, sometimes silence. Do not fill every gap.\n"
            )
        if self.language and self.language.lower() != "english":
            text += (
                f"- Write the ENTIRE commentary in {self.language}. Use natural spoken "
                f"{self.language} — idioms, rhythm, and register a native speaker would "
                "use on a real commentary track, never translated-sounding English. Keep "
                "the film's title and proper names as-is unless a well-known localized "
                "form exists. The dialogue excerpts may be in another language; your "
                f"commentary stays in {self.language}.\n"
            )
        if self.movie.notes:
            text += f"\nProduction notes supplied by the user (treat as canon):\n{self.movie.notes}\n"
        if self.outline:
            text += f"\nTrack outline (keep the whole commentary consistent with this):\n{self.outline}\n"
        return text

    # -- generation ---------------------------------------------------------

    def plan_outline(self) -> str:
        """One up-front call that sketches the whole track for coherence."""
        self.outline = self.backend.text(
            self._system(),
            (
                "Before recording, sketch a plan for the full commentary track: the "
                "speaker's voice and mood, 3-5 themes to return to, any running bits "
                "and where they should pay off, and a few anecdote seeds. Plain prose, "
                "under 400 words. This plan is for you — the listener never sees it."
            ),
            max_tokens=4000,
        )
        return self.outline

    def _windows(self, chapter: Chapter) -> list[Gap]:
        """Where the speaker may talk: quiet gaps normally, the whole chapter in continuous mode."""
        if self.continuous:
            return [Gap(chapter.start, chapter.end)]
        return quiet_gaps(chapter)

    def chapter_cues(self, chapter: Chapter, total_chapters: int) -> list[Cue]:
        self.last_chapter_failed = False
        gaps = self._windows(chapter)
        if not gaps:
            return []
        parsed = self.backend.structured(
            self._system(),
            self._chapter_prompt(chapter, total_chapters, gaps),
            max_tokens=16000 if self.continuous else 8000,
        )
        if parsed is None:
            self.last_chapter_failed = True
            print(
                f"warning: chapter {chapter.index + 1} returned unparseable output; skipping",
                file=sys.stderr,
            )
            return []
        return self._fit_to_gaps(parsed.cues, gaps)

    def estimate_usage(self, chapters: list[Chapter], *, caches_system: bool = False) -> Usage:
        """Heuristic token estimate for --dry-run (zero API calls)."""
        chars_per_tok = 2.0 if self._is_char_paced() else 4.0
        sys_tokens = len(self._system()) / chars_per_tok
        outline_out = 350.0
        total_in = sys_tokens + 75.0
        total_out = outline_out
        total_cached = 0.0

        shared_sys = sys_tokens + (0.0 if self.outline else outline_out)
        fill = 0.90 if self.continuous else 0.55
        active_chapters = 0
        for ch in chapters:
            gaps = self._windows(ch)
            if not gaps:
                continue
            prompt = self._chapter_prompt(ch, len(chapters), gaps)
            total_in += shared_sys + len(prompt) / chars_per_tok
            if caches_system and active_chapters > 0:
                total_cached += shared_sys
            room = sum(g.duration for g in gaps)
            total_out += room * fill * 3.5
            active_chapters += 1

        return Usage(
            input_tokens=round(total_in),
            output_tokens=round(total_out),
            cached_tokens=round(total_cached),
        )

    def _is_char_paced(self) -> bool:
        return bool(self.language and self.language.lower() in _CHAR_PACED_LANGUAGES)

    def _chapter_prompt(self, chapter: Chapter, total: int, gaps: list[Gap]) -> str:
        ts = format_timestamp
        dialogue = self._dialogue_excerpt(chapter)
        header = (
            f"Record chapter {chapter.index + 1} of {total}, covering {ts(chapter.start)} to "
            f"{ts(chapter.end)}.\n\n"
            f"Dialogue in this chapter (excerpt):\n{dialogue}\n\n"
        )
        rate, unit = (
            (CHARS_PER_SECOND, "characters")
            if self._is_char_paced()
            else (WORDS_PER_SECOND, "words")
        )
        if self.continuous:
            return header + (
                "The film's audio is muted — narrate this whole chapter wall to wall. Break "
                "the narration into cues of one to a few sentences each, back to back in "
                "time order, together covering the chapter with only brief breaths between "
                f"them. Size each cue at about {rate} {unit} per second. Use "
                "seconds from film start for start_seconds/end_seconds. Land your "
                "paraphrased dialogue near the timestamps where the real lines occur."
            )
        gap_lines = "\n".join(
            f"- {ts(g.start)} to {ts(g.end)} ({g.duration:.0f}s, room for ~{int(g.duration * rate)} {unit})"
            for g in gaps
        )
        return header + (
            f"Quiet windows where you may speak (never talk over dialogue):\n{gap_lines}\n\n"
            "Write the commentary cues for this chapter. Each cue must sit entirely inside "
            f"one quiet window, and its length must fit the window at about {rate} {unit} "
            "per second. Use seconds from film start for start_seconds/end_seconds. Leave "
            "some windows empty — silence is part of the track."
        )

    def _dialogue_excerpt(self, chapter: Chapter, max_lines: int = 90) -> str:
        cues = chapter.cues
        if not cues:
            return "(no dialogue in this chapter)"
        if len(cues) > max_lines:
            step = len(cues) / max_lines
            cues = [cues[int(i * step)] for i in range(max_lines)]
        return "\n".join(f"[{format_timestamp(c.start)}] {c.text}" for c in cues)

    # -- post-processing ----------------------------------------------------

    @staticmethod
    def _fit_to_gaps(raw: list[CommentaryCue], gaps: list[Gap]) -> list[Cue]:
        """Snap model cues into the quiet windows and drop anything that can't fit."""
        fitted: list[Cue] = []
        for item in sorted(raw, key=lambda c: c.start_seconds):
            text = " ".join(item.text.split())
            if not text:
                continue
            gap = next(
                (g for g in gaps if g.start - 0.75 <= item.start_seconds < g.end), None
            )
            if gap is None:
                continue
            start = max(item.start_seconds, gap.start)
            if fitted and start < fitted[-1].end:
                start = fitted[-1].end + 0.25
            if start >= gap.end:
                continue
            min_needed = estimate_speech_seconds(text) / 1.15  # ~172 wpm fast-read floor
            if start + min_needed > gap.end:
                continue
            end = min(max(item.end_seconds, start + min_needed), gap.end)
            if end - start < 1.0:
                continue
            fitted.append(Cue(round(start, 3), round(end, 3), text))
        return fitted
