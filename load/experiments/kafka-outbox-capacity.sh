#!/bin/sh
# Find where the Kafka outbox starts to accumulate with 25 SSE viewers.
# Start each step with an empty outbox so pending events cannot carry over.
# Optionally pass the bot counts to repeat selected steps.

experiment_dir=$(dirname "$0")
if [ "$#" -eq 0 ]; then
    set -- 2 4 8 12 16
fi
status=0
for players do
    sh "$experiment_dir/watch-kafka-outbox.sh" --wait-empty || exit "$?"
    LOAD_TRANSPORT=kafka sh "$experiment_dir/run-series.sh" "$players:25" || status=$?
done
sh "$experiment_dir/watch-kafka-outbox.sh" --wait-empty || exit "$?"
exit "$status"
