# Phase 1 research: an AI-native harness for Indian regional-language microdramas

**Prepared:** 17 December 2026

**Scope:** vertical 9:16, 60–90 second episodes from scriptures and mythology,
historical biographies, and public-domain folk tales and classics.

**Companion documents:**

- [`cost-and-time.md`](cost-and-time.md) — measured demo numbers and
  production estimates
- [`../README.md`](../README.md) — how to run the prototype

---

## TL;DR — recommendation

Build a **deterministic, checkpointed pipeline with one bounded creative step**
(shot QC → regenerate with feedback). Do not build a free-roaming agent.
Use a planner model for the adaptive work: scene breakdown, cast and location
extraction, visual actions. Use plain code for everything that must be
reproducible: prompt building, timing, QC checks, voice alignment, subtitles,
assembly and cost tracking.

### Recommended stack

| Layer | MVP pick (December 2026) | Why |
| --- | --- | --- |
| Script planning | **Gemini 3.8 Flash** with strict JSON and checks | Low cost (about $0.012 per episode), long context for source text, good multilingual output |
| Character and style consistency | **Story bible + character sheet + per-shot keyframes + fixed seeds** | Consistency is a data problem before it is a model problem |
| Keyframes | **Nano Banana 3** (1K, 9:16) | About $0.034 per image; image references keep the cast on-model |
| Video clips | **Veo 3.1 Fast**, 8 s, 9:16, image-to-video | Native vertical, image conditioning, simple API, fixed $0.10/s |
| Voice | **Sarvam Bulbul V4 Flash** (or V3 for more named speakers) | 11 Indic languages, native-script pronunciation, about ₹2 per 1,000 characters |
| Lip-sync | **None by default**; narrator-led voiceover | Avoids cost, artefacts and language risk on every shot |
| Assembly | **FFmpeg + libass**, local | Correct Indic text shaping, subtitles, cards, loudness, zero API cost |
| Orchestration | Plain Python pipeline + JSON state + bounded QC loop (this repo) | Auditable, cheap to retry, easy to track cost |

### Cheaper alternatives

| Layer | Cheaper or alternative option |
| --- | --- |
| Script planning | Local rule-based planner in this repo for zero-key runs; any strong text model through one adapter |
| Consistency | LTX Studio Elements or LoRA character training for a recurring series |
| Keyframes | Supplied illustrations or storyboard placeholders in local mode |
| Video clips | Kling or Seedance for longer takes; Runway Gen-4.5; local Ken Burns motion for drafts |
| Voice | ElevenLabs for expressive or cloned voices; Edge TTS for demos only (not licensed for production) |
| Lip-sync | sync.so `lipsync-2` only for hero talking close-ups |
| Assembly | Remotion or a cloud render farm at larger scale |
| Orchestration | LangGraph when human gates, fan-out and durable multi-episode runs matter |

### Cost headline

One 85-second episode: 11 shots × 8 s, 20% regeneration buffer, 12 minutes of
human review at $15/hour.

| Path | API cost / episode | All-in / episode | All-in per finished minute |
| --- | ---: | ---: | ---: |
| Offline demo in this repo | $0.00 | $0.00 | $0.00 |
| Lean production (Veo 3.1 Fast at $0.10/s) | $11.07 | $14.07 | **$9.93** |
| Lean at a video-only rate ($0.08/s) | $8.96 | $11.96 | $8.44 |
| Premium (Veo 3.1 standard at $0.40/s) | $42.75 | $45.75 | $32.29 |

Video generation is the largest cost. Human review is second. TTS and
planning are rounding errors at this volume.
Details, formulas and assumptions are in
[`cost-and-time.md`](cost-and-time.md).

---

## 1. The video development lifecycle, and what AI changes

| Stage | Traditional route | What AI changes | What still needs a human |
| --- | --- | --- | --- |
| 1. Source and rights | Commission or license a story; clear rights | AI can search, summarise and compare versions, but cannot decide rights | Confirm public-domain status, translation licence, attribution, sensitivity |
| 2. Adaptation and script | Writer drafts, editor revises, research checks facts | A language model drafts a 90 s script and variants quickly | Final wording, moral framing, historical or scriptural accuracy |
| 3. Scene breakdown and shot list | Director and first AD break down the script by hand | A model turns a script into scenes, shots, cast, locations, camera notes and visual actions in seconds | Approve or edit the breakdown; catch invented details |
| 4. Story bible and continuity | Lookbooks, character sheets, costume notes | Image models make character sheets and keyframes; structured bibles feed every prompt | Lock cast design, palette and tone before volume generation |
| 5. Previz and storyboard | Storyboard artist draws frames | Text-to-image keyframes give a 9:16 storyboard in minutes; Elements or LoRA tools hold identity | Choose which shots read clearly at phone size |
| 6. Casting and voice | Voice artists, recording, direction | Indic TTS gives natural native-script narration at very low cost; cloning gives a series voice | Pronunciation of names, pace, tone, voice licence |
| 7. Production and shooting | Crew, actors, locations, equipment | Image-to-video animates keyframes; modern models make 8–30 s takes with native audio | Direct motion, fix artefacts, decide when a shot is good enough |
| 8. Continuity and QC | Script supervisor, retakes | Automatic checks catch missing assets, wrong aspect ratio, short clips, dropped characters, invented numbers | Final taste, cultural and theological review |
| 9. Post-production | Editor, colourist, sound designer, subtitle house | Auto-timing, TTS, subtitle layout, loudness and assembly are scriptable | Mix judgement, music choice, subtitle reading speed |
| 10. Delivery and review | Exports, client review, revisions | Review packs and contact sheets are generated; edits target one shot instead of a full re-render | Publish approval, platform compliance, analytics |

In this repo, the stages map to harness parts like this:

| Lifecycle stage | Harness part |
| --- | --- |
| 1–2. Source and script | Input JSON records source title, URL and licence. The script is the main input and is kept human-written |
| 3. Scene breakdown | `Planner` (Gemini or local heuristic) → `Plan` |
| 4. Story bible | `StoryBible`, `compile_shot_prompt` |
| 5. Keyframes | Art provider |
| 6. Voice | Voice provider and per-line duration measurement |
| 7. Production | Video provider and QC loop |
| 8. QC | `qc.py`, retry budget, review flags |
| 9. Post-production | `assembly.py` (cards, ASS, mix, mux) |
| 10. Delivery | `reporting.py`, `state.json` resume |

**Implication:** AI lowers the cost of drafting and asset creation, but it
moves the bottleneck to **continuity, verification and review**. The harness
should make those cheap and explicit.

---

## 2. Existing tools (checked December 2026)

### 2.1 Video models

| Model family | Output and control | Price signal | Fit for this segment |
| --- | --- | --- | --- |
| **Google Veo 3.1 / 3.1 Fast / Lite** | 4, 6 or 8 s clips; 9:16 and 16:9; 720p to 4K; 24 fps; text- and image-to-video; up to 3 reference images on 3.1; generated audio always on for 3.1 in the Gemini API | Veo 3.1 **$0.40/s** with audio, $0.20/s video-only; Fast **$0.10/s** 720p with audio, $0.12/s 1080p; video-only Fast **$0.08/s** at 720p; Lite from $0.05/s | **Best MVP default.** Native vertical, image conditioning, simple API. The 8 s ceiling means 10–12 shots per 85 s episode. Generated audio is discarded because regional TTS is better and far cheaper |
| **Kling 4.0 / 4.0 Flash** | Kling 4.0: 3–30 s, 720p to 4K, HDR, up to 10 keyframes, 15 references, 9:16, Hindi among audio languages. Flash: 3–20 s, 720p | Official API uses units: Kling 4.0 **1.0 unit/s at 720p**, 1.5 at 1080p, 3.5 at 4K; Flash 0.6 unit/s at 720p. The unit-to-dollar rate is not on the public table. Via Runway Dev: Kling 4.0 1080p about **$0.235/s**, Flash about **$0.094/s** | Strong when a continuous 15–30 s scene matters more than shot count, or when a take needs many references. Hard to budget from the official unit table |
| **ByteDance Seedance 2.5 / 2.0** | Seedance 2.5: up to 30 s, reference images, video and audio, 480p to 4K, 9:16. Seedance 2.0: 2–15 s reference generation | BytePlus and Volcengine price in model tokens and per-resolution seconds; hard to compare without their calculator. Runway Dev lists Seedance 2.5 1080p at **$0.68/s** | Best for reference-heavy long takes; more expensive at the top tier and harder to integrate than Veo Fast |
| **Runway Gen-4.5 / Gen-4 Turbo / Act-Two** | Gen-4.5: text- and image-to-video, portrait such as 720×1280; Turbo and Act-Two support portrait; Runway Dev also resells other models | **Gen-4.5 $0.12/s**, **Gen-4 Turbo $0.05/s**, **Act-Two $0.05/s** | Good value alternative and one marketplace for Veo, Kling and Seedance. Strong for performance shots; not the cheapest first choice |
| **LTX-2.5 (model and API)** | Up to 20 s per request, 720×1280 and 1080×1920, text, image and audio-to-video with audio | LTX API: **$0.09/s** Fast 720p, **$0.13/s** Fast 1080p; Pro $0.12/s and $0.17/s | Useful as a cheap B-roll or animatic engine. The Studio below is stronger for end-to-end storyboarding |

**Reading the prices:** list prices change often and marketplaces add
markups. Runway Dev, for example, sells Veo 3.1 Fast with audio at
$0.15/s, above Google's direct $0.10/s. For production, call the vendor
directly where possible and keep a price book. This repo keeps one in
`config.py`.

### 2.2 Script-to-film platforms

| Platform | What it does well | Limits for this segment | Price signal |
| --- | --- | --- | --- |
| **LTX Studio** | Script → scenes and shots storyboard; automatic **Elements** for characters, objects and locations; AI Movie Maker for connected multi-shot scenes, recurring characters trained as LoRAs, synchronized dialogue; API supports image-to-video and Retake | Fast for storyboards and pitches; less control over source-faithful Indic narration, custom QC and cost caps; output style may feel platform-native | Studio Free; Lite from about $15/month (promo) with 8,000 credits; API per second (LTX-2.5 Fast from $0.09/s) |
| **invideo** | Paste a script, choose media, get voiceover, subtitles and music; Agent Two builds an editable timeline; MCP and API access | Built around prompt-to-video and stock mix; character continuity across a recurring regional series is not its main promise; seat and credit pricing is hard to forecast per finished minute | Starter $20/seat/month (400 credits), Plus $60 (2,000 credits); annual discounts drop Starter to about $10 |
| **HeyGen** | Avatar-led presenter videos, video agents, dubbing in 175+ languages, lip-sync, digital twins; strong API | Presenter format, not mytho-drama cinematography; avatar cost is high next to a narrated illustrated episode; limited control of story visuals | Third-party checks put Avatar III near $1.00/min, Avatar IV/V up to $7.20/min, Video Agent about $5.82/min; Creator plan $29/month for 600 credits |

**Verdict:** use these platforms as **benchmarks and narrow tools**, not as
the core production system. LTX Studio is a good storyboard reference and a
fallback for previz. invideo is a useful benchmark for “script in, video out”
user experience. HeyGen is a strong add-on for dubbed trailers, presenter
intros or lip-synced promotional cutdowns, not for the episode itself.

### 2.3 Indic voice and lip-sync

| Option | Indic coverage | Price signal | Notes |
| --- | --- | --- | --- |
| **Sarvam Bulbul V4 Flash / V3** | 11 languages: Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil, Telugu, Indian English; code-mixed text; V3 has 30+ named speakers, V4 Flash has 200+ persona voices | **₹2.00 per 1,000 characters** (V4 Flash), ₹3.00 for V3. At ₹90/USD that is about $0.022 per 1,000 characters. An 85 s episode (about 650 characters) costs about **$0.014** | **Production default.** Native-script input, pace, pitch and loudness controls. REST accepts up to 2,500 characters per request |
| **ElevenLabs Eleven v3 / v4 Turbo** | v3 and v4 cover 14 Indian languages; Flash/Turbo v2.5 mainly Hindi and Tamil | **$0.08 per 1,000 characters** (v3), **$0.04** (v4 Turbo) | Best for expressive or cloned voices and cross-language brand consistency; 2–4× Sarvam per character. Use for hero lines or a series narrator |
| **Google Cloud TTS / Azure** | Google covers about 15 Indian languages (some preview); Azure about 13 | Usage-based, varies by voice tier | Good if you already use Google Cloud; less specialised for Indic code-mixing than Sarvam |
| **Open weights: AI4Bharat IndicF5 / Indic Parler-TTS, Bhashini** | IndicF5 about 11 languages, Indic Parler about 20; Bhashini's IIT Madras TTS lists all 22 scheduled languages | Self-host compute, or government and proof-of-concept terms for Bhashini | Good for data residency, offline use and very high volume; needs GPU operations and quality checks |
| **Edge TTS (`edge-tts`)** | Many locales, including Hindi (Madhur, Swara) | $0 | **Unofficial client for Microsoft Edge read-aloud. No commercial licence. Used in this repo only so the demo runs with zero keys; never ship it in production** |
| **sync.so (`lipsync-2`, `sync-3`)** | Language-agnostic lip-sync; Hindi is supported | **$0.04–$0.05/s** (lipsync-2), **$0.107–$0.133/s** (sync-3); plans from $5/month | Best-in-class lip-sync for talking close-ups. An 85 s episode would cost about $3.40–$4.25 (lipsync-2) or $9–$11 (sync-3), so use it only for selected shots |
| **HeyGen translation and lip-sync** | 175+ languages for translation; Indian languages included | Third-party check: about $0.57/min audio-only, $1.50/min precision lip-sync | Convenient for dubbing a finished episode; not a substitute for native-script voice acting |
| **Open-source lip-sync (Wav2Lip, LatentSync)** | Language-agnostic, image or video driven | Compute only | Cheap at volume, but adds GPU operations and artefact risk. Not needed for a narrator-led format |

**Recommendation:** keep the first format **narrator-led**, with character
illustrations and subtle motion. It uses the strength of Indic TTS and avoids
lip-sync on every shot. Add `sync.so lipsync-2` only for a hero close-up if
testing shows viewers need talking mouths.

### 2.4 Keyframes and images

Consistency needs a reference image, not only a text prompt.
Google's **Nano Banana 3** (`gemini-nano-banana-3`) is listed at **$0.0336 per
1K image**, $0.0504 at 2K and $0.113 at 4K.
The harness budgets one character sheet and one 1K keyframe per shot, plus the
regeneration buffer: about **$0.48 per episode** for 11 shots.
Veo 3.1 then animates each keyframe with image-to-video and optional reference
images.

---

## 3. Orchestration: plain pipeline vs LangGraph vs agent loop

| Criterion | Plain pipeline (chosen) | LangGraph | Agent loop (Cline-style) |
| --- | --- | --- | --- |
| Core idea | Fixed stages as functions over typed state; one explicit loop for QC | Graph of nodes and shared state with conditional edges; durable checkpoints, streaming, human-in-the-loop interrupts | Model chooses the next tool call in a loop until it declares completion |
| Cost predictability | **High.** Every provider call is in code; budgets and retry caps can be enforced | High, if nodes stay deterministic; model-driven routers add variance | **Low.** The model decides how many calls to make. Loop detection and hard budgets are essential |
| Repeatability and debugging | **High.** JSON artifacts per stage, fixed prompts and seeds, easy to test | High; checkpoints help, but graph wiring is another layer | Medium to low for production media; the chat history is the state and can drift |
| Human review | Explicit `--review-gate` stop; edit JSON and resume | First-class interrupt and resume | Approval policy per tool call; good for chat, awkward for a batch gate |
| Parallelism and scale | Add a queue or thread pool around shots; state file needs locking | Strong: fan-out nodes, retries, durable execution across restarts | Possible with sub-agents, but harder to bound |
| Best fit | **A known, short, linear workflow with one retry loop** | Multi-episode series, parallel shot workers, approvals, long jobs | Coding agents, open research, tool-heavy tasks with no fixed path |

Cline's SDK, for reference, runs `run()/continue() → model request → tool
calls → tool results → repeat until complete`. Tools can need approval or be
disabled by policy.

**Decision:** ship the **plain pipeline** first. It is the smallest system
that meets every Phase 2 requirement. Its state file already has the seams for
a later LangGraph move: `plan`, `bible`, `qc_complete`, `voiced`, `assembled`,
`complete`.

Move to LangGraph when at least two of these are true:

- More than one episode is in flight per worker.
- Human approval happens in a UI.
- Shots run on parallel workers.
- Runs must survive a worker restart.

Do **not** use a free-roaming agent loop for per-shot production. Creative
tool choice helps a coding assistant, but a microdrama budget needs fixed
call counts.

---

## 4. Key challenges and how this harness handles them

### 4.1 Character consistency

**Problem:** image and video models drift in face, body, wardrobe, age and
palette between shots. Mythology and history series need the same character
to be recognisable in every shot.

**Mitigations in this repo:**

1. A **story bible** holds one canonical visual description per character and
   location.
2. Every shot prompt is **built** from the bible. A character cannot drop out
   quietly, and QC fails if an anchor is missing.
3. The production art path uses one **character sheet** as a reference image
   for every keyframe.
4. Keyframe → video (image-to-video) keeps the approved look inside each clip.
5. Retries carry explicit feedback and a fixed seed.

**Next:** check face or embedding similarity (ArcFace or a vision judge) on
cropped characters. Add LoRA training for long series. Add a human-approved
“cast lock” on the character sheet.

### 4.2 Regional-language audio

**Problem:** most video models make English or flat “Indian” audio.
Pronunciation, gender, pace and register matter. Lip-sync is hard for
retroflex and aspirated consonants.

**Mitigations:** Sarvam Bulbul as production TTS; native-script text; one
voice file per shot with independent retries; voice rate in the input;
subtitle chunks timed from measured audio; loudness normalised to −16 LUFS;
narrator-led format avoids lip-sync.

**Next:** a pronunciation list per project (names, places, scripture terms),
listening tests per language, optional voice cloning for series consistency,
word-level timestamps for tighter subtitles, and a music bed with licensed or
generated instrumental tracks.

### 4.3 Accuracy to source texts

**Problem:** language models fill gaps, invent moral claims, add numbers or
blend versions. Image models add anachronisms. Historical biographies are
especially sensitive to invented details.

**Mitigations:** the human-written script is the main input. The planner
prompt forbids new events, names and numbers. The local planner keeps
narration word for word. QC checks that numbers exist in the script or source,
and that narration shares enough character sequences with the script. The
review pack has the full shot sheet and checklist. The input records the
source URL and licence.

**Next:** search over the real source text with citations per line. Entity and
date allow-lists. A second “fact critic” pass. A cultural or religious reviewer
for scriptures. Negative prompts for anachronisms on the image side.

### 4.4 Cost per minute

**Problem:** video generation dominates. Retries multiply cost. The 8 s clip
limit raises the shot count. High-end models can cost more than the episode
earns.

**Mitigations:** price book and ledger for every provider call; fixed retry
cap (`--max-attempts`); 8 s Fast model for Lean; narrator-led format avoids
lip-sync; local motion and supplied art for zero-cost drafts; `estimate`
command with sensitivity to retry rate and model choice.

**Sensitivity:**

- Each retry on all shots adds about 10% of the video and keyframe cost.
- Moving from Veo 3.1 Fast ($0.10/s) to standard ($0.40/s) adds about $26–28
  per episode.
- Cutting human review from 12 to 6 minutes saves $1.50 per episode (about
  $1.06 per finished minute).

### 4.5 Other production risks

- **Rights:** use public-domain sources. Record translation and editorial
  licences, the TTS voice licence, model commercial terms and music licences.
- **Sensitivity:** depictions of deities, religious figures and historical
  people need human review and may need community-specific rules. Do not rely
  on automatic QC for this.
- **Vertical craft:** subtitles must stay inside safe zones. Eleven shots in
  85 s means 6–9 s beats. Put the hook in the first 2 seconds. Test reading
  speed on a phone.
- **Format continuity:** fix aspect ratio, frame rate, codec and loudness at
  assembly. The pipeline enforces 1080×1920, 30 fps, H.264/AAC.

---

## 5. Recommended architecture and stack

```
                 +------------------------+
  script +       |  ScriptInput (JSON)    |  title, language, script lines,
  metadata       |  cast, locations, style|  [SCENE: ...], cast/location hints,
                 +-----------+------------+  source and licence
                             |
                             v
                 +------------------------+
                 | 1. Planner             |  Gemini 3.8 Flash (JSON) or local planner
                 |    scenes + shots      |  narration, cast, location, action, camera
                 +-----------+------------+
                             |
                             v
                 +------------------------+
                 | 2. Story bible         |  characters, locations, style, rules
                 |    + prompt builder    |  every prompt built from the same anchors
                 +-----------+------------+
                             |
                             v
        +----------------------------------------------+
        | 3. Shot loop  (per shot, bounded retries)    |
        |    keyframe provider -> video provider       |
        |            |                                 |
        |    QC checks -> pass / regenerate / review   |<-- feedback + seed per attempt
        +-------------------+--------------------------+
                            |
                            v
                 +------------------------+
                 | (optional review gate) |  review_report.md, contact sheet
                 +-----------+------------+
                             |
                             v
                 +------------------------+
                 | 4. Voice               |  Sarvam Bulbul (prod) / Edge (demo)
                 |    TTS per shot        |  measured durations -> timeline
                 +-----------+------------+
                             |
                             v
                 +------------------------+
                 | 5. Assembly (FFmpeg)   |  cards, conform, ASS subtitles, mix, mux
                 +-----------+------------+
                             |
                             v
                 +------------------------+
                 | 6. Review + cost pack  |  review_report.md, cost reports,
                 |                        |  contact_sheet.jpg, state.json
                 +------------------------+
```

### Design rules

1. **State is a file.** `state.json` is the source of truth. Resume skips
   finished stages and already-approved shots.
2. **Providers are adapters.** Planner, art, video and TTS are swappable
   behind small interfaces. Local adapters need no keys. Paid adapters fail
   loudly when keys are missing.
3. **Prompts are built, not hand-written per shot.** The story bible is the
   only place to change a character or style.
4. **QC is explicit and conservative.** Missing assets, wrong shape, low
   resolution, short clips, dropped anchors, unsupported numbers or drifting
   narration fail the shot. On the last attempt the result is `needs_review`,
   not a silent pass.
5. **Assembly is deterministic.** libass shapes Devanagari and other Indic
   scripts. FFmpeg handles cards, timing, loudness and mux.
6. **Cost and time are first-class outputs.** Every provider call and stage
   duration goes into a ledger.

### Module map (implemented)

| Module | Responsibility |
| --- | --- |
| `models.py` | Data classes for input, plan, bible, shots, QC, timeline, costs, state |
| `planner.py` | Local heuristic planner; Gemini JSON planner with checks and token usage |
| `bible.py` | Story bible and per-shot prompt builder |
| `providers/art.py` | Supplied art or placeholder storyboard; optional Gemini keyframe adapter |
| `providers/video.py` | Local FFmpeg still animation; optional Veo 3.1 image-to-video adapter |
| `providers/tts.py` | Edge demo TTS; Sarvam Bulbul production TTS |
| `qc.py` | Per-shot technical and grounding checks; pass, regenerate or review decision |
| `render.py` | 9:16 Ken Burns clip renderer for stills and cards |
| `assembly.py` | Card backgrounds, ASS subtitles and cards, clip conform, voice mix, final mux, contact sheet |
| `cost.py` | Price book, scenario estimator, cost tables |
| `reporting.py` | Review pack and measured cost and time reports |
| `orchestrator.py` | Stage machine, QC loop, checkpoints, resume |
| `cli.py` | `kathareel run` and `kathareel estimate` |

### Production evolution (not built in Phase 2)

- **Art lock:** character sheet approval screen, plus an identity score in QC.
- **Parallel shots:** worker pool or queue; state per shot or in SQLite;
  LangGraph or Temporal when concurrency arrives.
- **Direct provider calls:** native Veo, Kling and Seedance APIs instead of a
  marketplace; refresh the price book automatically.
- **Observability:** per-attempt trace (prompt, seed, provider job ID, cost, QC
  checks) in SQLite or BigQuery; dashboards for cost per finished minute and
  pass rate by prompt template.
- **Publishing:** H.264/AAC master plus per-platform versions; SRT next to
  burned-in captions; thumbnails.

---

## 6. What Phase 2 actually implements

- **Script → plan:** local planner or Gemini JSON planner.
- **Story bible:** style, characters, locations, scenes, rules; prompt
  builder.
- **Shot generation:** local still animation (offline) or Veo 3.1
  image-to-video (adapter, needs keys).
- **QC and regenerate loop:** asset, stream, 9:16, resolution, duration
  coverage, prompt anchors, number grounding, narration grounding. Bounded
  retries with feedback. `needs_review` when retries run out.
- **Voice:** Edge demo or Sarvam production adapter; per-shot durations;
  timeline.
- **Assembly:** title card, end card, subtitles, top brand, Ken Burns motion,
  loudness-normalised voice track, 1080×1920 30 fps H.264/AAC MP4, contact
  sheet.
- **Review:** Markdown review pack with checklist and QC log; `--review-gate`
  stop and resume; `--allow-draft` only when review flags are acceptable.
- **Cost and time:** measured ledger and per-finished-minute numbers;
  production estimator.

**Verified in this environment:** the Hindi demo “बुद्धि का फल” ran end to end
from `examples/lion_and_hare.hi.json` and 11 supplied illustrations to an
85.67 s, 1080×1920 H.264/AAC MP4. All 11 shots passed QC on the first try and
no review flags were raised. Measured harness time was 254.9 s (178.5 s per
finished minute) at $0 API cost. 14 tests pass. They cover planning, prompt
anchors, QC rules, the QC → regenerate → pass loop with feedback, review gate
and resume, cost models and subtitle chunking.

**Not verified here (no keys):** live Gemini, Nano Banana, Veo 3.1 and Sarvam
calls. Their adapters are included but were not run against paid endpoints.
Treat them as integration-ready starting points and test one low-cost episode
before scaling. The Edge TTS demo voice was checked for duration and loudness,
not judged by listening.

**Not built:** lip-sync, music generation, parallel shot workers,
multi-language dubbing of a finished cut, cloud queue, web UI, accounts.

---

## 7. Roadmap

| Horizon | Focus | Exit criteria |
| --- | --- | --- |
| Next 2 weeks | Live-provider calibration on 3 Hindi episodes; pronunciation list; visual identity check | 90% of shots pass QC on the first or second try; review time ≤ 10 min per episode; measured all-in cost within 20% of the estimate |
| 30 days | Tamil and Telugu pilots; better keyframe prompt library; parallel shot workers; SRT export | One operator produces 5 episodes a day; cost per finished minute tracked per language |
| 60 days | LangGraph or Temporal orchestration; review UI; identity embeddings; optional hero lip-sync; licensed or generated music bed | Human review under 5 min per episode for routine episodes; no consistency escapes in a 10-episode series |
| 90 days | Series bible across episodes (same cast, locations, title style); hook A/B tests; analytics loop; rights and sensitivity workflow | Repeatable weekly slate with unit economics validated on real distribution |

---

## 8. Sources (accessed 17 December 2026)

### Video models and pricing

- Google Cloud, Gemini platform pricing (Veo 3.1, Veo 3.1 Fast, Lite):
  <https://cloud.google.com/model-garden/pricing>
- Google Cloud, Veo 3.1 model and generation docs:
  <https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate>
- Google AI for Developers, Generate videos with Veo 3.1:
  <https://ai.google.dev/gemini-api/docs/veo>
- Runway Dev, Available AI Models:
  <https://docs.dev.runwayml.com/guides/models>
- Runway Dev, API Pricing and Costs:
  <https://dev.runwayml.com/pricing>
- Runway, How much does an AI video API cost?:
  <https://dev.runway.com/learn/ai-video-api-pricing>
- Kling AI API, Video Capability Map:
  <https://kling.ai/document-api/apiReference/model/videoModels>
- Kling AI API, Video pricing (units):
  <https://kling.ai/document-api/pricing/base/video?legacy=1>
- Kling AI, Kling 4.0 Video User Manual:
  <https://kling.ai/document-api/api/usage-guide/kling-4-0>
- Volcengine Ark, create video generation task API (Seedance 2.5/2.0):
  <https://docs.volcengine.com/docs/ark/create-video-generation-task-api>
- BytePlus ModelArk, Pricing:
  <https://docs.byteplus.com/docs/ModelArk/1099320>

### Platforms

- LTX Studio, Script to Video:
  <https://ltx.studio/platform/script-to-video>
- LTX Studio, AI Movie Maker:
  <https://ltx.studio/platform/ai-movie-maker>
- LTX Studio, Pricing:
  <https://ltx.studio/studio/pricing>
- LTX API Documentation, Pricing:
  <https://docs.ltx.io/pricing>
- LTX API Documentation, Welcome (endpoints and limits):
  <https://docs.ltx.io/welcome>
- invideo AI, Pricing:
  <https://invideo.io/pricing>
- invideo Docs, How can I create a video using my script?:
  <https://docs.invideo.io/invideo-ai/how-can-i-create-a-video-using-my-script>
- HeyGen, HeyGen API Guide:
  <https://www.heygen.com/blog/heygen-api-guide>
- HeyGen Help Center, API Pricing and Credits Explained:
  <https://help.heygen.com/en/articles/10060327-heygen-api-pricing-credits-explained>
- HeyGen Help Center, Video Translation languages:
  <https://help.heygen.com/en/articles/11391941-video-translation-languages-we-support>
- CartSignal, HeyGen review and API per-minute estimates (third-party):
  <https://getcartsignal.com/tools/heygen>

### Voice and lip-sync

- Sarvam AI, Text to Speech API:
  <https://www.sarvam.ai/apis/text-to-speech>
- Sarvam AI, API pricing:
  <https://www.sarvam.ai/api-pricing>
- Sarvam Docs, Bulbul model guide:
  <https://docs.sarvam.ai/api/api-guides-tutorials/models/bulbul>
- Sarvam Docs, Text-to-speech REST reference:
  <https://docs.sarvam.ai/api-reference/text-to-speech/convert>
- ElevenLabs, API pricing:
  <https://elevenlabs.io/pricing/api>
- ElevenLabs Docs, Models and supported languages:
  <https://elevenlabs.io/docs/product/speech-synthesis/models>
- Sync Labs, Pricing:
  <https://sync.so/pricing>
- Sync Labs, Billing details:
  <https://sync.so/docs/product/billing>
- Sync Labs, sync-3 model:
  <https://sync.so/docs/models/sync-3>
- Sync Support, languages supported for lip-syncing:
  <https://support.sync.so/articles/4079312867-what-languages-does-sync-support-for-lip-syncing>
- Cartesia, Hindi and Indian language TTS APIs compared (secondary):
  <https://www.cartesia.ai/learn/text-to-speech-indian-languages>
- Zian AI, TTS APIs for Indian languages compared (secondary):
  <https://www.zian.ai/tts-api-indian-languages>

### Planning models and images

- Google AI for Developers, Gemini Developer API pricing:
  <https://ai.google.dev/gemini-api/docs/pricing>
- Google AI for Developers, Gemini image model pricing (Nano Banana):
  <https://ai.google.dev/gemini-api/docs/pricing?model=gemini-nano-banana-2.1>

### Orchestration

- LangGraph overview:
  <https://docs.langchain.com/oss/python/langgraph/overview>
- LangGraph persistence and checkpointers:
  <https://docs.langchain.com/oss/python/langgraph/persistence>
- LangGraph durable execution:
  <https://docs.langchain.com/oss/python/langgraph/durable-execution>
- LangChain human-in-the-loop:
  <https://docs.langchain.com/oss/python/langchain/human-in-the-loop>
- Cline docs, ClineCore agent loop:
  <https://docs.cline.bot/sdk/clinecore>
- Cline docs, Permission handling:
  <https://docs.cline.bot/sdk/guides/permission-handling>
- Cline GitHub repository:
  <https://github.com/cline/cline>
