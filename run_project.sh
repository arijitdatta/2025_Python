#!/bin/sh
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

if [ "$#" -lt 1 ]; then
    echo "Usage: $0 <project-directory> [python arguments...]" >&2
    echo "Example: $0 happychat story_vault_app.py" >&2
    exit 2
fi

PROJECT_NAME=$1
shift

if ! PROJECT_DIR=$(CDPATH= cd -- "$ROOT_DIR/$PROJECT_NAME" 2>/dev/null && pwd); then
    echo "Project directory not found: $PROJECT_NAME" >&2
    exit 2
fi

case "$PROJECT_DIR/" in
    "$ROOT_DIR/"*) ;;
    *)
        echo "Project directory must be inside $ROOT_DIR" >&2
        exit 2
        ;;
esac

REQUIREMENTS_FILE="$PROJECT_DIR/requirements.txt"
if [ ! -f "$REQUIREMENTS_FILE" ]; then
    echo "No requirements.txt found for project: $PROJECT_NAME" >&2
    exit 2
fi

PYTHON="$ROOT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON" ]; then
    if ! command -v python3.14 >/dev/null 2>&1; then
        echo "Python 3.14 is required to create the shared environment." >&2
        exit 1
    fi
    python3.14 -m venv "$ROOT_DIR/.venv"
    PYTHON="$ROOT_DIR/.venv/bin/python"
fi

if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 14))'; then
    echo "The shared .venv must use Python 3.14 or newer." >&2
    echo "Recreate it with: python3.14 -m venv --clear .venv" >&2
    exit 1
fi

"$PYTHON" -m pip install -r "$REQUIREMENTS_FILE"

if [ "$#" -gt 0 ]; then
    cd "$PROJECT_DIR"
    exec "$PYTHON" "$@"
fi
