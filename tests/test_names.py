"""Names never reach the model, and come back in the answer."""

import pytest

from copilot.names import Names

TEAM = Names({"E1": "Ana Prieto", "E2": "Iván Robles", "E10": "Mariana Sol", "E11": "Ana Vega"})


@pytest.mark.parametrize(
    ("written", "hidden"),
    [
        ("¿Cuándo salió Iván?", "¿Cuándo salió E2?"),
        ("horas de ivan robles", "horas de E2"),
        ("IVÁN y Mariana", "E2 y E10"),
        ("Ana Prieto's hours", "E1's hours"),
        ("Iván", "E2"),
        ("¿Y Ana?", "¿Y E1 or E11?"),
        ("¿Y Roberto?", "¿Y Roberto?"),
    ],
)
def test_names_become_codes(written: str, hidden: str) -> None:
    """Case, accents and first names on their own do not matter. A shared first name becomes every code."""
    assert TEAM.hide(written) == hidden


def test_codes_become_names_without_mixing_e1_and_e10() -> None:
    """A code is only replaced whole."""
    assert TEAM.show("E1, E10 y E2. E99 no.") == "Ana Prieto, Mariana Sol y Iván Robles. E99 no."
