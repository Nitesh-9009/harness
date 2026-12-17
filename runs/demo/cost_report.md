# Cost and time report — बुद्धि का फल

Generated 2026-12-17T20:00:41 · list prices checked 2026-12-17 · run `20261217-195346-7e796b`

## 1. Measured run

| Metric | Value |
| --- | ---: |
| Final video duration | 85.67 s (1.43 min) |
| Shots / scenes | 11 / 5 |
| QC regeneration attempts (beyond first try) | 0 |
| Spoken characters (narration) | 678 |
| Voice audio duration | 73.73 s |
| **Total API cost** | **$0.0000** |
| **Cost per finished minute** | **$0.00** |
| **Measured harness runtime** | **254.9 s (4.25 min)** |
| **Runtime per finished minute** | **178.5 s (2.98 min)** |

> This offline demo uses supplied art, local FFmpeg motion, the local planner and the Edge demo voice, so the measured API bill is $0.00. Edge TTS is not licensed for production use. Production cost estimates are in section 3.

## 2. Measured breakdown

| Stage | Provider | Units | Cost (USD) | Wall time (s) | Notes |
| --- | --- | ---: | ---: | ---: | --- |
| assembly | — | — | $0.0000 | 120.44 | |
| keyframes | local-art | — | $0.0000 | 0.00 | |
| planning | local-heuristic | — | $0.0000 | 0.00 | |
| reporting | — | — | $0.0000 | 0.01 | |
| shot_generation | — | — | $0.0000 | 117.85 | |
| story_bible | — | — | $0.0000 | 0.00 | |
| video | local-stills-ffmpeg | — | $0.0000 | 0.00 | |
| voice | edge-tts | — | $0.0000 | 16.60 | |

Stage wall time is the sum of provider/FFmpeg call durations logged by the harness. It excludes human review, installing dependencies, and writing this report (under one second). Human review is covered in section 3.

## 3. Production estimates for one finished episode

| Scenario | API / episode | Review / episode | Total / episode | API per finished min | All-in per finished min |
| --- | ---: | ---: | ---: | ---: | ---: |
| Demo / offline | $0.00 | $0.00 | $0.00 | $0.00 | $0.00 |
| Lean production | $11.07 | $3.00 | $14.07 | $7.75 | $9.86 |
| Lean, no review cost | $11.07 | $0.00 | $11.07 | $7.75 | $7.75 |
| Lean at video-only rate | $8.96 | $3.00 | $11.96 | $6.28 | $8.38 |
| Premium | $42.75 | $3.00 | $45.75 | $29.94 | $32.04 |

Per-episode line items (USD):

| Scenario | Planning | Keyframes | Video | Voice | Review |
| --- | ---: | ---: | ---: | ---: | ---: |
| Demo / offline | $0.000 | $0.000 | $0.00 | $0.000 | $0.00 |
| Lean production | $0.012 | $0.484 | $10.56 | $0.015 | $3.00 |
| Lean, no review cost | $0.012 | $0.484 | $10.56 | $0.015 | $0.00 |
| Lean at video-only rate | $0.012 | $0.484 | $8.45 | $0.015 | $3.00 |
| Premium | $0.012 | $0.484 | $42.24 | $0.015 | $3.00 |

Assumptions:

- List prices checked 2026-12-17; FX assumption INR 90 = USD 1.
- 11 shots x 8.0 s, 85.7 s finished episode, 678 spoken characters.
- Regeneration buffer 20% on keyframes and video for the production rows; the offline demo row has none.
- Human review: 12 min at USD 15/hour = $3.00 per episode where included. The API-only and no-review rows exclude it.
- Keyframes = one character sheet + one keyframe per shot, with the regeneration buffer.
- Video = shots x 8 s x per-second list price, with the regeneration buffer. Veo's audio-included list rate is used for Lean and Premium because generated audio is discarded in favour of regional TTS; if your project can disable audio, the video-only row applies.
- Not included: storage/egress, music licensing, paid stock assets, project management, and human review except where shown. Assembly compute is treated as $0 because it runs locally.
- Gemini 3.8 Flash list prices are promotional through 31 Dec 2026 and double on 1 Jan 2027; planning is a small share of total cost either way.
