#!/bin/sh
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    echo "CalHarness needs Python 3.11 or newer." >&2
    exit 1
  fi
  python3 -m venv .venv
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
  .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
  cp requirements.txt .venv/installed.txt
fi
# Not in a release, which has the page in it. The restart in the app does not come by here.
if [ -d web/src ]; then
  .venv/bin/python scripts/build_page.py
fi
exec .venv/bin/python -m server --open
