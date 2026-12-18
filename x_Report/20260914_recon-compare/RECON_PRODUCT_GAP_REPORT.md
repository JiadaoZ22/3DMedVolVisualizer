# FreeSurfer cortical reconstruction — products clinicians visualize, and the gap in our Try2 pipeline

**Scope.** This inventories what a standard FreeSurfer `recon-all` cortical reconstruction produces, which of those products clinicians/radiology-research workflows routinely open in a viewer, and what our in-house **Try2_FDL_Reconstruct** pipeline currently emits — so the gap between the two is explicit rather than assumed. Every "present/absent" claim below was checked against the actual on-disk outputs of one of our dual cases (`BeijingZZH…S3_sub017_GRQ`: FreeSurfer 8.0.0 `recon-all`, and our staged Try2 `surf/` folder). It is a technical product-gap analysis, **not** a clinical report.

---

## 1. What FreeSurfer actually runs and builds

Our FreeSurfer 8.0.0 runs used the standard `recon-all` autorecon pipeline (45 distinct stages recorded in `scripts/recon-all.cmd`). Grouped logically:

| Block | Stages (from the run log) | Representative outputs |
|---|---|---|
| **Preprocessing / volume** | MotionCor, Nu (N3 inhomogeneity), Intensity normalization, EM, CA (talairach), MCADura, VSinus, EntoWM, CC, Merge, Mask | `mri/nu.mgz`, `mri/norm.mgz`, `mri/brain.mgz` (skull-stripped), `mri/T1.mgz`, `mri/transforms/talairach*` |
| **Subcortical segmentation** | WM, Fill, ASeg, Relabel, APas-to-ASeg | `mri/aseg.mgz`, `mri/aparc+aseg.mgz`, `mri/wm.seg.mgz`, `mri/wmparc.mgz` |
| **Surface extraction** | Tessellate, Smooth1, Inflation1, QSphere, Fix (topology), Smooth2, Inflation2, WhiteSurfs, T1PialSurf | `surf/{lh,rh}.white`, `.pial`, `.inflated`, `.smoothwm`, `.sphere`, `.sphere.reg`, `.orig`, `.qsphere` |
| **Morphometry scalars** | Curv, AvgCurv, Surf, Jacobian, thickness, area, Curvature, WM/GM, AutoDetGWStats | `surf/{lh,rh}.curv`, `.sulc`, `.thickness`, `.area`, `.area.pial`, `.avg_curv`, `.jacobian_white`, `.volume`, `.w-g.pct.mgh` |
| **Cortical parcellation** | CortexLabel, WhitePreAparc, Cortical, Parcellation, AParc-to-ASeg, WMParc, BA_exvivo | `label/{lh,rh}.aparc.annot` (Desikan–Killiany), `.aparc.a2009s.annot` (Destrieux), `.aparc.DKTatlas.annot` (DKT), `mri/aparc.a2009s+aseg.mgz`, `mri/aparc.DKTatlas+aseg.mgz` |
| **Tabular stats** | (per-stage, written to `stats/`) | `stats/aseg.stats`, `stats/{lh,rh}.aparc.stats`, `.a2009s.stats`, `.DKTatlas.stats`, `.curv.stats`, `.w-g.pct.stats`, `wmparc.stats` |

Key point: **FreeSurfer is a full volume + surface + parcellation + statistics system**, not only a surface fitter. Roughly half its deliverables are volume labels and numeric tables.

## 2. Products clinicians / imaging researchers routinely visualize

In `freeview`, FreeSurfer's own viewer (and third-party tools such as 3D Slicer, MRtrix, Brainstorm/FieldTrip), the routinely opened items are:

**A. The four standard surface representations** (geometry, per hemisphere):
- `white` — WM/GM boundary (we have this)
- `pial` — GM/CSF boundary (we have this)
- **`inflated` / `smoothwm`** — the brain "blown up" so buried cortex is visible; *the* surface on which clinicians read sulcal patterns and project functional/parcellation data
- **`sphere` / `sphere.reg`** — the canonical spherical surface used for inter-subject alignment and group mapping

**B. Per-vertex morphometric overlays** (the scalar painted onto a surface):
- `thickness` — cortical thickness (we have this, on white)
- **`sulc`** — sulcal depth / folding (gyri vs sulci); the most common anatomical surface overlay
- `curv` / **`avg_curv`** — curvature (we have our own `curv`; FreeSurfer additionally has smoothed `avg_curv`)
- **`area`, `area.pial`, `area.mid`** — cortical surface area at white, pial, and mid-cortex
- **`volume`** — cortical gray-matter volume per vertex
- **`jacobian_white`** — local areal deformation vs the sphere
- **`w-g.pct.mgh`** — WM/GM intensity-contrast percent (a tissue-contrast QC measure)

**C. Cortical parcellation annotations** (discrete colored labels on the surface):
- Desikan–Killiany `aparc.annot` (34 cortical labels/hemisphere — the atlas our DK task targets)
- **Destrieux `aparc.a2009s.annot`** (75 finer labels/hemisphere) and **DKT `aparc.DKTatlas.annot`**
- **Brodmann (`BA_exvivo`)** and functional-area labels (MT, V1/V2, entorhinal/perirhinal, hOc/mpm visual/fusiform areas)

**D. Volumes overlaid on the MRI** (3D slices, not surfaces):
- `brain.mgz` / `norm.mgz` as the anatomical underlay
- `aseg.mgz` and **`aparc+aseg.mgz`** (subcortical + cortical segmentation in voxel space — our voxel-parcellation Modes already target this)
- **`wmparc.mgz`** — cortical parcellation sampled into white-matter voxels
- skull-stripping/QC volumes: `brainmask.mgz`, `filled.mgz`, `wm.mgz`, defect masks

**E. Quantitative tables** — usually consumed numerically rather than rendered, but central to clinical/research review: `aseg.stats` (we observed e.g. `BrainSegVol`, `eTIV`, `CortexVol`, `SubCortGrayVol`, ventricular volume, surface-hole counts) and per-parcel `aparc.stats` rows giving, for each gyrus, **surface area, volume, mean & std thickness, and curvature**.

## 3. What OUR Try2_FDL_Reconstruct pipeline actually emits

Our Try2 subject folder contains a **single `surf/` directory** with six products per hemisphere:

```
lh.white  lh.pial  lh.thickness  lh.curv  lh.curv.smooth2  lh.pial.thickness   (+ rh.*)
```

So our pipeline produces:
- **Geometry:** `white`, `pial` ✓
- **Thickness:** `thickness` (on white) and an extra `pial.thickness` (thickness sampled on pial vertices) ✓
- **Curvature:** `curv` and `curv.smooth2` (Laplace–Beltrami mean-curvature magnitudes) ✓

It produces **no** inflated/spherical surfaces, **no** sulcal depth, **no** area/volume/jacobian/w-g.pct morphometry, **no** surface `.annot` parcellations, **no** subcortical `mri/` segmentation, and **no** `stats/` tables. (Parcellation in our system comes from the separate FDL label/parcellation stage, surfaced in the report's Modes 1–4 as `aparc+aseg`-equivalent voxel labels — not as a surface `.annot`.)

## 4. Honest gap matrix

| Product | FreeSurfer | Our Try2 | Routinely visualized by clinicians | Status in the compare report |
|---|---|---|---|---|
| white / pial geometry | ✓ | ✓ | yes (base surfaces) | shown both pipelines |
| `thickness` (white) | ✓ | ✓ | **yes** | overlay both pipelines |
| `pial.thickness` | ✗ (FS is white-only) | ✓ | occasionally | overlay, ours only — **annotated empty on FS** |
| `curv` | ✓ (signed) | ✓ (LB magnitude) | yes | overlay both (sign convention noted) |
| `curv.smooth2` | ✗ (FS has `avg_curv`, different) | ✓ | sometimes | overlay, ours only — **annotated empty on FS** |
| `curv.pial` | ✓ | ✗ | sometimes | overlay, FS only — **annotated empty on ours** |
| **`sulc` (sulcal depth)** | ✓ | ✗ | **yes — primary anatomical overlay** | overlay, FS only — **annotated empty on ours** |
| **`inflated` / `smoothwm`** | ✓ | ✗ | **yes — default reading surface** | not present |
| **`sphere` / `sphere.reg`** | ✓ | ✗ | yes (alignment/group) | not present |
| **`area`, `area.pial`, `volume`, `jacobian_white`, `w-g.pct`** | ✓ | ✗ | yes (morphometry studies) | not present |
| **surface `.annot`** (DK / Destrieux / DKT / BA) | ✓ | ✗ (we use voxel labels) | **yes** | voxel labels shown in Modes 1–4, not as surface annot |
| **subcortical `aseg` / `wmparc` (mri)** | ✓ | via separate label stage | **yes** | aparc+aseg voxel labels shown |
| **`stats/*.stats` tables** | ✓ | ✗ | yes (numeric QC / cohorts) | surface KPIs (ASSD/HD95/thickness) computed by our builder, but no per-gyrus FS-style table |
| distance-to-other-surface | — | comparison metric only | QA | `dist` overlay on ours (dual cases) |

## 5. What this means and what is worth adding

The products clinicians most often open that we **cannot currently surface**, in rough order of clinical/visualization value:

1. **Inflated surface (`inflated`/`smoothwm`)** — highest visual value. Most surface reading (sulcal pattern, projected labels/function) is done on an inflated brain. Both `inflated` and `sphere` are produced in FreeSurfer by mesh inflation/spherical mapping of the *existing* white mesh, so they are downstream geometry operations we could add on top of our own `white` rather than a new segmentation.
2. **Sulcal depth (`sulc`)** — the default anatomical overlay and the natural partner to an inflated surface. It is a per-vertex scalar derived from the inflated/spherical representation (FreeSurfer's `sulc` is the signed movement during inflation). Producing an honest `sulc` therefore follows naturally from (1). A convex-hull distance proxy is possible but is *not* the FreeSurfer product and should not be presented as one (per current policy the report leaves this overlay empty-and-annotated on our side).
3. **Surface-area / volume / Jacobian morphometry (`area`, `area.pial`, `volume`, `jacobian_white`)** — required for thickness-area-volume morphometry studies; computable from our white/pial pair with added area/quadric integration, but meaningful cross-pipeline comparison needs matched conventions.
4. **Surface parcellation annotations (`.annot`)** — projecting our DK voxel labels onto our surface (nearest-vertex/ribbon sampling) would let the parcellation be read on the anatomy clinicians expect, alongside the existing voxel Modes 1–4.
5. **Per-parcel stats table** — a gyrus-by-gyrus area/volume/thickness/curvature table equivalent to `aparc.stats`; mostly an aggregation of (3)+(4), high value for cohort/Qc reporting.
6. **Additional atlases (Destrieux a2009s, DKT, Brodmann)** and **`wmparc`** — only after the core surface-annotation path exists.

**What we deliberately do not do in the report.** Missing scalars are shown as an **empty viewport with an annotation** explaining which pipeline produces the product — they are never filled with a computed proxy or with the other pipeline's values. The single builder-computed surface layer, `dist` (each of our vertices' nearest distance to the matching FreeSurfer surface), is labeled as a *comparison metric*, exists only on our side, and only for cases where both reconstructions exist.

---
*Generated from the actual FreeSurfer 8.0.0 `recon-all` outputs and Try2 staged outputs for the hold-out dual cases; file inventories verified on disk (45 recon-all stages; 6 Try2 surf products/hemisphere; 44 `mri/`, 95 `label/`, 23 `stats/` FreeSurfer artifacts). Analysis artefact — not a clinical report.*
