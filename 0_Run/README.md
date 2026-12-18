# 0_Run — dated running records (generated HTML outputs)

One subfolder per build/run, named `YYYYMMDD_<report-family>_<tag>/`, each
holding the generated `.html`. These are **outputs/data**, not source, and are
git-ignored (see `../.gitignore`).

## Compatibility symlink

`0_Run/assets` → `../materials/assets`

The v1 parcellation reports (`build_report.py`) reference the NiiVue engine
with a **baked relative URL** `../assets/niivue-0.57.0/index.js`. Because every
run folder sits exactly one level below `0_Run/`, that relative URL resolves
through this symlink to the vendored engine in `materials/assets/` — so the
existing artifacts work unchanged after the reorganization. The newer
reconstruction-compare reports are fully self-contained (engine inlined) and do
not need it.

Do not nest run folders deeper than one level or the baked link breaks.
