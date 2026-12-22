#!/bin/sh
# Verify the observed 100-stream limit and reporting of a partial SSE refusal.
# Run from the repository root against the running development stack.

exec sh "$(dirname "$0")/run-series.sh" 2:100 2:101
