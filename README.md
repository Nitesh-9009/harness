# KathaReel

**KathaReel turns a written script into a short vertical (9:16) microdrama with only
light human review.** It is built for 60–90 second Indian regional-language episodes
based on scriptures and mythology, historical biographies, and public-domain folk
tales or classics.

The repository contains the Phase 1 research and a working Phase 2 MVP harness.

| Where to look | What it contains |
| --- | --- |
| [`docs/research.md`](docs/research.md) | Phase 1 research, tool review, recommended architecture |
| [`src/kathareel`](src/kathareel) | Prototype harness package |
| [`tests`](tests) | 14 fast tests (no network, no paid APIs) |
| [`examples`](examples) | Demo input script and 11 illustrations |
| [`demo/lion_and_hare_hi.mp4`](demo/lion_and_hare_hi.mp4) | Demo video (Hindi, 85.67 s) |
| [`demo/contact_sheet.jpg`](demo/contact_sheet.jpg) | Demo review sheet |
| [`docs/cost-and-time.md`](docs/cost-and-time.md) | Cost and time per finished minute |
| [`runs/demo/`](runs/demo) | Complete sample run artifacts |

## Demo at a glance

**Story:** “बुद्धि का फल” (The Fruit of Wit), a Hindi adaptation of the
public-domain Panchatantra tale *The Lion and the Hare*.

| Fact | Measured value |
| --- | --- |
| Final video | 85.67 s, 1080×1920, 30 fps, H.264 + AAC 48 kHz stereo, 46.8 MB |
| Structure | 5 scenes, 11 shots, 3 character definitions, 2 locations |
| Visuals | 11/11 supplied illustrations, slow Ken Burns motion |
| Voice | Hindi `hi-IN-MadhurNeural` at +0%, 73.73 s of speech (678 characters) |
| QC | 11/11 PASS, score 1.00, 0 retries, 0 review flags |
| API cost | $0.00 total, $0.00 per finished minute (offline providers) |
| Harness runtime | 254.9 s (4.25 min) total, 178.5 s (2.98 min) per finished minute |
| Tests | 14 passing |

![KathaReel contact sheet for the demo episode](demo/contact_sheet.jpg)

## How the harness works

```
written script
  → 1. plan        scenes, shots, cast, locations, camera notes
  → 2. story bible characters, locations, style, rules, shot prompts
  → 3. shots       keyframe → video clip → QC → regenerate with feedback
  → 4. voice       voice audio per shot → measured timeline
  → 5. assembly    cards, subtitles, motion, voice mix, final MP4
  → 6. review pack checklist, QC log, contact sheet, cost and time report
```

Planning uses Gemini 3.8 Flash or a local rule-based planner.
The story bible holds one fixed visual description per character and location.
Every shot prompt is built from the bible, so a character cannot drop out quietly.

Every stage writes to `state.json`.

- `--resume` skips finished stages and already-approved shots.
- `--review-gate` stops after QC. A person can read the review pack before any
  voice or final render is paid for.
- `--allow-draft` assembles a draft even when some shots failed QC.
- `--force` starts a fresh run in the same folder.

### QC and regeneration loop

After each shot clip is made, `qc.py` checks it.

| Check | Fails when |
| --- | --- |
| `asset_exists`, `video_stream` | file is missing or empty, or FFprobe cannot read a video stream |
| `aspect_ratio_9_16` | width/height is more than 0.02 away from 9:16 |
| `resolution` | below 720×1280 portrait |
| `duration_coverage` | clip is too short for the shot estimate (allowing Veo's 8 s ceiling) |
| `prompt_anchors` | a character or the setting is missing from the compiled prompt |
| `no_new_numbers` | narration has a number that is not in the script or source excerpt |
| `source_grounding` | narration shares less than 45% of its 4-character sequences with the script |
| `keyframe_present` (warning) | keyframe is missing; flagged for human preview |

A failed shot is regenerated with the failure reasons added as feedback.
The limit is `--max-attempts` (default 2).
If a shot still fails, it becomes `needs_review`.
The run then stops with exit code 3 unless `--allow-draft` is passed.
A draft keeps the flags in `review_report.md` and `cost_report.md`.

## Quick start (offline demo, no API keys)

You need Python 3.11+, FFmpeg and FFprobe on `PATH`, and internet access for the
demo voice.

```bash
python -m venv .venv
source .venv/Scripts/activate          # Git Bash on Windows
# .venv\Scripts\Activate.ps1           # PowerShell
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

`local` video mode animates supplied illustrations with a slow Ken Burns move
using FFmpeg. It does not call a video generation API.
If an `sNN` illustration is missing, the harness draws a clearly marked
storyboard placeholder. This lets you smoke-test any script.

> **Voice licence note:** Edge TTS uses the unofficial `edge-tts` client for
> Microsoft Edge read-aloud. It is free and useful for demos, but it is **not
> licensed for commercial production**. Use `--tts sarvam` with a Sarvam key for
> real releases.

## Production providers

Install the optional Google SDK for Veo:

```bash
pip install google-genai
cp .env.example .env    # then fill keys; .env is gitignored
```

| Stage | Flag | Env / default | Status |
| --- | --- | --- | --- |
| Planner | `--planner gemini` | `GEMINI_API_KEY`, `KATHAREEL_PLANNER_MODEL` (default `gemini-3.8-flash`) | Adapter included, **not tested here** |
| Keyframes | `--art-provider gemini` | `GEMINI_API_KEY`, `KATHAREEL_IMAGE_MODEL` (default `gemini-nano-banana-3`); reads `ref_sheet.jpg` or `character_sheet.jpg` from `--art-dir` | Adapter included, **not tested here** |
| Video | `--video veo` | `KATHAREEL_VEO_MODEL` (default `veo-3.1-fast-generate-001`); `GOOGLE_API_KEY`, or Vertex (`GOOGLE_GENAI_USE_ENTERPRISE=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`); optional `KATHAREEL_VEO_OUTPUT_GCS_URI` | Adapter included, **not tested here** |
| Voice | `--tts sarvam` | `SARVAM_API_KEY`, `KATHAREEL_SARVAM_MODEL` (default `bulbul:v3`), `KATHAREEL_SARVAM_SPEAKER` (default `shubh`) | Adapter included, **not tested here** |
| Voice (demo) | `--tts edge` | `KATHAREEL_TTS_VOICE` or `style.narrator_voice` | Used in the demo; demo-only licence |
| Assembly | always local | FFmpeg + FFprobe | Used in the demo |

Production-style command (test one low-cost episode first):

```bash
python -m kathareel run examples/lion_and_hare.hi.json \
  --out runs/production \
  --planner gemini \
  --art-provider gemini --art-dir examples/lion_and_hare/art \
  --video veo \
  --tts sarvam \
  --max-attempts 2
```

To use another provider (Kling, Seedance, Runway, ElevenLabs), add the small
provider methods in `providers/art.py`, `providers/video.py` or
`providers/tts.py`. Return the existing `ArtResult`, `VideoResult` or
`TTSResult` dataclass. The orchestrator, QC, assembly and cost reports do not
change.

## Other commands

```bash
# Cost scenarios: 11 shots × 8 s, 85 s episode, 20% regeneration buffer, 12 min review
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

`--resume` reads provider choices from the saved `state.json` when a flag is
omitted. You do not need to repeat them.

## Input format

A script JSON has a title, a language and the written script.
The markup is small: `[SCENE: title]` headers, one line per shot beat, and
optional cast, location and style hints.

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

See [`examples/lion_and_hare.hi.json`](examples/lion_and_hare.hi.json) for the
complete input.

- **With `--planner gemini`:** cast, locations and `[SCENE: ...]` headers are
  optional. The model can propose them.
- **With `--planner local`:** cast and location hints are strongly
  recommended. Lines are kept word for word as narration. A scene title that
  names a location (for example “कुएँ की परछाई”) gives that location to the
  whole scene. A prose script without scene headers is split at sentence
  boundaries into scenes of three shots. Pronouns alone can miss a character in
  local mode. Use names, or switch to the Gemini planner for free-form scripts.

## Output files

A run folder (`runs/demo` for the included demo) contains:

| File | What it is |
| --- | --- |
| `final.mp4` | 1080×1920, 30 fps, H.264/AAC final episode |
| `state.json` | Full resumable state: plan, prompts, QC history, voice, timeline, costs, timings |
| `plan.json`, `bible.json`, `input.json` | Planning and continuity artifacts |
| `keyframes/sNN.png` | Supplied or generated keyframes |
| `shots/sNN.mp4` | Raw shot clips before conforming |
| `voice/sNN.mp3`, `voice/sNN.wav`, `voice_assets.json`, `timeline.json` | Per-shot voice and measured timing |
| `subtitles.ass` | Title card, end card, subtitles and top brand (UTF-8 ASS, shaped by libass) |
| `review_report.md` | Review checklist, story bible, shot sheet, QC log, voice notes |
| `contact_sheet.jpg` | Shot thumbnails with QC status and durations |
| `cost_report.md`, `cost_report.json` | Measured ledger, runtime and production estimates |
| `cards/`, `build/`, `fonts/` | Intermediate backgrounds, conformed segments, mixes and fonts |

## Cost and time

Full method, sensitivity notes and scenarios are in
[`docs/cost-and-time.md`](docs/cost-and-time.md).

Headline for an 85-second episode (11 shots × 8 s, 20% retry buffer, 12 min
review at $15/h):

| Scenario | API / episode | All-in / episode | All-in per finished minute |
| --- | ---: | ---: | ---: |
| Offline demo (this repo) | $0.00 | $0.00 | $0.00 |
| Lean production | $11.07 | $14.07 | $9.86 |
| Lean at video-only rate | $8.96 | $11.96 | $8.38 |
| Premium | $42.75 | $45.75 | $32.04 |

The production rows use this demo's length (85.67 s) and narration size
(678 characters), 8 s per shot, a 20% regeneration buffer and 12 min of review
at $15/h. The demo row has no retry buffer and no review cost.

## Project layout

```
├── README.md
├── pyproject.toml
├── requirements.txt
├── .env.example
├── assets/fonts/                 Noto Devanagari fonts (SIL OFL 1.1) + licence
├── demo/                         deliverable video and contact sheet
├── docs/
│   ├── research.md               Phase 1 research, tool review, architecture
│   └── cost-and-time.md          cost and time method and results
├── examples/
│   ├── lion_and_hare.hi.json     demo script input
│   └── lion_and_hare/art/        s01.jpg … s11.jpg + ref_sheet.jpg
├── runs/demo/                    complete sample run artifacts
├── scripts/run_demo.sh
├── src/kathareel/                harness package
└── tests/                        14 fast tests
```

## Honest status and limitations

**Verified here**

- The offline demo ran end to end in this workspace: 11 shots, 5 scenes, an
  85.67 s vertical MP4 with audio (see `runs/demo/`).
- 14 tests pass. They cover planning, prompt anchors, QC failures,
  QC → regenerate → pass with feedback, review gate + resume, cost model and
  subtitle chunking.
- Sample frames were checked for Hindi shaping, card layout, subtitles and
  placeholder labels. Audio was checked for non-silence and loudness.

**Not verified here**

- Live calls to Gemini, Nano Banana, Veo 3.1 and Sarvam. This workspace has no
  API keys. The adapters follow current official request shapes, but test them
  on one real episode before production use.
- Edge TTS quality by listening. Only duration, loudness and timeline sync
  were checked.
- Real device playback and platform upload or safe-zone behaviour.

**Not included**

- Lip-sync, music generation, a web UI, a queue or parallel workers, user
  accounts, dubs of a finished cut in more languages, SRT export.
- The demo's 11 illustrations were generated separately from one character
  reference sheet and are supplied in `examples/lion_and_hare/art/`. The local
  video provider animates them. Use `--art-provider gemini --video veo` for
  generated keyframes and motion.

## Assets and licences

- **Story:** *The Lion and the Hare* from the Panchatantra (Sanskrit, public
  domain; Arthur W. Ryder translation, 1925, public domain). The Hindi script is
  an original short adaptation written for this demo.
- **Illustrations:** generated for this demo from one character reference sheet
  and included for offline reproduction. Check the terms of the image model you
  use for your own production art.
- **Fonts:** Noto Sans Devanagari and Noto Serif Devanagari, Copyright 2022 The
  Noto Project Authors, SIL Open Font License 1.1. See
  [`assets/fonts/OFL.txt`](assets/fonts/OFL.txt).
- **Code:** original project code in this repository; no warranty. Third-party
  model and API terms apply when you enable paid providers.
