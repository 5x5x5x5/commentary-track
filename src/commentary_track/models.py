"""Shared output schema and usage tracking for generated commentary."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field


class CommentaryCue(BaseModel):
    start_seconds: float = Field(description="When this remark begins, in seconds from film start")
    end_seconds: float = Field(description="When this remark ends, in seconds from film start")
    text: str = Field(description="What is said, as spoken prose. No stage directions.")


class ChapterCommentary(BaseModel):
    cues: list[CommentaryCue]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cached_tokens + other.cached_tokens,
        )

    def to_dict(self) -> dict[str, int]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> Usage:
        if not data:
            return cls()
        return cls(
            input_tokens=int(data.get("input_tokens", 0)),
            output_tokens=int(data.get("output_tokens", 0)),
            cached_tokens=int(data.get("cached_tokens", 0)),
        )
