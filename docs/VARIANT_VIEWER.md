# Variant viewer — two-pane NIfTI volume comparison

A self-contained, browser-based viewer for comparing a **shared backdrop volume**
(CTA, T1, MRI, …) with **one integer label map per pane**. Each pane has its own
dropdown of overlays; camera angle, zoom and crosshair are synchronised. It is
plain HTML/JS + a small Python standard-library server, with [niivue
0.57.0](https://github.com/niivue/niivue) vendored locally — **no CDN, no build
step, works offline/air-gapped**.

```
3DMedVolVisualizer/
├── run_variant_viewer.sh               # one-command launcher
├── scripts/variant_viewer/
│   ├── build_dataset.py                # <case>/<volume>.nii.gz -> manifest.json
│   ├── render_index.py                 # manifest + niivue -> index.html
│   ├── viewer_server.py                # static server + on-demand ½-res pyramids
│   └── make_demo.py                    # synthetic phantom demo (no patient data)
├── materials/
│   ├── variant_viewer/template.html    # the app (placeholders filled by render_index)
│   └── assets/niivue-0.57.0/index.js   # vendored engine
└── viewer_data/                        # generated datasets (git-ignored)
    └── demo/                           #   created by make_demo.py
```

## Quick start — the synthetic demo

```bash
cd path/to/3DMedVolVisualizer
./run_variant_viewer.sh
# -> builds the synthetic phantom dataset if missing,
#    renders viewer_data/demo/index.html,
#    serves http://127.0.0.1:8796/demo/index.html
```

Open the printed URL. The demo has two procedural phantom cases, a grayscale
backdrop and three label maps (`reference`, `method_A`, `method_B`) with labels
1/2/3. No medical data is involved.

## Use your own volumes

Arrange your NIfTI files one folder per case:

```
my_volumes/
  case_001/
    CTA.nii.gz           # backdrop (scalar); anything matching --cta-glob
    model_v1.nii.gz      # label map (integer codes 0..N), one file per arm
    model_v2.nii.gz
    reference.nii.gz
  case_002/
    CTA.nii.gz
    ...
```

Build the dataset (symlinks by default, `--copy` to copy the files):

```bash
python3 scripts/variant_viewer/build_dataset.py \
    --src  /path/to/my_volumes \
    --out  viewer_data/my_dataset \
    --config my_dataset_config.json      # optional: titles, labels, groups
./run_variant_viewer.sh my_dataset 8796
# -> http://127.0.0.1:8796/my_dataset/index.html
```

A dataset that already exists elsewhere (with its own `manifest.json`) can be
served directly:

```bash
./run_variant_viewer.sh /path/to/parent_of_dataset 8796
# -> http://127.0.0.1:8796/<dataset-folder-name>/index.html
```

`build_dataset.py` requires every mask to share the backdrop's shape (it
validates shape, refuses volumes above `--max-voxels`, default 800 M voxels),
and records per-label voxel count, volume in mL and z-extent for every arm. Use
`--dedupe` to hash arms and mark byte-identical ones (`≡ …` in the pane meta).

### Optional config JSON

```json
{
  "title": "My comparison",
  "subtitle": "baseline vs two methods",
  "label_codes": {"1": "TL", "2": "FLP", "3": "THR"},
  "label_colors": {"1": [255, 93, 93], "2": [255, 209, 102], "3": [76, 201, 240]},
  "groups": {"gt": "Ground truth", "baseline": "Baseline", "method": "Methods"},
  "arms": {
    "gt":       {"label": "Ground truth", "group": "gt", "badge": "ref"},
    "model_v1": {"label": "Model v1", "group": "baseline", "badge": "base", "note": "trained 2026-01"},
    "model_v2": {"label": "Model v2", "group": "method", "note": "L2 + crops"}
  },
  "default_left": "model_v1",
  "default_right": "gt"
}
```

`arms` only needs to list arms you want to relabel — others default to their
file stem. `label_codes` names integer codes; colour per code is optional.

## How it works

* **Manifest** (`<dataset>/manifest.json`) — written by `build_dataset.py`, read
  by `render_index.py` and `viewer_server.py`:

  | key | meaning |
  |---|---|
  | `title`, `subtitle` | header text (optional) |
  | `arms[]` | `{key, label, group?, badge?("base"\|"ref"), short?, note?}` |
  | `label_codes` | `{"1": "TL", …}` — displayed names for integer codes |
  | `label_colors?` | `{"1": [r,g,b], …}` — 0–255 RGB per code (default palette) |
  | `groups?` | display titles for arm groups |
  | `default_left`, `default_right` | initial arm keys per pane |
  | `cases[]` | `{key, name, grid:{shape,spacing}, files:{cta, <armKey>: path, …}, measures:{<armKey>:{<label>: {vox, volume_mL, z_first, z_last}}}, identical?, provenance?, flags?}` |

  `files` paths are relative to the dataset directory. `measures` labels use the
  `label_codes` names (falling back to the numeric code).

* **Render** (`render_index.py`) — substitutes the manifest JSON and the
  bundled niivue JS into `materials/variant_viewer/template.html` and writes
  `<dataset>/index.html` (~3 MB). The page contains everything except data.

* **Serve** (`viewer_server.py --root DIR --port N`) — a stdlib HTTP server over
  `DIR`. A request for `<dataset>/<case>/fast/<name>` generates the ½-resolution
  cache from `<dataset>/<case>/<name>` **on first use** and then serves it:
  - scalar volumes: 2× block mean in z-chunks, window/level at 0.5/99.5
    percentiles → `uint8` (≈8× smaller);
  - label maps (arm keys from the manifest, or any `*label.nii.gz` /
    `*mask.nii.gz`): nearest-voxel 2× decimation, integer codes preserved
    (`int16`), never mean-pooled;
  - volumes whose affine is k→Inferior are flipped to k→Superior for display
    only (source files are untouched).

  `<dataset>/<case>/canon/<name>` serves the full-resolution volume in canonical
  orientation (copied only if a flip is needed).

* **Page** — left/right panes each load the same backdrop + the chosen label
  map as an integer LUT (lengthiest label from `label_codes`). Toggles: ½-res
  pyramid vs full-res, camera/slice sync. Changing only the arm reloads just
  the label map (backdrop and camera stay); changing the case reloads both.
  Crosshair/camera sync copies niivue scene state directly (the native sync
  path has a stale-cache quirk in this bundle build).

## Troubleshooting

| symptom | fix |
|---|---|
| `manifest not found` on launch | build the dataset first (`build_dataset.py`), or run `./run_variant_viewer.sh` with no args for the demo |
| `404` on `fast/…` | the browser requested a file absent from the case folder — check `manifest.json` paths |
| labels render as grey/uint8 | the mask filename is not in the manifest `arms` and lacks a `label`/`mask` suffix → add it to the config `arms` and rebuild, or rename to `*_label.nii.gz` |
| slow first load of a case | expected: the ½-res pyramid is generated on first request and cached in `<case>/fast/`; later loads are instant |
| `Address already in use` | pick another port: `./run_variant_viewer.sh demo 8797` |
| blank page / module errors | you opened `index.html` from disk — use the `http://127.0.0.1:…` URL |

## Files

* `run_variant_viewer.sh` — launcher (demo by default).
* `scripts/variant_viewer/*.py` — builder, renderer, server, demo generator.
* `materials/variant_viewer/template.html` — UI source.
* `materials/assets/niivue-0.57.0/index.js` — vendored rendering engine.
* `viewer_data/` — generated datasets (git-ignored).
