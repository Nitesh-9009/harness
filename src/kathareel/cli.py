"""Command line interface: ``python -m kathareel run`` and ``estimate``."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from .config import RunConfig
from .cost import ScenarioEstimate, default_scenarios, estimate_scenario, money, render_estimate_breakdown, render_estimate_table
from .errors import ConfigError, KathareelError, QCBlockedError
from .orchestrator import Harness
from .reporting import measured_metrics


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Load simple KEY=VALUE lines without overriding existing env vars."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower() or "run"


def _truthy_env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def _resolve_config(args: argparse.Namespace) -> RunConfig:
    input_path = args.input
    out_dir = Path(args.out) if args.out else Path("runs") / _slug(Path(input_path).stem)
    saved: dict = {}
    state_path = out_dir / "state.json"
    if args.resume and not args.force and state_path.is_file():
        try:
            saved = json.loads(state_path.read_text(encoding="utf-8")).get("config", {})
        except json.JSONDecodeError:
            saved = {}

    def pick(cli_value, key: str, env_name: str, default):
        if cli_value is not None:
            return cli_value
        if key in saved and saved[key] not in (None, ""):
            return saved[key]
        return os.getenv(env_name, default)

    review_gate = args.review_gate if args.review_gate is not None else bool(saved.get("review_gate", False))
    allow_draft = args.allow_draft if args.allow_draft is not None else bool(saved.get("allow_draft", False))
    cfg = RunConfig(
        out_dir=str(out_dir),
        input_path=str(input_path),
        planner=pick(args.planner, "planner", "KATHAREEL_PLANNER", "local"),
        video=pick(args.video, "video", "KATHAREEL_VIDEO_PROVIDER", "local"),
        tts=pick(args.tts, "tts", "KATHAREEL_TTS", "edge"),
        art_provider=pick(args.art_provider, "art_provider", "KATHAREEL_ART_PROVIDER", "local"),
        art_dir=pick(args.art_dir, "art_dir", "KATHAREEL_ART_DIR", ""),
        planner_model=pick(args.planner_model, "planner_model", "KATHAREEL_PLANNER_MODEL", ""),
        video_model=pick(args.video_model, "video_model", "KATHAREEL_VEO_MODEL", ""),
        image_model=pick(args.image_model, "image_model", "KATHAREEL_IMAGE_MODEL", ""),
        tts_model=pick(args.tts_model, "tts_model", "KATHAREEL_SARVAM_MODEL", ""),
        tts_voice=pick(args.tts_voice, "tts_voice", "KATHAREEL_TTS_VOICE", ""),
        max_attempts=int(pick(args.max_attempts, "max_attempts", "KATHAREEL_MAX_ATTEMPTS", 2)),
        seed=int(pick(args.seed, "seed", "KATHAREEL_SEED", 42)),
        review_gate=review_gate,
        allow_draft=allow_draft,
        resume=bool(args.resume),
        force=bool(args.force),
    )
    if cfg.max_attempts < 1:
        raise ConfigError("--max-attempts must be at least 1.")
    return cfg


def _cmd_run(args: argparse.Namespace) -> int:
    cfg = _resolve_config(args)
    harness = Harness(cfg)
    state = harness.run(args.input)
    state_path = Path(cfg.out_dir).resolve() / "state.json"
    state_json = json.loads(state_path.read_text(encoding="utf-8"))
    print("")
    if state.stage == "qc_complete" and cfg.review_gate:
        print("STOPPED AT REVIEW GATE")
        print(f"  Review pack : {harness.run_dir / 'review_report.md'}")
        print(f"  Contact sheet (after assembly): {harness.run_dir / 'contact_sheet.jpg'}")
        print(f"  Continue with: python -m kathareel run {args.input} --out {cfg.out_dir} --resume")
        return 0
    print("KATHAREEL RUN COMPLETE")
    print(f"  Run directory : {harness.run_dir}")
    print(f"  Final video   : {harness.run_dir / 'final.mp4'}")
    print(f"  Review pack   : {harness.run_dir / 'review_report.md'}")
    print(f"  Contact sheet : {harness.run_dir / 'contact_sheet.jpg'}")
    print(f"  Cost report   : {harness.run_dir / 'cost_report.md'}")
    metrics = measured_metrics(state)
    print(f"  Duration      : {metrics['duration_s']:.2f}s  ({metrics['shots']} shots, {metrics['scenes']} scenes, {metrics['retries']} retries)")
    print(f"  Measured cost : {money(metrics['total_api_cost_usd'], 4)} total  |  {money(metrics['cost_per_finished_minute_usd'])} per finished minute")
    print(f"  Harness time  : {metrics['total_runtime_s']:.1f}s total  |  {metrics['runtime_per_finished_minute_s']:.1f}s per finished minute")
    if state.get("review_flags") if isinstance(state, dict) else getattr(state, "review_flags", None):
        flags = state_json.get("review_flags", [])
        if flags:
            print("  Review flags  :")
            for flag in flags:
                print(f"    - {flag}")
    return 0


def _cmd_estimate(args: argparse.Namespace) -> int:
    if args.all_defaults:
        scenarios = default_scenarios(shots=args.shots, shot_seconds=args.shot_seconds, duration_s=args.duration, chars=args.chars)
    else:
        scenarios = [estimate_scenario(
            name=args.name, shots=args.shots, shot_seconds=args.shot_seconds, duration_s=args.duration,
            retry_rate=args.retries, chars=args.chars, video_key=args.video_model,
            planner_key="local" if args.planner == "local" else "gemini-3.8-flash",
            image_key="none" if args.keyframes == "none" else "nano-banana-3",
            tts_key=args.tts, include_review=not args.no_review, review_minutes=args.review_minutes,
        )]
    print(render_estimate_table(scenarios))
    print("")
    print(render_estimate_breakdown(scenarios))
    if args.json:
        print("")
        print(json.dumps([s.to_dict() for s in scenarios], ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kathareel", description="Turn a written script into a vertical microdrama episode.")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Plan, generate, QC, voice and assemble one episode")
    run.add_argument("input", help="Script JSON file, e.g. examples/lion_and_hare.hi.json")
    run.add_argument("--out", default=None, help="Run directory (default: runs/<input-slug>)")
    run.add_argument("--planner", choices=["local", "gemini"], default=None)
    run.add_argument("--video", choices=["local", "veo"], default=None)
    run.add_argument("--tts", choices=["edge", "sarvam"], default=None)
    run.add_argument("--art-provider", choices=["local", "gemini"], default=None)
    run.add_argument("--art-dir", default=None, help="Folder with supplied s01.png ... and optional ref_sheet.jpg")
    run.add_argument("--max-attempts", type=int, default=None, help="QC attempts per shot (default 2)")
    run.add_argument("--seed", type=int, default=None, help="Base generation seed (default 42)")
    run.add_argument("--planner-model", default=None)
    run.add_argument("--video-model", default=None)
    run.add_argument("--image-model", default=None)
    run.add_argument("--tts-model", default=None)
    run.add_argument("--tts-voice", default=None)
    run.add_argument("--review-gate", action="store_true", default=None, help="Stop after QC and write the review pack")
    run.add_argument("--allow-draft", action="store_true", default=None, help="Assemble even if some shots failed QC")
    run.add_argument("--resume", action="store_true", help="Resume from state.json and skip completed stages")
    run.add_argument("--force", action="store_true", help="Ignore existing state and start a new run")

    est = sub.add_parser("estimate", help="Estimate cost per finished minute for production scenarios")
    est.add_argument("--all-defaults", action="store_true", help="Print the built-in scenario table")
    est.add_argument("--name", default="Custom")
    est.add_argument("--shots", type=int, default=11)
    est.add_argument("--shot-seconds", type=float, default=8.0)
    est.add_argument("--duration", type=float, default=85.0, help="Finished episode seconds")
    est.add_argument("--retries", type=float, default=0.20, help="Regeneration buffer, e.g. 0.20 for 20%%")
    est.add_argument("--chars", type=int, default=650, help="Spoken characters")
    est.add_argument("--video-model", default="veo-3.1-fast")
    est.add_argument("--planner", choices=["local", "gemini"], default="gemini")
    est.add_argument("--keyframes", choices=["none", "nano-banana-3"], default="nano-banana-3")
    est.add_argument("--tts", choices=["edge", "sarvam-v4-flash", "sarvam-v3"], default="sarvam-v4-flash")
    est.add_argument("--review-minutes", type=float, default=12.0)
    est.add_argument("--no-review", action="store_true")
    est.add_argument("--json", action="store_true", help="Also print JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    _load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            return _cmd_run(args)
        if args.command == "estimate":
            return _cmd_estimate(args)
        parser.print_help()
        return 1
    except QCBlockedError as exc:
        print(f"\nQC BLOCKED: {exc}", file=sys.stderr)
        return 3
    except KathareelError as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
