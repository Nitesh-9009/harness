"""Voice providers.

``EdgeTTSProvider`` uses the unofficial ``edge-tts`` client.  It gives useful
Hindi demo audio for free but has no commercial licence, so it is labelled
"demo only" everywhere in reports.  ``SarvamTTSProvider`` is the production
path for Indian languages (Bulbul V3 / V4 Flash), with per-character pricing.
"""
from __future__ import annotations

import asyncio
import base64
import os
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from ..bible import DEFAULT_EDGE_VOICES
from ..config import RunConfig, TTS_PRICING, usd_inr_rate
from ..errors import ConfigError, ProviderError
from ..ffmpeg import probe_duration
from ..textutil import parse_rate

SARVAM_LANGUAGE_CODES = {
    "hi": "hi-IN", "bn": "bn-IN", "gu": "gu-IN", "kn": "kn-IN", "ml": "ml-IN", "mr": "mr-IN",
    "od": "od-IN", "or": "od-IN", "pa": "pa-IN", "ta": "ta-IN", "te": "te-IN", "en": "en-IN",
}


@dataclass
class TTSResult:
    path: str
    duration_s: float
    provider: str
    voice_id: str
    characters: int
    cost_usd: float = 0.0
    seconds: float = 0.0
    note: str = ""


class EdgeTTSProvider:
    name = "edge-tts"
    extension = ".mp3"

    def default_voice(self, language: str) -> str:
        return DEFAULT_EDGE_VOICES.get(language, "hi-IN-MadhurNeural")

    def synthesize(self, text: str, voice: str, language: str, out_path: str, voice_rate: str = "+0%", attempt: int = 1) -> TTSResult:
        started = time.perf_counter()
        try:
            import edge_tts  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ConfigError("edge-tts is not installed. Run: pip install edge-tts, or use --tts sarvam.") from exc
        chosen_voice = voice or self.default_voice(language)
        rate = voice_rate if parse_rate(voice_rate) != 0 or voice_rate else "+0%"

        async def _run() -> None:
            communicate = edge_tts.Communicate(text, chosen_voice, rate=rate)
            await communicate.save(str(out_path))

        try:
            asyncio.run(_run())
        except Exception as exc:  # noqa: BLE001 - network/client errors vary
            raise ProviderError(f"Edge TTS failed: {exc}") from exc
        if not Path(out_path).is_file() or Path(out_path).stat().st_size == 0:
            raise ProviderError("Edge TTS produced no audio file.")
        duration = probe_duration(out_path)
        return TTSResult(
            path=str(out_path), duration_s=duration, provider=self.name, voice_id=chosen_voice,
            characters=len(text), cost_usd=0.0, seconds=round(time.perf_counter() - started, 3),
            note="DEMO VOICE ONLY: unofficial Microsoft Edge read-aloud; not licensed for commercial release.",
        )


class SarvamTTSProvider:
    name = "sarvam"
    extension = ".wav"
    ENDPOINT = "https://api.sarvam.ai/text-to-speech"

    def __init__(self, api_key: str | None = None, model: str | None = None, speaker: str | None = None):
        self.api_key = api_key or os.getenv("SARVAM_API_KEY", "")
        self.model = model or os.getenv("KATHAREEL_SARVAM_MODEL", "bulbul:v3")
        self.speaker = speaker or os.getenv("KATHAREEL_SARVAM_SPEAKER", "shubh")
        if not self.api_key:
            raise ConfigError("SARVAM_API_KEY is not set; use --tts edge for the demo or provide a key.")
        self.pricing_key = "sarvam-v4-flash" if "v4" in self.model else "sarvam-v3"
        self.inr_per_1k = float(TTS_PRICING[self.pricing_key]["inr_per_1k_chars"])

    def synthesize(self, text: str, voice: str, language: str, out_path: str, voice_rate: str = "+0%", attempt: int = 1) -> TTSResult:
        started = time.perf_counter()
        language_code = SARVAM_LANGUAGE_CODES.get(language, "hi-IN")
        speaker = voice if voice and not voice.startswith("hi-IN-") else self.speaker
        pace = max(0.5, min(2.0, 1.0 + parse_rate(voice_rate) / 100.0))
        body = {
            "text": text,
            "language_code": language_code,
            "speaker": speaker,
            "model": self.model,
            "pace": pace,
            "output_audio_codec": "wav",
        }
        try:
            response = requests.post(self.ENDPOINT, headers={"api-subscription-key": self.api_key}, json=body, timeout=180)
        except requests.RequestException as exc:
            raise ProviderError(f"Sarvam TTS request failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ProviderError(f"Sarvam TTS returned HTTP {response.status_code}: {response.text[:500]}")
        try:
            audio_b64 = response.json()["audios"][0]
            Path(out_path).write_bytes(base64.b64decode(audio_b64))
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise ProviderError(f"Unexpected Sarvam TTS response: {response.text[:400]}") from exc
        duration = probe_duration(out_path)
        chars = len(text)
        usd = (chars / 1000.0) * self.inr_per_1k / usd_inr_rate()
        return TTSResult(
            path=str(out_path), duration_s=duration, provider=self.name, voice_id=f"{self.model}:{speaker}",
            characters=chars, cost_usd=round(usd, 6), seconds=round(time.perf_counter() - started, 3),
            note=f"Sarvam {self.model}, pace {pace:.2f}; priced at INR {self.inr_per_1k:.2f}/1k chars",
        )


def make_tts_provider(config: RunConfig):
    kind = (config.tts or "edge").lower()
    if kind == "edge":
        return EdgeTTSProvider()
    if kind == "sarvam":
        return SarvamTTSProvider(model=config.tts_model or None, speaker=config.tts_voice or None)
    raise ConfigError(f"Unknown TTS provider '{config.tts}'. Use 'edge' or 'sarvam'.")
