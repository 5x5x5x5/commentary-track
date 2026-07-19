"""Inference provider registry and the auto-picker.

Pricing is US$ per million tokens (input, output), as published July 2026 —
approximate and subject to change; ``None`` means unpublished/varies. Model
slugs are best-effort defaults; override any of them with ``--model`` (check
your provider's model list for the newest slugs).

Quality ordering is grounded in creative-writing benchmarks (EQ-Bench Creative
Writing, LMArena text), where Claude models lead by a wide margin, followed by
GPT-5.x and Gemini. Budget ordering is by output-token price.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

TIERS = ("quality", "balanced", "budget")


@dataclass(frozen=True)
class ModelChoice:
    id: str
    price_in: float | None   # $ / M input tokens
    price_out: float | None  # $ / M output tokens


@dataclass(frozen=True)
class Provider:
    name: str
    kind: str                 # "anthropic" (native SDK) or "openai" (OpenAI-compatible API)
    env_key: str
    base_url: str | None      # None = the SDK's default endpoint
    models: dict[str, ModelChoice]  # keyed by tier
    notes: str

    def model_for(self, tier: str) -> ModelChoice:
        return self.models[tier]

    @property
    def key_set(self) -> bool:
        return bool(os.environ.get(self.env_key))


def _p(name, kind, env_key, base_url, quality, balanced, budget, notes) -> Provider:
    return Provider(
        name=name,
        kind=kind,
        env_key=env_key,
        base_url=base_url,
        models={"quality": quality, "balanced": balanced, "budget": budget},
        notes=notes,
    )


PROVIDERS: dict[str, Provider] = {
    p.name: p
    for p in [
        _p(
            "anthropic", "anthropic", "ANTHROPIC_API_KEY", None,
            ModelChoice("claude-opus-4-8", 5.0, 25.0),
            ModelChoice("claude-sonnet-5", 3.0, 15.0),
            ModelChoice("claude-haiku-4-5", 1.0, 5.0),
            "Creative-writing leader (EQ-Bench #1 tier). claude-fable-5 ($10/$50) via --model "
            "for the ceiling; sonnet-5 on intro pricing $2/$10 through 2026-08-31.",
        ),
        _p(
            "openai", "openai", "OPENAI_API_KEY", None,
            ModelChoice("gpt-5.6-sol", 5.0, 30.0),
            ModelChoice("gpt-5.4", 2.5, 15.0),
            ModelChoice("gpt-5.4", 2.5, 15.0),
            "Strong all-rounder; second creative-writing tier behind Claude.",
        ),
        _p(
            "google", "openai", "GEMINI_API_KEY",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
            ModelChoice("gemini-2.5-pro", 1.25, 10.0),
            ModelChoice("gemini-2.5-flash", 0.15, 0.60),
            ModelChoice("gemini-2.5-flash-lite", 0.10, 0.40),
            "Excellent price/quality; Gemini 3.x slugs available via --model as they GA.",
        ),
        _p(
            "deepseek", "openai", "DEEPSEEK_API_KEY", "https://api.deepseek.com",
            ModelChoice("deepseek-reasoner", 0.55, 2.19),
            ModelChoice("deepseek-chat", 0.14, 0.28),
            ModelChoice("deepseek-chat", 0.14, 0.28),
            "Budget champion — near-frontier output at ~100x below GPT-5-class prices.",
        ),
        _p(
            "mistral", "openai", "MISTRAL_API_KEY", "https://api.mistral.ai/v1",
            ModelChoice("mistral-large-latest", 2.0, 6.0),
            ModelChoice("mistral-medium-latest", 0.4, 2.0),
            ModelChoice("mistral-small-latest", 0.1, 0.3),
            "European provider; -latest aliases track current releases.",
        ),
        _p(
            "xai", "openai", "XAI_API_KEY", "https://api.x.ai/v1",
            ModelChoice("grok-4", 3.0, 15.0),
            ModelChoice("grok-4", 3.0, 15.0),
            ModelChoice("grok-4", 3.0, 15.0),
            "Distinctive comedic voice — a fit for the rifftrax persona.",
        ),
        _p(
            "openrouter", "openai", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1",
            ModelChoice("openrouter/auto", None, None),
            ModelChoice("openrouter/auto", None, None),
            ModelChoice("openrouter/auto", None, None),
            "Aggregator: one key, 400+ models across 60+ upstreams, no markup "
            "(~5.5% credit fee). Pass any slug via --model.",
        ),
        _p(
            "groq", "openai", "GROQ_API_KEY", "https://api.groq.com/openai/v1",
            ModelChoice("moonshotai/kimi-k2-instruct", 1.0, 3.0),
            ModelChoice("llama-3.3-70b-versatile", 0.59, 0.79),
            ModelChoice("llama-3.3-70b-versatile", 0.59, 0.79),
            "Custom LPU hardware — lowest first-token latency; open models only.",
        ),
        _p(
            "together", "openai", "TOGETHER_API_KEY", "https://api.together.xyz/v1",
            ModelChoice("moonshotai/Kimi-K2-Instruct", 1.0, 3.0),
            ModelChoice("meta-llama/Llama-3.3-70B-Instruct-Turbo", 0.88, 0.88),
            ModelChoice("meta-llama/Llama-3.3-70B-Instruct-Turbo", 0.88, 0.88),
            "Broad open-model catalog; fine-tuning on the same platform.",
        ),
        _p(
            "fireworks", "openai", "FIREWORKS_API_KEY",
            "https://api.fireworks.ai/inference/v1",
            ModelChoice("accounts/fireworks/models/kimi-k2-instruct", 1.0, 3.0),
            ModelChoice("accounts/fireworks/models/llama-v3p3-70b-instruct", 0.9, 0.9),
            ModelChoice("accounts/fireworks/models/llama-v3p3-70b-instruct", 0.9, 0.9),
            "Fast open-model serving; note the accounts/fireworks/models/ slug prefix.",
        ),
        _p(
            "deepinfra", "openai", "DEEPINFRA_API_KEY",
            "https://api.deepinfra.com/v1/openai",
            ModelChoice("meta-llama/Llama-3.3-70B-Instruct", 0.23, 0.40),
            ModelChoice("meta-llama/Llama-3.3-70B-Instruct", 0.23, 0.40),
            ModelChoice("meta-llama/Llama-3.3-70B-Instruct", 0.23, 0.40),
            "Price leader on open models; widest open catalog (GLM-5, Kimi K2.6, "
            "DeepSeek V4) via --model.",
        ),
    ]
}

# Auto-picker preference orders per profile. Quality follows creative-writing
# rankings; budget follows output-token price; balanced weighs both.
PREFERENCE_ORDER: dict[str, list[str]] = {
    "quality": [
        "anthropic", "openai", "google", "xai", "openrouter", "mistral",
        "together", "fireworks", "groq", "deepinfra", "deepseek",
    ],
    "balanced": [
        "anthropic", "google", "openai", "deepseek", "openrouter", "mistral",
        "groq", "deepinfra", "together", "fireworks", "xai",
    ],
    "budget": [
        "deepseek", "google", "deepinfra", "groq", "mistral", "together",
        "fireworks", "openrouter", "openai", "xai", "anthropic",
    ],
}


class NoProviderAvailableError(RuntimeError):
    pass


def available_providers() -> list[str]:
    return [name for name, p in PROVIDERS.items() if p.key_set]


def pick_provider(prefer: str = "quality") -> tuple[Provider, str]:
    """The picker service: choose a provider + model from what you have keys for.

    Walks the preference order for the chosen profile and returns the first
    provider whose API key is present in the environment, with that provider's
    default model for the profile.
    """
    if prefer not in PREFERENCE_ORDER:
        raise ValueError(f"unknown preference {prefer!r}; choose from {sorted(PREFERENCE_ORDER)}")
    for name in PREFERENCE_ORDER[prefer]:
        provider = PROVIDERS[name]
        if provider.key_set:
            return provider, provider.model_for(prefer).id
    keys = ", ".join(p.env_key for p in PROVIDERS.values())
    raise NoProviderAvailableError(
        f"no provider API key found — set one of: {keys}"
    )
