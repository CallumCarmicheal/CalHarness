#!/bin/sh
# CalHarness as a command. Alone it opens the terminal, "calharness.sh serve" the page, and "calharness.sh -h" shows the rest.
# It also sets up what is missing.
set -e
here="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [ ! -x "$here/.venv/bin/python" ]; then
  if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    echo "CalHarness needs Python 3.11 or newer." >&2
    exit 1
  fi
  echo "Setting up for the first time. This takes about a minute." >&2
  python3 -m venv "$here/.venv" >&2
fi
if ! cmp -s "$here/requirements.txt" "$here/.venv/installed.txt"; then
  "$here/.venv/bin/python" -m pip install --disable-pip-version-check -q -r "$here/requirements.txt" >&2
  cp "$here/requirements.txt" "$here/.venv/installed.txt"
fi
case "$1" in start | serve | stop) terminal= ;; *) terminal=1 ;; esac
if [ "$terminal" ] && ! cmp -s "$here/requirements-tui.txt" "$here/.venv/installed-tui.txt"; then
  echo "Getting what the terminal needs, once ..." >&2
  "$here/.venv/bin/python" -m pip install --disable-pip-version-check -q -r "$here/requirements-tui.txt" >&2
  cp "$here/requirements-tui.txt" "$here/.venv/installed-tui.txt"
fi
# Draws live HTML in the terminal. Not made for every computer, so it is tried once and may be missing.
if [ "$terminal" ] && [ -f "$here/requirements-live.txt" ] && ! cmp -s "$here/requirements-live.txt" "$here/.venv/installed-live.txt"; then
  echo "Getting what draws live HTML in the terminal, once ..." >&2
  "$here/.venv/bin/python" -m pip install --disable-pip-version-check -q --only-binary :all: -r "$here/requirements-live.txt" >/dev/null 2>&1 || echo "It is not there for this computer. Such blocks stay code." >&2
  cp "$here/requirements-live.txt" "$here/.venv/installed-live.txt"
fi
# -P: not what is called "tui" in the folder at hand, which can be another CalHarness.
PYTHONPATH="$here${PYTHONPATH:+:$PYTHONPATH}" exec "$here/.venv/bin/python" -P -m tui "$@"
