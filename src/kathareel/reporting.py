"""Review pack and measured cost/time reports."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import MAX_TARGET_S, MIN_TARGET_S, PRICING_DATE, RunConfig, review_rate_usd, usd_inr_rate
from .cost import default_scenarios, money, render_estimate_breakdown, render_estimate_table
from .models import ProjectState


def _group_seconds(state: ProjectState) -> dict[str, float]:
    grouped: dict[str, float] = defaultdict(float)
    for entry in state.timings:
        grouped[entry.stage] += entry.seconds
    return dict(grouped)


def _group_costs(state: ProjectState) -> dict[str, float]:
    grouped: dict[str, float] = defaultdict(float)
    for entry in state.costs:
        grouped[entry.stage] += entry.cost_usd
    return dict(grouped)


def measured_metrics(state: ProjectState) -> dict[str, Any]:
    duration = float(state.final_duration_s or (state.timeline.total_duration_s if state.timeline else 0.0))
    minutes = duration / 60.0 if duration > 0 else 0.0
    total_cost = sum(e.cost_usd for e in state.costs)
    total_time = sum(e.seconds for e in state.timings)
    cost_by_stage = _group_costs(state)
    time_by_stage = _group_seconds(state)
    voice_seconds = sum(v.duration_s for v in state.voice_assets)
    return {
        "run_id": state.run_id,
        "stage": state.stage,
        "final_video": state.final_video,
        "duration_s": round(duration, 3),
        "duration_min": round(minutes, 4),
        "shots": len(state.plan.shots) if state.plan else 0,
        "scenes": len(state.plan.scenes) if state.plan else 0,
        "retries": max(0, len(state.plan.shots) and sum(s.attempts for s in state.plan.shots) - len(state.plan.shots)) if state.plan else 0,
        "narration_characters": sum(len(s.narration) for s in state.plan.shots) if state.plan else 0,
        "voice_seconds": round(voice_seconds, 3),
        "total_api_cost_usd": round(total_cost, 6),
        "cost_per_finished_minute_usd": round(total_cost / minutes, 4) if minutes else 0.0,
        "total_runtime_s": round(total_time, 3),
        "runtime_per_finished_minute_s": round(total_time / minutes, 3) if minutes else 0.0,
        "cost_by_stage_usd": {k: round(v, 6) for k, v in cost_by_stage.items()},
        "time_by_stage_s": {k: round(v, 3) for k, v in time_by_stage.items()},
        "voice_provider": state.voice_assets[0].provider if state.voice_assets else "",
    }


def production_estimates(state: ProjectState) -> list[dict[str, Any]]:
    shots = len(state.plan.shots) if state.plan else 11
    duration = float(state.final_duration_s or 85.0)
    chars = sum(len(s.narration) for s in state.plan.shots) if state.plan else 650
    scenarios = default_scenarios(shots=shots, shot_seconds=8.0, duration_s=duration, chars=chars)
    return [s.to_dict() for s in scenarios]


def write_cost_reports(state: ProjectState, run_dir: str | Path) -> dict[str, Any]:
    run_dir = Path(run_dir)
    measured = measured_metrics(state)
    scenarios = production_estimates(state)
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "pricing_date": PRICING_DATE,
        "measured": measured,
        "cost_ledger": [e.__dict__ for e in state.costs],
        "time_log": [t.__dict__ for t in state.timings],
        "production_scenarios": scenarios,
        "review_flags": state.review_flags,
    }
    (run_dir / "cost_report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    from .cost import ScenarioEstimate

    scenario_objs = [ScenarioEstimate(**s) for s in scenarios]
    md: list[str] = []
    md.append(f"# Cost and time report — {state.plan.title if state.plan else state.run_id}\n")
    md.append(f"Generated {payload['generated_at']} · list prices checked {PRICING_DATE} · run `{state.run_id}`\n")
    md.append("## 1. Measured run\n")
    md.append("| Metric | Value |\n| --- | ---: |")
    md.append(f"| Final video duration | {measured['duration_s']:.2f} s ({measured['duration_min']:.2f} min) |")
    md.append(f"| Shots / scenes | {measured['shots']} / {measured['scenes']} |")
    md.append(f"| QC regeneration attempts (beyond first try) | {measured['retries']} |")
    md.append(f"| Spoken characters (narration) | {measured['narration_characters']} |")
    md.append(f"| Voice audio duration | {measured['voice_seconds']:.2f} s |")
    md.append(f"| **Total API cost** | **{money(measured['total_api_cost_usd'], 4)}** |")
    md.append(f"| **Cost per finished minute** | **{money(measured['cost_per_finished_minute_usd'])}** |")
    md.append(f"| **Measured harness runtime** | **{measured['total_runtime_s']:.1f} s ({measured['total_runtime_s'] / 60:.2f} min)** |")
    md.append(f"| **Runtime per finished minute** | **{measured['runtime_per_finished_minute_s']:.1f} s ({measured['runtime_per_finished_minute_s'] / 60:.2f} min)** |")
    md.append("")
    if measured["total_api_cost_usd"] == 0:
        md.append("> This offline demo uses supplied art, local FFmpeg motion, the local planner and the Edge demo voice, so the measured API bill is $0.00. Edge TTS is not licensed for production use. Production cost estimates are in section 3.\n")

    md.append("## 2. Measured breakdown\n")
    md.append("| Stage | Provider | Units | Cost (USD) | Wall time (s) | Notes |\n| --- | --- | ---: | ---: | ---: | --- |")
    time_by_stage = measured["time_by_stage_s"]
    cost_by_stage = measured["cost_by_stage_usd"]
    provider_by_stage: dict[str, set[str]] = defaultdict(set)
    for e in state.costs:
        provider_by_stage[e.stage].add(e.provider)
    for stage in sorted(set(time_by_stage) | set(cost_by_stage)):
        md.append(
            f"| {stage} | {', '.join(sorted(provider_by_stage.get(stage, {'—'})))} | — | {money(cost_by_stage.get(stage, 0.0), 4)} | {time_by_stage.get(stage, 0.0):.2f} | |"
        )
    md.append("")
    md.append("Stage wall time is the sum of provider/FFmpeg call durations logged by the harness. It excludes human review, installing dependencies, and writing this report (under one second). Human review is covered in section 3.\n")

    md.append("## 3. Production estimates for one finished episode\n")
    md.append(render_estimate_table(scenario_objs))
    md.append("")
    md.append("Per-episode line items (USD):\n")
    md.append(render_estimate_breakdown(scenario_objs))
    md.append("")
    md.append("Assumptions:\n")
    if scenario_objs:
        lean = next((s for s in scenario_objs if s.name == "Lean production"), scenario_objs[0])
        md.append(f"- List prices checked {PRICING_DATE}; FX assumption INR {usd_inr_rate():.0f} = USD 1.")
        md.append(f"- {lean.shots} shots x {lean.shot_seconds:.1f} s, {measured['duration_s']:.1f} s finished episode, {measured['narration_characters']} spoken characters.")
        md.append(f"- Regeneration buffer {lean.retry_rate * 100:.0f}% on keyframes and video for the production rows; the offline demo row has none.")
        md.append(f"- Human review: 12 min at USD {review_rate_usd():.0f}/hour = {money(lean.review_usd)} per episode where included. The API-only and no-review rows exclude it.")
    md.append("- Keyframes = one character sheet + one keyframe per shot, with the regeneration buffer.")
    md.append("- Video = shots x 8 s x per-second list price, with the regeneration buffer. Veo's audio-included list rate is used for Lean and Premium because generated audio is discarded in favour of regional TTS; if your project can disable audio, the video-only row applies.")
    md.append("- Not included: storage/egress, music licensing, paid stock assets, project management, and human review except where shown. Assembly compute is treated as $0 because it runs locally.")
    md.append("- Gemini 3.8 Flash list prices are promotional through 31 Dec 2026 and double on 1 Jan 2027; planning is a small share of total cost either way.")
    md.append("")
    if state.review_flags:
        md.append("## Review flags\n")
        for flag in state.review_flags:
            md.append(f"- {flag}")
        md.append("")
    (run_dir / "cost_report.md").write_text("\n".join(md), encoding="utf-8", newline="\n")
    return payload


def write_review_report(state: ProjectState, run_dir: str | Path) -> None:
    run_dir = Path(run_dir)
    plan, bible, timeline = state.plan, state.bible, state.timeline
    if not plan or not bible:
        (run_dir / "review_report.md").write_text("# Review report\n\nNo plan or story bible is available yet.\n", encoding="utf-8", newline="\n")
        return
    md: list[str] = []
    md.append(f"# Review pack — {plan.title}\n")
    md.append(f"Run `{state.run_id}` · stage `{state.stage}` · generated {state.updated_at}\n")
    if state.final_video:
        md.append(f"**Final video:** `{state.final_video}` ({state.final_duration_s:.2f} s)  ")
    if timeline:
        md.append(f"**Timeline:** {timeline.total_duration_s:.2f} s · {len(plan.shots)} shots · {len(plan.scenes)} scenes  ")
    md.append(f"**Language:** {bible.language_name} ({bible.language}) · **Source:** {bible.source_title or 'original'} ({bible.source_license or 'licence not stated'})\n")

    md.append("## Light human review checklist\n")
    md.append("- [ ] Watch the full video once with sound; check voice clarity, pace and subtitle sync.")
    md.append("- [ ] Compare every narration line with the source script; no added events, names, numbers or moral claims.")
    md.append("- [ ] Check that characters look consistent across shots (body, colours, props, wardrobe).")
    md.append("- [ ] Check for visual artefacts, wrong anatomy, duplicate characters or text baked into illustrations.")
    md.append("- [ ] Confirm pronunciation of names and place names, and that subtitles match the spoken words.")
    md.append("- [ ] Confirm rights: source text, art, voice licence and music.")
    md.append("")
    if state.review_flags:
        md.append("## Flags raised by the harness\n")
        for flag in state.review_flags:
            md.append(f"- **{flag}**")
        md.append("")
    else:
        md.append("## Flags raised by the harness\n\nNone.\n")

    md.append("## Story bible\n")
    md.append(f"**Logline:** {bible.logline}\n")
    if bible.style:
        md.append(f"**Visual style:** {bible.style.art_style}  ")
        md.append(f"**Palette:** {bible.style.palette}  ")
        md.append(f"**Narration voice:** {bible.style.narrator_voice} at rate {bible.style.voice_rate}\n")
    md.append("### Characters\n")
    md.append("| Id | Name | Role | Visual anchor |\n| --- | --- | --- | --- |")
    for c in bible.characters:
        md.append(f"| `{c.id}` | {c.name} | {c.role or '—'} | {c.visual_description or '—'} |")
    md.append("")
    md.append("### Locations\n")
    md.append("| Id | Name | Visual anchor |\n| --- | --- | --- |")
    for loc in bible.locations:
        md.append(f"| `{loc.id}` | {loc.name} | {loc.visual_description or '—'} |")
    md.append("")
    md.append("### Scenes\n")
    md.append("| Id | Title | Mood | Shots | Summary |\n| --- | --- | --- | ---: | --- |")
    for s in plan.scenes:
        md.append(f"| {s.id} | {s.title} | {s.mood} | {len(s.shot_ids)} | {s.summary} |")
    md.append("")
    md.append("### Rules\n")
    for rule in bible.rules:
        md.append(f"- {rule}")
    md.append("")

    scene_title = {s.id: s.title for s in plan.scenes}
    char_name = {c.id: c.name for c in plan.characters}
    voice_by_shot = {v.shot_id: v for v in state.voice_assets}
    md.append("## Shot sheet\n")
    md.append("| Shot | Scene | Narration | Cast / location | Est. | Final shot | Attempts | QC | Status |\n| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- |")
    for shot in plan.shots:
        cast = ", ".join(char_name.get(c, c) for c in shot.character_ids) or "—"
        loc = shot.location_id or "—"
        final_dur = timeline.shot_durations.get(shot.id, 0.0) if timeline else 0.0
        md.append(
            f"| {shot.id} | {scene_title.get(shot.scene_id, shot.scene_id)} | {shot.narration} | {cast} / {loc} | {shot.estimated_duration_s:.1f}s | {final_dur:.2f}s | {shot.attempts} | {shot.qc_score:.2f} {'PASS' if shot.qc_passed else 'FAIL'} | {shot.status} |"
        )
    md.append("")

    md.append("## QC log\n")
    if not state.qc_results:
        md.append("QC has not run yet.\n")
    else:
        for qc in state.qc_results:
            result = "PASS" if qc.passed else "FAIL"
            md.append(f"### {qc.shot_id} · attempt {qc.attempt} · {result} · score {qc.score:.2f} · action `{qc.action}`\n")
            md.append("| Check | Result | Detail |\n| --- | --- | --- |")
            for check in qc.checks:
                status = "PASS" if check.passed else ("WARN" if check.severity == "warning" else "FAIL")
                md.append(f"| {check.name} | {status} | {check.detail} |")
            md.append("")

    if state.voice_assets:
        md.append("## Voice\n")
        md.append("| Shot | Provider | Voice | Duration | Characters | Cost (USD) | Note |\n| --- | --- | --- | ---: | ---: | ---: | --- |")
        for v in state.voice_assets:
            md.append(f"| {v.shot_id} | {v.provider} | {v.voice_id} | {v.duration_s:.2f}s | {v.characters} | {money(v.cost_usd, 4)} | {v.note} |")
        md.append("")

    metrics = measured_metrics(state)
    md.append("## Cost and time snapshot\n")
    md.append(f"- Spent so far: **{money(metrics['total_api_cost_usd'], 4)}** ({money(metrics['cost_per_finished_minute_usd'])} per finished minute at the current duration).")
    md.append(f"- Harness wall time so far: **{metrics['total_runtime_s']:.1f} s**.")
    md.append("- Full ledger and production estimates: see `cost_report.md` and `cost_report.json`.\n")
    (run_dir / "review_report.md").write_text("\n".join(md), encoding="utf-8", newline="\n")
