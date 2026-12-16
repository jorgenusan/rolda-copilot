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

The work is in the [issues](../../issues): one PR per issue, with tests and CI.
