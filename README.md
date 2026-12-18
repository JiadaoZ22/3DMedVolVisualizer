# 3DMedVolVisualizer

A lightweight, offline-capable 3D medical volume visualizer (two-pane NIfTI comparison + static HTML reports).

1. **Variant viewer (interactive, two-pane NIfTI comparison)** — a small Python
   server + niivue page that shows one shared backdrop volume (CTA/T1/MRI) with
   an independently selectable integer label map in each pane, synchronised
   crosshair/camera, ½-res pyramids generated on demand, and per-label volume
   readouts. Works on your own NIfTI folders or on a prebuilt dataset.
   See **[docs/VARIANT_VIEWER.md](docs/VARIANT_VIEWER.md)**. Quick start:
   `./run_variant_viewer.sh` (synthetic phantom demo → http://127.0.0.1:8796/demo/index.html).
2. **Static HTML reports (E2E DK / MSurfer)** — single-file HTML reports that
   render **T1 + aparc+aseg parcellation + reconstructed cortical surfaces +
   hippocampal HBT labels** in 3D / multiplanar slices, with per-region Dice
   tables, surface KPIs (ASSD/HD95, thickness), and switchable per-vertex
   scalar overlays. Rendering engine: **NiiVue 0.57.0** (vendored, no network
   fetches for the recon report; the older parcellation report loads the
   vendored engine via `0_Run/assets`). The rest of this file describes these
   reports.

Both reports have a **🌐 language button at the top-right** that switches the
whole UI between **English and 中文**; the choice is remembered in the browser
(`localStorage`) per report kind. Everything UI is bilingual — labels, buttons,
tooltips, tables, legends, the not-available notes, and the **anatomical ROI /
structure names** (Dice tables and the in-viewer NiiVue label legend).
**Subject/sample IDs are never translated** (e.g.
`BeijingZZH__nii_CIFMS_20230806_S3_sub017_GRQ`); the `（仅 FS）` suffix is the
localized FreeSurfer-only badge, not part of the id. Scientific tokens (Dice,
ASSD, HD95, mm, `aparc+aseg`, FreeSurfer) stay canonical in both languages.
Chinese ROI names have one source of truth: `materials/roi_names.zh.json`.

## ▶ Start the service (required — reports do not run over `file://`)

The reports are ES modules and browsers block module imports from `file://`.
Serve the **repository root** (so the relative `../assets/…` niivue link in the
older reports resolves), then open the report path in a browser:

```bash
cd path/to/3DMedVolVisualizer
python3 -m http.server 8077 --bind 127.0.0.1     # served static reports (port 8077)
./run_variant_viewer.sh demo 8796                # variant viewer (see docs/VARIANT_VIEWER.md)
```

Then open:

| Report | URL |
|---|---|
| **Current recon compare** (self-contained) | http://127.0.0.1:8077/0_Run/20260914_recon-compare_cand2/compare_dev.html |
| Any older report | http://127.0.0.1:8077/0_Run/`<run-folder>`/`<file>`.html |

- Bound to `127.0.0.1` (local only). To view from another machine on your
  Tailscale network, use `--bind 0.0.0.0` and connect to
  `http://<this-host-tailscale-ip>:8077/...` (Tailscale encrypts the link).
- Stop the server with `Ctrl-C` (or `fuser -k 8077/tcp`).
- The recon report is fully self-contained (niivue inlined), so it also opens
  straight from any static host or a double-click after `python -m http.server`.
  The parcellation reports must be served from the repository root because they
  import `../assets/niivue-0.57.0/index.js` (resolved by the
  `0_Run/assets → ../materials/assets` symlink).

See **[docs/START_SERVICE.md](docs/START_SERVICE.md)** for remote access, port
conflicts, and a one-command helper.

## Folder convention (mirrors `../E2E_DK_Parcellation`)

| Path | Holds |
|---|---|
| `scripts/` | Builder + verifier source (Python). Nothing generated here. |
| `scripts/variant_viewer/` | Two-pane NIfTI viewer: dataset builder, index renderer, HTTP server, demo generator. |
| `materials/` | Static inputs the builders consume: `materials/assets/niivue-0.57.0/` (vendored engine), `materials/templates/*.html`, `materials/variant_viewer/template.html`. |
| `viewer_data/` | Generated variant-viewer datasets (git-ignored): one folder per dataset, each with `manifest.json`, `index.html`, `<case>/<file>.nii.gz`, `<case>/fast/` cache. `demo/` is built by `make_demo.py`. |
| `run_variant_viewer.sh` | Launcher for the variant viewer (`./run_variant_viewer.sh [dataset|dir] [port]`). |
| `0_Run/` | Dated running records — one folder per build/run, each holding the generated `.html` (outputs) **and its logs** (e.g. `verify_metrics.log`). There is no separate log folder. `0_Run/assets` is a symlink to `../materials/assets` so the older parcellation HTML's baked `../assets/niivue…` link keeps resolving. |
| `x_Report/` | Dated analysis/spec reports (not raw outputs). |
| `docs/` | How-to guides (starting the service, etc.). |

Generated HTML is **data**, kept under `0_Run/<date>_<name>/` and git-ignored;
source lives in `scripts/` + `materials/`.

## Scripts

- `scripts/build_report.py` — v1 **parcellation** report (T1 + GT + one model
  prediction; loads niivue relatively). See its module docstring.
- `scripts/build_compare_recon.py` — **full reconstruction compare** report
  (our Try2 vs FreeSurfer: white/pial geometry, per-vertex overlays with honest
  not-available gating, ASSD/HD95/thickness KPIs, parcellation Modes 1–4).
  Produces a fully self-contained HTML (niivue inlined).
- `scripts/retemplate_compare_recon.py` — re-render an **already-built**
  self-contained recon HTML against the *current* template (transplants its
  embedded manifest verbatim). Use this to pick up template-only changes (e.g.
  the language button) when the raw `/tmp/viz_compare` staging has been cleared;
  payloads and KPIs are preserved exactly. Then run the verifier.
- `scripts/hbt_viz.py` — display tables (names + colors) for the Hippocampus
  Segmenter HBT labels (head/body/tail), consumed by `build_compare_recon.py`.
- `scripts/verify_compare_recon.py` — independent metric check: re-derives the
  coordinate transforms and ASSD/HD95/thickness from raw surfaces and compares
  to the values embedded in a built HTML.

> **Status (2026-09-30):** the reconstruction compare (C12 v0.6.0) and the
> Hippocampus Segmenter HBT display are merged to `main` (merge commit
> `1f2621d`).

## Typical use

```bash
PY=python3                                   # any Python with nibabel + numpy
cd path/to/3DMedVolVisualizer

# full reconstruction compare (self-contained) from raw staging
$PY scripts/build_compare_recon.py \
    --dev /tmp/viz_compare/compare_dev \
    --out 0_Run/20260914_recon-compare_cand2/compare_dev.html

# …or, when /tmp staging is gone but a built HTML exists, refresh the shell only:
$PY scripts/retemplate_compare_recon.py \
    --in  0_Run/20260914_recon-compare_cand2/compare_dev.html \
    --out 0_Run/20260914_recon-compare_cand2/compare_dev.html

$PY scripts/verify_compare_recon.py 0_Run/20260914_recon-compare_cand2/compare_dev.html

# serve and open (see “Start the service” above)
python3 -m http.server 8077 --bind 127.0.0.1
```

## Running records currently in `0_Run/`

- `20260906_parcellation_aimp-smoke/` — early AIMP checkpoint predictions (not converged).
- `20260912_parcellation_holdout40/` — holdout-40 parcellation reports (12-subj recommended, full 40, smoke).
- `20260912_pcl-compare_cand1/`, `20260912_pcl-compare_cand2/` — parcellation-only compare candidates.
- `20260913_pcl-compare_cand3/` — parcellation-only compare candidate.
- `20260914_recon-compare_cand{1,2,3}/` — full reconstruction compare; **cand2** is the current version (bilingual UI).

See `x_Report/20260914_recon-compare/` for the extension spec, verifier rubric,
and the FreeSurfer-vs-Try2 product-gap analysis.

## Adding UI text / translations

All visible UI strings are routed through an i18n dictionary in each template:
static nodes carry `data-i18n` (text) / `data-i18n-html` (markup) /
`data-i18n-title` (tooltip), and JS-rendered strings call `t("key", vars)`.
Each key must exist in **both** the `en` and `zh` objects.

**ROI / structure names** are not in those dictionaries. English names come
from the manifest (built from `b_Configs/label_map.json`); Chinese names come
from the single-source **`materials/roi_names.zh.json`**, which the builders
bake into the `/*__ROI_ZH__*/{}` marker. Add a new structure's Chinese name
there (keyed by target id). **Never** add subject/sample ids to that map.

After editing a template or `roi_names.zh.json`, rebuild a report
(`build_*.py`, or `retemplate_compare_recon.py` to re-shell an existing recon
HTML) and hard-refresh the browser.
