# Cortical-surface visibility in the compare report — where the surface is, what **White**/**Pial** mean, and why toggling them looked like it did nothing

**Date.** 2026-09-14
**Report under review.**
`0_Run/20260914_recon-compare_cand2/compare_dev.html` (recon-compare, candidate 2).
**Trigger.** User feedback on that live page:

> "I still don't see where the cortical surface visualization is. And what do the
> 'white' and 'pial' selection boxes mean? I didn't see a difference between on
> and off."

**Method.** This is a UI/UX defect investigation, not a data-availability one.
Every statement below was verified by driving the **live** NiiVue 0.57.0 scene
in a headless browser and reading the actual NiiVue object state
(`nvs.A.meshes`, `sliceType`, per-mesh `visible`/`opacity`/layers), plus
screenshots in several layer states. Template code references are to
`materials/templates/compare.template.html`; overlay host metadata to
`scripts/build_compare_recon.py` (`SCALAR_META`). It is an analysis artefact,
**not** a clinical report.

---

## 1. Headline answer

1. **The cortical surface is being rendered and it is correctly placed — it is
   not missing.** On open, Mode 1 is already in the **3D** view with two white
   meshes loaded, `visible = true`, mesh opacity `0.85`, and the cortical-
   thickness layer active (`opacity 0.92`).
2. **It is visually buried inside a simultaneous 3D volume render of the whole
   T1 head.** The T1 and the parcellation-label volumes are on by default
   (opacities 0.75 and 0.70) and NiiVue draws them *and* the meshes together in
   3D. The brain surface sits inside a large semi-transparent skull/head cloud,
   so at a glance the surface reads as "part of the MRI", not as a distinct
   cortical model.
3. **The White/Pial checkboxes do work** (mesh count goes 2 ⇄ 4 and
   `visible` flips), but with the head volume rendered on top and the two
   surfaces only ~cortical-thickness apart, the change is easy to miss. Two
   secondary design issues make it harder still (see §5).

So the defect is **presentation/layering and labeling**, not a failure to
reconstruct or to load the surface.

## 2. What was measured in the live scene

Opened the report, Mode ① "Our pipeline", waited for the scene to build, then
read NiiVue state directly:

| Probe | Value read from the live page |
|---|---|
| View type after load | **3D** — every `rebuild()` forces `nv.setSliceType(4)` (`rebuild`, Mode 1 branch) |
| Volumes mounted | `T1.nii.gz`, `Ours.nii.gz` (2) |
| Meshes mounted (default) | `ours_lh_white.mz3`, `ours_rh_white.mz3` (2) |
| Mesh `visible` / opacity | `true` / **0.85** for both |
| Active overlay layer | `thickness`, layer opacity **0.92**, on each white mesh |
| White-mesh world extent (lh) | x ∈ [−71.9, −2.0] mm; volume world x ∈ [−86.4, +73.6] mm → mesh sits correctly inside the brain |
| T1 / Labels volume opacities | **0.75 / 0.70** (defaults of `#opT1`=75, `#opLab`=70) |
| Console errors during build | none |

With the volume opacities then set to **0 at runtime** (no reload), the same
two meshes were screenshotted on their own: a complete cerebral hemisphere with
clearly resolved gyri/sulci and the warm thickness colormap — i.e. the geometry
and overlay are good; the head volume was the obstruction.

### White ⇄ Pial toggle, verified

- Default: only **White** checked → 2 visible meshes (lh/rh inner surface).
- Turning **Pial** on → `nvs.A.meshes` becomes **4** (`ours_lh_white`,
  `ours_rh_white`, `ours_lh_pial`, `ours_rh_pial`), all `visible = true`.
  Screenshot shows two nested shells with the cortical-thickness gap between
  them and a visibly larger/smoother outer envelope.
- Turning a checkbox off hides exactly that surface's meshes via
  `nv.setMeshProperty(mesh.id,"visible",false)` in `syncMeshes()`
  (`enabledKinds()` reads `#suWhite`/`#suPial`).

The mechanism is correct; the visual delta is what is weak.

## 3. What "White" and "Pial" actually are

These select which **cortical boundary geometry** is shown. Both are triangle
meshes extracted by our pipeline from tissue masks (marching cubes):

- **White** — the **white-matter surface**, i.e. the inner WM↔GM boundary
  (isosurface of the white-matter mask). This is the surface FreeSurfer calls
  `?h.white`.
- **Pial** — the **pial surface**, the outer GM↔CSF boundary (isosurface of the
  WM ∪ cortical-GM mask); FreeSurfer `?h.pial`. It wraps the white surface and
  lies roughly one cortical thickness outward.

The **space between the two shells is the cortical gray-matter ribbon**; its
local width is cortical thickness. They are close (a few mm), which is why,
seen through a translucent head, switching the outer one on/off is subtle.
Checkbox state → enabled mesh kinds is `enabledKinds()`; geometry is added in
`syncMeshes()` → `ensureMeshVisible()`.

## 4. Why the surface was hard to see (root causes, in order)

1. **3D volume + surface composited together, with the head still opaque-ish.**
   T1 at 0.75 and Labels at 0.70 are volume-rendered in the same 3D scene as
   the meshes. The whole head (skull, scalp, sinuses) encloses the brain; the
   surface is correct but visually dominated by the surrounding cloud.
   *Evidence: with the two volumes hidden, the surface is immediately obvious.*
2. **No obvious "surface-only" affordance.** T1 and Labels each have a checkbox
   and a small opacity slider, but nothing tells the user "turn the MRI off to
   read the surface". Discoverability is poor.
3. **White/Pial are jargon labels with no tooltip.** The toolbar shows bare
   "White"/"Pial" (i18n keys `bar.white`/`bar.pial`) with no definition of inner
   vs outer boundary, so a user cannot predict what the toggle should change.
4. **The default overlay (`thickness`) lives on White only.** Overlay host is
   set in `SCALAR_META`: `thickness`, `curv`, `curvsmooth`, `sulc` are
   `host="white"`; `pialthick`, `curvpial` are `host="pial"`; `dist` is
   `host="both"`. With **thickness** selected and **both** White and Pial on,
   the color is painted only on the inner white mesh; the newly-enabled pial
   shell is a faint translucent tint, so "turn Pial on" adds little *colored*
   signal — reinforcing the impression that nothing happened. (Selecting
   **Pial-vertex thickness** auto-enables Pial and paints the outer shell.)
5. **Whole-mesh `surf α` default 0.85** is sensible but, combined with the head
   volume, further softens the silhouette.

This is distinct from the honest **empty-state** design (an overlay a pipeline
did not produce, e.g. our `sulc`, correctly shows an annotated empty card). Here
the product exists and renders; it is merely obscured/mislabeled.

## 5. Recommended fixes (presentation only; payload/KPIs untouched)

Ordered by value-to-effort. None changes embedded meshes, metrics, or the
empty-overlay honesty policy.

1. **Add a one-click "Surface only" control (highest value).** A toolbar toggle/
   button that turns the T1 and Labels volume layers off (and restores them), so
   the meshes fill the 3D view. Equivalent today: uncheck **T1** and **Labels**
   manually. This alone resolves "where is the surface".
2. **Auto-suppress the head volume while reading surfaces in 3D (optional
   default).** When the view is 3D and at least one surface is enabled, default
   T1 opacity low/off for surface modes (keep it for Ax/Cor/Sag and for the
   volume-only disagreement Mode 4). Confirm with one real-user check that
   clinicians still want the anatomy reference; if uncertain, ship fix (1) and a
   remembered user preference instead of changing the default.
3. **Rename/tooltip the geometry checkboxes** so their meaning is self-evident:
   e.g. **White — inner WM/GM boundary** and **Pial — outer cortical surface**,
   with `data-i18n-title` tooltips (EN + 中文, following the existing i18n
   pattern). Keep the short label, put the definition in the tooltip.
4. **Make the White/Pial delta legible when both are on.** Options (pick one,
   validate visually): give the geometry-only base tints distinct hues for the
   two boundaries; or when an overlay is active, also paint a matching scalar on
   the host surface only and render the *other* boundary as a thin wireframe/
   lower-alpha outline so the ribbon gap reads clearly; or nudge `surf α` for
   the inactive-host surface down. Do **not** invent a pial scalar to color the
   pial when only a white-host scalar exists (that would violate the no-stand-in
   policy).
5. **A short "how to read surfaces" line** in the sidebar/help: switch to 3D →
   uncheck T1/Labels (or click Surface-only) → White = inner, Pial = outer;
   choose the overlay's host surface accordingly. EN/CN.
6. **Performance note.** Toggling the T1/Labels 3D volume layers triggers a
   full GPU volume recompute and, in this very large (128 MB, inlined) page, can
   stall the tab for a moment; the surface-only switch should be a single
   batched change, and is worth a loading indicator like the existing ones.

## 6. What this report does not claim

- It does **not** say the surface reconstruction failed or was missing; the
  meshes load, are correctly registered in scanner-RAS (lh occupies the left
  half of the volume), and render without console errors.
- It does **not** change, and should not be read as weakening, the honest
  not-available overlay policy (our `sulc`/`curv.pial`, FS `pial.thickness`/
  `curv.smooth2` stay as annotated empty states).
- Findings are from the current candidate-2 page in 3D Mode 1; the same
  layering logic applies to Modes 2/3 (Mode 3 has separate Ours/FreeSurfer
  panes, each compositing its own T1 + surfaces) but was not separately
  screenshotted for this note.

---

### Evidence and references

- Live scene probes (NiiVue state): 2 white meshes `visible=true`, opacity
  0.85, thickness layer 0.92; world extents inside the T1 volume; T1/Labels
  volume opacity 0.75/0.70; zero build errors (headless-browser session,
  2026-09-14).
- Screenshots: (a) default — surface present but enclosed in the translucent
  head; (b) volumes hidden — full hemisphere with clear gyri/sulci and thickness
  colormap; (c) White+Pial — two nested shells with a visible ribbon gap;
  mesh count 2 → 4 on enabling Pial.
- Code: `materials/templates/compare.template.html` —
  `enabledKinds()` / `syncMeshes()` / `ensureMeshVisible()` (geometry visibility),
  `applyVolumesA()`/`applyVolumesSide()` (T1+label opacities), `rebuild()`
  (forces `setSliceType(4)` 3D), `defaultSurfaceState()` (white on, pial off,
  thickness), checkboxes `#suWhite`/`#suPial`, sliders `#opT1`/`#opLab`/`#opMesh`.
- Overlay→surface host map: `scripts/build_compare_recon.py` `SCALAR_META`
  (`host` ∈ white / pial / both).
- Geometry provenance and the White-vs-Pial definitions:
  `E2E_DK_Parcellation/Common/surface_recon/marching_cubes.py`
  (`build_hemisphere_surfaces`: white = WM mask, pial = WM|GM mask) and
  `b_Configs/surface/reconstruct.json`.
- Companion context: `x_Report/20260914_recon-compare/RECON_PRODUCT_GAP_REPORT.md`
  (product inventory and honest empty-overlay policy).

*Analysis artefact — not a clinical report. Generated 2026-09-14.*
