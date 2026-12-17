"""Text helpers shared by planning, QC, subtitles and reporting."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from .config import BASE_CHARS_PER_SECOND

_DIGIT_MAP = str.maketrans("०१२३४५६७८९", "0123456789")
_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff"), None)


def parse_rate(rate: str) -> float:
    """Parse '+16%' -> 16.0.  Invalid values return 0."""
    try:
        return float(str(rate).strip().replace("%", "").replace("+", ""))
    except (TypeError, ValueError):
        return 0.0


def chars_per_second(voice_rate: str) -> float:
    rate = parse_rate(voice_rate)
    return max(3.0, BASE_CHARS_PER_SECOND * (1.0 + rate / 100.0))


def estimate_voice_seconds(text: str, voice_rate: str = "+0%", pad_s: float = 0.2) -> float:
    return round(max(0.8, len(text.strip()) / chars_per_second(voice_rate) + pad_s), 2)


def normalize_text(text: str) -> str:
    text = (text or "").translate(_ZERO_WIDTH)
    return re.sub(r"\s+", " ", text).strip()


def normalize_compact(text: str) -> str:
    """Lower-case and drop spaces/punctuation, but keep Indic vowel signs.

    Python's ``\\w`` does not include combining marks, so using a regex here
    would strip Devanagari matras and create false substring matches.
    """
    out: list[str] = []
    for ch in normalize_text(text).lower():
        if ch.isalnum() or unicodedata.category(ch).startswith("M"):
            out.append(ch)
    return "".join(out)


_SENTENCE_SPLIT = re.compile(r"(?<=[।॥?!.])\s+|\n+")


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_SPLIT.split(normalize_text(text)) if p and p.strip()]
    return parts or ([normalize_text(text)] if normalize_text(text) else [])


def wrap_lines(text: str, max_chars: int = 30) -> list[str]:
    words = normalize_text(text).split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        if not word:
            continue
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def subtitle_chunks(text: str, max_line_chars: int = 30, max_lines: int = 2) -> list[str]:
    """Split narration into subtitle events, each with at most two lines.

    Hindi and other Indic scripts are shaped by libass after these chunks are
    written to ASS, so no glyph-level work happens here.
    """
    lines = wrap_lines(text, max_chars=max_line_chars)
    if not lines:
        return [""]
    events: list[str] = []
    idx = 0
    if len(lines) % max_lines == 1 and len(lines) > 1:
        events.append(lines[0])
        idx = 1
    while idx < len(lines):
        events.append("\n".join(lines[idx: idx + max_lines]))
        idx += max_lines
    return events


def numbers_in(text: str) -> set[str]:
    ascii_text = (text or "").translate(_DIGIT_MAP)
    return set(re.findall(r"\d+(?:\.\d+)?", ascii_text))


def four_gram_containment(needle: str, haystack: str) -> float:
    """Share of 4-character n-grams in ``needle`` that also occur in ``haystack``."""
    a = normalize_compact(needle)
    b = normalize_compact(haystack)
    if not a:
        return 0.0
    if len(a) < 4:
        return 1.0 if a in b else 0.0
    hay = Counter(b[i:i + 4] for i in range(max(0, len(b) - 3)))
    grams = [a[i:i + 4] for i in range(len(a) - 3)]
    return sum(1 for g in grams if hay[g] > 0) / len(grams)


def short(text: str, limit: int = 90) -> str:
    text = normalize_text(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def escape_ass_text(text: str) -> str:
    """Make plain narration safe for an ASS Dialogue text field."""
    text = text.replace("\r", "").replace("\n", r"\N")
    return text.replace("{", "(").replace("}", ")")
