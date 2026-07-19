"""Optional text-to-speech rendering of the commentary into a single WAV track.

Uses whichever TTS is available — pyttsx3 (if installed), espeak-ng, espeak,
or macOS `say` — to render each cue, then assembles a full-length WAV with each
cue placed at its timestamp. Pure-stdlib mixing; no ffmpeg required.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

from .srt import Cue

SPEECH_WPM = 165


class TTSUnavailableError(RuntimeError):
    pass


def _synthesize_cue(text: str, out_path: Path) -> None:
    try:
        import pyttsx3  # type: ignore

        engine = pyttsx3.init()
        engine.setProperty("rate", SPEECH_WPM)
        engine.save_to_file(text, str(out_path))
        engine.runAndWait()
        return
    except ImportError:
        pass
    for cmd in ("espeak-ng", "espeak"):
        if shutil.which(cmd):
            subprocess.run(
                [cmd, "-s", str(SPEECH_WPM), "-w", str(out_path), text], check=True
            )
            return
    if shutil.which("say"):
        subprocess.run(
            ["say", "-o", str(out_path), "--data-format=LEI16@22050", text], check=True
        )
        return
    raise TTSUnavailableError(
        "No TTS engine found. Install pyttsx3 (`pip install 'commentary-track[audio]'`) "
        "or espeak-ng, or run on macOS."
    )


def render_track(cues: list[Cue], out_path: Path, total_seconds: float) -> Path:
    """Render cues to speech and place them on a silent track of the full runtime."""
    if not cues:
        raise ValueError("no cues to render")
    with tempfile.TemporaryDirectory(prefix="commentary_tts_") as tmp:
        tmpdir = Path(tmp)
        pieces: list[tuple[float, Path]] = []
        for i, cue in enumerate(cues):
            piece = tmpdir / f"cue_{i:04d}.wav"
            _synthesize_cue(cue.text, piece)
            pieces.append((cue.start, piece))
        _assemble(pieces, out_path, total_seconds)
    return out_path


def _assemble(pieces: list[tuple[float, Path]], out_path: Path, total_seconds: float) -> None:
    with wave.open(str(pieces[0][1]), "rb") as first:
        params = first.getparams()
    frame_size = params.sampwidth * params.nchannels
    total_frames = int(total_seconds * params.framerate) + params.framerate

    with wave.open(str(out_path), "wb") as out:
        out.setparams(params)
        cursor = 0  # frames written so far
        for start, piece in pieces:
            with wave.open(str(piece), "rb") as w:
                if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (
                    params.framerate,
                    params.nchannels,
                    params.sampwidth,
                ):
                    raise TTSUnavailableError(
                        f"TTS produced inconsistent audio formats ({piece.name}); "
                        "try a single engine (e.g. espeak-ng)."
                    )
                data = w.readframes(w.getnframes())
            offset = max(int(start * params.framerate), cursor)
            if offset > cursor:
                out.writeframes(b"\x00" * ((offset - cursor) * frame_size))
                cursor = offset
            out.writeframes(data)
            cursor += len(data) // frame_size
        if cursor < total_frames:
            out.writeframes(b"\x00" * ((total_frames - cursor) * frame_size))
