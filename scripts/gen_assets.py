"""Generate the bundled, original category artwork (abstract, no photos)."""

from __future__ import annotations

import math
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).parent.parent / "custom_components" / "curator" / "assets"
W, H = 1280, 720
PALETTES = {
    "news": ((28, 42, 74), (70, 110, 180)),
    "local": ((20, 70, 80), (60, 160, 150)),
    "world": ((16, 50, 100), (40, 150, 200)),
    "business": ((18, 60, 50), (80, 170, 110)),
    "technology": ((40, 30, 90), (110, 100, 220)),
    "ai": ((60, 20, 90), (190, 80, 210)),
    "security": ((30, 30, 40), (200, 70, 70)),
    "ev": ((10, 60, 70), (90, 210, 170)),
    "smart-home": ((20, 60, 100), (250, 170, 60)),
    "sports": ((90, 40, 10), (240, 140, 40)),
    "entertainment": ((90, 20, 60), (240, 90, 130)),
    "science": ((10, 30, 70), (90, 190, 240)),
    "health": ((10, 70, 60), (120, 210, 190)),
}


def make(slug: str, dark: tuple[int, int, int], light: tuple[int, int, int]) -> None:
    rng = random.Random(slug)
    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        for x in range(W):
            t = (x / W * 0.6 + y / H * 0.4)
            px[x, y] = tuple(int(dark[i] + (light[i] - dark[i]) * t) for i in range(3))
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for _ in range(9):
        r = rng.randint(80, 320)
        cx, cy = rng.randint(0, W), rng.randint(0, H)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*light, rng.randint(18, 50)))
    for i in range(7):
        y0 = H * (0.25 + 0.1 * i)
        pts = [(x, y0 + math.sin(x / 140 + i + rng.random()) * 40) for x in range(0, W + 40, 40)]
        draw.line(pts, fill=(255, 255, 255, 26), width=3)
    overlay = overlay.filter(ImageFilter.GaussianBlur(6))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    img.save(OUT / f"category-{slug}.webp", "WEBP", quality=80)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for slug, (dark, light) in PALETTES.items():
        make(slug, dark, light)
