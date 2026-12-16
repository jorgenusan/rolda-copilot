"""Keeps a measurement from costing more than what was agreed."""

from decimal import Decimal
from threading import Lock


class Budget:
    """The money of one measurement, shared by everything it runs at the same time."""

    def __init__(self, limit: Decimal) -> None:
        """Start without having spent anything, with a limit in US dollars."""
        self._limit = limit
        self._spent = Decimal(0)
        self._lock = Lock()

    def spend(self, cost: Decimal) -> None:
        """Record what something has cost."""
        with self._lock:
            self._spent += cost

    @property
    def is_spent(self) -> bool:
        """Tell whether nothing new should start."""
        with self._lock:
            return self._spent >= self._limit
