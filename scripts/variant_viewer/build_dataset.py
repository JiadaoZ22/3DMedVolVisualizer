#!/usr/bin/env python3
"""
build_dataset.py — turn a directory of NIfTI volumes into a viewer dataset
(manifest.json) for the two-pane NIfTI variant viewer.

Source layout (one folder per case):

    <src>/
      <case_id>/
        CTA.nii.gz          # backdrop (scalar volume); matched by --cta-glob
        <arm>.nii.gz        # one integer label map per arm (any number)
        ...

Every other `*.nii.gz` in the case folder becomes an overlay arm, keyed by its
file stem. All volumes of a case must share the backdrop's grid (shape+affine).

Usage:
    python3 build_dataset.py --src /path/to/volumes --out viewer_data/my_dataset
    python3 build_dataset.py --src /path/to/volumes --out viewer_data/my_dataset \
        --config my_dataset_config.json --copy

Options
  --copy            copy the NIfTI files into the dataset (default: symlink)
  --config FILE     JSON with title/subtitle/label_codes/label_colors/groups/
                    arms{key:{label,group,short,note,badge}}/default_left/
                    default_right (all optional)
  --cta-glob PAT    glob (case-insensitive) for the backdrop file, default CTA*.nii.gz
  --max-voxels N    refuse any volume above N voxels (default 800,000,000)
  --dedupe          hash masks and record byte-identical arms in `identical`

The manifest records for every case/arm: per-label voxel count, volume in mL
and z-extent, computed from the full-resolution masks. The viewer then serves
½-resolution pyramids generated on demand.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import nibabel as nib
import numpy as np

MAX_VOXELS_DEFAULT = 800_000_000
SKIP_DIRS = {"fast", "canon"}


def _zaxtent(mask_arr: np.ndarray):
    """Return first/last z index per label (array is nx*ny*nz)."""
    out = {}
    for code in np.unique(mask_arr):
        if code == 0:
            continue
        zs = np.where(mask_arr == code)[2]
        out[int(code)] = (int(zs.min()), int(zs.max()))
    return out


def analyse_mask(path: Path, cta_shape, label_codes: dict[int, str]):
    img = nib.load(str(path))
    if tuple(img.shape[:3]) != tuple(cta_shape):
        raise ValueError(
            f"{path}: grid {img.shape[:3]} != backdrop {tuple(cta_shape)}"
        )
    a = np.asanyarray(img.dataobj)
    if a.ndim == 4:
        a = a[..., 0]
    zooms = img.header.get_zooms()[:3]
    mm3 = float(abs(np.prod([float(z) for z in zooms])))
    counts = {}
    for code in np.unique(a):
        c = int(code)
        if c == 0:
            continue
        counts[c] = int((a == c).sum())
    zex = _zaxtent(a)
    out = {}
    for c, n in sorted(counts.items()):
        name = label_codes.get(c, str(c))
        zf, zl = zex.get(c, (None, None))
        out[name] = {
            "vox": n,
            "volume_mL": round(n * mm3 / 1000.0, 2),
            "z_first": zf,
            "z_last": zl,
        }
    return out, sorted(counts)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build(src: Path, out: Path, config: dict | None = None, copy: bool = False,
          cta_glob: str = "CTA*.nii.gz", max_voxels: int = MAX_VOXELS_DEFAULT,
          dedupe: bool = False, quiet: bool = False) -> dict:
    config = config or {}
    out.mkdir(parents=True, exist_ok=True)

    cfg_arms = config.get("arms", {}) or {}
    cfg_label_codes = {int(k): v for k, v in (config.get("label_codes") or {}).items()}

    case_dirs = sorted(
        d for d in src.iterdir()
        if d.is_dir() and d.name not in SKIP_DIRS
        and any(d.glob("*.nii.gz"))
    )
    if not case_dirs:
        raise SystemExit(f"[build] no case folders with *.nii.gz under {src}")

    all_codes: set[int] = set()
    cases_out = []
    arms_keys: list[str] = []
    for cd in case_dirs:
        niftis = sorted(p for p in cd.glob("*.nii.gz") if p.is_file())
        cta_cands = [p for p in niftis if fnmatch.fnmatch(p.name.lower(), cta_glob.lower())]
        if len(cta_cands) != 1:
            raise SystemExit(
                f"[build] {cd.name}: expected exactly 1 backdrop matching {cta_glob!r}, "
                f"found {[p.name for p in cta_cands]}"
            )
        cta_path = cta_cands[0]
        cta_img = nib.load(str(cta_path))
        shape = tuple(int(x) for x in cta_img.shape[:3])
        if cta_img.ndim > 3:
            raise SystemExit(f"[build] {cta_path.name}: expected a 3D volume")
        if int(np.prod(shape)) > max_voxels:
            raise SystemExit(
                f"[build] {cd.name}/{cta_path.name}: {int(np.prod(shape)) / 1e6:.0f} M voxels "
                f"> guard {max_voxels / 1e6:.0f} M (raise --max-voxels or crop the volume)"
            )
        grid = {
            "shape": list(shape),
            "spacing": [round(float(x), 3) for x in cta_img.header.get_zooms()[:3]],
        }

        ds_case = out / cd.name
        ds_case.mkdir(parents=True, exist_ok=True)

        def place(src_file: Path) -> str:
            dst = ds_case / src_file.name
            if dst.exists() or dst.is_symlink():
                dst.unlink()
            if copy:
                import shutil
                shutil.copy2(src_file, dst)
            else:
                try:
                    os.symlink(src_file.resolve(), dst)
                except OSError:
                    import shutil
                    shutil.copy2(src_file, dst)
            return f"{cd.name}/{src_file.name}"

        files = {"cta": place(cta_path)}
        arm_paths = [p for p in niftis if p != cta_path]
        if not arm_paths:
            raise SystemExit(f"[build] {cd.name}: no arm masks found beside {cta_path.name}")

        measures, identical, hashes = {}, {}, {}
        for p in arm_paths:
            key = p.name[:-7]  # strip ".nii.gz"
            files[key] = place(p)
            m, codes = analyse_mask(p, shape, cfg_label_codes)
            if not m:
                sys.stderr.write(f"[build] warning: {cd.name}/{p.name} contains no labels\n")
            measures[key] = m
            all_codes.update(codes)
            if dedupe:
                h = sha256(p)
                hashes.setdefault(h, []).append(key)
        if dedupe:
            for h, keys in hashes.items():
                if len(keys) > 1:
                    for k in keys:
                        identical[k] = [x for x in keys if x != k]

        arms_keys = list(measures.keys())
        case = {
            "key": cd.name,
            "name": cd.name,
            "grid": grid,
            "files": files,
            "measures": measures,
        }
        if identical:
            case["identical"] = identical
        cases_out.append(case)
        if not quiet:
            print(f"[build] {cd.name}: grid {grid['shape']} · {len(arms_keys)} arms")

    # build the arms list from config (order) or discovery order
    if cfg_arms:
        arms = []
        for k, v in cfg_arms.items():
            if isinstance(v, str):
                v = {"label": v}
            arms.append({"key": k, "label": v.get("label", k),
                         **{kk: vv for kk, vv in v.items() if kk != "label"}})
    else:
        arms = [{"key": k, "label": k} for k in arms_keys]

    label_codes_cfg = config.get("label_codes")
    if label_codes_cfg:
        label_codes = {str(k): v for k, v in label_codes_cfg.items()}
    else:
        label_codes = {str(c): cfg_label_codes.get(c, str(c)) for c in sorted(all_codes)}
    # make sure every code found in the data has a name
    for c in sorted(all_codes):
        label_codes.setdefault(str(c), cfg_label_codes.get(c, str(c)))

    default_left = config.get("default_left", arms[0]["key"] if arms else None)
    default_right = config.get("default_right",
                               arms[1]["key"] if len(arms) > 1 else default_left)

    manifest = {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "title": config.get("title", f"Variant comparison — {out.name}"),
        "subtitle": config.get("subtitle", ""),
        "label_codes": label_codes,
        "label_colors": config.get("label_colors", {}),
        "groups": config.get("groups", {}),
        "arms": arms,
        "default_left": default_left,
        "default_right": default_right,
        "n_cases": len(cases_out),
        "cases": cases_out,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if not quiet:
        print(f"[build] manifest -> {out / 'manifest.json'} "
              f"({len(cases_out)} cases, {len(arms)} arms)")
    return manifest


def main():
    ap = argparse.ArgumentParser(description="Build a viewer dataset from NIfTI folders")
    ap.add_argument("--src", required=True, help="source dir with <case>/<file>.nii.gz")
    ap.add_argument("--out", required=True, help="output dataset dir (e.g. viewer_data/name)")
    ap.add_argument("--config", help="JSON config (labels/groups/titles/defaults)")
    ap.add_argument("--copy", action="store_true", help="copy files instead of symlinking")
    ap.add_argument("--cta-glob", default="CTA*.nii.gz")
    ap.add_argument("--max-voxels", type=int, default=MAX_VOXELS_DEFAULT)
    ap.add_argument("--dedupe", action="store_true",
                    help="record byte-identical arms in manifest.identical")
    args = ap.parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8")) if args.config else None
    build(Path(args.src).resolve(), Path(args.out).resolve(), config=cfg,
          copy=args.copy, cta_glob=args.cta_glob, max_voxels=args.max_voxels,
          dedupe=args.dedupe)


if __name__ == "__main__":
    main()
