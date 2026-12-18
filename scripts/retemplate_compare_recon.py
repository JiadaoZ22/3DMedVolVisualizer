#!/usr/bin/env python3
"""
retemplate_compare_recon.py — rebuild a self-contained recon-compare HTML from
the CURRENT template without the raw /tmp staging data.

Why this exists
---------------
build_compare_recon.py assembles the per-case manifest from raw NIfTI/FreeSurfer
files staged under /tmp/viz_compare (a scratch dir that can be cleared). The
generated compare_dev.html is fully self-contained: it embeds that entire
manifest (base64 volumes/meshes/scalars + every KPI) and the inlined NiiVue
bundle. So an existing report can be re-rendered against an updated template by
transplanting its embedded manifest verbatim — payloads and KPIs are preserved
exactly (no recomputation), only the HTML/JS/CSS shell changes.

Usage
-----
    python3 retemplate_compare_recon.py \
        --in  0_Run/<run>/compare_dev.html \
        --out 0_Run/<run>/compare_dev.html

The niivue bundle is re-inlined from materials/assets with the same transform
build_compare_recon.inline_niivue uses. A .bak copy of --in is written first.
This does NOT verify metric correctness; run verify_compare_recon.py afterward
(the embedded values are unchanged, so it should still pass).
"""
from __future__ import annotations
import argparse, json, re, shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEMPLATE = ROOT / "materials" / "templates" / "compare.template.html"
NIIVUE_JS = ROOT / "materials" / "assets" / "niivue-0.57.0" / "index.js"
ROI_ZH_JSON = ROOT / "materials" / "roi_names.zh.json"

MAN_RE = re.compile(
    r'(<script id="manifest" type="application/json">)(.*?)(</script>)', re.S)


def extract_manifest(html: str) -> str:
    m = MAN_RE.search(html)
    if not m:
        raise SystemExit("error: no embedded <script id=manifest> found in --in; "
                         "is it a built self-contained compare report?")
    raw = m.group(2)
    # validate it really is the JSON manifest (also normalises nothing — the
    # exact string is transplanted so byte-level payloads are preserved).
    json.loads(raw)
    return raw


def inline_niivue(template: str) -> str:
    raw = NIIVUE_JS.read_text(encoding="utf-8")
    raw = re.sub(r"^export\s*\{[^}]*\};?\s*$", "", raw, flags=re.S | re.M)
    raw = re.sub(r"//# sourceMappingURL=[^\n]*", "", raw)
    return template.replace("/*__NIIVUE_BUNDLE__*/", raw)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True, help="existing built compare HTML")
    ap.add_argument("--out", required=True, help="output path (may equal --in)")
    args = ap.parse_args()

    inp, out = Path(args.inp), Path(args.out)
    old_html = inp.read_text(encoding="utf-8")
    manifest_json = extract_manifest(old_html)

    tpl = TEMPLATE.read_text(encoding="utf-8")
    if "__MANIFEST_JSON__" not in tpl:
        raise SystemExit("error: template has no __MANIFEST_JSON__ placeholder")
    html = tpl.replace("__MANIFEST_JSON__", manifest_json)
    if "/*__ROI_ZH__*/{}" in html:
        zh = json.loads(ROI_ZH_JSON.read_text(encoding="utf-8"))
        html = html.replace("/*__ROI_ZH__*/{}",
                            json.dumps(zh, ensure_ascii=False, separators=(",", ":")))
    html = inline_niivue(html)

    out.parent.mkdir(parents=True, exist_ok=True)
    if inp.resolve() == out.resolve():
        shutil.copy2(inp, inp.with_suffix(".html.bak"))
    tmp = out.with_suffix(".html.tmp")
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(out)
    print(f"[retemplated] {out}  {out.stat().st_size/1e6:.1f} MB "
          f"(manifest transplanted verbatim from {inp.name})")


if __name__ == "__main__":
    main()
