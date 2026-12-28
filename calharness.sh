#!/bin/sh
# CalHarness in the terminal. "calharness.sh ask …" asks one question.
set -e
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [ ! -x "$here/.venv/bin/python" ]; then
  if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    echo "CalHarness needs Python 3.11 or newer." >&2
    exit 1
  fi
  python3 -m venv "$here/.venv"
fi
if ! cmp -s "$here/requirements.txt" "$here/.venv/installed.txt"; then
  "$here/.venv/bin/python" -m pip install --disable-pip-version-check -q -r "$here/requirements.txt" >&2
  cp "$here/requirements.txt" "$here/.venv/installed.txt"
fi
PYTHONPATH="$here${PYTHONPATH:+:$PYTHONPATH}" exec "$here/.venv/bin/python" -m tui "$@"
