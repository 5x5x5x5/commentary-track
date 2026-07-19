from commentary_track.srt import (
    Cue,
    format_srt,
    format_timestamp,
    format_vtt,
    parse_srt,
    parse_timestamp,
)

SAMPLE = """\
1
00:00:05,000 --> 00:00:07,500
<i>Hello there.</i>

2
00:00:10,250 --> 00:00:12,000
General Kenobi!
You are a bold one.

00:01:00,000 --> 00:01:02,000
Block with no index line.
"""


def test_parse_timestamp():
    assert parse_timestamp("01:02:03,456") == 3723.456
    assert parse_timestamp("00:00:00.5") == 0.5


def test_format_timestamp_roundtrip():
    assert format_timestamp(3723.456) == "01:02:03,456"
    assert format_timestamp(0) == "00:00:00,000"
    assert format_timestamp(0.5, vtt=True) == "00:00:00.500"


def test_parse_srt():
    cues = parse_srt(SAMPLE)
    assert len(cues) == 3
    assert cues[0] == Cue(5.0, 7.5, "Hello there.")
    assert cues[1].text == "General Kenobi! You are a bold one."
    assert cues[2].start == 60.0


def test_parse_srt_strips_tags_and_bom():
    cues = parse_srt("﻿1\n00:00:01,000 --> 00:00:02,000\n{\\an8}<b>Hi</b>\n")
    assert cues[0].text == "Hi"


def test_format_srt_roundtrip():
    cues = parse_srt(SAMPLE)
    assert parse_srt(format_srt(cues)) == cues


def test_format_vtt_header():
    out = format_vtt([Cue(1.0, 2.0, "Hi")])
    assert out.startswith("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHi")
