# AstroImageFilter

[简体中文](README.md) ｜ **English**

A frame-screening and stacking tool for astrophotography, built for whole-shoot batches spanning multiple nights, trips and filters: turn one shoot into a project, auto-group frames by field, review quantified per-frame criteria, then align, stack and produce finished images — all in a single interface, with no shuttling files between tools.

- **Organized by field**: frames across nights and filters are grouped by sky region, with group numbers ordered by field. The drift map and sky-survey background show where coverage is missing and how large the result sits in the sky.
- **Evidence, not verdicts**: star count, FWHM, saturation, trail ratio and track detection are listed item by item; three preset levels are adjustable, criteria are configurable and verdicts can be overridden manually. Sources are read-only — never touched or deleted.
- **Stacking included**: alignment, canvas and Kappa-style stacking are pure numpy + OpenCV with no dependency on Siril or other external tools; queue the whole screen → align → stack pipeline in one click.

Supported inputs: FITS / RAW (CR2, NEF, ARW, DNG, etc.; requires `rawpy`) / TIFF / JPG / PNG.

## What it does

| Stage | What it does |
|---|---|
| Organize lights | One shoot = one project, browsed as cover flow or tiles; smart-telescope and camera presets applied on creation (Seestar S30 Pro, etc.) |
| Scan & group | Recursively collect frames, cluster by sensor size, filter and pointing; suggest grouping thresholds; merge or split groups manually, or sort into subfolders on disk by pointing |
| Drop bad frames | Per-frame metrics and anomaly flags; sortable result table with double-click verdict edits; star markers overlaid on the preview (green = normal, red = trail); CSV export; rejects sent to the system recycle bin |
| Check coverage | Group table lists frame count, total exposure, X / Y / radial drift; drift map plots each frame's landing point and coverage boxes in real sky coordinates and marks missing coverage; products can be overlaid for comparison, and mosaic products can be nudged manually |
| Align & stack | Five reference-frame modes, three canvas modes, Kappa-Sigma / mean / median; chained or parallel alignment; reusable star cache and alignment matrices |
| Sky map | Aladin Lite + DSS2 real survey background, with projects placed at true field of view and rotation; layers include coordinates grid, horizon (and Moon), object names and project names; time can be set to a moment or fast-forwarded |
| One-click run | Background queue runs screen → align → stack sequentially; progress lives in a lower-left overlay and does not occupy the current page |

The four top pages map to the table above: ① Project Library → ② Filter & Detect → ③ Align & Stack → ④ Sky Map; the top-right Settings is an overlay on the current page.

Each output is a trio: FITS (float32) + same-name PNG + alignment-report CSV. PNG and the in-app preview share the same stretch; the parameters used are recorded in the FITS header for later reference.

## Quick start

| Platform | How to launch |
|---|---|
| Windows | Double-click `启动_GUI.bat` (missing dependencies are installed automatically) |
| macOS | `python astro_filter_gui_qt.py`. `启动_GUI.command` still points to the removed Tk version — do not double-click it for now |

On Windows with dependencies already installed you can also run directly:

```powershell
python astro_filter_gui_qt.py
```

See `requirements.txt` for dependencies: `python -m pip install -r requirements.txt`.

## What it judges

| Check | Criterion |
|---|---|
| Stars too large / too small | Star FWHM: too small = undersampled, too large = defocus or wind |
| Overexposure | Saturated pixel ratio and saturated star count |
| Satellite / meteor trails | Two along-line significance thresholds (separating straight lines from noise) |
| Aircraft trails | Collinear short segments or a row of collinear bright dots |
| Star trails | Major/minor axis ratio of star connected components |
| Ghost stars | Multiple peaks on one star position |
| Supporting metrics | Star count (clouds / focus failure), sky background (light pollution / moonlight) |

Thresholds are not fixed: switch between three presets (Strict / Moderate / Rough) or fine-tune individual items.

## Two engines

| File | Role |
|---|---|
| `astro_image_filter.py` | Detection engine: read frames, find stars, compute metrics, issue verdicts |
| `astro_stack.py` | Stacking engine: align, canvas, combine, write outputs |

Both are pure numpy + OpenCV with no Siril-style external dependency, and can run standalone from the command line without the UI.

## Where files live

| Item | Location |
|---|---|
| Global settings | Windows `%APPDATA%\AstroImageFilter\config.json`; macOS `~/Library/Application Support/AstroImageFilter/config.json` |
| Project library | `projects.json` in the same folder (full config of every project) |
| Process files | `<lights folder>\process_files` (star cache, alignment matrices, alignment report) |
| Products | The output folder set per project |

Corrupted or deleted config only falls back to defaults; it will not stop the app from starting.

## Version

Current **v3.1.246**.

The repository holds only runtime code and launch scripts; development docs (architecture, gotcha log, full CLI options) are maintained locally and not committed.
