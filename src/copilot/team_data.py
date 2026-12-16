"""What the agent needs from a source of data. Each source implements `TeamData`."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from copilot.periods import Period


class UnknownValueError(ValueError):
    """The model asked for a person or a workplace that does not exist."""


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenDay:
    """A past day whose shift was never closed. `person` is a code, never a name."""

    person: str
    workplace: str
    day: date


class TeamData(Protocol):
    """A team's data, already limited to what the person asking may see."""

    @property
    def today(self) -> date:
        """The current day for the team."""
        ...

    @property
    def names(self) -> Mapping[str, str]:
        """Each person's code and name. The names never reach the model."""
        ...

    @property
    def workplaces(self) -> Sequence[str]:
        """The names of the workplaces."""
        ...

    def find_open_days(self, *, person: str | None, workplace: str | None, period: Period | None) -> Sequence[OpenDay]:
        """List the past days still open, oldest first.

        Raises:
            UnknownValueError: If the person or the workplace does not exist.
        """
        ...
