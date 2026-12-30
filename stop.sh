#!/bin/sh
# Stops the CalHarness of this folder. One that was started from another folder goes on.
if [ ! -d "$(dirname "$0")/.venv" ]; then
    echo "CalHarness is not running. It was never started from this folder."
    exit 0
fi
exec sh "$(dirname "$0")/bin/calharness" stop "$@"
