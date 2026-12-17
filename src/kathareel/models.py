"""Typed data models for the KathaReel harness.

All models are dataclasses so they can be serialised to JSON with ``asdict``
and restored with ``from_dict``.  State is plain files on disk, which keeps
runs inspectable and resumable without a database.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any


def _known(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


@dataclass
class CastHint:
    id: str
    name: str
    role: str = ""
    visual_description: str = ""
    aliases: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CastHint":
        return cls(**_known(cls, data))


@dataclass
class LocationHint:
    id: str
    name: str
    keywords: list[str] = field(default_factory=list)
    visual_description: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LocationHint":
        return cls(**_known(cls, data))


@dataclass
class StyleHints:
    art_style: str = (
        "Premium Indian storybook illustration, neo-Madhubani linework with "
        "cinematic painterly lighting and textured handmade paper grain."
    )
    palette: str = "emerald green, deep indigo, saffron and antique gold"
    visual_notes: str = "Keep the same character designs, palette and lighting in every shot."
    negative_prompt: str = "text, captions, watermark, logo, extra limbs, duplicate characters, blurry"
    narrator_voice: str = ""
    voice_rate: str = "+0%"
    music_mood: str = ""
    intro_kicker: str = "प्रस्तुत है"
    source_label: str = ""
    end_kicker: str = "कथा का सार"
    end_line_1: str = ""
    end_line_2: str = ""
    end_note: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "StyleHints":
        return cls(**_known(cls, data or {}))


@dataclass
class ScriptInput:
    title: str
    language: str
    script: str
    language_name: str = ""
    source_title: str = ""
    source_text: str = ""
    source_url: str = ""
    license: str = ""
    tone: str = ""
    target_duration_s: float = 85.0
    style: StyleHints = field(default_factory=StyleHints)
    cast: list[CastHint] = field(default_factory=list)
    locations: list[LocationHint] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScriptInput":
        values = _known(cls, data)
        values["style"] = StyleHints.from_dict(data.get("style"))
        values["cast"] = [CastHint.from_dict(c) for c in data.get("cast", [])]
        values["locations"] = [LocationHint.from_dict(x) for x in data.get("locations", [])]
        if "title" not in values or "script" not in values:
            raise ValueError("Input needs at least 'title' and 'script'.")
        values.setdefault("language", "hi")
        if not values.get("language_name"):
            values["language_name"] = {"hi": "हिंदी", "ta": "தமிழ்", "te": "తెలుగు", "bn": "বাংলা", "mr": "मराठी", "gu": "ગુજરાતી", "kn": "ಕನ್ನಡ", "ml": "മലയാളം", "pa": "ਪੰਜਾਬੀ", "or": "ଓଡ଼ିଆ"}.get(values["language"], values["language"])
        return cls(**values)


@dataclass
class Character:
    id: str
    name: str
    role: str = ""
    visual_description: str = ""
    voice_id: str = ""
    aliases: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Character":
        return cls(**_known(cls, data))


@dataclass
class Location:
    id: str
    name: str = ""
    keywords: list[str] = field(default_factory=list)
    visual_description: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Location":
        return cls(**_known(cls, data))


@dataclass
class Shot:
    id: str
    scene_id: str
    index: int
    narration: str
    speaker: str = "Narrator"
    character_ids: list[str] = field(default_factory=list)
    location_id: str = ""
    action: str = ""
    camera: str = ""
    visual_prompt: str = ""
    estimated_duration_s: float = 8.0
    status: str = "pending"  # pending | approved | needs_review
    attempts: int = 0
    provider: str = ""
    clip_path: str = ""
    clip_duration_s: float = 0.0
    keyframe_path: str = ""
    seed: int = 0
    qc_passed: bool = False
    qc_score: float = 0.0
    qc_issues: list[str] = field(default_factory=list)
    generation_time_s: float = 0.0
    cost_usd: float = 0.0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Shot":
        return cls(**_known(cls, data))


@dataclass
class Scene:
    id: str
    index: int
    title: str
    summary: str = ""
    mood: str = ""
    shot_ids: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Scene":
        return cls(**_known(cls, data))


@dataclass
class Plan:
    title: str
    logline: str
    scenes: list[Scene] = field(default_factory=list)
    shots: list[Shot] = field(default_factory=list)
    characters: list[Character] = field(default_factory=list)
    locations: list[Location] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Plan":
        values = _known(cls, data)
        values["scenes"] = [Scene.from_dict(s) for s in data.get("scenes", [])]
        values["shots"] = [Shot.from_dict(s) for s in data.get("shots", [])]
        values["characters"] = [Character.from_dict(c) for c in data.get("characters", [])]
        values["locations"] = [Location.from_dict(x) for x in data.get("locations", [])]
        return cls(**values)


@dataclass
class StyleBible:
    art_style: str
    palette: str
    negative_prompt: str
    visual_notes: str = ""
    aspect_ratio: str = "9:16"
    resolution: str = "1080x1920"
    fps: int = 30
    narrator_voice: str = ""
    voice_rate: str = "+0%"
    music_mood: str = ""
    intro_kicker: str = ""
    source_label: str = ""
    end_kicker: str = ""
    end_line_1: str = ""
    end_line_2: str = ""
    end_note: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StyleBible":
        return cls(**_known(cls, data))


@dataclass
class StoryBible:
    title: str
    logline: str
    language: str
    language_name: str
    source_title: str = ""
    source_license: str = ""
    style: StyleBible | None = None
    characters: list[Character] = field(default_factory=list)
    locations: list[Location] = field(default_factory=list)
    scenes: list[dict[str, Any]] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StoryBible":
        values = _known(cls, data)
        values["style"] = StyleBible.from_dict(data["style"]) if data.get("style") else None
        values["characters"] = [Character.from_dict(c) for c in data.get("characters", [])]
        values["locations"] = [Location.from_dict(x) for x in data.get("locations", [])]
        return cls(**values)


@dataclass
class Timeline:
    title_duration_s: float
    end_duration_s: float
    lead_in_s: float
    tail_s: float
    shot_starts: dict[str, float] = field(default_factory=dict)
    shot_durations: dict[str, float] = field(default_factory=dict)
    total_duration_s: float = 0.0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Timeline":
        return cls(**_known(cls, data))


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""
    severity: str = "error"  # error | warning

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Check":
        return cls(**_known(cls, data))


@dataclass
class QCResult:
    shot_id: str
    attempt: int
    passed: bool
    score: float
    checks: list[Check] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    action: str = "accept"  # accept | regenerate | needs_review

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QCResult":
        values = _known(cls, data)
        values["checks"] = [Check.from_dict(c) for c in data.get("checks", [])]
        return cls(**values)


@dataclass
class VoiceAsset:
    shot_id: str
    path: str
    provider: str
    voice_id: str
    duration_s: float
    characters: int
    cost_usd: float = 0.0
    generation_time_s: float = 0.0
    note: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VoiceAsset":
        return cls(**_known(cls, data))


@dataclass
class CostEntry:
    stage: str
    provider: str
    units: float
    unit: str
    unit_cost_usd: float
    cost_usd: float
    note: str = ""
    billable: bool = True
    pricing_source: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CostEntry":
        return cls(**_known(cls, data))


@dataclass
class TimeEntry:
    stage: str
    seconds: float
    note: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TimeEntry":
        return cls(**_known(cls, data))


@dataclass
class ProjectState:
    run_id: str
    created_at: str
    updated_at: str
    stage: str = "new"
    completed_stages: list[str] = field(default_factory=list)
    input: ScriptInput | None = None
    config: dict[str, Any] = field(default_factory=dict)
    plan: Plan | None = None
    bible: StoryBible | None = None
    timeline: Timeline | None = None
    qc_results: list[QCResult] = field(default_factory=list)
    voice_assets: list[VoiceAsset] = field(default_factory=list)
    costs: list[CostEntry] = field(default_factory=list)
    timings: list[TimeEntry] = field(default_factory=list)
    review_flags: list[str] = field(default_factory=list)
    final_video: str = ""
    final_duration_s: float = 0.0
    script_char_count: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProjectState":
        values = _known(cls, data)
        values["input"] = ScriptInput.from_dict(data["input"]) if data.get("input") else None
        values["plan"] = Plan.from_dict(data["plan"]) if data.get("plan") else None
        values["bible"] = StoryBible.from_dict(data["bible"]) if data.get("bible") else None
        values["timeline"] = Timeline.from_dict(data["timeline"]) if data.get("timeline") else None
        values["qc_results"] = [QCResult.from_dict(x) for x in data.get("qc_results", [])]
        values["voice_assets"] = [VoiceAsset.from_dict(x) for x in data.get("voice_assets", [])]
        values["costs"] = [CostEntry.from_dict(x) for x in data.get("costs", [])]
        values["timings"] = [TimeEntry.from_dict(x) for x in data.get("timings", [])]
        return cls(**values)
