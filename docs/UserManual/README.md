# E2E DK Compare Visualizer — User Manual

`index.html` is a self-contained, offline-capable illustrated user manual for the
recon-compare report (Modes 1–4, white/pial surfaces, per-vertex overlays, linked
side-by-side, voxel disagreement, EN/中文). It uses only inline CSS and the 23
PNG figures in `assets/shots/` — no network/CDN resources. **Section 14** is a
bilingual scope/positioning summary — current limitations vs FreeSurfer, the
measured performance scores (ASSD/HD95/thickness/Dice), hardware and time cost,
and a brief FastSurfer comparison; the glossary/reference now sit in **Section 15
(Appendix)**.

## Language (EN / 中文)

A fixed **🌐 button at the top-right** switches the whole manual between English
and Chinese (headings, steps, tables, glossary, **all FAQ questions and answers**,
and every figure caption). The choice is remembered in the browser
(`localStorage`, key `manualLang`). Scientific tokens (Dice, ASSD, HD95, mm,
`aparc+aseg`, FreeSurfer), filenames, figure numbers, and case ids stay canonical
in both languages; the product screenshots themselves are not re-rendered.
English is the default and the manual is fully readable with JavaScript disabled
(the toggle and the click-to-zoom viewer are progressive enhancements; its
~50 KB dictionary is embedded, no fetches).

## View it

Serve the Visualizer folder over HTTP (the reports themselves do not run over
`file://`); the manual opens either way:

- Over the running service:
  `http://127.0.0.1:8077/docs/UserManual/index.html`
- Or directly: open `index.html` in a browser (works offline; images are local).
- **Click any figure to enlarge it** in a focused lightbox (click the backdrop or
  the ✕, or press `Esc`, to close); print to PDF from the browser — a print
  stylesheet hides the navigation column and the lightbox.

See `../START_SERVICE.md` for starting the HTTP server (and Tailscale access).

## Figures

`assets/shots/*.png` (23) are real screenshots of
`0_Run/20260914_recon-compare_cand2/compare_dev.html`, captured at a 1600×1000
viewport (initial set 2026-09-14; state-corrected surface/slice/MPR/FS-only
frames re-captured 2026-09-15 so each shot matches its caption — visible
checkbox/overlay/view state included). Per-case numbers shown in the manual (e.g.
mismatch %, thickness, legend ranges) belong to that pictured case and are
labeled as such; they are not product specifications.

*Documentation artefact — the Visualizer and this manual are analysis tools, not a
clinical report or medical device.*
