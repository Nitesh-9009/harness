"""Story bible builder and prompt compiler.

The story bible is the single source of truth for visual identity, voice and
continuity.  Every shot prompt is compiled from it, so a character description
or style change only has to be made in one place.
"""
from __future__ import annotations

from .config import ASPECT_RATIO, FPS, HEIGHT, WIDTH
from .models import Plan, ScriptInput, StoryBible, StyleBible

DEFAULT_EDGE_VOICES = {
    "hi": "hi-IN-MadhurNeural",
    "ta": "ta-IN-ValluvarNeural",
    "te": "te-IN-MohanNeural",
    "bn": "bn-IN-BanibrataNeural",
    "mr": "mr-IN-ManoharNeural",
    "gu": "gu-IN-DharmeshNeural",
    "kn": "kn-IN-GaganNeural",
    "ml": "ml-IN-MidhunNeural",
    "pa": "pa-IN-OjasNeural",
    "or": "or-IN-SukantNeural",
}


def build_story_bible(script_input: ScriptInput, plan: Plan) -> StoryBible:
    hints = script_input.style
    language = script_input.language
    source_label = hints.source_label or " • ".join(x for x in [script_input.source_title, script_input.language_name] if x)
    voice = hints.narrator_voice or DEFAULT_EDGE_VOICES.get(language, "hi-IN-MadhurNeural")
    style = StyleBible(
        art_style=hints.art_style,
        palette=hints.palette,
        negative_prompt=hints.negative_prompt,
        visual_notes=hints.visual_notes,
        aspect_ratio=ASPECT_RATIO,
        resolution=f"{WIDTH}x{HEIGHT}",
        fps=FPS,
        narrator_voice=voice,
        voice_rate=hints.voice_rate or "+0%",
        music_mood=hints.music_mood,
        intro_kicker=hints.intro_kicker,
        source_label=source_label,
        end_kicker=hints.end_kicker,
        end_line_1=hints.end_line_1 or script_input.title,
        end_line_2=hints.end_line_2,
        end_note=hints.end_note or (" • ".join(x for x in [script_input.source_title, script_input.license] if x)),
    )
    scene_rows = [
        {"id": s.id, "index": s.index, "title": s.title, "summary": s.summary, "mood": s.mood, "shot_count": len(s.shot_ids)}
        for s in plan.scenes
    ]
    rules = [
        f"Format: vertical {ASPECT_RATIO}, {WIDTH}x{HEIGHT}, {FPS} fps, 60-90 seconds.",
        f"Language: all narration and subtitles are in {script_input.language_name}; no translation in the voice track.",
        "Visuals: reuse the exact character and location descriptions from this bible in every prompt.",
        "Continuity: keep wardrobe, age, body shape, colours, scars, props and hair identical across shots.",
        "Fidelity: show only events in the shot narration; do not add new characters, places, numbers or claims.",
        f"Source: {script_input.source_title or 'original script'} ({script_input.license or 'licence not stated'}).",
        "Text: no baked-in text, captions, logos or watermarks inside generated pictures; subtitles and cards are added in assembly.",
        "Do not use a character sheet, collage or split panel as a finished shot.",
    ]
    if hints.music_mood:
        rules.append(f"Music direction (not generated in the offline demo): {hints.music_mood}.")
    return StoryBible(
        title=script_input.title,
        logline=plan.logline,
        language=language,
        language_name=script_input.language_name,
        source_title=script_input.source_title,
        source_license=script_input.license,
        style=style,
        characters=plan.characters,
        locations=plan.locations,
        scenes=scene_rows,
        rules=rules,
    )


def compile_shot_prompt(shot, plan: Plan, bible: StoryBible) -> str:
    """Build one English image/video prompt from the story bible."""
    by_char = {c.id: c for c in plan.characters}
    by_loc = {l.id: l for l in plan.locations}
    scene = next((s for s in plan.scenes if s.id == shot.scene_id), None)
    style = bible.style

    parts: list[str] = []
    if style:
        parts.append(f"STYLE: {style.art_style} Palette: {style.palette}.")
        if style.visual_notes:
            parts.append(f"VISUAL NOTES: {style.visual_notes}")
    character_bits = [
        f"{by_char[cid].name} = {by_char[cid].visual_description}"
        for cid in shot.character_ids if cid in by_char and by_char[cid].visual_description
    ]
    if character_bits:
        parts.append("CHARACTERS (keep these exact designs): " + " | ".join(character_bits) + ".")
    loc = by_loc.get(shot.location_id)
    if loc:
        parts.append(f"SETTING: {loc.name} — {loc.visual_description}.")
    parts.append(f"ACTION: {shot.action or shot.narration}")
    parts.append(f"CAMERA: {shot.camera}.")
    if scene and scene.mood:
        parts.append(f"MOOD: {scene.mood}.")
    parts.append(f"FRAMING: full-bleed vertical {ASPECT_RATIO} composition, one cinematic frame, no text, no caption, no border.")
    if style and style.negative_prompt:
        parts.append(f"AVOID: {style.negative_prompt}.")
    return " ".join(parts)


def compile_all_prompts(plan: Plan, bible: StoryBible) -> Plan:
    for shot in plan.shots:
        shot.visual_prompt = compile_shot_prompt(shot, plan, bible)
    return plan
