#!/bin/bash
set -euo pipefail
umask 077

mode="${1:---preflight}"
[ "$mode" = "--preflight" ] || [ "$mode" = "--prepare" ] || {
  printf '%s\n' 'Usage: bootstrap-macos.sh [--preflight | --prepare]' >&2
  exit 2
}
[ "$(uname -s)" = "Darwin" ] && [ "$(uname -m)" = "x86_64" ] || {
  printf '%s\n' 'Expected native Intel macOS.' >&2; exit 1;
}
os="$(sw_vers -productVersion)"
[ "${os%%.*}" = "15" ] || { printf '%s\n' 'Expected macOS Sequoia 15.x.' >&2; exit 1; }
model="$(sysctl -n hw.model)"
[ "$model" = "MacBookAir9,1" ] || { printf 'Unexpected model: %s\n' "$model" >&2; exit 1; }
memory="$(sysctl -n hw.memsize)"
[ "$memory" -ge 8589934592 ] || { printf '%s\n' 'Expected at least 8 GiB RAM.' >&2; exit 1; }

repo="$(cd "$(dirname "$0")/../.." && pwd -P)"
state="$HOME/Library/Application Support/Alvearium Handoff"
python="$(command -v python3)" || { printf '%s\n' 'Install a native Intel Python 3.11–3.13 first.' >&2; exit 1; }
"$python" -c 'import platform,sys,sqlite3; assert (3,11) <= sys.version_info[:2] <= (3,13) and platform.machine()=="x86_64"; print("Python and SQLite:",sys.version.split()[0],sqlite3.sqlite_version)'
git --version
printf 'Model: %s; macOS: %s; RAM bytes: %s\n' "$model" "$os" "$memory"
for agent in hermes codex; do
  if command -v "$agent" >/dev/null 2>&1; then "$agent" --version; else printf '%s missing; install separately from the official distribution.\n' "$agent"; fi
done
[ "$mode" = "--prepare" ] || exit 0

mkdir -p "$state" "$state/source" "$state/exchange" "$state/logs"
chmod 700 "$state" "$state/source" "$state/exchange" "$state/logs"
pin() {
  local name="$1" revision="$2" target="$state/source/$1"
  if [ ! -e "$target" ]; then
    git clone --no-checkout "https://github.com/DerekWiner/$name.git" "$target"
    git -C "$target" checkout --detach "$revision"
  fi
  [ "$(git -C "$target" rev-parse HEAD)" = "$revision" ] &&
    [ -z "$(git -C "$target" status --porcelain)" ] || {
    printf 'Pinned checkout differs: %s\n' "$target" >&2
    exit 1
  }
}
pin rea-core 03ebef70fe8f84a98d04a8c7d9b146f38c794bd1
pin rea-orchestrator 1629ea583c933c282504a671c7504687702b08f2
[ -x "$state/venv/bin/python" ] || "$python" -m venv "$state/venv"
"$state/venv/bin/python" -m pip install "$state/source/rea-core" "$state/source/rea-orchestrator"
(cd "$repo" && "$state/venv/bin/python" -B -m unittest handoff.test_exchange -v)
printf '%s\n' 'Local harness prepared. No service, agent invocation or provider configuration was started.'
