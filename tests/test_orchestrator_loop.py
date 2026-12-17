"""Exercises the real orchestrator stage machine, QC retry loop and resume
with tiny fake providers.  No network, FFmpeg or TTS calls are made.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import kathareel.orchestrator as orch
from kathareel.config import RunConfig
from kathareel.models import CostEntry, QCResult
from kathareel.providers.art import ArtResult
from kathareel.providers.tts import TTSResult
from kathareel.providers.video import VideoResult
from kathareel.qc import run_qc as real_run_qc


class FakeArt:
    def prepare(self, shot, prompt, location_name, out_path, attempt=1):
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_bytes(b"fake-png")
        return ArtResult(path=str(out_path), provider="fake-art", seconds=0.01)


class FakeVideo:
    name = "fake-video"

    def __init__(self):
        self.calls = []

    def generate(self, shot, keyframe_path, prompt, out_path, clip_seconds, attempt=1, seed=0):
        self.calls.append((shot.id, attempt, prompt))
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_bytes(b"fake-mp4")
        return VideoResult(path=str(out_path), duration_s=8.0, provider=self.name, seconds=0.02)


class FakeTTS:
    name = "edge-tts"
    extension = ".mp3"

    def synthesize(self, text, voice, language, out_path, voice_rate="+0%", attempt=1):
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_bytes(b"fake-audio")
        return TTSResult(
            path=str(out_path), duration_s=1.5, provider="edge-tts", voice_id="fake",
            characters=len(text), cost_usd=0.0, seconds=0.01,
        )


def _fake_assemble(state, run_dir):
    run_dir = Path(run_dir)
    (run_dir / "final.mp4").write_bytes(b"fake-final")
    return {
        "final_video": str(run_dir / "final.mp4"), "duration_s": state.timeline.total_duration_s,
        "width": 1080, "height": 1920, "fps": 30.0, "has_audio": True, "size_bytes": 10,
        "ass_path": str(run_dir / "subtitles.ass"),
    }


@pytest.fixture
def tiny_input(tmp_path):
    path = tmp_path / "tiny.json"
    path.write_text(json.dumps({
        "title": "छोटी कथा", "language": "hi", "language_name": "हिंदी",
        "script": "[SCENE: जंगल]\nबहुत समय पहले एक शेर रहता था।\n[SCENE: जंगल]\nशेर जंगल में रहता था।",
        "cast": [{"id": "simha", "name": "शेर", "visual_description": "a golden lion"}],
        "locations": [{"id": "jungle", "name": "जंगल", "keywords": ["जंगल"], "visual_description": "an ancient forest"}],
        "style": {"end_line_1": "समाप्त"},
    }, ensure_ascii=False), encoding="utf-8")
    return path


def _patch(monkeypatch, tmp_path, state_box):
    video = FakeVideo()
    seen_calls = {"qc": 0}

    def fake_qc(shot, clip_path, keyframe_path, script_input, plan, bible, *, max_attempts=2, attempt=1, **kwargs):
        seen_calls["qc"] += 1
        if shot.id == "s01" and attempt == 1:
            bad = {"ok": True, "has_video": True, "width": 1280, "height": 720, "duration_s": 10.0, "fps": 30.0}
            return real_run_qc(shot, clip_path, keyframe_path, script_input, plan, bible, max_attempts=max_attempts, attempt=attempt, probe_fn=lambda _: bad)
        good = {"ok": True, "has_video": True, "width": 1080, "height": 1920, "duration_s": 10.0, "fps": 30.0}
        return real_run_qc(shot, clip_path, keyframe_path, script_input, plan, bible, max_attempts=max_attempts, attempt=attempt, probe_fn=lambda _: good)

    state_box["video"] = video
    state_box["qc_calls"] = seen_calls

    monkeypatch.setattr(orch, "make_art_provider", lambda cfg: FakeArt())
    monkeypatch.setattr(orch, "make_video_provider", lambda cfg: video)
    monkeypatch.setattr(orch, "make_tts_provider", lambda cfg: FakeTTS())
    monkeypatch.setattr(orch, "run_qc", fake_qc)
    monkeypatch.setattr(orch, "assemble", _fake_assemble)


def test_qc_retry_loop_regenerates_with_feedback_and_completes(monkeypatch, tmp_path, tiny_input):
    box: dict = {}
    _patch(monkeypatch, tmp_path, box)
    cfg = RunConfig(out_dir=str(tmp_path / "run"), input_path=str(tiny_input), max_attempts=2, review_gate=False)
    state = orch.Harness(cfg).run(str(tiny_input))

    assert state.stage == "complete"
    s1, s2 = state.plan.shots
    assert s1.attempts == 2 and s1.status == "approved"
    assert s2.attempts == 1 and s2.status == "approved"
    assert [(q.shot_id, q.attempt, q.action) for q in state.qc_results] == [
        ("s01", 1, "regenerate"), ("s01", 2, "accept"), ("s02", 1, "accept"),
    ]
    # Three video calls: s01 twice, s02 once.  The retry prompt carries feedback.
    calls = box["video"].calls
    assert [(c[0], c[1]) for c in calls] == [("s01", 1), ("s01", 2), ("s02", 1)]
    assert "RETRY FEEDBACK" in calls[1][2] and "aspect_ratio_9_16" in calls[1][2]
    assert "RETRY FEEDBACK" not in calls[0][2]
    # Ledger has one zero-cost video entry per attempt plus one per accepted shot.
    assert len([c for c in state.costs if c.stage == "video"]) == 3
    assert state.timeline.total_duration_s == pytest.approx(2.4 + (1.5 + 0.15 + 0.45) * 2 + 3.0)
    assert (tmp_path / "run" / "final.mp4").is_file()
    assert (tmp_path / "run" / "review_report.md").is_file()
    assert (tmp_path / "run" / "cost_report.md").is_file()
    # No review flags for a clean 9.6s test cut other than the below-60s duration warning.
    assert any("below the 60s" in flag for flag in state.review_flags)


def test_review_gate_stops_after_qc_and_resume_finishes(monkeypatch, tmp_path, tiny_input):
    box: dict = {}
    _patch(monkeypatch, tmp_path, box)
    run_dir = tmp_path / "run_gate"
    cfg = RunConfig(out_dir=str(run_dir), input_path=str(tiny_input), max_attempts=2, review_gate=True)
    paused = orch.Harness(cfg).run(str(tiny_input))
    assert paused.stage == "qc_complete"
    assert paused.timeline is None
    assert paused.voice_assets == []
    assert not (run_dir / "final.mp4").exists()
    assert (run_dir / "review_report.md").is_file()

    qc_calls_before = box["qc_calls"]["qc"]
    resumed_cfg = RunConfig(out_dir=str(run_dir), input_path=str(tiny_input), max_attempts=2, review_gate=False, resume=True)
    done = orch.Harness(resumed_cfg).run(str(tiny_input))
    assert done.stage == "complete"
    # QC and video were not re-run on resume.
    assert box["qc_calls"]["qc"] == qc_calls_before
    assert len(box["video"].calls) == 3
    assert done.timeline is not None and len(done.voice_assets) == 2
    assert (run_dir / "final.mp4").is_file()
