#!/usr/bin/env bash
# Publish the rendered grower dashboards to https://dashboard.tillemafarms.com
#
# Usage:
#   ./scripts/publish-grower-dashboard.sh                 # publish every grower
#   ./scripts/publish-grower-dashboard.sh --dry-run       # validate and stage only
#   ./scripts/publish-grower-dashboard.sh --grower ia-grower
#
# Credentials are read from the environment, and then from
# ~/.config/my-farm-advisor/publish.env (override with DASHBOARD_ENV_FILE):
#
#   DOKPLOY_URL=https://dokploy.example.com
#   DOKPLOY_API_KEY=...
#   DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime   # optional if exported
#   DASHBOARD_HOST=dashboard.tillemafarms.com                  # optional
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
env_file="${DASHBOARD_ENV_FILE:-$HOME/.config/my-farm-advisor/publish.env}"

if [[ -f "$env_file" ]]; then
  set -a
  # shellcheck source=/dev/null
  source "$env_file"
  set +a
fi

if [[ -z "${DATA_PIPELINE_DATA_ROOT:-}" ]]; then
  echo "publish: DATA_PIPELINE_DATA_ROOT is not set." >&2
  echo "  Export it, or add it to $env_file." >&2
  exit 2
fi

src="$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"
if [[ ! -d "$src/scripts/eda/grower_dashboard" ]]; then
  echo "publish: $src has no grower_dashboard package." >&2
  echo "  Run my-farm-advisor/data-pipeline/scripts/install.sh to create the runtime." >&2
  exit 2
fi

python="${DATA_PIPELINE_VENV_DIR:-$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv}/bin/python"
if [[ ! -x "$python" ]]; then
  python="$(command -v python3)"
fi

cd "$src"
exec "$python" -m scripts.eda.grower_dashboard.publish "$@"
