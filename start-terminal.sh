#!/bin/sh
# CalHarness in the terminal.
exec sh "$(dirname "$0")/bin/calharness" tui "$@"
