#!/usr/bin/env python3
"""
make_demo.py — create a tiny SYNTHETIC phantom dataset so the variant viewer
can be tried without any real medical data.

    python3 make_demo.py [--out viewer_data/demo]

Writes two phantom cases (different grids) with a grayscale backdrop and three
integer label maps (reference / method_A / method_B), then builds the manifest
with build_dataset.build(). Nothing here is patient data: all volumes are
geometric ellipsoids generated procedurally.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import nibabel as nib
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_dataset  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "viewer_data/_demo_src"
OUT = REPO / "viewer_data/demo"

CONFIG = {
    "title": "Synthetic phantom demo — two-pane NIfTI comparison",
    "subtitle": "procedural phantom · reference + 2 methods · 2 cases",
    "label_codes": {"1": "Region 1", "2": "Region 2", "3": "Region 3"},
    "label_colors": {"1": [255, 93, 93], "2": [255, 209, 102], "3": [76, 201, 240]},
    "groups": {"reference": "Reference", "method": "Methods"},
    "arms": {
        "reference": {"label": "Reference (synthetic)", "group": "reference", "badge": "ref"},
        "method_A": {"label": "Method A", "group": "method", "badge": "base"},
        "method_B": {"label": "Method B", "group": "method"},
    },
    "default_left": "method_A",
    "default_right": "method_B",
}


def _grid(shape, spacing):
    aff = np.eye(4)
    aff[0, 0], aff[1, 1], aff[2, 2] = spacing
    return aff


def _epheroid(shape, center, radii):
    """Boolean mask of an axis-aligned ellipsoid inside `shape`.
    `center` and `radii` are in voxel-index order matching `shape` axes."""
    i0, i1, i2 = np.ogrid[: shape[0], : shape[1], : shape[2]]
    inside = (
        ((i0 - center[0]) / radii[0]) ** 2
        + ((i1 - center[1]) / radii[1]) ** 2
        + ((i2 - center[2]) / radii[2]) ** 2
    ) <= 1.0
    return inside


def _labels(shape, center, scale=1.0):
    """Three label regions around `center`, scaled by `scale`."""
    lab = np.zeros(shape, dtype=np.int16)
    cx, cy, cz = center
    a = _epheroid(shape, (cx - 8, cy - 4, cz), (5 * scale, 4 * scale, 6 * scale))
    b = _epheroid(shape, (cx + 4, cy + 2, cz + 2), (7 * scale, 5 * scale, 4 * scale))
    c = _epheroid(shape, (cx + 2, cy - 8, cz - 4), (3 * scale, 3 * scale, 3 * scale))
    lab[a] = 1
    lab[b & (lab == 0)] = 2
    lab[c & (lab == 0)] = 3
    return lab


def _phantom_case(cd: Path, shape, spacing, seed):
    rng = np.random.default_rng(seed)
    nx, ny, nz = shape
    body = _epheroid(shape, (nx / 2, ny / 2, nz / 2), (nx * 0.42, ny * 0.40, nz * 0.45))
    cta = np.zeros(shape, dtype=np.int16)
    cta[body] = 160 + rng.integers(-25, 25, size=int(body.sum()), dtype=np.int16)
    # a few bright "vessel" tubes for visual structure (axis 1/2 cross-section)
    i0, i1, i2 = np.ogrid[:nx, :ny, :nz]
    tube = body & ((i1 - ny / 2) ** 2 + (i2 - nz / 2) ** 2 < (0.035 * ny) ** 2)
    cta[tube] = 320
    aff = _grid(shape, spacing)

    def save(name, arr):
        img = nib.Nifti1Image(arr.astype(np.int16), aff)
        img.header.set_data_dtype(np.int16)
        nib.save(img, str(cd / name))

    cd.mkdir(parents=True, exist_ok=True)
    save("CTA.nii.gz", cta)
    c = (nx / 2, ny / 2, nz / 2)
    save("reference.nii.gz", _labels(shape, c, scale=1.0))
    save("method_A.nii.gz", _labels(shape, (c[0] + 1, c[1], c[2]), scale=1.15))
    save("method_B.nii.gz", _labels(shape, (c[0] - 1, c[1] + 1, c[2]), scale=0.85))


def main():
    ap = argparse.ArgumentParser(description="Create the synthetic demo dataset")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    out = Path(args.out).resolve()
    src = SRC
    _phantom_case(src / "phantom_case_01", (96, 96, 48), (1.5, 1.5, 2.0), seed=7)
    _phantom_case(src / "phantom_case_02", (80, 72, 40), (1.8, 1.8, 2.4), seed=11)
    build_dataset.build(src, out, config=CONFIG, copy=False, quiet=False)
    print(f"[demo] synthetic demo dataset ready at {out}")


if __name__ == "__main__":
    main()
