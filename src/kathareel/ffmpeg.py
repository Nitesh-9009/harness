"""Small FFmpeg/FFprobe wrapper used by providers, QC and assembly."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .errors import KathareelError


class FFmpegError(KathareelError):
    pass


def ffmpeg_exe() -> str:
    exe = os.getenv("FFMPEG_BIN") or shutil.which("ffmpeg")
    if not exe:
        raise FFmpegError("ffmpeg was not found. Install FFmpeg or set FFMPEG_BIN.")
    return exe


def ffprobe_exe() -> str:
    exe = os.getenv("FFPROBE_BIN") or shutil.which("ffprobe")
    if not exe:
        raise FFmpegError("ffprobe was not found. Install FFmpeg or set FFPROBE_BIN.")
    return exe


def run(cmd: list[str], cwd: str | Path | None = None, timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise FFmpegError(f"Command not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError(f"Command timed out after {timeout}s: {cmd[0]}") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "")[-1800:].strip()
        raise FFmpegError(f"Command failed ({proc.returncode}): {' '.join(str(c) for c in cmd[:5])} ...\n{tail}")
    return proc


def run_ffmpeg(args: list[str], cwd: str | Path | None = None, timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    return run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args], cwd=cwd, timeout=timeout)


def probe_video(path: str | Path) -> dict[str, Any]:
    """Return stream facts.  Missing or unreadable files return ok=False, never raise."""
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return {"ok": False, "error": "file missing or empty"}
    cmd = [
        ffprobe_exe(), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": str(exc)}
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or "ffprobe failed").strip()[-500:]}
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {"ok": False, "error": "ffprobe returned invalid JSON"}

    streams = data.get("streams", [])
    fmt = data.get("format", {})
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    def _float(value: Any, default: float = 0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    duration = _float(fmt.get("duration"), 0.0) or _float((video or {}).get("duration"), 0.0)
    fps = 0.0
    if video:
        rate = str(video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1")
        try:
            num, den = rate.split("/")
            fps = float(num) / float(den) if float(den) else 0.0
        except (ValueError, ZeroDivisionError):
            fps = 0.0
    return {
        "ok": bool(video),
        "duration_s": round(duration, 3),
        "width": int((video or {}).get("width") or 0),
        "height": int((video or {}).get("height") or 0),
        "fps": round(fps, 3),
        "has_video": video is not None,
        "has_audio": audio is not None,
        "video_codec": (video or {}).get("codec_name", ""),
        "audio_codec": (audio or {}).get("codec_name", ""),
        "size_bytes": int(_float(fmt.get("size"), 0)),
    }


def probe_duration(path: str | Path) -> float:
    """Read container duration for audio or video files (no video stream needed)."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise FFmpegError(f"Could not read duration from {path}: file missing or empty")
    cmd = [ffprobe_exe(), "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FFmpegError(f"Could not read duration from {path}: {exc}") from exc
    try:
        duration = float((proc.stdout or "").strip().splitlines()[0])
    except (ValueError, IndexError) as exc:
        raise FFmpegError(f"Could not read duration from {path}: {(proc.stderr or 'invalid ffprobe output').strip()[-300:]}") from exc
    if proc.returncode != 0 or duration <= 0:
        raise FFmpegError(f"Could not read duration from {path}: invalid or empty audio/video")
    return duration


def to_wav(src: str | Path, dst: str | Path, sample_rate: int = 48000) -> None:
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg([
        "-i", str(src), "-vn", "-ac", "2", "-ar", str(sample_rate),
        "-c:a", "pcm_s16le", str(dst),
    ])
