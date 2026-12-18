#!/usr/bin/env python3
"""
build_compare_dev.py — candidate #2 (isolated work2 copy), FULL recon compare.

Manifest schema consumed by work2/compare.template.html:
  subject.meshes[] = {key, source, hemi, kind, nvert, nface, mz3, layers[]}
  layer = {id, label, unit, cmap, cmin, cmax, dmin, dmax, b64}
  subject.surf_kpis = {lh,rh: {white_assd, white_hd95, pial_assd, pial_hd95,
                               thick_ours:[m,s], thick_fs:[m,s], pthick_ours:[m,s]|None}}
  subject.products = {ours|fs: {scalar_id: bool}}
"""
from __future__ import annotations
import argparse, base64, gzip, hashlib, io, json, os, re, time
from pathlib import Path

import numpy as np
import nibabel as nib
from nibabel.freesurfer.io import read_geometry, read_morph_data

import fast_simplification as fsimp
from scipy.spatial import cKDTree

import hbt_viz

REPO = Path(os.environ.get(
    "E2E_DK_REPO",
    str(Path(__file__).resolve().parents[2] / "E2E_DK_Parcellation")))
FS_LUT = Path("/usr/local/freesurfer/8.0.0/FreeSurferColorLUT.txt")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEMPLATE = ROOT / "materials" / "templates" / "compare.template.html"
NIIVUE_JS = ROOT / "materials" / "assets" / "niivue-0.57.0" / "index.js"
ROI_ZH_JSON = ROOT / "materials" / "roi_names.zh.json"
NIIVUE_VERSION = "0.57.0"
DIFF_ID = 102
MISMATCH_RGB = (255, 59, 48)
HEMI = ("lh", "rh")
KINDS = ("white", "pial")

TGT = dict(ours_white=90_000, ours_pial=80_000, fs_white=90_000, fs_pial=90_000)

# id -> metadata shared by builder + template.
# Availability is NOT assumed from this table: a layer is embedded only when
# the product file actually exists on disk (subject.products). The table only
# carries display metadata + the honest note shown when a pipeline does not
# produce that scalar (the UI then renders an empty viewport + note — it never
# substitutes a derived/computed lookalike for a missing shipped product).
SCALAR_META = {
    "thickness": dict(label="Cortical thickness", unit="mm", cmap="warm", host="white",
        desc="Per-vertex cortical thickness on the WHITE surface (pial↔white).",
        miss_ours="Our Try2 reconstruction did not produce thickness for this case.",
        miss_fs="FreeSurfer did not produce thickness for this case."),
    "pialthick": dict(label="Pial-vertex thickness", unit="mm", cmap="warm", host="pial",
        desc="Thickness sampled onto the PIAL vertices (Try2 pial.thickness).",
        miss_ours="Our Try2 reconstruction did not produce pial.thickness for this case.",
        miss_fs="FreeSurfer writes thickness on the white surface only — it has no pial-vertex thickness product."),
    "curv": dict(label="Mean curvature", unit="mm⁻¹", cmap="ge_color", host="white",
        desc="Per-vertex mean curvature of the WHITE surface.",
        miss_ours="Our Try2 reconstruction did not produce curv for this case.",
        miss_fs="FreeSurfer did not produce curv for this case."),
    "curvsmooth": dict(label="Smoothed mean curvature", unit="mm⁻¹", cmap="ge_color", host="white",
        desc="Neighborhood-smoothed mean curvature on WHITE (Try2 curv.smooth2).",
        miss_ours="Our Try2 reconstruction did not produce curv.smooth2 for this case.",
        miss_fs="curv.smooth2 is a Try2 product; FreeSurfer ships unsmoothed curv (plus avg_curv/smoothwm variants), not curv.smooth2."),
    "curvpial": dict(label="Pial mean curvature", unit="mm⁻¹", cmap="ge_color", host="pial",
        desc="Mean curvature sampled on the PIAL surface (FreeSurfer curv.pial).",
        miss_ours="Our Try2 pipeline computes curvature on the white surface only — it has no curv.pial product.",
        miss_fs="FreeSurfer did not produce curv.pial for this case."),
    "sulc": dict(label="Sulcal depth", unit="mm", cmap="mako", host="white",
        desc="Sulcal depth on the WHITE surface (FreeSurfer sulc).",
        miss_ours="Our Try2 pipeline does not compute sulcal depth (sulc) — only FreeSurfer writes this product.",
        miss_fs="FreeSurfer did not produce sulc for this case."),
    "dist": dict(label="Distance to other surface", unit="mm", cmap="heatdist", host="both",
        desc="Per-vertex nearest distance to the OTHER pipeline's matching surface — a comparison metric, not a reconstruction product.",
        miss_ours="Distance needs both reconstructions; our Try2 surface is unavailable for this case.",
        miss_fs="The distance overlay is computed on OUR surfaces only (each our-vertex distance to the matching FreeSurfer surface); there is no reverse FS-side layer."),
}
CURV_FAMILY = {"curv", "curvsmooth", "curvpial", "sulc"}
MAP_FNAME = {"pialthick": "pial.thickness", "curvsmooth": "curv.smooth2", "curvpial": "curv.pial"}


def load_label_metadata():
    lm = json.load(open(REPO / "b_Configs" / "label_map.json"))
    rois = lm["segmenter_target"]["rois"]
    id2name, rep_fs = {0: "background"}, {}
    for r in rois:
        tid = int(r["target_id"]); id2name[tid] = r["name"]
        f = r.get("fs_id"); rep_fs[tid] = f[0] if isinstance(f, list) else f
    fs_color = {}
    for line in open(FS_LUT):
        p = line.strip().split()
        if len(p) >= 5 and p[0].lstrip("-").isdigit():
            try: fs_color[int(p[0])] = [int(p[2]), int(p[3]), int(p[4])]
            except ValueError: pass
    id2rgb = {tid: fs_color.get(int(fid), [180, 180, 180]) for tid, fid in rep_fs.items()}
    id2name[DIFF_ID] = "Voxel mismatch (ours vs FreeSurfer)"
    id2rgb[DIFF_ID] = list(MISMATCH_RGB)
    id2name[101] = "Spurious codes >100 (e.g. raw FS 1027/1028)"
    id2rgb[101] = [255, 0, 255]
    return id2name, id2rgb


def b64_gz(raw: bytes, level=6) -> str:
    return base64.b64encode(gzip.compress(raw, level)).decode("ascii")


_b64_cache = {}
def b64_raw(raw: bytes) -> str:
    h = hashlib.md5(raw).hexdigest()
    if h not in _b64_cache:
        _b64_cache[h] = base64.b64encode(raw).decode("ascii")
    return _b64_cache[h]


def b64_label(img: nib.Nifti1Image) -> str:
    arr = np.asanyarray(img.dataobj)
    if arr.dtype != np.uint8:
        img = nib.Nifti1Image(arr.astype(np.uint8), img.affine, img.header)
        img.set_data_dtype(np.uint8)
    img.header["intent_code"] = 1002
    return b64_gz(img.to_bytes())


def write_mz3(faces, verts) -> bytes:
    b = io.BytesIO(); w = b.write
    w(np.array([23117], "<u2").tobytes())
    w(np.array([1 | 2], "<u2").tobytes())
    w(np.array([len(faces)], "<u4").tobytes())
    w(np.array([len(verts)], "<u4").tobytes())
    w(np.array([0], "<u4").tobytes())
    w(np.ascontiguousarray(faces, "<u4").tobytes())
    w(np.ascontiguousarray(verts, "<f4").tobytes())
    return gzip.compress(b.getvalue(), 6)


def write_scalar_mz3(vals) -> bytes:
    b = io.BytesIO(); w = b.write
    w(np.array([23117], "<u2").tobytes())
    w(np.array([8], "<u2").tobytes())
    w(np.array([0], "<u4").tobytes())
    w(np.array([len(vals)], "<u4").tobytes())
    w(np.array([0], "<u4").tobytes())
    w(np.ascontiguousarray(vals, "<f4").tobytes())
    return gzip.compress(b.getvalue(), 6)


def outward_winding(verts, faces):
    c = verts.mean(0)
    tri = verts[faces]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    centers = tri.mean(1)
    if float((n * (centers - c)).sum()) < 0:
        faces = faces[:, [0, 2, 1]]
    return np.ascontiguousarray(faces)


def decimate(verts, faces, target_faces):
    if len(faces) <= target_faces:
        return np.asarray(verts, np.float32), np.asarray(faces, np.uint32)
    v2, f2 = fsimp.simplify(
        np.ascontiguousarray(verts, np.float32),
        np.ascontiguousarray(faces, np.uint32),
        target_count=int(target_faces))
    return np.asarray(v2, np.float32), np.asarray(f2, np.uint32)


def scalar_limits(vals, sid):
    """(display cmin, cmax, data dmin, dmax). Curvature family: robust 1–99
    percentile, symmetric for signed fields. Distance: upper-tail-robust cap
    (isolated 10+ mm spikes would otherwise flatten the heat scale).
    Thickness: true range."""
    v = np.asarray(vals, np.float64)
    v = v[np.isfinite(v)]
    dmin, dmax = float(v.min()), float(v.max())
    if sid in CURV_FAMILY:
        lo, hi = np.percentile(v, [1.0, 99.0])
        if dmin < 0.0:
            m = max(abs(float(lo)), abs(float(hi)), 1e-6)
            return round(-m, 4), round(m, 4), round(dmin, 4), round(dmax, 4)
        return 0.0, round(float(hi), 4), round(dmin, 4), round(dmax, 4)
    if sid == "dist":
        return round(dmin, 4), round(float(np.percentile(v, 99.5)), 4), \
               round(dmin, 4), round(dmax, 4)
    return round(dmin, 4), round(dmax, 4), round(dmin, 4), round(dmax, 4)


def dice_rows(ours, fs, id2name):
    rows, vals = [], []
    ids = sorted(set(np.unique(ours)).union(np.unique(fs)))
    for i in ids:
        if i == 0:
            continue
        g, p = fs == i, ours == i
        gv, pv = int(g.sum()), int(p.sum())
        inter = int((g & p).sum())
        d = (2 * inter / (gv + pv)) if gv + pv else None
        if d is not None and i != DIFF_ID:
            vals.append(d)
        rows.append(dict(index=int(i), name=id2name.get(int(i), f"label-{i}"),
                         fs_vox=gv, ours_vox=pv,
                         dice=(round(d, 4) if d is not None else None)))
    return rows, round(float(np.mean(vals)), 4) if vals else 0.0


def surface_distances(a_ras, b_ras):
    """Symmetric nearest-VERTEX distances in scanner RAS (mm).
    Returns ASSD (pooled mean), HD95 (pooled 95th pct), per-A-vertex dist."""
    d_a = cKDTree(b_ras).query(a_ras, k=1, workers=-1)[0]
    d_b = cKDTree(a_ras).query(b_ras, k=1, workers=-1)[0]
    pool = np.concatenate([d_a, d_b]).astype(np.float64)
    return float(pool.mean()), float(np.percentile(pool, 95.0)), d_a.astype(np.float32)


def mstats(x):
    return None if x is None else [round(float(x.mean()), 3), round(float(x.std()), 3)]


# --------------------------------------------------------------------------- #
def build_case(cdir: Path, cap: dict, id2name, av_info):
    t0 = time.time()
    rec = dict(full=cdir.name, site=cap.get("site", ""),
               ours_label=bool(cap["ours_label"]),
               ours_surf=bool(cap["ours_surf"]),
               fs_surf=bool(cap["fs_surf"]),
               meshes=[], surf_kpis=None, fs_only=None, align=None,
               products={"ours": {}, "fs": {}})
    t1_img = nib.load(str(cdir / "T1.nii.gz"))
    # Embed the already-compressed source file verbatim: re-gzipping the
    # decoded NIfTI inflates each T1 ~60% (6.5 MB -> 10.5 MB base64). The UI
    # writes these bytes to a blob named T1.nii.gz, so compression is intact.
    rec["t1_b64"] = base64.b64encode(
        (cdir / "T1.nii.gz").read_bytes()).decode("ascii")
    rec["grid"] = list(map(int, t1_img.shape))

    # ---- HippocampusSegmentor HBT volume (final output, native grid) ----
    hbt_p = cdir / "hbt_label.nii.gz"
    hbt_m_p = cdir / "hbt_metrics.json"
    if hbt_p.exists():
        hraw = np.asanyarray(nib.load(str(hbt_p)).dataobj).astype(np.int32)
        left = hbt_viz.left_mask(hraw.shape, t1_img.affine)
        hdisp = hbt_viz.remap_native(hraw, left)
        rec["hbt_b64"] = b64_label(
            nib.Nifti1Image(hdisp, t1_img.affine))
        rec["hbt_available"] = True
    else:
        rec["hbt_available"] = False
    if hbt_m_p.exists():
        hm = json.loads(hbt_m_p.read_text())
        rec["hbt_metrics"] = {"qc_rejected": hm.get("qc_rejected", False),
                              "qc_reason": hm.get("qc_reason"),
                              "missing_hemi": hm.get("missing_hemi", {}),
                              "hemi": hm.get("hemi", {})}
    else:
        rec["hbt_metrics"] = None

    fs_img = nib.load(str(cdir / "fs_label.nii.gz"))
    fs_arr = np.asanyarray(fs_img.dataobj).astype(np.uint8)
    rec["fs_b64"] = b64_label(nib.Nifti1Image(fs_arr, fs_img.affine, fs_img.header))

    A = t1_img.affine
    zooms = np.array(t1_img.header.get_zooms()[:3], float)

    ours_staged = cdir / "surf_ours"
    ours_full = Path(av_info["ours_surf"]) if av_info.get("ours_surf") else None
    fs_staged = cdir / "surf_fs"
    fs_orig = Path(av_info["fs_surf"]) if av_info.get("fs_surf") else None

    fs_xfm = None
    if rec["fs_surf"]:
        mgz_path = fs_orig.parent / "mri" / "aparc+aseg.mgz"
        if not mgz_path.exists():
            raise RuntimeError(f"native aparc+aseg.mgz not found for {cdir.name} ({mgz_path})")
        mgz = nib.load(str(mgz_path))
        fs_xfm = mgz.affine @ np.linalg.inv(mgz.header.get_vox2ras_tkr())

    def find_file(root_candidates, hemi, fname):
        for root in root_candidates:
            if root is None:
                continue
            q = root / f"{hemi}.{fname}"
            if q.exists():
                return q
        return None

    def load_dense(src, hemi, kind):
        if src == "ours":
            v, f = read_geometry(str(ours_staged / f"{hemi}.{kind}"))
            v = nib.affines.apply_affine(A, v / zooms)
        else:
            q = find_file([fs_staged, fs_orig], hemi, kind)
            v, f = read_geometry(str(q))
            v = nib.affines.apply_affine(fs_xfm, v)
        return np.ascontiguousarray(v, np.float64), f

    def load_scalar(src, hemi, sid):
        fname = MAP_FNAME.get(sid, sid)
        if src == "ours":
            q = find_file([ours_full, ours_staged], hemi, fname)
        else:
            q = find_file([fs_staged, fs_orig], hemi, fname)
        if q is None:
            return None
        return read_morph_data(str(q)).astype(np.float32)

    both = rec["ours_surf"] and rec["fs_surf"]
    dense, scalars, origin = {}, {}, {}

    def put_scalar(src, hemi, sid, arr, where="shipped"):
        scalars[(src, hemi, sid)] = arr
        origin[(src, hemi, sid)] = where
        rec["products"].setdefault(src, {})[sid] = True

    for src in ("fs", "ours"):
        if (src == "fs" and not rec["fs_surf"]) or (src == "ours" and not rec["ours_surf"]):
            continue
        sids = (["thickness", "curv", "sulc", "curvpial"] if src == "fs"
                else ["thickness", "pialthick", "curv", "curvsmooth"])
        for hemi in HEMI:
            for kind in KINDS:
                dense[(src, hemi, kind)] = load_dense(src, hemi, kind)
            for sid in sids:
                arr = load_scalar(src, hemi, sid)
                hostn = len(dense[(src, hemi, "pial")][0]) if sid == "pialthick" \
                        else len(dense[(src, hemi, "white")][0])
                if arr is not None and len(arr) == hostn:
                    put_scalar(src, hemi, sid, arr)   # only genuinely shipped files
                else:
                    rec["products"].setdefault(src, {})[sid] = False

    # ---- honest availability: only on-disk SHIPPED products are embedded.
    # Missing overlays are NOT synthesized or substituted; the UI renders an
    # empty viewport + annotation for them. The single non-shipped layer is
    # 'dist', a comparison metric (each OUR vertex's nearest distance to the
    # matching FreeSurfer surface) required by the spec — and it lives on the
    # ours side only; there is deliberately no reverse FS-side distance.
    for sid in ("thickness", "pialthick", "curv", "curvsmooth",
                "sulc", "curvpial"):
        rec["products"]["ours"].setdefault(sid, False)
        rec["products"]["fs"].setdefault(sid, False)
    rec["products"]["ours"]["dist"] = bool(both)
    rec["products"]["fs"]["dist"] = False

    # --- KPIs on DENSE meshes ---------------------------------------------
    if both:
        kpis = {}
        for hemi in HEMI:
            hk = {}
            for kind in KINDS:
                va = dense[("ours", hemi, kind)][0]
                vb = dense[("fs", hemi, kind)][0]
                assd, hd95, d_a = surface_distances(va, vb)
                hk[f"{kind}_assd"] = round(assd, 3)
                hk[f"{kind}_hd95"] = round(hd95, 3)
                scalars[("ours", hemi, f"dist_{kind}")] = d_a
                origin[("ours", hemi, f"dist_{kind}")] = "computed"
            hk["thick_ours"] = mstats(scalars.get(("ours", hemi, "thickness")))
            hk["thick_fs"] = mstats(scalars.get(("fs", hemi, "thickness")))
            hk["pthick_ours"] = mstats(scalars.get(("ours", hemi, "pialthick")))
            hk["nvert_ours_white"] = int(dense[("ours", hemi, "white")][0].shape[0])
            hk["nvert_ours_pial"] = int(dense[("ours", hemi, "pial")][0].shape[0])
            hk["nvert_fs_white"] = int(dense[("fs", hemi, "white")][0].shape[0])
            kpis[hemi] = hk
        rec["surf_kpis"] = kpis
        ow = dense[("ours", "lh", "white")][0]
        fw = dense[("fs", "lh", "white")][0]
        d = np.abs(ow.mean(0) - fw.mean(0))
        rec["align"] = dict(centroid_delta_mm=[round(float(x), 2) for x in d],
                            max_delta_mm=round(float(d.max()), 2))
    elif rec["fs_surf"]:
        fo = {}
        for hemi in HEMI:
            t = scalars.get(("fs", hemi, "thickness"))
            fo[hemi] = dict(thick_fs=mstats(t),
                            nvert_fs_white=int(dense[("fs", hemi, "white")][0].shape[0]))
        rec["fs_only"] = fo

    # --- decimated mesh records with all available scalar layers ----------
    for src in ("fs", "ours"):
        if (src == "fs" and not rec["fs_surf"]) or (src == "ours" and not rec["ours_surf"]):
            continue
        for hemi in HEMI:
            for kind in KINDS:
                v_dense, f_dense = dense[(src, hemi, kind)]
                v, f = decimate(v_dense, f_dense, TGT[f"{src}_{kind}"])
                f = outward_winding(v, f)
                _, idx = cKDTree(v_dense.astype(np.float32)).query(v, k=1)
                # embed only products that genuinely exist for this pipeline
                # (missing ids are simply absent here; UI renders empty+note)
                order = (["thickness", "curv", "curvsmooth", "sulc", "dist"]
                         if kind == "white"
                         else ["pialthick", "curvpial", "dist"])
                layer_specs = []
                for sid in order:
                    key = f"dist_{kind}" if sid == "dist" else sid
                    arr = scalars.get((src, hemi, key))
                    if arr is None:
                        continue
                    vals = np.ascontiguousarray(arr[idx], np.float32)
                    cmin, cmax, dmin, dmax = scalar_limits(vals, sid)
                    meta = SCALAR_META[sid]
                    layer_specs.append(dict(id=sid, label=meta["label"], unit=meta["unit"],
                                            cmap=meta["cmap"], cmin=cmin, cmax=cmax,
                                            dmin=dmin, dmax=dmax,
                                            origin=origin.get((src, hemi, key), "shipped"),
                                            b64=b64_raw(write_scalar_mz3(vals))))
                rec["meshes"].append(dict(
                    key=f"{src}_{hemi}_{kind}", source=src, hemi=hemi, kind=kind,
                    nvert=int(len(v)), nface=int(len(f)),
                    mz3=b64_raw(write_mz3(f, v)), layers=layer_specs))

    # --- labels / difference map / dice (identical logic to v1) -----------
    # Release dense geometry and per-case scalar arrays: only the decimated
    # mesh records (with base64 payloads) are needed downstream. Without this,
    # dense arrays and KDTree structures accumulate across 130 cases and the
    # process gets OOM-killed before HTML assembly.
    dense.clear()
    scalars.clear()
    origin.clear()
    _b64_cache.clear()

    if rec["ours_label"]:
        ou_img = nib.load(str(cdir / "ours_label.nii.gz"))
        ou_arr = np.asanyarray(ou_img.dataobj).astype(np.uint8)
        rec["ours_b64"] = b64_label(nib.Nifti1Image(ou_arr, ou_img.affine, ou_img.header))
        o = ou_arr.astype(np.int32); fl = fs_arr.astype(np.int32)
        fg = (fl > 0) | (o > 0)
        mism = (fl != o) & fg
        diff = np.zeros_like(fs_arr)
        agree = fg & ~mism
        diff[agree] = fl[agree]
        diff[mism] = DIFF_ID
        dimg = nib.Nifti1Image(diff, fs_img.affine, fs_img.header)
        dimg.header["intent_code"] = 1002
        rec["diff_b64"] = b64_label(dimg)
        rec["gt"] = dict(fg_union=int(fg.sum()), mismatch=int(mism.sum()),
                         mismatch_pct=round(100.0 * mism.sum() / max(int(fg.sum()), 1), 3))
        rec["labels"], rec["mean_dice"] = dice_rows(o, fl, id2name)

    k = rec["surf_kpis"]["lh"] if rec["surf_kpis"] else None
    print(f"  {cdir.name[:52]:52s} meshes={len(rec['meshes'])} "
          f"{('whiteASSD lh=%.2f rh=%.2f mm' % (k['white_assd'], rec['surf_kpis']['rh']['white_assd'])) if k else 'FS-only':34s} "
          f"{time.time()-t0:.1f}s")
    return rec


def _patch_mesh_over_volume(raw: str) -> str:
    """Make meshes composite above label/T1 volumes in the 3D pass.

    NiiVue writes the volume proxy cube with depthFunc(ALWAYS)+depthMask(true)
    before the mesh pass, and the mesh draws after with depthFunc(GREATER):
    front-facing volume fragments fill the depth buffer, so the mesh fails
    depth where the (often opaque) label volume is in front and disappears —
    visible in side-by-side. Suppress depth *writes* during the volume pass:
    the volume still raycasts/alpha-blends into color, but leaves the depth
    buffer cleared at 0, so the mesh's GREATER test compares only against its
    own earlier fragments — proper self-occlusion, now always above volumes.
    """
    old = """    if (this.volumes.length > 0) {
      this.updateInterpolation(0, true);
      this.updateInterpolation(1, true);
      this.drawImage3D(mvpMatrix, azimuth, elevation);
    }"""
    new = """    if (this.volumes.length > 0) {
      this.updateInterpolation(0, true);
      this.updateInterpolation(1, true);
      if (!this.uiData.mouseDepthPicker) gl.depthMask(false);
      this.drawImage3D(mvpMatrix, azimuth, elevation);
      if (!this.uiData.mouseDepthPicker) gl.depthMask(true);
    }"""
    n = raw.count(old)
    assert n == 1, f"volume depthMask patch expected 1 match, found {n}"
    return raw.replace(old, new)


def inline_niivue(template: str) -> str:
    raw = NIIVUE_JS.read_text(encoding="utf-8")
    raw = re.sub(r"^export\s*\{[^}]*\};?\s*$", "", raw, flags=re.S | re.M)
    raw = re.sub(r"//# sourceMappingURL=[^\n]*", "", raw)
    raw = _patch_mesh_over_volume(raw)
    return template.replace("/*__NIIVUE_BUNDLE__*/", raw)


def inject_roi_zh(template: str) -> str:
    """Bake the single-source Chinese ROI name map into the template marker
    (the marker includes its {} fallback object, replaced wholesale)."""
    marker = "/*__ROI_ZH__*/{}"
    if marker not in template:
        return template
    zh = json.loads(ROI_ZH_JSON.read_text(encoding="utf-8"))
    return template.replace(marker,
                            json.dumps(zh, ensure_ascii=False, separators=(",", ":")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", default="/tmp/viz_compare/compare_dev")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    dev = Path(args.dev)
    caps = {c["full"]: c for c in json.load(open(dev / "cases.json"))}
    av = {c["full"]: c for c in json.load(open("/tmp/viz_compare/availability.json"))["cases"]}
    id2name, id2rgb = load_label_metadata()
    hbt_tables = hbt_viz.display_tables()

    import gc
    manifest_head = dict(
        generated=time.strftime("%Y-%m-%d %H:%M:%S"),
        niivue_version=NIIVUE_VERSION,
        n_labels=100, diff_id=DIFF_ID, mismatch_rgb=MISMATCH_RGB,
        scalar_meta=SCALAR_META,
        label_names={str(i): id2name.get(i, f"label-{i}") for i in range(0, 103)},
        colors={str(i): id2rgb.get(i, [180, 180, 180]) for i in range(0, 103)},
        groundtruth=json.load(open("/tmp/viz_compare/mode4_groundtruth.json")),
        hbt_label_names=hbt_tables["names"],
        hbt_colors=hbt_tables["colors"])

    html_template = TEMPLATE.read_text()
    html_template = inject_roi_zh(html_template)
    html_template = inline_niivue(html_template)
    before, after = html_template.split("__MANIFEST_JSON__", 1)

    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".html.tmp")
    # Stream the page: 130 subjects each carry ~500 KB of base64 payloads;
    # holding every record + a duplicated 70 MB JSON string + the whole HTML
    # at once needs >4 GB and trips the background process cgroup. Streaming
    # keeps peak RSS near one subject record.
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(before)
        head_json = json.dumps(manifest_head, separators=(",", ":"))
        assert head_json.endswith("}")
        fh.write(head_json[:-1])           # reopen the object to append subjects
        fh.write(",\"subjects\":[")
        n = 0
        for cdir in sorted((dev / "cases").iterdir()):
            if not cdir.is_dir():
                continue
            rec = build_case(cdir, caps[cdir.name], id2name, av[cdir.name])
            if n:
                fh.write(",")
            fh.write(json.dumps(rec, separators=(",", ":")))
            n += 1
            del rec
            gc.collect()
        fh.write("]}")
        fh.write(after)
    tmp.replace(out)
    print(f"[done] {out}  {out.stat().st_size/1e6:.1f} MB ({n} subjects)")


if __name__ == "__main__":
    main()
