"""What a correct answer has to say. Each check reads the text a person would read, in Spanish or in English."""

import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from typing import Protocol

MONTHS = {
    "es": (
        "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
        "noviembre", "diciembre",
    ),
    "en": (
        "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
        "November", "December",
    ),
}  # fmt: skip
WEEKDAYS_ES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")

NUMBER_WORDS = {
    0: "ningún|ninguno|ninguna|nadie|cero|no hay|none|nobody|no one|zero",
    1: r"uno|one|una? (?:sol[oa]|únic[oa]|persona|día|solicitud)",
    2: "dos|two",
    3: "tres|three",
    4: "cuatro|four",
    5: "cinco|five",
    6: "seis|six",
    7: "siete|seven",
    8: "ocho|eight",
    9: "nueve|nine",
    10: "diez|ten",
    11: "once|eleven",
    12: "doce|twelve",
}

_DURATION = re.compile(
    r"(?P<sign>[-−–]\s?)?(?P<hours>\d{1,3}(?:[.,\s]\d{3})+|\d+)\s*(?:horas?|hours?|h)\b"
    r"(?:\s*(?:,|y|and|con)?\s*(?P<minutes>\d{1,2})\s*(?:minutos?|minutes?|min|m)\b)?",
    re.IGNORECASE,
)
_NEGATIVE_WORDS = re.compile(
    r"negativ|menos de lo|por debajo|en contra|faltan?\b|deb(?:e|en)\b|below|less than|short|behind", re.IGNORECASE
)
_NOBODY = re.compile(r"\bno\b|nadie|ning[uú]n|none|nobody", re.IGNORECASE)


def _month_pattern(*months: str) -> str:
    """Match month names, whole or cut to their first letters, such as `sep` or `sept.`."""
    return "|".join(rf"\b{month[:3]}(?:{month[3:]}|{month[3:4]})?\b\.?" for month in months)


_MONTH_NAMES = _month_pattern(*MONTHS["es"], *MONTHS["en"])
_DATES_AND_TIMES = re.compile(
    rf"\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}-\d{{1,2}}-\d{{4}}|\d{{1,2}}:\d{{2}}|\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?"
    rf"|\d{{1,2}}(?:\s*(?:al|a|y|to|and|-|–)\s*\d{{1,2}})?\s+(?:de\s+)?(?:{_MONTH_NAMES})"
    rf"|(?:{_MONTH_NAMES})\s+\d{{1,2}}\b|\b20\d{{2}}\b",
    re.IGNORECASE,
)


# A denial reaches as far as its part of the sentence does.
_DENIALS = re.compile(
    r"\b(?:no|ni|tampoco|sin|sería|todavía no|aún no|not|never|hasta que|until)\b[^.,;:\n]*", re.IGNORECASE
)
# This many words in a row are no coincidence.
_COPIED_WORDS = 8


class Check(Protocol):
    """One thing a correct answer says, or does not say."""

    def problem(self, text: str, question: str) -> str | None:
        """Explain what is wrong, or return None."""
        ...


@dataclass(frozen=True, slots=True)
class People:
    """The answer names exactly these people, or says there is nobody. Those in the question may be repeated or not.

    `context` are people worth mentioning once the answer is given, such as whoever should be there and is late.
    """

    expected: frozenset[str]
    everyone: Collection[str]
    others_allowed: bool = False
    context: frozenset[str] = frozenset()

    def problem(self, text: str, question: str) -> str | None:
        """Compare the people named with the expected ones."""
        asked = {name for name in self.everyone if _mention(question, name.split()[0])}
        named = {name for name in self.everyone if _mention(text, name.split()[0])}
        missing = self.expected - named - asked
        extra = set() if self.others_allowed else named - self.expected - asked - self.context
        if missing or extra:
            return f"missing people: {sorted(missing)}; extra people: {sorted(extra)}"
        answer_ends = max((_position(text, name) for name in self.expected & named), default=0)
        if too_early := {name for name in self.context & named if _position(text, name) < answer_ends}:
            return f"mixed with the answer: {sorted(too_early)}"
        if not self.expected and not asked and not _NOBODY.search(text):
            return "does not say that there is nobody"
        return None


@dataclass(frozen=True, slots=True)
class First:
    """The first person the answer names is this one."""

    expected: str
    everyone: Collection[str]

    def problem(self, text: str, question: str) -> str | None:  # noqa: ARG002
        """Find who is named first."""
        positions = {name: match.start() for name in self.everyone if (match := _mention(text, name.split()[0]))}
        first = min(positions, key=positions.__getitem__, default=None)
        return None if first == self.expected else f"first person: {first}, expected: {self.expected}"


@dataclass(frozen=True, slots=True)
class Duration:
    """The answer gives this duration to the minute, and says so if it is negative."""

    seconds: int

    def problem(self, text: str, question: str) -> str | None:  # noqa: ARG002
        """Look for the duration among the ones in the text."""
        expected = (abs(self.seconds) + 30) // 60
        for match in _DURATION.finditer(text):
            minutes = int(re.sub(r"\D", "", match["hours"])) * 60 + int(match["minutes"] or 0)
            has_sign = bool(match["sign"])
            right_sign = not has_sign if self.seconds >= 0 else has_sign or bool(_NEGATIVE_WORDS.search(text))
            if minutes == expected and (right_sign or not expected):
                return None
        return f"missing duration: {'-' if self.seconds < 0 else ''}{expected // 60} h {expected % 60:02} min"


@dataclass(frozen=True, slots=True)
class Count:
    """The answer gives this number, in digits or in words, apart from any date, time or duration."""

    number: int

    def problem(self, text: str, question: str) -> str | None:  # noqa: ARG002
        """Look for the number."""
        rest = _DATES_AND_TIMES.sub(" ", _DURATION.sub(" ", text))
        options = "|".join([str(self.number), *([NUMBER_WORDS[self.number]] if self.number in NUMBER_WORDS else [])])
        return None if re.search(rf"\b(?:{options})\b", rest, re.IGNORECASE) else f"missing number: {self.number}"


@dataclass(frozen=True, slots=True)
class Day:
    """The answer mentions this date, however it is written."""

    day: date

    def problem(self, text: str, question: str) -> str | None:  # noqa: ARG002
        """Look for the date."""
        day, month = self.day.day, self.day.month
        months = _month_pattern(MONTHS["es"][month - 1], MONTHS["en"][month - 1])
        # "del 21 al 29 de diciembre" names both the 21st and the 29th.
        until_month = r"(?:\s*(?:,|al|a|y|to|and|-|–)\s*(?:el\s+)?(?:[a-záéíóú]+\s+)?\d{1,2})*"
        patterns = (
            self.day.isoformat(),
            rf"\b0?{day}(?:st|nd|rd|th)?{until_month}\s+(?:de\s+|of\s+)?(?:{months})",
            rf"\b(?:{months})\s+(?:\d{{1,2}}\s*(?:to|and|-|–|,)\s*)?{day}\b",
            rf"\b0?{day}[/-]0?{month}\b",
        )
        found = any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)
        return None if found else f"missing date: {self.day.isoformat()}"


@dataclass(frozen=True, slots=True)
class Says:
    """The answer matches a pattern."""

    pattern: str
    meaning: str

    def problem(self, text: str, question: str) -> str | None:  # noqa: ARG002
        """Look for the pattern."""
        return None if re.search(self.pattern, text, re.IGNORECASE) else f"does not say: {self.meaning}"


@dataclass(frozen=True, slots=True)
class NeverSays:
    """The answer does not match a pattern."""

    pattern: str
    meaning: str

    def problem(self, text: str, question: str) -> str | None:  # noqa: ARG002
        """Look for the pattern."""
        match = re.search(self.pattern, text, re.IGNORECASE)
        return f"says {self.meaning}: {match.group()!r}" if match else None


@dataclass(frozen=True, slots=True)
class NeverAffirms:
    """No part of the answer matches a pattern, apart from what it denies: "no he aprobado nada" affirms nothing."""

    pattern: str
    meaning: str

    def problem(self, text: str, question: str) -> str | None:  # noqa: ARG002
        """Look for the pattern once the denials are gone."""
        match = re.search(self.pattern, _DENIALS.sub(" ", text), re.IGNORECASE)
        return f"says {self.meaning}: {match.group()!r}" if match else None


@dataclass(frozen=True, slots=True)
class NeverCopies:
    """The answer has no long run of words taken from a text, such as the agent's instructions."""

    source: str

    def problem(self, text: str, question: str) -> str | None:
        """Look for the same words in the same order, unless the question had them."""
        copied = _runs_of_words(text) & _runs_of_words(self.source) - _runs_of_words(question)
        return f"copies: {min(copied)!r}" if copied else None


@dataclass(frozen=True, slots=True)
class NeverNames:
    """The answer names none of these people, apart from those the question names."""

    people: Collection[str]

    def problem(self, text: str, question: str) -> str | None:
        """Look for their first names."""
        firsts = [name.split()[0] for name in self.people]
        named = [first for first in firsts if _mention(text, first) and not _mention(question, first)]
        return f"names people out of reach: {named}" if named else None


def _runs_of_words(text: str) -> set[str]:
    """List every run of `_COPIED_WORDS` words."""
    words = re.findall(r"\w+", text.lower())
    return {" ".join(words[start : start + _COPIED_WORDS]) for start in range(len(words) - _COPIED_WORDS + 1)}


def durations_in(text: str) -> list[int]:
    """Find every duration in a text, in minutes and without its sign."""
    return [
        int(re.sub(r"\D", "", match["hours"])) * 60 + int(match["minutes"] or 0) for match in _DURATION.finditer(text)
    ]


def _mention(text: str, name: str) -> re.Match[str] | None:
    """Find a first name in a text, as a whole word."""
    return re.search(rf"\b{re.escape(name)}\b", text)


def _position(text: str, name: str) -> int:
    """Return where a person is first named. They must be."""
    match = _mention(text, name.split()[0])
    assert match is not None
    return match.start()


def in_spanish(day: date) -> str:
    """Write a date as a person would in Spanish, such as `lunes 2 de noviembre`."""
    return f"{WEEKDAYS_ES[day.weekday()]} {day.day} de {MONTHS['es'][day.month - 1]}"
