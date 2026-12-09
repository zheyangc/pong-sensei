"""Pong-Sensei v0.2 cost-optimized Gemini pipeline:
- Stage 1: Ultra-low-cost `gemini-3.5-flash-lite` @ 1fps with 5-min chunking & auto game-divider detection.
- Stage 3: Text-only `gemini-4-hydrogen` tactical report from 100%-verified user tags.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urlparse

from google import genai

from .media import (
    GEMINI_MAX_FILE_BYTES,
    PROXY_THRESHOLD_BYTES,
    MediaError,
    create_analysis_proxy,
    probe_video_duration,
)
from .models import (
    MatchMeta,
    MatchStats,
    RallyItem,
    RallySegmentationOutput,
    RawRallyWindow,
    TacticalReport,
    UsageRecord,
)
from .prompts import build_segmentation_prompt, build_tactical_report_prompt
from .stats import compute_match_stats

logger = logging.getLogger(__name__)

DEFAULT_SEGMENTATION_MODEL = "gemini-3.5-flash-lite"
DEFAULT_REPORT_MODEL = "gemini-4-hydrogen"

# Approximate USD per 1M tokens (input, output) for transparent UI budget tracking.
MODEL_PRICE_PER_MILLION: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-flash-lite": (0.10, 0.40),
    "gemini-4-hydrogen": (0.50, 3.00),
    "gemini-4-argon": (1.25, 10.00),
    "gemini-4-neon": (2.00, 12.00),
}

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
}


class PipelineError(RuntimeError):
    """Raised when video ingestion or Gemini API calls fail."""


def is_youtube_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    return parsed.scheme in {"http", "https"} and parsed.netloc.lower() in YOUTUBE_HOSTS


def extract_youtube_video_id(url: str) -> Optional[str]:
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower()
    if host in {"youtu.be", "www.youtu.be"}:
        vid = parsed.path.lstrip("/").split("/")[0]
        return vid or None
    if host in YOUTUBE_HOSTS:
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            return qs["v"][0]
        match = re.search(r"/(?:shorts|embed|live)/([A-Za-z0-9_-]{6,})", parsed.path)
        if match:
            return match.group(1)
    return None


def format_offset_seconds(seconds: float) -> str:
    clamped = max(0.0, round(seconds, 2))
    if clamped.is_integer():
        return f"{int(clamped)}s"
    return f"{clamped}s"


def parse_timestamp(value: str | float | int) -> float:
    """Parse 'MM:SS', 'HH:MM:SS', '120s', or numeric seconds into float seconds."""
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError("Timestamp cannot be negative.")
        return float(value)

    raw = value.strip().lower()
    if raw.endswith("s") and ":" not in raw:
        raw = raw[:-1]
    if ":" not in raw:
        sec = float(raw)
        if sec < 0:
            raise ValueError("Timestamp cannot be negative.")
        return sec

    parts = raw.split(":")
    if len(parts) not in {2, 3}:
        raise ValueError(f"Unsupported timestamp format: {value!r}")
    nums = [float(p) for p in parts]
    if any(n < 0 for n in nums):
        raise ValueError("Timestamp parts cannot be negative.")
    if len(nums) == 2:
        return nums[0] * 60.0 + nums[1]
    return nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]


def estimate_usage_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    in_price, out_price = MODEL_PRICE_PER_MILLION.get(model, (0.50, 3.00))
    cost = (input_tokens * in_price + output_tokens * out_price) / 1_000_000.0
    return round(cost, 6)


def extract_usage(interaction: Any, stage: str, model: str) -> UsageRecord:
    """Safely extract token usage from a Gemini Interaction object."""
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return UsageRecord(stage=stage, model=model)

    in_tok = int(getattr(usage, "total_input_tokens", 0) or getattr(usage, "input_tokens", 0) or 0)
    out_tok = int(
        getattr(usage, "total_output_tokens", 0) or getattr(usage, "output_tokens", 0) or 0
    )
    tot_tok = int(getattr(usage, "total_tokens", 0) or (in_tok + out_tok))
    return UsageRecord(
        stage=stage,
        model=model,
        input_tokens=in_tok,
        output_tokens=out_tok,
        total_tokens=tot_tok,
        estimated_cost_usd=estimate_usage_cost(model, in_tok, out_tok),
    )


def build_time_chunks(
    start_sec: Optional[float],
    end_sec: Optional[float],
    duration_sec: Optional[float] = None,
    chunk_size_sec: float = 300.0,
    overlap_sec: float = 15.0,
) -> list[tuple[Optional[float], Optional[float]]]:
    """Split long matches (>5 min) into overlapping 5-min windows to keep timestamps crisp."""
    effective_start = start_sec or 0.0
    effective_end = end_sec if end_sec is not None else duration_sec

    if effective_end is None:
        # Unknown video duration (e.g., full YouTube URL with no --end): single pass.
        return [(start_sec, None)]

    total_span = effective_end - effective_start
    if total_span <= chunk_size_sec + 30.0:
        return [(start_sec, effective_end)]

    chunks: list[tuple[Optional[float], Optional[float]]] = []
    cursor = effective_start
    step = max(30.0, chunk_size_sec - overlap_sec)
    while cursor < effective_end:
        c_end = min(cursor + chunk_size_sec, effective_end)
        chunks.append((round(cursor, 2), round(c_end, 2)))
        if c_end >= effective_end:
            break
        cursor += step
    return chunks


def normalize_and_merge_windows(
    chunk_results: list[tuple[float, Optional[float], list[RawRallyWindow]]],
    min_duration_sec: float = 0.8,
    merge_overlap_gap_sec: float = 1.0,
) -> list[RawRallyWindow]:
    """Normalize chunk-relative timestamps to absolute seconds and deduplicate overlapping chunks."""
    all_windows: list[RawRallyWindow] = []

    for chunk_start, chunk_end, raw_list in chunk_results:
        if not raw_list:
            continue
        already_absolute = False
        if chunk_start > 0:
            min_start = min(w.start_sec for w in raw_list)
            if min_start >= chunk_start - 1.0:
                if chunk_end is None or max(w.end_sec for w in raw_list) <= chunk_end + 5.0:
                    already_absolute = True

        for w in raw_list:
            s = w.start_sec if already_absolute else w.start_sec + chunk_start
            e = w.end_sec if already_absolute else w.end_sec + chunk_start
            if chunk_end is not None:
                s = min(s, chunk_end)
                e = min(e, chunk_end)
            if e - s < min_duration_sec:
                continue
            all_windows.append(
                RawRallyWindow(start_sec=round(s, 2), end_sec=round(e, 2), brief_note=w.brief_note.strip())
            )

    if not all_windows:
        return []

    all_windows.sort(key=lambda w: (w.start_sec, w.end_sec))
    merged: list[RawRallyWindow] = [all_windows[0]]
    for current in all_windows[1:]:
        prev = merged[-1]
        # Overlapping or near-duplicate from chunk overlap zone -> merge cleanly
        if current.start_sec <= prev.end_sec + merge_overlap_gap_sec:
            prev.end_sec = max(prev.end_sec, current.end_sec)
            if not prev.brief_note and current.brief_note:
                prev.brief_note = current.brief_note
        else:
            merged.append(current)

    return merged


def assign_game_numbers(
    windows: list[RawRallyWindow],
    game_gap_threshold_sec: float = 45.0,
) -> list[tuple[int, RawRallyWindow]]:
    """Auto-suggest game dividers whenever dead time between rallies exceeds 45 seconds."""
    if not windows:
        return []
    result: list[tuple[int, RawRallyWindow]] = []
    current_game = 1
    prev_end: Optional[float] = None
    for w in windows:
        if prev_end is not None and (w.start_sec - prev_end) >= game_gap_threshold_sec:
            current_game += 1
        result.append((current_game, w))
        prev_end = w.end_sec
    return result


class PongSenseiAI:
    """Cost-optimized Gemini Interactions API service for Pong-Sensei v0.2."""

    def __init__(
        self,
        client: Optional[Any] = None,
        segmentation_model: Optional[str] = None,
        report_model: Optional[str] = None,
        segmentation_fps: float = 1.0,
        chunk_size_sec: float = 300.0,
        max_workers: int = 3,
    ) -> None:
        self.client = client or genai.Client()
        self.segmentation_model = (
            segmentation_model
            or os.getenv("PONG_SENSEI_SEGMENTATION_MODEL")
            or DEFAULT_SEGMENTATION_MODEL
        )
        self.report_model = (
            report_model
            or os.getenv("PONG_SENSEI_REPORT_MODEL")
            or DEFAULT_REPORT_MODEL
        )
        self.segmentation_fps = segmentation_fps
        self.chunk_size_sec = chunk_size_sec
        self.max_workers = max(1, max_workers)

    def _prepare_video_source(
        self,
        source_type: str,
        source_ref: str,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> tuple[str, Optional[str], Optional[str], Optional[float]]:
        """Return (video_uri, mime_type, uploaded_file_name_for_cleanup, probed_duration_sec)."""
        if source_type == "youtube":
            if not is_youtube_url(source_ref):
                raise PipelineError("Please provide a valid public YouTube URL.")
            return source_ref, None, None, None

        video_path = Path(source_ref).expanduser().resolve()
        if not video_path.is_file():
            raise PipelineError(f"Local video file not found: {video_path}")

        probed_duration = probe_video_duration(video_path)
        file_size = video_path.stat().st_size
        upload_path = video_path

        # Shrink large phone recordings (> 50 MB, or > 2 GB Gemini Files API limit) into a
        # lightweight 480p @ 2fps proxy for Stage 1 while keeping the original file for playback.
        if file_size > PROXY_THRESHOLD_BYTES:
            proxy_path = video_path.parent / "stage1_proxy.mp4"
            if proxy_path.is_file() and proxy_path.stat().st_size > 0:
                upload_path = proxy_path
                if progress_cb:
                    mb = proxy_path.stat().st_size / (1024 * 1024)
                    progress_cb(f"Reusing cached lightweight Stage-1 proxy ({mb:.1f} MB)...")
            else:
                orig_mb = file_size / (1024 * 1024)
                if progress_cb:
                    progress_cb(
                        f"Video is {orig_mb:.0f} MB — compressing lightweight 360p/1.5fps proxy for fast AI upload..."
                    )
                try:
                    upload_path = create_analysis_proxy(video_path, proxy_path, fps=1.5, max_height=360)
                    proxy_mb = upload_path.stat().st_size / (1024 * 1024)
                    if progress_cb:
                        progress_cb(
                            f"Proxy ready ({orig_mb:.0f} MB → {proxy_mb:.1f} MB). Uploading to Gemini..."
                        )
                except MediaError as exc:
                    if file_size >= GEMINI_MAX_FILE_BYTES:
                        raise PipelineError(str(exc)) from exc
                    logger.warning("Proxy creation failed (%s); falling back to original file.", exc)
                    upload_path = video_path

        guessed_mime, _ = mimetypes.guess_type(str(upload_path))
        mime_type = guessed_mime or "video/mp4"

        if progress_cb:
            up_mb = upload_path.stat().st_size / (1024 * 1024)
            progress_cb(f"Uploading video to Gemini Files API ({upload_path.name}, {up_mb:.1f} MB)...")
        uploaded = self.client.files.upload(file=str(upload_path))

        while True:
            state = getattr(uploaded, "state", None)
            state_name = getattr(state, "name", state)
            if state_name == "ACTIVE":
                break
            if state_name == "FAILED":
                raise PipelineError(f"Gemini Files API failed to process: {uploaded.name}")
            if progress_cb:
                progress_cb(f"Processing uploaded video (state={state_name})...")
            time.sleep(3)
            uploaded = self.client.files.get(name=uploaded.name)

        return (
            uploaded.uri,
            getattr(uploaded, "mime_type", None) or mime_type,
            uploaded.name,
            probed_duration,
        )

    def _segment_chunk(
        self,
        uri: str,
        mime_type: Optional[str],
        start_sec: Optional[float],
        end_sec: Optional[float],
    ) -> tuple[list[RawRallyWindow], UsageRecord]:
        video_block: dict[str, Any] = {"type": "video", "uri": uri}
        if mime_type:
            video_block["mime_type"] = mime_type

        processing: dict[str, Any] = {
            "type": "static",
            "fps": self.segmentation_fps,
        }
        if start_sec is not None:
            processing["start_offset"] = format_offset_seconds(start_sec)
        if end_sec is not None:
            processing["end_offset"] = format_offset_seconds(end_sec)
        video_block["processing"] = processing

        interaction = self.client.interactions.create(
            model=self.segmentation_model,
            input=[video_block, {"type": "text", "text": build_segmentation_prompt()}],
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": RallySegmentationOutput.model_json_schema(),
            },
        )
        if not interaction.output_text:
            raise PipelineError("Segmentation returned empty output_text.")

        parsed = RallySegmentationOutput.model_validate_json(interaction.output_text)
        usage = extract_usage(interaction, stage="segmentation", model=self.segmentation_model)
        return parsed.rallies, usage

    def segment_match_video(
        self,
        source_type: str,
        source_ref: str,
        clip_start_sec: Optional[float] = None,
        clip_end_sec: Optional[float] = None,
        duration_sec: Optional[float] = None,
        cleanup_uploaded_file: bool = True,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> tuple[list[tuple[int, RawRallyWindow]], UsageRecord]:
        """Run Stage 1 dead-time removal using ultra-low-cost Flash-Lite @ 1fps."""
        uri, mime_type, uploaded_name, probed_duration = self._prepare_video_source(
            source_type=source_type,
            source_ref=source_ref,
            progress_cb=progress_cb,
        )
        effective_duration = duration_sec or probed_duration
        try:
            chunks = build_time_chunks(
                start_sec=clip_start_sec,
                end_sec=clip_end_sec,
                duration_sec=effective_duration,
                chunk_size_sec=self.chunk_size_sec,
            )
            if progress_cb:
                progress_cb(
                    f"Detecting active rallies with {self.segmentation_model} "
                    f"({len(chunks)} window{'s' if len(chunks) > 1 else ''}, {self.segmentation_fps} fps)..."
                )

            chunk_outputs: list[tuple[float, Optional[float], list[RawRallyWindow]]] = []
            total_in = 0
            total_out = 0

            with ThreadPoolExecutor(max_workers=min(self.max_workers, len(chunks))) as pool:
                future_map = {
                    pool.submit(self._segment_chunk, uri, mime_type, c_start, c_end): (
                        idx,
                        c_start,
                        c_end,
                    )
                    for idx, (c_start, c_end) in enumerate(chunks)
                }
                completed = 0
                indexed_results: dict[int, tuple[float, Optional[float], list[RawRallyWindow]]] = {}
                for future in as_completed(future_map):
                    idx, c_start, c_end = future_map[future]
                    raw_windows, u = future.result()
                    indexed_results[idx] = (c_start or 0.0, c_end, raw_windows)
                    total_in += u.input_tokens
                    total_out += u.output_tokens
                    completed += 1
                    if progress_cb and len(chunks) > 1:
                        progress_cb(f"Segmented window {completed}/{len(chunks)}...")

                for idx in sorted(indexed_results.keys()):
                    chunk_outputs.append(indexed_results[idx])

            merged = normalize_and_merge_windows(chunk_outputs)
            with_games = assign_game_numbers(merged)
            agg_usage = UsageRecord(
                stage="segmentation",
                model=self.segmentation_model,
                input_tokens=total_in,
                output_tokens=total_out,
                total_tokens=total_in + total_out,
                estimated_cost_usd=estimate_usage_cost(
                    self.segmentation_model, total_in, total_out
                ),
            )
            return with_games, agg_usage
        finally:
            if cleanup_uploaded_file and uploaded_name:
                try:
                    self.client.files.delete(name=uploaded_name)
                except Exception as exc:  # pragma: no cover
                    logger.warning("Failed to delete Gemini file %s: %s", uploaded_name, exc)

    def generate_tactical_report(
        self,
        match: MatchMeta,
        rallies: list[RallyItem],
        game_no: Optional[int] = None,
    ) -> tuple[MatchStats, TacticalReport, UsageRecord]:
        """Run Stage 3 text-only tactical synthesis over 100%-verified tagged rallies."""
        scoped = (
            [r for r in rallies if r.game_no == game_no] if game_no is not None else list(rallies)
        )
        stats = compute_match_stats(scoped)
        if stats.tagged_rallies == 0:
            raise PipelineError("Tag at least one rally (Win/Loss) before generating a tactical report.")

        prompt = build_tactical_report_prompt(
            match=match,
            rallies=scoped,
            stats=stats,
            game_no=game_no,
        )
        interaction = self.client.interactions.create(
            model=self.report_model,
            input=prompt,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": TacticalReport.model_json_schema(),
            },
        )
        if not interaction.output_text:
            raise PipelineError("Tactical report generation returned empty output_text.")

        report = TacticalReport.model_validate_json(interaction.output_text)
        valid_seq = {r.sequence_no for r in scoped if not r.is_deleted and r.winner != "untagged"}
        for issue in report.top_issues:
            issue.evidence_rallies = [n for n in issue.evidence_rallies if n in valid_seq]

        usage = extract_usage(interaction, stage="report", model=self.report_model)
        return stats, report, usage
