#!/usr/bin/env bash
# macOS launcher for the local Kling workflow commands.
# Date: 2026-12-09

set -eu

usage() {
    cat <<'USAGE'
Usage: run-macos.sh <mode> [arguments...]

Modes:
  workflow    Run kling_workflow.cli
  minimax     Run kling_workflow.minimax_cli
  omni        Run kling_workflow.omni_bridge
  muse        Run kling_workflow.muse_bridge
  model-test  Run kling_workflow.model_test_cli

Use run-macos.sh <mode> --help for the selected command's help.
USAGE
}

die() {
    echo "run-macos.sh: $*" >&2
    exit 1
}

if [ "$#" -eq 0 ]; then
    usage >&2
    exit 2
fi

case "$1" in
    -h|--help)
        [ "$#" -eq 1 ] || {
            usage >&2
            die "help does not accept additional arguments"
        }
        usage
        exit 0
        ;;
    workflow)
        MODULE=kling_workflow.cli
        ;;
    minimax)
        MODULE=kling_workflow.minimax_cli
        ;;
    omni)
        MODULE=kling_workflow.omni_bridge
        ;;
    muse)
        MODULE=kling_workflow.muse_bridge
        ;;
    model-test)
        MODULE=kling_workflow.model_test_cli
        ;;
    *)
        usage >&2
        die "unknown mode: $1"
        ;;
esac
shift

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname "${BASH_SOURCE[0]}")" && pwd -P) ||
    die "cannot resolve the launcher directory"
PROJECT_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd -P) ||
    die "cannot resolve the project root"
PROJECT_PYTHON="$PROJECT_ROOT/.venv/bin/python"

[ -x "$PROJECT_PYTHON" ] || die \
    "project Python is unavailable: $PROJECT_PYTHON (run install-macos.sh first)"

if ! "$PROJECT_PYTHON" -c \
    'import sys; sys.exit(sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12))' \
    >/dev/null 2>&1; then
    die "project Python must be native CPython 3.12: $PROJECT_PYTHON"
fi

cd "$PROJECT_ROOT" || die "cannot change directory to project root: $PROJECT_ROOT"
export KLING_WORKFLOW_PROJECT_ROOT="$PROJECT_ROOT"
export MUSE_BRIDGE_PROJECT_ROOT="$PROJECT_ROOT"

exec "$PROJECT_PYTHON" -m "$MODULE" "$@"
