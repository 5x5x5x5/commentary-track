import wave
from pathlib import Path

from commentary_track import audio
from commentary_track.srt import Cue


def _write_tone_wav(path: Path, seconds: float, framerate: int = 8000) -> None:
    frames = int(seconds * framerate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(framerate)
        w.writeframes(b"\x01\x00" * frames)


def test_render_track_initializes_synthesizer_once_and_places_cues(monkeypatch, tmp_path):
    init_calls = []
    synth_calls = []

    def fake_make_synth(language=None):
        init_calls.append(language)

        def _synth(text: str, out_path: Path) -> None:
            synth_calls.append(text)
            _write_tone_wav(out_path, seconds=1.0)

        return _synth

    monkeypatch.setattr(audio, "_make_synthesizer", fake_make_synth)
    out = tmp_path / "out.wav"
    cues = [Cue(2.0, 4.0, "first"), Cue(6.0, 8.0, "second")]
    audio.render_track(cues, out, total_seconds=10.0, language="ja")

    assert init_calls == ["ja"]
    assert synth_calls == ["first", "second"]
    with wave.open(str(out), "rb") as w:
        duration = w.getnframes() / w.getframerate()
    assert duration >= 10.0


def test_assemble_warns_on_overrun(tmp_path, capsys):
    p1 = tmp_path / "c1.wav"
    _write_tone_wav(p1, seconds=5.0)
    out = tmp_path / "out.wav"
    audio._assemble([(Cue(0.0, 2.0, "long"), p1)], out, total_seconds=6.0)
    err = capsys.readouterr().err
    assert "ran longer than their allocated window" in err
