"""Tests for TAL evaluation framework, short-window chunking, deduplication, and minimal segmenter."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pong_sensei.eval_framework import (
    TimeInterval,
    append_eval_history,
    evaluate_predictions,
    render_html_diff,
)
from pong_sensei.hybrid_segmenter import (
    HybridRallySegmenter,
    build_short_windows,
    deduplicate_short_window_rallies,
)
from pong_sensei.models import RallySegmentationOutput, RawRallyWindow


def test_tal_evaluator_hungarian_matching_prevents_split_gaming(tmp_path: Path) -> None:
    gt = [
        TimeInterval(start_sec=10.0, end_sec=16.0),
        TimeInterval(start_sec=30.0, end_sec=36.0),
        TimeInterval(start_sec=50.0, end_sec=56.0),
    ]
    preds = [
        TimeInterval(start_sec=10.4, end_sec=15.8),
        TimeInterval(start_sec=30.0, end_sec=32.5),
        TimeInterval(start_sec=33.5, end_sec=36.0),
        TimeInterval(start_sec=50.2, end_sec=56.2),
    ]
    rep = evaluate_predictions(
        gt_rallies=gt,
        pred_rallies=preds,
        dataset_name="unit_ds",
        run_label="test1",
        clip_start_sec=0.0,
        clip_end_sec=70.0,
    )
    assert rep.tp == 2
    assert rep.fp == 2
    assert rep.fn == 1
    assert rep.start_mae_sec <= 0.4
    assert rep.end_mae_sec <= 0.3

    hist = tmp_path / "history.jsonl"
    append_eval_history(rep, hist)
    assert hist.is_file() and "unit_ds" in hist.read_text(encoding="utf-8")

    html_path = render_html_diff(rep, tmp_path / "diff.html")
    html_text = html_path.read_text(encoding="utf-8")
    assert "Pong-Sensei Eval: unit_ds" in html_text
    assert "gt-fn" in html_text and "pred-fp" in html_text


def test_build_short_windows_overlap() -> None:
    wins = build_short_windows(duration_sec=180.0, window_size_sec=75.0, overlap_sec=10.0)
    assert wins == [(0.0, 75.0), (65.0, 140.0), (130.0, 180.0)]
    assert build_short_windows(duration_sec=60.0, window_size_sec=75.0) == [(0.0, 60.0)]


def test_deduplicate_prefers_non_edge_clipped_window() -> None:
    w1 = (0.0, 75.0, [RawRallyWindow(start_sec=70.0, end_sec=75.0, brief_note="clipped")], True)
    w2 = (65.0, 140.0, [RawRallyWindow(start_sec=70.0, end_sec=78.5, brief_note="full")], True)
    w3 = (130.0, 205.0, [RawRallyWindow(start_sec=10.0, end_sec=16.0, brief_note="rel")], True)

    merged = deduplicate_short_window_rallies([w1, w2, w3])
    assert len(merged) == 2
    assert (merged[0].start_sec, merged[0].end_sec) == (70.0, 78.5)
    assert (merged[1].start_sec, merged[1].end_sec) == (140.0, 146.0)


def test_minimal_segmenter_youtube_fallback_end_to_end() -> None:
    seg_out = RallySegmentationOutput(
        rallies=[
            RawRallyWindow(start_sec=12.0, end_sec=17.5, brief_note="serve+rally"),
            RawRallyWindow(start_sec=28.0, end_sec=33.0, brief_note="3rd ball"),
        ]
    ).model_dump_json()

    class FakeInteractions:
        def create(self, **kwargs):
            return SimpleNamespace(
                output_text=seg_out,
                usage=SimpleNamespace(total_input_tokens=12000, total_output_tokens=100, total_tokens=12100),
            )

    seg = HybridRallySegmenter(
        client=SimpleNamespace(interactions=FakeInteractions()),
        model="gemini-4-hydrogen",
        window_size_sec=75.0,
    )
    with_games, usage = seg.segment(
        source_type="youtube",
        source_ref="https://www.youtube.com/watch?v=INVALID_TEST_ID_000",
        clip_start_sec=0.0,
        clip_end_sec=60.0,
    )
    assert len(with_games) == 2
    assert usage.model == "gemini-4-hydrogen"
