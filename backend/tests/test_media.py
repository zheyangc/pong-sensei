"""Unit tests for media duration parsing and ffmpeg resolution."""

from pong_sensei.media import parse_ffmpeg_duration, resolve_ffmpeg_binary


def test_parse_ffmpeg_duration() -> None:
    sample_stderr = """
    Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'IMG_1634.MOV':
      Duration: 00:14:32.45, start: 0.000000, bitrate: 23456 kb/s
      Stream #0:0[0x1](und): Video: hevc (Main 10), yuv420p10le(tv, bt2020nc/bt2020/arib-std-b67)
    """
    assert parse_ffmpeg_duration(sample_stderr) == 872.45
    assert parse_ffmpeg_duration("no duration here") is None


def test_resolve_ffmpeg_binary_finds_executable() -> None:
    ffmpeg_path = resolve_ffmpeg_binary()
    assert ffmpeg_path and "ffmpeg" in ffmpeg_path.lower()
