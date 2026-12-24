"""CLI for Pong-Sensei: hybrid rally segmentation, TAL evaluation, GT export, & API server."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from .db import MatchRepository
from .eval_framework import (
    GroundTruthDataset,
    TimeInterval,
    append_eval_history,
    evaluate_predictions,
    format_console_summary,
    render_html_diff,
)
from .gemini_pipeline import (
    DEFAULT_SEGMENTATION_MODEL,
    PipelineError,
    PongSenseiAI,
    parse_timestamp,
)
from .hybrid_segmenter import DEFAULT_HYBRID_MODEL, HybridRallySegmenter
from .renderer import format_mmss


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pong-sensei",
        description="Pong-Sensei CLI: high-accuracy rally segmentation, TAL evaluation & API server.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # --- segment ---
    seg_p = sub.add_parser(
        "segment",
        help="Run rally segmentation (default: 3-layer hybrid audio+motion+timecoded Gemini 4).",
    )
    src = seg_p.add_mutually_exclusive_group(required=True)
    src.add_argument("--video", type=str, help="Path to local video file (up to 1h / 5GB).")
    src.add_argument("--url", type=str, help="Public YouTube URL.")
    seg_p.add_argument("--start", type=str, default=None, help="Optional clip start (e.g. 00:00).")
    seg_p.add_argument("--end", type=str, default=None, help="Optional clip end (e.g. 05:00).")
    seg_p.add_argument(
        "--mode",
        choices=["hybrid", "legacy"],
        default="hybrid",
        help="Segmentation engine: 'hybrid' (default, >=90%% target) or 'legacy' (v0.2 flash-lite baseline).",
    )
    seg_p.add_argument(
        "--model",
        type=str,
        default=None,
        help=f"Gemini model override (hybrid default: {DEFAULT_HYBRID_MODEL}, legacy default: {DEFAULT_SEGMENTATION_MODEL}).",
    )
    seg_p.add_argument("--fps", type=float, default=2.0, help="Proxy / sampling FPS (default: 2.0).")
    seg_p.add_argument("--window-sec", type=float, default=75.0, help="Short window length in seconds (default: 75).")
    seg_p.add_argument("--out-json", type=str, default=None, help="Optional path to save predicted intervals JSON.")

    # --- eval ---
    eval_p = sub.add_parser(
        "eval",
        help="Evaluate predicted rallies against a frozen Ground Truth dataset (Hungarian 1-to-1 tIoU F1 + HTML diff).",
    )
    eval_p.add_argument("--gt", type=str, required=True, help="Path to frozen GroundTruthDataset .gt.json.")
    eval_mode = eval_p.add_mutually_exclusive_group(required=True)
    eval_mode.add_argument("--pred", type=str, help="Path to saved predictions JSON (list of {start_sec, end_sec}).")
    eval_mode.add_argument(
        "--run-live",
        action="store_true",
        help="Run segmentation live against the GT video/YouTube source and score immediately.",
    )
    eval_p.add_argument("--mode", choices=["hybrid", "legacy"], default="hybrid")
    eval_p.add_argument("--model", type=str, default=None)
    eval_p.add_argument("--fps", type=float, default=2.0)
    eval_p.add_argument("--label", type=str, default="hybrid-run", help="Experiment run label for history ledger.")
    eval_p.add_argument("--out-dir", type=str, default="eval/runs", help="Directory for history.jsonl & diff.html.")

    # --- export-gt ---
    exp_p = sub.add_parser(
        "export-gt",
        help="Export a human-verified match from SQLite into a frozen .gt.json benchmark file.",
    )
    exp_p.add_argument("--match-id", type=str, required=True)
    exp_p.add_argument("--name", type=str, required=True)
    exp_p.add_argument("--split", choices=["dev", "holdout"], default="dev")
    exp_p.add_argument("--out", type=str, required=True)
    exp_p.add_argument("--db", type=str, default=None, help="Optional SQLite DB path.")

    # --- serve ---
    srv_p = sub.add_parser("serve", help="Start the Pong-Sensei FastAPI backend server.")
    srv_p.add_argument("--host", type=str, default="127.0.0.1")
    srv_p.add_argument("--port", type=int, default=8000)
    srv_p.add_argument("--reload", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "segment":
            clip_start = parse_timestamp(args.start) if args.start else None
            clip_end = parse_timestamp(args.end) if args.end else None
            source_type = "upload" if args.video else "youtube"
            source_ref = args.video or args.url

            t0 = time.time()
            if args.mode == "hybrid":
                seg = HybridRallySegmenter(
                    model=args.model or DEFAULT_HYBRID_MODEL,
                    proxy_fps=args.fps,
                    window_size_sec=args.window_sec,
                )
                with_games, usage = seg.segment(
                    source_type=source_type,
                    source_ref=source_ref,
                    clip_start_sec=clip_start,
                    clip_end_sec=clip_end,
                    progress_cb=print,
                )
            else:
                ai = PongSenseiAI(
                    segmentation_model=args.model or DEFAULT_SEGMENTATION_MODEL,
                    segmentation_fps=args.fps,
                )
                with_games, usage = ai.segment_match_video(
                    source_type=source_type,
                    source_ref=source_ref,
                    clip_start_sec=clip_start,
                    clip_end_sec=clip_end,
                    progress_cb=print,
                )
            elapsed = time.time() - t0

            print(f"\nDetected {len(with_games)} active rallies in {elapsed:.1f}s:")
            intervals_out = []
            for idx, (game_no, win) in enumerate(with_games, start=1):
                dur = win.end_sec - win.start_sec
                print(
                    f"  #{idx:02d} [G{game_no}] {format_mmss(win.start_sec)} - {format_mmss(win.end_sec)} "
                    f"({dur:.1f}s) {win.brief_note}"
                )
                intervals_out.append(
                    {"start_sec": win.start_sec, "end_sec": win.end_sec, "note": win.brief_note}
                )
            print(
                f"\nUsage ({usage.model}): in={usage.input_tokens:,} | out={usage.output_tokens:,} | "
                f"est_cost=${usage.estimated_cost_usd:.5f}"
            )
            if args.out_json:
                out_p = Path(args.out_json)
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(json.dumps(intervals_out, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"Saved predictions to {out_p}")
            return 0

        if args.command == "eval":
            gt = GroundTruthDataset.model_validate_json(
                Path(args.gt).expanduser().read_text(encoding="utf-8")
            )
            runtime_sec = 0.0
            cost_usd = 0.0

            if args.run_live:
                t0 = time.time()
                if args.mode == "hybrid":
                    seg = HybridRallySegmenter(
                        model=args.model or DEFAULT_HYBRID_MODEL,
                        proxy_fps=args.fps,
                    )
                    with_games, usage = seg.segment(
                        source_type=gt.source_type,
                        source_ref=gt.source_ref,
                        clip_start_sec=gt.clip_start_sec,
                        clip_end_sec=gt.clip_end_sec,
                        progress_cb=print,
                    )
                else:
                    ai = PongSenseiAI(
                        segmentation_model=args.model or DEFAULT_SEGMENTATION_MODEL,
                        segmentation_fps=args.fps,
                    )
                    with_games, usage = ai.segment_match_video(
                        source_type=gt.source_type,
                        source_ref=gt.source_ref,
                        clip_start_sec=gt.clip_start_sec,
                        clip_end_sec=gt.clip_end_sec,
                        progress_cb=print,
                    )
                runtime_sec = time.time() - t0
                cost_usd = usage.estimated_cost_usd
                pred_intervals = [
                    TimeInterval(start_sec=w.start_sec, end_sec=w.end_sec, note=w.brief_note)
                    for _, w in with_games
                ]
            else:
                raw = json.loads(Path(args.pred).expanduser().read_text(encoding="utf-8"))
                items = raw["rallies"] if isinstance(raw, dict) and "rallies" in raw else raw
                pred_intervals = [TimeInterval.model_validate(item) for item in items]

            report = evaluate_predictions(
                gt_rallies=gt.rallies,
                pred_rallies=pred_intervals,
                dataset_name=gt.name,
                split=gt.split,
                run_label=args.label,
                clip_start_sec=gt.clip_start_sec,
                clip_end_sec=gt.clip_end_sec,
                runtime_sec=runtime_sec,
                estimated_cost_usd=cost_usd,
            )
            out_root = Path(args.out_dir)
            append_eval_history(report, out_root / "history.jsonl")
            diff_html = render_html_diff(report, out_root / f"{gt.name}_{args.label}" / "diff.html")
            print("\n" + format_console_summary(report))
            print(f"\nVisual Timeline Diff: {diff_html.resolve()}")
            print(f"History Ledger:       {(out_root / 'history.jsonl').resolve()}")
            return 0

        if args.command == "export-gt":
            default_db = Path(
                os.getenv("PONG_SENSEI_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data"))
            ) / "pong_sensei.db"
            db_path = Path(args.db) if args.db else default_db
            repo = MatchRepository(db_path)
            match = repo.get_match(args.match_id)
            if not match:
                raise ValueError(f"Match not found in {db_path}: {args.match_id}")
            rallies = repo.list_rallies(args.match_id, include_deleted=False)
            c_start = match.clip_start_sec or 0.0
            c_end = match.clip_end_sec or match.duration_sec or max((r.end_sec for r in rallies), default=c_start + 60.0)
            gt = GroundTruthDataset(
                name=args.name,
                split=args.split,
                source_type=match.source_type,
                source_ref=match.source_ref,
                clip_start_sec=c_start,
                clip_end_sec=c_end,
                rallies=[TimeInterval(start_sec=r.start_sec, end_sec=r.end_sec, note=r.note) for r in rallies],
                notes=f"Exported via CLI from match_id={match.id}",
            )
            out_p = Path(args.out)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(gt.model_dump_json(indent=2), encoding="utf-8")
            print(f"Exported {len(gt.rallies)} ground-truth rallies to {out_p.resolve()}")
            return 0

        if args.command == "serve":
            uvicorn.run(
                "pong_sensei.api:app",
                host=args.host,
                port=args.port,
                reload=args.reload,
            )
            return 0
    except (PipelineError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
