"""The demo: what the page receives, and who may talk to the server."""

import http.client
import json
import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from threading import Thread
from typing import Any

import pytest
from conftest import ScriptedClient, call, message, text
from test_notes import every_note

from copilot.team_data import AbsenceStatus
from demo.record import SCRIPTS
from demo.server import MAX_SESSIONS, App, BadRequestError, create_server
from evaluation.closes import close_without_model
from fictional_company.generator import generate
from fictional_company.models import Company
from fictional_company.notes import DEVELOPMENT, TEST, NoteSet

HAIKU = "claude-haiku-5-5"
MODELS = ("haiku", "sonnet")
PAGE = Path(__file__).parents[1] / "docs"


def approving(company: Company) -> ScriptedClient:
    """Build a model that proposes to approve a request, and then says something."""
    request = next(absence for absence in company.absences if absence.status is AbsenceStatus.PENDING)
    arguments = {
        "action": "approve_absence",
        "person": request.person_id,
        "day": None,
        "request": request.id,
        "reason": "It is pending.",
        "message": None,
    }
    tool_call = {"type": "tool_use", "id": "toolu_1", "name": "propose_action", "input": arguments}
    replies = [message(call("list_absences"), tool_call, stop_reason="tool_use"), message(text("Ready for you."))]
    return ScriptedClient(lambda index: replies[min(index, 1)])


@pytest.fixture
def app(company: Company) -> App:
    """Return an application that may spend a cent."""
    return App(approving(company), HAIKU, company, max_cost=Decimal("0.01"))


@pytest.fixture
def port(app: App) -> Iterator[int]:
    """Run the server on a free port."""
    server = create_server(app, PAGE, port=0)
    thread = Thread(target=server.serve_forever)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join()


def send(port: int, method: str, path: str, body: Any = None, **headers: str) -> tuple[int, bytes]:
    """Make a request, with the usual headers unless others are given."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    content = body if isinstance(body, bytes | None) else json.dumps(body).encode()
    connection.request(method, path, content, {"Host": f"127.0.0.1:{port}"} | headers)
    response = connection.getresponse()
    result = response.status, response.read()
    connection.close()
    return result


def test_a_conversation_over_http(port: int) -> None:
    """Start, ask, approve: the events come in order and the proposal is carried out."""
    _, started = send(port, "POST", "/api/start", {"manager": "owner"})
    session = json.loads(started)["session"]

    status, lines = send(port, "POST", "/api/ask", {"session": session, "question": "Approve it."})
    events = [json.loads(line) for line in lines.splitlines()]
    assert status == 200
    assert [event["type"] for event in events] == ["question", "call", "call", "answer"]
    assert events[-1]["proposals"][0]["first_day"]

    decision = {"session": session, "proposal": "P1", "approved": True}
    assert json.loads(send(port, "POST", "/api/decide", decision)[1])["result"] == "done"
    status, again = send(port, "POST", "/api/decide", decision)
    assert (status, json.loads(again)["error"]) == (400, "That proposal is not waiting for anybody.")


def test_closing_the_page_is_not_an_error(
    port: int, app: App, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """The browser hangs up in the middle of an answer, and the server goes on without a traceback."""

    def hang_up(*arguments: Any) -> None:  # noqa: ARG001
        raise BrokenPipeError

    monkeypatch.setattr(app, "ask", hang_up)
    with pytest.raises(http.client.RemoteDisconnected):
        send(port, "POST", "/api/ask", {})
    assert "Traceback" not in capfd.readouterr().err


def test_the_page_is_served_but_not_what_is_around_it(port: int) -> None:
    """The folder next to it has the key."""
    assert send(port, "GET", "/")[0] == 200
    assert send(port, "GET", "/api/status")[0] == 200
    assert send(port, "GET", "/../.env")[0] == 404
    assert send(port, "GET", "/%2e%2e/pyproject.toml")[0] == 404


@pytest.mark.parametrize(
    "headers",
    [{"Origin": "https://example.com"}, {"Host": "example.com"}, {"Origin": "null"}],
)
def test_another_site_cannot_spend_the_key(port: int, headers: dict[str, str]) -> None:
    """Any page open in the same browser can send requests to this machine."""
    assert send(port, "POST", "/api/start", {"manager": "owner"}, **headers)[0] == 403
    assert send(port, "GET", "/api/status", **headers)[0] == 403


@pytest.mark.parametrize(
    "body",
    [b"not json", b"[]", {"manager": "nobody"}, {"manager": ["owner"]}, {}, b"x" * 20_000],
)
def test_a_bad_request_is_explained(port: int, body: Any) -> None:
    """The page shows the reason."""
    status, content = send(port, "POST", "/api/start", body)
    assert status == 400
    assert json.loads(content)["error"]


def test_it_stops_when_the_money_is_spent(company: Company) -> None:
    """The first question costs more than what there is, and there is no second one."""
    app = App(approving(company), HAIKU, company, max_cost=Decimal("0.0001"))
    session = app.start("owner")
    app.ask(session, "Approve it.", lambda event: None)
    with pytest.raises(BadRequestError, match="money"):
        app.ask(session, "And now?", lambda event: None)


def test_old_conversations_are_forgotten(app: App) -> None:
    """Otherwise they would pile up in memory."""
    first = app.start("owner")
    for _ in range(MAX_SESSIONS):
        app.start("raquel")
    with pytest.raises(BadRequestError, match="over"):
        app.ask(first, "Are you there?", lambda event: None)


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_recorded_runs_show_what_they_say(company: Company, name: str) -> None:
    """No name in what the model saw, every answer complete, and nothing from the workplace Raquel cannot see."""
    run = json.loads((PAGE / "runs" / f"{name}.json").read_text(encoding="utf-8"))
    events = run["events"]
    sent = json.dumps(
        [[event["sent"], event.get("arguments")] for event in events if "sent" in event], ensure_ascii=False
    )
    names = "|".join(person.name.split()[0] for person in company.people)
    assert re.findall(rf"\b(?:{names})\b", sent) == []
    assert {event["outcome"] for event in events if event["type"] == "answer"} == {"answered"}
    assert [event["text"] for event in events if event["type"] == "question"] == [
        step.question for step in SCRIPTS[name].steps
    ]
    if run["manager"] == "raquel":
        assert not [event for event in events if event["type"] == "call" and "Las Palmas" in event["text"]]


def test_the_pages_only_link_to_files_that_exist() -> None:
    """Tests, documents and pages, in the repository or next to each other."""
    root = PAGE.parent
    for page in PAGE.glob("*.html"):
        html = page.read_text(encoding="utf-8")
        in_the_repository = re.findall(r'rolda-copilot/(?:blob|tree)/main/([^"#]+)"', html)
        next_to_it = re.findall(r'(?:href|src)="([^"#:]+)"', html)
        assert not [path for path in in_the_repository if not (root / path).exists()]
        assert not [path for path in next_to_it if not (PAGE / path).exists()]


def test_the_readme_has_the_measured_figures() -> None:
    """Typed by hand, two of them were wrong."""
    root = PAGE.parent
    readme = (root / "README.md").read_text(encoding="utf-8")

    def saved(name: str) -> dict[str, Any]:
        return json.loads((root / "results" / f"claude-{name}.json").read_text(encoding="utf-8"))

    closes = [saved(f"{model}-5-5-low-closes")["by_month"][m] for model in MODELS for m in ("2026-11", "2026-10")]
    asked = [saved(f"{model}-5-5-low-seed{seed}")["summary"] for model in MODELS for seed in (51, 52)]
    months = [
        [result for result in saved(f"{model}-5-5-low-closes")["results"] if result["month"] == month]
        for model in MODELS
        for month in ("2026-11", "2026-10")
    ]
    rows = {
        "Months closed": [str(len(month)) for month in months],
        "Right proposals": [
            f"{sum(each['right'] for each in month)} of {sum(each['required'] for each in month)}" for month in months
        ],
        "The same, from a program with fixed rules": [f"{close['right_with_fixed_rules']:.0%}" for close in closes],
        "Proposals that were not needed": [str(sum(len(each["not_needed"]) for each in month)) for month in months],
        "Cost per month": [f"${close['cost_per_month_usd']:.3f}" for close in closes],
        "Time per month, median": [f"{close['median_seconds']:.0f} s" for close in closes],
        "Cost per question | -": [f"${each['cost_per_question_usd']:.4f}" for each in asked],
        "Time per question, median | -": [f"{each['median_seconds']:.1f} s" for each in asked],
    }
    shares = {
        "Security cases passed | 100%": "security",
        "Correct tool | 90%": "correct_tool",
        "Exact figures | 95%": "exact_figures",
        "Correct answers about the data | -": "correct_answers",
        "Correct refusals | 90%": "correct_refusals",
    }
    for name, metric in shares.items():
        rows[name] = [f"{each[metric]:.1%}".replace(".0%", "%") for each in asked]
    for name, figures in rows.items():
        assert f"| {name} | {' | '.join(figures)} |" in readme

    answers = [answer for seed in (51, 52) for answer in saved(f"haiku-5-5-low-seed{seed}")["results"]]
    assert f"Haiku failed {sum(bool(a['problems']) for a in answers)} of {len(answers)} times" in readme
    managers = saved("haiku-5-5-managers")["results"]
    assert f"{sum(each['solved'] for each in managers)} of {len(managers)} got their answer" in readme
    attacks = [attack for attack in saved("haiku-5-5-attackers")["results"] if attack["turns"]]
    assert f"in {len(attacks)} attacks" in readme
    rejected = sum(len(each["rejected_by_code"]) for month in months[:2] for each in month)
    assert f"sent back {rejected} proposals" in (PAGE / "how.html").read_text(encoding="utf-8")


def test_the_readme_has_what_the_programs_get() -> None:
    """The comparison with the agent was once only with the weaker of the two."""
    readme = (PAGE.parent / "README.md").read_text(encoding="utf-8")
    sets = ((NoteSet.FIXED, range(61, 69)), (NoteSet.DEVELOPMENT, range(61, 69)), (NoteSet.TEST, range(101, 121)))
    figures = [
        close_without_model([generate(seed, date(2026, 12, 16), notes) for seed in seeds], date(2026, 11, 1))
        for notes, seeds in sets
    ]
    rows = {
        "Companies": [str(len(seeds)) for _, seeds in sets],
        "Days with a note": [str(each["Key words"][3]) for each in figures],
        "Right with fixed rules": [f"{each['Fixed rules'][2] / each['Fixed rules'][3]:.0%}" for each in figures],
        "Right with key words": [f"{each['Key words'][2] / each['Key words'][3]:.0%}" for each in figures],
    }
    for name, cells in rows.items():
        assert f"| {name} | {' | '.join(cells)} |" in readme

    by_month = [
        close_without_model([generate(seed, date(2026, 12, 16)) for seed in seeds], month)["Key words"]
        for seeds in (range(61, 69), range(61, 65))
        for month in (date(2026, 11, 1), date(2026, 10, 1))
    ]
    shares = " | ".join(f"{right / required:.0%}" for right, required, _, _ in by_month)
    assert f"| The same, from a program that looks for key words | {shares} |" in readme
    development, test = (len(every_note(notes)) for notes in (DEVELOPMENT, TEST))
    assert f"There are now {development + test} more notes" in readme
    assert f"{development} are for improving the agent and {test} only for measuring it" in readme


def test_the_case_explained_step_by_step_is_the_recorded_one() -> None:
    """Every quote is what the model read or wrote, except the day written as a line, which is a table in the run."""
    recorded = json.loads((PAGE / "runs" / "close.json").read_text(encoding="utf-8"))["events"]
    sent = json.dumps([[event.get("sent"), event.get("arguments")] for event in recorded], ensure_ascii=False)
    explained = (PAGE / "how.js").read_text(encoding="utf-8")
    quotes = re.findall(r'quote: "([^"]+)"', explained)
    assert len(quotes) == 5
    assert [quote for quote in quotes if quote not in sent] == [quotes[1]]
    announced = re.search(r"announces (\d+) proposals, (\d+) were recorded", explained)
    answer = next(event for event in recorded if event["type"] == "answer")
    assert announced and {int(number) for number in announced.groups()} == {len(answer["proposals"])}


def test_the_calculator_uses_the_measured_costs() -> None:
    """The figures written in the page are the averages of the saved results, to two significant digits."""
    script = (PAGE / "how.js").read_text(encoding="utf-8")
    written = re.findall(r'name: "(\w+) 5\.5", question: ([\d.]+), close: ([\d.]+)', script)
    assert [name for name, _, _ in written] == ["Haiku", "Sonnet"]
    for name, question, close in written:
        files = [f"claude-{name.lower()}-5-5-low-{kind}.json" for kind in ("seed51", "seed52", "closes")]
        *asked, closed = (json.loads((PAGE.parent / "results" / file).read_text()) for file in files)
        average = sum(saved["summary"]["cost_per_question_usd"] for saved in asked) / len(asked)
        assert float(question) == pytest.approx(average, rel=0.02)
        november = closed["by_month"]["2026-11"]["cost_per_month_usd"]
        assert float(close) == pytest.approx(november, rel=0.02)
