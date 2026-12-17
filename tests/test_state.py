import json
from types import SimpleNamespace

from commentary_track.backends import AnthropicBackend, OpenAICompatBackend
from commentary_track.models import ChapterCommentary, CommentaryCue, Usage
from commentary_track.providers import PROVIDERS, estimate_cost
from commentary_track.scenes import Chapter
from commentary_track.srt import Cue
from commentary_track.state import SCHEMA_VERSION, Checkpoint, input_fingerprint


def test_checkpoint_atomic_save_and_load(tmp_path):
    chapters = [Chapter(0, 0.0, 60.0), Chapter(1, 60.0, 120.0)]
    fp = input_fingerprint(
        source="runtime:2",
        chapter_minutes=1.0,
        continuous=False,
        style="director",
        language="English",
        notes=None,
    )
    ckpt = Checkpoint.fresh(
        chapters=chapters,
        title="Test Film",
        style="director",
        continuous=False,
        language="English",
        provider="anthropic",
        model="claude-opus-4-8",
        total_seconds=120.0,
        fingerprint=fp,
    )
    ckpt.outline = "Warm and nostalgic."
    ckpt.outline_usage = Usage(input_tokens=500, output_tokens=200)
    ckpt.set_chapter(
        chapters[0],
        status="ok",
        cues=[Cue(5.0, 9.0, "Look at that lighting.")],
        usage=Usage(input_tokens=1200, output_tokens=300, cached_tokens=700),
    )

    path = tmp_path / "commentary.json"
    ckpt.save(path)
    assert not (tmp_path / ".commentary.json.tmp").exists()

    loaded = Checkpoint.load(path)
    assert loaded.schema_version == SCHEMA_VERSION
    assert loaded.fingerprint == fp
    assert loaded.outline == "Warm and nostalgic."
    assert loaded.total_usage() == Usage(input_tokens=1700, output_tokens=500, cached_tokens=700)
    assert loaded.all_cues() == [Cue(5.0, 9.0, "Look at that lighting.")]
    assert loaded.chapter_entry(1)["status"] == "ok"
    assert loaded.chapter_entry(2)["status"] == "pending"


def test_checkpoint_upgrades_v1_json(tmp_path):
    v1 = {
        "title": "Old Run",
        "style": "director",
        "continuous": False,
        "language": "English",
        "provider": "anthropic",
        "model": "claude-opus-4-8",
        "outline": "Legacy outline",
        "chapters": [
            {"chapter": 1, "start": 0.0, "end": 60.0, "cues": [{"start": 1.0, "end": 4.0, "text": "hi"}]},
            {"chapter": 2, "start": 60.0, "end": 120.0, "cues": []},
        ],
    }
    path = tmp_path / "commentary.json"
    path.write_text(json.dumps(v1), encoding="utf-8")

    loaded = Checkpoint.load(path)
    assert loaded.fingerprint == ""
    assert loaded.chapter_entry(1)["status"] == "ok"
    assert loaded.chapter_entry(2)["status"] == "failed"


def test_input_fingerprint_changes_with_inputs():
    base = input_fingerprint(
        source="srt:abc", chapter_minutes=10.0, continuous=False, style="director", language=None, notes=None
    )
    same = input_fingerprint(
        source="srt:abc", chapter_minutes=10.0, continuous=False, style="director", language="English", notes=""
    )
    diff = input_fingerprint(
        source="srt:abc", chapter_minutes=10.0, continuous=False, style="rifftrax", language=None, notes=None
    )
    assert base == same
    assert base != diff


def test_estimate_cost_known_and_unknown_models():
    usage = Usage(input_tokens=1_000_000, output_tokens=1_000_000, cached_tokens=500_000)
    # Anthropic opus: $5/M in (0.1x cached -> $0.50/M), $25/M out -> 0.5*5 + 0.5*0.5 + 25 = 27.75
    cost = estimate_cost(usage, PROVIDERS["anthropic"], "claude-opus-4-8")
    assert cost is not None and abs(cost - 27.75) < 1e-6

    # Custom / unknown model returns None
    assert estimate_cost(usage, PROVIDERS["anthropic"], "custom-model") is None
    assert estimate_cost(usage, PROVIDERS["openrouter"], "openrouter/auto") is None


def test_backends_record_usage():
    # Anthropic
    a_resp = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="plan")],
        usage=SimpleNamespace(input_tokens=100, cache_read_input_tokens=400, cache_creation_input_tokens=50, output_tokens=80),
    )
    a_client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: a_resp))
    ab = AnthropicBackend("claude-opus-4-8", client=a_client)
    ab.text("sys", "usr", 100)
    assert ab.last_usage == Usage(input_tokens=550, output_tokens=80, cached_tokens=400)

    # OpenAI-compatible
    o_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"cues": []}'))],
        usage=SimpleNamespace(
            prompt_tokens=600,
            completion_tokens=90,
            prompt_tokens_details=SimpleNamespace(cached_tokens=200),
        ),
    )
    o_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: o_resp)))
    ob = OpenAICompatBackend(PROVIDERS["deepseek"], "deepseek-chat", client=o_client)
    parsed = ob.structured("sys", "usr", 100)
    assert parsed == ChapterCommentary(cues=[])
    assert ob.last_usage == Usage(input_tokens=600, output_tokens=90, cached_tokens=200)
