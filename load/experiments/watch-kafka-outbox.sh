#!/bin/sh
# Sample queued Kafka placements and the age of the oldest one every two seconds.
# Run alongside a load experiment in the standard local Kotiki Compose stack.
# Samples appear in the terminal and in a separate Git-ignored log for each run.
# Use --wait-empty to check that the outbox drains before a new load step.

sample_outbox() {
    {
        cat <<'SQL'
SELECT format(
    '%s pending_events=%s oldest_pending_seconds=%s',
    to_char(statement_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    count(*),
    coalesce(round(extract(epoch FROM statement_timestamp() -
        min((payload ->> 'occurred_at')::timestamptz)), 2)::text, '-')
)
FROM kafka_outbox
WHERE topic = 'cat.placed';
SQL
        if [ "$1" = watch ]; then
            printf '%s\n' '\watch 2'
        fi
    } | docker exec -i kotiki-db-1 sh -ec '
        exec psql -X -w -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"
    '
}

if [ "${1-}" = --wait-empty ]; then
    attempts=0
    while [ "$attempts" -lt 60 ]; do
        sample=$(sample_outbox once) || exit "$?"
        case $sample in
            *' pending_events=0 '*) printf '%s\n' "$sample"; exit 0 ;;
        esac
        if [ "$attempts" -eq 0 ]; then
            printf 'Waiting for Kafka outbox to empty (%s)\n' "$sample"
        fi
        attempts=$((attempts + 1))
        sleep 2
    done
    printf 'Kafka outbox did not empty (%s)\n' "$sample" >&2
    exit 1
fi

if [ "$#" -ne 0 ]; then
    printf '%s\n' 'Usage: watch-kafka-outbox.sh [--wait-empty]' >&2
    exit 2
fi

log_file="load/experiments/kafka-outbox-$(date -u '+%Y%m%dT%H%M%SZ')-$$.log"
: > "$log_file" || exit 1
printf 'Saving Kafka outbox samples to %s\n' "$log_file"

# Pass the Docker exit status separately from the output copied by tee.
exec 4>&1
docker_status=$(
    exec 3>&1
    {
        sample_outbox watch 2>&1
        printf '%s\n' "$?" >&3
    } | tee -a "$log_file" >&4
) || exit "$?"
exit "${docker_status:-1}"
