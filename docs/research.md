# Phase 1 research: an AI-native harness for Indian regional-language microdramas

**Prepared:** 17 December 2026  
**Scope:** vertical 9:16, 60–90 second episodes from scriptures and mythology, historical biographies, and public-domain folk tales and classics.  
**Companion documents:** [`cost-and-time.md`](cost-and-time.md) (measured demo numbers and production estimates), [`../README.md`](../README.md) (how to run the prototype).

---

## TL;DR — recommendation

Build a **deterministic, checkpointed pipeline with one bounded creative loop** (shot QC → regenerate with feedback), not a free-roaming agent. Use a planner model for the adaptive work (scene breakdown, cast and location extraction, visual actions) and plain code for everything that must be reproducible: prompt compilation, timing, QC checks, voice alignment, subtitles, assembly and cost accounting.

| Layer | MVP pick (December 2026) | Why | Cheaper / alternative |
| --- | --- | --- | --- |
| Script planning | **Gemini 3.8 Flash** with strict JSON + validation | Low cost (~$0.012 per episode), long context for source excerpts, good multilingual output | Local heuristic planner in this repo for zero-key runs; any strong text LLM via one adapter |
| Character / style consistency | **Story bible + character sheet + per-shot keyframes + fixed seeds** | Consistency is a data problem before it is a model problem | LTX Studio Elements / LoRA character training for recurring series |
| Keyframes | **Nano Banana 3** (1K, 9:16) | ~$0.034 per image, image references keep the cast on-model | Supplied illustrations or storyboard placeholders in local mode |
| Video clips | **Veo 3.1 Fast**, 8s, 9:16, image-to-video | Native vertical, image conditioning, simple API, predictable $0.10/s (audio generated and discarded) | Kling / Seedance for longer takes; Runway Gen-4.5; local Ken Burns motion for drafts |
| Voice | **Sarvam Bulbul V4 Flash** (or V3 for the widest named-speaker list) | 11 Indic languages, native-script pronunciation, ~₹2 per 1,000 characters | ElevenLabs for expressive or cloned voices; Edge TTS **demo only**, not licensed for production |
| Lip-sync | **None by default**; narrator-led voiceover | Avoids cost, artefacts and language risk on every shot | sync.so `lipsync-2` only for hero talking close-ups |
| Assembly | **FFmpeg + libass**, local | Correct Indic shaping, subtitles, cards, loudness normalisation, zero API cost | Remotion / cloud render farm at larger scale |
| Orchestration | Plain Python pipeline + JSON state + bounded QC loop (this repo) | Auditable, cheap to retry, easy to reason about cost | LangGraph when human gates, fan-out and durable multi-episode runs matter |

**Cost headline for an 85-second episode (11 shots × 8s, 20% regeneration buffer, 12 minutes of human review at $15/hour):**

| Path | API cost / episode | All-in / episode | All-in per finished minute |
| --- | ---: | ---: | ---: |
| Offline demo in this repo | $0.00 | $0.00 | $0.00 |
| Lean production (Veo 3.1 Fast at $0.10/s) | $11.07 | $14.07 | **$9.93** |
| Lean at a video-only rate ($0.08/s) | $8.96 | $11.96 | $8.44 |
| Premium (Veo 3.1 standard at $0.40/s) | $42.75 | $45.75 | $32.29 |

The largest cost is video generation; the second largest is human review time. TTS and planning are rounding errors at this volume. Details, formula and assumptions are in [`cost-and-time.md`](cost-and-time.md).

---

## 1. The video development lifecycle, and what AI changes

| Stage | Traditional route | What AI changes | What still needs a human | Harness stage |
| --- | --- | --- | --- | --- |
| 1. Source selection and rights | Commission or license a story; clear rights | AI can search, summarise and compare versions, but cannot make a rights decision | Confirm public-domain status, translation licence, attribution, sensitivity | Input JSON records source title, URL and licence |
| 2. Adaptation and script | Writer drafts, editor revises, research checks facts | LLM drafts a 90s script and variants quickly; grounded prompting reduces invention | Final wording, moral framing, historical/scriptural accuracy | Script is the primary input; deliberately kept human-written |
| 3. Scene breakdown and shot list | Director and first AD break the script down manually | LLM converts a script into scenes, shots, cast lists, locations, camera notes and visual actions in seconds | Approve or edit the breakdown; catch invented details | `Planner` (Gemini or local heuristic) → `Plan` |
| 4. Story bible and continuity | Lookbooks, character sheets, costume continuity | Image models create character sheets and keyframes; structured bibles feed every prompt | Lock the cast design, palette and tone before volume generation | `StoryBible`, `compile_shot_prompt` |
| 5. Previz / storyboard | Storyboard artist draws frames | Text-to-image keyframes give a 9:16 storyboard in minutes; Elements/LoRA tools hold identity | Choose which shots read clearly at phone size | Keyframes |
| 6. Casting and voice | Voice artists, recording, direction | Indic TTS gives natural native-script narration at very low cost; cloning gives a series voice | Pronunciation of names, pace, emotional tone, voice licence | Voice provider + per-line duration measurement |
| 7. Production / shooting | Crew, actors, locations, equipment | Image-to-video animates keyframes; modern models make 8–30s takes and native audio | Direct motion, fix artefacts, decide when “good enough” is good enough | Video provider + QC loop |
| 8. Continuity and QC | Script supervisor, retakes | Automated checks catch missing assets, wrong aspect ratio, short clips, dropped characters, invented numbers | Final taste, cultural and theological review | `qc.py`, retry budget, review flags |
| 9. Post-production | Editor, colourist, sound designer, subtitle house | Auto-timing, TTS, subtitle layout, loudness normalisation and assembly are scriptable | Mix judgement, music choice, subtitle reading speed | `assembly.py` (cards, ASS, mix, mux) |
| 10. Delivery and review | Exports, client review, revisions | Review packs and contact sheets are generated automatically; edits target one shot instead of a re-render | Publish approval, platform compliance, analytics | `reporting.py`, `state.json` resume |

**Implication:** AI collapses the cost of drafting and asset creation, but it moves the bottleneck to **continuity, verification and review**. The harness should make those cheap and explicit.

---

## 2. Existing tools (checked December 2026)

### 2.1 Video models

| Model family | Output and control (official docs) | Price signal | Fit for this segment |
| --- | --- | --- | --- |
| **Google Veo 3.1 / 3.1 Fast / Lite** | 4, 6 or 8s clips; 9:16 and 16:9; 720p/1080p/4K; 24 fps; text- and image-to-video; up to 3 reference images on 3.1; generated audio is always on for 3.1 in the Gemini API | Google Cloud list: Veo 3.1 **$0.40/s** with audio, $0.20/s video-only; Fast **$0.10/s** 720p with audio, $0.12/s 1080p; video-only Fast **$0.08/s** at 720p; Lite from $0.05/s (720p with audio) | **Best MVP default.** Native vertical, image conditioning, simple API. 8s ceiling means 10–12 shots per 85s episode; generated audio is discarded because regional TTS is better and far cheaper |
| **Kling 4.0 / 4.0 Flash** | Kling 4.0: 3–30s, 720p/1080p/4K, HDR, up to 10 keyframes, 15 references, 9:16, Indian-accent English and Hindi among audio languages; Flash: 3–20s, 720p | Official API is billed in units: Kling 4.0 **1.0 unit/s at 720p**, 1.5 units/s at 1080p, 3.5 at 4K; Flash **0.6 units/s at 720p**. The unit-to-dollar rate is not on the public table. Via Runway Dev: Kling 4.0 1080p ≈ **$0.235/s**, Kling 4.0 Flash ≈ **$0.094/s** | Strong when a continuous 15–30s scene matters more than shot count, or when a take needs multiple keyframes/references. Harder to budget directly from the official unit table |
| **ByteDance Seedance 2.5 / 2.0** | Seedance 2.5: up to 30s non-edit generation, reference images/videos/audio, 480p–4K, 9:16; Seedance 2.0: 2–15s reference generation; text/image/reference-to-video | BytePlus/Volcengine price in model tokens and per-resolution seconds; current direct per-second figures are awkward to compare without the calculator. Runway Dev lists Seedance 2.5 1080p at **$0.68/s** | Best for reference-heavy, long-take shots; more expensive at the premium tier and more complex to integrate than Veo Fast |
| **Runway Gen-4.5 / Gen-4 Turbo / Act-Two** | Gen-4.5: text/image-to-video, portrait outputs such as 720×1280; Turbo and Act-Two support portrait; Runway Dev also resells third-party models | **Gen-4.5 $0.12/s**, **Gen-4 Turbo $0.05/s**, **Act-Two $0.05/s** (Runway Dev list prices) | Good value alternative and a single marketplace for Veo/Kling/Seedance; strong for performance-driven shots; not the cheapest or most “native vertical” first choice |
| **LTX-2.5 (model/API)** | Up to 20s per request, 720×1280 and 1080×1920, text/image/audio-to-video with synchronised audio | LTX API: **$0.09/s** Fast 720p, **$0.13/s** Fast 1080p; Pro $0.12/s and $0.17/s | Useful as a cheap B-roll or animatic engine; the Studio (below) is the stronger proposition for end-to-end storyboarding |

**Reading the prices:** list prices change often and marketplaces add markups. Runway Dev, for example, sells Veo 3.1 Fast with audio at 15 credits/s = **$0.15/s**, above Google’s direct $0.10/s. For production, call the model vendor directly where possible and keep a price book (this repo keeps one in `config.py`).

### 2.2 Script-to-film platforms

| Platform | What it does well | Limits for this segment | Price signal |
| --- | --- | --- | --- |
| **LTX Studio** | Script → scenes/shots storyboard; automatic **Elements** for characters, objects and locations; AI Movie Maker offers connected multi-shot scenes, recurring characters trained as LoRAs, synchronized dialogue; API supports text/image/audio-to-video and Retake | Fast for storyboards and pitches; less control over source-faithful Indic narration, custom QC and cost caps; output style may feel “platform-native” | Studio Free, Lite from ~$15/month (promo) with 8,000 credits; API billed per second (LTX-2.5 Fast from $0.09/s) |
| **invideo** | Paste a script (“Use my script”), chooses media, voiceover, subtitles and music; Agent Two builds an editable timeline; MCP/API access | Built around prompt-to-video productivity and stock/generative mix; character continuity across a recurring regional series is not its main promise; per-seat credit pricing is hard to forecast per finished minute | Starter $20/seat/month (400 credits), Plus $60 (2,000 credits); annual discounts drop Starter to ~$10/seat/month |
| **HeyGen** | Avatar-led presenter videos, video agents, dubbing/translation in 175+ languages, lip-sync, digital twins; strong API | Presenter/avatar format, not mytho-drama cinematography; per-minute avatar cost is high relative to a narrated illustrated episode; creative control of story visuals is limited | API metered by avatar engine; third-party checks put Avatar III around ~$1.00/min and Avatar IV/V up to ~$7.20/min; Video Agent ~$5.82/min. Creator plan $29/month for 600 credits |

**Verdict:** use these platforms as **benchmarks and narrow tools**, not as the core production system. LTX Studio is a good storyboard/Elements reference (and a viable fallback for previz). invideo is a useful benchmark for “script in, video out” UX. HeyGen is a strong add-on for dubbed trailers, presenter intros or lip-synced promotional cutdowns — not for the episode itself.

### 2.3 Indic voice and lip-sync

| Option | Indic coverage | Price signal | Notes |
| --- | --- | --- | --- |
| **Sarvam Bulbul V4 Flash / V3** | 11 languages: Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil, Telugu, Indian English; code-mixed text; V3 has 30+ named speakers, V4 Flash 200+ persona voices | **₹2.00 per 1,000 characters** (V4 Flash, pay-as-you-go), ₹3.00 for V3; at an assumed ₹90/USD that is ~$0.022 per 1,000 characters. An 85s episode (~650 chars) costs about **$0.014** | **Production default.** Native-script input, pace/pitch/loudness controls, REST/streaming/WebSocket. REST accepts up to 2,500 characters per request |
| **ElevenLabs Eleven v3 / v4 Turbo** | v3 and v4 cover 14 Indian languages (Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil, Telugu, Assamese, Urdu, Sindhi, etc.); Flash/Turbo v2.5 mainly Hindi and Tamil | **$0.08 per 1,000 characters** (v3), **$0.04 per 1,000 characters** (v4 Turbo / v3 Conversational) | Best for expressive or cloned voices and cross-language brand consistency; roughly 2–4× Sarvam per character. Use for hero lines or a series narrator if the voice is the product |
| **Google Cloud TTS / Azure / others** | Google’s main voice list covers ~15 Indian languages (some preview); Azure lists ~13 | Usage-based, varies by voice tier | Good if already on Google Cloud; less specialised for Indic code-mixing than Sarvam |
| **Open weights: AI4Bharat IndicF5 / Indic Parler-TTS, Bhashini** | IndicF5 ~11 languages, Indic Parler ~20; Bhashini’s IIT Madras TTS lists all 22 scheduled languages | Self-host compute, or government/PoC terms for Bhashini | Attractive for data residency, offline use and very high volume; needs GPU operations and quality evaluation |
| **Edge TTS (`edge-tts`)** | Many locales, including Hindi (Madhur, Swara) | $0 | **Unofficial client for Microsoft Edge read-aloud. No commercial licence. Used in this repo only so the demo runs with zero keys; never ship it in production** |
| **sync.so (`lipsync-2`, `sync-3`)** | Language-agnostic lip-sync; Hindi explicitly supported; sync-3 lists 95+ languages | **$0.04–$0.05/s** (lipsync-2), **$0.107–$0.133/s** (sync-3) on usage plans; Hobbyist $5/month, Creator $19/month | Best-in-class lip-sync for talking close-ups. Cost for an entire 85s episode would be ~$3.40–$4.25 (lipsync-2) or ~$9–$11 (sync-3), so apply selectively |
| **HeyGen translation / lip-sync** | 175+ languages for translation; Indian languages in the list | Third-party check: ~$0.57/min audio-only, ~$1.50/min precision lip-sync; varies by plan/credits | Convenient for dubbing a finished episode; not a substitute for native-script voice acting |
| **Open-source lip-sync (Wav2Lip, LatentSync, etc.)** | Language-agnostic, image/video driven | Compute only | Cheap at volume but adds GPU ops and quality/artefact risk; not needed for a narrator-led format |

**Recommendation:** keep the first format **narrator-led** with character illustrations and subtle motion. It plays to Indic TTS strengths and avoids lip-sync on every shot. Add `sync.so lipsync-2` only for a hero close-up if testing shows viewers need “talking mouths”.

### 2.4 Keyframes and images

Consistency needs a reference image, not only a text prompt. Google’s **Nano Banana 3** (`gemini-nano-banana-3`) is listed at **$0.0336 per 1K image**, $0.0504 at 2K, $0.113 at 4K. The harness budgets one character sheet plus one 1K keyframe per shot, with the regeneration buffer: ~$0.48 per episode for 11 shots. Veo 3.1 then animates each keyframe with image-to-video and optional reference images.

---

## 3. Orchestration: plain pipeline vs LangGraph vs Cline-style agent loop

| Criterion | Plain pipeline (chosen for MVP) | LangGraph | Custom agent loop (Cline-style) |
| --- | --- | --- | --- |
| Core idea | Fixed stages as functions over typed state; explicit bounded loop for QC | Graph of nodes and shared state with conditional edges; durable checkpoints, streaming, human-in-the-loop interrupts | LLM chooses the next tool call in a loop (model → tool → result → repeat) until it declares completion |
| Cost predictability | **High.** Every provider call is in code; budgets and retry caps are enforce-able | High, if nodes stay deterministic; LLM-driven routers add variance | **Low.** The model decides how many calls to make; a loop detector and hard budgets are essential |
| Repeatability / debugging | **High.** JSON artifacts per stage, deterministic prompts and seeds, trivial to unit test | High; checkpoints and graph visualization help, but graph wiring is another layer | Medium–low for production media; conversation history is the state and can drift or compact away |
| Human review | Explicit `--review-gate` stop; edit JSON and resume | First-class `interrupt`/resume with checkpointers | Approval policies per tool call; good interactive UX, awkward batch gate unless built |
| Parallelism / scale | Add a queue or thread pool around shots; state file needs locking | Strong: fan-out nodes, retries, durable execution across restarts | Possible via sub-agents, but orchestration is model-driven and harder to bound |
| Best fit | **A known, short, linear workflow with one retry loop** — exactly this harness | Multi-episode series, parallel shot workers, approvals, long-running jobs, multiple reviewers | Coding agents, open-ended research, tool-heavy tasks where the path cannot be pre-planned |
| Cline reference | — | Docs describe graphs, checkpointers and durable execution with interrupts | Cline’s SDK runs `run()/continue() → model request → tool calls → tool results → repeat until complete`; tools can require approval or be disabled via policy |

**Decision:** ship the **plain pipeline** first. It is the smallest system that satisfies every Phase 2 requirement, and its state file already exposes the seams needed for a later LangGraph migration (`plan`, `bible`, `qc_complete`, `voiced`, `assembled`, `complete`). Move to LangGraph when at least two of these become true: more than one episode is in flight per worker, human approval happens in a UI, shots fan out across parallel workers, or runs must survive worker restarts. Do **not** use a free-roaming agent loop for per-shot production: creative tool choice is useful in a coding assistant, but a microdrama budget needs deterministic call counts.

---

## 4. Key challenges and how this harness handles them

### 4.1 Character consistency

- **Problem:** diffusion models drift in face, body, wardrobe, age and palette between shots; mythology and historical series live or die on recognising the same character.
- **Mitigations in this repo:**
  1. A **story bible** holds one canonical visual description per character and location.
  2. Every shot prompt is **compiled** from the bible; prompts cannot omit a character silently, and QC fails if an anchor is missing.
  3. Production art path uses one **character sheet** as a reference image for every keyframe.
  4. Keyframe → video (image-to-video) keeps the approved look inside each clip.
  5. Retries carry explicit feedback and a deterministic seed.
- **Next:** evaluate face/embedding similarity (ArcFace or a vision judge) on cropped characters; add LoRA training for long-running series; add a human-approved “cast lock” freeze on the character sheet.

### 4.2 Regional-language audio

- **Problem:** most video models generate English or flattened “Indian” audio; pronunciation, gender, pace and register matter; lip-sync is hard for retroflex and aspirated consonants.
- **Mitigations:** Sarvam Bulbul as production TTS; native-script text; per-shot voice files with independent retries; voice rate in the input; subtitle chunks timed from measured audio; loudness normalised to −16 LUFS; narrator-led format avoids lip-sync.
- **Next:** a per-project pronunciation lexicon (names, place names, scripture terms), A/B listening tests per language, optional voice cloning for series consistency, word-level timestamps for tighter subtitles, and a music bed with licensed or generated instrumental tracks.

### 4.3 Accuracy to source texts

- **Problem:** LLMs smooth over gaps, invent moral claims, add numbers, or blend versions; image models add anachronisms; historical biographies are especially sensitive to invented details.
- **Mitigations:** the human-written script is the primary input; planner prompt forbids new events/names/numbers; local planner keeps narration verbatim; QC checks that numbers exist in script/source and that narration shares enough character n-grams with the script; the review pack includes the full shot sheet and checklist; the input records source URL and licence.
- **Next:** retrieval over the actual source text with citations per line; entity/date allow-lists; a second “fact critic” pass; a cultural/religious reviewer for scriptures; image-side negative prompts for anachronisms.

### 4.4 Cost per minute

- **Problem:** video generation dominates; retries multiply cost; 8s clip limits increase shot count; high-end models can make an episode cost more than the value it creates.
- **Mitigations:** price book and ledger for every provider call; explicit retry cap (`--max-attempts`); 8s Fast model for Lean; narration-led format avoids lip-sync; local motion and supplied art for zero-cost drafts; estimate command with sensitivity to retry rate and model choice.
- **Sensitivity:** every extra retry on all shots adds 10% of the video+keyframe cost; moving from Veo 3.1 Fast ($0.10/s) to standard ($0.40/s) adds about $26–28 per episode; cutting human review from 12 to 6 minutes saves $1.50/episode (~$1.06 per finished minute).

### 4.5 Other production risks

- **Rights:** use public-domain sources; record translation/editorial licence; TTS voice licence; model terms on commercial use; music licence.
- **Sensitivity:** depictions of deities, religious figures and historical persons need human review and may need community-specific rules; do not rely on automated QC for this.
- **Vertical craft:** subtitles must stay inside safe zones; 11 shots in ~85s means 6–9s beats; front-load the hook in the first 2 seconds; test reading speed on a phone.
- **Continuity of format:** aspect ratio, fps, codec and loudness should be fixed at assembly; the pipeline enforces 1080×1920, 30 fps, H.264/AAC.

---

## 5. Recommended architecture and stack

```
                 ┌────────────────────────┐
  script + source│  ScriptInput (JSON)    │  title, language, script lines, [SCENE: ...],
  metadata       │  cast, locations, style│  cast/location hints, source/licence
                 └───────────┬────────────┘
                             ▼
                 ┌────────────────────────┐
                 │ 1. Planner             │  Gemini 3.8 Flash (JSON) or local heuristic
                 │    scenes + shots      │  narration, cast, location, action, camera
                 └───────────┬────────────┘
                             ▼
                 ┌────────────────────────┐
                 │ 2. Story bible         │  characters, locations, style, rules
                 │    + prompt compiler   │  every prompt built from the same anchors
                 └───────────┬────────────┘
                             ▼
        ┌──────────────────────────────────────────────┐
        │ 3. Shot loop  (per shot, bounded retries)    │
        │    keyframe provider → video provider        │
        │            ↓                                 │
        │    QC checks → pass / regenerate / review    │◄── feedback + seed per attempt
        └───────────────────┬──────────────────────────┘
                            ▼
                 ┌────────────────────────┐
                 │ (optional review gate) │  review_report.md, contact sheet
                 └───────────┬────────────┘
                             ▼
                 ┌────────────────────────┐
                 │ 4. Voice               │  Sarvam Bulbul (prod) / Edge (demo only)
                 │    TTS per shot        │  measured durations → timeline
                 └───────────┬────────────┘
                             ▼
                 ┌────────────────────────┐
                 │ 5. Assembly (FFmpeg)   │  cards, conform, ASS subtitles, mix, mux
                 └───────────┬────────────┘
                             ▼
                 ┌────────────────────────┐
                 │ 6. Review + cost pack  │  review_report.md, cost_report.md/json,
                 │                        │  contact_sheet.jpg, state.json
                 └────────────────────────┘
```

**Design rules**

1. **State is a file.** `state.json` is the source of truth; resume skips completed stages and already-approved shots.
2. **Providers are adapters.** Planner, art, video and TTS are swappable behind small interfaces. Local adapters need no keys; real adapters fail loudly when credentials are missing.
3. **Prompts are compiled, not hand-written per shot.** The story bible is the only place to change a character or style.
4. **QC is explicit and conservative.** Missing assets, non-9:16, low resolution, short clips, dropped anchors, unsupported numbers or drifting narration fail the shot. On the last attempt the action is `needs_review`, not a silent pass.
5. **Assembly is deterministic.** libass shapes Devanagari and other Indic scripts; FFmpeg handles cards, timing, loudness and mux.
6. **Costs and time are first-class outputs.** Every provider call and stage duration goes into a ledger.

### Module map (implemented)

| Module | Responsibility |
| --- | --- |
| `models.py` | Typed dataclasses for input, plan, bible, shots, QC, timeline, costs, state |
| `planner.py` | Local heuristic planner; Gemini JSON planner with validation and token usage |
| `bible.py` | Story bible + per-shot prompt compiler |
| `providers/art.py` | Supplied art / placeholder storyboard; optional Gemini keyframe adapter |
| `providers/video.py` | Local FFmpeg still animation; optional Veo 3.1 image-to-video adapter |
| `providers/tts.py` | Edge demo TTS; Sarvam Bulbul production TTS |
| `qc.py` | Per-shot technical and grounding checks; pass/regenerate/review decision |
| `render.py` | 9:16 Ken Burns clip renderer for stills and cards |
| `assembly.py` | Card backgrounds, ASS subtitles/cards, clip conform, voice mix, final mux, contact sheet |
| `cost.py` | Price book, scenario estimator, cost tables |
| `reporting.py` | Review pack and measured cost/time reports |
| `orchestrator.py` | Stage machine, QC loop, checkpoints, resume |
| `cli.py` | `kathareel run` and `kathareel estimate` |

### Production evolution (not built in Phase 2)

- **Art lock:** character sheet approval UI + embedding-based identity score in QC.
- **Parallel shots:** worker pool or queue; `state.json` per shot or SQLite; LangGraph/Temporal once concurrency arrives.
- **Direct provider orchestration:** native APIs for Veo/Kling/Seedance instead of a marketplace; price book refreshed automatically.
- **Observability:** per-attempt trace (prompt, seed, provider job ID, cost, QC checks) in SQLite/BigQuery; dashboards for cost per finished minute and pass rate by prompt template.
- **Publishing:** H.264/AAC master plus per-platform variants; SRT alongside burned-in captions; thumbnails.

---

## 6. What Phase 2 actually implements

- **Script → plan:** deterministic local planner or Gemini JSON planner.
- **Story bible:** style, characters, locations, scenes, rules; prompt compiler.
- **Shot generation:** local still animation (works offline) or Veo 3.1 image-to-video (adapter, needs credentials).
- **QC/regenerate loop:** asset, stream, 9:16, resolution, duration coverage, prompt anchors, number grounding, narration grounding; bounded retries with feedback; `needs_review` on exhaustion.
- **Voice:** Edge demo or Sarvam production adapter; per-shot durations; timeline.
- **Assembly:** title card, end card, subtitles, top brand, Ken Burns motion, loudness-normalised voice track, 1080×1920 30 fps H.264/AAC MP4, contact sheet.
- **Review:** Markdown review pack with checklist and QC log; `--review-gate` stop/resume; `--allow-draft` only if review flags are acceptable.
- **Cost/time:** measured ledger and per-finished-minute numbers; production estimator.

**Verified in this environment:** the Hindi demo “बुद्धि का फल” ran end to end from `examples/lion_and_hare.hi.json` and 11 supplied illustrations to an 85.67 s, 1080×1920 H.264/AAC MP4 with 11/11 QC passes and no review flags; measured harness time was 254.9 s (178.5 s per finished minute) at $0 API cost. 14 automated tests pass, covering planning, prompt anchors, QC rules, the QC → regenerate → pass loop with feedback, review gate + resume, cost models and subtitle chunking.  
**Not verified here (no credentials):** live Gemini, Nano Banana, Veo 3.1 and Sarvam API calls. Their adapters are included but were not exercised against paid endpoints; treat them as integration-ready starting points and test with one low-cost episode before scaling. The Edge TTS demo voice was checked for duration and loudness, not judged by listening.  
**Not built:** lip-sync, music generation, parallel shot workers, multi-language dubbing of a finished cut, cloud queue, web UI, account system.

---

## 7. Roadmap

| Horizon | Focus | Exit criteria |
| --- | --- | --- |
| Next 2 weeks | Live-provider calibration on 3 Hindi episodes; pronunciation lexicon; visual identity check | 90% shots pass QC on first or second attempt; review time ≤ 10 min/episode; measured all-in cost within 20% of estimate |
| 30 days | Tamil and Telugu pilots; better keyframe prompt library; parallel shot workers; SRT export | One operator produces 5 episodes/day; cost per finished minute tracked per language |
| 60 days | LangGraph/Temporal orchestration; human approval UI; identity embeddings; optional hero lip-sync; licensed/generated music bed | Human review under 5 min/episode for routine episodes; no consistency escapes in a 10-episode series |
| 90 days | Series bible across episodes (same cast, locations, title style); A/B hooks; analytics loop; rights and sensitivity workflow | Repeatable weekly slate with unit economics validated on real distribution |

---

## 8. Sources (accessed 17 December 2026)

**Video models and pricing**
- Google Cloud, Gemini platform pricing (Veo 3.1, Veo 3.1 Fast, Lite): https://cloud.google.com/model-garden/pricing
- Google Cloud, Veo 3.1 model and generation docs: https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate
- Google AI for Developers, Generate videos with Veo 3.1: https://ai.google.dev/gemini-api/docs/veo
- Runway Dev, Available AI Models: https://docs.dev.runwayml.com/guides/models
- Runway Dev, API Pricing and Costs: https://dev.runwayml.com/pricing
- Runway, How much does an AI video API cost? (comparison table): https://dev.runway.com/learn/ai-video-api-pricing
- Kling AI API, Video Capability Map: https://kling.ai/document-api/apiReference/model/videoModels
- Kling AI API, Video pricing (units): https://kling.ai/document-api/pricing/base/video?legacy=1
- Kling AI, Kling 4.0 Video User Manual: https://kling.ai/document-api/api/usage-guide/kling-4-0
- Volcengine Ark, create video generation task API (Seedance 2.5/2.0 capabilities): https://docs.volcengine.com/docs/ark/create-video-generation-task-api
- BytePlus ModelArk, Pricing: https://docs.byteplus.com/docs/ModelArk/1099320

**Platforms**
- LTX Studio, Script to Video: https://ltx.studio/platform/script-to-video
- LTX Studio, AI Movie Maker: https://ltx.studio/platform/ai-movie-maker
- LTX Studio, Pricing: https://ltx.studio/studio/pricing
- LTX API Documentation, Pricing: https://docs.ltx.io/pricing
- LTX API Documentation, Welcome (endpoints and limits): https://docs.ltx.io/welcome
- invideo AI, Pricing: https://invideo.io/pricing
- invideo Docs, How can I create a video using my script?: https://docs.invideo.io/invideo-ai/how-can-i-create-a-video-using-my-script
- HeyGen, HeyGen API Guide: https://www.heygen.com/blog/heygen-api-guide
- HeyGen Help Center, API Pricing & Credits Explained: https://help.heygen.com/en/articles/10060327-heygen-api-pricing-credits-explained
- HeyGen Help Center, Video Translation languages: https://help.heygen.com/en/articles/11391941-video-translation-languages-we-support
- CartSignal, HeyGen review and API per-minute estimates (third-party): https://getcartsignal.com/tools/heygen

**Voice and lip-sync**
- Sarvam AI, Text to Speech API: https://www.sarvam.ai/apis/text-to-speech
- Sarvam AI, API pricing: https://www.sarvam.ai/api-pricing
- Sarvam Docs, Bulbul model guide: https://docs.sarvam.ai/api/api-guides-tutorials/models/bulbul
- Sarvam Docs, Text-to-speech REST reference: https://docs.sarvam.ai/api-reference/text-to-speech/convert
- ElevenLabs, API pricing: https://elevenlabs.io/pricing/api
- ElevenLabs Docs, Models and supported languages: https://elevenlabs.io/docs/product/speech-synthesis/models
- Sync Labs, Pricing: https://sync.so/pricing
- Sync Labs, Billing details: https://sync.so/docs/product/billing
- Sync Labs, sync-3 model: https://sync.so/docs/models/sync-3
- Sync Support, languages supported for lip-syncing: https://support.sync.so/articles/4079312867-what-languages-does-sync-support-for-lip-syncing
- Cartesia, Hindi and Indian language TTS APIs compared (secondary comparison): https://www.cartesia.ai/learn/text-to-speech-indian-languages
- Zian AI, TTS APIs for Indian languages compared (secondary comparison): https://www.zian.ai/tts-api-indian-languages

**Planning models / images**
- Google AI for Developers, Gemini Developer API pricing: https://ai.google.dev/gemini-api/docs/pricing
- Google AI for Developers, Gemini image model pricing (Nano Banana): https://ai.google.dev/gemini-api/docs/pricing?model=gemini-nano-banana-2.1

**Orchestration**
- LangGraph overview: https://docs.langchain.com/oss/python/langgraph/overview
- LangGraph persistence/checkpointers: https://docs.langchain.com/oss/python/langgraph/persistence
- LangGraph durable execution: https://docs.langchain.com/oss/python/langgraph/durable-execution
- LangChain human-in-the-loop: https://docs.langchain.com/oss/python/langchain/human-in-the-loop
- Cline docs, ClineCore agent loop: https://docs.cline.bot/sdk/clinecore
- Cline docs, Permission handling: https://docs.cline.bot/sdk/guides/permission-handling
- Cline GitHub repository: https://github.com/cline/cline
