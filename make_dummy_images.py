#!/usr/bin/env python3
"""Create dummy images in img/<MM>_<month>/ (4 each) and img/cover/ (1).

Folders that already contain images are left untouched, so real images are never overwritten.
"""
import os

from PIL import Image, ImageDraw, ImageFont

from make_calendar import SEASONS, MONTHS, month_dir, season_spans

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "img")
EXTS = (".png", ".jpg", ".jpeg")


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def dummy(path, size, colour, text, sub):
    img = Image.new("RGB", size, colour)
    d = ImageDraw.Draw(img)
    w, h = size
    d.line((0, 0, w, h), fill="white", width=max(2, w // 300))
    d.line((0, h, w, 0), fill="white", width=max(2, w // 300))
    for t, fs, y in ((text, h // 6, h * 0.40), (sub, h // 12, h * 0.62)):
        f = font(fs)
        box = d.textbbox((0, 0), t, font=f)
        d.text(((w - box[2]) / 2, y), t, fill="white", font=f, stroke_width=3, stroke_fill="#00000080")
    img.save(path)


def fill(folder, specs):
    img_dir = os.path.join(ROOT, folder)
    os.makedirs(img_dir, exist_ok=True)
    if any(f.lower().endswith(EXTS) for f in os.listdir(img_dir)):
        print("skip (has images):", img_dir)
        return
    for name, size, colour, text, sub in specs:
        dummy(os.path.join(img_dir, name), size, colour, text, sub)
    print("created:", img_dir)


def main():
    fill("cover", [("cover.png", (2100, 1485), "#7A8FA6", "COVER", "dummy title image")])
    for m in range(1, 13):
        season = season_spans(2027, m)[1]
        colour = SEASONS[season][2]
        fill(month_dir(m), [(f"{i}.png", (1500, 1000), colour, f"{MONTHS[m - 1]} {i}", "dummy image")
                            for i in range(1, 5)])


if __name__ == "__main__":
    main()
