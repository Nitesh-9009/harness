"""Script-to-shot planning.

Two planners implement the same contract:

* ``LocalHeuristicPlanner`` needs no model or network.  It treats scene headers
  (``[SCENE: title]``) and line breaks as directorial beats, splits long beats
  at sentence boundaries and matches cast/location hints by name or keyword.
* ``GeminiPlanner`` asks a Gemini text model for a strict JSON breakdown, then
  validates and normalises the result with the same rules.

Both return a ``Plan`` plus usage metadata for the cost ledger.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

from .config import PLANNER_PRICING, RunConfig
from .errors import ConfigError, ProviderError
from .models import CastHint, Character, Location, LocationHint, Plan, Scene, ScriptInput, Shot
from .textutil import estimate_voice_seconds, normalize_compact, normalize_text, short, split_sentences

_SCENE_RE = re.compile(r"^\[SCENE:\s*(.+?)\s*\]\s*$", re.IGNORECASE)
_CAMERA_CYCLE = [
    "wide establishing shot, slow push-in",
    "medium tracking shot, eye level",
    "wide two-shot, eye level",
    "medium close-up, warm light",
    "medium shot, confident walk, slight low angle",
    "low-angle close-up, dramatic",
    "close-up two-shot, over-the-shoulder framing",
    "medium close-up, tense",
    "wide shot following the characters",
    "high-angle medium shot over the well",
    "wide celebratory shot, golden light",
]
_MOOD_CYCLE = ["dread", "uneasy bargain", "playful tension", "mystery", "triumph"]


@dataclass
class PlanningResult:
    plan: Plan
    provider: str
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    raw_text: str = ""


def _characters_for(text: str, characters: list[Character]) -> list[str]:
    compact = normalize_compact(text)
    found: list[str] = []
    for character in characters:
        names = [character.name, *character.aliases]
        if character.id and character.id in text:
            matched = True
        else:
            matched = any(n and normalize_compact(n) in compact for n in names)
        if matched and character.id not in found:
            found.append(character.id)
    return found


def _location_for(texts: list[str], locations: list[Location]) -> str:
    for text in texts:
        compact = normalize_compact(text)
        for loc in locations:
            options = [loc.name, *loc.keywords]
            if any(o and normalize_compact(o) in compact for o in options):
                return loc.id
    return ""


def _group_sentences(sentences: list[str], voice_rate: str, max_seconds: float = 9.0) -> list[str]:
    beats: list[str] = []
    current: list[str] = []
    for sentence in sentences:
        candidate = " ".join([*current, sentence]).strip()
        if current and estimate_voice_seconds(candidate, voice_rate) + 0.6 > max_seconds:
            beats.append(" ".join(current).strip())
            current = [sentence]
        else:
            current.append(sentence)
    if current:
        beats.append(" ".join(current).strip())
    return beats


def _parse_blocks(script: str) -> list[tuple[str, list[str]]]:
    blocks: list[tuple[str, list[str]]] = []
    current_title: str | None = None
    current_lines: list[str] = []
    for raw in script.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = _SCENE_RE.match(line)
        if match:
            if current_title is not None or current_lines:
                blocks.append((current_title or "", current_lines))
            current_title, current_lines = match.group(1), []
        else:
            if current_title is None and not current_lines:
                current_title = ""
            current_lines.append(normalize_text(line))
    if current_title is not None or current_lines:
        blocks.append((current_title or "", current_lines))
    return [(t, lines) for t, lines in blocks if lines]


def _scene_label(language: str, index: int) -> str:
    if language in {"hi", "mr", "sa"}:
        return f"दृश्य {index}"
    return f"Scene {index}"


class LocalHeuristicPlanner:
    provider = "local-heuristic"
    model = "rules-v1"

    def plan(self, script_input: ScriptInput, raw_dir: str | Path | None = None) -> PlanningResult:
        voice_rate = script_input.style.voice_rate
        blocks = _parse_blocks(script_input.script)
        if not blocks:
            raise ConfigError("The script is empty.")

        # If the script uses no scene headers and is one prose paragraph, split
        # it into sentence groups first and then group shots into scenes of 3.
        has_scene_headers = any(title for title, _ in blocks)
        if not has_scene_headers:
            sentences: list[str] = []
            for _, lines in blocks:
                sentences.extend(split_sentences(" ".join(lines)))
            beats = _group_sentences(sentences, voice_rate, max_seconds=8.8)
            grouped = [beats[i:i + 3] for i in range(0, len(beats), 3)]
            blocks = [(_scene_label(script_input.language, i + 1), chunk) for i, chunk in enumerate(grouped)]
        else:
            expanded: list[tuple[str, list[str]]] = []
            for title, lines in blocks:
                beats: list[str] = []
                for line in lines:
                    sentences = split_sentences(line)
                    # Each script line is one directorial beat unless it is long
                    # enough to hurt pacing; then split at sentence boundaries.
                    if len(sentences) > 1 and estimate_voice_seconds(line, voice_rate) + 0.6 > 13.5:
                        beats.extend(_group_sentences(sentences, voice_rate, max_seconds=9.2))
                    else:
                        beats.append(line)
                expanded.append((title or _scene_label(script_input.language, len(expanded) + 1), beats))
            blocks = expanded

        characters = [
            Character(
                id=c.id, name=c.name, role=c.role, visual_description=c.visual_description,
                aliases=[a for a in c.aliases if a != c.name],
            )
            for c in script_input.cast
            if c.id and c.name
        ]
        locations = [
            Location(id=l.id, name=l.name, keywords=[k for k in l.keywords if k != l.name], visual_description=l.visual_description)
            for l in script_input.locations
            if l.id
        ]
        if not locations:
            locations = [Location(id="main", name="the story setting", visual_description=script_input.style.visual_notes)]

        scenes: list[Scene] = []
        shots: list[Shot] = []
        last_chars: list[str] = []
        last_location = locations[0].id
        shot_no = 0

        for scene_idx, (scene_title, beats) in enumerate(blocks, start=1):
            scene_id = f"sc{scene_idx:02d}"
            scene_shot_ids: list[str] = []
            scene_location = _location_for([scene_title], locations)
            within_scene_location = ""
            for beat in beats:
                shot_no += 1
                shot_id = f"s{shot_no:02d}"
                matched_chars = _characters_for(beat, characters)
                if not matched_chars:
                    # Carry the previous shot's cast only inside a scene.  At
                    # the start of a new scene with no cast cue, prefer the
                    # first non-ensemble character, else the first character.
                    if scene_shot_ids:
                        matched_chars = list(last_chars)
                    else:
                        lead = next((c.id for c in characters if c.role.lower() not in {"ensemble", "narrator"}), "")
                        matched_chars = [lead] if lead else ([] if not characters else [characters[0].id])
                last_chars = matched_chars

                # A location named in the scene title applies to the whole
                # scene; otherwise match the narration, then carry forward.
                loc_id = scene_location or _location_for([beat], locations)
                if not loc_id:
                    loc_id = within_scene_location or last_location or (locations[0].id if locations else "")
                within_scene_location = loc_id
                last_location = loc_id

                camera = _CAMERA_CYCLE[(shot_no - 1) % len(_CAMERA_CYCLE)]
                shot = Shot(
                    id=shot_id,
                    scene_id=scene_id,
                    index=shot_no,
                    narration=beat,
                    speaker="Narrator",
                    character_ids=matched_chars,
                    location_id=loc_id,
                    action=beat,
                    camera=camera,
                    estimated_duration_s=round(estimate_voice_seconds(beat, voice_rate) + 0.1, 2),
                )
                shots.append(shot)
                scene_shot_ids.append(shot.id)
            scenes.append(Scene(
                id=scene_id,
                index=scene_idx,
                title=scene_title,
                summary=short(shots[-len(scene_shot_ids)].narration, 96) if scene_shot_ids else "",
                mood=_MOOD_CYCLE[(scene_idx - 1) % len(_MOOD_CYCLE)],
                shot_ids=scene_shot_ids,
            ))

        first_line = shots[0].narration if shots else ""
        logline = short(f"{script_input.title}: {first_line}", 180)
        plan = Plan(
            title=script_input.title,
            logline=logline,
            scenes=scenes,
            shots=shots,
            characters=characters,
            locations=locations,
        )
        return PlanningResult(plan=plan, provider=self.provider, model=self.model)


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError:
                pass
    raise ProviderError("Planner model did not return valid JSON.")


class GeminiPlanner:
    provider = "gemini"

    def __init__(self, api_key: str | None = None, model: str = "gemini-3.8-flash", base_url: str = "https://generativelanguage.googleapis.com/v1beta"):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.model = model or os.getenv("KATHAREEL_PLANNER_MODEL", "gemini-3.8-flash")
        self.base_url = base_url.rstrip("/")
        if not self.api_key:
            raise ConfigError("GEMINI_API_KEY is not set; use --planner local or provide a key.")

    def _prompt(self, script_input: ScriptInput) -> str:
        cast = [
            {"id": c.id, "name": c.name, "role": c.role, "aliases": c.aliases, "visual_description": c.visual_description}
            for c in script_input.cast
        ]
        locs = [{"id": l.id, "name": l.name, "keywords": l.keywords, "visual_description": l.visual_description} for l in script_input.locations]
        style = {
            "art_style": script_input.style.art_style,
            "palette": script_input.style.palette,
            "visual_notes": script_input.style.visual_notes,
            "voice_rate": script_input.style.voice_rate,
        }
        return f"""You are a careful story editor for vertical (9:16) Indian regional-language microdramas.

Break the script below into a storyboard for ONE episode of 60-90 seconds. Return JSON only, with no markdown fences.

HARD RULES
1. Narration must stay in {script_input.language_name} and stay close to the script: keep the script's sentences in order and do not add events, characters, numbers, moral claims or details that are not in the script or the optional source excerpt.
2. If the source excerpt is provided, use it only to resolve names and details. Never contradict it. If it is missing, use only the script.
3. Create 8 to 12 shots. Each shot's narration should take about 5 to 9 seconds when spoken. Group shots into 3 to 5 scenes.
4. Use only these character ids where relevant: {[c['id'] for c in cast]}. Use only these location ids: {[l['id'] for l in locs]}. If the cast list is empty, return a short cast with ids and visual descriptions that fit the script.
5. "action" is a short English visual direction for the illustrator. "camera" is a short English camera direction. Do not put dialogue or captions in the image.
6. Target duration: {script_input.target_duration_s} seconds. Tone: {script_input.tone or 'dramatic storytelling'}.

JSON SHAPE
{{"logline": "one sentence",
  "scenes": [{{"title": "scene title in {script_input.language_name}", "summary": "one line", "mood": "one word",
    "shots": [{{"narration": "voiceover line in {script_input.language_name}", "speaker": "Narrator", "characters": ["id"], "location": "id", "action": "English visual action", "camera": "English camera direction"}}]}}]}}

TITLE: {script_input.title}
LANGUAGE: {script_input.language_name} ({script_input.language})
SOURCE TITLE: {script_input.source_title or 'not provided'}
SOURCE EXCERPT (optional): {script_input.source_text or 'not provided'}
CAST HINTS: {json.dumps(cast, ensure_ascii=False)}
LOCATION HINTS: {json.dumps(locs, ensure_ascii=False)}
STYLE HINTS: {json.dumps(style, ensure_ascii=False)}

SCRIPT
{script_input.script}
"""

    def plan(self, script_input: ScriptInput, raw_dir: str | Path | None = None) -> PlanningResult:
        prompt = self._prompt(script_input)
        url = f"{self.base_url}/models/{self.model}:generateContent"
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.35, "responseMimeType": "application/json"},
        }
        try:
            response = requests.post(url, params={"key": self.api_key}, json=body, timeout=240)
        except requests.RequestException as exc:
            raise ProviderError(f"Planner request failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ProviderError(f"Planner API returned HTTP {response.status_code}: {response.text[:500]}")
        payload = response.json()
        try:
            parts = payload["candidates"][0]["content"]["parts"]
            raw_text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Unexpected planner response: {str(payload)[:500]}") from exc

        data = _extract_json(raw_text)
        plan = self._normalise(data, script_input)
        usage = payload.get("usageMetadata", {}) or {}
        input_tokens = int(usage.get("promptTokenCount") or max(1, len(prompt) // 4))
        output_tokens = int(usage.get("candidatesTokenCount") or max(1, len(raw_text) // 4))
        if raw_dir:
            path = Path(raw_dir)
            path.mkdir(parents=True, exist_ok=True)
            (path / "planning_raw.json").write_text(json.dumps({"model": self.model, "response": payload}, ensure_ascii=False, indent=2), encoding="utf-8")
        return PlanningResult(
            plan=plan, provider=self.provider, model=self.model,
            input_tokens=input_tokens, output_tokens=output_tokens, raw_text=raw_text,
        )

    def _normalise(self, data: dict[str, Any], script_input: ScriptInput) -> Plan:
        voice_rate = script_input.style.voice_rate
        characters: list[Character] = []
        cast_data = data.get("characters") or []
        if cast_data:
            for i, c in enumerate(cast_data, start=1):
                if not isinstance(c, dict) or not c.get("name"):
                    continue
                characters.append(Character(
                    id=str(c.get("id") or f"c{i}"), name=str(c["name"]), role=str(c.get("role") or ""),
                    visual_description=str(c.get("visual_description") or ""),
                    aliases=[str(a) for a in c.get("aliases", []) if a],
                ))
        else:
            characters = [
                Character(id=c.id, name=c.name, role=c.role, visual_description=c.visual_description, aliases=list(c.aliases))
                for c in script_input.cast
            ]
        locations: list[Location] = [
            Location(id=l.id, name=l.name, keywords=list(l.keywords), visual_description=l.visual_description)
            for l in script_input.locations
        ]
        loc_ids = {l.id for l in locations}
        char_ids = {c.id for c in characters}

        scenes: list[Scene] = []
        shots: list[Shot] = []
        raw_scenes = data.get("scenes") or []
        if not raw_scenes:
            raise ProviderError("Planner returned no scenes.")
        shot_no = 0
        for scene_idx, raw_scene in enumerate(raw_scenes, start=1):
            raw_shots = raw_scene.get("shots") or []
            if not raw_shots:
                continue
            scene_id = f"sc{scene_idx:02d}"
            ids: list[str] = []
            for raw_shot in raw_shots:
                narration = normalize_text(str(raw_shot.get("narration") or ""))
                if not narration:
                    continue
                shot_no += 1
                shot_id = f"s{shot_no:02d}"
                # Characters can come back as ids, names or aliases.
                chosen: list[str] = []
                raw_chars = raw_shot.get("characters") or []
                if not isinstance(raw_chars, list):
                    raw_chars = [raw_chars]
                for rc in raw_chars:
                    key = str(rc)
                    match = next((c.id for c in characters if key == c.id or key == c.name or key in c.aliases), None)
                    if match and match not in chosen:
                        chosen.append(match)
                if not chosen:
                    chosen = _characters_for(narration, characters)
                raw_loc = str(raw_shot.get("location") or "")
                location = raw_loc if raw_loc in loc_ids else _location_for([raw_loc, narration], locations)
                if not location:
                    location = locations[0].id if locations else ""
                if not locations:
                    locations = [Location(id=raw_loc or "main", name=raw_loc or "the story setting")]
                    loc_ids.add(locations[0].id)
                    location = locations[0].id
                shots.append(Shot(
                    id=shot_id, scene_id=scene_id, index=shot_no,
                    narration=narration, speaker=str(raw_shot.get("speaker") or "Narrator"),
                    character_ids=chosen, location_id=location,
                    action=str(raw_shot.get("action") or narration),
                    camera=str(raw_shot.get("camera") or _CAMERA_CYCLE[(shot_no - 1) % len(_CAMERA_CYCLE)]),
                    estimated_duration_s=round(estimate_voice_seconds(narration, voice_rate) + 0.1, 2),
                ))
                ids.append(shot_id)
            if ids:
                scenes.append(Scene(
                    id=scene_id, index=len(scenes) + 1, title=str(raw_scene.get("title") or _scene_label(script_input.language, len(scenes) + 1)),
                    summary=str(raw_scene.get("summary") or ""), mood=str(raw_scene.get("mood") or ""), shot_ids=ids,
                ))
        if len(shots) < 2:
            raise ProviderError("Planner returned fewer than two usable shots.")
        return Plan(
            title=script_input.title, logline=str(data.get("logline") or script_input.title),
            scenes=scenes, shots=shots, characters=characters, locations=locations,
        )


def make_planner(config: RunConfig) -> LocalHeuristicPlanner | GeminiPlanner:
    kind = (config.planner or "local").lower()
    if kind == "local":
        return LocalHeuristicPlanner()
    if kind == "gemini":
        model = config.planner_model or os.getenv("KATHAREEL_PLANNER_MODEL", "gemini-3.8-flash")
        return GeminiPlanner(api_key=os.getenv("GEMINI_API_KEY"), model=model)
    raise ConfigError(f"Unknown planner '{config.planner}'. Use 'local' or 'gemini'.")


def planner_cost_usd(provider: str, model: str, input_tokens: int, output_tokens: int) -> tuple[float, str, str]:
    """Return (cost_usd, unit_cost_label, pricing_source)."""
    if provider == "local-heuristic":
        info = PLANNER_PRICING["local"]
        return 0.0, "$0.00 per episode", str(info["source"])
    info = PLANNER_PRICING.get(model) or PLANNER_PRICING["gemini-3.8-flash"]
    cost = (input_tokens / 1_000_000) * float(info["usd_per_m_input"]) + (output_tokens / 1_000_000) * float(info["usd_per_m_output"])
    return cost, f"${info['usd_per_m_input']}/M input + ${info['usd_per_m_output']}/M output", str(info["source"])
