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


class _FakeAPIError(Exception):
    def __init__(self, status_code: int):
        super().__init__(f"status {status_code}")
        self.status_code = status_code


def test_openai_backend_only_falls_back_on_bad_request():
    from types import SimpleNamespace
    from commentary_track.backends import OpenAICompatBackend

    calls: list[dict] = []

    def create(**kwargs):
        calls.append(kwargs)
        if "response_format" in kwargs:
            raise _FakeAPIError(400)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=VALID))])

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    backend = OpenAICompatBackend(PROVIDERS["deepseek"], "deepseek-chat", client=fake_client)
    parsed = backend.structured("sys", "usr", 1000)
    assert parsed is not None and len(parsed.cues) == 1
    assert len(calls) == 2

    # Auth / rate-limit errors must NOT trigger a duplicate fallback request.
    calls.clear()

    def auth_fail(**kwargs):
        calls.append(kwargs)
        raise _FakeAPIError(401)

    fake_client.chat.completions.create = auth_fail
    with pytest.raises(_FakeAPIError):
        backend.structured("sys", "usr", 1000)
    assert len(calls) == 1


def test_anthropic_backend_falls_back_without_thinking_on_400():
    from types import SimpleNamespace
    from commentary_track.backends import AnthropicBackend

    calls: list[dict] = []

    def create(**kwargs):
        calls.append(kwargs)
        if "thinking" in kwargs:
            raise _FakeAPIError(400)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")])

    fake_client = SimpleNamespace(messages=SimpleNamespace(create=create))
    backend = AnthropicBackend("claude-haiku-4-5", client=fake_client)
    assert backend.text("sys", "usr", 500) == "ok"
    assert backend.text("sys", "usr", 500) == "ok"
    # 1st call fails with thinking, retries without; 2nd call goes straight without thinking.
    assert len(calls) == 3
    assert "thinking" in calls[0]
    assert "thinking" not in calls[1]
    assert "thinking" not in calls[2]
