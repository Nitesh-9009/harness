"""Shot video providers.

``LocalStillsVideoProvider`` turns each keyframe into a silent Ken Burns-style
clip with FFmpeg.  It is deterministic, free, and needs no API key.

``VeoVideoProvider`` animates a keyframe with Google's Veo 3.1 through the
optional ``google-genai`` SDK.  It needs Google Cloud / Gemini API credentials
and is intentionally not exercised by the offline demo or unit tests.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import RunConfig, VIDEO_PRICING
from ..errors import ConfigError, ProviderError
from ..ffmpeg import probe_video
from ..models import Shot
from ..render import render_still_clip


@dataclass
class VideoResult:
    path: str
    duration_s: float
    provider: str
    model: str = ""
    cost_usd: float = 0.0
    seconds: float = 0.0
    note: str = ""


class LocalStillsVideoProvider:
    name = "local-stills-ffmpeg"
    model = "ffmpeg-zoompan"

    def generate(self, shot: Shot, keyframe_path: str, prompt: str, out_path: str, clip_seconds: float, attempt: int = 1, seed: int = 0) -> VideoResult:
        started = time.perf_counter()
        motion = "zoom_in" if shot.index % 2 == 1 else "zoom_out"
        # A little extra footage is rendered so assembly can trim to the
        # voice-measured shot length without ever freezing the last frame.
        render_duration = max(3.0, round(clip_seconds + 2.5, 2))
        render_still_clip(keyframe_path, out_path, render_duration, motion=motion)
        info = probe_video(out_path)
        return VideoResult(
            path=str(out_path), duration_s=float(info.get("duration_s") or render_duration),
            provider=self.name, model=self.model, cost_usd=0.0,
            seconds=round(time.perf_counter() - started, 3),
            note=f"local Ken Burns ({motion}); rendered {render_duration:.1f}s, trimmed at assembly",
        )


def veo_pricing_key(model: str) -> str:
    model_l = model.lower()
    if "lite" in model_l:
        return "veo-3.1-fast-video-only"  # closest listed rate; override price if needed
    if "fast" in model_l:
        return "veo-3.1-fast"
    return "veo-3.1"


class VeoVideoProvider:
    """Image-to-video through Veo 3.1 using the optional google-genai SDK.

    Set either ``GOOGLE_API_KEY`` (Gemini API) or enterprise/Vertex variables
    (``GOOGLE_GENAI_USE_ENTERPRISE=true``, ``GOOGLE_CLOUD_PROJECT``,
    ``GOOGLE_CLOUD_LOCATION`` plus Application Default Credentials).  The
    adapter requests an 8 second, 9:16 clip and replaces any generated audio
    with the regional voice track at assembly time.
    """

    name = "veo"

    def __init__(self, model: str | None = None):
        self.model = model or os.getenv("KATHAREEL_VEO_MODEL", "veo-3.1-fast-generate-001")

    def _client(self):
        try:
            from google import genai  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ConfigError("google-genai is not installed. Run: pip install google-genai") from exc
        try:
            if os.getenv("GOOGLE_API_KEY") and not os.getenv("GOOGLE_GENAI_USE_ENTERPRISE", "").lower() in {"1", "true", "yes"}:
                return genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))
            project = os.getenv("GOOGLE_CLOUD_PROJECT", "")
            if not project:
                raise ConfigError("Set GOOGLE_CLOUD_PROJECT or GOOGLE_API_KEY for --video veo.")
            return genai.Client(vertexai=True, project=project, location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"))
        except ConfigError:
            raise
        except Exception as exc:  # noqa: BLE001 - SDK/client init errors vary
            raise ProviderError(f"Could not create Google Gen AI client: {exc}") from exc

    def generate(self, shot: Shot, keyframe_path: str, prompt: str, out_path: str, clip_seconds: float, attempt: int = 1, seed: int = 0) -> VideoResult:
        started = time.perf_counter()
        client = self._client()
        try:
            from google.genai import types  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ConfigError("google-genai is not installed. Run: pip install google-genai") from exc

        config_kwargs: dict = {
            "aspect_ratio": "9:16",
            "duration_seconds": 8,
            "number_of_videos": 1,
        }
        gcs_uri = os.getenv("KATHAREEL_VEO_OUTPUT_GCS_URI", "").strip()
        if gcs_uri:
            config_kwargs["output_gcs_uri"] = gcs_uri
        full_prompt = prompt
        if attempt > 1:
            full_prompt += " Retry: keep character identity and fix the issues from the previous attempt."
        try:
            operation = client.models.generate_videos(
                model=self.model,
                prompt=full_prompt,
                image=types.Image.from_file(location=str(keyframe_path)),
                config=types.GenerateVideosConfig(**config_kwargs),
            )
            deadline = time.time() + 20 * 60
            while not getattr(operation, "done", False):
                if time.time() > deadline:
                    raise ProviderError("Veo operation timed out after 20 minutes.")
                time.sleep(10)
                operation = client.operations.get(operation)
            generated = getattr(getattr(operation, "response", None), "generated_videos", None) or []
            if not generated:
                raise ProviderError("Veo returned no generated videos.")
            video = generated[0].video
            out = Path(out_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            try:
                client.files.download(file=video, destination=str(out))
            except Exception as download_exc:  # noqa: BLE001
                uri = str(getattr(video, "uri", "") or "")
                if uri.startswith("http"):
                    import requests

                    resp = requests.get(uri, timeout=300)
                    resp.raise_for_status()
                    out.write_bytes(resp.content)
                else:
                    raise ProviderError(
                        "Veo finished but the clip could not be downloaded. "
                        "Set KATHAREEL_VEO_OUTPUT_GCS_URI or check SDK download support. "
                        f"Original error: {download_exc}"
                    ) from download_exc
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001 - SDK surfaces many error types
            raise ProviderError(f"Veo generation failed: {exc}") from exc

        info = probe_video(out)
        if not info.get("ok"):
            raise ProviderError(f"Veo output is not a readable video: {info.get('error')}")
        key = veo_pricing_key(self.model)
        price = float(VIDEO_PRICING[key]["usd_per_second"])
        billed_seconds = 8.0
        return VideoResult(
            path=str(out), duration_s=float(info["duration_s"]), provider=self.name, model=self.model,
            cost_usd=round(price * billed_seconds, 6), seconds=round(time.perf_counter() - started, 3),
            note=f"Veo image-to-video, 8s request at ${price:.2f}/s; assembly trims/pads to voice length",
        )


def make_video_provider(config: RunConfig):
    kind = (config.video or "local").lower()
    if kind == "local":
        return LocalStillsVideoProvider()
    if kind == "veo":
        return VeoVideoProvider(model=config.video_model or None)
    raise ConfigError(f"Unknown video provider '{config.video}'. Use 'local' or 'veo'.")
