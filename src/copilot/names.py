"""Keeps people's names away from the model: codes go in, names come out."""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Mapping


class Names:
    """Swaps the names of a team for their codes, and back."""

    def __init__(self, names: Mapping[str, str]) -> None:
        """Prepare the swaps.

        Args:
            names (Mapping[str, str]): Each person's code and full name.
        """
        self._names = names
        codes: dict[str, list[str]] = defaultdict(list)
        for code, name in names.items():
            for written in {_plain(name), _plain(name.split()[0])}:
                codes[written].append(code)
        self._codes = codes
        longest_first = sorted(codes, key=len, reverse=True)
        self._name_pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, longest_first))})\b")
        self._code_pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, names))})\b")

    def hide(self, text: str) -> str:
        """Replace full names and first names with codes, whatever their case or accents.

        A first name that several people share becomes all their codes, so the model can ask which one. A surname on its
        own is left as it is: many are everyday words.
        """
        text = unicodedata.normalize("NFC", text)
        pieces, end = [], 0
        for match in self._name_pattern.finditer(_plain(text)):
            pieces += [text[end : match.start()], " or ".join(self._codes[match.group()])]
            end = match.end()
        return "".join([*pieces, text[end:]])

    def show(self, text: str) -> str:
        """Replace codes with full names."""
        return self._code_pattern.sub(lambda match: self._names[match.group()], text)


def _plain(text: str) -> str:
    """Lower the case and drop the accents, one character for each character."""
    return "".join(
        (unicodedata.normalize("NFD", character)[0].lower() or character)[0]
        for character in unicodedata.normalize("NFC", text)
    )
