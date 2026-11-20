# cal-gen notes for Claude

## Building the zip

When the user asks for a zip of the project:

1. Commit pending changes first, as separate commits per topic (split hunks with
   `git diff -U0` + `git apply --cached --unidiff-zero`). Do not stage `cal-example.png` deletion unless asked.
2. Build it from the parent directory, including `.git` but excluding everything git-ignored
   (`img/`, `img.json`, `*.pdf`, `__pycache__/`, `.superpowers/`) and the zip files themselves:

```
cd .. && rm -f cal-gen/cal-gen.zip && zip -rq cal-gen/cal-gen.zip cal-gen \
  -x "cal-gen/cal-gen.zip" "cal-gen/Kalender Generator.zip" "*/__pycache__/*" \
     "cal-gen/img/*" "cal-gen/img.json" "*.pdf" "cal-gen/.superpowers/*"
```

Result: `../cal-gen/cal-gen.zip` (a few MB). Check with `unzip -l`.

## Rendering

After every visual change re-render and open the PDF:
`python3 render_cal.py --year 2027 --out "Kalender 2027.pdf"`, then `xdg-open "Kalender 2027.pdf"`.
