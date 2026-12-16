# Rolda Copilot

Proof of concept of an AI agent for people who manage a team: they ask about clock-ins, hours and absences, and it only states what the data supports.

**Example:** you ask "who left Tuesday the 3rd open?" and it answers "Ana", because it looked it up in the data.

## What the PoC includes

1. A fictional company with anomalies and their correct answers.
2. An agent used from the terminal, with read-only tools.
3. An evaluation that compares models on accuracy, cost and response time.

It has no web interface, users or database, and it connects to no real system.

## Rules

- **Never real data**, neither customers' nor our own. Only the fictional company.
- **Code calculates the numbers**, not the model.
- **The model gets no names from the data**: tools return codes ("E1") and the program puts the name back when it shows the answer.
- **The agent depends on a tool interface**, not on where the data comes from.
- **The API key goes in `.env`**, which is never committed.

## The fictional company

```bash
uv sync
uv run python -m fictional_company --seed 1 --reference-date 2026-12-01
```

This writes two files to `data/`: `company.json`, which the agent may read, and `answers.json`, which only the evaluation reads. The same seed and reference date always give the same files.

The company has 3 workplaces (one of them in the Canary Islands time zone), 40 people and 13 weeks of clock-ins up to the day before the reference date. On the reference date itself it is 10:40 in Madrid: some people are working, some are on a break, some are late and some start later. These rules decide the hours:

- Expected time is the schedule without its unpaid break. Public holidays and approved absences expect nothing.
- A paid break counts as worked time.
- A night shift belongs to the day it starts.
- An open shift counts as no worked time, so it also lowers that person's balance.

## Ask the agent

Put the API key in `.env` as `ANTHROPIC_API_KEY=...`, and then:

```bash
uv run --env-file .env python -m fictional_company.ask "Who left Monday 2 November open?"
```

It prints the answer, the tools used, the tokens, the cost and the time. `--model` or `COPILOT_MODEL` choose the model.

It has four read-only tools: who is in right now, open days, hours and balance, and absences. Code calculates every figure, results show 20 rows at most with the real total, and the reason for a sick leave is never sent to the model.

**Names.** The people's names in a question are swapped for codes before anything is sent, and back in the answer. First names and full names are recognised whatever their case or accents. Two limits are accepted:

- A surname on its own is sent as written, because many surnames are everyday words.
- A name that nobody in the company has is sent as written, because the program cannot tell that it is a name.

**Where the code is.** `src/copilot` is the agent and knows nothing about the fictional company: it reads any source that implements `TeamData`. `src/fictional_company` is one such source.

## Development

Run the checks with `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`.

The work is in the [issues](../../issues): one PR per issue, with tests and CI.
