#!/bin/sh
# Repeat the 4- and 8-bot steps with 25 viewers and capture app CPU and sender metrics.
# Requires the Kafka stack with Prometheus. Run alongside watch-kafka-outbox.sh.

experiment_dir=$(dirname "$0")
status=0
sh "$experiment_dir/kafka-outbox-capacity.sh" 4 8 || status=$?

# Allow a final Prometheus scrape after the outbox drains.
sleep 5
log_file="load/experiments/kafka-outbox-metrics-$(date -u '+%Y%m%dT%H%M%SZ')-$$.log"
printf 'Saving Prometheus samples to %s\n' "$log_file"
docker exec -i kotiki-app-1 python - --minutes 5 \
    '{job="kotiki",__name__=~"up|process_cpu_seconds_total|kotiki_kafka_outbox_phase_seconds_(bucket|sum|count)"}' \
    < load/prometheus.py > "$log_file" || exit "$?"
exit "$status"
