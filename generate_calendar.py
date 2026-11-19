#!/usr/bin/env python3
"""Mini editor: go through all photos, choose the visible crop, write img.json, render the calendar.

Usage: python3 generate_calendar.py [--img img] [--json img.json]

Every change is written to img.json immediately. On start the editor shows the saved values and
returns to the image you looked at last.

Mouse:  drag = move the crop rectangle, wheel = zoom, click in the sidebar = jump to an image
Keys:   Space / PageDown / N = next image (skip)      Backspace / PageUp / P = previous image
        arrow keys = nudge crop (Shift = bigger step)  + / - = zoom
        R = rotate clockwise, L = rotate counter-clockwise, Z = reset this image
        C = cover mode: the current image becomes the cover and its crop is edited
            (press C again to go back to the month crop)
        D = disable / enable the image (disabled images are left out of the calendar)
        E = edit the note of the image (Enter / Esc = back to the keys)
        T = show / hide the notes in the sidebar
        I = show / hide month and file name on the image
        "Calendar data..." button = edit the calendar name and year, the holidays and the Kita
            closing days (calendar.json, common_holiday.json, kita_holiday.json)
        Ctrl+S = render the calendar and show the PDF            Esc / Q = quit
The crop rectangle is yellow, and red when the crop would print below 150 dpi (a red bar warns
above the buttons). That is only a warning, the crop is still allowed.
"""
import argparse
import json
import os
import subprocess
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageOps, ImageTk

from edit_data import DataDialog
from render_cal import COVER_ASPECT, MONTHS, PAGE_W, PHOTO_ASPECT, PHOTO_W, crop_box

HERE = os.path.dirname(os.path.abspath(__file__))
EXTS = (".png", ".jpg", ".jpeg")
SLOTS = ["top left", "top right", "bottom left", "bottom right"]
MIN_DPI = 150  # below this the printed photo gets visibly soft
NEUTRAL = {"rotate": 0, "zoom": 1, "offset_x": 0, "offset_y": 0}
FORMAT_NOTE = (
    "Per image (key = folder/filename), all optional. rotate: extra clockwise rotation in degrees, "
    "applied after the camera (EXIF) rotation. zoom: 1 = fill the frame, larger = closer. "
    "offset_x / offset_y: which part of the image stays visible when it is cropped to fit, "
    "-1 = left / top edge, 0 = centre, 1 = right / bottom edge. "
    "disabled: true = the image is left out of the calendar. note: free text (editor only). "
    "cover: the image used as the cover (same fields plus image = folder/filename). "
    "last_image: where the editor continues."
)


def month_label(folder):
    return MONTHS[int(folder[:2]) - 1].title() if folder[:2].isdigit() else folder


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
    out = {k: round(v, 3) if isinstance(v, float) else v for k, v in params.items()}
    if not out.get("disabled"):
        out.pop("disabled", None)
    if not out.get("note"):
        out.pop("note", None)
    return out


def save_data(path, images, cover, last_image):
    lines = ["{", f'  "_format": {json.dumps(FORMAT_NOTE)},']
    if cover:
        lines.append(f'  "cover": {json.dumps(clean(cover), ensure_ascii=False)},')
    if last_image:
        lines.append(f'  "last_image": {json.dumps(last_image, ensure_ascii=False)},')
    lines.append('  "images": {')
    lines.append(",\n".join(f"    {json.dumps(k, ensure_ascii=False)}: {json.dumps(clean(v), ensure_ascii=False)}"
                            for k, v in images.items()))
    lines += ["  }", "}"]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)  # never leave a half-written file


def open_file(path):
    if sys.platform.startswith("win"):
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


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
        last = data.get("last_image")
        self.i = self.keys.index(last) if last in self.keys else 0
        self.render_proc = None
        self.base = None       # current image after EXIF rotation, downscaled
        self.photo = None      # ImageTk of the rotated image at display size
        self.drag = None
        self.loading_note = False
        self.data_dialog = None

        root.title("Crop editor")
        root.geometry("1450x880")
        self.build_sidebar()
        self.build_main()
        root.bind("<Key>", self.on_key)
        root.bind("<Control-s>", lambda e: self.save_and_render())
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.load()

    # ---- widgets
    def build_sidebar(self):
        side = tk.Frame(self.root, width=400)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self.show_notes = tk.BooleanVar(value=True)
        tk.Checkbutton(side, text="Show notes in the list (T)", variable=self.show_notes, takefocus=0,
                       command=self.update_tree).pack(anchor="w", padx=6, pady=(6, 0))
        frame = tk.Frame(side)
        frame.pack(fill="both", expand=True, padx=4, pady=4)
        style = ttk.Style()
        style.configure("Treeview", rowheight=21)
        self.tree = ttk.Treeview(frame, show="tree", selectmode="browse", takefocus=0)
        ys = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.column("#0", width=900, stretch=False)
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        base = tkfont.nametofont("TkDefaultFont")
        self.f_cover = base.copy()
        self.f_cover.configure(weight="bold")
        self.f_off = base.copy()
        self.f_off.configure(overstrike=True)
        self.tree.tag_configure("cover", foreground="#b8860b", font=self.f_cover)
        self.tree.tag_configure("disabled", foreground="#999999", font=self.f_off)
        self.tree.tag_configure("spare", foreground="#777777")
        self.tree.tag_configure("month", font=self.f_cover)
        for folder in dict.fromkeys(k.split("/")[0] for k in self.keys):
            self.tree.insert("", "end", iid=folder, open=True)
        for k in self.keys:
            self.tree.insert(k.split("/")[0], "end", iid=k)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        self.in_tree_update = False

        tk.Label(side, text="Note for this image (E):", anchor="w").pack(fill="x", padx=6)
        self.note_var = tk.StringVar()
        self.note_entry = tk.Entry(side, textvariable=self.note_var)
        self.note_entry.pack(fill="x", padx=6, pady=(0, 8))
        self.note_var.trace_add("write", self.on_note_edit)
        self.note_entry.bind("<Return>", lambda e: self.canvas.focus_set())
        self.note_entry.bind("<Escape>", lambda e: (self.canvas.focus_set(), "break")[1])
        self.note_entry.bind("<FocusOut>", lambda e: self.write())

    def build_main(self):
        main = tk.Frame(self.root)
        main.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(main, bg="#222222", highlightthickness=0, takefocus=1)
        self.canvas.pack(fill="both", expand=True)
        self.warning = tk.Label(main, bg="#cc0000", fg="white", font=("DejaVu Sans", 12, "bold"), pady=4)
        self.bar = tk.Frame(main)
        self.bar.pack(fill="x")
        for text, cmd in [("◀ Prev", self.prev), ("Skip ▶", self.next),
                          ("⟲", lambda: self.rotate(-90)), ("⟳", lambda: self.rotate(90)),
                          ("Zoom −", lambda: self.zoom_by(1 / 1.1)), ("Zoom +", lambda: self.zoom_by(1.1)),
                          ("Reset", self.reset), ("Cover", self.toggle_cover), ("On / Off", self.toggle_disabled),
                          ("Info", self.toggle_info), ("Calendar data…", self.open_data)]:
            tk.Button(self.bar, text=text, command=cmd, takefocus=0).pack(side="left", padx=2, pady=3)
        self.render_btn = tk.Button(self.bar, text="Save && render".replace("&&", "&"), command=self.save_and_render,
                                    takefocus=0, font=("DejaVu Sans", 10, "bold"))
        self.render_btn.pack(side="right", padx=6, pady=3)  # far right
        self.progress = ttk.Progressbar(self.bar, mode="indeterminate", length=140)
        self.msg = tk.Label(main, text="", anchor="w", fg="#333333")
        self.msg.pack(fill="x", padx=6)
        tk.Label(main, anchor="w", fg="#666666",
                 text="Space skip · BackSpace back · drag move · wheel / +- zoom · R L rotate · Z reset · "
                      "C cover · D on/off · E note · T notes · I info · Ctrl+S render").pack(fill="x", padx=6)

        c = self.canvas
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_motion)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<MouseWheel>", lambda e: self.zoom_by(1.1 if e.delta > 0 else 1 / 1.1))
        c.bind("<Button-4>", lambda e: self.zoom_by(1.1))
        c.bind("<Button-5>", lambda e: self.zoom_by(1 / 1.1))
        c.bind("<Configure>", lambda e: self.refresh_photo())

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

    def enabled_in(self, folder):
        return [k for k in self.keys if k.startswith(folder + "/") and not self.images[k].get("disabled")]

    def slot_of(self, key):
        """0..3 = position in the calendar, None = spare, -1 = disabled."""
        if self.images[key].get("disabled"):
            return -1
        pos = self.enabled_in(key.split("/")[0]).index(key)
        return pos if pos < 4 else None

    # ---- sidebar
    def row_text(self, key):
        folder, name = key.split("/")
        slot = self.slot_of(key)
        mark = "★ " if self.cover and self.cover["image"] == key else ""
        if folder == "cover":
            where = ""
        elif slot == -1:
            where = "off "
        elif slot is None:
            where = "spare "
        else:
            where = f"[{slot + 1}] "
        note = self.images[key].get("note", "")
        return f"{mark}{where}{name}" + (f"  — {note}" if note and self.show_notes.get() else "")

    def update_tree(self):
        self.in_tree_update = True
        for folder in dict.fromkeys(k.split("/")[0] for k in self.keys):
            on = self.enabled_in(folder)
            label = month_label(folder)
            if folder != "cover":
                label += f"  ({min(4, len(on))} of 4 shown" + (f", {len(on) - 4} spare" if len(on) > 4 else "") + ")"
                if len(on) < 4:
                    label = "⚠ " + label
            self.tree.item(folder, text=label, tags=("month",))
        for k in self.keys:
            tags = []
            if self.cover and self.cover["image"] == k:
                tags.append("cover")
            slot = self.slot_of(k)
            if slot == -1:
                tags.append("disabled")
            elif slot is None and not k.startswith("cover/"):
                tags.append("spare")
            self.tree.item(k, text=self.row_text(k), tags=tags)
        if self.tree.selection() != (self.key,):  # keep the selection (and its event) untouched while typing
            self.tree.selection_set(self.key)
        self.tree.see(self.key)
        self.in_tree_update = False

    def on_tree_select(self, e):
        if self.in_tree_update:
            return
        sel = self.tree.selection()
        if sel and sel[0] in self.images and sel[0] != self.key:
            self.go_to(self.keys.index(sel[0]))
            self.canvas.focus_set()  # back to the keyboard shortcuts after a click in the list

    # ---- image handling
    def load(self):
        img = ImageOps.exif_transpose(Image.open(os.path.join(self.img_dir, self.key))).convert("RGB")
        full_w = img.width
        img.thumbnail((2200, 2200))
        self.pixel_ratio = full_w / img.width  # original pixels per displayed (thumbnail) pixel
        self.base = img
        self.say("")
        self.loading_note = True
        self.note_var.set(self.images[self.key].get("note", ""))
        self.loading_note = False
        self.update_tree()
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

    def dpi(self):
        """Print resolution of the current crop in the calendar frame."""
        l, _, r, _ = self.box()
        frame_inches = (PAGE_W if self.cover_mode else PHOTO_W) / 72
        return (r - l) * self.pixel_ratio / frame_inches

    def redraw(self):
        c = self.canvas
        c.delete("all")
        c.create_image(self.ix0, self.iy0, image=self.photo, anchor="nw")
        l, t, r, b = (v * self.scale for v in self.box())
        l, t, r, b = l + self.ix0, t + self.iy0, r + self.ix0, b + self.iy0
        x1, y1 = self.ix0 + self.iw * self.scale, self.iy0 + self.ih * self.scale
        for rect in ((self.ix0, self.iy0, x1, t), (self.ix0, b, x1, y1), (self.ix0, t, l, b), (r, t, x1, b)):
            c.create_rectangle(*rect, fill="black", stipple="gray25", outline="")
        low = self.dpi() < MIN_DPI
        c.create_rectangle(l, t, r, b, outline="#ff2020" if low else "#ffcc00", width=2)
        self.update_warning(low)
        if self.show_info:
            self.draw_info()

    def update_warning(self, low):
        if low:
            self.warning.config(text=f"LOW RESOLUTION: only {self.dpi():.0f} dpi at print size "
                                     f"(recommended: {MIN_DPI}+). This crop will look soft or blurry in print.")
            self.warning.pack(fill="x", before=self.bar)
        else:
            self.warning.pack_forget()

    def draw_info(self):
        folder, name = self.key.split("/")
        slot = self.slot_of(self.key)
        if folder == "cover":
            where = "cover folder"
        elif slot == -1:
            where = "DISABLED - left out of the calendar"
        elif slot is None:
            where = "not shown in the calendar (spare)"
        else:
            where = f"calendar slot {slot + 1} of 4 ({SLOTS[slot]})"
        lines = [f"{month_label(folder)}  ·  {name}", f"{where}   ·   image {self.i + 1} / {len(self.keys)}"]
        if self.cover_mode:
            lines.append("COVER MODE - this image is the cover")
        elif self.cover and self.cover["image"] == self.key:
            lines.append("(this image is also the cover)")
        if self.images[self.key].get("note"):
            lines.append("Note: " + self.images[self.key]["note"])
        p = self.params
        lines.append(f"rotate {p['rotate'] % 360}°  zoom {p['zoom']:.2f}  "
                     f"offset {p['offset_x']:+.2f} / {p['offset_y']:+.2f}  {self.dpi():.0f} dpi")
        y = 10
        for n, text in enumerate(lines):
            tid = self.canvas.create_text(18, y + 4, text=text, anchor="nw", fill="white",
                                          font=("DejaVu Sans", 13 if n == 0 else 10, "bold" if n == 0 else "normal"))
            bb = self.canvas.bbox(tid)
            bg = self.canvas.create_rectangle(bb[0] - 6, bb[1] - 2, bb[2] + 6, bb[3] + 2, fill="#000000", outline="")
            self.canvas.tag_lower(bg, tid)
            y = bb[3] + 6

    # ---- editing
    def changed(self, reload_photo=False):
        """Called after every edit: save at once and refresh the views."""
        self.write()
        if reload_photo:
            self.refresh_photo()
        else:
            self.redraw()

    def set_box_left_top(self, left, top):
        """Move the crop so that its top-left corner is at (left, top) in image coordinates."""
        l0, t0, r0, b0 = self.box()
        vw, vh = r0 - l0, b0 - t0
        p = self.params
        p["offset_x"] = max(-1, min(1, 2 * left / (self.iw - vw) - 1)) if self.iw - vw > 1e-6 else 0
        p["offset_y"] = max(-1, min(1, 2 * top / (self.ih - vh) - 1)) if self.ih - vh > 1e-6 else 0

    def on_press(self, e):
        self.canvas.focus_set()
        l, t, _, _ = self.box()
        self.drag = (e.x, e.y, l, t)

    def on_motion(self, e):
        if self.drag:
            x0, y0, l, t = self.drag
            self.set_box_left_top(l + (e.x - x0) / self.scale, t + (e.y - y0) / self.scale)
            self.redraw()

    def on_release(self, e):
        if self.drag:
            self.drag = None
            self.write()

    def nudge(self, dx, dy):
        l, t, _, _ = self.box()
        step = 0.01 * max(self.iw, self.ih)
        self.set_box_left_top(l + dx * step, t + dy * step)
        self.changed()

    def zoom_by(self, f):
        l, t, r, b = self.box()
        cx, cy = (l + r) / 2, (t + b) / 2   # keep the centre of the crop fixed
        p = self.params
        p["zoom"] = max(1, min(8, p["zoom"] * f))
        l2, t2, r2, b2 = self.box()
        self.set_box_left_top(cx - (r2 - l2) / 2, cy - (b2 - t2) / 2)
        self.changed()

    def rotate(self, deg):
        self.params["rotate"] = (self.params["rotate"] + deg) % 360
        self.params["offset_x"] = self.params["offset_y"] = 0
        self.changed(reload_photo=True)

    def reset(self):
        self.params.update(NEUTRAL)
        self.changed(reload_photo=True)

    def open_data(self):
        if self.data_dialog and self.data_dialog.win.winfo_exists():
            self.data_dialog.win.lift()
        else:
            self.data_dialog = DataDialog(self.root)

    def toggle_info(self):
        self.show_info = not self.show_info
        self.redraw()

    def toggle_notes(self):
        self.show_notes.set(not self.show_notes.get())
        self.update_tree()

    def toggle_disabled(self):
        p = self.images[self.key]
        p["disabled"] = not p.get("disabled")
        self.say("disabled - left out of the calendar" if p["disabled"] else "enabled")
        self.write()
        self.update_tree()
        self.redraw()

    def toggle_cover(self):
        if self.cover_mode:
            self.cover_mode = False
        else:
            if not self.cover or self.cover["image"] != self.key:
                self.cover = {"image": self.key, **NEUTRAL}
            self.cover_mode = True
        self.say("cover mode on" if self.cover_mode else "cover mode off")
        self.write()
        self.update_tree()
        self.refresh_photo()

    def on_note_edit(self, *_):
        if self.loading_note:
            return
        self.images[self.key]["note"] = self.note_var.get()
        self.update_tree()

    def go_to(self, i):
        self.write()
        self.i = i % len(self.keys)
        self.cover_mode = False
        self.load()
        self.write()  # remembers the position

    def next(self):
        self.go_to(self.i + 1)

    def prev(self):
        self.go_to(self.i - 1)

    def on_key(self, e):
        if isinstance(self.root.focus_get(), tk.Entry):
            return  # typing a note
        k, shift = e.keysym, bool(e.state & 0x1)
        n = 5 if shift else 1
        moves = {"Left": (-n, 0), "Right": (n, 0), "Up": (0, -n), "Down": (0, n)}
        keymap = {("space", "Next", "n", "N"): self.next, ("BackSpace", "Prior", "p", "P"): self.prev,
                  ("plus", "equal", "KP_Add"): lambda: self.zoom_by(1.1),
                  ("minus", "KP_Subtract"): lambda: self.zoom_by(1 / 1.1),
                  ("r", "R"): lambda: self.rotate(90), ("l", "L"): lambda: self.rotate(-90),
                  ("z", "Z"): self.reset, ("c", "C"): self.toggle_cover, ("d", "D"): self.toggle_disabled,
                  ("i", "I"): self.toggle_info, ("t", "T"): self.toggle_notes,
                  ("e", "E"): lambda: (self.note_entry.focus_set(), self.note_entry.icursor("end")),
                  ("Escape", "q", "Q"): self.quit}
        if k in moves:
            self.nudge(*moves[k])
            return
        for names, action in keymap.items():
            if k in names:
                action()
                return

    # ---- save / render
    def write(self):
        save_data(self.json_path, self.images, self.cover, self.key)

    def save_and_render(self):
        if self.render_proc and self.render_proc.poll() is None:
            return
        self.write()
        self.say("rendering ... (about half a minute)")
        self.render_btn.config(state="disabled", text="Rendering ...")
        self.progress.pack(side="right", padx=6, pady=3)  # left of the button
        self.progress.start(15)
        self.render_proc = subprocess.Popen([sys.executable, os.path.join(HERE, "render_cal.py"),
                                             "--artwork", self.img_dir], cwd=HERE,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.root.after(500, self.poll_render)

    def poll_render(self):
        if self.render_proc.poll() is None:
            self.root.after(500, self.poll_render)
            return
        self.progress.stop()
        self.progress.pack_forget()
        self.render_btn.config(state="normal", text="Save & render")
        out = self.render_proc.stdout.read().strip().splitlines()
        if self.render_proc.returncode == 0 and out and out[-1].startswith("wrote "):
            pdf = os.path.join(HERE, out[-1][len("wrote "):])
            self.say(out[-1])
            open_file(pdf)
        else:
            self.say("render failed: " + " ".join(out[-2:]))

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
