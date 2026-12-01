#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo"
# The desktop session test runs the public UI in a disposable KVM guest.
result=$(nix --extra-experimental-features 'nix-command flakes' build \
  --no-link --print-out-paths .#readme-screenshots)
screens=(homescreen watch services)
for screen in "${screens[@]}"; do
  test -s "$result/$screen.png" || { echo "Missing screenshot: $screen" >&2; exit 1; }
done
mkdir -p .github/screenshots
for screen in "${screens[@]}"; do
  install -m 0644 "$result/$screen.png" ".github/screenshots/$screen.png"
done
