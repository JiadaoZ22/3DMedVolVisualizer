#!/usr/bin/env python3
"""
Independent metric check for the extended compare report.

Does NOT import builder functions: loads raw FS .surf/.curv files itself,
re-derives both coordinate transforms itself, and recomputes ASSD/HD95 and
thickness mean/std with its own KDTree code, then compares against the JSON
embedded in the built HTML.
"""
import json, re, sys
from pathlib import Path
import numpy as np
import nibabel as nib
from nibabel.freesurfer.io import read_geometry, read_morph_data
from scipy.spatial import cKDTree

HTML = Path(sys.argv[1] if len(sys.argv) > 1 else
            str(Path(__file__).resolve().parents[1] / "0_Run" /
                "20260914_recon-compare_cand2" / "compare_dev.html"))
DEV = Path("/tmp/viz_compare/compare_dev/cases")
AV = {c["full"]: c for c in
      json.load(open("/tmp/viz_compare/availability.json"))["cases"]}

html = HTML.read_text(errors="replace")
m = re.search(r'<script id="manifest" type="application/json">(.*?)</script>',
              html, re.S)
man = json.loads(m.group(1))


def ours_ras(case_dir, hemi, kind):
    # our marching-cubes verts live in voxel-index * zoom coordinates
    t1 = nib.load(str(case_dir / "T1.nii.gz"))
    aff = t1.affine
    zoom = np.array(t1.header.get_zooms()[:3], float)
    v, f = read_geometry(str(case_dir / "surf_ours" / f"{hemi}.{kind}"))
    ijk = np.asarray(v, float) / zoom
    R = np.column_stack([ijk, np.ones(len(ijk))]) @ aff.T
    return R[:, :3]


def fs_ras(info, hemi, kind):
    # FS binary surfaces are in surface-RAS (vox2ras-tkr); map to scanner RAS
    # via the subject's native aparc+aseg.mgz header
    mgz = nib.load(str(Path(info["fs_surf"]).parent / "mri" / "aparc+aseg.mgz"))
    x = mgz.affine @ np.linalg.inv(mgz.header.get_vox2ras_tkr())
    v, _ = read_geometry(str(Path(info["fs_surf"]) / f"{hemi}.{kind}"))
    R = np.column_stack([np.asarray(v, float), np.ones(len(v))]) @ x.T
    return R[:, :3]


def sym_dists(A, B):
    da = cKDTree(B).query(A, k=1)[0]
    db = cKDTree(A).query(B, k=1)[0]
    p = np.concatenate([da, db])
    return p.mean(), np.percentile(p, 95)


def main():
    checks, worst = [], 0.0
    # all 4 dual cases, both hemis, both surfaces + thickness both pipelines
    dual = [s for s in man["subjects"] if s["surf_kpis"]]
    assert len(dual) == 4, f"expected 4 dual cases, got {len(dual)}"
    for s in dual:
        cdir = DEV / s["full"]; info = AV[s["full"]]
        for hemi in ("lh", "rh"):
            emb = s["surf_kpis"][hemi]
            for kind in ("white", "pial"):
                A = ours_ras(cdir, hemi, kind)
                B = fs_ras(info, hemi, kind)
                assd, hd95 = sym_dists(A, B)
                for name, got, exp_ in (("ASSD", assd, emb[f"{kind}_assd"]),
                                        ("HD95", hd95, emb[f"{kind}_hd95"])):
                    d = abs(got - exp_); worst = max(worst, d)
                    checks.append((s["full"][:34], hemi, kind, name,
                                   round(got, 3), exp_, round(d, 3)))
            # thickness: ours (white verts, original Try2 dir), FS (white)
            t_o = read_morph_data(str(Path(info["ours_surf"]) /
                                      f"{hemi}.thickness")).astype(float)
            t_f = read_morph_data(str(Path(info["fs_surf"]) /
                                      f"{hemi}.thickness")).astype(float)
            for name, arr, embms in (("thick_ours", t_o, emb["thick_ours"]),
                                     ("thick_fs", t_f, emb["thick_fs"])):
                for stat, got, exp_ in (("mean", arr.mean(), embms[0]),
                                        ("std", arr.std(), embms[1])):
                    d = abs(got - exp_); worst = max(worst, d)
                    checks.append((s["full"][:34], hemi, "-",
                                   f"{name}.{stat}", round(got, 3), exp_, round(d, 3)))
            # pial.thickness ours
            t_p = read_morph_data(str(Path(info["ours_surf"]) /
                                      f"{hemi}.pial.thickness")).astype(float)
            for stat, got, exp_ in (("mean", t_p.mean(), emb["pthick_ours"][0]),
                                    ("std", t_p.std(), emb["pthick_ours"][1])):
                d = abs(got - exp_); worst = max(worst, d)
                checks.append((s["full"][:34], hemi, "pial",
                               f"pthick.{stat}", round(got, 3), exp_, round(d, 3)))
    print(f"{'case':34s} {'h':2s} {'kind':5s} {'metric':18s} {'indep':>8s} {'embed':>8s} {'|Δ|':>6s}")
    fails = 0
    for c in checks:
        flag = ""
        if c[6] > 0.05:
            flag = "  <-- FAIL"; fails += 1
        print(f"{c[0]:34s} {c[1]:2s} {c[2]:5s} {c[3]:18s} {c[4]:8.3f} {c[5]:8.3f} {c[6]:6.3f}{flag}")
    print(f"\n{len(checks)} comparisons, worst |Δ| = {worst:.4f} mm, failures(>0.05) = {fails}")

    # centroid deltas (regression guard, v1 reported ≤3 mm)
    print("\nwhite-surface centroid deltas (lh):")
    for s in dual:
        cd = s["align"]["centroid_delta_mm"]
        mx = s["align"]["max_delta_mm"]
        print(f"  {s['full'][:52]:52s} {cd}  max={mx}")
        assert mx <= 3.05, f"centroid regression {s['full']}"

    # distance-overlay sanity: mean of embedded nearest-distance layer should
    # be close to the one-directional A->B mean (ASSD is symmetric pooled)
    s0 = dual[0]
    cdir = DEV / s0["full"]; info = AV[s0["full"]]
    import gzip, base64, io
    def read_scalar_layer(b64):
        raw = gzip.decompress(base64.b64decode(b64))
        nv = np.frombuffer(raw, dtype="<u4", offset=8, count=1)[0]
        return np.frombuffer(raw, dtype="<f4", offset=16, count=nv)
    mrec = [m for m in s0["meshes"] if m["key"] == "ours_lh_white"][0]
    lay = [l for l in mrec["layers"] if l["id"] == "dist"][0]
    dv = read_scalar_layer(lay["b64"])
    A = ours_ras(cdir, "lh", "white"); B = fs_ras(info, "lh", "white")
    one = cKDTree(B).query(A, k=1)[0]
    # decimated layer is nearest-vertex-sampled subset; compare means loosely
    print(f"\ndist overlay (decimated {len(dv)} verts): mean={dv.mean():.3f} mm "
          f"vs dense one-directional mean={one.mean():.3f} mm; "
          f"embedded ASSD={s0['surf_kpis']['lh']['white_assd']:.3f}")
    assert abs(dv.mean() - one.mean()) < 0.05
    assert len(dv) == mrec["nvert"]
    print("INDEPENDENT CHECK", "PASS" if fails == 0 else "FAIL")


if __name__ == "__main__":
    main()
