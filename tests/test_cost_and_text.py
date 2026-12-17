from __future__ import annotations

from kathareel.cost import default_scenarios, estimate_scenario
from kathareel.textutil import (
    estimate_voice_seconds, four_gram_containment, numbers_in, split_sentences, subtitle_chunks, wrap_lines,
)


def test_whisper_numbers_are_normalised_for_grounding():
    assert numbers_in("१०० और 2.5") == {"100", "2.5"}
    assert numbers_in("कोई संख्या नहीं") == set()


def test_four_gram_containment_is_one_for_verbatim_and_low_for_unrelated():
    script = "बहुत समय पहले, एक घने जंगल में एक क्रूर शेर रहता था।"
    assert four_gram_containment(script, script) == 1.0
    assert four_gram_containment("आज मौसम बहुत अच्छा है।", script) < 0.2


def test_subtitle_chunks_keep_lines_short_and_events_to_two_lines():
    text = "शेर मान गया। अब उसे शिकार के लिए भटकना नहीं पड़ता था, और जानवर रोज़ बारी-बारी से आने लगे।"
    chunks = subtitle_chunks(text, max_line_chars=27, max_lines=2)
    assert len(chunks) >= 2
    for chunk in chunks:
        lines = chunk.split("\n")
        assert 1 <= len(lines) <= 2
        assert all(len(line) <= 27 for line in lines)
    # No words are dropped.
    assert " ".join(" ".join(chunks).split()) == " ".join(text.split())


def test_sentence_split_and_duration_estimate():
    sentences = split_sentences("पहला वाक्य। दूसरा वाक्य! तीसरा?")
    assert sentences == ["पहला वाक्य।", "दूसरा वाक्य!", "तीसरा?"]
    fast = estimate_voice_seconds("क" * 80, "+20%")
    slow = estimate_voice_seconds("क" * 80, "+0%")
    assert fast < slow
    assert wrap_lines("एक दो तीन चार पाँच छह सात आठ नौ दस", max_chars=12)


def test_lean_scenario_cost_is_internal_consistent():
    s = estimate_scenario(
        "lean test", shots=11, shot_seconds=8.0, duration_s=85.0, retry_rate=0.20, chars=650,
        video_key="veo-3.1-fast", planner_key="gemini-3.8-flash", image_key="nano-banana-3",
        tts_key="sarvam-v4-flash", include_review=True, review_minutes=12.0, review_rate=15.0,
        fx_inr_per_usd=90.0,
    )
    assert round(s.lines["video"], 6) == 10.56            # 11 * 8s * $0.10 * 1.2
    assert round(s.lines["keyframes"], 6) == 0.48384      # (11 + 1 sheet) * 1.2 * $0.0336
    assert round(s.lines["planning"], 6) == 0.012375      # 4k in, 2.5k out
    assert round(s.lines["voice"], 6) == 0.014444         # 650 chars * INR 2/1k / 90
    assert round(s.review_usd, 6) == 3.0                  # 12 min * $15/h
    assert round(s.api_usd, 6) == 11.070659
    assert round(s.per_minute_usd, 6) == round(s.total_usd / (85.0 / 60.0), 6)


def test_demo_scenario_has_zero_api_cost():
    scenarios = {s.name: s for s in default_scenarios(shots=11, shot_seconds=8.0, duration_s=85.0, chars=650)}
    demo = scenarios["Demo / offline"]
    assert demo.api_usd == 0.0
    assert demo.per_minute_usd == 0.0
    lean = scenarios["Lean production"]
    assert lean.total_usd > lean.api_usd > 0
    # The video-only alternative must be cheaper than the audio-included Lean path.
    assert scenarios["Lean at video-only rate"].total_usd < lean.total_usd
    assert scenarios["Premium"].total_usd > lean.total_usd
