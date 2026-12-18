#!/usr/bin/env bash
# Launch the two-pane NIfTI variant viewer.
#
#   ./run_variant_viewer.sh                 # demo dataset (synthetic phantom), port 8796
#   ./run_variant_viewer.sh <dataset-name>  # a dataset you built under viewer_data/<name>
#   ./run_variant_viewer.sh /abs/path/to/dataset [port]
#
# A dataset is a folder holding manifest.json (build_dataset.py writes it) and
# index.html (render_index.py writes it). The server serves <dataset>/index.html
# and generates ½-resolution "fast" pyramids on demand.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARG="${1:-demo}"
PORT="${2:-8796}"
PY="${PYTHON:-python3}"
[ -x "$PY" ] || PY="$(command -v python3)"

if [ -d "$ARG" ]; then
  DATASET="$(cd "$ARG" && pwd)"
  ROOT="$(dirname "$DATASET")"
else
  ROOT="$HERE/viewer_data"
  DATASET="$ROOT/$ARG"
fi
NAME="$(basename "$DATASET")"

if [ ! -f "$DATASET/manifest.json" ]; then
  if [ "$ARG" = "demo" ]; then
    echo "[variant_viewer] building the synthetic demo dataset …"
    "$PY" "$HERE/scripts/variant_viewer/make_demo.py" --out "$DATASET"
  else
    echo "[variant_viewer] $DATASET/manifest.json not found." >&2
    echo "  Build it first: python3 scripts/variant_viewer/build_dataset.py --src <volumes> --out $DATASET" >&2
    exit 1
  fi
fi

"$PY" "$HERE/scripts/variant_viewer/render_index.py" --dataset "$DATASET"
echo "[variant_viewer] open http://127.0.0.1:${PORT}/${NAME}/index.html"
exec "$PY" "$HERE/scripts/variant_viewer/viewer_server.py" --root "$ROOT" --port "$PORT"
