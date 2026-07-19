# commentary-track

Generate a director's commentary track for a movie that never got one.

Most films ship without a commentary. This tool writes one: point it at the
film's subtitle file, pick a persona, and it produces a timed commentary track —
a script, a `.srt`/`.vtt` you can load as a second subtitle track, and
(optionally) a spoken audio track you can play alongside the film.

**Everything it produces is AI-generated fiction.** The "director" on the track
is a persona written by Claude, not the real person. The script and outputs are
labeled accordingly.

## How it works

1. **Parse** the film's `.srt` subtitle file (timestamps + dialogue).
2. **Chapter** the film into ~10-minute chunks, cutting only in silences.
3. **Find the quiet gaps** between dialogue — a real commentary shouldn't talk
   over the actors.
4. **Plan** the whole track in one Claude call (voice, themes, running bits) so
   chapters stay coherent.
5. **Write** each chapter's commentary with Claude (structured output), with
   every cue constrained to fit inside a quiet gap at a natural speaking rate.
6. **Emit** `script.md`, `commentary.srt`, `commentary.vtt`, `commentary.json`,
   and optionally `commentary.wav` via local TTS.

## Install

```sh
pip install -e .            # core
pip install -e '.[audio]'   # + pyttsx3 for --audio (or install espeak-ng)
export ANTHROPIC_API_KEY=sk-ant-...
```

## Usage

```sh
# Preview chapters and quiet windows without spending tokens
commentary-track --title "Moon Over Gorganzola" \
  --srt examples/moon_over_gorganzola.srt --dry-run

# Generate the track
commentary-track --title "Moon Over Gorganzola" \
  --srt examples/moon_over_gorganzola.srt \
  --director "R. Fontina" --year 1987 --style director

# No subtitle file? Give a runtime instead (less precise timing)
commentary-track --title "Some Film" --runtime 96 --style historian

# Also render spoken audio
commentary-track --title "Some Film" --srt film.srt --audio

# Wizard People mode: mute the film, play only the narration
commentary-track --title "Some Film" --srt film.srt --style narrator --audio
```

### Two modes

- **Commentary (default):** cues are constrained to the quiet gaps between
  dialogue — play it *alongside* the film's audio, like a DVD commentary.
- **Continuous (`--continuous`, implied by `--style narrator`):** wall-to-wall
  renarration in the tradition of *Wizard People, Dear Reader* — mute the film
  and play only the generated track. The subtitle file becomes a scene map the
  narrator renarrates in their own voice.

### Personas (`--style`)

| style       | voice |
|-------------|-------|
| `director`  | the film's director, candid and reflective (default) |
| `historian` | a film scholar placing the movie in context |
| `cast`      | two cast members reunited, bantering |
| `effects`   | the effects supervisor / DP, all technique |
| `rifftrax`  | an affectionate riff track |
| `narrator`  | wall-to-wall renarration over a muted film, à la *Wizard People, Dear Reader* |

Other useful flags: `--notes trivia.md` to feed in real production notes (treated
as canon), `--chapter-minutes`, `--model` (default `claude-opus-4-8`),
`--effort low|medium|high|xhigh|max`.

## Watching with the track

- **As subtitles:** open the film in VLC → Subtitle → Add Subtitle File… →
  `commentary.srt`. The commentary appears in the dialogue gaps.
- **As audio:** play `commentary.wav` in a second player started at the same
  time as the film, or mux it in:
  `ffmpeg -i film.mkv -i commentary.wav -map 0 -map 1:a -c copy -c:a:1 aac film_with_commentary.mkv`

## Development

```sh
pip install -e '.[dev]'
pytest
```

Layout: `srt.py` (subtitle parse/format) · `scenes.py` (chaptering + gap
finding) · `generator.py` (Claude calls + cue fitting) · `audio.py` (TTS +
WAV assembly) · `cli.py`.
