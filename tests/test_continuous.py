from commentary_track.generator import CommentaryCue, CommentaryGenerator, MovieInfo
from commentary_track.scenes import Chapter
from commentary_track.srt import Cue


def make_gen(**kwargs) -> CommentaryGenerator:
    return CommentaryGenerator(
        MovieInfo(title="Test Film"), persona="narrator", client=object(), **kwargs
    )


def test_continuous_window_is_whole_chapter():
    gen = make_gen(continuous=True)
    ch = Chapter(0, 100.0, 700.0, [Cue(120.0, 123.0, "hi")])
    windows = gen._windows(ch)
    assert len(windows) == 1
    assert (windows[0].start, windows[0].end) == (100.0, 700.0)


def test_default_windows_are_quiet_gaps():
    gen = make_gen(continuous=False)
    ch = Chapter(0, 0.0, 100.0, [Cue(40.0, 43.0, "hi")])
    windows = gen._windows(ch)
    assert len(windows) == 2  # before and after the lone dialogue cue


def test_continuous_prompt_mentions_muted_film():
    gen = make_gen(continuous=True)
    ch = Chapter(0, 0.0, 600.0, [Cue(10.0, 12.0, "hello")])
    prompt = gen._chapter_prompt(ch, total=5, gaps=gen._windows(ch))
    assert "muted" in prompt
    assert "wall to wall" in prompt


def test_continuous_fit_keeps_back_to_back_cues():
    gen = make_gen(continuous=True)
    ch = Chapter(0, 0.0, 60.0, [])
    raw = [
        CommentaryCue(start_seconds=0, end_seconds=20, text="And so it begins."),
        CommentaryCue(start_seconds=20, end_seconds=40, text="Our hero rises."),
        CommentaryCue(start_seconds=40, end_seconds=60, text="The cheese hums."),
    ]
    cues = CommentaryGenerator._fit_to_gaps(raw, gen._windows(ch))
    assert len(cues) == 3
    assert cues[0].start == 0 and cues[-1].end == 60
