#!/bin/sh
# Measure how more SSE viewers affect snapshot and placement latency with two bots.
# Run from the repository root against the running development stack.

exec sh "$(dirname "$0")/run-series.sh" 2:20 2:50 2:80 2:100
