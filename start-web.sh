#!/bin/sh
# CalHarness in the browser. It goes on without a window: "sh calharness.sh stop" ends it.
exec sh "$(dirname "$0")/calharness.sh" serve
