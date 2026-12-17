"""Still-image animation used by the local shot provider and card builder."""
from __future__ import annotations

from pathlib import Path

from .config import FPS, HEIGHT, WIDTH
from .ffmpeg import run_ffmpeg


def render_still_clip(
    image_path: str | Path,
    out_path: str | Path,
    duration_s: float,
    motion: str = "zoom_in",
    width: int = WIDTH,
    height: int = HEIGHT,
    fps: int = FPS,
    crf: int = 18,
) -> None:
    """Render a slow Ken Burns move over one still as a silent H.264 clip.

    The still is first scaled to 1.1x the output size.  ``zoompan`` then moves
    a virtual camera over it and writes exactly ``width`` x ``height`` frames.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    duration_s = max(0.5, float(duration_s))
    scaled_w, scaled_h = int(round(width * 1.1 / 2) * 2), int(round(height * 1.1 / 2) * 2)
    frames = max(1, int(round(duration_s * fps)))
    if motion == "zoom_out":
        zoom = f"max(1.12-{0.12 / max(1, frames - 1):.6f}*on,1.0)"
    elif motion == "slow":
        zoom = f"min(1.0+{0.06 / max(1, frames - 1):.6f}*on,1.06)"
    else:
        zoom = f"min(1.0+{0.12 / max(1, frames - 1):.6f}*on,1.12)"
    vf = (
        f"scale={scaled_w}:{scaled_h}:force_original_aspect_ratio=increase,"
        f"crop={scaled_w}:{scaled_h},"
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={width}x{height}:fps={fps},format=yuv420p"
    )
    run_ffmpeg([
        "-loop", "1", "-framerate", str(fps), "-i", str(image_path),
        "-t", f"{duration_s:.2f}",
        "-vf", vf,
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
        "-movflags", "+faststart", "-r", str(fps),
        str(out_path),
    ])
