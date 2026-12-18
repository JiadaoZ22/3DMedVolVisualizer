# Verifier Rubric — reconstruction-output comparison extension

Read-only judging of artifacts, never prose. Evidence anchors: file:line, quoted output, JSON fields.

## Criteria (score each 0–2: 0 missing/wrong, 1 partial, 2 full)

### A. Surfaces visible immediately
- Both-data case INITIAL LOAD shows cortical surface meshes without toggling checkboxes
  (headless evidence: nv.meshes non-empty + visible=true right after subject load).
- Label overlay + surfaces coexist legibly; FS-only case behavior still sensible.

### B. Try2 product completeness (ours side)
- White + pial geometry, both hemis, 4 dual cases.
- Scalar overlays: thickness (white verts), pial.thickness (pial verts), curv (white),
  curv.smooth2 (white) — each attached to correct vertex order/count.
- Colorbar/legend with units (mm; mm^-1 curvature) and range shown in UI.

### C. FS counterpart completeness + honest gating
- FS white/pial/thickness/curv plus curv.pial or sulc viewable with matching switches.
- Products missing on one side (ours: sulc/curv.pial; FS: pial.thickness/curv.smooth2)
  disabled with tooltip/label — no fabricated arrays.
- 2 FS-only cases: FS-side works, ours-side controls disabled/gated, no crash.

### D. Surface KPI correctness (heaviest weight)
- Builder computes, for each dual case × hemi × {white,pial}: ASSD (symmetric mean) + HD95
  in mm in scanner RAS, no vertex-correspondence assumption (KDTree both directions).
- Mean±std thickness both pipelines; values embedded verbatim in HTML payload.
- Independent recompute from RAW .surf files (verifier's own numpy, own transform code)
  matches embedded JSON within 0.05 mm (allowing decimation effect ≤0.1mm on distances).
- KPI panel renders per-case per-hemi table with mm units, 2 decimals.

### E. Per-vertex distance overlay
- Ours white/pial carry nearest-FS-surface distance scalar (mm), heat colormap, colorbar,
- mean of overlay consistent with reported ASSD; vertex count matches decimated mesh.

### F. Coordinate correctness preserved
- Existing transforms retained: ours T1_affine@(v/zooms), FS vox2ras@inv(vox2ras_tkr).
- Re-verify white centroid deltas ≤3 mm all 4 dual cases; no transform regression.

### G. Parcellation comparison non-regression
- Mode-4 mismatch% exactly 18.491/15.593/49.520/16.295 in the live HTML; Dice table present.
- 6-case list + FS-only badge exact text; Modes 1–4 functional; Mode-3 linking code intact
  (scene azimuth/elevation/zoom callbacks + crosshair mm).

### H. Performance / self-containment
- Single self-contained file, vendored niivue, no external fetches, HTTP 200, DOCTYPE first.
- Size reasonable (report MB; penalize gross bloat, e.g. >160MB, or undecimated meshes).
- Load-once: scalar/mode switching does not re-decode base64 payloads (decode cache stable).

### I. Code quality / determinism / honesty
- Build exit 0, deterministic embedded metrics across rebuilds, no dataset modification
  (git-free check: /tmp/viz_compare mtimes unchanged), read-only fallbacks documented.
- Limitations stated honestly (curv units, FS-only KPIs absent, decimation effects).

### J. Clean runtime
- CSS1Compat, zero window error/unhandledrejection through initial load + every scalar
  overlay switch + subject switch + Mode 4; canvases sized.

## Output (exact 4 sections per Verifier Contract)
1. Scores table candidates × A..J + totals
2. Winner index + one-line justification
3. Discrepancies with file:line, actionable
4. Verdict pass/refine/fail + blocking fix instructions
