#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
viewer_dir="$project_root/.runtime/g1-pose-viewer"
upstream_commit=e93612f1cae297306de9ad29cb315c92e963e104

if [[ $# -gt 1 || ( $# -eq 1 && "${1:-}" != --prepare-only ) ]]; then
  echo "Usage: bash scripts/setup_pose_viewer.sh [--prepare-only]" >&2
  exit 2
fi

if [[ ! -d "$viewer_dir" ]]; then
  if [[ -s "$HOME/.nvm/nvm.sh" ]]; then
    . "$HOME/.nvm/nvm.sh"
  fi
  for tool in git npm python3; do
    if ! command -v "$tool" >/dev/null; then
      echo "Required command not found: $tool" >&2
      exit 1
    fi
  done
  mkdir -p "$project_root/.runtime"
  staging_dir="$(mktemp -d "$project_root/.runtime/g1-pose-install.XXXXXX")"
  git -C "$staging_dir" init --quiet
  git -C "$staging_dir" fetch --depth=1 https://github.com/dsc-labs/Mujoco_web.git "$upstream_commit"
  git -C "$staging_dir" checkout --detach --quiet FETCH_HEAD
  git -C "$staging_dir" apply "$project_root/simulator/g1-pose-viewer.patch"
  cp -- "$project_root/simulator/recover-pose.js" "$staging_dir/src/recover-pose.js"
  (
    cd "$staging_dir"
    npm install --no-save --no-package-lock --ignore-scripts --no-audit --no-fund three@0.180.0 mujoco-js@0.0.7
  )
  mv -T -- "$staging_dir" "$viewer_dir"
fi

if [[ ! -f "$viewer_dir/run_server.py" || ! -f "$viewer_dir/node_modules/mujoco-js/dist/mujoco_wasm.js" ]]; then
  echo "Pose Viewer installation is incomplete: $viewer_dir" >&2
  exit 1
fi

if [[ "${1:-}" == --prepare-only ]]; then
  printf 'Pose Viewer ready in %s\n' "$viewer_dir"
  exit 0
fi

cd "$viewer_dir"
exec python3 -u run_server.py
