"""Make the launcher icons for the native JARVIS Remote apps (needs Pillow).

Usage: python mobile/scripts/make_icons.py android|ios
The art matches the phone-app icon drawn by app/remote/server.py::_make_icon.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]


def make_icon(size: int) -> Image.Image:
    c = size / 2.0
    scale = size / 512.0
    img = Image.new("RGB", (size, size), (3, 7, 12))
    glow = Image.new("RGB", (size, size), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    r = 130 * scale
    gd.ellipse((c - r, c - r, c + r, c + r), fill=(0, 150, 200))
    glow = glow.filter(ImageFilter.GaussianBlur(max(1, 46 * scale)))
    img = Image.blend(img, glow, 0.6)
    d = ImageDraw.Draw(img)
    for radius, width, col in ((224, 10, (0, 212, 255)), (172, 7, (140, 235, 255)), (120, 5, (0, 170, 215))):
        rr = radius * scale
        d.ellipse((c - rr, c - rr, c + rr, c + rr), outline=col, width=max(1, int(width * scale)))
    for angle in range(0, 360, 12):
        rad = math.radians(angle)
        x1, y1 = c + 196 * scale * math.cos(rad), c + 196 * scale * math.sin(rad)
        x2, y2 = c + 216 * scale * math.cos(rad), c + 216 * scale * math.sin(rad)
        d.line((x1, y1, x2, y2), fill=(0, 212, 255), width=max(1, int(5 * scale)))
    rr = 82 * scale
    d.ellipse((c - rr, c - rr, c + rr, c + rr), fill=(110, 235, 255))
    rr = 48 * scale
    d.ellipse((c - rr, c - rr, c + rr, c + rr), fill=(245, 254, 255))
    return img


def android() -> None:
    res = ROOT / "android" / "app" / "src" / "main" / "res"
    for folder, size in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
        out = res / f"mipmap-{folder}" / "ic_launcher.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        make_icon(size).save(out, format="PNG")
    print("Android icons written to", res)


def ios() -> None:
    folder = ROOT / "ios" / "JarvisRemote" / "Assets.xcassets" / "AppIcon.appiconset"
    folder.mkdir(parents=True, exist_ok=True)
    make_icon(1024).save(folder / "icon-1024.png", format="PNG")
    (folder / "Contents.json").write_text(json.dumps({
        "images": [{"idiom": "universal", "platform": "ios", "size": "1024x1024", "filename": "icon-1024.png"}],
        "info": {"author": "xcode", "version": 1},
    }, indent=2), encoding="utf-8")
    (folder.parent / "Contents.json").write_text(
        json.dumps({"info": {"author": "xcode", "version": 1}}, indent=2), encoding="utf-8")
    print("iOS icons written to", folder)


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else ""
    if which == "android":
        android()
    elif which == "ios":
        ios()
    else:
        raise SystemExit("usage: make_icons.py android|ios")
