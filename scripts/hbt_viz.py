#!/usr/bin/env python3
"""Helpers for embedding the HippocampusSegmentor HBT output in the recon report.

The staged hbt_label.nii.gz carries FS-style ids on the native T1 grid:
  hippocampus 226 tail / 231 body / 232 head (same ids both hemi)
  amygdala    7001 7003 7005 7006 7007 7008 7009 7010 7015
Because hemi share ids, we split by the native volume's RAS-x sign and remap to
compact display ids so every structure/hemi gets its own color/name.
"""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import nibabel as nib

FS_LUT = Path("/usr/local/freesurfer/8.0.0/FreeSurferColorLUT.txt")

HIPPO_SRC = [226, 231, 232]
AMYG_SRC = [7001, 7003, 7005, 7006, 7007, 7008, 7009, 7010, 7015]

# display-id blocks (must stay <= uint8 and disjoint from the 0..100 parcellation
# ids, but this is a separate volume so a fresh 1.. space is fine)
DID = {}
_names_base = {226: "Hippocampal tail", 231: "Hippocampal body", 232: "Hippocampal head",
               7001: "Amyg Lateral nucleus", 7003: "Amyg Basal nucleus",
               7005: "Amyg Central nucleus", 7006: "Amyg Medial nucleus",
               7007: "Amyg Cortical nucleus", 7008: "Amyg Accessory basal nucleus",
               7009: "Amyg Corticoamygdaloid transition", 7010: "Amyg Anterior amygdaloid area",
               7015: "Amyg Paralaminar nucleus"}
nxt = 1
for hprefix in ("lh", "rh"):
    for src in HIPPO_SRC + AMYG_SRC:
        DID[(hprefix, src)] = nxt
        nxt += 1


def _fs_colors() -> dict[int, list[int]]:
    out = {}
    for line in open(FS_LUT):
        p = line.strip().split()
        if len(p) >= 5 and p[0].lstrip("-").isdigit():
            try:
                out[int(p[0])] = [int(p[2]), int(p[3]), int(p[4])]
            except ValueError:
                pass
    return out


_FSC = _fs_colors()


def _hemi_tint(rgb, hemi):
    r, g, b = rgb
    if hemi == "rh":
        # warm/orange tint for right, keep blue/green-ish for left
        r = min(255, int(r * 0.6 + 90)); g = int(g * 0.8); b = int(b * 0.7)
    else:
        r = int(r * 0.7); g = int(g * 0.85); b = min(255, int(b * 0.6 + 70))
    return [r, g, b]


def display_tables() -> dict:
    """name {displayid:str}, colors {displayid:[rgb]} for the manifest."""
    names, colors = {"0": "background"}, {"0": [0, 0, 0]}
    for (hemi, src), did in DID.items():
        prefix = "L " if hemi == "lh" else "R "
        names[str(did)] = prefix + _names_base[src]
        colors[str(did)] = _hemi_tint(_FSC.get(src, [180, 180, 180]), hemi)
    return {"names": names, "colors": colors}


def remap_native(arr: np.ndarray, x_is_left: np.ndarray) -> np.ndarray:
    out = np.zeros(arr.shape, np.uint8)
    for hemi, mask in (("lh", x_is_left), ("rh", ~x_is_left)):
        for src in HIPPO_SRC + AMYG_SRC:
            sel = (arr == src) & mask
            if sel.any():
                out[sel] = DID[(hemi, src)]
    return out


def left_mask(shape, affine) -> np.ndarray:
    """Per-voxel bool marking anatomical left (RAS x<0) on the native grid."""
    xmap = (affine[0, 0] * np.arange(shape[0])[:, None, None]
          + affine[0, 1] * np.arange(shape[1])[None, :, None]
          + affine[0, 2] * np.arange(shape[2])[None, None, :] + affine[0, 3])
    return xmap < 0
