# Starting the Visualizer service

The HTML reports are ES modules. Browsers block module imports (and often
`fetch`/base64 workers) when a page is opened directly from disk
(`file://…`), so the reports **must be opened over HTTP**. No build step or
framework is needed — Python's built-in static server is enough.

## 1. Serve the repository root

```bash
cd path/to/3DMedVolVisualizer
python3 -m http.server 8077 --bind 127.0.0.1
```

Serve from the **repository root**, not from inside a run folder: the older
parcellation reports import niivue through the relative path
`../assets/niivue-0.57.0/index.js`, which resolves via the
`0_Run/assets → ../materials/assets` symlink. The recon-compare report is fully
self-contained (niivue inlined) and has no such requirement, but serving the
root works for every report uniformly.

## 2. Open a report

| Report | URL |
|---|---|
| Current reconstruction compare | http://127.0.0.1:8077/0_Run/20260914_recon-compare_cand2/compare_dev.html |
| A parcellation / other run | http://127.0.0.1:8077/0_Run/`<run-folder>`/`<file>`.html |
| Directory index (browse all runs) | http://127.0.0.1:8077/0_Run/ |

Hard-refresh (`Ctrl-Shift-R`) after rebuilding to bypass the cache.

## 3. Switch language

Click the **🌐 button at the top-right** of any report to toggle the UI between
**English and 中文**. The choice is stored per browser (`localStorage` keys
`vizCompareLang` for the recon report, `vizReportLang` for parcellation
reports), so it persists across reloads. Scientific tokens — Dice, ASSD, HD95,
mm/mm³/mm⁻¹, `aparc+aseg`, anatomical names, FreeSurfer — stay in their
canonical (English) form in both languages.

## Remote access (other machines / phone)

`--bind 127.0.0.1` is local only. To reach the report from another device on
your **Tailscale** network:

```bash
python3 -m http.server 8077 --bind 0.0.0.0
# then open http://<this-host-tailscale-IP>:8077/0_Run/<run>/<file>.html
```

Get this host's Tailscale IP with `tailscale ip -4`. Traffic over Tailscale is
encrypted; avoid `--bind 0.0.0.0` on an untrusted network without a firewall.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Blank page, console `Failed to fetch module` / `CORS` | Opened via `file://`. Start the server (step 1) and use the `http://` URL. |
| 404 on `../assets/niivue-0.57.0/index.js` | You served a subfolder, or the `0_Run/assets` symlink is missing. Serve the repository root; recreate with `ln -s ../materials/assets 0_Run/assets`. |
| `OSError: [Errno 98] Address already in use` (port 8077 busy) | Use another port (`python3 -m http.server 8078 …`) or free it: `fuser -k 8077/tcp`. |
| Old text after a rebuild | Browser cache — hard-refresh (`Ctrl-Shift-R`). |
| Report very large / first load slow | Recon HTML is ~128 MB (volumes + meshes inlined). Load once; payloads are cached in-session, so switching cases/overlays does not re-decode. |
| Want to stop the server | `Ctrl-C` in the terminal, or `fuser -k 8077/tcp`. |

## One-command helper (optional)

```bash
cd path/to/3DMedVolVisualizer \
  && python3 -m http.server 8077 --bind 127.0.0.1
```
