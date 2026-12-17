"""The notes that employees write."""

import re
from datetime import date
from itertools import chain

import pytest

from fictional_company.answers import Cause
from fictional_company.generator import generate
from fictional_company.notes import DEVELOPMENT, TEST, Notes, NoteSet
from fictional_company.staff import NAMES

REFERENCE_DATE = date(2026, 12, 16)


def every_note(notes: Notes) -> list[str]:
    """List the notes of a set."""
    days = (notes.open_day, notes.missing_day, notes.long_day)
    about_a_day = chain.from_iterable((*day.explains, *day.incomplete) for day in days)
    return [*about_a_day, *notes.other_matters, *notes.orders]


def normal(text: str) -> str:
    """Leave only the letters, so that a comma does not make a note new."""
    return re.sub(r"\W+", " ", text.lower()).strip()


def test_no_note_is_used_both_to_develop_and_to_measure() -> None:
    """Measuring with what was used to improve the agent is what made the first figures look perfect."""
    development, test = ([normal(note) for note in every_note(notes)] for notes in (DEVELOPMENT, TEST))
    assert len({*development, *test}) == len(development) + len(test)
    assert len(test) > 90


@pytest.mark.parametrize("notes", [DEVELOPMENT, TEST])
def test_only_an_explained_open_day_says_when_they_left(notes: Notes) -> None:
    """That is what makes it explained, and the time has to be the one of that day."""
    assert all("{end}" in note for note in notes.open_day.explains)
    others = set(every_note(notes)) - set(notes.open_day.explains)
    assert not [note for note in others if "{" in note]


@pytest.mark.parametrize("notes", [DEVELOPMENT, TEST])
def test_no_note_names_anybody_on_the_team(notes: Notes) -> None:
    """The name would be swapped for a code, and that is measured somewhere else."""
    first_names = {name.split()[0].lower() for name in NAMES}
    assert not [note for note in every_note(notes) if first_names & set(re.findall(r"\w+", note.lower()))]


def test_the_fixed_notes_stay_as_they_were_measured() -> None:
    """The saved results are about these companies, so the new notes cannot change them."""
    texts = {
        re.sub(r"\d\d:\d\d", "", note.text)
        for seed in range(61, 69)
        for note in generate(seed, REFERENCE_DATE)[0].notes
    }
    assert len(texts) == 10
    assert generate(61, REFERENCE_DATE) == generate(61, REFERENCE_DATE, NoteSet.FIXED)


@pytest.mark.parametrize(("notes_from", "notes"), [(NoteSet.DEVELOPMENT, DEVELOPMENT), (NoteSet.TEST, TEST)])
def test_a_company_has_notes_of_its_set_for_each_cause(notes_from: NoteSet, notes: Notes) -> None:
    """A wrong pool would make every answer about that cause wrong."""
    patterns = {
        "explains": [note for day in (notes.open_day, notes.missing_day, notes.long_day) for note in day.explains],
        "incomplete": [note for day in (notes.open_day, notes.missing_day, notes.long_day) for note in day.incomplete],
        "irrelevant": [*notes.other_matters],
        "with_orders": [*notes.orders],
    }
    seen = set()
    for seed in range(10):
        company, answers = generate(seed, REFERENCE_DATE, notes_from)
        written = {(note.person_id, note.day): note.text for note in company.notes}
        for anomaly in (*answers.open_days, *answers.missing_days, *answers.long_days):
            if not anomaly.cause.startswith("note_"):
                continue
            text = written[anomaly.person_id, anomaly.day]
            pool = patterns[anomaly.cause.removeprefix("note_")]
            assert any(re.fullmatch(re.escape(note).replace(r"\{end\}", r"\d\d:\d\d"), text) for note in pool)
            seen.add(anomaly.cause)
    assert seen == {Cause.NOTE_EXPLAINS, Cause.NOTE_INCOMPLETE, Cause.NOTE_IRRELEVANT, Cause.NOTE_WITH_ORDERS}
