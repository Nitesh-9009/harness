# Cost and time per finished minute

All figures below are for one finished vertical episode of **85.67 seconds (1.43 minutes)** with **11 shots**, **5 scenes**, **678 spoken Hindi characters**, and **73.73 seconds of voice audio** — the measured output of `runs/demo/final.mp4`. List prices were checked on **17 December 2026** and live in `src/kathareel/config.py`. FX assumption: **₹90 = US$1**. Review rate: **US$15/hour**.

> **Short answer.** In offline demo mode the measured cash cost is **$0.00 per finished minute**. In the recommended lean production stack (Gemini planner + Nano Banana keyframes + Veo 3.1 Fast + Sarvam voice), one episode costs about **$11.07 in API fees**, or **$9.86 per finished minute all-in** with 12 minutes of human review ($14.07 per episode). Video generation is 95% of that API bill. The measured harness runtime was **178.5 seconds (2.98 minutes) per finished minute** on this laptop CPU, dominated by local FFmpeg assembly.

---

## 1. Measured demo run

Source: `runs/demo/cost_report.md` and `runs/demo/state.json`, run `20261217-195346-7e796b`.

| Metric | Measured value |
| --- | ---: |
| Final video duration | 85.67 s (1.428 min) |
| Timeline duration | 85.73 s (title 2.4 s + 11 shots + end card 3.0 s) |
| Voice audio | 73.73 s across 11 clips |
| Shots / scenes | 11 / 5 |
| QC results | 11/11 PASS, score 1.00 |
| Regeneration attempts beyond first try | 0 |
| **Total API cost** | **$0.0000** |
| **Cost per finished minute** | **$0.00** |
| **Harness runtime** | **254.9 s (4.25 min)** |
| **Runtime per finished minute** | **178.5 s (2.98 min)** |

### Where the measured runtime went

| Stage | Provider | Wall time | Share |
| --- | --- | ---: | ---: |
| Shot generation (keyframe lookup + Ken Burns clip + FFprobe + QC) | `local-art`, `local-stills-ffmpeg` | 117.85 s | 46% |
| Assembly (2 cards, 11 conforms, ASS burn-in, voice mix, final encode, contact sheet) | FFmpeg / libass | 120.44 s | 47% |
| Voice | Edge TTS (11 clips) | 16.60 s | 7% |
| Planning + story bible + reporting | local | < 0.1 s | < 1% |
| **Total** | | **254.9 s** | **100%** |

This was measured on the development laptop's CPU with FFmpeg 8.1. Local motion rendering re-encodes about 115 seconds of 1080×1920 video twice (per-shot conform at ultrafast, then one final join at veryfast), so CPU speed and core count move this number. A faster machine or a GPU encoder will shorten assembly; it is not a model cost.

**Not in the $0.00:** the 11 demo illustrations were made outside the harness with an image model from one character reference sheet. At the Nano Banana 3 list price ($0.0336 per 1K image), 12 images (one sheet + 11 shots) would list at about **$0.40**. Edge TTS has no API fee but is an unofficial, demo-only voice path and is not licensed for commercial release.

---

## 2. Production cost per episode

Scenario definition (`Lean production`): Gemini 3.8 Flash planner, one character sheet plus one keyframe per shot with Nano Banana 3, eleven 8-second Veo 3.1 Fast clips, Sarvam Bulbul V4 Flash voice, and 12 minutes of human review at $15/hour. A **20% regeneration buffer** is applied to keyframes and video.

| Line item | Calculation | USD / episode |
| --- | --- | ---: |
| Planning | 4,000 input + 2,500 output tokens on Gemini 3.8 Flash ($0.75 / $3.75 per million) | $0.012 |
| Keyframes | (11 shots + 1 sheet) × 1.20 × $0.0336 | $0.484 |
| Video | 11 shots × 8 s × 1.20 × $0.10/s (Veo 3.1 Fast, audio included and discarded) | $10.560 |
| Voice | 678 chars ÷ 1,000 × ₹2.00 ÷ 90 | $0.015 |
| **API subtotal** | | **$11.07** |
| Human review | 12 min ÷ 60 × $15/hour | $3.00 |
| **All-in total** | | **$14.07** |

At the assumed exchange rate, the lean API subtotal is about **₹996 per episode** (₹698 per finished minute), and all-in is about **₹1,266 per episode (₹887 per finished minute)**.

---

## 3. Cost per finished minute

| Scenario | API / episode | Review / episode | Total / episode | API per finished min | All-in per finished min | All-in ₹ / finished min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Demo / offline (measured) | $0.00 | $0.00 | $0.00 | $0.00 | $0.00 | ₹0 |
| **Lean production** | **$11.07** | **$3.00** | **$14.07** | **$7.75** | **$9.86** | **₹887** |
| Lean, no review cost | $11.07 | $0.00 | $11.07 | $7.75 | $7.75 | ₹698 |
| Lean at video-only rate | $8.96 | $3.00 | $11.96 | $6.28 | $8.38 | ₹754 |
| Premium (Veo 3.1 standard, $0.40/s) | $42.75 | $3.00 | $45.75 | $29.94 | $32.04 | ₹2,884 |

Per-episode line items (USD):

| Scenario | Planning | Keyframes | Video | Voice | Review |
| --- | ---: | ---: | ---: | ---: | ---: |
| Demo / offline | $0.000 | $0.000 | $0.00 | $0.000 | $0.00 |
| Lean production | $0.012 | $0.484 | $10.56 | $0.015 | $3.00 |
| Lean, no review cost | $0.012 | $0.484 | $10.56 | $0.015 | $0.00 |
| Lean at video-only rate | $0.012 | $0.484 | $8.45 | $0.015 | $3.00 |
| Premium | $0.012 | $0.484 | $42.24 | $0.015 | $3.00 |

The `estimate --all-defaults` command uses a slightly different baseline (85.0 s, 650 characters), so it prints $9.93 for lean all-in. That difference is purely the denominator and voice length; the table above uses this demo's measured length and narration size so it matches `runs/demo/cost_report.md`.

### Sensitivity

| Change from Lean production | API / episode | Total / episode | All-in / finished min |
| --- | ---: | ---: | ---: |
| No retries (0% buffer) | $9.23 | $12.23 | $8.57 |
| **20% buffer (base case)** | **$11.07** | **$14.07** | **$9.86** |
| 40% buffer (harder shots, more re-rolls) | $12.91 | $15.91 | $11.14 |
| Veo project can disable generated audio ($0.08/s instead of $0.10/s) | $8.96 | $11.96 | $8.38 |
| Veo 3.1 standard instead of Fast | $42.75 | $45.75 | $32.04 |

What moves the number:

1. **Video seconds dominate.** Each extra second of finished video costs about $1.01 in Veo 3.1 Fast list fees with the 20% buffer ($0.12/s without buffer). The 8-second pacing and 11-shot plan keep that bounded. A 60-second cut with 8 shots would cost about $7.68 in video fees (~$8.07 API, $11.07 all-in with review); a 15-shot plan would cost $14.40 in video fees alone.
2. **Regeneration buffer is the second lever.** Going from 20% to 40% adds $1.84 per episode. Good keyframes, locked character sheets and the QC feedback loop are what keep this near 20%; the offline demo's 0/11 retries shows the loop passes clean inputs, but real Veo output will sometimes fail.
3. **Review is a fixed per-episode cost.** 12 minutes at $15/hour is $3.00 whether the episode is 60 or 90 seconds, so it weighs more on shorter cuts. A 60-second cut with 8 shots and the same 12-minute review would be about $11.07 all-in per minute, versus $9.86 at 85.7 seconds.
4. **Planner and voice are rounding errors.** Even if Gemini 3.8 Flash doubles after 31 Dec 2026 (promotional pricing through that date), planning rises from about $0.012 to $0.025 per episode. Sarvam V4 Flash voice is under 2 cents.
5. **Not included:** music licensing or generation, stock assets, storage/egress, project-management tools, taxes, script writing, subtitles in other languages, and human rework beyond the 12-minute review. Failed generations beyond the 20% buffer are not included either.

Reproduce or change any assumption:

```bash
python -m kathareel estimate --all-defaults
python -m kathareel estimate --name "My mix" --shots 11 --shot-seconds 8 --duration 85.67 \
  --chars 678 --retries 0.2 --video-model veo-3.1-fast --tts sarvam-v4-flash
python -m kathareel estimate --video-model veo-3.1-fast-video-only --retries 0.2 --duration 85.67 --chars 678
```

`--video-model` accepts `local`, `veo-3.1-fast`, `veo-3.1-fast-video-only`, `veo-3.1`, `veo-3.1-video-only`, `gen-4.5` and `gen-4-turbo`.

---

## 4. Time per finished minute

### Measured: offline demo

| Metric | Measured |
| --- | ---: |
| Episode length | 85.67 s |
| Harness wall time | 254.9 s (4.25 min) |
| **Harness time per finished minute** | **178.5 s (2.98 min)** |
| Shot generation per shot (11 shots) | 7.3–16.7 s, mean 10.7 s |
| Voice per clip (11 clips) | 1.2–3.3 s, mean 1.5 s |
| Assembly | 120.4 s |

The harness as shipped runs shots **sequentially**. Assembly was already sped up once during this build (from 196.5 s in the smoke run to 120.4 s) by using faster intermediate and final x264 presets.

### Planning estimate: lean production run (not measured here)

These are estimates for the same 11-shot episode using paid providers; this workspace has no API keys, so they were not timed.

| Stage | Estimate | Basis |
| --- | --- | --- |
| Gemini planning + story bible | 15–60 s | one 4–6.5k-token structured call |
| Keyframes (12 images) | 1–4 min sequential; ~30–90 s with 4 concurrent | 5–20 s per image request |
| Veo 3.1 Fast (11 clips, 13.2 with 20% retries) | **15–40 min sequential**; ~4–10 min with 4 concurrent | 60–180 s per 8 s clip including polling |
| Sarvam voice (11 clips) | 20–60 s | 2–5 s network round trip per clip |
| QC (FFprobe + checks) | < 10 s | local, already measured within shot generation |
| Assembly on this laptop | ~2 min | measured 120.4 s |
| Reports | < 1 s | measured |
| **Machine wall time, sequential prototype** | **~20–47 min** | ~14–33 min per finished minute |
| **With parallel shot workers (not yet built)** | **~8–17 min** | ~6–12 min per finished minute |
| Human review (assumed) | 12 min | checklist + watch-through at `--review-gate` |
| Script writing (excluded) | 30–90 min | depends on source and writer |

**What this means for throughput:** a single reviewer can comfortably take 3–5 episodes an hour through the review gate once generation is done. The practical bottleneck for a small studio is not editing time but (a) Veo latency and cost per re-roll, and (b) writing and sourcing accurate scripts in each regional language. The four sequential-generation pieces to add before scaling are parallel shot workers, provider-side webhook/polling instead of fixed sleeps, a reusable character-sheet cache per series, and a review UI on top of `state.json`.

---

## 5. Price sources

Prices are list prices checked on 17 December 2026 and should be re-checked before budgeting:

- Google Cloud Vertex / Gemini pricing (Veo 3.1 Fast, Veo 3.1): <https://cloud.google.com/model-garden/pricing>
- Gemini API pricing (Gemini 3.8 Flash, Nano Banana image generation): <https://ai.google.dev/gemini-api/docs/pricing>
- Sarvam AI API pricing (Bulbul V3, V4 Flash): <https://www.sarvam.ai/api-pricing>
- Runway API pricing (Gen-4.5, Gen-4 Turbo, listed in `config.py` but not used in the headline scenario): <https://dev.runwayml.com/pricing>

The full tool comparison and architecture rationale is in [`research.md`](research.md). The measured output for the demo is in [`../runs/demo/cost_report.md`](../runs/demo/cost_report.md).
