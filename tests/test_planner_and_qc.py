from __future__ import annotations

import json
from pathlib import Path

from kathareel.bible import build_story_bible, compile_all_prompts
from kathareel.models import ScriptInput, Shot
from kathareel.planner import LocalHeuristicPlanner
from kathareel.qc import run_qc

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "lion_and_hare.hi.json"


def load_sample():
    script_input = ScriptInput.from_dict(json.loads(SAMPLE.read_text(encoding="utf-8")))
    plan = LocalHeuristicPlanner().plan(script_input).plan
    bible = build_story_bible(script_input, plan)
    compile_all_prompts(plan, bible)
    return script_input, plan, bible


def test_local_planner_builds_scenes_and_anchors():
    script_input, plan, _ = load_sample()
    assert len(plan.scenes) == 5
    assert len(plan.shots) == 11
    assert plan.shots[0].id == "s01"
    assert plan.shots[0].character_ids == ["simha"]
    assert plan.shots[1].character_ids == ["simha", "vanvasi"]
    # Scene title "कुएँ की परछाई" puts the whole scene at the well.
    assert [s.location_id for s in plan.shots[6:10]] == ["well", "well", "well", "well"]
    # Final shot shows the hare with the forest animals.
    assert plan.shots[10].character_ids == ["kharagosh", "vanvasi"]
    # The compiled prompt names every character and the setting.
    prompt = plan.shots[0].visual_prompt
    assert "शेर" in prompt and "जंगल" in prompt
    assert "CHARACTERS" in prompt and "AVOID" in prompt
    assert all(s.visual_prompt for s in plan.shots)
    assert script_input.style.narrator_voice == "hi-IN-MadhurNeural"


def test_planner_handles_plain_prose_without_headers():
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    data["script"] = (
        "एक गाँव में एक छोटा लड़का रहता था। वह रोज़ नदी किनारे जाता था। "
        "एक दिन उसने एक सोने की मछली देखी। मछली ने उससे मदद माँगी। "
        "लड़के ने उसे पानी में छोड़ दिया। गाँव वालों ने उसकी दया की तारीफ की।"
    )
    data["cast"] = []
    inp = ScriptInput.from_dict(data)
    plan = LocalHeuristicPlanner().plan(inp).plan
    assert len(plan.shots) >= 2
    assert all(s.narration for s in plan.shots)
    assert all(s.location_id for s in plan.shots)
    # No cast hints: no fake character names should be injected.
    assert plan.characters == []
    assert all(s.character_ids == [] for s in plan.shots)


def _probe(width=1080, height=1920, duration=10.0, ok=True):
    return {
        "ok": ok, "has_video": ok, "duration_s": duration, "width": width, "height": height,
        "fps": 30.0, "has_audio": False,
    }


def test_qc_passes_good_shot_with_supplied_art(tmp_path):
    script_input, plan, bible = load_sample()
    shot = plan.shots[0]
    clip = tmp_path / "s01.mp4"
    kf = tmp_path / "s01.png"
    clip.write_bytes(b"fake-video")
    kf.write_bytes(b"fake-image")
    result = run_qc(shot, clip, kf, script_input, plan, bible, max_attempts=2, attempt=1, probe_fn=lambda _: _probe())
    assert result.passed is True
    assert result.action == "accept"
    assert result.score == 1.0
    assert {c.name for c in result.checks} >= {"asset_exists", "video_stream", "aspect_ratio_9_16", "resolution", "duration_coverage", "prompt_anchors", "source_grounding"}


def test_qc_rejects_wrong_aspect_and_short_clip(tmp_path):
    script_input, plan, bible = load_sample()
    shot = plan.shots[0]
    clip = tmp_path / "s01.mp4"
    kf = tmp_path / "s01.png"
    clip.write_bytes(b"fake-video")
    kf.write_bytes(b"fake-image")
    result = run_qc(shot, clip, kf, script_input, plan, bible, max_attempts=2, attempt=1, probe_fn=lambda _: _probe(width=1280, height=720, duration=1.5))
    assert result.passed is False
    assert result.action == "regenerate"
    failed = {c.name for c in result.checks if not c.passed and c.severity == "error"}
    assert {"aspect_ratio_9_16", "duration_coverage"} <= failed

    # On the last allowed attempt the same failure asks for human review.
    last = run_qc(shot, clip, kf, script_input, plan, bible, max_attempts=1, attempt=1, probe_fn=lambda _: _probe(width=1280, height=720, duration=1.5))
    assert last.action == "needs_review"


def test_qc_flags_missing_asset_and_invented_numbers(tmp_path):
    script_input, plan, bible = load_sample()
    shot: Shot = plan.shots[0]
    shot.narration = shot.narration.replace("एक क्रूर शेर", "100 क्रूर शेर")
    result = run_qc(shot, tmp_path / "missing.mp4", tmp_path / "missing.png", script_input, plan, bible, max_attempts=2, attempt=1, probe_fn=lambda _: _probe(ok=False))
    assert result.passed is False
    failed = {c.name for c in result.checks if not c.passed and c.severity == "error"}
    assert "asset_exists" in failed
    assert "video_stream" in failed
    assert "no_new_numbers" in failed
    assert result.score < 1.0


def test_qc_flags_dropped_character_from_prompt(tmp_path):
    script_input, plan, bible = load_sample()
    shot = plan.shots[2]
    shot.visual_prompt = "STYLE: forest. SETTING: जंगल. no characters named"
    clip = tmp_path / "s03.mp4"
    kf = tmp_path / "s03.png"
    clip.write_bytes(b"fake-video")
    kf.write_bytes(b"fake-image")
    result = run_qc(shot, clip, kf, script_input, plan, bible, max_attempts=2, attempt=1, probe_fn=lambda _: _probe())
    anchor = next(c for c in result.checks if c.name == "prompt_anchors")
    assert anchor.passed is False
    assert "शेर" in anchor.detail
