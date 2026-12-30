#!/bin/sh
# The server of CalHarness in this window, with what it says. Closing the window ends it.
exec sh "$(dirname "$0")/bin/calharness" serve
