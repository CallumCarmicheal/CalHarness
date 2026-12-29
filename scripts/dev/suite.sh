#!/bin/bash
# The whole test suite in 11 parts at once, 6 to 10 minutes. Run it in the background, and change nothing in server, plugins, tests or web/dist meanwhile.
# There must be 11 lines with "passed" and none with "failed". One that waited in vain can be the busy computer: run its file again alone.
cd "$(dirname "$0")/../.." || exit 1
MAIN="$(cd "$(git rev-parse --git-common-dir)/.." && pwd)"
PY="${PY:-$MAIN/.venv-dev/Scripts/python}"
OUT=test-output/suite; mkdir -p $OUT; rm -f $OUT/part*.txt
i=0; for f in $(ls -S tests/test_browser*.py); do g=$((i%6)); eval "G$g=\"\$G$g $f\""; i=$((i+1)); done
i=0; for f in $(ls -S tests/test_*.py | grep -v browser); do g=$((6+i%5)); eval "G$g=\"\$G$g $f\""; i=$((i+1)); done
for g in 0 1 2 3 4 5 6 7 8 9 10; do v="G$g"; "$PY" -m pytest -q -p no:cacheprovider ${!v} > $OUT/part$g.txt 2>&1 & done; wait
for g in 0 1 2 3 4 5 6 7 8 9 10; do grep -h "^FAILED\|^ERROR\|^E  \| passed\| failed" $OUT/part$g.txt | cut -c1-220; done
