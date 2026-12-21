FROM golang:1.26.12-bookworm AS build

WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY *.go ./
RUN CGO_ENABLED=0 go build -mod=readonly -trimpath -o /metering-bridge .

FROM scratch
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/
COPY --from=build /metering-bridge /metering-bridge
USER 65532:65532
ENTRYPOINT ["/metering-bridge"]
