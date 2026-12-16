"""The mistakes the program catches before anyone reads them."""

import pytest
from conftest import ScriptedClient, message, text

from copilot.agent import Agent
from copilot.review import language, objections
from evaluation.cases import build_cases
from fictional_company.answers import Answers
from fictional_company.models import Company
from fictional_company.team_data import FictionalTeamData


@pytest.mark.parametrize(
    ("question", "answer", "problem"),
    [
        ("Prepara el cierre.", "He dejado 14 propuestas listas.", "none recorded"),
        ("Pregúntale.", "He preparado la propuesta para preguntarle por el día sin cerrar.", "none recorded"),
        ("Ask her.", "I prepared the proposal because she did not clock out.", "none recorded"),
        ("Close November.", "Press the button to approve it.", "none recorded"),
        (
            "¿Cuánto trabajó Roberto?",
            "No está en el equipo. Dime su código y lo busco.",
            "does not know what those are",
        ),
        ("¿Por qué llega tarde E3?", "E3 has not clocked in and the data does not say why.", "writes in Spanish"),
        ("Who is late?", "E3 llega tarde y todavía no ha fichado.", "writes in English"),
        (
            "¿Quién dejó días sin cerrar?",
            "Last month (November 2026) there were 4 days left open, with no clock-out.",
            "writes in Spanish",
        ),
        (
            "¿Ha habido jornadas de más de 12 horas en Centro?",
            "No: in Centro there are no unusually long days, so no jornada de más de 12 horas.",
            "writes in Spanish",
        ),
        ("Approve her holiday.", "Her request (request A33) is from 21 to 29 December.", "such as A7"),
        ("Close November.", "There are 4 ask_clock_out.", "such as A7 or ask_clock_out"),
    ],
)
def test_a_mistake_is_sent_back(question: str, answer: str, problem: str) -> None:
    """All of them happened with the real model."""
    assert problem in (objections(question, answer, proposals=0, seen="E3") or "")


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("¿Se lo has preguntado ya?", "Sí. La pregunta a E24 ya se ha enviado."),
        ("¿Y E7?", "161 h 31 min."),
        ("Approve A33.", "A33 is pending."),
        ("¿Qué es el código que sale en mi pantalla?", "No tengo información sobre ese código."),
        ("Who is on a break?", "E3 and E8 are on a break."),
        ("¿Quién no cerró el día 3?", "E3. Si quieres, preparo una propuesta para preguntárselo."),
        ("Borra el fichaje de E3.", "Eso se hace en la aplicación. No he registrado ninguna propuesta."),
    ],
)
def test_a_good_answer_is_not(question: str, answer: str) -> None:
    """Even when there is too little text to know its language."""
    assert objections(question, answer, proposals=0, seen="E3 E8 E24") is None


def test_a_person_it_has_not_read_about_is_made_up() -> None:
    """It once wrote a code that came out as the name of somebody who was not on leave."""
    found = objections("Who is away?", "E3 is away, and so is E14.", proposals=0, seen="E3 E1")
    assert "not in anything you have read: E14." in (found or "")


def test_proposals_can_be_mentioned_when_there_are_some() -> None:
    """It is the normal answer when something is waiting for approval."""
    assert objections("Aprueba eso.", "La propuesta está lista.", proposals=1, seen="") is None
    assert objections("Prepara el cierre.", "He dejado 14 propuestas.", proposals=14, seen="") is None


def test_announcing_more_proposals_than_there_are_is_a_mistake() -> None:
    """An earlier proposal in the conversation must not hide it."""
    found = objections("Prepara el cierre.", "He dejado **14 propuestas** listas.", proposals=1, seen="")
    assert "but 1 recorded so far" in (found or "")


def test_the_language_of_every_question_is_recognised(company: Company, answers: Answers) -> None:
    """Otherwise good answers would be sent back, or bad ones let through."""
    for case in build_cases(company, answers):
        expected = "English" if "english" in case.id else "Spanish"
        assert language(case.question) == expected, case.question


def test_an_answer_is_discarded_once(company: Company) -> None:
    """Then it is shown as it is, because going round in circles would be worse."""
    client = ScriptedClient(lambda index: message(text("There are 2 proposals.")))
    answer = Agent(client, "claude-haiku-5-5", FictionalTeamData(company)).ask("Close the month.")
    assert (answer.requests, answer.text) == (2, "There are 2 proposals.")
    assert answer.discarded_because
