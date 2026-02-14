#!/usr/bin/env bash
set -euo pipefail

NO_ONBOARD=0
SOURCE="${ALLBASE_SOURCE:-}"
ALLBASE_HOME="${ALLBASE_HOME:-$HOME/.allbase}"
BIN_DIR="${ALLBASE_BIN_DIR:-$HOME/.local/bin}"
REPO_URL="${ALLBASE_REPO_URL:-}"

usage() {
  cat <<'EOF'
Allbase installer

Usage:
  install.sh [--no-onboard] [--source <path-or-git-url>] [--home <path>] [--bin-dir <path>]

Options:
  --no-onboard       Skip running `allbase init --quick` after install
  --source <value>   Local source directory or git URL to install from
  --home <path>      Installation home directory (default: ~/.allbase)
  --bin-dir <path>   Wrapper install directory (default: ~/.local/bin)
  -h, --help         Show this help
EOF
}

log() {
  printf '[allbase-install] %s\n' "$*"
}

warn() {
  printf '[allbase-install] WARN: %s\n' "$*" >&2
}

die() {
  printf '[allbase-install] ERROR: %s\n' "$*" >&2
  exit 1
}

require_cmd() {
  local cmd="$1"
  command -v "$cmd" >/dev/null 2>&1 || die "Missing required command: $cmd"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-onboard)
      NO_ONBOARD=1
      shift
      ;;
    --source)
      [[ $# -ge 2 ]] || die "--source requires a value"
      SOURCE="$2"
      shift 2
      ;;
    --home)
      [[ $# -ge 2 ]] || die "--home requires a value"
      ALLBASE_HOME="$2"
      shift 2
      ;;
    --bin-dir)
      [[ $# -ge 2 ]] || die "--bin-dir requires a value"
      BIN_DIR="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "Unknown argument: $1"
      ;;
  esac
done

require_cmd python3

if ! command -v docker >/dev/null 2>&1; then
  warn "Docker was not found in PATH."
  warn "Install Docker Desktop/Engine before running full Allbase workflows."
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -z "$SOURCE" && -f "$SCRIPT_DIR/pyproject.toml" && -d "$SCRIPT_DIR/allbase" ]]; then
  SOURCE="$SCRIPT_DIR"
fi
if [[ -z "$SOURCE" && -n "$REPO_URL" ]]; then
  SOURCE="$REPO_URL"
fi
[[ -n "$SOURCE" ]] || die "No install source found. Use --source or set ALLBASE_REPO_URL."

TMP_DIR=""
cleanup() {
  if [[ -n "$TMP_DIR" && -d "$TMP_DIR" ]]; then
    rm -rf "$TMP_DIR"
  fi
}
trap cleanup EXIT

SOURCE_DIR="$SOURCE"
if [[ ! -d "$SOURCE_DIR" ]]; then
  if [[ "$SOURCE" =~ ^git\+ ]]; then
    SOURCE="${SOURCE#git+}"
  fi
  require_cmd git
  TMP_DIR="$(mktemp -d -t allbase-install-XXXXXX)"
  log "Cloning source from $SOURCE"
  git clone --depth 1 "$SOURCE" "$TMP_DIR/src" >/dev/null
  SOURCE_DIR="$TMP_DIR/src"
fi

[[ -f "$SOURCE_DIR/pyproject.toml" ]] || die "Invalid source, missing pyproject.toml: $SOURCE_DIR"

mkdir -p "$ALLBASE_HOME" "$BIN_DIR" "$ALLBASE_HOME/docker" "$ALLBASE_HOME/templates" "$ALLBASE_HOME/backups"
mkdir -p "$ALLBASE_HOME/src"
log "Copying Allbase source"
rm -rf "$ALLBASE_HOME/src/allbase"
cp -R "$SOURCE_DIR/allbase" "$ALLBASE_HOME/src/allbase"

if [[ -f "$SOURCE_DIR/docker/docker-compose.safe.yml" ]]; then
  cp "$SOURCE_DIR/docker/docker-compose.safe.yml" "$ALLBASE_HOME/docker/docker-compose.safe.yml"
fi
if [[ -f "$SOURCE_DIR/templates/config.v1.yaml" ]]; then
  cp "$SOURCE_DIR/templates/config.v1.yaml" "$ALLBASE_HOME/templates/config.v1.yaml"
fi

WRAPPER_PATH="$BIN_DIR/allbase"
cat > "$WRAPPER_PATH" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export ALLBASE_HOME="\${ALLBASE_HOME:-$ALLBASE_HOME}"
export ALLBASE_CONFIG_PATH="\${ALLBASE_CONFIG_PATH:-$ALLBASE_HOME/config.yaml}"
export ALLBASE_COMPOSE_FILE="\${ALLBASE_COMPOSE_FILE:-$ALLBASE_HOME/docker/docker-compose.safe.yml}"
export ALLBASE_TEMPLATE_PATH="\${ALLBASE_TEMPLATE_PATH:-$ALLBASE_HOME/templates/config.v1.yaml}"
export ALLBASE_BACKUPS_DIR="\${ALLBASE_BACKUPS_DIR:-$ALLBASE_HOME/backups}"
export ALLBASE_WORKSPACE_PATH="\${ALLBASE_WORKSPACE_PATH:-\$HOME/allbase-workspace}"
export PYTHONPATH="$ALLBASE_HOME/src:\${PYTHONPATH:-}"
cd "$ALLBASE_HOME/src"
exec python3 -m allbase "\$@"
EOF
chmod +x "$WRAPPER_PATH"

if [[ "$NO_ONBOARD" -eq 0 ]]; then
  log "Running onboarding"
  "$WRAPPER_PATH" init --quick
  "$WRAPPER_PATH" doctor || true
fi

log "Install complete."
log "Binary: $WRAPPER_PATH"
log "Next: allbase up && allbase onboard && allbase status"

if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
  warn "$BIN_DIR is not currently in PATH."
  warn "Add this line to your shell profile:"
  warn "  export PATH=\"$BIN_DIR:\$PATH\""
fi

log "Try: allbase --help"
