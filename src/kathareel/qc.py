"""Automatic per-shot QC.

Checks are intentionally concrete and cheap: file/stream integrity, vertical
9:16 geometry, usable resolution and duration, prompt anchors for every
character, and grounding of narration against the source script and excerpt.
A failed shot is regenerated with feedback, up to ``max_attempts``.  If it
still fails, the shot is marked ``needs_review``; nothing is silently passed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from .ffmpeg import probe_video
from .models import Check, Plan, QCResult, ScriptInput, Shot, StoryBible
from .textutil import four_gram_containment, numbers_in

ProbeFn = Callable[[str | Path], dict]


def run_qc(
    shot: Shot,
    clip_path: str | Path,
    keyframe_path: str | Path,
    script_input: ScriptInput,
    plan: Plan,
    bible: StoryBible,
    *,
    max_attempts: int = 2,
    attempt: int = 1,
    probe_fn: ProbeFn = probe_video,
) -> QCResult:
    checks: list[Check] = []
    clip = Path(clip_path)
    keyframe = Path(keyframe_path)

    exists = clip.is_file() and clip.stat().st_size > 0
    checks.append(Check("asset_exists", exists, f"{clip.name}" if exists else f"missing or empty: {clip}"))

    if exists:
        info = probe_fn(clip)
    else:
        info = {"ok": False, "error": "asset missing"}
    video_ok = bool(info.get("ok") and info.get("has_video") and float(info.get("duration_s") or 0) > 0)
    checks.append(Check(
        "video_stream", video_ok,
        f"{info.get('width', 0)}x{info.get('height', 0)}, {info.get('duration_s', 0)}s, fps {info.get('fps', 0)}" if video_ok else str(info.get("error") or "not a readable video"),
    ))

    width, height = int(info.get("width") or 0), int(info.get("height") or 0)
    if video_ok and width > 0 and height > 0:
        ratio_ok = abs(width / height - 9 / 16) <= 0.02
        checks.append(Check("aspect_ratio_9_16", ratio_ok, f"{width}x{height} (ratio {width / height:.3f})"))
        res_ok = min(width, height) >= 720 and max(width, height) >= 1280
        checks.append(Check("resolution", res_ok, f"{width}x{height}; needs at least 720x1280 in portrait"))
    else:
        checks.append(Check("aspect_ratio_9_16", False, "no readable video"))
        checks.append(Check("resolution", False, "no readable video"))

    required_s = min(max(3.0, shot.estimated_duration_s), 8.5)
    actual_s = float(info.get("duration_s") or 0)
    # A clip may be a little shorter than the estimate: Veo's ceiling is 8s
    # and assembly pads the tail.  It must still cover most of the shot.
    duration_ok = video_ok and actual_s >= max(2.5, required_s - 0.6)
    checks.append(Check("duration_coverage", duration_ok, f"clip {actual_s:.2f}s; needs at least {max(2.5, required_s - 0.6):.2f}s (estimate {shot.estimated_duration_s:.2f}s)"))

    # Prompt anchors: every character in the shot and its location must be
    # named in the compiled prompt, so a prompt cannot silently drop someone.
    by_char = {c.id: c for c in plan.characters}
    by_loc = {l.id: l for l in plan.locations}
    missing_anchors: list[str] = []
    for cid in shot.character_ids:
        character = by_char.get(cid)
        if character and character.name not in shot.visual_prompt:
            missing_anchors.append(character.name)
    loc = by_loc.get(shot.location_id)
    if loc and loc.name and loc.name not in shot.visual_prompt:
        missing_anchors.append(loc.name)
    checks.append(Check(
        "prompt_anchors", not missing_anchors,
        "all characters and setting named in prompt" if not missing_anchors else f"missing from prompt: {', '.join(missing_anchors)}",
    ))

    # Source grounding: numbers must exist in script or source excerpt, and
    # narration must stay close to the written script.
    source_all = f"{script_input.script}\n{script_input.source_text}"
    invented_numbers = sorted(numbers_in(shot.narration) - numbers_in(source_all))
    checks.append(Check(
        "no_new_numbers", not invented_numbers,
        "no unsupported numbers" if not invented_numbers else f"numbers not in source: {', '.join(invented_numbers)}",
    ))
    containment = four_gram_containment(shot.narration, script_input.script)
    grounded = containment >= 0.45
    checks.append(Check(
        "source_grounding", grounded,
        f"narration shares {containment * 100:.0f}% of 4-char sequences with the script (threshold 45%)",
    ))
    if grounded and containment < 0.70:
        checks.append(Check(
            "near_verbatim_hint", False,
            f"narration paraphrase level {containment * 100:.0f}%; human should compare wording with the script",
            severity="warning",
        ))

    kf_ok = keyframe.is_file() and keyframe.stat().st_size > 0
    checks.append(Check("keyframe_present", kf_ok, keyframe.name if kf_ok else "keyframe file missing for review", severity="warning"))

    error_failures = [c for c in checks if not c.passed and c.severity == "error"]
    warning_failures = [c for c in checks if not c.passed and c.severity == "warning"]
    passed = not error_failures
    score = sum(1 for c in checks if c.passed or c.severity == "warning") / max(1, len(checks))
    issues = [f"{c.name}: {c.detail}" for c in [*error_failures, *warning_failures]]
    if passed:
        action = "accept"
    elif attempt < max_attempts:
        action = "regenerate"
    else:
        action = "needs_review"
    return QCResult(
        shot_id=shot.id, attempt=attempt, passed=passed, score=round(score, 3),
        checks=checks, issues=issues, action=action,
    )
