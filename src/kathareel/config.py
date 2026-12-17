"""Runtime constants, defaults and price book (list prices, December 2026)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "KathaReel"
VERSION = "0.1.0"

# Repository root: src/kathareel/config.py -> parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Video defaults.  Everything is composed for vertical short-video feeds.
ASPECT_RATIO = "9:16"
WIDTH = 1080
HEIGHT = 1920
FPS = 30
TITLE_DURATION_S = 2.4
END_DURATION_S = 3.0
LEAD_IN_S = 0.15
TAIL_S = 0.45
MIN_TARGET_S = 60.0
MAX_TARGET_S = 90.0

# Base speaking rate used only for duration estimates before real TTS runs.
BASE_CHARS_PER_SECOND = 7.1

# Price book, USD list prices checked 17 Dec 2026.  Sources are printed in
# cost reports and in docs/research.md.
PRICING_DATE = "2026-12-17"
VIDEO_PRICING: dict[str, dict[str, object]] = {
    "local": {
        "label": "Local FFmpeg still animation (no generative video API)",
        "usd_per_second": 0.0,
        "max_clip_s": 14,
        "source": "Built in; no API fee",
    },
    "veo-3.1-fast": {
        "label": "Veo 3.1 Fast, 720p, audio generated (discarded; regional TTS added later)",
        "usd_per_second": 0.10,
        "max_clip_s": 8,
        "source": "https://cloud.google.com/model-garden/pricing",
    },
    "veo-3.1-fast-video-only": {
        "label": "Veo 3.1 Fast, 720p, video only (if audio can be disabled)",
        "usd_per_second": 0.08,
        "max_clip_s": 8,
        "source": "https://cloud.google.com/model-garden/pricing",
    },
    "veo-3.1": {
        "label": "Veo 3.1, 720p/1080p, audio generated (discarded; regional TTS added later)",
        "usd_per_second": 0.40,
        "max_clip_s": 8,
        "source": "https://cloud.google.com/model-garden/pricing",
    },
    "veo-3.1-video-only": {
        "label": "Veo 3.1, 720p/1080p, video only (if audio can be disabled)",
        "usd_per_second": 0.20,
        "max_clip_s": 8,
        "source": "https://cloud.google.com/model-garden/pricing",
    },
    "gen-4.5": {
        "label": "Runway Gen-4.5",
        "usd_per_second": 0.12,
        "max_clip_s": 10,
        "source": "https://dev.runwayml.com/pricing",
    },
    "gen-4-turbo": {
        "label": "Runway Gen-4 Turbo",
        "usd_per_second": 0.05,
        "max_clip_s": 10,
        "source": "https://dev.runwayml.com/pricing",
    },
}

PLANNER_PRICING: dict[str, dict[str, object]] = {
    "local": {"label": "Local heuristic planner", "usd_per_m_input": 0.0, "usd_per_m_output": 0.0, "source": "Built in; no API cost"},
    # Gemini 3.8 Flash: $0.75/M input, $3.75/M output through 31 Dec 2026.
    "gemini-3.8-flash": {
        "label": "Gemini 3.8 Flash (list price through 31 Dec 2026; doubles 1 Jan 2027)",
        "usd_per_m_input": 0.75,
        "usd_per_m_output": 3.75,
        "source": "https://ai.google.dev/gemini-api/docs/pricing",
    },
}

IMAGE_PRICING: dict[str, dict[str, object]] = {
    "none": {"label": "Supplied / local art", "usd_per_image": 0.0, "source": "Demo art supplied with repo"},
    # Google lists $0.0336 per 1K image for Nano Banana 3 / 2.1.
    "nano-banana-3": {
        "label": "Nano Banana 3 keyframe, 1K (gemini-nano-banana-3)",
        "usd_per_image": 0.0336,
        "source": "https://ai.google.dev/gemini-api/docs/pricing",
    },
}

TTS_PRICING: dict[str, dict[str, object]] = {
    "edge": {
        "label": "Microsoft Edge read-aloud (demo only; unofficial client, no commercial licence)",
        "inr_per_1k_chars": 0.0,
        "speaker_default": "hi-IN-MadhurNeural",
        "source": "Demo-only; replace with a licensed TTS API before production",
    },
    "sarvam-v3": {
        "label": "Sarvam Bulbul V3, pay-as-you-go",
        "inr_per_1k_chars": 3.00,
        "speaker_default": "shubh",
        "source": "https://www.sarvam.ai/api-pricing",
    },
    "sarvam-v4-flash": {
        "label": "Sarvam Bulbul V4 Flash, pay-as-you-go",
        "inr_per_1k_chars": 2.00,
        "speaker_default": "shubh",
        "source": "https://www.sarvam.ai/api-pricing",
    },
}


def usd_inr_rate() -> float:
    return float(os.getenv("KATHAREEL_USD_INR", "90"))


def review_rate_usd() -> float:
    return float(os.getenv("KATHAREEL_REVIEW_RATE_USD", "15"))


@dataclass
class RunConfig:
    out_dir: str
    input_path: str = ""
    planner: str = "local"        # local | gemini
    video: str = "local"          # local | veo
    tts: str = "edge"             # edge | sarvam
    art_provider: str = "local"   # local (art dir / placeholders) | gemini
    art_dir: str = ""
    planner_model: str = ""
    video_model: str = ""
    image_model: str = ""
    tts_model: str = ""
    tts_voice: str = ""
    max_attempts: int = 2
    seed: int = 42
    review_gate: bool = False
    allow_draft: bool = False
    resume: bool = False
    force: bool = False
    keep_temp: bool = False
    extra: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return dict(self.__dict__)
