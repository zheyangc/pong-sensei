"""Lightweight media utilities for probing duration and building tiny Stage-1 analysis proxies."""

from __future__ import annotations

import logging
import platform
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# Gemini Files API hard limit is 2 GB (2,147,483,648 bytes) on the free tier.
GEMINI_MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
# Transcode any local upload larger than 50 MB into a tiny 480p@2fps proxy for Stage 1.
# This avoids 413 errors AND makes Stage-1 upload 50x-100x faster while preserving original 60fps playback.
PROXY_THRESHOLD_BYTES = 50 * 1024 * 1024

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


class MediaError(RuntimeError):
    """Raised when local media inspection or proxy transcoding fails."""


def resolve_ffmpeg_binary() -> str:
    """Locate ffmpeg from system PATH or bundled imageio-ffmpeg."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise MediaError(
            "ffmpeg is not available. Install imageio-ffmpeg (`pip install imageio-ffmpeg`) "
            "or system ffmpeg (`brew install ffmpeg`)."
        ) from exc


def parse_ffmpeg_duration(stderr_text: str) -> Optional[float]:
    """Extract duration in seconds from `ffmpeg -i` stderr output."""
    match = _DURATION_RE.search(stderr_text)
    if not match:
        return None
    hours, minutes, seconds = int(match.group(1)), int(match.group(2)), float(match.group(3))
    total = hours * 3600.0 + minutes * 60.0 + seconds
    return round(total, 2) if total > 0 else None


def probe_video_duration(video_path: Path) -> Optional[float]:
    """Probe local video duration in seconds using ffmpeg (no separate ffprobe needed)."""
    try:
        ffmpeg_bin = resolve_ffmpeg_binary()
    except MediaError:
        return None

    proc = subprocess.run(
        [ffmpeg_bin, "-hide_banner", "-i", str(video_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return parse_ffmpeg_duration(proc.stderr or "")


def create_analysis_proxy(
    source_path: Path,
    output_path: Path,
    fps: float = 1.5,
    max_height: int = 360,
) -> Path:
    """Create a lightweight 360p low-FPS + mono-audio MP4 proxy with exact 1:1 timestamps.

    Keeps the original high-FPS recording untouched for crisp browser playback while shrinking
    multi-GB iPhone MOV/MP4 files down to ~15-30 MB for fast, 413-free Gemini Stage-1 upload.
    """
    ffmpeg_bin = resolve_ffmpeg_binary()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(".tmp.mp4")

    # CRITICAL: put `fps=` BEFORE `scale=` so FFmpeg drops 58.5/60 frames BEFORE scaling!
    vf_chain = f"fps={fps},scale=-2:'min(ih,{max_height})'"

    def _run_encode(use_videotoolbox: bool) -> subprocess.CompletedProcess[str]:
        cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
        if use_videotoolbox:
            cmd += ["-hwaccel", "videotoolbox"]
        cmd += [
            "-i",
            str(source_path),
            "-vf",
            vf_chain,
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "32",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ac",
            "1",
            "-b:a",
            "32k",
            "-movflags",
            "+faststart",
            str(tmp_path),
        ]
        return subprocess.run(cmd, capture_output=True, text=True, check=False)

    logger.info("Creating Stage-1 proxy: %s -> %s", source_path.name, output_path.name)
    use_vt = platform.system() == "Darwin"
    proc = _run_encode(use_videotoolbox=use_vt)
    if use_vt and (proc.returncode != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0):
        logger.warning("VideoToolbox proxy failed (%s); retrying on CPU.", (proc.stderr or "").strip())
        tmp_path.unlink(missing_ok=True)
        proc = _run_encode(use_videotoolbox=False)

    if proc.returncode != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
        tmp_path.unlink(missing_ok=True)
        err = (proc.stderr or "").strip() or f"ffmpeg exited with code {proc.returncode}"
        raise MediaError(f"Failed to compress video proxy for Gemini upload: {err}")

    tmp_path.replace(output_path)

    proxy_size = output_path.stat().st_size
    if proxy_size >= GEMINI_MAX_FILE_BYTES:
        raise MediaError(
            f"Compressed proxy is still too large ({proxy_size / (1024**3):.2f} GB >= 2 GB limit). "
            "Please split the recording into shorter matches."
        )

    return output_path
