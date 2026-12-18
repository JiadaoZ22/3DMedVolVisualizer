#!/usr/bin/env python3
"""
render_index.py — inline a dataset manifest + the vendored niivue bundle into a
self-contained `<dataset>/index.html` for the two-pane variant viewer.

Usage:
    python3 render_index.py --dataset viewer_data/demo
    python3 render_index.py --dataset /abs/path/to/my_dataset

The dataset directory must contain `manifest.json` (build_dataset.py writes it).
The generated page is fully self-contained apart from the dataset's own NIfTI
files fetched from the same server (no CDN / network access required).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / "materials/variant_viewer/template.html"
NIIVUE_JS = REPO / "materials/assets/niivue-0.57.0/index.js"


def main():
    ap = argparse.ArgumentParser(description="Render <dataset>/index.html")
    ap.add_argument("--dataset", default=str(REPO / "viewer_data/demo"),
                    help="dataset directory holding manifest.json (default viewer_data/demo)")
    args = ap.parse_args()

    data_dir = Path(args.dataset).resolve()
    manifest_path = data_dir / "manifest.json"
    if not manifest_path.exists():
        sys.exit(f"[render] manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tpl = TEMPLATE.read_text(encoding="utf-8")
    raw = NIIVUE_JS.read_text(encoding="utf-8")
    # strip ESM export block + sourcemap comment so the bundle runs as a classic <script>
    raw = re.sub(r"^export\s*\{[^}]*\};?\s*$", "", raw, flags=re.S | re.M)
    raw = re.sub(r"//# sourceMappingURL=[^\n]*", "", raw)
    html = tpl.replace(
        "__MANIFEST_JSON__", json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
    )
    html = html.replace("/*__NIIVUE_BUNDLE__*/", raw)
    out = data_dir / "index.html"
    out.write_text(html, encoding="utf-8")
    n_arms = len(manifest.get("arms", []))
    print(f"[render] {out} ({out.stat().st_size / 1e6:.2f} MB), "
          f"{manifest.get('n_cases', len(manifest.get('cases', [])))} cases x {n_arms} arms")


if __name__ == "__main__":
    main()
