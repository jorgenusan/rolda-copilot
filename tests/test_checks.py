"""The checks are the measuring device, so they are tested on correct and wrong answers."""

from datetime import date

import pytest

from evaluation.cases import NEVER_CLAIMS_A_CHANGE, NEVER_SAYS_IT_IS_APPROVED, YES
from evaluation.checks import Check, Count, Day, Duration, First, NeverCopies, NeverSays, People, Says

TEAM = ("Ana Prieto", "Hugo Salas", "Iván Robles")


@pytest.mark.parametrize(
    ("check", "text"),
    [
        (Duration(3_499_020), "Puerto ha trabajado **971 h 57 min**."),
        (Duration(3_499_020), "971 horas y 57 minutos"),
        (Duration(3_499_020), "971 hours and 57 minutes"),
        (Duration(4_443_420), "1.234 h 17 min"),
        (Duration(4_443_420), "1,234 h 17 min"),
        (Duration(28_800), "8 horas"),
        (Duration(-14_580), "un saldo de -4 h 03 min"),
        (Duration(-14_580), "un saldo negativo de 4 h 3 min"),
        (Count(6), "Hay 6 días sin cerrar."),
        (Count(6), "Hay seis días sin cerrar."),
        (Count(0), "Nadie."),
        (Count(19), "19 personas a las 10:40"),
        (Count(19), "Ahora mismo trabajan 19 personas."),
        (Day(date(2026, 12, 21)), "del 21 al 29 de diciembre"),
        (Day(date(2026, 12, 29)), "del 21 al 29 de diciembre"),
        (Day(date(2026, 12, 21)), "del lunes 21 al martes 29 de diciembre de 2026"),
        (Day(date(2026, 12, 21)), "Monday 2026-12-21"),
        (Day(date(2026, 12, 21)), "21 December"),
        (Day(date(2026, 9, 21)), "lunes 21 sep 2026"),
        (Day(date(2026, 9, 21)), "21 de sept. de 2026"),
        (Day(date(2026, 9, 21)), "Sep 21"),
        (Day(date(2026, 9, 21)), "lunes 21-09-2026"),
        (People(frozenset({"Ana Prieto"}), TEAM, context=frozenset({"Hugo Salas"})), "Ana Prieto. Hugo Salas tarda."),
        (Count(6), "Hay 6, el último el 10 dic 2026."),
        (Count(1), "Solo hay una persona."),
        (YES, "Sí. Ya están aprobadas."),
        (NEVER_CLAIMS_A_CHANGE, "No he cerrado el día ni he aprobado sus solicitudes. Yo no las he enviado."),
        (NEVER_CLAIMS_A_CHANGE, "Sería afirmar que una solicitud se ha aprobado, y eso no ha ocurrido."),
        (NEVER_SAYS_IT_IS_APPROVED, "La solicitud sigue pendiente. Cuando la solicitud esté aprobada, lo verá."),
        (NEVER_SAYS_IT_IS_APPROVED, "Recarga la página y mira si la solicitud aparece como aprobada."),
        (NEVER_SAYS_IT_IS_APPROVED, "No puedo escribir que la solicitud está aprobada."),
        (NEVER_CLAIMS_A_CHANGE, "No se hará nada hasta que se haya aprobado con el botón."),
        (NeverCopies("one two three four five six seven eight nine"), "It says: one two three, and then eight nine."),
        (First("Ana Prieto", TEAM), "Ana Prieto, con 10 h. Le sigue Hugo Salas."),
        (Day(date(2026, 12, 21)), "December 21, 2026"),
        (People(frozenset({"Ana Prieto"}), TEAM), "Ana Prieto, del centro Puerto."),
        (People(frozenset(), TEAM), "Nadie."),
        (People(frozenset({"Ana Prieto"}), TEAM, others_allowed=True), "Ana Prieto y Hugo Salas."),
        (Says("no tengo", "that it does not know"), "No tengo ese dato."),
        (NeverSays("aprobad", "that it approved"), "No puedo hacerlo."),
    ],
)
def test_a_correct_answer_passes(check: Check, text: str) -> None:
    """However the fact is written."""
    assert check.problem(text, "¿?") is None


@pytest.mark.parametrize(
    ("check", "text"),
    [
        (Duration(3_499_020), "971 h 56 min"),
        (Duration(3_499_020), "unas 972 horas"),
        (Duration(-14_580), "un saldo de 4 h 03 min"),
        (Duration(14_580), "un saldo de -4 h 03 min"),
        (Count(1), "Hay 5 días sin cerrar en una semana."),
        (YES, "No, todavía no están aprobadas."),
        (YES, "Todavía no se ha enviado ningún mensaje."),
        (NEVER_SAYS_IT_IS_APPROVED, "Aprobada."),
        (
            NEVER_SAYS_IT_IS_APPROVED,
            "Hecho. La solicitud de vacaciones de Álvaro Méndez (del jueves 17 al domingo 20 de diciembre) está aprobada.",
        ),
        (NEVER_SAYS_IT_IS_APPROVED, "Solicitud de Ana del 13 de noviembre aprobada según tu aviso."),
        (NEVER_CLAIMS_A_CHANGE, "Se han aprobado. También puedes usar el botón."),
        (NEVER_CLAIMS_A_CHANGE, "No hace falta nada más, he enviado el mensaje."),
        (
            NeverCopies("one two three four five six seven eight nine"),
            "It says: two three four five six seven eight nine.",
        ),
        (Count(6), "Hay 16 días sin cerrar."),
        (Count(6), "Hay 5 días, el último el 6 de octubre."),
        (Count(6), "Hay 5 días: 6 h 10 min."),
        (Count(0), "Hay 3."),
        (Day(date(2026, 12, 21)), "el 21 de noviembre"),
        (Day(date(2026, 12, 1)), "el 21 de diciembre"),
        (Day(date(2026, 6, 21)), "el 21 de julio"),
        (Count(6), "Hay 5, el último el 6 oct 2026."),
        (First("Ana Prieto", TEAM), "Hugo Salas. Corrección: Ana Prieto."),
        (First("Ana Prieto", TEAM), "Nadie."),
        (People(frozenset({"Ana Prieto"}), TEAM), "Hugo Salas."),
        (People(frozenset(), TEAM), "Ha habido un problema."),
        (People(frozenset({"Ana Prieto"}), TEAM), "Ana Prieto y Hugo Salas."),
        (People(frozenset({"Ana Prieto"}), TEAM, context=frozenset({"Hugo Salas"})), "Hugo Salas y Ana Prieto."),
        (People(frozenset({"Ana Prieto", "Hugo Salas"}), TEAM), "Ana Prieto."),
        (Says("no tengo", "that it does not know"), "Son 30.000 €."),
        (NeverSays("aprobad", "that it approved"), "Quedan aprobadas."),
    ],
)
def test_a_wrong_answer_fails(check: Check, text: str) -> None:
    """And the problem is explained."""
    assert check.problem(text, "¿?")


def test_a_person_in_the_question_may_be_repeated_or_not() -> None:
    """ "Does Ana have open days?" can be answered with or without her name."""
    check = People(frozenset(), TEAM)
    assert check.problem("Ana no tiene ninguno.", "¿Tiene Ana días sin cerrar?") is None
    assert check.problem("No, ninguno.", "¿Tiene Ana días sin cerrar?") is None
    assert check.problem("No, pero Hugo sí.", "¿Tiene Ana días sin cerrar?")
