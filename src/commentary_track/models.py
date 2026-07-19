"""Shared output schema for generated commentary."""

from pydantic import BaseModel, Field


class CommentaryCue(BaseModel):
    start_seconds: float = Field(description="When this remark begins, in seconds from film start")
    end_seconds: float = Field(description="When this remark ends, in seconds from film start")
    text: str = Field(description="What is said, as spoken prose. No stage directions.")


class ChapterCommentary(BaseModel):
    cues: list[CommentaryCue]
