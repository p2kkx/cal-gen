# cal-gen

**TL;DR:** `python3 generate_calendar.py`

Generates a Kita wall calendar as a PDF: A3 portrait, one cover page plus one page per month.
The top half of each month page shows four photos, the bottom half the month grid with
public holidays (Baden-Württemberg) and the Kita's closing days.

## Requirements

- Python 3
- `reportlab` and `Pillow` (`pip install reportlab pillow`)

## Usage

```
python3 render_cal.py [--year 2027] [--out calendar_2027.pdf] [--artwork img] [--name "Unsere Kita"]
```

| Option      | Default              | Meaning                              |
|-------------|----------------------|--------------------------------------|
| `--year`    | next year (or `year` in `calendar.json`) | Calendar year        |
| `--out`     | `calendar_<year>.pdf`| Output file                          |
| `--artwork` | `img`                | Folder with the photos (see below)   |
| `--name`    | `name` in `calendar.json` (`Unsere Kita`) | Name printed on the cover |

## Photos

```
img/cover/              cover image (1 file)
img/01_januar/          photos for January
...
img/12_dezember/        photos for December
```

- Month folders are named `01_januar`, `02_februar`, `03_maerz`, ... `12_dezember`.
- The first four images of each folder (alphabetical order) are shown; extra images are ignored.
  Prefix file names with `1_`, `2_`, ... to control the order and the choice.
- Formats: `.png`, `.jpg`, `.jpeg`. Any size is fine: images are rotated according to their
  EXIF data, cropped to fill their frame and downscaled while the PDF is built. The originals
  are never modified.
- Missing photos fall back to a drawn illustration (month pages) or four season pictures (cover).
- `img/` is git-ignored because it holds personal photos.

`python3 make_dummy_images.py` fills empty folders with labelled dummy images. Folders that
already contain images are left alone.

### Rotation and crop: `img.json`

Per-image adjustments, normally written by the crop editor (see below). The file is created by the
editor and is git-ignored because it can contain personal notes; without it every image is
centred and unzoomed. The key is `folder/filename`; missing entries use the defaults.

```json
"01_januar/3_100_0106.JPG": {"rotate": 0, "zoom": 1, "offset_x": 0, "offset_y": -1}
```

- `rotate`: extra clockwise rotation in degrees, applied after the EXIF rotation.
- `zoom`: `1` = the frame is filled with the largest possible part of the image, larger values
  zoom in.
- `offset_x`, `offset_y`: which part stays visible when the image is cropped to its frame.
  `-1` = left / top edge, `0` = centre, `1` = right / bottom edge.

Further optional fields: `"disabled": true` leaves an image out of the calendar, `"note"` is free
text for the editor.

The cover can be any image. Set the top-level entry `"cover"` to the same fields plus
`"image": "folder/filename"`. Without it, the first file in `img/cover/` is used.

### Crop editor

```
python3 generate_calendar.py
```

A small window (Tkinter) to go through all photos and choose the visible part with a rectangle
that has the shape of the frame in the calendar. Every change is written to `img.json` at once.
On start the editor shows the saved values and returns to the image you looked at last
(`last_image` in `img.json`).

**Sidebar:** all months with all their images. `[1]`-`[4]` is the place in the calendar, `spare`
means not shown, a struck-through `off` entry is disabled, `★` is the cover. A month with fewer
than four enabled images gets a `⚠`. Click an entry to jump to it. Notes can be shown next to
the file names, so you can quickly check that every child is on a photo.

| Action | Mouse | Keyboard |
|--------|-------|----------|
| Next image (skip) / previous | buttons | `Space`, `PageDown`, `N` / `Backspace`, `PageUp`, `P` |
| Jump to an image | click in the sidebar | |
| Move the crop | drag | arrow keys (`Shift` = bigger steps) |
| Zoom | wheel | `+` / `-` |
| Rotate | buttons | `R` clockwise, `L` counter-clockwise |
| Reset the image | button | `Z` |
| Cover | button | `C`: the current image becomes the cover and its crop is edited (frame shape of the cover). `C` again returns to the month crop. |
| Disable / enable the image | button | `D`: a disabled image is left out and the next one takes its place |
| Note for the image | text field | `E` (`Enter` / `Esc` = back to the keys) |
| Notes in the sidebar on / off | checkbox | `T` |
| Month and file name on the image on / off | button | `I` |
| Edit calendar name, year, holidays and closing days | button "Calendar data…" | |
| Render the calendar and open the PDF | button | `Ctrl+S` |
| Quit | window close | `Esc`, `Q` |

The crop rectangle is yellow. When the crop would print below 150 dpi it turns red and a red bar
("LOW RESOLUTION") appears above the buttons. It is only a warning, such a crop is still allowed.

## Days in the calendar

All of this can be edited in the editor with the "Calendar data…" button. It has three tabs:
the calendar name and year (`calendar.json`; by default the year is always the next one, or fix it with the checkbox), the holidays and notable days with the date each one
falls on in the chosen year (`common_holiday.json`) and the Kita closing days
(`kita_holiday.json`). Every change is saved to the json file at once. The files can also be
edited by hand:

- `common_holiday.json`: public holidays and other notable days. Each entry has a `name`, a
  `holiday` flag (`true` = public holiday in Baden-Württemberg) and one date rule: `fixed`
  (`"MM-DD"`), `easter` (days relative to Easter Sunday), `nth_weekday`
  (`[month, weekday, n]`, Monday = 0) or `advent` (1 to 4). Works for any year.
- `kita_holiday.json`: Kita closing days, either `{"name", "date"}` or `{"name", "from", "to"}`
  with `YYYY-MM-DD` dates. Multi-day closings get one bubble per day.

Bubble colours: closing days orange, public holidays green, other notable days blue. A closing
day is always the bottom bubble of a day cell. The colours are defined in `BUBBLE` in
`render_cal.py`.

## Next year

1. Put the new photos into the month folders (and `img/cover/`).
2. Update `kita_holiday.json` with the new closing days.
3. Run `python3 generate_calendar.py` to go through the photos and correct crops, rotation and the cover.
4. Run `python3 render_cal.py --year <year>` (without `--year` it is the next year; the editor renders that too).

## Licence and credits

Licensed under the [MIT licence](LICENSE).

- **Libraries:** [ReportLab](https://www.reportlab.com/) (BSD-3-Clause) and [Pillow](https://python-pillow.org/) (MIT-CMU / HPND).
- **Data:** the public holidays of Baden-Württemberg and the example closing days in `*_holiday.json` are written by hand; check them against the official sources before printing.
- The photos in your `img/` folder stay yours and are not part of this repository.
