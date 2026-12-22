#!/bin/sh
# Run each bots:viewers pair for 30 seconds against the selected transport.
# Continue after failed steps so their results can be compared with the rest.

case ${LOAD_TRANSPORT:-auto} in
    auto) target=load-game ;;
    http) target=load-game-http ;;
    kafka) target=load-game-kafka ;;
    *) printf '%s\n' 'LOAD_TRANSPORT must be auto, http, or kafka.' >&2; exit 2 ;;
esac

status=0
for step do
    players=${step%:*}
    viewers=${step#*:}
    printf '\n[%s] %s bots, %s requested SSE viewers\n' \
        "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$players" "$viewers"
    make -s "$target" BOT_PLAYERS="$players" VIEWERS="$viewers" BOT_SECONDS=30 || status=$?
    printf '[%s] Step finished\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
done
exit "$status"
