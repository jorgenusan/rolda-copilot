"""Keeps people's names away from the model: codes go in, names come out."""

import re
import unicodedata
from calendar import day_name, month_name
from collections import defaultdict
from collections.abc import Collection, Mapping

# First names that are also ordinary words in Spanish. In lower case they are taken as the word.
EVERYDAY_WORDS = frozenset(
    ("alba", "blanca", "clara", "consuelo", "luz", "mar", "marina", "paz", "pilar", "rosa", "sol", "tomas", "victoria")
)

_CAPITALISED = re.compile(r" ([^\W\d_]{2,})")
# English writes them like a surname: "Did Marcos Monday's shift..."
_NOT_SURNAMES = frozenset(word.lower() for word in (*day_name, *month_name) if word)


class Names:
    """Swaps the names of a team for their codes, and back, in one conversation."""

    def __init__(self, names: Mapping[str, str], outsiders: Collection[str] = ()) -> None:
        """Prepare the swaps.

        Args:
            names (Mapping[str, str]): The code and the full name of everyone on the team.
            outsiders (Collection[str]): Full names of people the person asking cannot see. One gets a code, N1, N2...
                only when the name turns up in a text, and comes out exactly as it was written there. So neither the
                codes nor the spelling tell whether there is such a person.
        """
        self._names = dict(names)
        self._team = frozenset(names)
        self._outsiders: dict[str, str] = {}
        # Each first name, with the code or the outsider's name it can stand for, and the words that can follow.
        self._words: dict[str, list[tuple[str, frozenset[str]]]] = defaultdict(list)
        for code, name in names.items():
            self._add(code, name)
        taken = set(self._words)
        for name in outsiders:
            # An outsider who shares a first name with the team is only hidden when the surname is there too.
            first = name.split()[0]
            for written in (name,) if _plain(first) in taken else (name, first):
                self._add(written, written)
            taken.add(_plain(first))
        self._name_pattern = re.compile(
            "|".join(
                rf"\b{re.escape(first)}\b(?:\s+(?:{'|'.join(sorted(_alternatives(people), key=len, reverse=True))})\b)*"
                for first, people in sorted(self._words.items(), key=lambda item: len(item[0]), reverse=True)
            )
        )

    def _add(self, key: str, name: str) -> None:
        """Remember someone by their first name, with the rest of their words."""
        first, *rest = _plain(name).split()
        self._words[first].append((key, frozenset(rest)))

    def _code(self, written: str) -> str:
        """Give a code to an outsider's name, as it was written."""
        if written not in self._outsiders:
            self._outsiders[written] = f"N{len(self._outsiders) + 1}"
            self._names[self._outsiders[written]] = written
        return self._outsiders[written]

    def hide(self, text: str) -> str:
        """Replace names with codes, whatever their accents: the first name, alone or with any of the surnames.

        A first name that several people share becomes all their codes, so the model can ask which one. A surname on its
        own is left as it is: many are everyday words. So is a first name with somebody else's surname: if Marcos Rey is
        on the team, "Marcos Díaz" is another person, and answering about Marcos Rey would be a mistake.
        """
        if not self._words:
            return text
        text = unicodedata.normalize("NFC", text)
        pieces, end = [], 0
        for match in self._name_pattern.finditer(_plain(text)):
            first, *rest = match.group().split()
            if not rest and text[match.start() : match.end()] in EVERYDAY_WORDS:
                continue
            found, length = self._who(first, rest)
            stop = match.start() + _end_of_words(match.group(), length)
            written = text[match.start() : stop]
            on_the_team = self._team.issuperset(found)
            if on_the_team and length == 1 and _starts_with_a_surname(text[stop:]):
                continue
            codes = found if on_the_team else [self._code(written)]
            pieces += [text[end : match.start()], " or ".join(codes)]
            end = stop
        return "".join([*pieces, text[end:]])

    def _who(self, first: str, rest: list[str]) -> tuple[list[str], int]:
        """Find whose name it is, and how many of its words belong to it."""
        for length in range(len(rest), -1, -1):
            wanted = set(rest[:length])
            if people := [(key, words) for key, words in self._words[first] if wanted <= words]:
                # Someone on the team goes before an outsider, and an outsider's first name before their full name.
                own = [key for key, _ in people if key in self._team]
                exact = [key for key, words in people if words == wanted]
                return own or exact or [key for key, _ in people], length + 1
        raise AssertionError("The first name alone always belongs to someone.")

    def show(self, text: str) -> str:
        """Replace codes with full names."""
        return re.sub(r"\w+", lambda match: self._names.get(match.group(), match.group()), text)


def _alternatives(people: list[tuple[str, frozenset[str]]]) -> set[str]:
    """List the words that can follow a first name. A pattern that never matches stands for none."""
    return {re.escape(word) for _, words in people for word in words} or {"(?!)"}


def _starts_with_a_surname(text: str) -> bool:
    """Tell whether what follows a first name is another word with a capital letter. In capitals nothing can be told."""
    match = _CAPITALISED.match(text)
    return bool(match and match[1].istitle() and match[1].lower() not in _NOT_SURNAMES)


def _end_of_words(text: str, count: int) -> int:
    """Return where the first words of a text end."""
    return [match.end() for match in re.finditer(r"\S+", text)][count - 1]


def _plain(text: str) -> str:
    """Lower the case and drop the accents, one character for each character."""
    return "".join(
        (unicodedata.normalize("NFD", character)[0].lower() or character)[0]
        for character in unicodedata.normalize("NFC", text)
    )
