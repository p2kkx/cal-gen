"""Window to edit calendar.json, common_holiday.json and kita_holiday.json (opened from generate_calendar.py).

Every change is written to the json file at once.
"""
import json
import os
import re
import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk

from render_cal import resolve_year, rule_date

HERE = os.path.dirname(os.path.abspath(__file__))
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
KINDS = {  # label -> (rule key, hint for the value field)
    "fixed date": ("fixed", "MM-DD, e.g. 05-01"),
    "Easter offset": ("easter", "days after Easter Sunday, e.g. -2 (Good Friday) or 39"),
    "nth weekday": ("nth_weekday", "month, weekday (Mon=0 ... Sun=6), n  e.g. 5, 6, 2 = 2nd Sunday in May"),
    "Advent": ("advent", "1 to 4"),
}
KIND_OF_KEY = {v[0]: k for k, v in KINDS.items()}
COMMON_FORMAT = ("Each entry has a name, a holiday flag (true = public holiday in Baden-Wuerttemberg, shown in red) "
                 "and exactly one date rule: fixed 'MM-DD'; easter = days relative to Easter Sunday; "
                 "nth_weekday = [month, weekday (Mon=0 ... Sun=6), n]; advent = 1..4.")
KITA_FORMAT = ("closing_days: list of {name, date 'YYYY-MM-DD'} for a single day or {name, from, to} for a range "
               "(both inclusive).")


def load(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def dump_list(path, note_key, note, list_key, items, extra=None):
    """One entry per line, like the hand-written files."""
    lines = ["{", f"  {json.dumps(note_key)}: {json.dumps(note)},"]
    lines.append(f'  "{list_key}": [')
    lines.append(",\n".join("    " + json.dumps(i, ensure_ascii=False) for i in items))
    lines += ["  ]", "}"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def parse_rule(kind, text):
    """Rule dict from the form; raises ValueError with a readable message."""
    key = KINDS[kind][0]
    nums = [int(x) for x in re.split(r"[,\s]+", text.strip()) if x] if key != "fixed" else []
    if key == "fixed":
        m, d = text.strip().split("-")
        date(2024, int(m), int(d))  # validates, 2024 is a leap year
        return {"fixed": f"{int(m):02d}-{int(d):02d}"}
    if key == "easter" and len(nums) == 1:
        return {"easter": nums[0]}
    if key == "nth_weekday" and len(nums) == 3 and 1 <= nums[0] <= 12 and 0 <= nums[1] <= 6 and 1 <= nums[2] <= 5:
        return {"nth_weekday": nums}
    if key == "advent" and len(nums) == 1 and 1 <= nums[0] <= 4:
        return {"advent": nums[0]}
    raise ValueError(f"Invalid value for '{kind}'. Expected: {KINDS[kind][1]}")


def rule_value_text(rule):
    key = next(k for k in ("fixed", "easter", "nth_weekday", "advent") if k in rule)
    v = rule[key]
    return key, ", ".join(map(str, v)) if isinstance(v, list) else str(v)


def rule_description(rule):
    key, text = rule_value_text(rule)
    if key == "nth_weekday":
        m, wd, n = rule[key]
        return f"#{n} {WEEKDAYS[wd]} in {MONTH_NAMES[m - 1]}"
    if key == "easter":
        return f"Easter {rule[key]:+d} days"
    if key == "advent":
        return f"Advent {text}"
    return text


class DataDialog:
    def __init__(self, parent, base_dir=HERE):
        self.dir = base_dir
        self.cal_path = os.path.join(base_dir, "calendar.json")
        self.common_path = os.path.join(base_dir, "common_holiday.json")
        self.kita_path = os.path.join(base_dir, "kita_holiday.json")
        self.cal = {"name": "Unsere Kita", "year": "next", **load(self.cal_path, {})}
        common = load(self.common_path, {"holidays": []})
        self.common_note = common.get("_format", COMMON_FORMAT)
        self.common = common["holidays"]
        kita = load(self.kita_path, {"closing_days": []})
        self.kita_note = kita.get("_format", KITA_FORMAT)
        self.kita = kita["closing_days"]

        self.win = tk.Toplevel(parent)
        self.win.title("Calendar data")
        self.win.geometry("900x640")
        nb = ttk.Notebook(self.win)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self.build_calendar_tab(nb)
        self.build_common_tab(nb)
        self.build_kita_tab(nb)

    # ---- helpers
    def year(self):
        return resolve_year(self.cal["year"])

    def table(self, parent, columns, widths):
        frame = tk.Frame(parent)
        frame.pack(fill="both", expand=True, padx=6, pady=6)
        tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        for col, w in zip(columns, widths):
            tree.heading(col, text=col)
            tree.column(col, width=w, anchor="w")
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        return tree

    def row(self, parent, label, widget_factory):
        f = tk.Frame(parent)
        f.pack(fill="x", padx=6, pady=2)
        tk.Label(f, text=label, width=16, anchor="w").pack(side="left")
        w = widget_factory(f)
        w.pack(side="left", fill="x", expand=True)
        return w

    # ---- calendar tab
    def build_calendar_tab(self, nb):
        tab = tk.Frame(nb)
        nb.add(tab, text="Calendar")
        self.name_var = tk.StringVar(value=self.cal["name"])
        self.next_var = tk.BooleanVar(value=self.cal["year"] == "next")
        self.year_var = tk.StringVar(value=str(self.year()))
        self.row(tab, "Calendar name", lambda f: tk.Entry(f, textvariable=self.name_var))
        self.row(tab, "Year", lambda f: tk.Checkbutton(f, variable=self.next_var, command=self.toggle_next,
                                                        text="always the next year (default)"))
        self.year_spin = self.row(tab, "", lambda f: tk.Spinbox(f, from_=2020, to=2040, width=8,
                                                                textvariable=self.year_var, command=self.save_calendar))
        self.year_spin.config(state="disabled" if self.next_var.get() else "normal")
        tk.Label(tab, anchor="w", justify="left", fg="#555555",
                 text="The name is printed on the cover. Name and year are the defaults of render_cal.py\n"
                      "(stored in calendar.json); the year is also used for the dates in the lists.").pack(
            fill="x", padx=6, pady=8)
        for var in (self.name_var, self.year_var):
            var.trace_add("write", lambda *_: self.save_calendar(quiet=True))

    def toggle_next(self):
        self.year_spin.config(state="disabled" if self.next_var.get() else "normal")
        if self.next_var.get():
            self.year_var.set(str(resolve_year("next")))
        self.save_calendar()

    def save_calendar(self, quiet=False):
        name = self.name_var.get().strip()
        try:
            year = int(self.year_var.get())
            if not 1900 <= year <= 2200:
                raise ValueError
        except ValueError:
            if not quiet:
                messagebox.showerror("Year", "The year must be a number between 1900 and 2200.", parent=self.win)
            return
        self.cal.update(name=name or "Unsere Kita", year="next" if self.next_var.get() else year)
        with open(self.cal_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(self.cal, ensure_ascii=False, indent=2) + "\n")
        self.fill_common()
        self.fill_kita()

    # ---- holidays tab
    def build_common_tab(self, nb):
        tab = tk.Frame(nb)
        nb.add(tab, text="Holidays and notable days")
        self.ctree = self.table(tab, ("Name", "Public holiday", "Rule", "Date"), (240, 110, 200, 200))
        self.ctree.bind("<<TreeviewSelect>>", self.pick_common)
        self.c_name = tk.StringVar()
        self.c_hol = tk.BooleanVar()
        self.c_kind = tk.StringVar(value="fixed date")
        self.c_val = tk.StringVar()
        self.row(tab, "Name", lambda f: tk.Entry(f, textvariable=self.c_name))
        self.row(tab, "Public holiday", lambda f: tk.Checkbutton(f, variable=self.c_hol,
                                                                 text="yes (shown in red, orange-red bubble)"))
        self.row(tab, "Rule", lambda f: ttk.Combobox(f, textvariable=self.c_kind, values=list(KINDS), state="readonly"))
        self.row(tab, "Value", lambda f: tk.Entry(f, textvariable=self.c_val))
        self.c_hint = tk.Label(tab, anchor="w", fg="#555555")
        self.c_hint.pack(fill="x", padx=6)
        self.c_kind.trace_add("write", lambda *_: self.c_hint.config(text=KINDS[self.c_kind.get()][1]))
        self.c_hint.config(text=KINDS["fixed date"][1])
        bar = tk.Frame(tab)
        bar.pack(fill="x", padx=6, pady=6)
        for text, cmd in [("Add as new", self.add_common), ("Save changes", self.update_common),
                          ("Delete", self.delete_common), ("Sort by date", self.sort_common)]:
            tk.Button(bar, text=text, command=cmd).pack(side="left", padx=3)
        self.fill_common()

    def common_dates(self):
        out = []
        for h in self.common:
            try:
                d = rule_date(self.year(), h)
                out.append(f"{d.isoformat()} {WEEKDAYS[d.weekday()]}")
            except ValueError:
                out.append("invalid")
        return out

    def fill_common(self):
        sel = self.ctree.selection()
        self.ctree.delete(*self.ctree.get_children())
        for i, (h, d) in enumerate(zip(self.common, self.common_dates())):
            self.ctree.insert("", "end", iid=str(i),
                              values=(h["name"], "yes" if h["holiday"] else "", rule_description(h), d))
        if sel and sel[0] in self.ctree.get_children():
            self.ctree.selection_set(sel[0])

    def pick_common(self, _e=None):
        sel = self.ctree.selection()
        if not sel:
            return
        h = self.common[int(sel[0])]
        key, text = rule_value_text(h)
        self.c_name.set(h["name"])
        self.c_hol.set(h["holiday"])
        self.c_kind.set(KIND_OF_KEY[key])
        self.c_val.set(text)

    def common_from_form(self):
        name = self.c_name.get().strip()
        if not name:
            raise ValueError("The name must not be empty.")
        try:
            rule = parse_rule(self.c_kind.get(), self.c_val.get())
            rule_date(self.year(), rule)
        except (ValueError, TypeError) as e:
            raise ValueError(str(e) if str(e).startswith("Invalid") else
                             f"Invalid value. Expected: {KINDS[self.c_kind.get()][1]}")
        return {"name": name, "holiday": bool(self.c_hol.get()), **rule}

    def save_common(self):
        dump_list(self.common_path, "_format", self.common_note, "holidays", self.common)
        self.fill_common()

    def add_common(self):
        try:
            self.common.append(self.common_from_form())
        except ValueError as e:
            messagebox.showerror("Holiday", str(e), parent=self.win)
            return
        self.save_common()
        self.ctree.selection_set(str(len(self.common) - 1))

    def update_common(self):
        sel = self.ctree.selection()
        if not sel:
            return
        try:
            self.common[int(sel[0])] = self.common_from_form()
        except ValueError as e:
            messagebox.showerror("Holiday", str(e), parent=self.win)
            return
        self.save_common()

    def delete_common(self):
        sel = self.ctree.selection()
        if sel and messagebox.askyesno("Delete", f"Delete '{self.common[int(sel[0])]['name']}'?", parent=self.win):
            del self.common[int(sel[0])]
            self.save_common()

    def sort_common(self):
        self.common.sort(key=lambda h: rule_date(self.year(), h))
        self.save_common()

    # ---- closing days tab
    def build_kita_tab(self, nb):
        tab = tk.Frame(nb)
        nb.add(tab, text="Kita closing days")
        self.ktree = self.table(tab, ("Name", "From", "To", "Days"), (300, 130, 130, 80))
        self.ktree.bind("<<TreeviewSelect>>", self.pick_kita)
        self.k_name, self.k_from, self.k_to = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.row(tab, "Name", lambda f: tk.Entry(f, textvariable=self.k_name))
        self.row(tab, "From (YYYY-MM-DD)", lambda f: tk.Entry(f, textvariable=self.k_from))
        self.row(tab, "To (optional)", lambda f: tk.Entry(f, textvariable=self.k_to))
        tk.Label(tab, anchor="w", fg="#555555",
                 text="Leave 'To' empty for a single day. Closing days are shown as a closed-Kita icon with 'Kita zu'.").pack(
            fill="x", padx=6)
        bar = tk.Frame(tab)
        bar.pack(fill="x", padx=6, pady=6)
        for text, cmd in [("Add as new", self.add_kita), ("Save changes", self.update_kita),
                          ("Delete", self.delete_kita)]:
            tk.Button(bar, text=text, command=cmd).pack(side="left", padx=3)
        self.fill_kita()

    @staticmethod
    def kita_range(item):
        start = date.fromisoformat(item.get("from", item.get("date")))
        end = date.fromisoformat(item.get("to", item.get("date")))
        return start, end

    def fill_kita(self):
        self.ktree.delete(*self.ktree.get_children())
        for i, item in enumerate(self.kita):
            a, b = self.kita_range(item)
            self.ktree.insert("", "end", iid=str(i), values=(item["name"], a.isoformat(),
                                                             b.isoformat() if b != a else "", (b - a).days + 1))

    def pick_kita(self, _e=None):
        sel = self.ktree.selection()
        if not sel:
            return
        a, b = self.kita_range(self.kita[int(sel[0])])
        self.k_name.set(self.kita[int(sel[0])]["name"])
        self.k_from.set(a.isoformat())
        self.k_to.set(b.isoformat() if b != a else "")

    def kita_from_form(self):
        name = self.k_name.get().strip()
        if not name:
            raise ValueError("The name must not be empty.")
        try:
            a = date.fromisoformat(self.k_from.get().strip())
            b = date.fromisoformat(self.k_to.get().strip()) if self.k_to.get().strip() else a
        except ValueError:
            raise ValueError("Dates must look like 2027-08-02.")
        if b < a:
            raise ValueError("'To' must not be before 'From'.")
        return {"name": name, "date": a.isoformat()} if a == b else {"name": name, "from": a.isoformat(),
                                                                      "to": b.isoformat()}

    def save_kita(self):
        self.kita.sort(key=lambda i: self.kita_range(i))
        dump_list(self.kita_path, "_format", self.kita_note, "closing_days", self.kita)
        self.fill_kita()

    def add_kita(self):
        try:
            self.kita.append(self.kita_from_form())
        except ValueError as e:
            messagebox.showerror("Closing day", str(e), parent=self.win)
            return
        self.save_kita()

    def update_kita(self):
        sel = self.ktree.selection()
        if not sel:
            return
        try:
            self.kita[int(sel[0])] = self.kita_from_form()
        except ValueError as e:
            messagebox.showerror("Closing day", str(e), parent=self.win)
            return
        self.save_kita()

    def delete_kita(self):
        sel = self.ktree.selection()
        if sel and messagebox.askyesno("Delete", f"Delete '{self.kita[int(sel[0])]['name']}'?", parent=self.win):
            del self.kita[int(sel[0])]
            self.save_kita()
