# 0023. Place cats directly on the canvas

## Status

Accepted

## Date

2026-12-09

## Context

Players choose a color before placing a cat. Selecting a cell and then
moving to a separate button adds a second action to every pointer placement.
Keyboard players need to move across cells before committing a move.

## Decision

A click or tap on a cell places a cat of the selected color. With the canvas
focused, the arrow keys select a cell and Enter places the cat there.

## Alternatives considered

- A separate Place cat button gives players a chance to reconsider the cell,
  but requires an extra action for every move.

## Consequences

A pointer user can claim an occupied cell with a single click. An accidental
click can therefore replace its occupant. Keyboard users can inspect multiple
cells with the arrow keys before placing a cat.
