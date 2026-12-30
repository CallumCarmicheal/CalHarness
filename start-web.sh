#!/bin/sh
# CalHarness in the browser. It goes on without a window: "sh bin/calharness stop" ends it.
exec sh "$(dirname "$0")/bin/calharness" serve
