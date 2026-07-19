import pytest

from commentary_track.generator import CommentaryGenerator, MovieInfo
from commentary_track.providers import (
    LANGUAGE_PROVIDER_BOOST,
    LANGUAGES,
    PROVIDERS,
    default_model,
    normalize_language,
    pick_provider,
    preference_order,
)


def test_normalize_language_code_and_name():
    assert normalize_language("ja") == ("ja", "Japanese")
    assert normalize_language("Japanese") == ("ja", "Japanese")
    assert normalize_language("  chinese ") == ("zh", "Chinese")


def test_normalize_language_unknown():
    with pytest.raises(ValueError):
        normalize_language("klingon")


def test_boost_maps_reference_real_providers_and_languages():
    for lang, boost in LANGUAGE_PROVIDER_BOOST.items():
        assert lang in LANGUAGES
        for name in boost:
            assert name in PROVIDERS


def test_preference_order_boosts_language_specialists():
    # Japanese: Gemini leads the per-language indices, so google jumps ahead.
    order = preference_order("quality", language="ja")
    assert order[0] == "google"
    assert sorted(order) == sorted(PROVIDERS)
    # Chinese: native models first.
    assert preference_order("quality", language="zh")[0] == "deepseek"
    # French: Claude for tone, Mistral boosted into the top three.
    assert preference_order("quality", language="fr")[:3] == ["anthropic", "openai", "mistral"]
    # English/default: unchanged.
    assert preference_order("quality")[0] == "anthropic"


def test_pick_provider_language_aware(monkeypatch):
    for p in PROVIDERS.values():
        monkeypatch.delenv(p.env_key, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("GEMINI_API_KEY", "x")

    provider, _ = pick_provider("quality")
    assert provider.name == "anthropic"

    provider, _ = pick_provider("quality", language="ja")
    assert provider.name == "google"


def test_cjk_model_override_on_open_hosts():
    groq = PROVIDERS["groq"]
    assert default_model(groq, "balanced", "zh") == "qwen/qwen3-32b"
    assert default_model(groq, "balanced", "fr") == "llama-3.3-70b-versatile"
    assert default_model(PROVIDERS["anthropic"], "quality", "zh") == "claude-opus-4-8"


def test_system_prompt_includes_language():
    gen = CommentaryGenerator(
        MovieInfo(title="Test"), persona="director", language="Japanese", client=object()
    )
    assert "ENTIRE commentary in Japanese" in gen._system()


def test_system_prompt_english_adds_nothing():
    gen = CommentaryGenerator(
        MovieInfo(title="Test"), persona="director", language="English", client=object()
    )
    assert "ENTIRE commentary" not in gen._system()
