# Cortical surface 3D reconstruction without sulcal depth (`sulc`)

**Date.** 2026-09-14
**Scope.** Answers one question raised in the Brain Reconstruction &
Visualization thread: *"Without Sulc's calculation, how can we get a cortical
surface 3D reconstruction model?"* It separates cortical **geometry** from the
per-vertex **sulcal-depth overlay**, shows exactly where our Try2 surface comes
from (no `sulc` involved), and lays out the honest options for obtaining a
sulcus/gyrus cue — including a concrete, dependency-free sulcal-depth proxy we
could add. Every claim about our pipeline is tied to a file; FreeSurfer claims
are taken from the on-disk outputs of a real FreeSurfer 8.0.0 `recon-all`
dual case (see the companion product-gap report). This is a technical
analysis/design note, **not** a clinical report.

---

## 1. The key distinction: the surface model is not the `sulc` overlay

A cortical reconstruction has two logically separate layers:

1. **Geometry** — the triangle mesh: a list of vertices (x, y, z in mm) and
   faces (vertex index triples). This *is* the "3D reconstruction model."
2. **Per-vertex data painted onto that mesh** — scalar arrays with one value per
   vertex, such as `thickness`, `curv`, area, and **`sulc`**. These are
   attributes of an existing mesh, not inputs to building it.

**Sulcal depth (`sulc`) belongs to layer 2.** It is computed *after* the white
surface exists. Therefore a perfectly valid cortical surface 3D model can be
produced with no sulcal-depth calculation whatsoever — and that is precisely
what our Try2 pipeline does today.

The confusion is understandable: FreeSurfer writes geometry and scalars into the
same `surf/` directory during one `recon-all` run, so they appear coupled. The
stage ordering shows they are not — the mesh is built first (Tessellate →
Smooth → Fix topology → WhiteSurfs/T1PialSurf), and `sulc` is written later,
only after spherical inflation (Curv / Surf stages on the inflated surface).

## 2. How our surface is actually built — geometry from tissue labels, no `sulc`

Our `Try2_FDL_Reconstruct` extracts both cortical surfaces directly from the
predicted tissue-label volume using marching cubes. Source of truth:

- Config: `E2E_DK_Parcellation/b_Configs/surface/reconstruct.json`
- Code: `E2E_DK_Parcellation/Common/surface_recon/`
  (`tissue_masks.py`, `marching_cubes.py`, `entry.py`, `curvature.py`).

The sequence is:

1. **Tissue masks from labels.** White-matter and cortical-GM label groups come
   from the single-source `b_Configs/label_map.json → tissue_groups`
   (`tissue_masks.load_tissue_labels_from_label_map`).
2. **Hemisphere split.** L/R by the x-axis midpoint of the cortical-GM mask
   (`hemisphere_split.method = "x_midplane"`).
3. **Two boundary isosurfaces** (`marching_cubes._extract_surface`,
   scikit-image Lewiner marching cubes, `level = 0.5`, `step_size = 1`):
   - **white** = WM↔GM boundary → isosurface of the WM mask.
   - **pial** = GM↔CSF outer boundary → isosurface of the **(WM ∪ cortical GM)**
     combined mask (`combined = wm_mask | gm_mask`).
   - Vertex voxel indices are scaled to mm by voxel size.
4. **Smoothing.** Humphrey-class Laplacian smoothing
   (`trimesh.smoothing.filter_humphrey`): `iterations_white = 3`,
   `iterations_pial = 0` (the pial0 interim), `lambda = 0.5`.
5. **Per-vertex scalars (downstream, optional).** thickness by closest-point
   cKDTree (`thickness.py`) and mean curvature by a cotangent-weight
   Laplace–Beltrami operator (`curvature.py`).

On disk, the canonical writer (`entry._write_hemi_outputs`) emits four products
per hemisphere — `lh/rh.white`, `lh/rh.pial`, `lh/rh.thickness`, `lh/rh.curv`.
The staged dual case additionally carries two optional Try2 scalars,
`lh/rh.curv.smooth2` (neighborhood-smoothed curvature) and
`lh/rh.pial.thickness` (thickness sampled on pial vertices); the compare builder
treats both as per-case optional and annotates them empty when absent. **There is
no `.sulc` in any of this, and none is needed for the white/pial meshes to
exist.** The config states the boundary explicitly —

```json
"phase_stubs": {
  "phase3_sphere_inflation":
    "NOT IMPLEMENTED — future: sphere + inflation + sulcal/gyral maps"
}
```

## 3. What FreeSurfer `sulc` actually is, and why it is expensive

In FreeSurfer, `sulc` is not a property of the folded white mesh alone. It is the
**per-vertex displacement produced when the folded surface is inflated and
mapped toward a sphere**: a vertex deep in a sulcus moves a long way as the
surface opens, a vertex on a gyrus moves little. It therefore depends on the
Phase-3 operations our fast-track reconstruction deliberately omits:

- surface **inflation** (`?h.inflated`, `?h.smoothwm`),
- topological fix/spherical mapping (`?h.qsphere`, `?h.sphere`).

Only once those exist can FreeSurfer-style sulcal depth be measured. Building a
true `sulc` is hence a larger task than "compute one scalar": it needs the
inflation/sphere machinery, which is exactly the unimplemented Phase 3 stub.

**Consequence.** Asking "how do I get a 3D surface without `sulc`?" has a
trivial answer (marching cubes — already done). The real follow-up question is
narrower: *"how do I get a sulcus-versus-gyrus visual/quantitative cue without
running FreeSurfer's spherical inflation?"* That has three honest answers.

## 4. Options for a folding cue without computing `sulc`

| Goal | Needs `sulc`? | Method | Status in our pipeline |
|---|---|---|---|
| 3D cortical surface model (geometry; thickness; ASSD/HD95/ribbon-Dice) | **No** | Marching cubes on WM and WM+GM masks | **Shipped** (`white`, `pial`) |
| Visualize sulci vs gyri on the folded surface | No | Per-vertex **mean curvature** (sulci concave, gyri convex) | `curv` shipped (white); `curv.smooth2` present on staged cases, optional |
| A real *depth-like* scalar (mm) without a sphere | No | **Convex-hull / normalized folding-depth** proxy from the white mesh | Not built — proposed in §6 |
| FreeSurfer-identical `sulc` (inflation displacement) | it is the target | Implement Phase 3 inflation + sphere, then displacement | Not built (Phase 3 stub) |
| Read sulcal patterns on an "opened" brain | needs inflation, not `sulc` per se | Mesh inflation (`smoothwm`/`inflated`) | Not built (Phase 3 stub) |

**Curvature is the immediate, already-available substitute.** Our `curv` is a
discrete mean-curvature magnitude with physical units (mm⁻¹):

```
H_vec_i = −(1 / (4 A_i)) · L_cot · v_i ,   H_i = ‖H_vec_i‖
```

with a cotangent-weight Laplacian `L_cot` and lumped Voronoi area `A_i`
(`curvature.mean_curvature`), self-checked on an analytic sphere where
`H = 1/R` to within the configured tolerance. High magnitude marks tightly
folded sulcal fundi and gyral crowns alike, so for *visual* folding it is the
standard lightweight cue and needs nothing beyond the mesh. Two caveats versus
`sulc`, to be stated rather than hidden:

- We store the **magnitude** (unsigned). FreeSurfer's `curv` is **signed**
  (concavity vs convexity distinguishes sulcus from gyrus); magnitude alone
  marks "folded" but not which direction. A signed mean curvature
  (`dot(H_vec, n)` with a consistent outward normal) would separate the two and
  is a small extension of the existing operator.
- Curvature is a *local second-derivative* signal; `sulc` is a *global depth*
  signal. On the scale of a whole buried gyrus, depth is the more clinically
  familiar quantity. They correlate but are not interchangeable.

This is why the compare report gates FreeSurfer's `sulc` overlay as
**empty-and-annotated on our side** but still offers curvature: curvature is
the honest geometric equivalent, not a relabeled copy of the FreeSurfer layer.

## 5. Recommendation

1. **Use the surface as-is for the 3D model.** The marching-cubes `white`/`pial`
   meshes are the reconstruction; absence of `sulc` is not a defect in the
   geometry.
2. **Use `curv`/`curv.smooth2` now** whenever a sulcus/gyrus visual cue is
   needed on the folded brain. Optionally add the **signed** mean-curvature
   variant so sulci and gyri get opposite signs (matches how readers interpret
   FreeSurfer `curv`).
3. **If a depth-like number (mm) is wanted without Phase 3**, add the
   **convex-hull folding-depth** scalar in §6 — cheap, no sphere, fully
   reproducible — but ship it under a distinct name and never call it
   FreeSurfer `sulc`.
4. **Reserve true `sulc`** (and `inflated`/`sphere`) for the Phase-3 work item;
   only there is cross-pipeline numerical equivalence to FreeSurfer even
   possible, and it should be validated on the dual cases.

## 6. Proposed lightweight scalar: convex-hull sulcal depth (`sulc.hull`)

A sphere-free "depth" can be measured directly from the folded white mesh: the
distance of each vertex from the brain's outer convex hull. Gyral crowns sit on
or near the hull (depth ≈ 0); vertices buried in sulci sit well inside it
(depth large). This is an established fold-depth proxy and is sometimes called
"convexity" or "travel/sulcal depth to hull".

**Per hemisphere (operate on the closed white mesh):**

1. Compute the convex hull of the white vertices: `hull = white.convex_hull`
   (trimesh; scipy-backed, already a dependency).
2. Build a nearest-point structure on the hull triangles/vertices. Prefer a
   `scipy.spatial.cKDTree` on hull vertices for speed (consistent with the
   cKDTree approach already used in `thickness.py`); optionally refine against
   hull triangle planes for accuracy.
3. For each white vertex, depth = unsigned nearest distance to the hull (mm).
   Because the brain is contained in its hull, a signed-distance sign check
   (`trimesh.proximity.signed_distance`) makes the interior explicit and guards
   against hull/self-intersection artifacts.
4. Normalize only for display (e.g. zero-mean/unit-SD or percentile color map);
   keep the raw mm array as the stored product, mirroring how thickness is
   stored in mm.

**Dependencies:** none new — numpy, scipy (`cKDTree`), and trimesh
(`convex_hull`, `proximity`) are all already used by the surface modules.
Expected cost is seconds per hemisphere, comparable to the cKDTree thickness
step; this fits the fast-track `runtime_budget_s = 900`.

**Naming / honesty policy (important).** Write it as **`?h.sulc.hull`**, not
`?h.sulc`, and label the Visualizer overlay "Sulcal depth (convex-hull proxy,
ours)" / 中文 "沟深（凸包近似，我方）". It is **not** numerically FreeSurfer
`sulc`: different reference (hull vs inflation displacement), different
magnitude, and a sign convention we must pin ourselves. Do not back-fill it
into the empty FreeSurfer-`sulc` slot in the compare report; it is a separate,
ours-only product (same policy as the existing ours-only `dist` overlay).

**Sign convention to lock at implementation.** State and unit-test the chosen
convention explicitly (e.g. depth ≥ 0, larger = deeper into a sulcus) rather
than inheriting FreeSurfer's signed `sulc` semantics; FreeSurfer display
conventions vary and should not be assumed.

**Validation (GT available on the dual cases only):**
- Sanity: depth ≈ 0 at the convex-hull/gyral extreme and > 0 in known fissures
  (Sylvian fissure deepest); hemisphere distribution plausible, no NaNs.
- On cases where FreeSurfer `sulc` exists, report **Spearman rank correlation**
  per vertex (and fundus-vs-gyrus discrimination), not raw-value equality —
  this quantifies how well the proxy orders folds without claiming equivalence.
- Sphere-style analytic self-check is not applicable (unlike curvature); use a
  synthetic shape with a known indentation (e.g. a dimpled sphere) where the
  analytic depth is known, as the unit test.

**Where it plugs in.** Add a config block to the single-source
`b_Configs/surface/reconstruct.json` (e.g. `sulcal_depth.method =
"convex_hull"`, nearest-point settings), implement in a new
`Common/surface_recon/sulcal_depth.py`, call it from `entry._write_hemi_outputs`,
and write via the existing `io_freesurfer.write_curv` (FreeSurfer `.curv`
scalar format) as `?h.sulc.hull`. The builder/template then adds a new,
separately-gated overlay; the EN/CN UI strings and any ROI-independent labels
follow the established `data-i18n` pattern, and sample ids remain untranslated.

## 7. What this report does not claim

- It does **not** claim convex-hull depth equals FreeSurfer `sulc`; they differ
  in reference and scale, and only inflation-based depth can match.
- It does **not** change the current empty-and-annotated `sulc` slot in the
  compare report, which remains the correct honest state until either a
  labeled proxy (`sulc.hull`) or true Phase-3 `sulc` ships.
- FreeSurfer stage/product descriptions are from one verified FreeSurfer 8.0.0
  dual-case run and the companion gap report; cross-version behavior is not
  independently re-measured here.

---

### Evidence and references

- Our geometry: `E2E_DK_Parcellation/Common/surface_recon/marching_cubes.py`
  (`build_hemisphere_surfaces`: white = WM mask, pial = WM|GM mask, Lewiner MC,
  Humphrey smoothing); `tissue_masks.py`; `entry.py` (`_write_hemi_outputs`).
- Our curvature: `Common/surface_recon/curvature.py`
  (`mean_curvature`, cotangent Laplace–Beltrami, `H = 1/R` sphere self-check).
- Parameters/Phase-3 boundary: `b_Configs/surface/reconstruct.json`
  (`marching_cubes`, `smoothing`, `curvature`, `phase_stubs.phase3_sphere_inflation`).
- FreeSurfer products and stage order, and the honest empty-overlay policy:
  `Visualizer/x_Report/20260914_recon-compare/RECON_PRODUCT_GAP_REPORT.md`
  (§4 gap matrix, `sulc`/`inflated`/`sphere` rows; verified 45 recon-all
  stages, 6 Try2 surf products per hemisphere).
- Visualization gating: `Visualizer/materials/templates/compare.template.html`
  (the `sulc` overlay renders FreeSurfer data and shows an annotated empty
  state on ours; curvature overlays render on ours).

*Analysis artefact — not a clinical report. Generated 2026-09-14.*
