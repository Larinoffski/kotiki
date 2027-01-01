"""Validated application settings."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self


@dataclass(frozen=True, slots=True)
class BoardSettings:
    """Board dimensions fixed for the lifetime of an application process."""

    board_size: int = 64
    cell_pixels: int = 1

    def __post_init__(self) -> None:
        if self.board_size < 1:
            raise ValueError("BOARD_SIZE must be a positive integer")
        if self.cell_pixels < 1:
            raise ValueError("CELL_PIXELS must be a positive integer")

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> Self:
        """Read board dimensions from an environment mapping."""
        try:
            board_size = int(environment.get("BOARD_SIZE", "64"))
            cell_pixels = int(environment.get("CELL_PIXELS", "1"))
        except ValueError as error:
            raise ValueError("Board dimensions must be integers") from error

        return cls(board_size=board_size, cell_pixels=cell_pixels)
