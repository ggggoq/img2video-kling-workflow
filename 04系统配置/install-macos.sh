#!/usr/bin/env bash
# macOS installer for the local Kling workflow environment.
# Date: 2026-12-09

set -eu

usage() {
    cat <<'USAGE'
Usage: install-macos.sh [--online]

Install the checkout-local macOS Python environment.

  (default)  Install exact locked dependencies from KLING_WHEELHOUSE
             or the project-root wheelhouse/ directory, without network access.
  --online   Download dependency wheels from PyPI explicitly.
  -h, --help

Environment:
  KLING_PYTHON      Python 3.12 executable path or executable command used
                    to create .venv when it does not already exist.
  KLING_WHEELHOUSE  Offline wheelhouse path. Relative paths are resolved from
                    the project root.
USAGE
}

die() {
    echo "install-macos.sh: $*" >&2
    exit 1
}

[ "$#" -le 1 ] || die "expected at most one option; see --help"

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname "${BASH_SOURCE[0]}")" && pwd -P) ||
    die "cannot resolve the installer directory"
PROJECT_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd -P) ||
    die "cannot resolve the project root"

LOCK_FILE="$PROJECT_ROOT/requirements.lock.txt"
VENV_DIR="$PROJECT_ROOT/.venv"
PROJECT_PYTHON="$VENV_DIR/bin/python"

case "${1-}" in
    -h|--help) usage; exit 0 ;;
    --online) package_source=(--index-url https://pypi.org/simple) ;;
    "")
        wheelhouse=${KLING_WHEELHOUSE:-wheelhouse}
        case "$wheelhouse" in
            /*) ;;
            *) wheelhouse="$PROJECT_ROOT/$wheelhouse" ;;
        esac
        [ -d "$wheelhouse" ] ||
            die "offline wheelhouse not found: $wheelhouse (use --online to download)"
        package_source=(--no-index --find-links "$wheelhouse")
        ;;
    *) die "unknown option; see --help" ;;
esac

[ -f "$LOCK_FILE" ] || die "missing lock file: $LOCK_FILE"

validate_python() {
    "$1" -c 'import sys; sys.exit(sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12))' ||
        die "CPython 3.12 unavailable at $1; install it or set KLING_PYTHON before creating .venv"
}

if [ -e "$VENV_DIR" ] || [ -L "$VENV_DIR" ]; then
    [ -x "$PROJECT_PYTHON" ] ||
        die "existing .venv has no macOS Python; use a clean checkout without the old .venv"
else
    bootstrap_python=${KLING_PYTHON:-python3.12}
    validate_python "$bootstrap_python"
    "$bootstrap_python" -m venv "$VENV_DIR" || die "could not create $VENV_DIR"
fi
validate_python "$PROJECT_PYTHON"

pip=("$PROJECT_PYTHON" -m pip --disable-pip-version-check)
"${pip[@]}" install "${package_source[@]}" --only-binary=:all: \
    --requirement "$LOCK_FILE" setuptools==84.2.1 wheel==0.48.0 ||
    die "dependency installation failed; check the wheelhouse or package index"
"${pip[@]}" install --no-index --no-deps --no-build-isolation -e "$PROJECT_ROOT" ||
    die "editable project installation failed"
"${pip[@]}" check || die "pip check failed"

echo "macOS Kling workflow environment is ready: $PROJECT_PYTHON"
