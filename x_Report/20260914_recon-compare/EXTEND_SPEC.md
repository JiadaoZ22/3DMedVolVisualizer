# Extension Spec — E2E DK Compare Visualizer: FULL reconstruction-output comparison

You extend an EXISTING, working candidate report. Do not redesign from scratch; extend it.

## Existing artifact (your starting copy is in your scratch dir)

- Builder: `build_compare_dev.py` (335 lines) + template `compare.template.html` (605 lines).
- Current output: a self-contained NiiVue 0.57 HTML report with a 6-case subject list
  (4 both-data cases + 2 FS-only), 4 modes (1 ours labels, 2 FS labels, 3 linked side-by-side,
  4 voxel label-disagreement with mismatch% matching numpy ground truth), and surface toggles
  (White / Pial / thickness) that are OFF BY DEFAULT and hidden in a small control row.
- Working surface→RAS transforms you MUST preserve:
  - OUR Try2 surfaces are marching-cubes verts in *voxel-index × voxel zoom*:
    `v_ras = T1_affine @ (v / zooms)` (see builder ~line 219).
  - FreeSurfer binary surfaces are tkreg/surface-RAS: `X = vox2ras @ inv(get_vox2ras_tkr())`
    from the subject's native `mri/aparc+aseg.mgz` (builder ~line 205).
  - Result currently: ours-vs-FS white-surface centroid deltas 1.95–2.91 mm.
- Label volumes, diff-volume KPI logic, Dice table, FS-only gating, load-once-per-subject
  caching, and bidirectional camera linking in Mode 3 all work and MUST NOT regress.
- Static server already running: `http://127.0.0.1:8077/` rooted at
  `/media/zoujd4/DATA1/Users/zoujd4/Zoujd_IMI/f1_Code/Brain/FreeSurfer/MSurfer/2_Code/Visualizer`.
- Build command pattern (venv with fast-simplification is already inside your scratch dir):
  ```
  cd <your scratch> && \
  SITE=/media/zoujd4/DATA1/Users/zoujd4/Zoujd_IMI/f1_Code/Brain/FreeSurfer/MSurfer/2_Code/1_DevEnv/x86-CUDA/.venv.zoujd4-Legion/lib/python3.11/site-packages && \
  OUT=/media/zoujd4/DATA1/Users/zoujd4/Zoujd_IMI/f1_Code/Brain/FreeSurfer/MSurfer/2_Code/Visualizer/output_compare_recon_cand<I> && \
  PYTHONPATH=$SITE venv/bin/python build_compare_dev.py --dev /tmp/viz_compare/compare_dev --out $OUT/compare_dev.html
  ```

## The user's complaint

"Where is the brain reconstruction's output (pial, surface, etc.)? This only compares
parcellation — where are the other parts of Try2_FDL_Reconstruct's output compared with
FreeSurfer's corresponding output?"

## Inputs (all read-only — NEVER modify /tmp/viz_compare or the FS output dirs)

Staged dev set `/tmp/viz_compare/compare_dev/cases/<case>/`:
- `T1.nii.gz`, `ours_label.nii.gz` (4 cases), `fs_label.nii.gz` (6 cases)
- `surf_ours/` (4 cases): `{lh,rh}.{white,pial,thickness,pial.thickness}` — staged
- Try2 FULL outputs live in the original dirs (path in `/tmp/viz_compare/availability.json`
  field `ours_surf`, e.g. `/tmp/hermes-kilo/holdout-40/improved/<case>/surf`) and ALSO contain
  `{lh,rh}.curv` and `{lh,rh}.curv.smooth2` (FreeSurfer binary .curv format) — NOT staged.
  Read them read-only from the original path, the same fallback pattern already used for FS.
- `surf_fs/` staged for the 4 dual cases; for the 2 FS-only cases read read-only from
  availability.json `fs_surf` (existing fallback). FS dirs contain `{lh,rh}.white/.pial/
  .thickness/.curv/.curv.pial/.sulc` etc.

Full Try2_FDL_Reconstruct output contract per hemisphere (README):
`white` (WM/GM boundary, FS .surf), `pial` (GM/CSF, FS .surf), `thickness` (FS .curv,
per-vertex thickness ON WHITE verts), `pial.thickness` (per-vertex distance ON PIAL verts),
`curv` (mean curvature on white), `curv.smooth2` (smoothed curvature).
FreeSurfer counterparts: `white`, `pial`, `thickness`, `curv`, `curv.pial`, `sulc`.

## Required deliverable

A new self-contained HTML report at
`output_compare_recon_cand<I>/compare_dev.html` (served URL
`http://127.0.0.1:8077/output_compare_recon_cand<I>/compare_dev.html`) that, in addition
to the existing parcellation comparison, makes the **surface reconstruction** a first-class,
immediately visible comparison:

1. **Surfaces visible immediately.** Opening a both-data case must show reconstructed cortical
   surfaces (white and/or pial) without hunting for off-by-default checkboxes — e.g. surfaces
   on by default in 3D modes, or a dedicated clearly-labeled "Reconstruction" view/mode.
   Label overlay and surface visualization must coexist legibly.

2. **All Try2 reconstruction products viewable as per-vertex scalar overlays**, switchable:
   geometry white + pial; scalars thickness (white verts), pial.thickness (pial verts),
   curv (mean curvature), curv.smooth2. Each attached to the vertex set it was computed on
   (thickness→white, pial.thickness→pial, curv*→white). Show a scalar colorbar/legend with
   units (mm for thickness/distance, mm^-1 for mean curvature) and value range.

3. **FreeSurfer corresponding products** with the same overlay switches: white/pial geometry,
   thickness, curv, and at least one of curv.pial / sulc. Where a product exists on only one
   side (e.g. ours has no sulc), disable that switch honestly with a tooltip — never fake data.

4. **Quantitative surface-reconstruction comparison KPIs**, computed in the BUILDER (numpy/scipy
   KDTree, in scanner-RAS after the two transforms above; vertex correspondence must NOT be
   assumed — meshes have different vertex counts):
   - per hemisphere, per surface (white, pial): symmetric mean surface distance (ASSD, mm) and
     95th-percentile Hausdorff distance (HD95, mm) between ours and FS;
   - per hemisphere: mean ± std cortical thickness, ours vs FS (each on its own white verts;
     also report pial-vertex thickness ours `pial.thickness` if shown);
   - display in a table/panel in the HTML (per case, per hemi), with mm units and 2-decimal
     formatting. The numbers shown in the HTML MUST be the builder-computed numbers embedded
     in the payload; an independent verifier will recompute them from the raw .surf files.

5. **Per-vertex distance overlay**: on OUR white and pial surfaces, a scalar layer = distance
   to the nearest point of the corresponding FS surface (mm), with a diverging/heat colormap
   and colorbar, switchable like the other scalars. (This makes "where reconstruction differs"
   visible, analogous to Mode 4 for labels.)

6. **No regressions** (must keep working exactly): 6-case list + FS-only badge/gating;
   Modes 1–4 incl. Mode-4 mismatch% identical to numpy for all 4 cases
   (18.491 / 15.593 / 49.520 / 16.295); Dice table; linked Mode-3 cameras; load-once semantics
   (mode/overlay switches must not re-decode embedded payloads); CSS1Compat; no console errors.

7. **Self-contained**: vendored niivue (already vendored in template), everything base64/gzip
   embedded; no network fetches. Keep file size reasonable: decimate geometry as the existing
   builder does; scalar arrays are small. Report final MB.

## Verification you must actually run (and quote results for)

- Build exits 0; `curl -s -o /dev/null -w "%{http_code}"` on the served URL returns 200.
- Independent numpy recomputation (write a small check script, do not reuse builder functions):
  load raw surfaces with nibabel/freesurfer io, apply transforms, recompute one case's
  white-ASSD/HD95 and thickness mean±std for both pipelines; assert equal to the HTML-embedded
  JSON within 0.05 mm / rounding tolerance.
- Headless browser self-test (Browser Use; name your OWN session `recon-cand<I>`):
  page loads CSS1Compat with zero window error/unhandledrejection; surfaces are present in
  `nv.meshes` ON INITIAL LOAD of a both-data case (count + names); switching every scalar
  overlay changes mesh layer count/opacity without errors and without payload re-decode
  (check your decode cache is stable); FS-only case disables ours-side controls; Mode 4
  mismatch KPIs still read exactly 18.491/15.593/49.520/16.295.
  KNOWN CAVEAT: headless runs on SwiftShader; MPR/2D raycast and heavy dual-canvas 3D may hang
  the renderer — verify state via lightweight JS, avoid forcing sliceType 0-3, use modest
  decimation. Real GPU is the verifier's authority for visual rendering.
- Re-run build must be byte-stable in embedded metrics (deterministic).

## Boundaries

- Work ONLY inside your scratch dir `/tmp/hermes-kilo/voting-recon/cand-<I>/` and your own
  output dir `output_compare_recon_cand<I>/`. Never touch other candidates, the shared dataset,
  FS outputs, `b_Configs`, or pipeline source. Read-only fallback reads of original dirs are OK.
- Python first; add venv packages only if strictly needed (fast-simplification already there;
  numpy/scipy/nibabel come from the Legion env via PYTHONPATH — reuse the build command above).
- Report honest limitations (e.g. FS-only cases have no ours-side KPIs; curv units convention).
