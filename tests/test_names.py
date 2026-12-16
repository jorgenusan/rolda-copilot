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


@pytest.mark.parametrize(
    ("written", "hidden"),
    [
        ("Ana María Prieto López", "E1"),
        ("Ana Prieto y Ana María", "E1 y E1"),
        ("Ana Vega López", "E2 López"),
        ("Ana", "E1 or E2"),
        ("¿Está clara la nota?", "¿Está clara la nota?"),
        ("Clara y clara fuentes", "E3 y E3"),
        ("¿Y tomás? No tomas nada.", "¿Y E4? No tomas nada."),
    ],
)
def test_long_names_and_ordinary_words(written: str, hidden: str) -> None:
    """Spanish names have up to four words, and people use any of them after the first."""
    team = Names({"E1": "Ana María Prieto López", "E2": "Ana Vega", "E3": "Clara Fuentes", "E4": "Tomás Gil"})
    assert team.hide(written) == hidden


@pytest.mark.parametrize(
    ("written", "hidden"),
    [
        ("¿Cuánto trabajó Marcos Díaz?", "¿Cuánto trabajó Marcos Díaz?"),
        ("Es Marcos Díaz, no Marcos Rey.", "Es Marcos Díaz, no E1."),
        ("¿Y Marcos Rey Díaz? ¿Y Marcos?", "¿Y E1 Díaz? ¿Y E1?"),
        ("HORAS DE MARCOS EN NOVIEMBRE", "HORAS DE E1 EN NOVIEMBRE"),
        ("Did Marcos Monday's shift? Was Marcos I think late?", "Did E1 Monday's shift? Was E1 I think late?"),
    ],
)
def test_the_surname_of_somebody_else_is_another_person(written: str, hidden: str) -> None:
    """The agent once answered about Marcos Rey to whoever asked about Marcos Díaz, even after being corrected."""
    assert Names({"E1": "Marcos Rey"}).hide(written) == hidden


def test_outsiders_are_hidden_but_nothing_is_learnt_about_them() -> None:
    """Asking about Emilio does not bring out his surname. Someone on the team goes before an outsider."""
    team = Names({"E1": "Ana Prieto"}, outsiders=["Emilio Quintana", "Ana Robles"])
    hidden = team.hide("¿Y Emilio? ¿Y Emilio Quintana? ¿Y Ana? ¿Y Ana Robles?")
    assert hidden == "¿Y N1? ¿Y N2? ¿Y E1? ¿Y N3?"
    assert team.show(hidden) == "¿Y Emilio? ¿Y Emilio Quintana? ¿Y Ana Prieto? ¿Y Ana Robles?"


def test_the_spelling_does_not_tell_that_an_outsider_exists() -> None:
    """Someone who writes "oscar" must not get "Óscar" back, nor more surnames than they wrote."""
    team = Names({"E1": "Ana Prieto"}, outsiders=["Óscar Lara", "Emilio Quintana Ruiz"])
    for written in ("¿Y oscar?", "¿Y EMILIO QUINTANA?", "¿Y hector?"):
        assert team.show(team.hide(written)) == written
    assert "scar" not in team.hide("¿Y oscar? ¿Y Óscar?")


def test_a_team_without_people_hides_nothing() -> None:
    """A new manager has nobody yet."""
    assert Names({}).hide("¿Hay alguien?") == Names({}).show("¿Hay alguien?") == "¿Hay alguien?"


def test_the_codes_of_outsiders_cannot_be_guessed() -> None:
    """Someone who writes "N1" learns nothing: the code does not exist until its name has been written."""
    team = Names({"E1": "Ana Prieto"}, outsiders=["Emilio Quintana", "Sara Molina"])
    assert team.show("Who is N1? And N2?") == "Who is N1? And N2?"
    team.hide("Emilio")
    assert team.show("N1, N2 and N3 are not on the team.") == "Emilio, N2 and N3 are not on the team."
