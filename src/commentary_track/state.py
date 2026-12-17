"""Atomic checkpoint persistence and resume state for commentary runs."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .models import Usage
from .scenes import Chapter
from .srt import Cue

SCHEMA_VERSION = 2


def input_fingerprint(
    *,
    source: str,
    chapter_minutes: float,
    continuous: bool,
    style: str,
    language: str | None,
    notes: str | None,
) -> str:
    """Stable content hash of inputs that determine chaptering and generation."""
    payload = json.dumps(
        {
            "source": source,
            "chapter_minutes": chapter_minutes,
            "continuous": continuous,
            "style": style,
            "language": language or "English",
            "notes": notes or "",
        },
        sort_keys=True,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()[:16]


@dataclass
class Checkpoint:
    title: str
    style: str
    continuous: bool
    language: str
    provider: str
    model: str
    total_seconds: float
    fingerprint: str = ""
    outline: str | None = None
    outline_usage: Usage = field(default_factory=Usage)
    chapters: list[dict] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    @classmethod
    def fresh(
        cls,
        *,
        chapters: list[Chapter],
        title: str,
        style: str,
        continuous: bool,
        language: str,
        provider: str,
        model: str,
        total_seconds: float,
        fingerprint: str,
    ) -> Checkpoint:
        return cls(
            title=title,
            style=style,
            continuous=continuous,
            language=language,
            provider=provider,
            model=model,
            total_seconds=total_seconds,
            fingerprint=fingerprint,
            chapters=[
                {
                    "chapter": ch.index + 1,
                    "start": ch.start,
                    "end": ch.end,
                    "status": "pending",
                    "error": None,
                    "usage": Usage().to_dict(),
                    "cues": [],
                }
                for ch in chapters
            ],
        )

    def chapter_entry(self, chapter_num: int) -> dict | None:
        return next((c for c in self.chapters if c.get("chapter") == chapter_num), None)

    def set_chapter(
        self,
        ch: Chapter,
        *,
        status: str,
        cues: list[Cue],
        usage: Usage | None = None,
        error: str | None = None,
    ) -> None:
        entry = {
            "chapter": ch.index + 1,
            "start": ch.start,
            "end": ch.end,
            "status": status,
            "error": error,
            "usage": (usage or Usage()).to_dict(),
            "cues": [{"start": c.start, "end": c.end, "text": c.text} for c in cues],
        }
        for i, existing in enumerate(self.chapters):
            if existing.get("chapter") == entry["chapter"]:
                self.chapters[i] = entry
                return
        self.chapters.append(entry)
        self.chapters.sort(key=lambda c: c["chapter"])

    def total_usage(self) -> Usage:
        total = self.outline_usage
        for ch in self.chapters:
            total = total + Usage.from_dict(ch.get("usage"))
        return total

    def all_cues(self) -> list[Cue]:
        cues: list[Cue] = []
        for ch in sorted(self.chapters, key=lambda c: c["chapter"]):
            for item in ch.get("cues", []):
                cues.append(Cue(item["start"], item["end"], item["text"]))
        return cues

    def to_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "fingerprint": self.fingerprint,
            "title": self.title,
            "style": self.style,
            "continuous": self.continuous,
            "language": self.language,
            "provider": self.provider,
            "model": self.model,
            "total_seconds": self.total_seconds,
            "outline": self.outline,
            "outline_usage": self.outline_usage.to_dict(),
            "usage": self.total_usage().to_dict(),
            "chapters": self.chapters,
        }

    def save(self, path: Path) -> None:
        """Atomically write checkpoint JSON to disk."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: Path) -> Checkpoint:
        data = json.loads(path.read_text(encoding="utf-8"))
        chapters = []
        for ch in data.get("chapters", []):
            entry = dict(ch)
            if "status" not in entry:
                # Backward-compatible upgrade for v1 commentary.json files.
                entry["status"] = "ok" if entry.get("cues") else "failed"
            entry.setdefault("error", None)
            entry.setdefault("usage", Usage().to_dict())
            chapters.append(entry)
        return cls(
            schema_version=int(data.get("schema_version", 1)),
            fingerprint=data.get("fingerprint", ""),
            title=data.get("title", ""),
            style=data.get("style", ""),
            continuous=bool(data.get("continuous", False)),
            language=data.get("language", "English"),
            provider=data.get("provider", ""),
            model=data.get("model", ""),
            total_seconds=float(data.get("total_seconds", 0.0)),
            outline=data.get("outline"),
            outline_usage=Usage.from_dict(data.get("outline_usage")),
            chapters=chapters,
        )
