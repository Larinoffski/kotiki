FROM golang:1.27.4-bookworm AS build

RUN go install go.k6.io/xk6/cmd/xk6@v1.5.3
RUN CGO_ENABLED=0 xk6 build v2.0.0 \
    --with github.com/phymbert/xk6-sse@v0.2.0 --output /tmp/k6

FROM grafana/k6:2.0.0

COPY --from=build /tmp/k6 /usr/bin/k6
COPY hub.js /load/hub.js
