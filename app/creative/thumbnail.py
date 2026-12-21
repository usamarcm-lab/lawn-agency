"""Cover / thumbnail renderer (1080x1920, brand colours). Pure Pillow, no external services.
Product covers should be composited over the brand's real product photo once one is supplied."""
import math
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_DIR = Path("/usr/share/fonts/truetype")
SERIF = FONT_DIR / "liberation/LiberationSerif-Bold.ttf"
SANS = FONT_DIR / "dejavu/DejaVuSans.ttf"
SANS_B = FONT_DIR / "dejavu/DejaVuSans-Bold.ttf"
W, H = 1080, 1920


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _font(path: Path, size: int):
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def _pattern(size, color, bg):
    """Soft floral-ish motif drawn at quarter size then upscaled (original artwork, not a product image)."""
    w, h = size[0] // 4, size[1] // 4
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    for gy in range(0, h + 60, 60):
        for gx in range(0, w + 60, 60):
            ox = gx + (30 if (gy // 60) % 2 else 0)
            for k in range(6):
                a = k * math.pi / 3
                cx, cy = ox + 10 * math.cos(a), gy + 10 * math.sin(a)
                d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], outline=color, width=1)
            d.ellipse([ox - 3, gy - 3, ox + 3, gy + 3], fill=color)
    return img.resize(size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(1))


def render_cover(out: Path, *, title: str, kicker: str, brand_name: str, colors: dict,
                 product_photo: Path | None = None, sample_watermark: bool = False) -> Path:
    bg, primary, accent, text = (_hex(colors[k]) for k in ("background", "primary", "accent", "text"))
    if product_photo and Path(product_photo).exists():
        base = Image.open(product_photo).convert("RGB")
        scale = max(W / base.width, H / base.height)
        base = base.resize((int(base.width * scale), int(base.height * scale)))
        left, top = (base.width - W) // 2, (base.height - H) // 2
        img = base.crop((left, top, left + W, top + H))
    else:
        tint = tuple(int(b * 0.85 + a * 0.15) for b, a in zip(bg, accent))
        img = _pattern((W, H), tint, bg)
    d = ImageDraw.Draw(img, "RGBA")

    # bottom panel
    d.rectangle([0, 1080, W, H], fill=(*primary, 235))
    d.line([(90, 1140), (W - 90, 1140)], fill=accent, width=3)
    d.text((90, 1170), kicker.upper(), font=_font(SANS_B, 38), fill=accent)
    y = 1240
    f = _font(SERIF, 92)
    for line in textwrap.wrap(title, width=19)[:5]:
        d.text((90, y), line, font=f, fill=(255, 255, 255))
        y += 108
    d.text((90, H - 150), brand_name, font=_font(SERIF, 54), fill=accent)
    d.text((90, H - 84), "Swipe • Save • Share", font=_font(SANS, 32), fill=(255, 255, 255, 200))

    # top monogram
    d.ellipse([W // 2 - 90, 140, W // 2 + 90, 320], outline=primary, width=6)
    mono = "".join(w[0] for w in brand_name.split()[:2]).upper()
    mf = _font(SERIF, 96)
    tw = d.textlength(mono, font=mf)
    d.text((W // 2 - tw / 2, 170), mono, font=mf, fill=primary)

    if sample_watermark:
        wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        wd = ImageDraw.Draw(wm)
        wf = _font(SANS_B, 58)
        label = "SAMPLE – NOT FOR POSTING"
        wd.text(((W - wd.textlength(label, font=wf)) / 2, 730), label, font=wf, fill=(200, 0, 0, 150))
        img = Image.alpha_composite(img.convert("RGBA"), wm.rotate(15, center=(W // 2, 760))).convert("RGB")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out
