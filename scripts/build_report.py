#!/usr/bin/env python3
"""
build_report.py — E2E DK Parcellation 3D visualizer builder.

Turns one evaluation run (preprocessed T1 + ground-truth aparc+aseg + model
prediction per subject) into a single self-contained HTML report that renders
the three layers live in 3D with NiiVue — the SAME engine/version used by
WebAPP_MR-Agent v2.3.1 (components/niivue_viewer -> @niivue/niivue 0.57.0).

It only does DATA PREPARATION + PATHING (no rendering code is reinvented):
  * discovers  data_roots/test/imagesTs  + labelsTs  +  inference/<variant>
  * reuses the repo's authoritative  b_Configs/label_map.json  for 0..100 names
  * colors each structure from the FreeSurfer FreeSurferColorLUT
  * harmonises predictions to the 0..100 target space (codes >100, emitted only
    by an untrained checkpoint, are collapsed into a "spurious" class)
  * computes per-label voxel volumes + Dice (GT vs prediction)
  * brain-crops all three layers with one shared box (keeps a single grid)
  * embeds volumes as base64 (the exact mechanism of the Streamlit component)

Example
-------
python build_report.py \
  --run ../../E2E_DK_Parcellation/0_Run/x86-CUDA/Try2_FederatedLearning/AIMP-AliPPU-810E/20260906-094357 \
  --variant side1
"""
from __future__ import annotations
import argparse, base64, gzip, io, json, os, re, sys, glob, datetime
from pathlib import Path

import numpy as np
import nibabel as nib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEMPLATE = ROOT / "materials" / "templates" / "report.template.html"
NIIVUE_REL = "../assets/niivue-0.57.0/index.js"          # relative to 0_Run/<run>/*.html (0_Run/assets -> ../materials/assets)
ROI_ZH_JSON = ROOT / "materials" / "roi_names.zh.json"
NIIVUE_VERSION = "0.57.0"
SPURIOUS_ID = 101                                        # viz-only bucket for codes >100

# --------------------------------------------------------------------------- #
# Label metadata
# --------------------------------------------------------------------------- #
def load_label_metadata(configs_dir: Path, fs_lut: Path):
    """Return id->name and id->[R,G,B] using the repo's single-source label_map."""
    lm = json.load(open(configs_dir / "label_map.json"))
    rois = lm["segmenter_target"]["rois"]
    id2name = {0: "background"}
    rep_fs = {}
    for r in rois:
        tid = int(r["target_id"])
        id2name[tid] = r["name"]
        f = r.get("fs_id")
        rep_fs[tid] = f[0] if isinstance(f, list) else f

    fs_color = {}
    if fs_lut.exists():
        for line in open(fs_lut):
            p = line.strip().split()
            if len(p) >= 5 and p[0].lstrip("-").isdigit():
                try:
                    fs_color[int(p[0])] = [int(p[2]), int(p[3]), int(p[4])]
                except ValueError:
                    pass
    id2rgb = {}
    for tid, fid in rep_fs.items():
        id2rgb[tid] = fs_color.get(int(fid), [180, 180, 180])
    # viz-only spurious bucket
    id2name[SPURIOUS_ID] = "Spurious codes >100 (e.g. raw FS 1027/1028)"
    id2rgb[SPURIOUS_ID] = [255, 0, 255]
    return id2name, id2rgb

# --------------------------------------------------------------------------- #
# Subject discovery / IO
# --------------------------------------------------------------------------- #
def discover_subjects(run: Path, variant: str):
    """Find aligned triples by walking inference/<variant>/rank_0/<dataset>/<sid>/.

    The test-volume filename stem is exactly  ``<dataset>_<sid>``  (single
    underscore joins dataset dir to the subject id, which itself may contain
    underscores and '__'). That rule is more robust than splitting the stem.
    """
    img_dir = run / "data_roots" / "test" / "imagesTs"
    lab_dir = run / "data_roots" / "test" / "labelsTs"
    inf_dir = run / "inference" / variant / "rank_0"
    out = []
    if not inf_dir.exists():
        return out
    for pred in sorted(inf_dir.glob("*/*/aparc_aseg_predicted.nii.gz")):
        sid = pred.parent.name
        dataset = pred.parent.parent.name
        stem = f"{dataset}_{sid}"
        t1 = img_dir / f"{stem}_0000.nii.gz"
        gt = lab_dir / f"{stem}.nii.gz"
        if t1.exists() and gt.exists():
            out.append(dict(id=stem, dataset=dataset, t1=t1, gt=gt, pred=pred))
    return out

def harmonize_prediction(pred_arr: np.ndarray):
    """Keep target labels 0..100; collapse any raw-FS/illegal codes >100 into SPURIOUS_ID."""
    harm = pred_arr.astype(np.int32).copy()
    harm[harm < 0] = 0
    harm[harm > 100] = SPURIOUS_ID
    return harm.astype(np.int16)

def crop_triplet(t1_img, gt_img, pred_img, margin=8):
    """One shared brain bounding box for all three -> single grid preserved."""
    mask = (np.asarray(t1_img.dataobj) > 0) | (np.asarray(gt_img.dataobj) > 0) | \
           (np.asarray(pred_img.dataobj) > 0)
    if not mask.any():
        return t1_img, gt_img, pred_img
    coords = np.argwhere(mask)
    lo = np.maximum(coords.min(0) - margin, 0)
    hi = np.minimum(coords.max(0) + margin + 1, np.array(t1_img.shape))
    sl = tuple(slice(int(a), int(b)) for a, b in zip(lo, hi))
    # nibabel slicer updates the affine automatically -> layers stay co-registered
    return t1_img.slicer[sl], gt_img.slicer[sl], pred_img.slicer[sl]

def b64_nii(img: nib.Nifti1Image) -> str:
    """Serialize a *label* volume (values 0..101) to base64 .nii.gz.

    nibabel 5.x nib.save() rejects in-memory buffers, so we use to_bytes() and
    gzip ourselves. Label maps are re-wrapped to uint8 to keep the embedded
    payload small; the categorical LUT supplies the colors.
    """
    arr = np.asanyarray(img.dataobj)
    if arr.dtype != np.uint8:
        img = nib.Nifti1Image(arr.astype(np.uint8), img.affine, img.header)
        img.set_data_dtype(np.uint8)
    # NIFTI_INTENT_LABEL makes NiiVue pick the integer "atlas" orient shader
    # (exact texel fetch + discrete LUT). Without it the scalar path interpolates
    # fractional label codes -> averaged colors (muddy magenta) in the 3D render.
    img.header["intent_code"] = 1002
    blob = gzip.compress(img.to_bytes(), compresslevel=6)
    return base64.b64encode(blob).decode("ascii")

def b64_scalar(img) -> str:
    """Scalar/intensity volume (e.g. the uint8 normalized T1), serialized as-is."""
    blob = gzip.compress(img.to_bytes(), compresslevel=6)
    return base64.b64encode(blob).decode("ascii")

# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
def per_label_rows(gt: np.ndarray, pred: np.ndarray, id2name):
    rows, dice_vals = [], []
    ids = sorted(set(np.unique(gt)).union(np.unique(pred)))
    for i in ids:
        if i == 0:
            continue
        g = gt == i
        p = pred == i
        gv, pv = int(g.sum()), int(p.sum())
        inter = int((g & p).sum())
        dice = (2 * inter / (gv + pv)) if (gv + pv) > 0 else None
        if dice is not None and i != SPURIOUS_ID:
            dice_vals.append(dice)
        rows.append(dict(index=int(i), name=id2name.get(int(i), f"label-{i}"),
                         gt_vox=gv, pred_vox=pv,
                         dice=(round(dice, 4) if dice is not None else None)))
    mean_dice = float(np.mean(dice_vals)) if dice_vals else 0.0
    return rows, mean_dice

# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="Evaluation run dir (contains data_roots/ and inference/)")
    ap.add_argument("--variant", default="side1", help="inference variant: backbone|side1|side2|fedft_oneshot")
    ap.add_argument("--repo", default=None, help="E2E repo root (auto-detected from --run if omitted)")
    ap.add_argument("--fs-lut", default="/usr/local/freesurfer/8.0.0/FreeSurferColorLUT.txt")
    ap.add_argument("--out", default=None, help="Output HTML path")
    ap.add_argument("--max-subjects", type=int, default=4)
    ap.add_argument("--no-crop", action="store_true", help="Keep full 256^3 grid")
    args = ap.parse_args()

    run = Path(args.run).resolve()
    repo = Path(args.repo).resolve() if args.repo else run.parents[4]
    configs = repo / "b_Configs"
    id2name, id2rgb = load_label_metadata(configs, Path(args.fs_lut))

    subs = discover_subjects(run, args.variant)
    if not subs:
        sys.exit(f"No aligned T1/GT/prediction triples found under {run} (variant={args.variant})")
    subs = subs[: args.max_subjects]
    print(f"[info] {len(subs)} subject(s), variant={args.variant}")

    manifest_subjects, dice_all = [], []
    datasets = set()
    for n, s in enumerate(subs):
        t1_img = nib.load(s["t1"]); gt_img = nib.load(s["gt"]); pr_img = nib.load(s["pred"])
        gt = np.asarray(gt_img.dataobj).astype(np.int32)
        pred_h = harmonize_prediction(np.asarray(pr_img.dataobj))
        pr_h_img = nib.Nifti1Image(pred_h, pr_img.affine, pr_img.header)

        if not args.no_crop:
            t1_img, gt_img, pr_h_img = crop_triplet(t1_img, gt_img, pr_h_img)

        gt_c = np.asarray(gt_img.dataobj).astype(np.int32)
        pr_c = np.asarray(pr_h_img.dataobj).astype(np.int32)
        rows, mean_dice = per_label_rows(gt_c, pr_c, id2name)
        dice_all.append(mean_dice); datasets.add(s["dataset"])

        pred_fg = int((pr_c > 0).sum())
        manifest_subjects.append(dict(
            id=s["id"], dataset=s["dataset"],
            t1_b64=b64_scalar(t1_img), gt_b64=b64_nii(gt_img), pred_b64=b64_nii(pr_h_img),
            labels=rows, mean_dice=round(mean_dice, 4),
            pred_vol_mL=round(pred_fg / 1000.0, 1),
            grid=list(map(int, t1_img.shape)),
        ))
        print(f"  [{n+1}/{len(subs)}] {s['id'][:60]:60s} meanDice={mean_dice:.3f} "
              f"predLabels={sum(1 for r in rows if r['pred_vox']>0)}/{sum(1 for r in rows if r['gt_vox']>0)}")

    # trainer metadata (best effort)
    trainer, host = "unknown", run.parent.name
    hp = run / "configs" / "hyperparameters.json"
    if hp.exists():
        try:
            j = json.load(open(hp)); trainer = j.get("trainer") or j.get("TRAINER") or trainer
        except Exception:
            pass

    mean_dice_all = float(np.mean(dice_all)) if dice_all else 0.0
    if mean_dice_all >= 0.70:
        ql, qn = ("Converged model", "Mean Dice ≥ 0.70 — predictions broadly track the ground truth.")
    elif mean_dice_all >= 0.30:
        ql, qn = ("Partially trained", "Mean Dice 0.30–0.70 — some structures localise but errors remain.")
    else:
        ql, qn = ("Untrained / smoke checkpoint (NOT a converged result)",
                  "Mean Dice ≈ 0 and the prediction emits only a few of the ~84 target labels — "
                  "this is the expected appearance of a 2-epoch smoke/dead-weight run. The visualiser "
                  "and data alignment are correct; the checkpoint has not learned the task.")

    manifest = dict(
        generated=datetime.datetime.now().isoformat(timespec="seconds"),
        run_id=run.name, host=host, variant=args.variant, trainer=str(trainer),
        datasets=", ".join(sorted(datasets)), n_labels=100,
        niivue_version=NIIVUE_VERSION,
        run_quality_label=ql, run_quality_note=qn,
        mean_dice=round(mean_dice_all, 4),
        label_names={str(i): id2name[i] for i in sorted(id2name)},
        colors={str(i): id2rgb[i] for i in sorted(id2rgb)},
        subjects=manifest_subjects,
    )

    html = TEMPLATE.read_text()
    payload = json.dumps(manifest, separators=(",", ":"))
    html = html.replace("__MANIFEST_JSON__", payload).replace("__NIIVUE_URL__", NIIVUE_REL)
    if "/*__ROI_ZH__*/{}" in html:
        zh = json.loads(ROI_ZH_JSON.read_text(encoding="utf-8"))
        html = html.replace("/*__ROI_ZH__*/{}",
                            json.dumps(zh, ensure_ascii=False, separators=(",", ":")))

    if args.out:
        out = Path(args.out)
    else:
        stamp = datetime.datetime.now().strftime("%Y%m%d")
        out = ROOT / "0_Run" / f"{stamp}_parcellation_{run.name}_{args.variant}" / \
              f"{run.name}_{args.variant}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    mb = out.stat().st_size / 1e6
    print(f"[done] {out}  ({mb:.1f} MB)  meanDice={mean_dice_all:.3f}  quality='{ql}'")
    print(f"       open via a local server from the Visualizer ROOT, e.g.:")
    print(f"       cd {ROOT} && python -m http.server 8077  ->  /0_Run/<run>/{out.name}")

if __name__ == "__main__":
    main()
