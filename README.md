# cal-gen

Generates a Kita wall calendar as a PDF: A3 portrait, one cover page plus one page per month.
The top half of each month page shows four photos, the bottom half the month grid with
public holidays (Baden-Württemberg) and the Kita's closing days.

## Requirements

- Python 3
- `reportlab` and `Pillow` (`pip install reportlab pillow`)

## Usage

```
python3 make_calendar.py [--year 2027] [--out calendar_2027.pdf] [--artwork img] [--name "Unsere Kita"]
```

| Option      | Default              | Meaning                              |
|-------------|----------------------|--------------------------------------|
| `--year`    | `2027`               | Calendar year                        |
| `--out`     | `calendar_<year>.pdf`| Output file                          |
| `--artwork` | `img`                | Folder with the photos (see below)   |
| `--name`    | `Unsere Kita`        | Name printed on the cover            |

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

Optional per-image adjustments. The key is `folder/filename`; missing entries use the defaults.

```json
"01_januar/3_100_0106.JPG": {"rotate": 0, "zoom": 1, "offset_x": 0, "offset_y": -1}
```

- `rotate`: extra clockwise rotation in degrees, applied after the EXIF rotation.
- `zoom`: `1` = the frame is filled with the largest possible part of the image, larger values
  zoom in.
- `offset_x`, `offset_y`: which part stays visible when the image is cropped to its frame.
  `-1` = left / top edge, `0` = centre, `1` = right / bottom edge.

The cover can be any image. Set the top-level entry `"cover"` to the same fields plus
`"image": "folder/filename"`. Without it, the first file in `img/cover/` is used.

### Crop editor

```
python3 edit_crops.py
```

A small window (Tkinter) to go through all photos and choose the visible part with a yellow
rectangle that has the shape of the frame in the calendar. The editor writes `img.json`
and then renders the calendar.

| Action | Mouse | Keyboard |
|--------|-------|----------|
| Next image (skip) / previous | buttons | `Space`, `PageDown`, `N` / `Backspace`, `PageUp`, `P` |
| Move the crop | drag | arrow keys (`Shift` = bigger steps) |
| Zoom | wheel | `+` / `-` |
| Rotate | buttons | `R` clockwise, `L` counter-clockwise |
| Reset the image | button | `Z` |
| Cover | button | `C`: the current image becomes the cover and its crop is edited (frame shape of the cover). `C` again returns to the month crop. |
| Show / hide month and file name | button | `I` |
| Save `img.json` and render the calendar | button | `Ctrl+S` |
| Save and quit | window close | `Esc`, `Q` |

The info overlay shows the month, the file name and whether the image is one of the four shown in
its month (and where) or a spare.

## Days in the calendar

- `common_holiday.json`: public holidays and other notable days. Each entry has a `name`, a
  `holiday` flag (`true` = public holiday in Baden-Württemberg) and one date rule: `fixed`
  (`"MM-DD"`), `easter` (days relative to Easter Sunday), `nth_weekday`
  (`[month, weekday, n]`, Monday = 0) or `advent` (1 to 4). Works for any year.
- `kita_holiday.json`: Kita closing days, either `{"name", "date"}` or `{"name", "from", "to"}`
  with `YYYY-MM-DD` dates. Multi-day closings get one bubble per day.

Bubble colours: closing days orange, public holidays green, other notable days blue. A closing
day is always the bottom bubble of a day cell. The colours are defined in `BUBBLE` in
`make_calendar.py`.

## Next year

1. Put the new photos into the month folders (and `img/cover/`).
2. Update `kita_holiday.json` with the new closing days.
3. Run `python3 edit_crops.py` to go through the photos and correct crops, rotation and the cover.
4. Run `python3 make_calendar.py --year <year>` (the editor already renders the default year).
