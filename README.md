# KathaReel

**KathaReel turns a written script into a short vertical (9:16) microdrama with only light human review.** It was built for Indian regional-language episodes (60–90 seconds) based on scriptures and mythology, historical biographies, and public-domain folk tales or classics.

The repository contains the Phase 1 research and a working Phase 2 MVP harness:

- **Research + recommended architecture:** [`docs/research.md`](docs/research.md)
- **Prototype:** [`src/kathareel`](src/kathareel), [`tests`](tests), [`examples`](examples), [`scripts`](scripts)
- **Demo video:** [`demo/lion_and_hare_hi.mp4`](demo/lion_and_hare_hi.mp4) — Hindi, “बुद्धि का फल” (The Fruit of Wit), from the public-domain Panchatantra tale *The Lion and the Hare*
- **Demo review sheet:** [`demo/contact_sheet.jpg`](demo/contact_sheet.jpg)
- **Cost and time per finished minute:** [`docs/cost-and-time.md`](docs/cost-and-time.md) and the measured run report [`runs/demo/cost_report.md`](runs/demo/cost_report.md)

## Demo at a glance

**Story:** “बुद्धि का फल” (The Fruit of Wit), a Hindi adaptation of the public-domain Panchatantra tale *The Lion and the Hare*.

| Fact | Measured value |
| --- | --- |
| Final video | 85.67 s (1.43 min), 1080×1920, 30 fps, H.264 + AAC 48 kHz stereo, 46.8 MB |
| Structure | 5 scenes, 11 shots, 3 character definitions, 2 locations |
| Visuals | 11/11 supplied illustrations (no placeholders), slow Ken Burns motion |
| Voice | Hindi `hi-IN-MadhurNeural` at +0%, 73.73 s of speech (678 characters) |
| QC | 11/11 PASS, score 1.00, 0 regeneration attempts, 0 review flags |
| Measured API cost | **$0.00** total, **$0.00** per finished minute (offline providers) |
| Harness runtime | **254.9 s (4.25 min)** total, **178.5 s (2.98 min)** per finished minute on this laptop CPU |
| Tests | 14 passing (`python -m pytest -q`) |

![KathaReel contact sheet for the demo episode](demo/contact_sheet.jpg)

## What the harness does

```
written script
   → 1. plan        scenes, shots, cast, locations, camera notes   (Gemini or local heuristic)
   → 2. story bible characters, locations, style, rules + prompt compiler
   → 3. shots       keyframe → video clip → QC → regenerate with feedback (bounded)
   → 4. voice       Indic TTS per shot → measured timeline
   → 5. assembly    cards, subtitles, motion, loudness mix, 1080×1920 H.264/AAC MP4
   → 6. review pack checklist, QC log, contact sheet, cost/time report
```

Every stage writes to `state.json`. `--resume` skips finished stages and already-approved shots. `--review-gate` stops after QC so a person can read the review pack before any voice or final render is paid for.

### QC and regeneration loop

After every shot clip is generated, `qc.py` checks:

| Check | Fails when |
| --- | --- |
| `asset_exists`, `video_stream` | file missing/empty, or FFprobe cannot read a video stream |
| `aspect_ratio_9_16` | width/height is more than 0.02 away from 9:16 |
| `resolution` | below 720×1280 portrait |
| `duration_coverage` | clip is too short to cover the shot estimate (allowing Veo’s 8s ceiling) |
| `prompt_anchors` | a character or the setting is missing from the compiled prompt |
| `no_new_numbers` | narration contains a number absent from script + source excerpt |
| `source_grounding` | narration shares less than 45% of its 4-character sequences with the script |
| `keyframe_present` (warning) | keyframe missing; flagged for human preview |

A failed shot is regenerated with the failure reasons appended as feedback, up to `--max-attempts` (default 2). If it still fails, the shot becomes `needs_review`. The run stops with exit code 3 unless `--allow-draft` is passed; a draft is then assembled with the flags kept in `review_report.md` and `cost_report.md`.

## Quick start (offline demo, no API keys)

Needs Python 3.11+, FFmpeg and FFprobe on `PATH`, and internet access for the Edge demo voice.

```bash
python -m venv .venv
source .venv/Scripts/activate          # Git Bash on Windows
# .venv\Scripts\Activate.ps1           # PowerShell alternative
pip install -r requirements.txt
pip install -e .

# Option A: script
bash scripts/run_demo.sh

# Option B: direct command (about 4–6 minutes on a laptop CPU)
python -m kathareel run examples/lion_and_hare.hi.json \
  --out runs/demo \
  --planner local --video local --tts edge \
  --art-dir examples/lion_and_hare/art \
  --max-attempts 2
```

`local` video mode animates the supplied illustrations with a slow Ken Burns move using FFmpeg; it does not call a generative video API. If an `sNN` illustration is missing, a clearly marked storyboard placeholder is drawn instead, so any script can be smoke-tested.

> **Voice licence note:** Edge TTS uses the unofficial `edge-tts` client for Microsoft Edge read-aloud. It is free and useful for demos, but it is **not licensed for commercial production**. Use `--tts sarvam` with a Sarvam key for real releases.

## Production providers

Install the optional Google SDK for Veo:

```bash
pip install google-genai
cp .env.example .env    # then fill keys; .env is gitignored
```

| Stage | CLI flag | Env / default | Status |
| --- | --- | --- | --- |
| Planner | `--planner gemini` | `GEMINI_API_KEY`, `KATHAREEL_PLANNER_MODEL=gemini-3.8-flash` | Adapter included, **not exercised** in this environment |
| Keyframes | `--art-provider gemini` | `GEMINI_API_KEY`, `KATHAREEL_IMAGE_MODEL=gemini-nano-banana-3`; reads `ref_sheet.jpg` / `character_sheet.jpg` from `--art-dir` as identity reference | Adapter included, **not exercised** |
| Video | `--video veo` | `KATHAREEL_VEO_MODEL=veo-3.1-fast-generate-001`; either `GOOGLE_API_KEY`, or Vertex/enterprise (`GOOGLE_GENAI_USE_ENTERPRISE=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`) plus `google-genai`; optional `KATHAREEL_VEO_OUTPUT_GCS_URI` | Adapter included, **not exercised** |
| Voice | `--tts sarvam` | `SARVAM_API_KEY`, `KATHAREEL_SARVAM_MODEL=bulbul:v3`, `KATHAREEL_SARVAM_SPEAKER=shubh` | Adapter included, **not exercised** |
| Voice (demo) | `--tts edge` | `KATHAREEL_TTS_VOICE` or `style.narrator_voice` | Exercised in the demo; demo-only licence |
| Assembly | always local | FFmpeg + FFprobe | Exercised |

Production-style command (test this on one low-cost episode first):

```bash
python -m kathareel run examples/lion_and_hare.hi.json \
  --out runs/production \
  --planner gemini \
  --art-provider gemini --art-dir examples/lion_and_hare/art \
  --video veo \
  --tts sarvam \
  --max-attempts 2
```

To adapt to another provider (Kling, Seedance, Runway, ElevenLabs), implement the small provider methods in `providers/art.py`, `providers/video.py` or `providers/tts.py` and return the existing `ArtResult` / `VideoResult` / `TTSResult` dataclasses. The orchestrator, QC, assembly and cost reporting do not change.

## Other commands

```bash
# Cost scenarios: 11 shots × 8s, 85s episode, 20% regeneration buffer, 12 min review
python -m kathareel estimate --all-defaults

# Custom estimate
python -m kathareel estimate --shots 12 --shot-seconds 8 --duration 90 --retries 0.3 --chars 700

# Stop after QC, review, then continue with the same config
python -m kathareel run examples/lion_and_hare.hi.json --out runs/gated --art-dir examples/lion_and_hare/art --review-gate
python -m kathareel run examples/lion_and_hare.hi.json --out runs/gated --resume

# Assemble a marked draft even if some shots failed QC
python -m kathareel run examples/lion_and_hare.hi.json --out runs/gated --allow-draft --resume

# Tests (14 tests, no network or paid API calls)
python -m pytest -q
```

`--resume` reads provider choices from the saved `state.json` when a flag is omitted, so the resume command does not need to repeat them. `--force` starts a fresh run in the same folder.

## Input format

A script JSON is a title, a language, and the written script. Production markup is minimal: `[SCENE: title]` headers, one line per shot beat, and optional cast/location/style hints.

```json
{
  "title": "बुद्धि का फल",
  "language": "hi",
  "language_name": "हिंदी",
  "source_title": "Panchatantra: The Lion and the Hare",
  "license": "Public domain",
  "source_text": "Optional source excerpt used for grounding checks.",
  "target_duration_s": 85,
  "style": {
    "art_style": "Premium Indian storybook illustration ...",
    "palette": "emerald, indigo, saffron, antique gold",
    "narrator_voice": "hi-IN-MadhurNeural",
    "voice_rate": "+0%",
    "end_line_1": "छोटा शरीर, बड़ी बुद्धि।"
  },
  "cast": [
    {"id": "simha", "name": "शेर", "role": "antagonist", "visual_description": "a huge golden lion ..."}
  ],
  "locations": [
    {"id": "jungle", "name": "जंगल", "keywords": ["जंगल", "वन"], "visual_description": "an ancient Indian jungle ..."}
  ],
  "script": "[SCENE: डरता हुआ जंगल]\nबहुत समय पहले, एक घने जंगल में एक क्रूर शेर रहता था।\n..."
}
```

See [`examples/lion_and_hare.hi.json`](examples/lion_and_hare.hi.json) for the complete input.

- **With `--planner gemini`:** cast and locations are optional; the model can propose them, and `[SCENE: ...]` headers are optional.
- **With `--planner local`:** cast/location hints are strongly recommended. Lines are kept verbatim as narration. A scene title that names a location (for example “कुएँ की परछाई”) assigns that location to the whole scene. A plain prose script without scene headers is split at sentence boundaries and grouped into scenes of three shots. Pronoun-only references can miss a character in local mode; use names or switch to the Gemini planner for free-form scripts.

## Output files

A run folder (`runs/demo` for the included demo) contains:

| File | What it is |
| --- | --- |
| `final.mp4` | 1080×1920, 30 fps, H.264/AAC final episode |
| `state.json` | Complete resumable state: plan, prompts, QC history, voice assets, timeline, costs, timings |
| `plan.json`, `bible.json`, `input.json` | Inspectable planning and continuity artifacts |
| `keyframes/sNN.png` | Supplied or generated keyframes |
| `shots/sNN.mp4` | Raw shot clips before conforming |
| `voice/sNN.mp3` / `.wav`, `voice_assets.json`, `timeline.json` | Per-shot voice and measured timing |
| `subtitles.ass` | Title card, end card, subtitles and top brand (UTF-8 ASS, shaped by libass) |
| `review_report.md` | Review checklist, story bible, shot sheet, QC log, voice notes |
| `contact_sheet.jpg` | Shot thumbnails with QC status and durations |
| `cost_report.md`, `cost_report.json` | Measured ledger/runtime and production scenario estimates |
| `cards/`, `build/`, `fonts/` | Intermediate backgrounds, conformed segments, mixes and fonts |

## Cost and time

See [`docs/cost-and-time.md`](docs/cost-and-time.md) for the methodology, sensitivity notes and scenario table. Headline for an 85-second episode (11 shots × 8s, 20% retry buffer, 12 min review at $15/h):

| Scenario | API / episode | All-in / episode | All-in per finished minute |
| --- | ---: | ---: | ---: |
| Offline demo (this repo) | $0.00 | $0.00 | $0.00 |
| Lean production | $11.07 | $14.07 | $9.86 |
| Lean at video-only rate | $8.96 | $11.96 | $8.38 |
| Premium | $42.75 | $45.75 | $32.04 |

Production rows use this demo’s actual episode length (85.67 s) and narration size (678 characters), 8 s per shot, a 20% regeneration buffer and 12 min of review at $15/h. The demo row has no retry buffer and no review cost.

## Project layout

```
├── README.md
├── pyproject.toml / requirements.txt / .env.example
├── assets/fonts/                 Noto Devanagari fonts (SIL OFL 1.1) + licence
├── demo/                         deliverable video and contact sheet
├── docs/
│   ├── research.md               Phase 1 research, tool review, architecture
│   └── cost-and-time.md          cost/time methodology and results
├── examples/lion_and_hare.hi.json
├── examples/lion_and_hare/art/   s01.jpg … s11.jpg + ref_sheet.jpg
├── runs/demo/                    complete sample run artifacts
├── scripts/run_demo.sh
├── src/kathareel/                harness package
└── tests/                        14 fast tests
```

## Honest status and limitations

**Verified here**

- Offline demo ran end to end in this workspace: 11 shots, 5 scenes, 85.67 s vertical MP4 with audio (see `runs/demo/`).
- 14 unit/integration tests pass, covering planning, prompt anchors, QC failures, QC → regenerate → pass with feedback, review gate + resume, cost model and subtitle chunking.
- Sample frames were extracted and checked for Hindi shaping, card layout, subtitles and placeholder labels; audio was checked for non-silence and loudness.

**Not verified here**

- Live calls to Gemini, Nano Banana, Veo 3.1 and Sarvam, because this workspace has no API keys. Their adapters follow current official request shapes but should be tested against one real episode before production use.
- Edge TTS voice quality by listening; only technical checks (duration, loudness, sync by timeline) were done.
- Real device playback and platform upload/safe-zone behaviour.

**Not included**

- Lip-sync, music generation, a web UI, queue/parallel workers, user accounts, multi-language dubs of a finished cut, SRT export.
- The demo’s 11 illustrations were generated separately from one character reference sheet and are supplied in `examples/lion_and_hare/art/`; the local video provider animates them. Use `--art-provider gemini --video veo` for generated keyframes and motion.

## Assets and licences

- **Story:** *The Lion and the Hare* from the Panchatantra (Sanskrit, public domain; Arthur W. Ryder translation, 1925, public domain). The Hindi script is an original short adaptation written for this demo.
- **Illustrations:** generated for this demo from one character reference sheet and included for offline reproduction. Check the terms of the image model you use for your own production art.
- **Fonts:** Noto Sans Devanagari and Noto Serif Devanagari, Copyright 2022 The Noto Project Authors, SIL Open Font License 1.1 — see [`assets/fonts/OFL.txt`](assets/fonts/OFL.txt).
- **Code:** original project code in this repository; no warranty. Third-party model and API terms apply when you enable paid providers.
#   h a r n e s s  
 