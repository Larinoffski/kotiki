# Architecture

## Context

Kotiki is a shared browser game. The first release lets players join a team,
place cats on a common board, and see changes from other browsers. The game
will later generate traffic for the Go metering service and a broadcast hub.

## Components

- FastAPI serves the browser page and the game API.
- Pydantic validates API inputs and metering events and defines API response schemas.
- PostgreSQL stores players and the latest placement in each cell.
- The browser draws the board on an HTML canvas.

## Data flow

A player joins a team and submits a placement to the API. The application
validates the move and stores it in PostgreSQL. Browsers poll the field snapshot
once per second. The first round uses a board of 64 × 64 cells with one logical
pixel per cell. Both dimensions are set at startup and fixed for the round.

A later release will record placements in an outbox and send them to metering.
The broadcast hub will deliver updates over a live stream. The game API remains
responsible for field snapshots.

Decisions behind this design are recorded in [adr/](adr/).
