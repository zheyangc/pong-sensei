"""CLI for Pong-Sensei v0.2: fast Flash-Lite segmentation benchmark & FastAPI server."""

from __future__ import annotations

import argparse
import sys

import uvicorn
from dotenv import load_dotenv

from .gemini_pipeline import (
    DEFAULT_SEGMENTATION_MODEL,
    PipelineError,
    PongSenseiAI,
    parse_timestamp,
)
from .renderer import format_mmss


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pong-sensei",
        description="Pong-Sensei v0.2 CLI: Flash-Lite rally segmentation & API server.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # --- segment (fast Phase 1 cost & quality check) ---
    seg_p = sub.add_parser(
        "segment",
        help="Run Stage 1 dead-time removal with gemini-3.5-flash-lite and print detected rallies + token cost.",
    )
    src = seg_p.add_mutually_exclusive_group(required=True)
    src.add_argument("--video", type=str, help="Path to local video file (MP4/MOV/WebM).")
    src.add_argument("--url", type=str, help="Public YouTube URL.")
    seg_p.add_argument("--start", type=str, default=None, help="Optional clip start (e.g. 01:00).")
    seg_p.add_argument("--end", type=str, default=None, help="Optional clip end (e.g. 04:00).")
    seg_p.add_argument(
        "--model",
        type=str,
        default=None,
        help=f"Segmentation model (default: {DEFAULT_SEGMENTATION_MODEL}).",
    )
    seg_p.add_argument("--fps", type=float, default=1.0, help="Frame rate (default: 1.0).")

    # --- serve (run FastAPI backend) ---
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
            ai = PongSenseiAI(segmentation_model=args.model, segmentation_fps=args.fps)
            with_games, usage = ai.segment_match_video(
                source_type="upload" if args.video else "youtube",
                source_ref=args.video or args.url,
                clip_start_sec=clip_start,
                clip_end_sec=clip_end,
                progress_cb=print,
            )
            print(f"\nDetected {len(with_games)} active rallies:")
            for idx, (game_no, win) in enumerate(with_games, start=1):
                dur = win.end_sec - win.start_sec
                print(
                    f"  #{idx:02d} [G{game_no}] {format_mmss(win.start_sec)} - {format_mmss(win.end_sec)} "
                    f"({dur:.1f}s) {win.brief_note}"
                )
            print(
                f"\nUsage ({usage.model}): in={usage.input_tokens:,} | out={usage.output_tokens:,} | "
                f"est_cost=${usage.estimated_cost_usd:.5f}"
            )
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
