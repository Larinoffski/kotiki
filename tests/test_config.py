import pytest

from kotiki.config import BoardSettings


def test_board_settings_default_to_first_release_dimensions() -> None:
    settings = BoardSettings.from_environment({})

    assert settings.board_size == 64
    assert settings.cell_pixels == 1


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({"BOARD_SIZE": "32", "CELL_PIXELS": "4"}, (32, 4)),
        ({"BOARD_SIZE": "0"}, None),
        ({"CELL_PIXELS": "-1"}, None),
        ({"BOARD_SIZE": "wide"}, None),
    ],
)
def test_board_settings_parse_and_validate_values(
    environment: dict[str, str], expected: tuple[int, int] | None
) -> None:
    if expected is None:
        with pytest.raises(ValueError):
            BoardSettings.from_environment(environment)
        return

    settings = BoardSettings.from_environment(environment)

    assert (settings.board_size, settings.cell_pixels) == expected
