from commentary_track.generator import (
    CommentaryCue,
    CommentaryGenerator,
    MovieInfo,
    estimate_speech_seconds,
)
from commentary_track.scenes import Chapter, Gap


def fit(raw, gaps):
    return CommentaryGenerator._fit_to_gaps(raw, gaps)


def test_cue_inside_gap_kept():
    cues = fit([CommentaryCue(start_seconds=10, end_seconds=15, text="a nice shot")], [Gap(8, 20)])
    assert len(cues) == 1
    assert cues[0].start == 10 and cues[0].end == 15


def test_cue_outside_all_gaps_dropped():
    assert fit([CommentaryCue(start_seconds=50, end_seconds=55, text="hello")], [Gap(0, 10)]) == []


def test_cue_clamped_to_gap_end():
    cues = fit(
        [CommentaryCue(start_seconds=5, end_seconds=30, text="short remark")], [Gap(0, 10)]
    )
    assert cues[0].end == 10


def test_slightly_early_start_snapped_into_gap():
    cues = fit(
        [CommentaryCue(start_seconds=9.5, end_seconds=14, text="ok")], [Gap(10, 20)]
    )
    assert cues[0].start == 10


def test_overlapping_cues_resolved():
    raw = [
        CommentaryCue(start_seconds=0, end_seconds=10, text="first"),
        CommentaryCue(start_seconds=5, end_seconds=18, text="second"),
    ]
    cues = fit(raw, [Gap(0, 20)])
    assert len(cues) == 2
    assert cues[1].start >= cues[0].end


def test_overlapping_cue_squeezed_below_one_second_dropped():
    raw = [
        CommentaryCue(start_seconds=0, end_seconds=10, text="first"),
        CommentaryCue(start_seconds=5, end_seconds=11.1, text="tiny"),
    ]
    cues = fit(raw, [Gap(0, 20)])
    assert len(cues) == 1


def test_overlong_cue_for_gap_dropped():
    speech = " ".join(["word"] * 40)  # ~16s of speech in a 5s gap
    assert fit([CommentaryCue(start_seconds=0, end_seconds=5, text=speech)], [Gap(0, 5)]) == []


def test_cjk_speech_duration_and_prompt_pacing():
    # 45 Japanese chars (~10s of speech) should not fit in a 4s gap.
    jp = "このシーンの照明は本当に難しかったんですよ実は三回撮り直しましたからねえ本当に大変でした"
    assert estimate_speech_seconds(jp) > 8.0
    assert fit([CommentaryCue(start_seconds=0, end_seconds=4, text=jp)], [Gap(0, 4)]) == []

    gen = CommentaryGenerator(
        MovieInfo(title="Test"), persona="director", language="Japanese", client=object()
    )
    prompt = gen._chapter_prompt(Chapter(0, 0.0, 20.0, []), total=1, gaps=[Gap(0.0, 20.0)])
    assert "characters" in prompt


def test_empty_text_dropped():
    assert fit([CommentaryCue(start_seconds=1, end_seconds=5, text="   ")], [Gap(0, 10)]) == []
