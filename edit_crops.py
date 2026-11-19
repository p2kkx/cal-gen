#!/usr/bin/env python3
"""Mini editor: go through all photos, choose the visible crop, write img.json, render the calendar.

Usage: python3 edit_crops.py [--img img] [--json img.json]

Mouse:  drag = move the crop rectangle, wheel = zoom
Keys:   Space / PageDown / N = next image (skip)      Backspace / PageUp / P = previous image
        arrow keys = nudge crop (Shift = bigger step)  + / - = zoom
        R = rotate clockwise, L = rotate counter-clockwise, Z = reset this image
        C = cover mode: the current image becomes the cover and its crop is edited
            (press C again to go back to the month crop)
        I = show / hide file name and month
        Ctrl+S = save img.json and render the calendar      Esc / Q = save img.json and quit
"""
import argparse
import json
import os
import subprocess
import sys
import tkinter as tk

from PIL import Image, ImageOps, ImageTk

from make_calendar import COVER_ASPECT, MONTHS, PHOTO_ASPECT, crop_box

HERE = os.path.dirname(os.path.abspath(__file__))
EXTS = (".png", ".jpg", ".jpeg")
SLOTS = ["top left", "top right", "bottom left", "bottom right"]
NEUTRAL = {"rotate": 0, "zoom": 1, "offset_x": 0, "offset_y": 0}
FORMAT_NOTE = (
    "Per image (key = folder/filename), all optional. rotate: extra clockwise rotation in degrees, "
    "applied after the camera (EXIF) rotation. zoom: 1 = fill the frame, larger = closer. "
    "offset_x / offset_y: which part of the image stays visible when it is cropped to fit, "
    "-1 = left / top edge, 0 = centre, 1 = right / bottom edge. "
    "cover: the image used as the cover (same fields plus image = folder/filename)."
)


def list_images(img_dir):
    keys = []
    for folder in sorted(os.listdir(img_dir)):
        d = os.path.join(img_dir, folder)
        if os.path.isdir(d):
            keys += [f"{folder}/{f}" for f in sorted(os.listdir(d)) if f.lower().endswith(EXTS)]
    return keys


def load_data(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def clean(params):
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in params.items()}


def save_data(path, images, cover):
    lines = ["{", f'  "_format": {json.dumps(FORMAT_NOTE)},']
    if cover:
        lines.append(f'  "cover": {json.dumps(clean(cover), ensure_ascii=False)},')
    lines.append('  "images": {')
    lines.append(",\n".join(f"    {json.dumps(k, ensure_ascii=False)}: {json.dumps(clean(v))}" for k, v in images.items()))
    lines += ["  }", "}"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


class Editor:
    def __init__(self, root, img_dir, json_path):
        self.root, self.img_dir, self.json_path = root, img_dir, json_path
        self.keys = list_images(img_dir)
        if not self.keys:
            sys.exit(f"no images found in {img_dir}/<folder>/")
        data = load_data(json_path)
        self.images = {k: {**NEUTRAL, **data.get("images", {}).get(k, {})} for k in self.keys}
        self.cover = data.get("cover") if data.get("cover", {}).get("image") in self.images else None
        if self.cover:
            self.cover = {**NEUTRAL, **self.cover}
        self.cover_mode = False
        self.show_info = True
        self.i = 0
        self.render_proc = None
        self.base = None       # current image after EXIF rotation, downscaled
        self.photo = None      # ImageTk of the rotated image at display size
        self.drag = None
        self.status = ""

        root.title("Crop editor")
        root.geometry("1300x850")
        self.canvas = tk.Canvas(root, bg="#222222", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        bar = tk.Frame(root)
        bar.pack(fill="x")
        for text, cmd in [("◀ Prev (BackSpace)", self.prev), ("Skip ▶ (Space)", self.next),
                          ("⟲ L", lambda: self.rotate(-90)), ("⟳ R", lambda: self.rotate(90)),
                          ("Zoom − ", lambda: self.zoom_by(1 / 1.1)), ("Zoom +", lambda: self.zoom_by(1.1)),
                          ("Reset (Z)", self.reset), ("Cover (C)", self.toggle_cover),
                          ("Info (I)", self.toggle_info), ("Save && render (Ctrl+S)", self.save_and_render)]:
            tk.Button(bar, text=text.replace("&&", "&"), command=cmd, takefocus=0).pack(side="left", padx=2, pady=3)
        self.msg = tk.Label(bar, text="", anchor="w")
        self.msg.pack(side="left", padx=10)

        c = self.canvas
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_motion)
        c.bind("<MouseWheel>", lambda e: self.zoom_by(1.1 if e.delta > 0 else 1 / 1.1))
        c.bind("<Button-4>", lambda e: self.zoom_by(1.1))
        c.bind("<Button-5>", lambda e: self.zoom_by(1 / 1.1))
        c.bind("<Configure>", lambda e: self.refresh_photo())
        root.bind("<Key>", self.on_key)
        root.bind("<Control-s>", lambda e: self.save_and_render())
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.load()

    # ---- state
    @property
    def key(self):
        return self.keys[self.i]

    @property
    def params(self):
        return self.cover if self.cover_mode else self.images[self.key]

    @property
    def aspect(self):
        return COVER_ASPECT if self.cover_mode else PHOTO_ASPECT

    def say(self, text):
        self.msg.config(text=text)

    # ---- image handling
    def load(self):
        img = ImageOps.exif_transpose(Image.open(os.path.join(self.img_dir, self.key))).convert("RGB")
        img.thumbnail((2200, 2200))
        self.base = img
        self.refresh_photo()

    def rotated(self):
        r = self.params["rotate"] % 360
        return self.base.rotate(-r, expand=True) if r else self.base

    def refresh_photo(self):
        if self.base is None:
            return
        img = self.rotated()
        cw, ch = max(self.canvas.winfo_width(), 100), max(self.canvas.winfo_height(), 100)
        self.scale = min((cw - 20) / img.width, (ch - 20) / img.height)
        shown = img.resize((max(1, round(img.width * self.scale)), max(1, round(img.height * self.scale))))
        self.photo = ImageTk.PhotoImage(shown)
        self.ix0 = (cw - shown.width) / 2
        self.iy0 = (ch - shown.height) / 2
        self.iw, self.ih = img.size
        self.redraw()

    def box(self):
        p = self.params
        return crop_box(self.iw, self.ih, self.aspect, p["zoom"], p["offset_x"], p["offset_y"])

    def redraw(self):
        c = self.canvas
        c.delete("all")
        c.create_image(self.ix0, self.iy0, image=self.photo, anchor="nw")
        l, t, r, b = (v * self.scale for v in self.box())
        l, t, r, b = l + self.ix0, t + self.iy0, r + self.ix0, b + self.iy0
        x1, y1 = self.ix0 + self.iw * self.scale, self.iy0 + self.ih * self.scale
        for rect in ((self.ix0, self.iy0, x1, t), (self.ix0, b, x1, y1), (self.ix0, t, l, b), (r, t, x1, b)):
            c.create_rectangle(*rect, fill="black", stipple="gray25", outline="")
        c.create_rectangle(l, t, r, b, outline="#ffcc00", width=2)
        if self.show_info:
            self.draw_info()

    def draw_info(self):
        folder, name = self.key.split("/")
        month = MONTHS[int(folder[:2]) - 1].title() if folder[:2].isdigit() else folder
        files = [k for k in self.keys if k.startswith(folder + "/")]
        pos = files.index(self.key)
        if folder == "cover":
            slot = "cover folder"
        elif pos < 4:
            slot = f"calendar slot {pos + 1} of 4 ({SLOTS[pos]})"
        else:
            slot = "not shown in the calendar (spare)"
        lines = [f"{month}  ·  {name}", f"{slot}   ·   image {self.i + 1} / {len(self.keys)}"]
        if self.cover_mode:
            lines.append("COVER MODE - this image is the cover")
        elif self.cover and self.cover["image"] == self.key:
            lines.append("(this image is also the cover)")
        p = self.params
        lines.append(f"rotate {p['rotate'] % 360}°  zoom {p['zoom']:.2f}  offset {p['offset_x']:+.2f} / {p['offset_y']:+.2f}")
        y = 10
        for n, text in enumerate(lines):
            tid = self.canvas.create_text(18, y + 4, text=text, anchor="nw", fill="white",
                                          font=("DejaVu Sans", 13 if n == 0 else 10, "bold" if n == 0 else "normal"))
            bb = self.canvas.bbox(tid)
            bg = self.canvas.create_rectangle(bb[0] - 6, bb[1] - 2, bb[2] + 6, bb[3] + 2, fill="#000000", outline="")
            self.canvas.tag_lower(bg, tid)
            y = bb[3] + 6

    # ---- editing
    def set_box_left_top(self, left, top):
        """Move the crop so that its top-left corner is at (left, top) in image coordinates."""
        l0, t0, r0, b0 = self.box()
        vw, vh = r0 - l0, b0 - t0
        p = self.params
        p["offset_x"] = max(-1, min(1, 2 * left / (self.iw - vw) - 1)) if self.iw - vw > 1e-6 else 0
        p["offset_y"] = max(-1, min(1, 2 * top / (self.ih - vh) - 1)) if self.ih - vh > 1e-6 else 0

    def on_press(self, e):
        l, t, _, _ = self.box()
        self.drag = (e.x, e.y, l, t)

    def on_motion(self, e):
        if self.drag:
            x0, y0, l, t = self.drag
            self.set_box_left_top(l + (e.x - x0) / self.scale, t + (e.y - y0) / self.scale)
            self.redraw()

    def nudge(self, dx, dy):
        l, t, _, _ = self.box()
        step = 0.01 * max(self.iw, self.ih)
        self.set_box_left_top(l + dx * step, t + dy * step)
        self.redraw()

    def zoom_by(self, f):
        l, t, r, b = self.box()
        cx, cy = (l + r) / 2, (t + b) / 2   # keep the centre of the crop fixed
        p = self.params
        p["zoom"] = max(1, min(8, p["zoom"] * f))
        l2, t2, r2, b2 = self.box()
        self.set_box_left_top(cx - (r2 - l2) / 2, cy - (b2 - t2) / 2)
        self.redraw()

    def rotate(self, deg):
        self.params["rotate"] = (self.params["rotate"] + deg) % 360
        self.params["offset_x"] = self.params["offset_y"] = 0
        self.refresh_photo()

    def reset(self):
        self.params.update(NEUTRAL)
        self.refresh_photo()

    def toggle_info(self):
        self.show_info = not self.show_info
        self.redraw()

    def toggle_cover(self):
        if self.cover_mode:
            self.cover_mode = False
        else:
            if not self.cover or self.cover["image"] != self.key:
                self.cover = {"image": self.key, **NEUTRAL}
            self.cover_mode = True
        self.say("cover mode on" if self.cover_mode else "cover mode off")
        self.refresh_photo()

    def go(self, step):
        self.i = (self.i + step) % len(self.keys)
        self.cover_mode = False
        self.load()

    def next(self):
        self.go(1)

    def prev(self):
        self.go(-1)

    def on_key(self, e):
        k, shift = e.keysym, bool(e.state & 0x1)
        n = 5 if shift else 1
        moves = {"Left": (-n, 0), "Right": (n, 0), "Up": (0, -n), "Down": (0, n)}
        if k in moves:
            self.nudge(*moves[k])
        elif k in ("space", "Next", "n", "N"):
            self.next()
        elif k in ("BackSpace", "Prior", "p", "P"):
            self.prev()
        elif k in ("plus", "equal", "KP_Add"):
            self.zoom_by(1.1)
        elif k in ("minus", "KP_Subtract"):
            self.zoom_by(1 / 1.1)
        elif k in ("r", "R"):
            self.rotate(90)
        elif k in ("l", "L"):
            self.rotate(-90)
        elif k in ("z", "Z"):
            self.reset()
        elif k in ("c", "C"):
            self.toggle_cover()
        elif k in ("i", "I"):
            self.toggle_info()
        elif k in ("Escape", "q", "Q"):
            self.quit()

    # ---- save / render
    def write(self):
        save_data(self.json_path, self.images, self.cover)

    def save_and_render(self):
        if self.render_proc and self.render_proc.poll() is None:
            return
        self.write()
        self.say("saved img.json, rendering ...")
        self.render_proc = subprocess.Popen([sys.executable, os.path.join(HERE, "make_calendar.py"),
                                             "--artwork", self.img_dir], cwd=HERE,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.root.after(500, self.poll_render)

    def poll_render(self):
        if self.render_proc.poll() is None:
            self.root.after(500, self.poll_render)
            return
        out = self.render_proc.stdout.read().strip().splitlines()
        self.say(out[-1] if self.render_proc.returncode == 0 and out else "render failed: " + " ".join(out[-2:]))

    def quit(self):
        self.write()
        if self.render_proc and self.render_proc.poll() is None:
            self.render_proc.wait()
        self.root.destroy()


def main():
    ap = argparse.ArgumentParser(description="Crop editor for the calendar photos")
    ap.add_argument("--img", default=os.path.join(HERE, "img"))
    ap.add_argument("--json", default=os.path.join(HERE, "img.json"))
    args = ap.parse_args()
    root = tk.Tk()
    Editor(root, args.img, args.json)
    root.mainloop()


if __name__ == "__main__":
    main()
