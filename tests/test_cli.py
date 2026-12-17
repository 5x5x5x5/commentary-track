from commentary_track import cli
from commentary_track.backends import Backend
from commentary_track.cli import main
from commentary_track.models import ChapterCommentary, CommentaryCue, Usage
from commentary_track.state import Checkpoint


def test_cli_validates_positive_runtime_and_chapter_minutes(capsys):
    assert main(["--title", "T", "--runtime", "0"]) == 2
    assert "positive" in capsys.readouterr().err

    assert main(["--title", "T", "--runtime", "10", "--chapter-minutes", "0"]) == 2
    assert "positive" in capsys.readouterr().err


def test_cli_missing_notes_returns_exit_2(tmp_path, capsys):
    rc = main(["--title", "T", "--runtime", "10", "--notes", str(tmp_path / "nope.md"), "--dry-run"])
    assert rc == 2
    assert "notes file not found" in capsys.readouterr().err


def test_cli_srt_plus_runtime_extends_credits_window(tmp_path, capsys):
    srt = tmp_path / "film.srt"
    srt.write_text("1\n00:00:10,000 --> 00:00:12,000\nHello.\n", encoding="utf-8")
    rc = main(["--title", "T", "--srt", str(srt), "--runtime", "2", "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "00:02:00,000" in out


def test_cli_dry_run_shows_cost_estimate_and_unknown_pricing(capsys):
    rc = main(["--title", "T", "--runtime", "20", "--provider", "deepseek", "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "estimated usage:" in out
    assert "est." in out

    rc = main(["--title", "T", "--runtime", "20", "--provider", "openai", "--model", "custom-x", "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "pricing unavailable" in out


class _StubBackend(Backend):
    def __init__(self, fail_on_chapter: int | None = None, tag: str = "v1"):
        self.model = "stub-model"
        self.last_usage = Usage()
        self.fail_on_chapter = fail_on_chapter
        self.tag = tag
        self.outline_calls = 0
        self.chapter_calls: list[int] = []

    def text(self, system: str, user: str, max_tokens: int) -> str:
        self.outline_calls += 1
        self.last_usage = Usage(input_tokens=200, output_tokens=100)
        return f"Outline ({self.tag})"

    def structured(self, system: str, user: str, max_tokens: int) -> ChapterCommentary | None:
        # Parse "Record chapter K of ..."
        ch_num = int(user.split("Record chapter ", 1)[1].split(" ", 1)[0])
        self.chapter_calls.append(ch_num)
        if self.fail_on_chapter == ch_num:
            raise RuntimeError("transient boom")
        start = (ch_num - 1) * 600.0 + 10.0
        self.last_usage = Usage(input_tokens=500, output_tokens=150, cached_tokens=250)
        return ChapterCommentary(
            cues=[CommentaryCue(start_seconds=start, end_seconds=start + 5.0, text=f"ch{ch_num} {self.tag}")]
        )


def test_cli_checkpoint_resume_and_single_chapter_rerun(monkeypatch, tmp_path, capsys):
    outdir = tmp_path / "out"
    base_args = [
        "--title", "T", "--runtime", "20", "--chapter-minutes", "10",
        "--provider", "deepseek", "-o", str(outdir),
    ]

    # Run 1: chapter 2 fails -> chapter 1 is preserved in checkpoint.
    b1 = _StubBackend(fail_on_chapter=2, tag="v1")
    monkeypatch.setattr(cli, "backend_for", lambda provider, model, effort: b1)
    assert main(base_args) == 1
    assert b1.outline_calls == 1
    assert b1.chapter_calls == [1, 2]
    ckpt = Checkpoint.load(outdir / "commentary.json")
    assert ckpt.chapter_entry(1)["status"] == "ok"
    assert ckpt.chapter_entry(2)["status"] == "failed"

    # Resume with mismatched inputs is rejected without --force.
    assert main(base_args + ["--style", "rifftrax", "--resume"]) == 2
    assert "differ from saved checkpoint" in capsys.readouterr().err

    # Run 2: --resume skips outline and chapter 1, runs only chapter 2.
    b2 = _StubBackend(fail_on_chapter=None, tag="v2")
    monkeypatch.setattr(cli, "backend_for", lambda provider, model, effort: b2)
    assert main(base_args + ["--resume"]) == 0
    assert b2.outline_calls == 0
    assert b2.chapter_calls == [2]
    assert (outdir / "commentary.srt").exists()
    assert (outdir / "script.md").exists()
    cues = Checkpoint.load(outdir / "commentary.json").all_cues()
    assert [c.text for c in cues] == ["ch1 v1", "ch2 v2"]

    # Run 3: --chapter 1 regenerates ONLY chapter 1, keeping chapter 2 intact.
    b3 = _StubBackend(fail_on_chapter=None, tag="v3")
    monkeypatch.setattr(cli, "backend_for", lambda provider, model, effort: b3)
    assert main(base_args + ["--chapter", "1"]) == 0
    assert b3.outline_calls == 0
    assert b3.chapter_calls == [1]
    cues = Checkpoint.load(outdir / "commentary.json").all_cues()
    assert [c.text for c in cues] == ["ch1 v3", "ch2 v2"]

    # Run 4: --resume when all chapters are already ok makes zero LLM calls.
    def _should_not_be_called(*a, **kw):
        raise AssertionError("backend_for should not be called when nothing needs generation")

    monkeypatch.setattr(cli, "backend_for", _should_not_be_called)
    assert main(base_args + ["--resume"]) == 0

