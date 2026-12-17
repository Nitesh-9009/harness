"""Cost model: production estimates and measured run costs."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .config import (
    IMAGE_PRICING,
    PLANNER_PRICING,
    PRICING_DATE,
    TTS_PRICING,
    VIDEO_PRICING,
    review_rate_usd,
    usd_inr_rate,
)


@dataclass
class ScenarioEstimate:
    name: str
    description: str = ""
    shots: int = 11
    shot_seconds: float = 8.0
    duration_s: float = 85.0
    retry_rate: float = 0.20
    chars: int = 650
    lines: dict[str, float] = field(default_factory=dict)
    api_usd: float = 0.0
    review_usd: float = 0.0
    total_usd: float = 0.0
    per_minute_usd: float = 0.0
    api_per_minute_usd: float = 0.0
    assumptions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def estimate_scenario(
    name: str = "Custom",
    description: str = "",
    *,
    shots: int = 11,
    shot_seconds: float = 8.0,
    duration_s: float = 85.0,
    retry_rate: float = 0.20,
    chars: int = 650,
    video_key: str = "veo-3.1-fast",
    planner_key: str = "gemini-3.8-flash",
    image_key: str = "nano-banana-3",
    tts_key: str = "sarvam-v4-flash",
    reference_sheets: int = 1,
    include_review: bool = True,
    review_minutes: float = 12.0,
    review_rate: float | None = None,
    input_tokens: int = 4000,
    output_tokens: int = 2500,
    fx_inr_per_usd: float | None = None,
) -> ScenarioEstimate:
    """Estimate one finished episode and its normalised cost per minute.

    All generative steps carry a ``(1 + retry_rate)`` buffer.  ``duration_s``
    is the finished episode length; ``retry_rate`` is applied to keyframes and
    video clips, the two steps that realistically need regeneration.
    """
    fx = fx_inr_per_usd or usd_inr_rate()
    rate_for_review = review_rate if review_rate is not None else review_rate_usd()
    lines: dict[str, float] = {}

    planner = PLANNER_PRICING.get(planner_key, PLANNER_PRICING["local"])
    lines["planning"] = (
        (input_tokens / 1_000_000) * float(planner["usd_per_m_input"])
        + (output_tokens / 1_000_000) * float(planner["usd_per_m_output"])
    )

    image = IMAGE_PRICING.get(image_key, IMAGE_PRICING["none"])
    lines["keyframes"] = (shots + reference_sheets) * (1 + retry_rate) * float(image["usd_per_image"])

    video = VIDEO_PRICING.get(video_key, VIDEO_PRICING["veo-3.1-fast"])
    lines["video"] = shots * shot_seconds * (1 + retry_rate) * float(video["usd_per_second"])

    tts = TTS_PRICING.get(tts_key, TTS_PRICING["sarvam-v4-flash"])
    lines["voice"] = (chars / 1000.0) * float(tts["inr_per_1k_chars"]) / fx

    lines["assembly_compute"] = 0.0
    api_total = sum(lines.values())
    review_usd = (review_minutes / 60.0) * rate_for_review if include_review else 0.0
    total = api_total + review_usd
    per_minute = total / (duration_s / 60.0) if duration_s > 0 else 0.0
    assumptions = [
        f"List prices checked {PRICING_DATE}; FX assumption INR {fx:.0f} = USD 1.",
        f"{shots} shots x {shot_seconds:.1f}s, {duration_s:.0f}s finished episode, {chars} spoken characters.",
        f"Regeneration buffer {retry_rate * 100:.0f}% on keyframes and video.",
        f"Review {review_minutes:.0f} min at USD {rate_for_review:.0f}/hour." if include_review else "No human review cost included.",
    ]
    return ScenarioEstimate(
        name=name, description=description, shots=shots, shot_seconds=shot_seconds,
        duration_s=duration_s, retry_rate=retry_rate, chars=chars, lines=lines,
        api_usd=api_total, review_usd=review_usd, total_usd=total,
        per_minute_usd=per_minute, api_per_minute_usd=api_total / (duration_s / 60.0) if duration_s > 0 else 0.0,
        assumptions=assumptions,
    )


def default_scenarios(*, shots: int = 11, shot_seconds: float = 8.0, duration_s: float = 85.0, chars: int = 650) -> list[ScenarioEstimate]:
    common = dict(shots=shots, shot_seconds=shot_seconds, duration_s=duration_s, chars=chars)
    return [
        estimate_scenario(
            "Demo / offline", "Supplied art, local FFmpeg motion, local planner, Edge demo voice; no API fees.",
            retry_rate=0.0, image_key="none", planner_key="local", video_key="local", tts_key="edge",
            include_review=False, **common,
        ),
        estimate_scenario(
            "Lean production", "Gemini planner + Nano Banana keyframes + Veo 3.1 Fast (audio generated and discarded) + Sarvam V4 Flash + 12 min review.",
            **common,
        ),
        estimate_scenario(
            "Lean, no review cost", "Same as Lean production but without a human-review line item.",
            include_review=False, **common,
        ),
        estimate_scenario(
            "Lean at video-only rate", "Same as Lean production if your Veo project can disable generated audio ($0.08/s).",
            video_key="veo-3.1-fast-video-only", **common,
        ),
        estimate_scenario(
            "Premium", "Gemini planner + Nano Banana keyframes + Veo 3.1 standard at the audio-included $0.40/s list rate + 12 min review.",
            video_key="veo-3.1", **common,
        ),
    ]


def money(value: float, digits: int = 2) -> str:
    return f"${value:,.{digits}f}"


def render_estimate_table(scenarios: list[ScenarioEstimate]) -> str:
    lines = [
        "| Scenario | API / episode | Review / episode | Total / episode | API per finished min | All-in per finished min |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in scenarios:
        lines.append(
            f"| {s.name} | {money(s.api_usd)} | {money(s.review_usd)} | {money(s.total_usd)} | {money(s.api_per_minute_usd)} | {money(s.per_minute_usd)} |"
        )
    return "\n".join(lines)


def render_estimate_breakdown(scenarios: list[ScenarioEstimate]) -> str:
    lines = [
        "| Scenario | Planning | Keyframes | Video | Voice | Review |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in scenarios:
        lines.append(
            f"| {s.name} | {money(s.lines.get('planning', 0), 3)} | {money(s.lines.get('keyframes', 0), 3)} | {money(s.lines.get('video', 0), 2)} | {money(s.lines.get('voice', 0), 3)} | {money(s.review_usd)} |"
        )
    return "\n".join(lines)
