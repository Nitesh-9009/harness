"""Bounded pipeline orchestrator with JSON checkpoints and a QC retry loop."""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .assembly import assemble
from .bible import build_story_bible, compile_all_prompts
from .config import (
    END_DURATION_S,
    IMAGE_PRICING,
    LEAD_IN_S,
    MAX_TARGET_S,
    MIN_TARGET_S,
    TAIL_S,
    TITLE_DURATION_S,
    TTS_PRICING,
    RunConfig,
    VIDEO_PRICING,
)
from .errors import ConfigError, ProviderError, QCBlockedError
from .ffmpeg import probe_video
from .models import CostEntry, ProjectState, ScriptInput, TimeEntry, Timeline, VoiceAsset
from .planner import make_planner, planner_cost_usd
from .providers.art import make_art_provider
from .providers.tts import make_tts_provider
from .providers.video import make_video_provider, veo_pricing_key
from .qc import run_qc
from .reporting import write_cost_reports, write_review_report


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Harness:
    def __init__(self, config: RunConfig):
        self.config = config
        self.run_dir = Path(config.out_dir).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.run_dir / "state.json"
        if config.resume and self.state_path.is_file() and not config.force:
            self.state = ProjectState.from_dict(json.loads(self.state_path.read_text(encoding="utf-8")))
            # Keep the saved resume config where the new invocation did not
            # explicitly change providers (the CLI resolves this for us).
            self.state.config = config.to_dict()
            self.resumed = True
        else:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            self.state = ProjectState(
                run_id=f"{stamp}-{uuid.uuid4().hex[:6]}",
                created_at=_now(),
                updated_at=_now(),
                config=config.to_dict(),
            )
            self.resumed = False

    # ------------------------------------------------------------------ utils
    def log(self, message: str) -> None:
        print(message, flush=True)

    def save(self) -> None:
        self.state.updated_at = _now()
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.state.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    def _rel(self, path: str | Path) -> str:
        p = Path(path).resolve()
        try:
            return p.relative_to(self.run_dir).as_posix()
        except ValueError:
            return str(p)

    def _abs(self, path: str | Path) -> Path:
        p = Path(path)
        return p if p.is_absolute() else self.run_dir / p

    def _done(self, stage: str) -> bool:
        return stage in self.state.completed_stages and not self.config.force

    def _complete(self, stage: str) -> None:
        if stage not in self.state.completed_stages:
            self.state.completed_stages.append(stage)
        self.state.stage = stage
        self.save()

    def _add_time(self, stage: str, seconds: float, note: str = "") -> None:
        self.state.timings.append(TimeEntry(stage=stage, seconds=round(float(seconds), 3), note=note))

    # ------------------------------------------------------------------- run
    def run(self, input_path: str | None = None) -> ProjectState:
        state = self.state
        inp: ScriptInput | None = state.input
        if inp is None:
            if not input_path:
                raise ConfigError("No input file. Pass a script JSON path.")
            p = Path(input_path)
            if not p.is_file():
                raise ConfigError(f"Input file not found: {p}")
            try:
                inp = ScriptInput.from_dict(json.loads(p.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                raise ConfigError(f"Could not read input JSON: {exc}") from exc
            state.input = inp
            state.script_char_count = len(inp.script)
            (self.run_dir / "input.json").write_text(json.dumps(asdict(inp), ensure_ascii=False, indent=2), encoding="utf-8")
            self.save()
        state.config = self.config.to_dict()

        # 1. Planning ---------------------------------------------------------
        if not self._done("planned") or state.plan is None:
            self.log("[1/6] Planning script → scenes and shots ...")
            started = time.perf_counter()
            planner = make_planner(self.config)
            result = planner.plan(inp, raw_dir=self.run_dir)
            elapsed = time.perf_counter() - started
            cost, unit_label, source = planner_cost_usd(result.provider, result.model, result.input_tokens, result.output_tokens)
            state.costs.append(CostEntry(
                stage="planning", provider=result.provider, units=1.0, unit="episode",
                unit_cost_usd=round(cost, 6), cost_usd=round(cost, 6),
                note=f"model={result.model}; tokens in/out={result.input_tokens}/{result.output_tokens}; {unit_label}",
                billable=cost > 0, pricing_source=source,
            ))
            self._add_time("planning", elapsed, f"{result.provider}:{result.model}")
            state.plan = result.plan
            self.save()
            self.log(f"      {len(result.plan.scenes)} scenes, {len(result.plan.shots)} shots, {len(result.plan.characters)} characters in {elapsed:.2f}s")
            (self.run_dir / "plan.json").write_text(json.dumps(asdict(result.plan), ensure_ascii=False, indent=2), encoding="utf-8")
            self._complete("planned")

        # 2. Story bible + prompt compilation ---------------------------------
        plan = state.plan
        if not self._done("bible_built") or state.bible is None:
            self.log("[2/6] Building story bible and compiling shot prompts ...")
            started = time.perf_counter()
            bible = build_story_bible(inp, plan)
            state.bible = bible
            compile_all_prompts(plan, bible)
            elapsed = time.perf_counter() - started
            self._add_time("story_bible", elapsed, "bible + prompt compilation")
            (self.run_dir / "bible.json").write_text(json.dumps(asdict(bible), ensure_ascii=False, indent=2), encoding="utf-8")
            (self.run_dir / "plan.json").write_text(json.dumps(asdict(plan), ensure_ascii=False, indent=2), encoding="utf-8")
            self._complete("bible_built")
            self.log(f"      {len(bible.characters)} characters, {len(bible.locations)} locations, style rules locked")

        # 3. Keyframes + shot video + QC retry loop ---------------------------
        ran_qc = False
        if not self._done("qc_complete"):
            ran_qc = True
            self.log(f"[3/6] Shot generation + QC (provider={self.config.video}, max attempts={self.config.max_attempts}) ...")
            art_provider = make_art_provider(self.config)
            video_provider = make_video_provider(self.config)
            loc_names = {l.id: l.name for l in plan.locations}
            for shot in plan.shots:
                clip_abs = self._abs(shot.clip_path) if shot.clip_path else self.run_dir / "shots" / f"{shot.id}.mp4"
                kf_abs = self._abs(shot.keyframe_path) if shot.keyframe_path else self.run_dir / "keyframes" / f"{shot.id}.png"
                if shot.status == "approved" and shot.qc_passed and clip_abs.is_file() and kf_abs.is_file():
                    self.log(f"      {shot.id}: already approved, skipping")
                    continue
                if shot.status == "needs_review":
                    # The human chose to continue; give the shot a fresh budget.
                    shot.attempts = 0
                    shot.status = "pending"
                kf_rel = self._rel(kf_abs)
                clip_rel = self._rel(clip_abs)
                feedback = ""
                while shot.attempts < self.config.max_attempts:
                    attempt = shot.attempts + 1
                    seed = self.config.seed + shot.index * 100 + attempt
                    prompt = shot.visual_prompt + feedback
                    art_started = time.perf_counter()
                    art_res = art_provider.prepare(shot, prompt, loc_names.get(shot.location_id, ""), kf_abs, attempt)
                    art_elapsed = time.perf_counter() - art_started
                    shot.keyframe_path = self._rel(art_res.path)

                    shot.attempts = attempt
                    shot.seed = seed
                    shot.provider = video_provider.name
                    video_started = time.perf_counter()
                    video_res = video_provider.generate(
                        shot, str(kf_abs), prompt, str(clip_abs), clip_seconds=shot.estimated_duration_s,
                        attempt=attempt, seed=seed,
                    )
                    video_elapsed = time.perf_counter() - video_started
                    shot.clip_path = self._rel(video_res.path)
                    shot.clip_duration_s = video_res.duration_s
                    shot.generation_time_s = round(shot.generation_time_s + art_elapsed + video_elapsed, 3)
                    attempt_cost = round(art_res.cost_usd + video_res.cost_usd, 6)
                    shot.cost_usd = round(shot.cost_usd + attempt_cost, 6)

                    self._add_time("shot_generation", art_elapsed + video_elapsed, f"{shot.id} attempt {attempt}: art + video provider time")
                    # Keyframe ledger entry.
                    image_price = art_res.cost_usd if art_res.provider == "gemini-art" else 0.0
                    self.state.costs.append(CostEntry(
                        stage="keyframes", provider=art_res.provider, units=1.0, unit="image",
                        unit_cost_usd=round(image_price, 6), cost_usd=round(image_price, 6),
                        note=f"{shot.id} attempt {attempt}: {art_res.note}", billable=image_price > 0,
                        pricing_source=str(IMAGE_PRICING["nano-banana-3"]["source"]) if image_price > 0 else "Local/supplied art; no fee",
                    ))
                    # Video ledger entry.
                    if video_res.provider == "veo":
                        vkey = veo_pricing_key(video_res.model)
                        vprice = float(VIDEO_PRICING[vkey]["usd_per_second"])
                        vunits = 8.0
                    else:
                        vprice = 0.0
                        vunits = round(video_res.duration_s, 2)
                    self.state.costs.append(CostEntry(
                        stage="video", provider=video_res.provider, units=vunits, unit="clip second",
                        unit_cost_usd=round(vprice, 6), cost_usd=round(video_res.cost_usd, 6),
                        note=f"{shot.id} attempt {attempt}: {video_res.note}", billable=video_res.cost_usd > 0,
                        pricing_source=str(VIDEO_PRICING[veo_pricing_key(video_res.model)]["source"]) if video_res.provider == "veo" else "Local FFmpeg render; no fee",
                    ))

                    qc = run_qc(
                        shot, clip_abs, kf_abs, inp, plan, state.bible, max_attempts=self.config.max_attempts,
                        attempt=attempt,
                    )
                    state.qc_results.append(qc)
                    shot.qc_passed = qc.passed
                    shot.qc_score = qc.score
                    shot.qc_issues = list(qc.issues)
                    info = probe_video(clip_abs)
                    meta = f"{info.get('width', 0)}x{info.get('height', 0)}, {info.get('duration_s', 0):.1f}s clip, attempt {attempt}/{self.config.max_attempts}"
                    if qc.passed:
                        shot.status = "approved"
                        self.save()
                        self.log(f"      {shot.id}: PASS  score {qc.score:.2f}  {meta}  ({art_elapsed + video_elapsed:.1f}s)")
                        break
                    if qc.action == "regenerate":
                        feedback = (
                            " RETRY FEEDBACK — the previous attempt failed QC: " + "; ".join(qc.issues)
                            + ". Keep the exact same characters, location and style; fix only these problems."
                        )
                        self.save()
                        self.log(f"      {shot.id}: FAIL  score {qc.score:.2f}  {meta}  → regenerating: {'; '.join(qc.issues)}")
                        continue
                    shot.status = "needs_review"
                    state.review_flags.append(f"{shot.id}: " + "; ".join(qc.issues))
                    self.save()
                    self.log(f"      {shot.id}: NEEDS REVIEW  score {qc.score:.2f}  {meta}  → {'; '.join(qc.issues)}")
                    break

            needs_review = [s.id for s in plan.shots if s.status != "approved"]
            if needs_review:
                state.review_flags.append(f"Shots not approved after QC: {', '.join(needs_review)}")
            state.stage = "qc_complete"
            if "qc_complete" not in state.completed_stages:
                state.completed_stages.append("qc_complete")
            self.save()
            write_review_report(state, self.run_dir)
            if needs_review and not self.config.allow_draft:
                raise QCBlockedError(
                    f"QC did not approve: {', '.join(needs_review)}. See {self.run_dir / 'review_report.md'}. "
                    "Fix the art/prompt or rerun with --allow-draft --resume to assemble a marked draft."
                )
            if self.config.review_gate:
                self.log(f"      Review gate reached. Read {self.run_dir / 'review_report.md'} and contact_sheet after assembly; rerun with --resume to continue.")
                return state

        # 4. Voice -------------------------------------------------------------
        voice_provider = make_tts_provider(self.config)
        if not self._done("voiced"):
            self.log(f"[4/6] Voice generation (provider={voice_provider.name}, language={inp.language_name}) ...")
            voice_dir = self.run_dir / "voice"
            voice_dir.mkdir(exist_ok=True)
            existing = {v.shot_id: v for v in state.voice_assets}
            for shot in plan.shots:
                prior = existing.get(shot.id)
                if prior and self._abs(prior.path).is_file() and prior.provider == ("edge-tts" if voice_provider.name == "edge-tts" else "sarvam"):
                    continue
                if voice_provider.name == "edge-tts":
                    voice = self.config.tts_voice or (state.bible.style.narrator_voice if state.bible and state.bible.style else "")
                else:
                    voice = self.config.tts_voice or ""
                out_abs = voice_dir / f"{shot.id}{voice_provider.extension}"
                last_error: Exception | None = None
                for tts_attempt in range(1, 3):
                    try:
                        res = voice_provider.synthesize(
                            shot.narration, voice=voice, language=inp.language, out_path=str(out_abs),
                            voice_rate=(state.bible.style.voice_rate if state.bible and state.bible.style else "+0%"), attempt=tts_attempt,
                        )
                        break
                    except ProviderError as exc:
                        last_error = exc
                        self.log(f"      {shot.id}: voice attempt {tts_attempt} failed: {exc}")
                        time.sleep(1.0 * tts_attempt)
                else:
                    raise ProviderError(f"Voice generation failed for {shot.id}: {last_error}")

                self._add_time("voice", res.seconds, f"{shot.id} {res.provider}")
                tts_key = "edge" if res.provider == "edge-tts" else ("sarvam-v4-flash" if "v4" in voice_provider.model else "sarvam-v3")
                unit_cost = (res.cost_usd / res.characters) if res.characters else 0.0
                state.costs.append(CostEntry(
                    stage="voice", provider=res.provider, units=float(res.characters), unit="character",
                    unit_cost_usd=round(unit_cost, 8), cost_usd=round(res.cost_usd, 6),
                    note=f"{shot.id}: {res.note}", billable=res.cost_usd > 0,
                    pricing_source=str(TTS_PRICING[tts_key]["source"]),
                ))
                asset = VoiceAsset(
                    shot_id=shot.id, path=self._rel(res.path), provider=res.provider, voice_id=res.voice_id,
                    duration_s=round(res.duration_s, 3), characters=res.characters, cost_usd=round(res.cost_usd, 6),
                    generation_time_s=res.seconds, note=res.note,
                )
                existing[shot.id] = asset
                state.voice_assets = [v for v in state.voice_assets if v.shot_id != shot.id] + [asset]
                self.save()
                self.log(f"      {shot.id}: {res.duration_s:.2f}s  {res.voice_id}  {res.characters} chars  {res.seconds:.1f}s")
            state.voice_assets = [existing[s.id] for s in plan.shots if s.id in existing]

            cursor = TITLE_DURATION_S
            starts: dict[str, float] = {}
            durations: dict[str, float] = {}
            for shot in plan.shots:
                asset = next(v for v in state.voice_assets if v.shot_id == shot.id)
                dur = round(LEAD_IN_S + asset.duration_s + TAIL_S, 3)
                starts[shot.id] = round(cursor, 3)
                durations[shot.id] = dur
                cursor += dur
            total = round(cursor + END_DURATION_S, 3)
            state.timeline = Timeline(
                title_duration_s=TITLE_DURATION_S, end_duration_s=END_DURATION_S, lead_in_s=LEAD_IN_S, tail_s=TAIL_S,
                shot_starts=starts, shot_durations=durations, total_duration_s=total,
            )
            (self.run_dir / "voice_assets.json").write_text(json.dumps([asdict(v) for v in state.voice_assets], ensure_ascii=False, indent=2), encoding="utf-8")
            (self.run_dir / "timeline.json").write_text(json.dumps(asdict(state.timeline), ensure_ascii=False, indent=2), encoding="utf-8")
            self._check_duration(inp.target_duration_s)
            self._complete("voiced")
            self.log(f"      total timeline {total:.2f}s; target {inp.target_duration_s:.0f}s; voice audio {sum(v.duration_s for v in state.voice_assets):.2f}s")

        # 5. Assembly ----------------------------------------------------------
        if not self._done("assembled"):
            self.log("[5/6] Assembling cards, subtitles, voice mix and final video ...")
            started = time.perf_counter()
            result = assemble(state, self.run_dir)
            elapsed = time.perf_counter() - started
            self._add_time("assembly", elapsed, "cards + conform + ASS burn-in + audio mix + mux")
            state.final_video = "final.mp4"
            state.final_duration_s = round(result["duration_s"], 3)
            if state.timeline and abs(state.final_duration_s - state.timeline.total_duration_s) > 0.5:
                state.review_flags.append(
                    f"Final duration {state.final_duration_s:.2f}s differs from timeline {state.timeline.total_duration_s:.2f}s"
                )
            self.save()
            self._complete("assembled")
            self.log(f"      {result['width']}x{result['height']} @ {result['fps']:.0f}fps, {result['duration_s']:.2f}s, audio={result['has_audio']}, {elapsed:.1f}s")
            self.log(f"      wrote {self.run_dir / 'final.mp4'}")

        # 6. Review pack + reports --------------------------------------------
        self.log("[6/6] Writing review pack and cost/time report ...")
        started = time.perf_counter()
        write_review_report(state, self.run_dir)
        write_cost_reports(state, self.run_dir)
        elapsed = time.perf_counter() - started
        self._add_time("reporting", elapsed, "review pack + reports")
        self._complete("complete")
        # Rewrite once more so the reports carry the final stage and runtime.
        write_review_report(state, self.run_dir)
        write_cost_reports(state, self.run_dir)
        return state

    def _check_duration(self, target_s: float) -> None:
        total = self.state.timeline.total_duration_s if self.state.timeline else 0.0
        if total < MIN_TARGET_S:
            self.state.review_flags.append(f"Episode is {total:.1f}s, below the {MIN_TARGET_S:.0f}s target range; add narration or slow the voice rate.")
        elif total > MAX_TARGET_S:
            self.state.review_flags.append(f"Episode is {total:.1f}s, above the {MAX_TARGET_S:.0f}s target range; trim narration or raise the voice rate.")
        elif target_s and abs(total - target_s) > 12:
            self.state.review_flags.append(f"Episode is {total:.1f}s, {abs(total - target_s):.0f}s away from the requested {target_s:.0f}s target.")
