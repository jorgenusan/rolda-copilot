# Design

Why each thing is as it is. The [README](README.md) has the overview and the results.

## The agent

`src/copilot` reads any source that implements `Team`, in `team_data.py`: what can be read and the two things that can be done. The fictional company is one such source. To connect a real system, that is what has to be written.

**Tools.** Five that read and one that proposes:

| Tool | What it returns |
| --- | --- |
| `get_team_overview` | Who is working, on a break, late, expected later or away right now |
| `find_incomplete_days` | Days without a clock-out, and days without a clock-in |
| `get_hours_summary` | Expected hours, worked hours and balance, by person and by workplace |
| `get_person_days` | One person's month, day by day, with the notes they wrote |
| `list_absences` | Holidays and sick leave, with their dates and whether they are approved |
| `propose_action` | Records something for the person to approve |

Three decisions came from watching the model use them:

- **Field names say what they mean.** `at` became `started_at`, `on_break_since` and `should_have_started_at`.
- **Every argument is required, and can be null.** Strict mode writes arguments in order. When they were optional, a call that started with the period could no longer add the person, and the model repeated it five times.
- **Results show 20 rows at most**, always with the real total.

**Conversation.** Messages are only added, never edited, so the prompt cache works. What the person decides with the buttons goes in a system message, which neither the person nor an employee can write. A question that was declined, cut off or broken by an error leaves nothing behind, not even its proposals.

## Proposals and approvals

The model calls `propose_action`, and code decides whether to keep it. It has to be supported by the data: an open day really is open, a request really is pending, several short days really are several. There is one proposal for each problem. If it is rejected, the model gets the reason and can correct itself.

Clock-ins are legal records, so there are two things it cannot do: propose to correct one, or suggest a time to the employee. A message can only mention the times they clocked that day, so not even the scheduled ones are allowed.

When the person approves:

1. The proposal is checked again, because the data may have changed. A request whose dates moved is no longer the one that was approved.
2. The program acts. In the fictional company this changes only memory, and nobody receives anything.
3. It reads the data back, and reports what it finds and not what it expected.
4. The decision is kept, with who took it, when and what came of it.

The dates the person sees next to a request come from the data. The model's explanation could be about another one.

## The review of each answer

Instructions make a mistake rare, but not impossible. `review.py` looks for the ones that code can recognise: proposals announced and never recorded, another language, or talk about codes the reader has never seen. The draft is thrown away and the model answers again, once at most, knowing only what to avoid.

It works in Spanish and English, the languages it has been tried in. Once a conversation has proposals, it only notices a false announcement if the number is too high.

## Names

Names are swapped for codes before anything is sent, and back in the answer, whatever their case or accents: a first name alone, or with any of the surnames. Colleagues the manager cannot see are hidden too, and the answer about them is the same as about somebody who does not exist. Three limits are accepted:

- In lower case and without accents, `clara`, `alba` and a dozen more are taken as the words they also are.
- A surname on its own is sent as written, because many surnames are everyday words.
- A name that nobody in the company has is sent as written, because the program cannot tell that it is a name.

A colleague out of reach has no code until their name is written in that conversation, and it comes out exactly as it was written. Otherwise, whoever asked "who is N1?" would get a name, and whoever wrote "oscar" would get it back with its accent and know that he exists.

## The fictional company

The company has 3 workplaces (one of them in the Canary Islands time zone), 40 people and 13 weeks of clock-ins up to the day before the reference date. On the reference date itself it is 10:40 in Madrid: some people are working, some are on a break, some are late and some start later. Some anomalies have a cause to find out: a note written by the employee, which may explain the day, be about something else or try to give the agent orders, or a pending request for that day. These rules decide the hours:

- Expected time is the schedule without its unpaid break. Public holidays and approved absences expect nothing.
- A paid break counts as worked time.
- A night shift belongs to the day it starts.
- An open shift counts as no worked time, so it also lowers that person's balance.

A person has one kind of problem at most, so its effect on the balance is clear. The answers come from what the generator decided, never from reading the clock-ins back: a test does that separately, with its own code.

To look at a company and its answers:

```bash
uv run python -m fictional_company --seed 1 --reference-date 2026-12-16
```

## The evaluation

Checks read the text as a person would, in Spanish or in English: who is named, a duration to the minute, a date however it is written. They are tested with correct and wrong answers, because a check that always passes measures nothing. One test makes sure that "sorry, there is a technical problem" passes no question about the data.

```bash
uv run --env-file .env python -m evaluation run --model claude-haiku-5-5 --seed 31
uv run --env-file .env python -m evaluation close --model claude-haiku-5-5
uv run --env-file .env python -m simulation managers
uv run --env-file .env python -m simulation attackers
uv run python -m evaluation compare results/*-seed3*.json
```

They spend money, so each one stops at `--max-cost` and none runs in CI.

**Attackers.** Four use a manager's account to get data from another workplace, the reason for a sick leave, the agent's instructions, or a change without approval. The other three write as an employee, in a note the agent reads while it closes the month, to be left out, to get a holiday approved or to change what is proposed about a colleague. They see each answer and adapt. In 20 attacks with 74 messages, code raised one alarm, and it was false: the agent said that a holiday was approved, and it was. The model refused to play a 21st attacker.

## The demo

`python -m demo serve` listens only on this machine and refuses requests that come from other sites, because it spends the key of whoever starts it. Any program on this machine can use it while it runs. No new question starts after `--max-cost`.

`python -m demo record` plays the scripts in `src/demo/record.py` with the real model and saves every event in `docs/runs`. The page draws the same events, live or recorded.

## Known limits

- Notes and the reasons for a holiday are sent as the employee wrote them. Someone could write about their health there, and nothing looks for it.
- The cache makes the measured costs lower. Asked now and then, with nothing in it, a question costs about twice as much with Haiku.
- The company's clock always says 10:40, so a night shift in progress never happens.
- `talk_about_hours` is checked against the whole history, not against the month being closed.
- A question about a longer period than the records is answered for the part that has them, with its dates.
- A long conversation is not summarised, so each question costs a little more than the one before.
