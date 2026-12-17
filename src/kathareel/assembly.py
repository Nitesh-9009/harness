"""Final assembly: card backgrounds, shot conform, subtitles, voice mix, mux.

Libass burns all on-screen text (title card, end card, subtitles, top brand)
because it shapes Devanagari and other Indic scripts correctly.  Pillow only
draws text-free backgrounds and the review contact sheet.
"""
from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

from .config import (
    END_DURATION_S,
    FPS,
    HEIGHT,
    LEAD_IN_S,
    PROJECT_ROOT,
    TAIL_S,
    TITLE_DURATION_S,
    WIDTH,
)
from .errors import AssemblyError
from .ffmpeg import probe_video, run_ffmpeg, to_wav
from .models import ProjectState, VoiceAsset
from .render import render_still_clip
from .textutil import escape_ass_text, subtitle_chunks


def _resolve(path: str | Path, run_dir: Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else run_dir / p


# ---------------------------------------------------------------------------
# Text-free card backgrounds drawn with Pillow
# ---------------------------------------------------------------------------

def _gradient(width: int, height: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        colour = tuple(int(round(top[i] * (1 - t) + bottom[i] * t)) for i in range(3))
        draw.line([(0, y), (width, y)], fill=colour)
    return img


def _glow(img: Image.Image, centre: tuple[int, int], radius: int, colour: tuple[int, int, int], alpha: int, blur: int) -> Image.Image:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    cx, cy = centre
    ImageDraw.Draw(layer).ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(*colour, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def _mandala(img: Image.Image, centre: tuple[int, int], radius: int, colour: tuple[int, int, int], alpha: int = 80, petals: int = 28) -> Image.Image:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    cx, cy = centre
    for r, a, w in [(radius, alpha, 4), (int(radius * 0.86), int(alpha * 0.7), 2), (int(radius * 0.54), int(alpha * 0.8), 3)]:
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*colour, a), width=w)
    for i in range(petals):
        angle = 2 * math.pi * i / petals
        inner, outer = radius * 0.56, radius * 0.84
        x1, y1 = cx + math.cos(angle) * inner, cy + math.sin(angle) * inner
        x2, y2 = cx + math.cos(angle) * outer, cy + math.sin(angle) * outer
        draw.line([(x1, y1), (x2, y2)], fill=(*colour, int(alpha * 0.75)), width=3)
        draw.ellipse([x2 - 7, y2 - 7, x2 + 7, y2 + 7], fill=(*colour, alpha))
        angle2 = angle + math.pi / petals
        mx, my = cx + math.cos(angle2) * radius * 0.93, cy + math.sin(angle2) * radius * 0.93
        draw.ellipse([mx - 4, my - 4, mx + 4, my + 4], fill=(*colour, int(alpha * 0.8)))
    layer = layer.filter(ImageFilter.GaussianBlur(0.7))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def make_card_background(kind: str, path: str | Path, width: int = WIDTH, height: int = HEIGHT) -> None:
    """Create a text-free 9:16 title or end-card background."""
    if kind == "title":
        top, bottom = (7, 17, 35), (17, 52, 55)
        centre = (width // 2, int(height * 0.405))
        disc_radius, glow_colour = 300, (226, 150, 62)
    else:
        top, bottom = (21, 13, 43), (11, 44, 58)
        centre = (width // 2, int(height * 0.46))
        disc_radius, glow_colour = 340, (214, 136, 64)
    img = _gradient(width, height, top, bottom)

    # Soft halo, then a dark readable disc, then the gold mandala on top.
    img = _glow(img, centre, 470, glow_colour, 120, 160)
    disc = Image.new("RGBA", img.size, (0, 0, 0, 0))
    cx, cy = centre
    ImageDraw.Draw(disc).ellipse([cx - disc_radius, cy - disc_radius, cx + disc_radius, cy + disc_radius], fill=(8, 18, 32, 150))
    disc = disc.filter(ImageFilter.GaussianBlur(46))
    img = Image.alpha_composite(img.convert("RGBA"), disc).convert("RGB")
    img = _mandala(img, centre, 430, (244, 184, 96), alpha=86)

    # Layered hill and forest silhouettes at the bottom.
    draw = ImageDraw.Draw(img)
    draw.polygon([(0, 1500), (170, 1400), (340, 1455), (560, 1360), (790, 1460), (width, 1380), (width, height), (0, height)], fill=(8, 26, 34))
    draw.polygon([(0, 1625), (230, 1530), (470, 1600), (700, 1520), (width, 1605), (width, height), (0, height)], fill=(6, 18, 28))
    for x, scale in [(95, 1.0), (965, 1.15), (205, 0.7), (870, 0.75)]:
        trunk_w = int(26 * scale)
        draw.rectangle([x - trunk_w // 2, 1480 - int(210 * scale), x + trunk_w // 2, 1640], fill=(5, 18, 24))
        draw.ellipse([x - int(125 * scale), 1300 - int(180 * scale), x + int(125 * scale), 1505 - int(60 * scale)], fill=(5, 20, 26))
    # Subtle double frame.
    for inset, alpha in [(38, 110), (52, 55)]:
        frame = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(frame).rounded_rectangle([inset, inset, width - inset, height - inset], radius=26, outline=(244, 196, 110, alpha), width=3)
        img = Image.alpha_composite(img.convert("RGBA"), frame).convert("RGB")

    # Light paper grain to avoid banding in the gradient.
    noise = Image.effect_noise((width, height), 22).convert("L")
    grain = Image.merge("RGBA", (noise, noise, noise, Image.new("L", (width, height), 14)))
    img = Image.alpha_composite(img.convert("RGBA"), grain).convert("RGB")

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")


# ---------------------------------------------------------------------------
# ASS subtitle / card writer
# ---------------------------------------------------------------------------

def _ass_time(seconds: float) -> str:
    cs = int(round(max(0.0, seconds) * 100))
    hours, cs = divmod(cs, 360000)
    minutes, cs = divmod(cs, 6000)
    secs, cs = divmod(cs, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _ass_colour(hex_rgb: str, alpha: int = 0) -> str:
    """ASS colours are &HAABBGGRR."""
    rgb = hex_rgb.lstrip("#")
    r, g, b = rgb[0:2], rgb[2:4], rgb[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


CREAM = _ass_colour("#F7F0E2")
GOLD = _ass_colour("#F4B860")
DARK = _ass_colour("#0B1420")


def _title_size(title: str) -> int:
    n = len(title)
    if n > 26:
        return 86
    if n > 20:
        return 100
    if n > 14:
        return 116
    return 132


def write_ass(state: ProjectState, path: str | Path) -> None:
    out_path = Path(path)
    bible = state.bible
    timeline = state.timeline
    plan = state.plan
    if not bible or not timeline or not plan:
        raise AssemblyError("State is missing bible, timeline or plan.")
    style = bible.style
    total = timeline.total_duration_s
    title_dur = timeline.title_duration_s
    end_start = total - timeline.end_duration_s

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
Collisions: Normal

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Noto Sans Devanagari,62,{CREAM},{CREAM},&H78140A0B,&H90000000,-1,0,0,0,100,100,0,0,3,16,0,2,70,70,215,1
Style: Title,Noto Serif Devanagari,{_title_size(bible.title)},{CREAM},{CREAM},&H40140A0B,&H80000000,-1,0,0,0,100,100,0,0,1,4,2,5,0,0,0,1
Style: Kicker,Noto Sans Devanagari,38,{GOLD},{GOLD},&H30140A0B,&H80000000,-1,0,0,0,100,100,1,0,1,2,1,5,0,0,0,1
Style: SubKicker,Noto Sans Devanagari,44,{CREAM},{CREAM},&H30140A0B,&H80000000,0,0,0,0,100,100,0,0,1,2,1,5,0,0,0,1
Style: Brand,Noto Sans Devanagari,28,&H68E6F0F5,&H68E6F0F5,&H90000000,&H90000000,-1,0,0,0,100,100,0,0,1,2,0,8,0,0,66,1
Style: EndKicker,Noto Sans Devanagari,38,{GOLD},{GOLD},&H30140A0B,&H80000000,-1,0,0,0,100,100,2,0,1,2,1,5,0,0,0,1
Style: EndTitle,Noto Serif Devanagari,96,{CREAM},{CREAM},&H30140A0B,&H80000000,-1,0,0,0,100,100,0,0,1,3,2,5,0,0,0,1
Style: EndSub,Noto Sans Devanagari,56,{CREAM},{CREAM},&H30140A0B,&H80000000,0,0,0,0,100,100,0,0,1,3,1,5,0,0,0,1
Style: EndNote,Noto Sans Devanagari,34,{GOLD},{GOLD},&H30140A0B,&H80000000,0,0,0,0,100,100,0,0,1,2,1,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []

    def event(start: float, end: float, style_name: str, text: str) -> None:
        if end - start < 0.05:
            return
        events.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},{style_name},,0,0,0,,{text}"
        )

    # Persistent, low-opacity brand at the top.
    event(0.0, total, "Brand", "{\\fad(600,300)}" + escape_ass_text(f"कथा रील  •  {bible.title}"))

    # Title card.
    cx = WIDTH // 2
    event(0.22, title_dur - 0.12, "Kicker", "{\\pos(540,598)\\fad(300,180)}" + escape_ass_text(style.intro_kicker if style else "प्रस्तुत है"))
    event(0.32, title_dur - 0.10, "Title", "{\\pos(540,790)\\fad(380,240)}" + escape_ass_text(bible.title))
    if style and style.source_label:
        event(0.68, title_dur - 0.10, "SubKicker", "{\\pos(540,948)\\fad(420,200)}" + escape_ass_text(style.source_label))

    # Subtitles, timed inside each shot's voice window.
    voice_by_shot: dict[str, VoiceAsset] = {v.shot_id: v for v in state.voice_assets}
    for shot in plan.shots:
        voice = voice_by_shot.get(shot.id)
        if not voice:
            continue
        start = timeline.shot_starts[shot.id] + timeline.lead_in_s - 0.05
        span = voice.duration_s + 0.14
        chunks = subtitle_chunks(shot.narration, max_line_chars=27, max_lines=2)
        weights = [max(1, len(c.replace("\n", " "))) for c in chunks]
        total_weight = sum(weights)
        cursor = start
        for chunk, weight in zip(chunks, weights):
            dur = span * weight / total_weight
            text = "{\\fad(110,80)}" + escape_ass_text(chunk)
            event(cursor + 0.02, cursor + dur - 0.02, "Sub", text)
            cursor += dur

    # End card.
    es = end_start + 0.30
    ee = total - 0.22
    line1 = style.end_line_1 if style and style.end_line_1 else bible.title
    line2 = style.end_line_2 if style else ""
    note = style.end_note if style else ""
    kicker = style.end_kicker if style and style.end_kicker else "कथा का सार"
    event(es, ee, "EndKicker", "{\\pos(540,620)\\fad(300,250)}" + escape_ass_text(kicker))
    size1 = 96 if len(line1) <= 22 else 80
    event(es + 0.10, ee, "EndTitle", f"{{\\pos(540,790)\\fad(350,250)\\fs{size1}}}" + escape_ass_text(line1))
    if line2:
        event(es + 0.24, ee, "EndSub", "{\\pos(540,1010)\\fad(400,250)}" + escape_ass_text(line2))
    if note:
        event(es + 0.36, ee, "EndNote", "{\\pos(540,1280)\\fad(450,250)}" + escape_ass_text(note))
    event(es + 0.45, ee, "EndNote", "{\\pos(540,1450)\\fad(500,250)\\alpha&H60&\\fs30}समाप्त")

    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Clip conform + concat
# ---------------------------------------------------------------------------

def _conform_clip(src: Path, dst: Path, duration_s: float) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    pad = max(0.5, duration_s + 1.0)
    vf = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},fps={FPS},"
        f"tpad=stop_mode=clone:stop_duration={pad:.3f},"
        f"trim=duration={duration_s:.3f},setpts=PTS-STARTPTS,format=yuv420p"
    )
    run_ffmpeg([
        "-i", str(src), "-vf", vf, "-an", "-t", f"{duration_s:.3f}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
        "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", "-r", str(FPS), str(dst),
    ])


def _contact_sheet(state: ProjectState, run_dir: Path, out_path: str | Path) -> None:
    plan, timeline = state.plan, state.timeline
    if not plan or not timeline:
        return
    from PIL import ImageFont, ImageOps

    font_paths = [Path("C:/Windows/Fonts/segoeui.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]
    regular = next((p for p in font_paths if p.is_file()), None)
    if regular:
        font = ImageFont.truetype(str(regular), 17)
        font_small = ImageFont.truetype(str(regular), 15)
        font_head = ImageFont.truetype(str(regular), 26)
    else:
        font = font_small = font_head = ImageFont.load_default()
    thumb_w, thumb_h, gap, cols = 252, 448, 18, 4
    rows = math.ceil(len(plan.shots) / cols)
    top = 96
    sheet_w = cols * thumb_w + (cols + 1) * gap
    sheet_h = top + rows * (thumb_h + 62) + gap
    sheet = Image.new("RGB", (sheet_w, sheet_h), (10, 18, 28))
    draw = ImageDraw.Draw(sheet)
    draw.text((gap, 24), "KathaReel review sheet", fill=(245, 236, 214), font=font_head)
    draw.text((gap, 60), f"run {state.run_id}  |  {timeline.total_duration_s:.1f}s  |  {len(plan.shots)} shots  |  green = QC pass", fill=(160, 178, 190), font=font_small)
    for i, shot in enumerate(plan.shots):
        col, row = i % cols, i // cols
        x = gap + col * (thumb_w + gap)
        y = top + row * (thumb_h + 62)
        kf = _resolve(shot.keyframe_path or f"keyframes/{shot.id}.png", run_dir)
        if kf.is_file():
            try:
                with Image.open(kf) as im:
                    thumb = ImageOps.fit(im.convert("RGB"), (thumb_w, thumb_h), method=Image.Resampling.LANCZOS)
            except OSError:
                thumb = Image.new("RGB", (thumb_w, thumb_h), (30, 40, 50))
        else:
            thumb = Image.new("RGB", (thumb_w, thumb_h), (30, 40, 50))
        sheet.paste(thumb, (x, y))
        label = f"{shot.id}  {'PASS' if shot.qc_passed else 'REVIEW'}  score {shot.qc_score:.2f}  tries {shot.attempts}"
        draw.text((x + 2, y + thumb_h + 9), label, fill=(245, 200, 110) if not shot.qc_passed else (150, 224, 170), font=font)
        duration = timeline.shot_durations.get(shot.id, 0.0)
        draw.text((x + 2, y + thumb_h + 31), f"shot {duration:.2f}s  |  {shot.attempts} attempt(s)  |  {shot.status}", fill=(160, 178, 190), font=font_small)
    sheet.save(str(out_path), "JPEG", quality=88)


# ---------------------------------------------------------------------------
# Main assembly
# ---------------------------------------------------------------------------

def assemble(state: ProjectState, run_dir: str | Path) -> dict[str, Any]:
    run_dir = Path(run_dir).resolve()
    plan, timeline = state.plan, state.timeline
    if not plan or not timeline:
        raise AssemblyError("State is missing plan or timeline.")
    build = run_dir / "build"
    cards = run_dir / "cards"
    build.mkdir(parents=True, exist_ok=True)
    cards.mkdir(parents=True, exist_ok=True)

    # Fonts are copied beside the ASS file so ffmpeg can use relative paths.
    fonts_dir = run_dir / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    for font_name in ("NotoSansDevanagari-Bold.ttf", "NotoSansDevanagari-Regular.ttf", "NotoSerifDevanagari-Bold.ttf"):
        src_font = PROJECT_ROOT / "assets" / "fonts" / font_name
        if src_font.is_file():
            shutil.copy2(src_font, fonts_dir / font_name)

    # 1. Text-free backgrounds and slow-motion card clips.
    title_bg, end_bg = cards / "title_bg.png", cards / "end_bg.png"
    make_card_background("title", title_bg)
    make_card_background("end", end_bg)
    title_clip, end_clip = cards / "title.mp4", cards / "end.mp4"
    render_still_clip(title_bg, title_clip, timeline.title_duration_s, motion="slow")
    render_still_clip(end_bg, end_clip, timeline.end_duration_s, motion="slow")

    # 2. Conform every clip to the voice-measured timeline, then concatenate.
    segments: list[Path] = []
    title_seg = build / "seg_000_title.mp4"
    _conform_clip(title_clip, title_seg, timeline.title_duration_s)
    segments.append(title_seg)
    for shot in plan.shots:
        clip = _resolve(shot.clip_path or f"shots/{shot.id}.mp4", run_dir)
        if not clip.is_file():
            raise AssemblyError(f"Missing clip for {shot.id}: {clip}")
        seg = build / f"seg_{shot.id}.mp4"
        _conform_clip(clip, seg, timeline.shot_durations[shot.id])
        segments.append(seg)
    end_seg = build / "seg_999_end.mp4"
    _conform_clip(end_clip, end_seg, timeline.end_duration_s)
    segments.append(end_seg)

    concat_list = build / "concat.txt"
    concat_list.write_text(
        "\n".join("file '" + p.as_posix().replace("'", "'\\''") + "'" for p in segments) + "\n",
        encoding="utf-8",
    )
    visual_track = build / "visual_track.mp4"
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", "-movflags", "+faststart", str(visual_track)])

    # 3. Subtitles + cards in one ASS file.
    write_ass(state, run_dir / "subtitles.ass")

    # 4. Voice track: 48k stereo base + delayed voice clips, loudness normalised.
    base = build / "base_silence.wav"
    total = timeline.total_duration_s
    run_ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{total + 0.15:.3f}", "-c:a", "pcm_s16le", str(base)])
    voice_by_shot: dict[str, VoiceAsset] = {v.shot_id: v for v in state.voice_assets}
    inputs: list[str] = ["-i", str(base)]
    filters: list[str] = ["[0:a]anull[base]"]
    mix_labels: list[str] = ["[base]"]
    for idx, shot in enumerate(plan.shots, start=1):
        voice = voice_by_shot.get(shot.id)
        if not voice:
            continue
        voice_path = _resolve(voice.path, run_dir)
        if not voice_path.is_file():
            raise AssemblyError(f"Missing voice clip for {shot.id}: {voice_path}")
        wav = build / f"voice_{shot.id}.wav"
        to_wav(voice_path, wav)
        delay_ms = int(round((timeline.shot_starts[shot.id] + timeline.lead_in_s) * 1000))
        inputs += ["-i", str(wav)]
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms}[v{idx}]")
        mix_labels.append(f"[v{idx}]")
    mix_count = len(mix_labels)
    filters.append(
        "".join(mix_labels)
        + f"amix=inputs={mix_count}:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[mix]"
    )
    full_voice = build / "full_voice.wav"
    run_ffmpeg([
        *inputs, "-filter_complex", ";".join(filters), "-map", "[mix]",
        "-t", f"{total:.3f}", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(full_voice),
    ])

    # 5. Final mux + libass burn-in.  Relative paths with cwd=run_dir avoid
    #    Windows drive-letter escaping inside FFmpeg filter arguments.
    final = run_dir / "final.mp4"
    run_ffmpeg([
        "-i", "build/visual_track.mp4", "-i", "build/full_voice.wav",
        "-vf", "ass=subtitles.ass:fontsdir=fonts",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-profile:v", "high", "-level", "4.1",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", "-shortest", "final.mp4",
    ], cwd=run_dir)

    info = probe_video(final)
    if not info.get("ok") or not info.get("has_audio"):
        raise AssemblyError(f"Final video is invalid: {info.get('error') or 'no audio stream'}")
    _contact_sheet(state, run_dir, run_dir / "contact_sheet.jpg")
    return {
        "final_video": str(final),
        "duration_s": float(info["duration_s"]),
        "width": int(info["width"]),
        "height": int(info["height"]),
        "fps": float(info.get("fps") or 0),
        "has_audio": bool(info.get("has_audio")),
        "size_bytes": int(info.get("size_bytes") or 0),
        "ass_path": str(run_dir / "subtitles.ass"),
    }
