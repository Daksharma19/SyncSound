"""Generate the SyncSound tray icon programmatically with Pillow."""
from __future__ import annotations

import os

from PIL import Image, ImageDraw


def _draw_speaker(draw: ImageDraw.ImageDraw, size: int, fg: tuple) -> None:
    """Draw a simple speaker + sound-wave glyph centered in a square canvas."""
    s = size
    # Speaker body (rectangle) + cone (triangle)
    body_left = int(s * 0.20)
    body_top = int(s * 0.38)
    body_right = int(s * 0.34)
    body_bottom = int(s * 0.62)
    draw.rectangle([body_left, body_top, body_right, body_bottom], fill=fg)

    cone = [
        (body_right, body_top),
        (int(s * 0.50), int(s * 0.24)),
        (int(s * 0.50), int(s * 0.76)),
        (body_right, body_bottom),
    ]
    draw.polygon(cone, fill=fg)

    # Two sound waves (arcs)
    for i, frac in enumerate((0.60, 0.74)):
        bbox = [
            int(s * (0.40 + i * 0.06)),
            int(s * (0.34 - i * 0.04)),
            int(s * (0.40 + frac)),
            int(s * (0.66 + i * 0.04)),
        ]
        draw.arc(bbox, start=-55, end=55, fill=fg, width=max(2, s // 32))


def make_icon(size: int = 256) -> Image.Image:
    """Return an RGBA Image of the SyncSound speaker icon."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded background circle
    pad = int(size * 0.04)
    draw.ellipse([pad, pad, size - pad, size - pad], fill=(37, 99, 235, 255))

    _draw_speaker(draw, size, (255, 255, 255, 255))
    return img


def ensure_icon_file(path: str) -> str:
    """Create an .ico file at `path` if it does not exist; return the path."""
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img = make_icon(256)
        img.save(path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
    return path


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out = ensure_icon_file(os.path.join(here, "icon.ico"))
    print(f"Wrote {out}")
