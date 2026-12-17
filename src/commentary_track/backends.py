"""Inference backends.

Two wire protocols cover every provider in the registry: the native Anthropic
SDK (prompt caching, adaptive thinking, structured parse) and the
OpenAI-compatible chat API spoken by everyone else (OpenAI, Google, DeepSeek,
Mistral, xAI, OpenRouter, Groq, Together, Fireworks, DeepInfra).
"""

from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod

from pydantic import ValidationError

from .models import ChapterCommentary
from .providers import Provider


class Backend(ABC):
    model: str

    @abstractmethod
    def text(self, system: str, user: str, max_tokens: int) -> str:
        """Plain prose completion."""

    @abstractmethod
    def structured(self, system: str, user: str, max_tokens: int) -> ChapterCommentary | None:
        """Chapter cues as validated structured output; None if unparseable."""


def _is_bad_request(err: Exception) -> bool:
    """True for 400/422 client parameter errors, False for auth/rate-limit/network errors."""
    return (
        type(err).__name__ in ("BadRequestError", "UnprocessableEntityError")
        or getattr(err, "status_code", None) in (400, 422)
    )


class AnthropicBackend(Backend):
    def __init__(self, model: str, effort: str = "high", client=None):
        self.model = model
        self.effort = effort
        self._client = client
        self._use_thinking = True

    @property
    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    def _system(self, system: str) -> list[dict]:
        # Identical across chapter calls, so cache it.
        return [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]

    def _call(self, fn, **kwargs):
        if self._use_thinking:
            try:
                return fn(
                    thinking={"type": "adaptive"},
                    output_config={"effort": self.effort},
                    **kwargs,
                )
            except Exception as err:
                if not _is_bad_request(err):
                    raise
                self._use_thinking = False
        return fn(**kwargs)

    def text(self, system: str, user: str, max_tokens: int) -> str:
        response = self._call(
            self.client.messages.create,
            model=self.model,
            max_tokens=max_tokens,
            system=self._system(system),
            messages=[{"role": "user", "content": user}],
        )
        return next(b.text for b in response.content if b.type == "text")

    def structured(self, system: str, user: str, max_tokens: int) -> ChapterCommentary | None:
        response = self._call(
            self.client.messages.parse,
            model=self.model,
            max_tokens=max_tokens,
            system=self._system(system),
            messages=[{"role": "user", "content": user}],
            output_format=ChapterCommentary,
        )
        return response.parsed_output


# Effort levels map onto OpenAI-style reasoning effort where supported.
_REASONING_EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}

_JSON_INSTRUCTION = (
    'Respond with ONLY a JSON object of the form {"cues": [{"start_seconds": <number>, '
    '"end_seconds": <number>, "text": "<spoken line>"}]} — no prose before or after, '
    "no code fences."
)


class OpenAICompatBackend(Backend):
    def __init__(
        self,
        provider: Provider,
        model: str,
        effort: str = "high",
        api_key: str | None = None,
        client=None,
    ):
        self.provider = provider
        self.model = model
        self.effort = effort
        self._use_reasoning = provider.name == "openai"
        if client is not None:
            self.client = client
        else:
            from openai import OpenAI

            key = api_key or os.environ.get(provider.env_key)
            if not key:
                raise RuntimeError(
                    f"provider {provider.name!r} needs {provider.env_key} set in the environment"
                )
            self.client = OpenAI(api_key=key, base_url=provider.base_url)

    def _create(self, messages: list[dict], max_tokens: int, **extra):
        if self._use_reasoning:
            # gpt-5.x are reasoning models: they take max_completion_tokens
            # and honor reasoning_effort. Fall back once on 400 for non-reasoning models.
            try:
                return self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    max_completion_tokens=max_tokens,
                    reasoning_effort=_REASONING_EFFORT[self.effort],
                    **extra,
                )
            except Exception as err:
                if not _is_bad_request(err):
                    raise
                self._use_reasoning = False
        return self.client.chat.completions.create(
            model=self.model, messages=messages, max_tokens=max_tokens, **extra
        )

    def text(self, system: str, user: str, max_tokens: int) -> str:
        response = self._create(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens,
        )
        return response.choices[0].message.content or ""

    def structured(self, system: str, user: str, max_tokens: int) -> ChapterCommentary | None:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"{user}\n\n{_JSON_INSTRUCTION}"},
        ]
        # JSON mode is the widest-compat structured path; some providers or
        # models reject response_format with 400/422, so fall back to plain text
        # plus tolerant extraction without retrying auth or rate-limit errors.
        try:
            response = self._create(messages, max_tokens, response_format={"type": "json_object"})
        except Exception as err:
            if not _is_bad_request(err):
                raise
            response = self._create(messages, max_tokens)
        return extract_chapter_json(response.choices[0].message.content or "")


def extract_chapter_json(text: str) -> ChapterCommentary | None:
    """Pull a ChapterCommentary out of possibly-messy model output."""
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        return ChapterCommentary.model_validate(json.loads(text[start : end + 1]))
    except (json.JSONDecodeError, ValidationError):
        return None


def backend_for(provider: Provider, model: str, effort: str) -> Backend:
    if provider.kind == "anthropic":
        return AnthropicBackend(model, effort=effort)
    return OpenAICompatBackend(provider, model, effort=effort)
