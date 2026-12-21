"""Agent 5: AI Creative & Video Production.

Input : a post brief (from Agent 4), brand settings, the product (for product posts), optional voiceover approval.
Output: Content/YYYY-MM-DD/Post-N/video.mp4 (1080x1920, 9:16, H.264/AAC), thumbnail.png, caption.txt, hashtags.txt,
        voiceover.mp3 (only if ElevenLabs generation was approved and succeeded), production.json (what was made).

Credits rule: ElevenLabs is only called when `voiceover_approved=True` is passed for that post. Otherwise the
video is rendered with music and on-screen subtitles only, and production.json carries the credit estimate.
Music is synthesised here from sine tones, so it is original and free of copyright.
"""
import json
import math
import os
import re
import subprocess
import tempfile
import textwrap
from datetime import date
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFilter

from app.agents.base import Agent
from app.config import CONTENT_DIR, brand
from app.creative.thumbnail import SANS, SANS_B, SERIF, _font, _hex, _pattern

W, H, FPS = 1080, 1920, 30
ELEVEN_MODELS = {  # credits per character (ElevenLabs pricing page, checked 2026-12-21)
    "eleven_multilingual_v2": 1.0, "eleven_v3": 1.0, "eleven_flash_v2_5": 0.5, "eleven_turbo_v2_5": 0.5}
DEFAULT_VOICE_MODEL = "eleven_multilingual_v2"   # best for Roman Urdu / Urdu-English mix
VOICE_BRIEF = ("Warm, confident young Pakistani woman, conversational Urdu-English, friendly older-sister tone, "
               "medium pace, not salesy")


def estimate_credits(text: str, model: str = DEFAULT_VOICE_MODEL, takes: int = 1) -> dict:
    chars = len(text)
    per = ELEVEN_MODELS.get(model, 1.0)
    return {"model": model, "characters": chars, "credits_per_take": math.ceil(chars * per),
            "takes": takes, "total_credits": math.ceil(chars * per) * takes}


def generate_voiceover(text: str, out: Path, voice_id: str, model: str = DEFAULT_VOICE_MODEL,
                       client: httpx.Client | None = None) -> Path:
    key = os.environ["ELEVENLABS_API_KEY"]
    client = client or httpx.Client(timeout=120)
    r = client.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                    params={"output_format": "mp3_44100_128"},
                    headers={"xi-api-key": key, "accept": "audio/mpeg"},
                    json={"text": text, "model_id": model,
                          "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.2}})
    r.raise_for_status()
    out.write_bytes(r.content)
    return out


def _run(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {p.stderr[-1500:]}")


def _probe_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out)


def _scene_durations(scenes: list[dict], total: float | None) -> list[float]:
    spans = []
    for s in scenes:
        m = re.match(r"\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)", s.get("seconds", ""))
        spans.append(max(2.0, float(m.group(2)) - float(m.group(1))) if m else 5.0)
    if total:
        k = total / sum(spans)
        spans = [d * k for d in spans]
    return spans


def _split_voiceover(voiceover: str, n: int) -> list[list[str]]:
    """Split voiceover into n scene chunks, each a list of short subtitle lines."""
    sentences = [s.strip() for s in re.split(r"(?<=[.?!])\s+", voiceover) if s.strip()]
    chunks: list[list[str]] = [[] for _ in range(n)]
    total = sum(len(s) for s in sentences) or 1
    acc = 0
    for s in sentences:
        idx = min(n - 1, int(acc / total * n))
        chunks[idx].append(s)
        acc += len(s)
    out = []
    for c in chunks:
        lines = []
        for s in c:
            lines += textwrap.wrap(s, 34)
        out.append([" ".join(lines[i:i + 2]) for i in range(0, len(lines), 2)] or [""])
    return out


def _scene_background(scene: dict, idx: int, colors: dict, photo: Path | None, brand_name: str,
                      accent_swatches: list[str], sample: bool) -> Image.Image:
    """Oversized (1.15x) still for a slow push-in. Real product footage/photos replace the art when supplied."""
    bw, bh = int(W * 1.15), int(H * 1.15)
    bg, primary, accent = _hex(colors["background"]), _hex(colors["primary"]), _hex(colors["accent"])
    if photo and photo.exists():
        im = Image.open(photo).convert("RGB")
        s = max(bw / im.width, bh / im.height)
        im = im.resize((int(im.width * s), int(im.height * s)))
        im = im.crop(((im.width - bw) // 2, (im.height - bh) // 2, (im.width - bw) // 2 + bw, (im.height - bh) // 2 + bh))
    else:
        tint = tuple(int(b * 0.8 + a * 0.2) for b, a in zip(bg, accent))
        im = _pattern((bw, bh), tint, bg)
        # fabric swatches in the trend/product colours: printed panels with shadow, slightly rotated
        for k, c in enumerate(accent_swatches[:3]):
            sw_w, sw_h = 340, 820
            motif = tuple(max(0, int(v * 0.72)) for v in c)
            panel = _pattern((sw_w, sw_h), motif, c).convert("RGBA")
            pd = ImageDraw.Draw(panel)
            pd.rectangle([0, sw_h - 70, sw_w, sw_h - 40], fill=(*accent, 255))       # printed border
            for y in range(0, sw_h, 90):                                               # fold highlights
                pd.line([(0, y), (sw_w, y + 30)], fill=(255, 255, 255, 22), width=3)
            mask = Image.new("L", (sw_w, sw_h), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, sw_w, sw_h], 30, fill=255)
            panel.putalpha(mask)
            angle = (-7, 3, 8)[k] + (2 if idx % 2 else 0)
            rot = panel.rotate(angle, expand=True, resample=Image.BICUBIC)
            shadow = Image.new("RGBA", rot.size, (0, 0, 0, 0))
            shadow.putalpha(rot.split()[3].point(lambda a: int(a * 0.35)))
            shadow = shadow.filter(ImageFilter.GaussianBlur(18))
            x0, y0 = 90 + k * 320 + (idx % 2) * 30, 640 + (k % 2) * 70
            im.paste(shadow, (x0 + 18, y0 + 26), shadow)
            im.paste(rot, (x0, y0), rot)
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, bw, bh], fill=(0, 0, 0, 25))
    # headline (scene on-screen text)
    head = scene.get("on_screen_text", "")
    f = _font(SERIF, 96)
    lines = textwrap.wrap(head, 16)[:3]
    y = 250
    for ln in lines:
        tw = d.textlength(ln, font=f)
        x = (bw - tw) / 2
        d.rounded_rectangle([x - 34, y - 14, x + tw + 34, y + 112], 26, fill=(*primary, 225))
        d.text((x, y), ln, font=f, fill=(255, 255, 255))
        y += 140
    # monogram top-left + brand
    mono = "".join(w[0] for w in brand_name.split()[:2]).upper()
    d.ellipse([110, 110, 230, 230], outline=primary, width=5, fill=(255, 255, 255, 200))
    mf = _font(SERIF, 60)
    d.text((170 - d.textlength(mono, font=mf) / 2, 132), mono, font=mf, fill=primary)
    if sample:
        d.text((bw / 2 - 360, bh - 330), "SAMPLE – NOT FOR POSTING", font=_font(SANS_B, 56), fill=(200, 0, 0, 170))
    return im


def _subtitle_png(text: str, path: Path, colors: dict) -> None:
    img = Image.new("RGBA", (W, 330), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = _font(SANS_B, 50)
    lines = textwrap.wrap(text, 30)[:3]
    y = 330 - 20 - 66 * len(lines)
    for ln in lines:
        tw = d.textlength(ln, font=f)
        x = (W - tw) / 2
        d.rounded_rectangle([x - 22, y - 8, x + tw + 22, y + 62], 16, fill=(*_hex(colors["text"]), 200))
        d.text((x, y), ln, font=f, fill=(255, 255, 255))
        y += 66
    img.save(path)


def _end_card(colors: dict, brand_name: str, cta: str, whatsapp: str, path: Path) -> None:
    primary, accent = _hex(colors["primary"]), _hex(colors["accent"])
    im = Image.new("RGB", (int(W * 1.15), int(H * 1.15)), primary)
    d = ImageDraw.Draw(im)
    cx = im.width // 2
    d.ellipse([cx - 150, 600, cx + 150, 900], outline=accent, width=8)
    mono = "".join(w[0] for w in brand_name.split()[:2]).upper()
    mf = _font(SERIF, 150)
    d.text((cx - d.textlength(mono, font=mf) / 2, 650), mono, font=mf, fill=accent)
    bf = _font(SERIF, 90)
    d.text((cx - d.textlength(brand_name, font=bf) / 2, 980), brand_name, font=bf, fill=(255, 255, 255))
    cf = _font(SANS, 48)
    y = 1160
    for ln in textwrap.wrap(cta, 32)[:3]:
        d.text((cx - d.textlength(ln, font=cf) / 2, y), ln, font=cf, fill=(255, 255, 255))
        y += 66
    wf = _font(SANS_B, 46)
    label = "WhatsApp: " + whatsapp.replace("https://", "")
    d.text((cx - d.textlength(label, font=wf) / 2, y + 60), label, font=wf, fill=accent)
    im.save(path)


def synth_music(out: Path, seconds: float) -> Path:
    """Original ambient pad (sine chords + soft pulse). Copyright-free because it is generated here."""
    chords = [(220.0, 277.18, 329.63), (196.0, 246.94, 293.66), (174.61, 220.0, 261.63), (196.0, 246.94, 329.63)]
    seg = 4.0
    parts = []
    for i, (a, b, c) in enumerate(chords):
        parts.append(f"if(between(mod(t,{seg*4}),{i*seg},{(i+1)*seg}),"
                     f"0.05*sin(2*PI*{a}*t)+0.04*sin(2*PI*{b}*t)+0.035*sin(2*PI*{c}*t)+0.02*sin(2*PI*{a*2}*t),0)")
    expr = "(" + "+".join(parts) + ")*(0.85+0.15*sin(2*PI*0.5*t))"
    _run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d={seconds:.2f}",
          "-af", f"lowpass=f=2500,afade=t=in:d=1.5,afade=t=out:st={max(0, seconds-2):.2f}:d=2,aecho=0.8:0.7:60:0.3",
          "-c:a", "aac", "-b:a", "128k", str(out)])
    return out


def render_video(post: dict, out_dir: Path, *, product: dict | None = None, voiceover_mp3: Path | None = None) -> dict:
    b = brand()
    colors, brand_name = b["colors"], b["brand_name"]
    scenes = post["scenes"]
    sample = bool(product and product.get("is_sample"))
    photos = [Path(p) for p in (product or {}).get("photos", [])]
    swatch_names = (product or {}).get("colors") or []
    named = {"mint green": "#A8D5BA", "powder blue": "#A9C8E8", "butter yellow": "#F3E2A0", "tea pink": "#E8B4B8",
             "ivory": "#F4EBDD", "coral": "#F08A6C", "mustard": "#D9A520", "white": "#FFFFFF", "emerald": "#2E8B57"}
    swatches = [_hex(named[c]) for c in swatch_names if c in named] or \
               [_hex(v) for v in ("#A9C8E8", "#A8D5BA", "#E8B4B8")]

    vo_len = _probe_duration(voiceover_mp3) if voiceover_mp3 else None
    durs = _scene_durations(scenes, (vo_len + 0.8) if vo_len else None)
    end_dur = 3.0
    subs = _split_voiceover(post["voiceover"], len(scenes))
    xf = 0.5
    tmp = Path(tempfile.mkdtemp(prefix="render_"))
    clips = []
    for i, (scene, dur) in enumerate(zip(scenes, durs)):
        bg = tmp / f"bg{i}.jpg"
        _scene_background(scene, i, colors, photos[i % len(photos)] if photos else None, brand_name, swatches, sample).save(bg, quality=92)
        frames = int((dur + xf) * FPS)
        zin = i % 2 == 0
        z = f"min(1.0+0.12*on/{frames},1.12)" if zin else f"max(1.12-0.12*on/{frames},1.0)"
        inputs = ["-i", str(bg)]
        filt = [f"[0:v]scale={int(W*1.15)}:{int(H*1.15)},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},format=yuv420p[v0]"]
        last = "v0"
        lines = subs[i]
        seg = (dur + xf) / max(1, len(lines))
        for j, line in enumerate(lines):
            if not line:
                continue
            png = tmp / f"sub{i}_{j}.png"
            _subtitle_png(line, png, colors)
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur + xf:.3f}", "-i", str(png)]
            a, bnd = j * seg, (j + 1) * seg
            filt.append(f"[{j+1}:v]format=rgba,fade=t=in:st={a:.2f}:d=0.25:alpha=1,fade=t=out:st={bnd-0.2:.2f}:d=0.2:alpha=1[s{j}];"
                        f"[{last}][s{j}]overlay=0:{H-560}:enable='between(t,{a:.2f},{bnd:.2f})'[o{j}]")
            last = f"o{j}"
        clip = tmp / f"clip{i}.mp4"
        _run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filt), "-map", f"[{last}]", "-t", f"{dur + xf:.3f}",
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS), str(clip)])
        clips.append((clip, dur + xf))
    end_png = tmp / "end.jpg"
    _end_card(colors, brand_name, post["cta"], b["sales_channels"]["whatsapp"], end_png)
    end_clip = tmp / "end.mp4"
    ef = int((end_dur + xf) * FPS)
    _run(["ffmpeg", "-y", "-i", str(end_png),
          "-filter_complex", f"zoompan=z='min(1.0+0.06*on/{ef},1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={ef}:s={W}x{H}:fps={FPS},format=yuv420p",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(end_clip)])
    clips.append((end_clip, end_dur + xf))

    # join with crossfades
    transitions = ["fade", "slideleft", "smoothup", "circleopen", "fadeblack", "wipeleft"]
    inputs, chain, offset, prev = [], [], 0.0, "0:v"
    for k, (c, _) in enumerate(clips):
        inputs += ["-i", str(c)]
    for k in range(1, len(clips)):
        offset += clips[k - 1][1] - xf
        out = f"x{k}"
        chain.append(f"[{prev}][{k}:v]xfade=transition={transitions[k % len(transitions)]}:duration={xf}:offset={offset:.3f}[{out}]")
        prev = out
    total = sum(d for _, d in clips) - xf * (len(clips) - 1)
    silent = tmp / "silent.mp4"
    _run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(chain), "-map", f"[{prev}]",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(silent)])

    music = synth_music(tmp / "music.m4a", total)
    out = out_dir / "video.mp4"
    if voiceover_mp3:
        _run(["ffmpeg", "-y", "-i", str(silent), "-i", str(music), "-i", str(voiceover_mp3), "-filter_complex",
              "[1:a]volume=0.35[m];[2:a]adelay=400|400,volume=1.0[v];[m][v]amix=inputs=2:duration=first:normalize=0[a]",
              "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest",
              "-movflags", "+faststart", str(out)])
    else:
        _run(["ffmpeg", "-y", "-i", str(silent), "-i", str(music), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
              "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)])
    return {"video": str(out), "duration_s": round(_probe_duration(out), 2), "resolution": f"{W}x{H}",
            "has_voiceover": bool(voiceover_mp3), "music": "original synthesised ambient pad (no copyright)",
            "uses_real_product_photos": bool(photos), "sample_watermark": sample}


class VideoProducer(Agent):
    name = "video_producer"
    max_attempts = 1

    def execute(self, run_date: date, post: dict, asset_dir: str, product: dict | None = None,
                voiceover_approved: bool = False, voice_id: str | None = None):
        out_dir = Path(asset_dir)
        est = estimate_credits(post["voiceover"])
        vo = None
        vo_status = "not generated: waiting for owner approval of ElevenLabs credits"
        if voiceover_approved:
            if not (os.getenv("ELEVENLABS_API_KEY") and (voice_id or os.getenv("ELEVENLABS_VOICE_ID"))):
                vo_status = "not generated: ELEVENLABS_API_KEY or ELEVENLABS_VOICE_ID missing"
            else:
                vo = generate_voiceover(post["voiceover"], out_dir / "voiceover.mp3", voice_id or os.environ["ELEVENLABS_VOICE_ID"])
                vo_status = "generated"
        result = render_video(post, out_dir, product=product, voiceover_mp3=vo)
        prod = {"voiceover": {"status": vo_status, "voice_brief": VOICE_BRIEF, "estimate": est}, **result}
        (out_dir / "production.json").write_text(json.dumps(prod, indent=2))
        return prod, (0, 0)
