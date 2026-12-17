from commentary_track.scenes import chapters_from_runtime, quiet_gaps, split_chapters
from commentary_track.srt import Cue


def make_cues(count: int, spacing: float = 30.0, duration: float = 3.0) -> list[Cue]:
    return [Cue(i * spacing, i * spacing + duration, f"line {i}") for i in range(count)]


def test_split_chapters_covers_film_without_overlap():
    cues = make_cues(80)  # ~40 minutes of dialogue
    chapters = split_chapters(cues, target_minutes=10)
    assert len(chapters) >= 3
    assert chapters[0].start == 0.0
    assert chapters[-1].end == cues[-1].end
    for a, b in zip(chapters, chapters[1:]):
        assert a.end == b.start
    assert sum(len(c.cues) for c in chapters) == len(cues)


def test_split_chapters_single_chapter_for_short_film():
    chapters = split_chapters(make_cues(5), target_minutes=10)
    assert len(chapters) == 1


def test_split_chapters_empty():
    assert split_chapters([]) == []


def test_chapters_from_runtime():
    chapters = chapters_from_runtime(90 * 60, target_minutes=10)
    assert len(chapters) == 9
    assert chapters[0].start == 0.0
    assert abs(chapters[-1].end - 90 * 60) < 1e-6


def test_quiet_gaps_between_dialogue():
    chapters = split_chapters(make_cues(10), target_minutes=60)
    gaps = quiet_gaps(chapters[0], min_gap=4.0)
    # 27s gaps between each pair of 3s cues
    assert len(gaps) == 9
    assert all(abs(g.duration - 27.0) < 1e-6 for g in gaps)


def test_quiet_gaps_no_dialogue_is_whole_chapter():
    from commentary_track.scenes import Chapter

    ch = Chapter(0, 100.0, 200.0, [])
    gaps = quiet_gaps(ch)
    assert len(gaps) == 1
    assert (gaps[0].start, gaps[0].end) == (100.0, 200.0)


def test_quiet_gaps_capped_and_ordered():
    cues = [Cue(i * 10.0, i * 10.0 + 2.0, "x") for i in range(40)]
    chapters = split_chapters(cues, target_minutes=60)
    gaps = quiet_gaps(chapters[0], min_gap=4.0, max_gaps=5)
    assert len(gaps) == 5
    assert gaps == sorted(gaps, key=lambda g: g.start)


def test_overlapping_cues_do_not_create_false_gaps():
    # A long cue (10..40) spans a nested short cue (12..14) and another (25..28).
    cues = [
        Cue(10.0, 40.0, "song lyric"),
        Cue(12.0, 14.0, "brief line"),
        Cue(25.0, 28.0, "another line"),
        Cue(50.0, 52.0, "after song"),
    ]
    chapters = split_chapters(cues, target_minutes=60)
    assert chapters[0].end == 52.0
    gaps = quiet_gaps(chapters[0], min_gap=4.0)
    # Only 0..10 and 40..50 are actually quiet — never 14..25 or 28..40.
    assert [(g.start, g.end) for g in gaps] == [(0.0, 10.0), (40.0, 50.0)]


def test_split_chapters_tracks_max_end_across_overlapping_cues():
    cues = [
        Cue(0.0, 620.0, "very long sign"),
        Cue(5.0, 8.0, "short line"),
        Cue(630.0, 635.0, "next scene"),
    ]
    chapters = split_chapters(cues, target_minutes=10)
    assert len(chapters) == 2
    assert chapters[0].end == 625.0
    assert chapters[1].start == 625.0
    assert chapters[1].end == 635.0
