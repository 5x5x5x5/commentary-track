from commentary_track.cli import main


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
