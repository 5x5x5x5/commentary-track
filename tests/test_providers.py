import pytest

from commentary_track.backends import extract_chapter_json
from commentary_track.providers import (
    PREFERENCE_ORDER,
    PROVIDERS,
    TIERS,
    NoProviderAvailableError,
    pick_provider,
)


def test_registry_integrity():
    for name, p in PROVIDERS.items():
        assert p.name == name
        assert p.kind in ("anthropic", "openai")
        assert p.env_key.endswith("_API_KEY")
        assert set(p.models) == set(TIERS)
        for m in p.models.values():
            assert m.id
            assert (m.price_in is None) == (m.price_out is None)


def test_preference_orders_cover_all_providers():
    for tier, order in PREFERENCE_ORDER.items():
        assert sorted(order) == sorted(PROVIDERS), tier


def test_quality_order_leads_with_anthropic():
    # Grounded in creative-writing benchmarks: Claude first, DeepSeek cheapest.
    assert PREFERENCE_ORDER["quality"][0] == "anthropic"
    assert PREFERENCE_ORDER["budget"][0] == "deepseek"


def test_pick_provider_uses_first_available(monkeypatch):
    for p in PROVIDERS.values():
        monkeypatch.delenv(p.env_key, raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "x")
    provider, model = pick_provider("quality")
    assert provider.name == "deepseek"
    assert model == "deepseek-reasoner"

    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    provider, model = pick_provider("quality")
    assert provider.name == "anthropic"
    assert model == "claude-opus-4-8"

    provider, model = pick_provider("budget")
    assert provider.name == "deepseek"
    assert model == "deepseek-chat"


def test_pick_provider_no_keys(monkeypatch):
    for p in PROVIDERS.values():
        monkeypatch.delenv(p.env_key, raising=False)
    with pytest.raises(NoProviderAvailableError):
        pick_provider("quality")


def test_pick_provider_bad_profile():
    with pytest.raises(ValueError):
        pick_provider("fastest")


VALID = '{"cues": [{"start_seconds": 1, "end_seconds": 4, "text": "hi"}]}'


def test_extract_plain_json():
    parsed = extract_chapter_json(VALID)
    assert parsed is not None and parsed.cues[0].text == "hi"


def test_extract_fenced_json():
    parsed = extract_chapter_json(f"Here you go:\n```json\n{VALID}\n```\nEnjoy!")
    assert parsed is not None and len(parsed.cues) == 1


def test_extract_json_with_prose_wrapper():
    parsed = extract_chapter_json(f"Sure! {VALID} Hope that helps.")
    assert parsed is not None


def test_extract_garbage_returns_none():
    assert extract_chapter_json("no json here") is None
    assert extract_chapter_json('{"cues": "not a list"}') is None
