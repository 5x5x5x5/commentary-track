"""Optional text-to-speech rendering of the commentary into a single WAV track.

Uses whichever TTS is available — pyttsx3 (if installed), espeak-ng, espeak,
or macOS `say` — to render each cue, then assembles a full-length WAV with each
cue placed at its timestamp. Pure-stdlib mixing; no ffmpeg required.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import wave
from collections.abc import Callable
from pathlib import Path

from .srt import Cue

SPEECH_WPM = 165
_SILENCE_CHUNK_FRAMES = 32_768
_ESPEAK_VOICE_MAP = {"zh": "cmn"}


class TTSUnavailableError(RuntimeError):
    pass


def _select_pyttsx3_voice(engine, language: str) -> None:
    target = language.lower()
    for voice in engine.getProperty("voices") or []:
        langs = [
            (lg.decode("utf-8", errors="ignore") if isinstance(lg, bytes) else str(lg)).lower()
            for lg in (getattr(voice, "languages", None) or [])
        ]
        vid = (getattr(voice, "id", "") or "").lower()
        if any(lg.lstrip("\x05").startswith(target) for lg in langs) or f"/{target}" in vid or vid.endswith(target):
            engine.setProperty("voice", voice.id)
            return


def _make_synthesizer(language: str | None = None) -> Callable[[str, Path], None]:
    """Initialize a local TTS backend once and return a cue synthesis callable."""
    try:
        import pyttsx3  # type: ignore

        engine = pyttsx3.init()
        engine.setProperty("rate", SPEECH_WPM)
        if language:
            _select_pyttsx3_voice(engine, language)

        def _synth_pyttsx3(text: str, out_path: Path) -> None:
            engine.save_to_file(text, str(out_path))
            engine.runAndWait()

        return _synth_pyttsx3
    except ImportError:
        pass

    for cmd in ("espeak-ng", "espeak"):
        if shutil.which(cmd):
            voice = _ESPEAK_VOICE_MAP.get(language, language) if language else None

            def _synth_espeak(text: str, out_path: Path, _cmd: str = cmd) -> None:
                nonlocal voice
                args = [_cmd, "-s", str(SPEECH_WPM)]
                if voice:
                    args += ["-v", voice]
                args += ["-w", str(out_path), text]
                try:
                    subprocess.run(args, check=True)
                except subprocess.CalledProcessError:
                    if not voice:
                        raise
                    print(
                        f"warning: {_cmd} voice {voice!r} unavailable; falling back to default voice",
                        file=sys.stderr,
                    )
                    voice = None
                    subprocess.run([_cmd, "-s", str(SPEECH_WPM), "-w", str(out_path), text], check=True)

            return _synth_espeak

    if shutil.which("say"):
        def _synth_say(text: str, out_path: Path) -> None:
            subprocess.run(
                ["say", "-o", str(out_path), "--data-format=LEI16@22050", text], check=True
            )

        return _synth_say

    raise TTSUnavailableError(
        "No TTS engine found. Install pyttsx3 (`pip install 'commentary-track[audio]'`) "
        "or espeak-ng, or run on macOS."
    )


def render_track(
    cues: list[Cue],
    out_path: Path,
    total_seconds: float,
    language: str | None = None,
) -> Path:
    """Render cues to speech and place them on a silent track of the full runtime."""
    if not cues:
        raise ValueError("no cues to render")
    synthesize = _make_synthesizer(language=language)
    with tempfile.TemporaryDirectory(prefix="commentary_tts_") as tmp:
        tmpdir = Path(tmp)
        pieces: list[tuple[Cue, Path]] = []
        for i, cue in enumerate(cues):
            piece = tmpdir / f"cue_{i:04d}.wav"
            synthesize(cue.text, piece)
            pieces.append((cue, piece))
        _assemble(pieces, out_path, total_seconds)
    return out_path


def _write_silence(out: wave.Wave_write, frames: int, frame_size: int) -> None:
    zero_chunk = b"\x00" * (_SILENCE_CHUNK_FRAMES * frame_size)
    remaining = frames
    while remaining > 0:
        step = min(remaining, _SILENCE_CHUNK_FRAMES)
        out.writeframes(zero_chunk if step == _SILENCE_CHUNK_FRAMES else b"\x00" * (step * frame_size))
        remaining -= step


def _assemble(pieces: list[tuple[Cue, Path]], out_path: Path, total_seconds: float) -> None:
    with wave.open(str(pieces[0][1]), "rb") as first:
        params = first.getparams()
    frame_size = params.sampwidth * params.nchannels
    total_frames = int(total_seconds * params.framerate) + params.framerate
    overruns = 0

    with wave.open(str(out_path), "wb") as out:
        out.setparams(params)
        cursor = 0  # frames written so far
        for cue, piece in pieces:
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
            offset = max(int(cue.start * params.framerate), cursor)
            if offset > cursor:
                _write_silence(out, offset - cursor, frame_size)
                cursor = offset
            out.writeframes(data)
            cursor += len(data) // frame_size
            if cursor > int(cue.end * params.framerate) + int(0.5 * params.framerate):
                overruns += 1
        if cursor < total_frames:
            _write_silence(out, total_frames - cursor, frame_size)
    if overruns:
        print(
            f"warning: {overruns} TTS cue(s) ran longer than their allocated window",
            file=sys.stderr,
        )
