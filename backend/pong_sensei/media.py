"""Media ingestion, YouTube section download, audio extraction, and timecoded proxy builder.

Supports up to 1-hour / 1080p / 30-60fps / 5 GB local videos and YouTube URLs with (start, end)
windows while keeping memory low and burning exact absolute pixel timecodes (`T=XXXX.Xs`)
into the Stage-1/2 proxy so VLMs never suffer timestamp drift.
"""

from __future__ import annotations

import logging
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

GEMINI_MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
PROXY_THRESHOLD_BYTES = 50 * 1024 * 1024

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")

_CANDIDATE_FONTS = [
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
]


class MediaError(RuntimeError):
    """Raised when local media inspection, download, or proxy transcoding fails."""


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


def resolve_monospace_font() -> Optional[str]:
    for candidate in _CANDIDATE_FONTS:
        if Path(candidate).is_file():
            return candidate
    return None


def parse_ffmpeg_duration(stderr_text: str) -> Optional[float]:
    match = _DURATION_RE.search(stderr_text)
    if not match:
        return None
    hours, minutes, seconds = int(match.group(1)), int(match.group(2)), float(match.group(3))
    total = hours * 3600.0 + minutes * 60.0 + seconds
    return round(total, 2) if total > 0 else None


def probe_video_duration(video_path: Path) -> Optional[float]:
    """Probe local video duration in seconds using ffmpeg."""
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


def extract_mono_audio_wav(
    source_path: Path,
    output_wav: Path,
    sample_rate: int = 16000,
    start_sec: Optional[float] = None,
    end_sec: Optional[float] = None,
) -> Optional[Path]:
    """Stream-extract 16kHz mono PCM WAV for fast acoustic hit detection (~4s for 1 hour)."""
    ffmpeg_bin = resolve_ffmpeg_binary()
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp_wav = output_wav.with_suffix(".tmp.wav")

    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
    if start_sec is not None and start_sec > 0:
        cmd += ["-ss", f"{start_sec:.3f}"]
    cmd += ["-i", str(source_path)]
    if end_sec is not None:
        dur = max(0.5, end_sec - (start_sec or 0.0))
        cmd += ["-t", f"{dur:.3f}"]
    cmd += [
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-c:a",
        "pcm_s16le",
        str(tmp_wav),
    ]

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not tmp_wav.is_file() or tmp_wav.stat().st_size <= 44:
        tmp_wav.unlink(missing_ok=True)
        logger.warning("Audio extraction returned no audio track for %s: %s", source_path.name, (proc.stderr or "").strip())
        return None

    tmp_wav.replace(output_wav)
    return output_wav


def _format_yt_section_time(sec: float) -> str:
    sec = max(0.0, sec)
    h, rem = divmod(sec, 3600.0)
    m, s = divmod(rem, 60.0)
    return f"{int(h):02d}:{int(m):02d}:{s:05.2f}"


def download_youtube_segment(
    youtube_url: str,
    output_path: Path,
    start_sec: Optional[float] = None,
    end_sec: Optional[float] = None,
    max_height: int = 480,
) -> Path:
    """Download a low-res analysis copy of a YouTube URL (or only [start_sec, end_sec] section).

    Uses yt-dlp + our bundled ffmpeg so both YouTube and local videos share the exact same
    audio + motion + burned-in-timecode hybrid segmentation pipeline.
    """
    ffmpeg_bin = resolve_ffmpeg_binary()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_base = output_path.with_suffix(".yt_tmp.mp4")
    tmp_base.unlink(missing_ok=True)

    fmt = (
        f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]/"
        f"best[height<={max_height}][ext=mp4]/"
        f"best[height<={max_height}]/best"
    )
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--quiet",
        "--no-warnings",
        "--ffmpeg-location",
        ffmpeg_bin,
        "-f",
        fmt,
        "--merge-output-format",
        "mp4",
        "-o",
        str(tmp_base),
    ]
    if start_sec is not None or end_sec is not None:
        s_str = _format_yt_section_time(start_sec or 0.0)
        e_str = _format_yt_section_time(end_sec) if end_sec is not None else "inf"
        cmd += ["--download-sections", f"*{s_str}-{e_str}", "--force-keyframes-at-cuts"]

    cmd.append(youtube_url)

    logger.info("Downloading YouTube analysis clip via yt-dlp: %s", youtube_url)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or not tmp_base.is_file() or tmp_base.stat().st_size == 0:
        tmp_base.unlink(missing_ok=True)
        err = (proc.stderr or proc.stdout or "").strip() or f"yt-dlp exited with code {proc.returncode}"
        raise MediaError(f"Failed to download YouTube clip via yt-dlp: {err}")

    tmp_base.replace(output_path)
    return output_path


def create_timecoded_proxy(
    source_path: Path,
    output_path: Path,
    fps: float = 2.0,
    max_height: int = 360,
    start_sec: Optional[float] = None,
    end_sec: Optional[float] = None,
    timecode_offset_sec: float = 0.0,
    burn_timecode: bool = True,
) -> Path:
    """Build a tiny 360p low-FPS proxy with an absolute pixel timecode badge (`T=XXXX.Xs`).

    Burning the absolute timestamp directly into every frame eliminates VLM clock drift even
    at minute 59 of a 1-hour video. Putting `fps=` BEFORE `scale=` makes 60fps phone transcode
    dramatically faster.
    """
    ffmpeg_bin = resolve_ffmpeg_binary()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(".tmp.mp4")

    filters = [
        f"fps={fps}",
        f"scale=-2:'min(ih,{max_height})'",
    ]
    if burn_timecode:
        font = resolve_monospace_font()
        font_opt = f"fontfile='{font}':" if font else ""
        # pts:flt:<offset> renders exact seconds (e.g., 124.500000); use eif for clean 0.1s badge:
        # T=0124.5s -> floor(t+off) . mod(floor((t+off)*10), 10)
        off = round(max(0.0, timecode_offset_sec), 3)
        drawtext = (
            f"drawtext={font_opt}"
            f"text='T=%{{eif\\:t+{off}\\:d\\:4}}.%{{eif\\:mod(floor((t+{off})*10)\\,10)\\:d\\:1}}s':"
            "x=8:y=8:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.85:boxborderw=5"
        )
        filters.append(drawtext)

    vf_chain = ",".join(filters)

    def _run_encode(use_videotoolbox: bool) -> subprocess.CompletedProcess[str]:
        cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
        if use_videotoolbox:
            cmd += ["-hwaccel", "videotoolbox"]
        if start_sec is not None and start_sec > 0:
            cmd += ["-ss", f"{start_sec:.3f}"]
        cmd += ["-i", str(source_path)]
        if end_sec is not None:
            dur = max(0.5, end_sec - (start_sec or 0.0))
            cmd += ["-t", f"{dur:.3f}"]
        cmd += [
            "-vf",
            vf_chain,
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "31",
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

    logger.info("Creating timecoded Stage-1 proxy: %s -> %s", source_path.name, output_path.name)
    use_vt = platform.system() == "Darwin"
    proc = _run_encode(use_videotoolbox=use_vt)
    if use_vt and (proc.returncode != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0):
        logger.warning("VideoToolbox encode failed (%s); retrying on CPU.", (proc.stderr or "").strip())
        tmp_path.unlink(missing_ok=True)
        proc = _run_encode(use_videotoolbox=False)

    if proc.returncode != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
        tmp_path.unlink(missing_ok=True)
        err = (proc.stderr or "").strip() or f"ffmpeg exited with code {proc.returncode}"
        raise MediaError(f"Failed to compress timecoded proxy: {err}")

    tmp_path.replace(output_path)

    proxy_size = output_path.stat().st_size
    if proxy_size >= GEMINI_MAX_FILE_BYTES:
        raise MediaError(
            f"Compressed proxy is still too large ({proxy_size / (1024**3):.2f} GB >= 2 GB limit)."
        )

    return output_path


def create_analysis_proxy(
    source_path: Path,
    output_path: Path,
    fps: float = 2.0,
    max_height: int = 360,
) -> Path:
    """Backward-compatible wrapper around create_timecoded_proxy."""
    return create_timecoded_proxy(
        source_path=source_path,
        output_path=output_path,
        fps=fps,
        max_height=max_height,
        burn_timecode=True,
    )
