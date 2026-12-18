#!/usr/bin/env python3
"""
viewer_server.py — static file server for the two-pane NIfTI variant viewer,
with ON-DEMAND ½-resolution "fast" pyramids.

Usage:
    python3 viewer_server.py --root <viewer_data_dir> [--port 8796] [--host 127.0.0.1]

`--root` is a directory that holds one or more *datasets*. A dataset is a
directory containing `manifest.json` (written by build_dataset.py) and
`index.html` (written by render_index.py). The page for a dataset is served at

    http://<host>:<port>/<dataset>/index.html

Datasets may live anywhere: point --root at any parent directory (e.g. the
directory that contains an already-built `data/` or `data_oof14/` folder).

On-demand pyramids
------------------
A request for

    <dataset>/<case>/fast/<name>

is generated once from the full-resolution `<dataset>/<case>/<name>`, cached
in `<dataset>/<case>/fast/`, and then served. Nothing is generated until the
browser asks for it, so unopened cases cost no CPU or disk.

* Backdrop (CTA / T1 / any scalar volume): 2x block mean, window/level
  percentiles (0.5 / 99.5) mapped to uint8 → ~8x smaller file.
* Label map (anything listed as an arm in the manifest, or a file ending in
  `label.nii.gz` / `mask.nii.gz`): nearest-voxel 2x decimation, integer codes
  preserved (int16), never mean-pooled.
* A negative-z (k→Inferior) volume is flipped to k→Superior for display only;
  the source NIfTI is never modified.

A second route, `<dataset>/<case>/canon/<name>`, serves the full-resolution
volume in canonical orientation (bytes copied unchanged when already k→S).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import nibabel as nib
import numpy as np

SCALE = 0.5
FAST_DIRNAME = "fast"
CANON_DIRNAME = "canon"

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
# bound CPU: at most 2 big-volume downsamplings at once
_gen_slots = threading.Semaphore(2)

ROOT = Path.cwd()
_mask_stems_cache: dict[str, set[str]] = {}


def lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        lk = _locks.get(key)
        if lk is None:
            lk = threading.Lock()
            _locks[key] = lk
        return lk


def manifest_stems(dataset_dir: Path) -> set[str]:
    """Lower-case file stems (without .nii.gz) that the dataset manifest lists as
    arms. They are integer label maps even when the filename lacks a
    'label'/'mask' suffix."""
    key = str(dataset_dir)
    cached = _mask_stems_cache.get(key)
    if cached is not None:
        return cached
    stems: set[str] = set()
    man = dataset_dir / "manifest.json"
    if man.exists():
        try:
            m = json.loads(man.read_text(encoding="utf-8"))
            for c in m.get("cases", []):
                for k, f in (c.get("files") or {}).items():
                    if k.lower() == "cta":
                        continue
                    name = os.path.basename(str(f))
                    stem = name[:-7] if name.endswith(".nii.gz") else name
                    stems.add(stem.lower())
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"[viewer] ignoring unreadable {man}: {e}\n")
    _mask_stems_cache[key] = stems
    return stems


# --------------------------------------------------------------------------- #
#  Volume downsampling
# --------------------------------------------------------------------------- #
def _pool_scalar(a: np.ndarray) -> np.ndarray:
    """2x block-mean of a scalar volume in z-chunks, window/level to uint8.

    Chunked so a 1000-slice int32 volume does not allocate several GB of
    float32 temporaries. Chunks stay small, so memory to a few hundred MB
    even for very large scans."""
    nx, ny, nz = a.shape[:3]
    nx2, ny2, nz2 = nx // 2, ny // 2, nz // 2
    # window/level from a stride sample across the volume
    samp = np.asarray(
        a[:: max(1, nx // 32), :: max(1, ny // 32), :: max(1, nz // 24)],
        dtype=np.float32,
    ).reshape(-1)
    if samp.size > 200_000:
        samp = samp[:: samp.size // 200_000]
    lo, hi = np.percentile(samp, (0.5, 99.5))
    out = np.empty((nx2, ny2, nz2), dtype=np.uint8)
    chunk = 32
    for z0 in range(0, nz2, chunk):
        z1 = min(z0 + chunk, nz2)
        blk = np.asarray(a[: nx2 * 2, : ny2 * 2, 2 * z0: 2 * z1], dtype=np.float32)
        m = blk.reshape(nx2, 2, ny2, 2, blk.shape[2] // 2, 2).mean(axis=(1, 3, 5))
        m = np.clip((m - lo) / (hi - lo + 1e-9), 0, 1)
        out[:, :, z0:z1] = (m * 255.0 + 0.5).astype(np.uint8)
    return out


def _pool_label(a: np.ndarray) -> np.ndarray:
    """Nearest-voxel 2x decimation of an integer label map (codes stay exact)."""
    nx, ny, nz = a.shape[:3]
    return np.ascontiguousarray(
        a[: nx // 2 * 2 : 2, : ny // 2 * 2 : 2, : nz // 2 * 2 : 2].astype(np.int16)
    )


def _canonicalize(b: np.ndarray, aff: np.ndarray):
    """Flip a volume + affine to k->Superior when the input is k->Inferior."""
    if aff[2, 2] >= 0:
        return b, aff, False
    b = b[:, :, ::-1].copy()
    K = b.shape[2]
    F = np.array(
        [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, -1, K - 1], [0, 0, 0, 1]], dtype=float
    )
    return b, aff @ F, True


def _save_nifti(b: np.ndarray, aff: np.ndarray, hdr, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    new = nib.Nifti1Image(b, aff, hdr)
    new.set_qform(aff, code=int(hdr.get("qform_code", 1) or 1))
    new.set_sform(aff, code=int(hdr.get("sform_code", 1) or 1))
    fd, tmpname = tempfile.mkstemp(suffix=".nii.gz", dir=str(dst.parent))
    os.close(fd)
    tmp = Path(tmpname)
    try:
        nib.save(new, str(tmp))
        tmp.replace(dst)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def is_label_map(src: Path, dataset_dir: Path) -> bool:
    name = src.name.lower()
    if name.endswith("label.nii.gz") or name.endswith("mask.nii.gz"):
        return True
    stems = manifest_stems(dataset_dir)
    stem = name[:-7] if name.endswith(".nii.gz") else name
    return stem in stems


def generate_fast(src: Path, dst: Path, dataset_dir: Path) -> None:
    with _gen_slots:
        img = nib.load(str(src))
        a = np.asanyarray(img.dataobj)
        if a.ndim == 4:  # safety; volumes here are 3D
            a = a[..., 0]
        mask = is_label_map(src, dataset_dir)
        b = _pool_label(a) if mask else _pool_scalar(a)
        aff = img.affine.copy()
        aff[:3, :3] = img.affine[:3, :3] / SCALE
        b, aff, flipped = _canonicalize(b, aff)
        hdr = img.header.copy()
        hdr.set_data_dtype(np.int16 if mask else np.uint8)
        zooms = img.header.get_zooms()[:3]
        hdr.set_zooms(tuple(abs(float(z)) / SCALE for z in zooms))
        _save_nifti(b, aff, hdr, dst)
        if flipped:
            sys.stderr.write(f"[viewer]   orientation canonicalized k->S for {src.name}\n")


def generate_canon_fullres(src: Path, dst: Path) -> None:
    """Full-res k->Superior copy (bytes/dtype preserved; only a z-flip + affine rewrite)."""
    with _gen_slots:
        img = nib.load(str(src))
        a = np.asanyarray(img.dataobj)
        b, aff, flipped = _canonicalize(a, img.affine.copy())
        hdr = img.header.copy()
        _save_nifti(b, aff, hdr, dst)
        if flipped:
            sys.stderr.write(f"[viewer]   FULLRES canonicalized k->S: {src.name}\n")


# --------------------------------------------------------------------------- #
#  HTTP handler
# --------------------------------------------------------------------------- #
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt, *args):
        sys.stderr.write("[viewer] " + (fmt % args) + "\n")

    def do_GET(self):
        rel = self.path.split("?", 1)[0].lstrip("/")
        parts = Path(rel).parts
        # /<dataset>/<case>/fast/<name>
        if (
            len(parts) == 4
            and parts[2] == FAST_DIRNAME
            and (ROOT / parts[0]).is_dir()
        ):
            ds, key, name = parts[0], parts[1], parts[3]
            dataset_dir = ROOT / ds
            dst = dataset_dir / key / FAST_DIRNAME / name
            src = dataset_dir / key / name
            with lock_for(str(dst)):
                if not dst.exists() and src.exists():
                    sys.stderr.write(f"[viewer] generating FAST {key}/{name} ...\n")
                    try:
                        generate_fast(src, dst, dataset_dir)
                        sys.stderr.write(f"[viewer]   done -> {dst.stat().st_size / 1e6:.1f} MB\n")
                    except Exception as e:  # noqa: BLE001
                        self.send_error(500, f"fast generation failed: {e}")
                        return
            return super().do_GET()

        # /<dataset>/<case>/canon/<name> : full-res, canonical k->Superior
        if (
            len(parts) == 4
            and parts[2] == CANON_DIRNAME
            and (ROOT / parts[0]).is_dir()
        ):
            ds, key, name = parts[0], parts[1], parts[3]
            dataset_dir = ROOT / ds
            src = dataset_dir / key / name
            dst = dataset_dir / key / CANON_DIRNAME / name
            if not src.exists():
                self.send_error(404, "source missing")
                return
            try:
                aff = nib.load(str(src)).affine
            except Exception as e:  # noqa: BLE001
                self.send_error(500, f"cannot read {src.name}: {e}")
                return
            if aff[2, 2] >= 0:
                # already canonical: serve the original file transparently
                self.path = "/" + str(Path(ds) / key / name)
                return super().do_GET()
            with lock_for(str(dst)):
                if not dst.exists():
                    sys.stderr.write(f"[viewer] generating CANON full-res {key}/{name} ...\n")
                    try:
                        generate_canon_fullres(src, dst)
                    except Exception as e:  # noqa: BLE001
                        self.send_error(500, f"canon generation failed: {e}")
                        return
            self.path = "/" + str(Path(ds) / key / CANON_DIRNAME / name)
            return super().do_GET()

        return super().do_GET()


def main():
    global ROOT
    ap = argparse.ArgumentParser(description="Two-pane NIfTI variant viewer server")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2] / "viewer_data"),
                    help="directory containing dataset folders (default: <repo>/viewer_data)")
    ap.add_argument("--port", type=int, default=8796)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()

    ROOT = Path(args.root).resolve()
    if not ROOT.is_dir():
        sys.stderr.write(f"[viewer] root does not exist: {ROOT}\n")
        sys.exit(1)
    os.chdir(str(ROOT))
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    sys.stderr.write(f"[viewer] serving {ROOT} on http://{args.host}:{args.port}\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
