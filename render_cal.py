#!/usr/bin/env python3
"""Kita calendar generator: A3 portrait, top half artwork, bottom half month grid.

Usage: python3 render_cal.py [--year 2027] [--out calendar_2027.pdf]
Artwork (any aspect ratio, cropped to fill; files are used in alphabetical order):
  img/cover/                1 cover image
  img/01_januar/            4 images per month (01_januar ... 12_dezember)
Run make_dummy_images.py to create dummy images, then replace them with real ones.
Public holidays and observances: common_holiday.json. Closing days: kita_holiday.json.
"""
import argparse
import calendar
import functools
import io
import json
import math
import os
import random
from datetime import date, timedelta

from PIL import Image, ImageOps
from reportlab.lib.colors import HexColor, white
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

MM = 72 / 25.4
PAGE_W, PAGE_H = 297 * MM, 420 * MM
PHOTO_W, PHOTO_H = 114 * MM, 76 * MM  # month photo size on the page
PHOTO_ASPECT = PHOTO_W / PHOTO_H
COVER_ASPECT = PAGE_W / (PAGE_H / 2)

MONTHS = ["JANUAR", "FEBRUAR", "MÄRZ", "APRIL", "MAI", "JUNI", "JULI", "AUGUST",
          "SEPTEMBER", "OKTOBER", "NOVEMBER", "DEZEMBER"]
WEEKDAYS = ["MONTAG", "DIENSTAG", "MITTWOCH", "DONNERSTAG", "FREITAG", "SAMSTAG", "SONNTAG"]
# weekday column colours (as in the example): Mo orange, Di yellow, Mi green, Do blue, Fr red, Sa/So grey
COL = ["#EE8A1E", "#F7D21E", "#7FB36B", "#3B7FC4", "#D1353A", "#8E8E8E", "#8E8E8E"]

# day bubble colours: Kita closing day grey-blue, public holiday orange-red, other notable day blue
BUBBLE = {"kita": "#D3D9E3", "holiday": "#F5A98A", "other": "#B3D0F0"}

# season: (label, main colour, dark colour, light background)
SEASONS = {
    "winter": ("WINTER", "#3B7FC4", "#2A5F9A", "#E3EEF9"),
    "spring": ("FRÜHLING", "#6BAE4F", "#4A8A33", "#E6F3DF"),
    "summer": ("SOMMER", "#F2B705", "#C48F00", "#FFF4CC"),
    "autumn": ("HERBST", "#EE7A22", "#C65D0E", "#FDEBDA"),
}


# astronomical season starts (month, day); approximate fixed dates, fine for a wall calendar
SEASON_STARTS = [((3, 20), "spring"), ((6, 21), "summer"), ((9, 23), "autumn"), ((12, 21), "winter")]


def season_on(d):
    cur = "winter"
    for (m, day), name in SEASON_STARTS:
        if (d.month, d.day) >= (m, day):
            cur = name
    return cur


def season_spans(year, month):
    """Seasons present in a month, in order, plus the main one (most days)."""
    days = {}
    for n in range(1, calendar.monthrange(year, month)[1] + 1):
        days.setdefault(season_on(date(year, month, n)), 0)
        days[season_on(date(year, month, n))] += 1
    return list(days), max(days, key=days.get)


def easter(year):
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


HERE = os.path.dirname(os.path.abspath(__file__))


@functools.cache
def load_json(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return json.load(f)


def resolve_year(value):
    """calendar.json year: a number, or "next" (the default) = the year after the current one."""
    return date.today().year + 1 if value in (None, "next") else int(value)


def img_settings():
    """img.json (written by generate_calendar.py); everything is optional, so a missing file is fine."""
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "img.json")):
        return load_json("img.json")
    return {"images": {}}


def rule_date(year, rule):
    """Resolve one date rule of common_holiday.json to a date in `year`."""
    if "fixed" in rule:
        m, d = rule["fixed"].split("-")
        return date(year, int(m), int(d))
    if "easter" in rule:
        return easter(year) + timedelta(days=rule["easter"])
    if "nth_weekday" in rule:
        month, wd, n = rule["nth_weekday"]
        first = date(year, month, 1)
        return first + timedelta(days=(wd - first.weekday()) % 7 + 7 * (n - 1))
    if "advent" in rule:  # 4th Advent = last Sunday before Dec 25
        xmas = date(year, 12, 25)
        adv4 = xmas - timedelta(days=(xmas.weekday() + 1) % 7 or 7)
        return adv4 - timedelta(days=7 * (4 - rule["advent"]))
    raise ValueError(f"unknown date rule: {rule}")


def events_for(year):
    """{date: [(text, kind)]} with kind kita | holiday | other, from common_holiday.json and kita_holiday.json."""
    ev = {}
    for rule in load_json("common_holiday.json")["holidays"]:
        ev.setdefault(rule_date(year, rule), []).append((rule["name"], "holiday" if rule["holiday"] else "other"))
    for item in load_json("kita_holiday.json")["closing_days"]:
        start = date.fromisoformat(item.get("from", item.get("date")))
        end = date.fromisoformat(item.get("to", item.get("date")))
        for n in range((end - start).days + 1):
            ev.setdefault(start + timedelta(days=n), []).insert(0, (item["name"], "kita"))  # first = bottom bubble
    for d, items in ev.items():  # the Kita is closed on public holidays that fall on a weekday
        if d.weekday() < 5 and any(k == "holiday" for _, k in items) and not any(k == "kita" for _, k in items):
            items.insert(0, ("Kita zu", "kita"))
    return ev


# ---------------------------------------------------------------- placeholder art
def hexc(c):
    return HexColor(c)


def cloud(c, x, y, s, col="#FFFFFF"):
    c.setFillColor(hexc(col))
    for dx, dy, r in [(0, 0, 1), (1.0, 0.25, 1.3), (2.1, 0, 1.1), (1.0, -0.2, 1.1)]:
        c.circle(x + dx * s, y + dy * s, r * s, stroke=0, fill=1)


def tree(c, x, y, h, crown, trunk="#7A4B25", style="round"):
    c.setFillColor(hexc(trunk))
    c.rect(x - h * 0.05, y, h * 0.1, h * 0.45, stroke=0, fill=1)
    c.setFillColor(hexc(crown))
    if style == "round":
        c.circle(x, y + h * 0.62, h * 0.34, stroke=0, fill=1)
        c.circle(x - h * 0.2, y + h * 0.5, h * 0.22, stroke=0, fill=1)
        c.circle(x + h * 0.2, y + h * 0.5, h * 0.22, stroke=0, fill=1)
    else:  # fir
        for i in range(3):
            w = h * (0.32 - i * 0.07)
            yy = y + h * (0.3 + i * 0.22)
            p = c.beginPath()
            p.moveTo(x - w, yy)
            p.lineTo(x + w, yy)
            p.lineTo(x, yy + h * 0.32)
            p.close()
            c.drawPath(p, stroke=0, fill=1)


def flower(c, x, y, r, petal, centre="#FFD43B"):
    c.setFillColor(hexc(petal))
    for i in range(6):
        a = i * math.pi / 3
        c.circle(x + math.cos(a) * r, y + math.sin(a) * r, r * 0.65, stroke=0, fill=1)
    c.setFillColor(hexc(centre))
    c.circle(x, y, r * 0.6, stroke=0, fill=1)


def sun(c, x, y, r):
    c.setStrokeColor(hexc("#FFC400"))
    c.setLineWidth(r * 0.14)
    for i in range(14):
        a = i * 2 * math.pi / 14
        c.line(x + math.cos(a) * r * 1.25, y + math.sin(a) * r * 1.25,
               x + math.cos(a) * r * 1.7, y + math.sin(a) * r * 1.7)
    c.setFillColor(hexc("#FFD43B"))
    c.circle(x, y, r, stroke=0, fill=1)


def leaf(c, x, y, s, col, rot):
    c.saveState()
    c.translate(x, y)
    c.rotate(rot)
    c.setFillColor(hexc(col))
    c.ellipse(-s, -s * 0.55, s, s * 0.55, stroke=0, fill=1)
    c.setStrokeColor(hexc("#00000030"))
    c.setLineWidth(1)
    c.line(-s, 0, s, 0)
    c.restoreState()


def snowflake(c, x, y, r):
    c.setStrokeColor(white)
    c.setLineWidth(r * 0.14)
    for i in range(3):
        a = i * math.pi / 3
        c.line(x - math.cos(a) * r, y - math.sin(a) * r, x + math.cos(a) * r, y + math.sin(a) * r)


def draw_art(c, month, x, y, w, h, season, gh=0.35):
    """Improvised scene per month, clipped into the rectangle (x, y, w, h).

    gh: ground height as a fraction of h. Trees are always rooted in the ground."""
    k = gh / 0.35  # scale for trees and ground decoration
    rnd = random.Random(month * 7919)
    c.saveState()
    p = c.beginPath()
    p.rect(x, y, w, h)
    c.clipPath(p, stroke=0, fill=0)
    sky = {"winter": "#BFDDF5", "spring": "#CDEBFA", "summer": "#9FD8F7", "autumn": "#FCE3C4"}[season]
    ground = {"winter": "#F4F8FC", "spring": "#8CC96B", "summer": "#9BD05A", "autumn": "#C98A3C"}[season]
    c.setFillColor(hexc(sky))
    c.rect(x, y, w, h, stroke=0, fill=1)
    c.translate(x, y)

    for i in range(4):
        cloud(c, rnd.uniform(0.05, 0.9) * w, h * rnd.uniform(0.72, 0.92), h * 0.03)
    if season in ("summer", "spring"):
        sun(c, w * 0.85, h * 0.8, h * 0.07)

    # hills
    c.setFillColor(hexc(ground))
    hill = c.beginPath()
    hill.moveTo(0, 0)
    hill.lineTo(0, h * gh)
    for i in range(0, 101):
        t = i / 100
        hill.lineTo(t * w, h * (gh + 0.07 * k * math.sin(t * 7 + month)))
    hill.lineTo(w, 0)
    hill.close()
    c.drawPath(hill, stroke=0, fill=1)

    # trees
    crowns = {"winter": "#2F6E4B", "spring": "#7DC95E", "summer": "#3E9B3E",
              "autumn": ["#E8731A", "#F2A31B", "#C94F12"]}[season]
    for i in range(7):
        tx = w * (0.08 + i * 0.14) + rnd.uniform(-20, 20)
        th = h * rnd.uniform(0.35, 0.5) * (0.6 + 0.4 * k)
        col = rnd.choice(crowns) if isinstance(crowns, list) else crowns
        tree(c, tx, h * (gh - 0.13 * k + rnd.uniform(0, 0.05 * k)), th, col, style="fir" if season == "winter" else "round")

    # foreground decoration
    if season == "spring":
        for i in range(40):
            flower(c, rnd.uniform(0, w), rnd.uniform(0, h * 0.2 * k), h * 0.012,
                   rnd.choice(["#FF8FB1", "#FFFFFF", "#FFB347", "#C28AF2"]))
    elif season == "summer":
        for i in range(30):
            flower(c, rnd.uniform(0, w), rnd.uniform(0, h * 0.2 * k), h * 0.015,
                   rnd.choice(["#FFE066", "#FF6B6B", "#FFFFFF"]), "#C47A00")
    elif season == "autumn":
        for i in range(70):
            leaf(c, rnd.uniform(0, w), rnd.uniform(0, h * 0.9), h * 0.016,
                 rnd.choice(["#E8731A", "#F2A31B", "#C94F12", "#B5381A"]), rnd.uniform(0, 360))
    else:
        for i in range(90):
            snowflake(c, rnd.uniform(0, w), rnd.uniform(0, h), h * rnd.uniform(0.008, 0.02))
    c.restoreState()


def image_adjust(path):
    """Rotation, zoom and crop offsets for one image from img.json (key: folder/filename)."""
    key = "/".join(os.path.normpath(path).split(os.sep)[-2:])
    return img_settings()["images"].get(key, {})


def crop_box(iw, ih, aspect, zoom=1, off_x=0, off_y=0):
    """Visible part (left, top, right, bottom) of an iw x ih image shown in a frame of `aspect`.

    zoom 1 = the frame is filled with the largest possible part of the image, larger = closer.
    off_x / off_y: -1 = left / top edge, 0 = centre, 1 = right / bottom edge."""
    if iw / ih > aspect:
        vw, vh = ih * aspect, ih
    else:
        vw, vh = iw, iw / aspect
    vw, vh = vw / zoom, vh / zoom
    left = (iw - vw) / 2 * (1 + off_x)
    top = (ih - vh) / 2 * (1 + off_y)
    return left, top, left + vw, top + vh


def load_crop(path, aspect, max_px=1800, adjust=None):
    """The image cropped to `aspect` as a PIL image (img.json settings applied), at most max_px wide/high."""
    a = image_adjust(path) if adjust is None else adjust
    pil = ImageOps.exif_transpose(Image.open(path)).convert("RGB")  # honour camera rotation
    if a.get("rotate"):
        pil = pil.rotate(-a["rotate"], expand=True)  # img.json: clockwise
    box = crop_box(*pil.size, aspect, a.get("zoom", 1), a.get("offset_x", 0), a.get("offset_y", 0))
    pil = pil.crop(tuple(round(v) for v in box))
    pil.thumbnail((max_px, max_px), Image.LANCZOS)  # keep the PDF small
    return pil


def draw_pil(c, pil, x, y, w, h):
    buf = io.BytesIO()
    pil.save(buf, "JPEG", quality=88)  # embedded as JPEG, not raw pixels
    buf.seek(0)
    c.drawImage(ImageReader(buf), x, y, w, h)


def draw_artwork(c, path, x, y, w, h, max_px=1800, adjust=None):
    """Draw the image cropped to fill (x, y, w, h). adjust: dict from img.json (default: by path)."""
    draw_pil(c, load_crop(path, w / h, max_px, adjust), x, y, w, h)


def month_dir(month):
    return f"{month:02d}_{MONTHS[month - 1].lower().replace('ä', 'ae')}"


def images_in(art_dir, folder, limit):
    """Enabled image files in <art_dir>/<folder>, alphabetical, at most `limit`."""
    d = os.path.join(art_dir, folder)
    if not os.path.isdir(d):
        return []
    files = sorted(f for f in os.listdir(d) if f.lower().endswith((".png", ".jpg", ".jpeg")))
    off = img_settings()["images"]
    files = [f for f in files if not off.get(f"{folder}/{f}", {}).get("disabled")]  # disabled in the editor
    return [os.path.join(d, f) for f in files[:limit]]


def draw_photos(c, paths, x, y, w, h):
    """Four photos as slightly tilted prints with a white border, 2x2 in the rectangle.

    The tilt of the photo itself is applied with a high quality resampling (not by rotating the
    page), because PDF viewers draw rotated bitmaps with jagged lines. The rotated photo is
    embedded upright with white corners; the frame is big enough to hide them."""
    pw, ph = PHOTO_W, PHOTO_H
    side, top, bot = 4 * MM, 5.5 * MM, 10 * MM   # top margin must cover the white corners of the tilted image
    fw, fh = pw + 2 * side, ph + top + bot
    dy = -fh / 2 + bot + ph / 2                  # photo centre relative to the frame centre
    # (centre x fraction, centre y fraction, rotation in degrees, counter-clockwise)
    slots = [(0.27, 0.75, 2.0), (0.73, 0.76, -2.5), (0.27, 0.30, -1.5), (0.73, 0.29, 2.5)]
    for path, (fx, fy, rot) in zip(paths, slots):
        c.saveState()
        c.translate(x + w * fx, y + h * fy)
        c.saveState()
        c.rotate(rot)
        c.saveState()                                          # soft shadow
        c.setFillColor(HexColor("#000000"))
        c.setFillAlpha(0.18)
        c.roundRect(-fw / 2 + 1.5 * MM, -fh / 2 - 1.5 * MM, fw, fh, 1 * MM, stroke=0, fill=1)
        c.restoreState()
        c.setFillColor(white)
        c.roundRect(-fw / 2, -fh / 2, fw, fh, 1 * MM, stroke=0, fill=1)
        c.restoreState()
        # tilted photo, drawn upright
        pil = load_crop(path, pw / ph)
        tilted = pil.rotate(rot, resample=Image.BICUBIC, expand=True, fillcolor=(255, 255, 255))
        k = pw / pil.width                                     # points per pixel
        a = math.radians(rot)
        cx, cy = -dy * math.sin(a), dy * math.cos(a)           # photo centre on the page
        draw_pil(c, tilted, cx - tilted.width * k / 2, cy - tilted.height * k / 2, tilted.width * k, tilted.height * k)
        # a thin vector line in the frame colour along the photo edge smooths it further
        c.rotate(rot)
        c.setStrokeColor(white)
        c.setLineWidth(0.6 * MM)
        c.rect(-pw / 2, -fh / 2 + bot, pw, ph, stroke=1, fill=0)
        c.restoreState()


# ---------------------------------------------------------------- calendar page
def fonts():
    cands = [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for reg, bold in cands:
        if os.path.exists(reg) and os.path.exists(bold):
            pdfmetrics.registerFont(TTFont("Body", reg))
            pdfmetrics.registerFont(TTFont("BodyBold", bold))
            return "Body", "BodyBold"
    return "Helvetica", "Helvetica-Bold"


def tally(c, x, y, n, col, h):
    """Tally marks in groups of five, as on the example page."""
    c.setStrokeColor(hexc(col))
    c.setLineWidth(h * 0.18)
    c.setLineCap(1)
    for i in range(n):
        gx = x + (i // 5) * h * 2.6 + (i % 5) * h * 0.4  # clear gap between groups of five
        c.line(gx, y, gx, y + h)
    return x + (n - 1) // 5 * h * 2.6 + ((n - 1) % 5) * h * 0.4


def draw_badge(c, bx, by, bw, bh, season, month, f_bold):
    label, col = SEASONS[season][0], SEASONS[season][1]
    c.setFillColor(hexc(col))
    c.roundRect(bx, by, bw, bh, 2 * MM, stroke=0, fill=1)
    c.setFillColor(white)
    c.roundRect(bx + 3 * MM, by + 9 * MM, bw - 6 * MM, bh - 12 * MM, 1.5 * MM, stroke=0, fill=1)
    c.saveState()
    c.translate(bx + 3 * MM, by + 9 * MM)
    mini = c.beginPath()
    mini.rect(0, 0, bw - 6 * MM, bh - 12 * MM)
    c.clipPath(mini, stroke=0, fill=0)
    draw_art(c, month, 0, 0, bw - 6 * MM, bh - 12 * MM, season)
    c.restoreState()
    c.setFillColor(white)
    c.setFont(f_bold, 11)
    c.drawCentredString(bx + bw / 2, by + 3 * MM, label)


def cover_choice(art_dir):
    """(path, adjust) of the cover: the image chosen in img.json, else the first file in <art_dir>/cover."""
    cover = img_settings().get("cover")
    if cover and os.path.exists(os.path.join(art_dir, cover["image"])):
        return os.path.join(art_dir, cover["image"]), cover
    files = images_in(art_dir, "cover", 1)
    return (files[0], None) if files else None


def draw_cover(c, year, name, art_dir, f_reg, f_bold):
    art_h = PAGE_H / 2
    c.setFillColor(hexc("#FFFBF2"))
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    cover = cover_choice(art_dir)
    if cover:
        draw_artwork(c, cover[0], 0, PAGE_H - art_h, PAGE_W, art_h, max_px=3500, adjust=cover[1])
    else:  # no cover image: four seasons side by side
        order = [("spring", 4), ("summer", 7), ("autumn", 10), ("winter", 1)]
        sw = PAGE_W / 4
        for i, (sn, m) in enumerate(order):
            draw_art(c, m, i * sw, PAGE_H - art_h, sw, art_h, sn)
            c.setFillColor(hexc(SEASONS[sn][1]))
            c.rect(i * sw, PAGE_H - art_h - 3 * MM, sw, 3 * MM, stroke=0, fill=1)

    # title
    c.setFillColor(hexc("#2B2B2B"))
    c.setFont(f_bold, 30)
    c.drawCentredString(PAGE_W / 2, PAGE_H - art_h - 28 * MM, name.upper())
    c.setFont(f_bold, 78)
    title = "KALENDER"
    tw = c.stringWidth(title, f_bold, 78)
    sx = (PAGE_W - tw) / 2
    cx = sx
    for i, ch in enumerate(title):  # letters in weekday colours
        c.setFillColor(hexc(COL[i % 5]))
        c.drawString(cx, PAGE_H - art_h - 65 * MM, ch)
        cx += c.stringWidth(ch, f_bold, 78)
    c.setFillColor(hexc("#2B2B2B"))
    c.setFont(f_bold, 64)
    c.drawCentredString(PAGE_W / 2, PAGE_H - art_h - 95 * MM, str(year))

    # four season badges
    bw, bh = 52 * MM, 42 * MM
    gap = (PAGE_W - 4 * bw) / 5
    for i, (sn, m) in enumerate([("spring", 4), ("summer", 7), ("autumn", 10), ("winter", 1)]):
        draw_badge(c, gap + i * (bw + gap), 20 * MM, bw, bh, sn, m, f_bold)


def draw_page(c, year, month, ev, art_dir, f_reg, f_bold):
    seasons, season = season_spans(year, month)  # background etc. follow the main season
    s_label, s_col, s_dark, s_bg = SEASONS[season]
    c.setFillColor(hexc(s_bg))
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)

    # top half: artwork
    art_h = PAGE_H / 2
    photos = images_in(art_dir, month_dir(month), 4)
    if photos:  # generated scene as backdrop, low ground so the trees stay rooted next to the photos
        draw_art(c, month, 0, PAGE_H - art_h, PAGE_W, art_h, season, gh=0.14)
        draw_photos(c, photos, 0, PAGE_H - art_h, PAGE_W, art_h)
    else:  # no photos yet: generated illustration
        draw_art(c, month, 0, PAGE_H - art_h, PAGE_W, art_h, season)
    c.setFillColor(hexc(s_col))
    c.rect(0, PAGE_H - art_h - 3 * MM, PAGE_W, 3 * MM, stroke=0, fill=1)

    # lower half
    margin = 12 * MM
    top = PAGE_H - art_h - 3 * MM
    # header: month name, tally, year, season badge
    hy = top - 17 * MM
    c.setFillColor(hexc(s_col))
    c.setFont(f_bold, 40)
    name = MONTHS[month - 1]
    c.drawString(margin, hy, name)
    xx = margin + c.stringWidth(name, f_bold, 40) + 8 * MM
    tally(c, xx, hy - 1 * MM, month, s_col, 11 * MM)
    c.setFont(f_bold, 26)
    c.drawString(margin, hy - 12 * MM, str(year))  # year below the month name

    bw, bh = 34 * MM, 27 * MM
    for i, sn in enumerate(reversed(seasons)):  # rightmost = last season of the month
        draw_badge(c, PAGE_W - margin - bw - i * (bw + 3 * MM), top - 7 * MM - bh, bw, bh, sn, month, f_bold)

    # grid
    gx0 = margin
    gw = PAGE_W - 2 * margin
    colw = gw / 7
    gtop = top - 38 * MM
    head_h = 10 * MM
    bottom = 10 * MM
    first_wd, ndays = calendar.monthrange(year, month)
    rows = math.ceil((first_wd + ndays) / 7)
    rowh = (gtop - head_h - bottom) / rows  # fill the page for 4/5/6-week months

    # coloured weekday columns (frame)
    for i in range(7):
        c.setFillColor(hexc(COL[i]))
        c.rect(gx0 + i * colw, bottom, colw, head_h + rows * rowh, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont(f_bold, 8.5)
        c.drawString(gx0 + i * colw + 2.5 * MM, gtop - head_h + 3.2 * MM, WEEKDAYS[i])
        # dots = weekday number
        # right-aligned; more than 5 dots -> two rows
        n = i + 1
        right = gx0 + (i + 1) * colw - 3.5 * MM
        by0 = gtop - head_h
        if n <= 5:
            lines = [(n, by0 + 4.2 * MM)]
        else:
            top_n = (n + 1) // 2
            lines = [(top_n, by0 + 5.6 * MM), (n - top_n, by0 + 2.8 * MM)]
        for cnt, yy in lines:
            for d in range(cnt):
                c.circle(right - d * 2.0 * MM, yy, 0.75 * MM, stroke=0, fill=1)

    pad = 2 * MM
    for idx in range(rows * 7):
        r, col = divmod(idx, 7)
        dnum = idx - first_wd + 1
        cx = gx0 + col * colw + pad
        cy = gtop - head_h - (r + 1) * rowh + pad
        cw, ch = colw - 2 * pad, rowh - 2 * pad
        if not 1 <= dnum <= ndays:  # outside the month: only a faint hint of the cell
            c.saveState()
            c.setFillColor(white)
            c.setFillAlpha(0.18)
            c.roundRect(cx, cy, cw, ch, 1 * MM, stroke=0, fill=1)
            c.restoreState()
            continue
        c.setFillColor(hexc("#F1EFEC"))
        c.roundRect(cx, cy, cw, ch, 1 * MM, stroke=0, fill=1)
        d = date(year, month, dnum)
        for (sm, sd), sname in SEASON_STARTS:  # first day of a season: its picture, very faint, as cell background
            if (month, dnum) == (sm, sd):
                c.saveState()
                clip = c.beginPath()
                clip.roundRect(cx, cy, cw, ch, 1 * MM)
                c.clipPath(clip, stroke=0, fill=0)
                draw_art(c, month, cx, cy, cw, ch, sname)  # draw_art resets the alpha, so veil it afterwards
                c.setFillColor(hexc("#F1EFEC"))
                c.setFillAlpha(0.6)
                c.rect(cx, cy, cw, ch, stroke=0, fill=1)
                c.restoreState()
        items = ev.get(d, [])
        is_hol = any(k == "holiday" for _, k in items)
        c.setFillColor(hexc("#C0262B") if is_hol else hexc("#2B2B2B"))
        c.setFont(f_bold if is_hol else f_reg, 20)
        c.drawString(cx + 2.5 * MM, cy + ch - 8 * MM, str(dnum))
        shown = sorted(items[:2], key=lambda it: it[1] != "kita")  # Kita zu at the bottom, holidays/observances above
        has_kita = any(kind == "kita" for _, kind in shown)
        for k, (text, kind) in enumerate(shown):
            size = 6.5
            if kind == "kita":  # closed-Kita icon in the lower left corner, "Kita zu" next to it
                ky = cy + 2 * MM
                bw = c.stringWidth("Kita zu", f_reg, 7.5) + 11 * MM
                c.setFillColor(hexc(BUBBLE["kita"]))
                c.roundRect(cx + 1.5 * MM, ky, bw, 5.6 * MM, 2.8 * MM, stroke=0, fill=1)
                closed_kita_icon(c, cx + 3.2 * MM, ky + 0.7 * MM, 4.2 * MM)
                c.setFillColor(hexc("#2B3550"))
                c.setFont(f_reg, 7.5)
                c.drawString(cx + 8.4 * MM, ky + 1.9 * MM, "Kita zu")
                continue
            tw = min(c.stringWidth(text, f_reg, size) + 4 * MM, cw - 3 * MM)
            py = cy + 2 * MM + (6.6 * MM if has_kita else k * 4.8 * MM)
            c.setFillColor(hexc(BUBBLE[kind]))
            c.roundRect(cx + 1.5 * MM, py, tw, 4 * MM, 2 * MM, stroke=0, fill=1)
            c.setFillColor(hexc("#2B3550"))
            c.setFont(f_reg, size)
            c.drawString(cx + 3.5 * MM, py + 1.2 * MM, text)


def closed_kita_icon(c, x, y, s):
    """House silhouette with a white cross over its body, size s, lower-left corner (x, y)."""
    c.saveState()
    c.setFillColor(hexc("#2B3550"))
    p = c.beginPath()
    p.moveTo(x, y + s * 0.5)
    p.lineTo(x + s / 2, y + s)
    p.lineTo(x + s, y + s * 0.5)
    p.lineTo(x + s * 0.88, y + s * 0.5)
    p.lineTo(x + s * 0.88, y)
    p.lineTo(x + s * 0.12, y)
    p.lineTo(x + s * 0.12, y + s * 0.5)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setStrokeColor(white)
    c.setLineWidth(0.45 * MM)
    c.setLineCap(1)
    a, b = s * 0.3, s * 0.7
    c.line(x + a, y + s * 0.12, x + b, y + s * 0.5)
    c.line(x + a, y + s * 0.5, x + b, y + s * 0.12)
    c.restoreState()


def main():
    settings = load_json("calendar.json") if os.path.exists(os.path.join(HERE, "calendar.json")) else {}
    ap = argparse.ArgumentParser(description="Defaults: --year is the next year, --name and an explicit year come from calendar.json")
    ap.add_argument("--year", type=int, default=resolve_year(settings.get("year")))
    ap.add_argument("--out", default=None)
    ap.add_argument("--artwork", default="img")
    ap.add_argument("--name", default=settings.get("name", "Unsere Kita"))
    args = ap.parse_args()
    out = args.out or f"calendar_{args.year}.pdf"
    f_reg, f_bold = fonts()
    ev = events_for(args.year)
    c = canvas.Canvas(out, pagesize=(PAGE_W, PAGE_H))
    c.setTitle(f"Kita-Kalender {args.year}")
    draw_cover(c, args.year, args.name, args.artwork, f_reg, f_bold)
    c.showPage()
    for m in range(1, 13):
        draw_page(c, args.year, m, ev, args.artwork, f_reg, f_bold)
        c.showPage()
    c.save()
    print("wrote", out)


if __name__ == "__main__":
    main()
