#!/bin/sh
# Increase bots and SSE viewers together to find where delivery and latency degrade.
# Run from the repository root against the running development stack.

exec sh "$(dirname "$0")/run-series.sh" 16:25 32:50 64:75 128:100
