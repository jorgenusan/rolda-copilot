"""Writes the company and its correct answers to two JSON files, to look at them."""

import argparse
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path

from fictional_company.answers import Answers
from fictional_company.generator import generate
from fictional_company.models import Company
from fictional_company.notes import NoteSet


def main() -> None:
    """Read the arguments and write `company.json` and `answers.json`."""
    parser = argparse.ArgumentParser(prog="fictional_company", description=__doc__)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--reference-date", type=date.fromisoformat, required=True, help="the company's today")
    parser.add_argument("--notes", type=NoteSet, choices=list(NoteSet), default=NoteSet.FIXED)
    parser.add_argument("--output", type=Path, default=Path("data"))
    arguments = parser.parse_args()

    company, answers = generate(arguments.seed, arguments.reference_date, arguments.notes)
    arguments.output.mkdir(parents=True, exist_ok=True)
    _write(arguments.output / "company.json", company)
    _write(arguments.output / "answers.json", answers)
    print(
        f"{company.name}: {len(company.people)} people, {len(company.shifts)} shifts, "
        f"{len(answers.open_days)} open days, {len(answers.long_days)} long days, "
        f"{len(answers.missing_days)} missing days, {len(answers.negative_balances)} negative balances"
    )


def _write(path: Path, content: Company | Answers) -> None:
    """Write a dataclass as JSON, with dates and times in ISO 8601."""
    text = json.dumps(asdict(content), default=lambda value: value.isoformat(), ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
