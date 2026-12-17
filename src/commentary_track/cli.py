"""Command-line interface for commentary-track."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .backends import backend_for
from .generator import CommentaryGenerator, MovieInfo
from .personas import DEFAULT_PERSONA, PERSONAS
from .providers import (
    PROVIDERS,
    TIERS,
    NoProviderAvailableError,
    default_model,
    normalize_language,
    pick_provider,
)
from .scenes import chapters_from_runtime, quiet_gaps, split_chapters
from .srt import Cue, format_srt, format_timestamp, format_vtt, parse_srt


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="commentary-track",
        description="Generate a director's commentary track for a movie that doesn't have one.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--title", help="Movie title")
    p.add_argument("--srt", type=Path, help="Path to the film's subtitle file (.srt)")
    p.add_argument("--runtime", type=float, help="Runtime in minutes (when no --srt is available)")
    p.add_argument("--director", help="Director's name (informs the persona)")
    p.add_argument("--year", type=int, help="Release year")
    p.add_argument(
        "--style",
        default=DEFAULT_PERSONA,
        choices=sorted(PERSONAS),
        help="Commentary persona (default: %(default)s)",
    )
    p.add_argument("--notes", type=Path, help="Optional file of production notes/trivia to weave in")
    p.add_argument(
        "--language",
        help="Language for the commentary, as a code or name (e.g. 'ja' or 'Japanese'). "
        "Also steers provider/model choice toward that language's benchmark leaders",
    )
    p.add_argument("--chapter-minutes", type=float, default=10.0, help="Target chapter length (default: %(default)s)")
    p.add_argument("-o", "--outdir", type=Path, default=Path("commentary_out"), help="Output directory")
    p.add_argument(
        "--provider",
        default="anthropic",
        choices=sorted(PROVIDERS) + ["auto"],
        help="Inference provider; 'auto' picks from the API keys you have set "
        "(default: %(default)s)",
    )
    p.add_argument(
        "--prefer",
        default="quality",
        choices=list(TIERS),
        help="Quality/cost profile used for default model choice and by --provider auto "
        "(default: %(default)s)",
    )
    p.add_argument(
        "--model",
        default=None,
        help="Model ID; defaults to the provider's model for the chosen --prefer tier",
    )
    p.add_argument(
        "--effort",
        default="high",
        choices=["low", "medium", "high", "xhigh", "max"],
        help="Effort level: native on Anthropic, mapped to reasoning effort on OpenAI, "
        "ignored elsewhere (default: %(default)s)",
    )
    p.add_argument(
        "--list-providers",
        action="store_true",
        help="Show the provider registry, pricing, and which API keys are set",
    )
    p.add_argument(
        "--continuous",
        action="store_true",
        help="Wall-to-wall renarration over a muted film (Wizard People mode); "
        "implied by --style narrator",
    )
    p.add_argument("--audio", action="store_true", help="Also render a spoken WAV track (local TTS)")
    p.add_argument("--dry-run", action="store_true", help="Show chapters and quiet windows; no API calls")
    return p


def _list_providers() -> None:
    print(f"{'provider':<12} {'key':<8} {'tier':<9} {'model':<48} {'$in/$out per Mtok'}")
    for name in sorted(PROVIDERS):
        prov = PROVIDERS[name]
        key = "set" if prov.key_set else prov.env_key
        for tier in TIERS:
            m = prov.model_for(tier)
            price = (
                f"{m.price_in:.2f} / {m.price_out:.2f}"
                if m.price_in is not None and m.price_out is not None
                else "varies"
            )
            print(f"{name:<12} {key:<8} {tier:<9} {m.id:<48} {price}")
            key = ""
        print(f"{'':<12} {'':<8} {prov.notes}")
    print("\nPricing as published July 2026; slugs are defaults — override with --model.")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list_providers:
        _list_providers()
        return 0

    if not args.title:
        print("error: --title is required", file=sys.stderr)
        return 2
    if not args.srt and args.runtime is None:
        print("error: provide --srt (preferred) or --runtime", file=sys.stderr)
        return 2
    if args.runtime is not None and args.runtime <= 0:
        print("error: --runtime must be positive", file=sys.stderr)
        return 2
    if args.chapter_minutes <= 0:
        print("error: --chapter-minutes must be positive", file=sys.stderr)
        return 2
    if args.srt and not args.srt.exists():
        print(f"error: subtitle file not found: {args.srt}", file=sys.stderr)
        return 2
    if args.notes and not args.notes.exists():
        print(f"error: notes file not found: {args.notes}", file=sys.stderr)
        return 2

    if args.srt:
        dialogue = parse_srt(args.srt.read_text(encoding="utf-8", errors="replace"))
        if not dialogue:
            print(f"error: no cues parsed from {args.srt}", file=sys.stderr)
            return 2
        chapters = split_chapters(dialogue, target_minutes=args.chapter_minutes)
        total_seconds = chapters[-1].end
        if args.runtime and args.runtime * 60 > total_seconds:
            total_seconds = args.runtime * 60
            chapters[-1].end = total_seconds
    else:
        total_seconds = args.runtime * 60
        chapters = chapters_from_runtime(total_seconds, target_minutes=args.chapter_minutes)

    lang_code = lang_name = None
    if args.language:
        try:
            lang_code, lang_name = normalize_language(args.language)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2

    continuous = args.continuous or args.style == "narrator"
    if continuous and not args.continuous:
        print("style 'narrator' implies --continuous: renarrating over a muted film")

    mode = "continuous narration" if continuous else "gap-fitted commentary"
    print(
        f"{args.title}: {format_timestamp(total_seconds)} across {len(chapters)} chapter(s), {mode}"
    )

    if args.dry_run:
        for ch in chapters:
            if continuous:
                print(
                    f"  ch{ch.index + 1:02d} {format_timestamp(ch.start)}–{format_timestamp(ch.end)}"
                    f"  {len(ch.cues)} dialogue cues, narrating all {ch.duration:.0f}s"
                )
            else:
                gaps = quiet_gaps(ch)
                room = sum(g.duration for g in gaps)
                print(
                    f"  ch{ch.index + 1:02d} {format_timestamp(ch.start)}–{format_timestamp(ch.end)}"
                    f"  {len(ch.cues)} dialogue cues, {len(gaps)} quiet windows ({room:.0f}s of room)"
                )
        return 0

    if lang_code and lang_code != "en":
        print(f"language: {lang_name}")

    try:
        if args.provider == "auto":
            provider, model = pick_provider(args.prefer, language=lang_code)
            if args.model:
                model = args.model
            profile = args.prefer + (f", {lang_name}-aware" if lang_code and lang_code != "en" else "")
            print(f"auto-picked provider {provider.name!r} ({profile})")
        else:
            provider = PROVIDERS[args.provider]
            model = args.model or default_model(provider, args.prefer, lang_code)
            if provider.name == "anthropic" and not (
                os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
            ):
                print(
                    "warning: ANTHROPIC_API_KEY is not set; relying on other SDK credentials",
                    file=sys.stderr,
                )
        backend = backend_for(provider, model, args.effort)
    except (NoProviderAvailableError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"provider: {provider.name}, model: {model}")

    notes = args.notes.read_text(encoding="utf-8") if args.notes else None
    movie = MovieInfo(title=args.title, director=args.director, year=args.year, notes=notes)
    gen = CommentaryGenerator(
        movie,
        persona=args.style,
        continuous=continuous,
        language=lang_name,
        backend=backend,
    )

    print("planning the track...")
    gen.plan_outline()

    all_cues: list[Cue] = []
    per_chapter: list[dict] = []
    for ch in chapters:
        print(f"recording chapter {ch.index + 1}/{len(chapters)}...", flush=True)
        cues = gen.chapter_cues(ch, total_chapters=len(chapters))
        all_cues.extend(cues)
        per_chapter.append(
            {
                "chapter": ch.index + 1,
                "start": ch.start,
                "end": ch.end,
                "cues": [{"start": c.start, "end": c.end, "text": c.text} for c in cues],
            }
        )
        print(f"  {len(cues)} cues")

    if not all_cues:
        print("error: the model produced no usable cues", file=sys.stderr)
        return 1

    args.outdir.mkdir(parents=True, exist_ok=True)
    (args.outdir / "commentary.srt").write_text(format_srt(all_cues), encoding="utf-8")
    (args.outdir / "commentary.vtt").write_text(format_vtt(all_cues), encoding="utf-8")
    (args.outdir / "commentary.json").write_text(
        json.dumps(
            {
                "title": args.title,
                "style": args.style,
                "continuous": continuous,
                "language": lang_name or "English",
                "provider": provider.name,
                "model": model,
                "outline": gen.outline,
                "chapters": per_chapter,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (args.outdir / "script.md").write_text(_script_markdown(args, gen, per_chapter), encoding="utf-8")

    print(f"wrote {len(all_cues)} cues to {args.outdir}/")

    if args.audio:
        from .audio import TTSUnavailableError, render_track

        wav = args.outdir / "commentary.wav"
        print("rendering audio (local TTS)...")
        try:
            render_track(all_cues, wav, total_seconds, language=lang_code)
            print(f"wrote {wav}")
        except TTSUnavailableError as e:
            print(f"audio skipped: {e}", file=sys.stderr)
            return 1
    return 0


def _script_markdown(args: argparse.Namespace, gen: CommentaryGenerator, chapters: list[dict]) -> str:
    lines = [f"# {args.title} — Commentary Track", ""]
    meta = [f"style: {args.style}", f"model: {gen.model}"]
    if args.director:
        meta.insert(0, f"director: {args.director}")
    lines.append(f"_{' · '.join(meta)}_")
    lines.append("")
    lines.append(
        "> This is an AI-generated, fictional commentary created with commentary-track. "
        "It is not a statement by the film's real cast or crew."
    )
    for ch in chapters:
        lines.append("")
        lines.append(
            f"## Chapter {ch['chapter']} ({format_timestamp(ch['start'])}–{format_timestamp(ch['end'])})"
        )
        lines.append("")
        for cue in ch["cues"]:
            lines.append(f"**[{format_timestamp(cue['start'])}]** {cue['text']}")
            lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
