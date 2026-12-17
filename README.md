# commentary-track

Generate a director's commentary track for a movie that never got one.

Most films ship without a commentary. This tool writes one: point it at the
film's subtitle file, pick a persona, and it produces a timed commentary track —
a script, a `.srt`/`.vtt` you can load as a second subtitle track, and
(optionally) a spoken audio track you can play alongside the film.

**Everything it produces is AI-generated fiction.** The "director" on the track
is a persona written by an LLM, not the real person. The script and outputs are
labeled accordingly.

## How it works

1. **Parse** the film's `.srt` subtitle file (timestamps + dialogue).
2. **Chapter** the film into ~10-minute chunks, cutting only in silences.
3. **Find the quiet gaps** between dialogue — a real commentary shouldn't talk
   over the actors.
4. **Plan** the whole track in one LLM call (voice, themes, running bits) so
   chapters stay coherent.
5. **Write** each chapter's commentary with structured output, with every cue
   constrained to fit inside a quiet gap at a natural speaking rate.
6. **Emit** `script.md`, `commentary.srt`, `commentary.vtt`, `commentary.json`,
   and optionally `commentary.wav` via local TTS.

## Install

```sh
uv sync                    # core + dev tools
uv sync --extra audio      # + pyttsx3 for --audio (or install system espeak-ng)
# Or install globally as a CLI tool:
uv tool install .

export ANTHROPIC_API_KEY=sk-ant-...
```

## Usage

```sh
# Preview chapters and quiet windows without spending tokens
# (examples/sample.srt is a synthetic test file, not from a real film)
commentary-track --title "My Film" --srt examples/sample.srt --dry-run

# Generate the track
commentary-track --title "My Film" --srt examples/sample.srt --style director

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
as canon), `--chapter-minutes`, `--effort low|medium|high|xhigh|max`, `--resume`
to continue an interrupted run from `commentary.json`, and `--chapter N` to
regenerate a single chapter in place. `--dry-run` also prints an estimated token
count and approximate USD cost before you spend anything.

## Inference providers

Eleven providers are supported through two backends: the native Anthropic SDK
(prompt caching, adaptive thinking, structured parse) and the OpenAI-compatible
chat API everyone else speaks. Run `commentary-track --list-providers` for the
full registry with per-tier default models and pricing.

| provider | env var | why you'd pick it |
|---|---|---|
| `anthropic` (default) | `ANTHROPIC_API_KEY` | Creative-writing benchmark leader (EQ-Bench, LMArena) |
| `openai` | `OPENAI_API_KEY` | Second creative-writing tier (GPT-5.x) |
| `google` | `GEMINI_API_KEY` | Best price/quality curve (Gemini Pro → Flash-Lite) |
| `deepseek` | `DEEPSEEK_API_KEY` | Budget champion (~$0.14/$0.28 per Mtok) |
| `mistral` | `MISTRAL_API_KEY` | European provider, stable `-latest` aliases |
| `xai` | `XAI_API_KEY` | Grok's comedic voice suits `--style rifftrax` |
| `openrouter` | `OPENROUTER_API_KEY` | One key → 400+ models, no markup |
| `groq` | `GROQ_API_KEY` | Lowest latency (LPU hardware), open models |
| `together` | `TOGETHER_API_KEY` | Broad open-model catalog (Kimi K2, Llama) |
| `fireworks` | `FIREWORKS_API_KEY` | Fast open-model serving |
| `deepinfra` | `DEEPINFRA_API_KEY` | Price leader on open models (GLM, Kimi, DeepSeek) |

```sh
# Pick explicitly
commentary-track --title "Some Film" --srt film.srt --provider deepseek

# Or let the picker service choose from the keys you have set
commentary-track --title "Some Film" --srt film.srt --provider auto --prefer quality
commentary-track --title "Some Film" --srt film.srt --provider auto --prefer budget
```

`--prefer quality|balanced|budget` selects both the provider preference order
(quality follows creative-writing rankings — Claude, then GPT-5.x, then Gemini;
budget follows output-token price — DeepSeek, Gemini Flash, open-model hosts)
and each provider's default model tier. `--model` overrides the model on any
provider — useful for `claude-fable-5`, Gemini 3.x slugs, or any of
OpenRouter's 400+ models. Pricing/rankings snapshot: July 2026.

## Languages

`--language ja` (or `--language Japanese`) writes the whole commentary in that
language — natural spoken register, not translated English — and steers
provider/model choice toward that language's benchmark leaders:

```sh
commentary-track --title "Some Film" --srt film.srt --provider auto --language ja
```

| languages | boosted providers | why (July-2026 multilingual benchmarks) |
|---|---|---|
| Chinese | deepseek → anthropic → google | Native Chinese models (DeepSeek, Qwen, GLM, Kimi) match frontier at a fraction of the cost |
| Japanese, Korean | google → anthropic → openai | Gemini Pro + Claude Opus lead the per-language indices |
| French, German, Spanish, Italian, Portuguese, Dutch, Polish, Swedish | anthropic → openai → mistral | Claude best preserves tone/humor/literary style; Mistral is the European specialist |
| Russian | anthropic → google → openai | Claude historically strongest on Russian arena rankings |
| Arabic, Hindi, Bengali, Indonesian, Vietnamese, Thai, Turkish, Swahili | google → anthropic → openai | Gemini leads on lower-resource languages |

For Chinese/Japanese/Korean on the open-model hosts (groq, together, deepinfra,
openrouter), the default model is swapped to Qwen — the top open-weight CJK
model — unless you pass `--model`. Twenty-one languages are registered; run
with an unknown one to see the list.

## Watching with the track

- **As subtitles:** open the film in VLC → Subtitle → Add Subtitle File… →
  `commentary.srt`. The commentary appears in the dialogue gaps.
- **As audio:** play `commentary.wav` in a second player started at the same
  time as the film, or mux it in:
  `ffmpeg -i film.mkv -i commentary.wav -map 0 -map 1:a -c copy -c:a:1 aac film_with_commentary.mkv`

## Development

```sh
uv sync
uv run pytest
```

Layout: `srt.py` (subtitle parse/format) · `scenes.py` (chaptering + gap
finding) · `providers.py` + `backends.py` (provider registry + LLM backends) ·
`state.py` (atomic checkpoints + resume) · `generator.py` (prompting + cue
fitting) · `audio.py` (TTS + WAV assembly) · `cli.py`.

## License

MIT — see `LICENSE`.
