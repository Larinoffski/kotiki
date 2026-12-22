#!/bin/sh
# Measure placement throughput and latency as bot count rises without SSE viewers.
# Run from the repository root against the running development stack.

exec sh "$(dirname "$0")/run-series.sh" 32:0 64:0 128:0 160:0
