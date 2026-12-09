"""Unit tests for v0.2 Flash-Lite chunked segmentation, game divider detection, and report synthesis."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pong_sensei.gemini_pipeline import (
    DEFAULT_SEGMENTATION_MODEL,
    PipelineError,
    PongSenseiAI,
    assign_game_numbers,
    build_time_chunks,
    extract_youtube_video_id,
    normalize_and_merge_windows,
    parse_timestamp,
)
from pong_sensei.models import (
    DrillPrescription,
    MatchMeta,
    RallyItem,
    RallySegmentationOutput,
    RawRallyWindow,
    TacticalIssue,
    TacticalReport,
    TagCode,
)


def test_youtube_id_and_chunk_splitting() -> None:
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=Tx8ylwTUj5U&t=10s") == "Tx8ylwTUj5U"
    assert extract_youtube_video_id("https://youtu.be/Tx8ylwTUj5U") == "Tx8ylwTUj5U"
    assert parse_timestamp("12:30") == 750.0

    # 12-minute video -> split into overlapping 5-min chunks
    chunks = build_time_chunks(start_sec=0.0, end_sec=720.0, chunk_size_sec=300.0, overlap_sec=15.0)
    assert len(chunks) == 3
    assert chunks[0] == (0.0, 300.0)
    assert chunks[1] == (285.0, 585.0)
    assert chunks[2] == (570.0, 720.0)


def test_normalize_merge_and_auto_game_dividers() -> None:
    chunk1 = (
        0.0,
        300.0,
        [
            RawRallyWindow(start_sec=260.0, end_sec=265.0),
            RawRallyWindow(start_sec=290.0, end_sec=296.0),
        ],
    )
    chunk2 = (
        285.0,
        585.0,
        [
            # Relative 5.5..11.5 => absolute 290.5..296.5 -> should merge with chunk1's 290..296!
            RawRallyWindow(start_sec=5.5, end_sec=11.5),
            # 63.5s gap -> Game 2!
            RawRallyWindow(start_sec=75.0, end_sec=82.0),
        ],
    )
    merged = normalize_and_merge_windows([chunk1, chunk2])
    assert [(w.start_sec, w.end_sec) for w in merged] == [
        (260.0, 265.0),
        (290.0, 296.5),
        (360.0, 367.0),
    ]

    with_games = assign_game_numbers(merged, game_gap_threshold_sec=45.0)
    assert [g for g, _ in with_games] == [1, 1, 2]


def test_flash_lite_segmentation_and_text_report_with_usage() -> None:
    seg_json = RallySegmentationOutput(
        rallies=[
            RawRallyWindow(start_sec=5.0, end_sec=10.0),
            RawRallyWindow(start_sec=18.0, end_sec=24.0),
            RawRallyWindow(start_sec=80.0, end_sec=86.0),  # >45s gap -> Game 2
        ]
    ).model_dump_json()

    report_json = TacticalReport(
        tldr="发球轮稳健，但接发球失误偏多。",
        top_issues=[
            TacticalIssue(
                title="接发球吃转",
                impact="占总失分 100%",
                evidence_rallies=[2, 99],
                analysis="接下旋球板形过压。",
            )
        ],
        strengths=["正手主动进攻命中率高 [#1]。"],
        next_match_adjustments=["多用劈长限制对方上手。"],
        drills=[DrillPrescription(name="多球接短下旋", setup="发短下旋至反手", goal="上台 90%")],
    ).model_dump_json()

    calls: list[dict] = []

    class FakeInteractions:
        def create(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                return SimpleNamespace(
                    output_text=seg_json,
                    usage=SimpleNamespace(total_input_tokens=18000, total_output_tokens=200, total_tokens=18200),
                )
            return SimpleNamespace(
                output_text=report_json,
                usage=SimpleNamespace(total_input_tokens=1200, total_output_tokens=400, total_tokens=1600),
            )

    ai = PongSenseiAI(client=SimpleNamespace(interactions=FakeInteractions()))
    assert ai.segmentation_model == DEFAULT_SEGMENTATION_MODEL

    with_games, seg_usage = ai.segment_match_video(
        source_type="youtube",
        source_ref="https://www.youtube.com/watch?v=Tx8ylwTUj5U",
        clip_start_sec=0.0,
        clip_end_sec=180.0,
    )
    assert len(with_games) == 3
    assert [g for g, _ in with_games] == [1, 1, 2]
    assert seg_usage.estimated_cost_usd < 0.01  # Verified ultra-low cost!
    assert calls[0]["model"] == "gemini-3.5-flash-lite"

    match = MatchMeta(
        id="m1",
        title="League vs Mike",
        source_type="youtube",
        source_ref="https://www.youtube.com/watch?v=Tx8ylwTUj5U",
    )
    rallies = [
        RallyItem(
            id="r1",
            match_id="m1",
            sequence_no=1,
            game_no=1,
            start_sec=5.0,
            end_sec=10.0,
            server="me",
            winner="me",
            tag_code=TagCode.FH_WINNER,
        ),
        RallyItem(
            id="r2",
            match_id="m1",
            sequence_no=2,
            game_no=1,
            start_sec=18.0,
            end_sec=24.0,
            server="opponent",
            winner="opponent",
            tag_code=TagCode.RECEIVE_ERROR,
            note="反手搓短下网",
        ),
    ]
    stats, report, rep_usage = ai.generate_tactical_report(match, rallies)
    assert stats.my_total_points == 1
    assert report.top_issues[0].evidence_rallies == [2]  # 99 sanitized out
    assert rep_usage.estimated_cost_usd < 0.01


def test_report_requires_at_least_one_tagged_rally() -> None:
    ai = PongSenseiAI(client=SimpleNamespace(interactions=SimpleNamespace()))
    match = MatchMeta(
        id="m1",
        title="Empty",
        source_type="youtube",
        source_ref="https://www.youtube.com/watch?v=Tx8ylwTUj5U",
    )
    rallies = [
        RallyItem(id="r1", match_id="m1", sequence_no=1, game_no=1, start_sec=1.0, end_sec=5.0)
    ]
    with pytest.raises(PipelineError, match="Tag at least one rally"):
        ai.generate_tactical_report(match, rallies)
