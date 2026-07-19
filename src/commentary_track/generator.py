"""Claude-powered commentary generation.

Two-pass design: one call sketches the whole track (voice, themes, running
bits) so chapters stay coherent; then one call per chapter writes timed cues
constrained to the quiet gaps in the dialogue.
"""

from __future__ import annotations

from dataclasses import dataclass

import anthropic
from pydantic import BaseModel, Field

from .personas import PERSONAS
from .scenes import Chapter, Gap, quiet_gaps
from .srt import Cue, format_timestamp

DEFAULT_MODEL = "claude-opus-4-8"

# Comfortable commentary speaking rate, used to size cues to their gaps.
WORDS_PER_SECOND = 2.5


class CommentaryCue(BaseModel):
    start_seconds: float = Field(description="When this remark begins, in seconds from film start")
    end_seconds: float = Field(description="When this remark ends, in seconds from film start")
    text: str = Field(description="What is said, as spoken prose. No stage directions.")


class ChapterCommentary(BaseModel):
    cues: list[CommentaryCue]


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
        client: anthropic.Anthropic | None = None,
    ):
        if persona not in PERSONAS:
            raise ValueError(f"unknown persona {persona!r}; choose from {sorted(PERSONAS)}")
        self.movie = movie
        self.persona = persona
        self.model = model
        self.effort = effort
        self.continuous = continuous
        self.client = client or anthropic.Anthropic()
        self.outline: str | None = None

    # -- prompts ------------------------------------------------------------

    def _movie_brief(self) -> str:
        parts = [f"Film: {self.movie.title}"]
        if self.movie.year:
            parts.append(f"Year: {self.movie.year}")
        if self.movie.director:
            parts.append(f"Director: {self.movie.director}")
        return "\n".join(parts)

    def _system(self) -> list[dict]:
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
        if self.movie.notes:
            text += f"\nProduction notes supplied by the user (treat as canon):\n{self.movie.notes}\n"
        if self.outline:
            text += f"\nTrack outline (keep the whole commentary consistent with this):\n{self.outline}\n"
        # The system prompt is identical across chapter calls, so cache it.
        return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]

    # -- generation ---------------------------------------------------------

    def plan_outline(self) -> str:
        """One up-front call that sketches the whole track for coherence."""
        response = self.client.messages.create(
            model=self.model,
            max_tokens=4000,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            system=self._system(),
            messages=[
                {
                    "role": "user",
                    "content": (
                        "Before recording, sketch a plan for the full commentary track: the "
                        "speaker's voice and mood, 3-5 themes to return to, any running bits "
                        "and where they should pay off, and a few anecdote seeds. Plain prose, "
                        "under 400 words. This plan is for you — the listener never sees it."
                    ),
                }
            ],
        )
        self.outline = next(b.text for b in response.content if b.type == "text")
        return self.outline

    def _windows(self, chapter: Chapter) -> list[Gap]:
        """Where the speaker may talk: quiet gaps normally, the whole chapter in continuous mode."""
        if self.continuous:
            return [Gap(chapter.start, chapter.end)]
        return quiet_gaps(chapter)

    def chapter_cues(self, chapter: Chapter, total_chapters: int) -> list[Cue]:
        gaps = self._windows(chapter)
        if not gaps:
            return []
        response = self.client.messages.parse(
            model=self.model,
            max_tokens=16000 if self.continuous else 8000,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            system=self._system(),
            messages=[
                {"role": "user", "content": self._chapter_prompt(chapter, total_chapters, gaps)}
            ],
            output_format=ChapterCommentary,
        )
        parsed = response.parsed_output
        if parsed is None:
            return []
        return self._fit_to_gaps(parsed.cues, gaps)

    def _chapter_prompt(self, chapter: Chapter, total: int, gaps: list[Gap]) -> str:
        ts = format_timestamp
        dialogue = self._dialogue_excerpt(chapter)
        header = (
            f"Record chapter {chapter.index + 1} of {total}, covering {ts(chapter.start)} to "
            f"{ts(chapter.end)}.\n\n"
            f"Dialogue in this chapter (excerpt):\n{dialogue}\n\n"
        )
        if self.continuous:
            return header + (
                "The film's audio is muted — narrate this whole chapter wall to wall. Break "
                "the narration into cues of one to a few sentences each, back to back in "
                "time order, together covering the chapter with only brief breaths between "
                f"them. Size each cue at about {WORDS_PER_SECOND} words per second. Use "
                "seconds from film start for start_seconds/end_seconds. Land your "
                "paraphrased dialogue near the timestamps where the real lines occur."
            )
        gap_lines = "\n".join(
            f"- {ts(g.start)} to {ts(g.end)} ({g.duration:.0f}s, room for ~{int(g.duration * WORDS_PER_SECOND)} words)"
            for g in gaps
        )
        return header + (
            f"Quiet windows where you may speak (never talk over dialogue):\n{gap_lines}\n\n"
            "Write the commentary cues for this chapter. Each cue must sit entirely inside "
            "one quiet window, and its word count must fit the window at about "
            f"{WORDS_PER_SECOND} words per second. Use seconds from film start for "
            "start_seconds/end_seconds. Leave some windows empty — silence is part of the "
            "track."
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
            min_needed = len(text.split()) / (WORDS_PER_SECOND * 1.4)  # fast-read floor
            end = min(max(item.end_seconds, start + min_needed), gap.end)
            if end - start < 1.0:
                continue
            if fitted and start < fitted[-1].end:
                if fitted[-1].end + 1.0 >= end:
                    continue
                start = fitted[-1].end + 0.25
            fitted.append(Cue(round(start, 3), round(end, 3), text))
        return fitted
