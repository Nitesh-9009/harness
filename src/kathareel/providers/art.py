"""Keyframe / art providers.

``LocalArtProvider`` uses pre-supplied illustrations from a run's art folder
(or draws a clearly marked storyboard placeholder when none exists), which is
what makes the harness runnable with zero API keys.

``GeminiArtProvider`` is the production keyframe path: one consistent
character sheet plus one keyframe per shot, generated through the Gemini API
image model.  It is optional and requires ``GEMINI_API_KEY``.
"""
from __future__ import annotations

import base64
import io
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

from ..config import IMAGE_PRICING, PROJECT_ROOT, RunConfig
from ..errors import ConfigError, ProviderError
from ..models import Shot

_ART_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


@dataclass
class ArtResult:
    path: str
    provider: str
    model: str = ""
    cost_usd: float = 0.0
    seconds: float = 0.0
    note: str = ""


def find_art(art_dir: str | Path | None, shot_id: str) -> Path | None:
    if not art_dir:
        return None
    folder = Path(art_dir)
    if not folder.is_dir():
        return None
    for suffix in _ART_SUFFIXES:
        for name in (f"{shot_id}{suffix}", f"{shot_id.upper()}{suffix}"):
            candidate = folder / name
            if candidate.is_file():
                return candidate
    # Case-insensitive fallback for Windows/Linux differences.
    targets = {f"{shot_id.lower()}{s}" for s in _ART_SUFFIXES}
    for child in folder.iterdir():
        if child.is_file() and child.name.lower() in targets:
            return child
    return None


def _latin_font(size: int) -> ImageFont.ImageFont:
    """Latin-only font for placeholder labels (Noto Devanagari has no Latin glyphs)."""
    candidates = [
        Path("C:/Windows/Fonts/segoeuib.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            try:
                return ImageFont.truetype(str(candidate), size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def make_placeholder(shot: Shot, location_name: str, char_count: int, out_path: str | Path) -> None:
    """Draw a 9:16 storyboard card when no illustration was supplied."""
    width, height = 768, 1365
    palette = [
        ((16, 43, 58), (201, 132, 45)),
        ((24, 38, 74), (234, 168, 64)),
        ((42, 28, 56), (214, 113, 49)),
        ((13, 52, 60), (226, 170, 73)),
        ((21, 48, 42), (239, 183, 78)),
    ]
    top, bottom = palette[(shot.index - 1) % len(palette)]
    if shot.location_id == "well":
        top, bottom = (12, 30, 50), (59, 112, 128)
    img = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / (height - 1)
        colour = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        draw.line([(0, y), (width, y)], fill=colour)

    # Sun / halo
    for radius, alpha in [(250, 28), (180, 42), (110, 64)]:
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.ellipse([width // 2 - radius, 455 - radius, width // 2 + radius, 455 + radius], fill=(244, 196, 102, alpha))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    # Layered hills
    draw.polygon([(0, 960), (150, 820), (320, 900), (520, 790), (768, 920), (768, 1365), (0, 1365)], fill=(14, 36, 44))
    draw.polygon([(0, 1080), (210, 950), (450, 1040), (640, 940), (768, 1010), (768, 1365), (0, 1365)], fill=(9, 24, 34))
    # Simple tree trunks
    rng = random.Random(shot.index * 97 + 11)
    for i in range(5):
        x = 45 + i * 165 + rng.randint(-20, 20)
        draw.rectangle([x, 690, x + 28, 1180], fill=(24, 43, 37))
        draw.ellipse([x - 75, 600, x + 105, 790], fill=(18, 55, 46))
        draw.ellipse([x - 40, 560, x + 85, 700], fill=(24, 71, 55))

    # Character silhouettes (count only; placeholder is not finished art)
    for i in range(max(1, min(3, char_count))):
        cx = width // 2 + (i - (max(1, min(3, char_count)) - 1) / 2) * 150
        body_h = 185 if char_count <= 2 else 140
        draw.ellipse([cx - 34, 1055 - body_h, cx + 34, 1123 - body_h], fill=(8, 18, 25))
        draw.rounded_rectangle([cx - 42, 1110 - body_h, cx + 42, 1210], radius=30, fill=(8, 18, 25))

    title_font = _latin_font(52)
    small_font = _latin_font(28)
    tag_font = _latin_font(24)
    draw.text((width // 2, 165), f"SHOT {shot.index:02d}", font=title_font, fill=(250, 236, 205), anchor="mm")
    draw.text((width // 2, 222), "STORYBOARD PLACEHOLDER", font=small_font, fill=(245, 196, 110), anchor="mm")
    label = (shot.location_id or "scene").encode("ascii", "replace").decode("ascii")
    draw.text((width // 2, 1260), f"{shot.id}  |  {label}  |  art not supplied", font=tag_font, fill=(230, 220, 198), anchor="mm")

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")


class LocalArtProvider:
    name = "local-art"
    model = "supplied-art-or-placeholder"

    def __init__(self, art_dir: str | Path | None = None):
        self.art_dir = str(art_dir) if art_dir else ""

    def prepare(self, shot: Shot, prompt: str, location_name: str, out_path: str | Path, attempt: int = 1) -> ArtResult:
        started = time.perf_counter()
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        source = find_art(self.art_dir, shot.id)
        if source:
            with Image.open(source) as im:
                im = im.convert("RGB")
                im.save(out, "PNG")
            note = f"supplied art: {source.name}"
        else:
            make_placeholder(shot, location_name, len(shot.character_ids), out)
            note = "procedural storyboard placeholder (no art supplied)"
        return ArtResult(
            path=str(out), provider=self.name, model=self.model, cost_usd=0.0,
            seconds=round(time.perf_counter() - started, 3), note=note,
        )


class GeminiArtProvider:
    name = "gemini-art"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key: str | None = None, model: str | None = None, art_dir: str | Path | None = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.model = model or os.getenv("KATHAREEL_IMAGE_MODEL", "gemini-nano-banana-3")
        self.art_dir = Path(art_dir) if art_dir else None
        if not self.api_key:
            raise ConfigError("GEMINI_API_KEY is not set; use --art-provider local or provide a key.")
        if not self.api_key:
            raise ConfigError("GEMINI_API_KEY is not set.")

    def _reference_part(self) -> dict | None:
        if not self.art_dir or not self.art_dir.is_dir():
            return None
        for name in ("character_sheet.jpg", "character_sheet.png", "ref_sheet.jpg", "ref_sheet.png"):
            candidate = self.art_dir / name
            if candidate.is_file():
                mime = "image/png" if candidate.suffix.lower() == ".png" else "image/jpeg"
                return {"inline_data": {"mime_type": mime, "data": base64.b64encode(candidate.read_bytes()).decode("ascii")}}
        return None

    def prepare(self, shot: Shot, prompt: str, location_name: str, out_path: str | Path, attempt: int = 1) -> ArtResult:
        started = time.perf_counter()
        text = (
            "Generate one finished, full-bleed, vertical 9:16 keyframe illustration. "
            "Do not make a character sheet, collage or split panel. Keep the exact character designs from the reference image if one is supplied. "
            + prompt
        )
        if attempt > 1:
            text += " This is a retry: fix the issues from the previous attempt and keep character continuity."
        parts: list[dict] = []
        reference = self._reference_part()
        if reference:
            parts.append(reference)
        parts.append({"text": text})
        body = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": "9:16"}},
        }
        url = f"{self.BASE_URL}/models/{self.model}:generateContent"
        try:
            response = requests.post(url, params={"key": self.api_key}, json=body, timeout=300)
        except requests.RequestException as exc:
            raise ProviderError(f"Keyframe request failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise ProviderError(f"Keyframe API returned HTTP {response.status_code}: {response.text[:500]}")
        payload = response.json()
        image_b64 = ""
        try:
            for part in payload["candidates"][0]["content"]["parts"]:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    image_b64 = inline["data"]
                    break
        except (KeyError, IndexError, TypeError):
            pass
        if not image_b64:
            raise ProviderError("Keyframe API response had no image data.")
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            with Image.open(io.BytesIO(base64.b64decode(image_b64))) as im:
                im.convert("RGB").save(out, "PNG")
        except Exception as exc:  # noqa: BLE001 - provider bytes can be malformed
            raise ProviderError(f"Could not decode generated keyframe: {exc}") from exc
        price = float(IMAGE_PRICING["nano-banana-3"]["usd_per_image"])
        return ArtResult(
            path=str(out), provider=self.name, model=self.model, cost_usd=price,
            seconds=round(time.perf_counter() - started, 3), note="generated keyframe (1 image)",
        )


def make_art_provider(config: RunConfig):
    kind = (config.art_provider or "local").lower()
    if kind == "local":
        return LocalArtProvider(config.art_dir)
    if kind == "gemini":
        return GeminiArtProvider(model=config.image_model or None, art_dir=config.art_dir or None)
    raise ConfigError(f"Unknown art provider '{config.art_provider}'. Use 'local' or 'gemini'.")
