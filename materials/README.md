# materials — static builder inputs (not generated)

- `assets/niivue-0.57.0/index.js` — vendored NiiVue 0.57.0 engine (same
  version as WebAPP_MR-Agent v2.3.1). The recon-compare builder **inlines**
  this into the HTML; the older parcellation builder writes a relative URL that
  resolves via the `0_Run/assets` symlink.
- `templates/report.template.html` — v1 parcellation report template.
- `templates/compare.template.html` — full reconstruction-compare template
  (parcellation Modes 1–4 + white/pial surfaces + per-vertex overlays with
  honest not-available gating).
- `roi_names.zh.json` — **single source** for Chinese anatomical ROI /
  structure display names (`{"0":"背景", …}`; ids match
  `E2E_DK_Parcellation/b_Configs/label_map.json` targets 0–100 plus viz-only
  101/102). Baked into both templates at build time at the
  `/*__ROI_ZH__*/{}` marker. English names stay the canonical `label_map.json`
  values embedded in each report's manifest. Subject/sample IDs are NOT in this
  map and are never translated.
