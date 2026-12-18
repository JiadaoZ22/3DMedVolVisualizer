#!/usr/bin/env python3
"""
build_compare_lazy.py — lazy-loading variant of the recon compare visualizer.

Same per-case computation as build_compare_recon.py, but the heavy payload of
each subject is written to its own file:

  <out-dir>/compare_dev.html          thin shell (niivue inlined, stubs only)
  <out-dir>/payloads/<NNN>.json       one subject's heavy fields:
                                        t1_b64, fs_b64, ours_b64, diff_b64,
                                        meshes[] (mz3 + scalar layers)

The embedded manifest holds lightweight stubs (flags, grid, products, KPIs).
The page fetches payloads/<NNN>.json only when that subject is selected, and
caches it in memory (load once). Initial page load transfers only the shell +
the one boot subject, not all 130.
"""
from __future__ import annotations
import argparse, importlib.util, json, sys, gc
from pathlib import Path

HERE = Path(__file__).resolve().parent

def _load(module_name: str, file_name: str):
    spec = importlib.util.spec_from_file_location(
        module_name, HERE / file_name)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod

BC = _load("build_compare_recon", "build_compare_recon.py")

TEMPLATE = BC.ROOT / "materials" / "templates" / "compare_lazy.template.html"

# fields that stay in the embedded stub vs. those deferred to the payload file
PAYLOAD_FIELDS = ("t1_b64", "fs_b64", "ours_b64", "diff_b64", "meshes")


def split_record(rec: dict):
    payload = {k: rec.pop(k) for k in PAYLOAD_FIELDS if k in rec}
    return rec, payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", default="/tmp/viz_compare/compare_dev")
    ap.add_argument("--out", required=True,
                    help="output HTML path (payloads/ created alongside)")
    args = ap.parse_args()

    dev = Path(args.dev)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload_dir = out.parent / "payloads"
    payload_dir.mkdir(exist_ok=True)

    caps = {c["full"]: c for c in json.load(open(dev / "cases.json"))}
    av = {c["full"]: c for c in
          json.load(open("/tmp/viz_compare/availability.json"))["cases"]}
    id2name, id2rgb = BC.load_label_metadata()

    cdirs = sorted(p for p in (dev / "cases").iterdir() if p.is_dir())
    stubs = []
    for i, cdir in enumerate(cdirs):
        rec = BC.build_case(cdir, caps[cdir.name], id2name, av[cdir.name])
        stub, payload = split_record(rec)
        rel = f"payloads/{i:03d}.json"
        stub["payload"] = rel
        with open(out.parent / rel, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, separators=(",", ":"))
        stubs.append(stub)
        del rec, payload, stub
        gc.collect()
        print(f"  [{i+1:3d}/{len(cdirs)}] payload -> {rel}")

    manifest = dict(
        generated=__import__("time").strftime("%Y-%m-%d %H:%M:%S"),
        niivue_version=BC.NIIVUE_VERSION,
        n_labels=100, diff_id=BC.DIFF_ID, mismatch_rgb=list(BC.MISMATCH_RGB),
        scalar_meta=BC.SCALAR_META,
        label_names={str(i): id2name.get(i, f"label-{i}") for i in range(0, 103)},
        colors={str(i): id2rgb.get(i, [180, 180, 180]) for i in range(0, 103)},
        groundtruth=json.load(open("/tmp/viz_compare/mode4_groundtruth.json")),
        n_subjects=len(stubs),
        subjects=stubs)

    html = TEMPLATE.read_text()
    html = html.replace("__MANIFEST_JSON__",
                        json.dumps(manifest, separators=(",", ":")))
    html = BC.inject_roi_zh(html)
    html = BC.inline_niivue(html)

    tmp = out.with_suffix(".html.tmp")
    tmp.write_text(html)
    tmp.replace(out)
    print(f"[done] {out}  shell={out.stat().st_size/1e6:.1f} MB  "
          f"{len(stubs)} payloads in {payload_dir}")


if __name__ == "__main__":
    main()
