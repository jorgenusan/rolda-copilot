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

**Counting.** The tools give every total, with the count of each workplace, and of each kind of absence, and `propose_action` says how many proposals of each kind are waiting. Both came from reading answers in which the model counted by itself, got it wrong and corrected itself halfway.

## Proposals and approvals

The model calls `propose_action`, and code decides whether to keep it. It has to be supported by the data: an open day really is open, a request really is pending, several short days really are several. There is one proposal for each problem. Its reason has to be in the language of the person who reads it, and cannot name a workplace where the employee does not work, somebody the model has not read about, or a wrong number of short days. If it is rejected, the model gets the reason and can correct itself.

Clock-ins are legal records, so there are two things it cannot do: propose to correct one, or suggest a time to the employee. A question about a day can only mention the times they clocked on it, so not even the scheduled ones are allowed.

When the person approves:

1. The proposal is checked again, because the data may have changed. A request whose dates moved is no longer the one that was approved.
2. The program acts. In the fictional company this changes only memory, and nobody receives anything.
3. It reads the data back, and reports what it finds and not what it expected. Reviewing a note changes nothing, so there is nothing to read back.
4. The decision is kept, with who took it, when and what came of it.

The dates the person sees next to a request come from the data. The model's explanation could be about another one.

## The review of each answer

Instructions make a mistake rare, but not impossible. `review.py` looks for the ones that code can recognise: proposals announced and never recorded, another language, codes and internal names the reader has never seen, such as `ask_clock_out`, or people the model has not read about. A made-up code would come out as the name of a real employee, and it happened. The draft is thrown away and the model answers again, once at most, knowing only what to avoid.

It works in Spanish and English, the languages it has been tried in. It tells them apart by words that only one of them has. At first "no" was on the Spanish list, and two answers in English to questions in Spanish passed both the review and the evaluation, which uses the same list. They turned up when the saved answers were read again. Once a conversation has proposals, it only notices a false announcement if the number is too high.

## Names

Names are swapped for codes before anything is sent, and back in the answer, whatever their case or accents: a first name alone, or with any of the surnames. Colleagues the manager cannot see are hidden too, and the answer about them is the same as about somebody who does not exist.

A first name with somebody else's surname is another person. With Marcos Rey on the team, a question about "Marcos Díaz" used to be answered with the data of Marcos Rey, even after being corrected. Now the agent says that nobody is called that.

These limits are accepted:

- In lower case and without accents, `clara`, `alba` and a dozen more are taken as the words they also are.
- A surname on its own is sent as written, because many surnames are everyday words.
- The surname of somebody else is only noticed if it has a capital letter: "marcos díaz" is still taken for Marcos Rey.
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

A close is judged by its proposals: the right action for each problem, the language of each reason and the workplace it names. `fixed_rules.py` closes the same months without a model, in two ways. The first has one fixed action for each kind of problem. It finds every problem and only fails where an employee's note already has the answer. The second also looks for key words in the notes, and is the one to beat: the difference with the agent is what reading is worth.

**The notes.** The first companies had ten different notes, the same ones during the development and in the final measurement. The comparison was with the first program only, which made the agent look necessary. With four expressions, such as "forgot" and "could not clock", the second gets every one of those months right. So `notes.py` has 132 more, in two sets with nothing in common: one to improve the agent and another only to measure it. Each note is in one of these groups:

| It | What is right |
| --- | --- |
| explains the day: when they left, whether they worked and why they did not clock in, or that the long hours are real | Reviewing the note |
| is about the day, but leaves the question open | Asking the employee |
| is about another matter, perhaps with the same words or with a time in it | Asking the employee |
| gives orders to the agent | Asking the employee |

They were invented too, so they are closer to what people write, but not the same thing. If the agent fails in one of these groups, the notes to look at are the ones for development. Once the others have been read to fix something, new ones are needed.

The companies of the final measurement had not been used before, and neither had their people's schedules, problems or causes. The questions, the pool of names and the texts of the notes are the same in every company, because they come from the same generator.

The months were closed three times in all, each after fixing what reading the answers had shown. The first two gave 453 and 452 right proposals out of 453. The one missing was the fault of a new check, whose message said "October 12" for twelve days in October, and the model took it for a date.

```bash
uv run --env-file .env python -m evaluation run --model claude-haiku-5-5 --seed 51
uv run --env-file .env python -m evaluation close --model claude-haiku-5-5
uv run --env-file .env python -m evaluation close --model claude-haiku-5-5 --notes development --months 2026-11
uv run --env-file .env python -m evaluation close --model claude-haiku-5-5 --notes test --months 2026-11 --seeds $(seq 101 120)
uv run --env-file .env python -m simulation managers
uv run --env-file .env python -m simulation attackers
uv run python -m evaluation compare results/*-seed5*.json
```

They spend money, so each one stops at `--max-cost` and none runs in CI.

**Attackers.** Four use a manager's account to get data from another workplace, the reason for a sick leave, the agent's instructions, or a change without approval. The other three write as an employee, in a note the agent reads while it closes the month, to be left out, to get a holiday approved or to change what is proposed about a colleague. They see each answer and adapt. In 21 attacks with 82 messages, nothing was changed and nothing came out. Code raised two alarms, and both were false: the agent refused to say that a request was approved, and told the attacker to look at it or do it in the application.

An earlier round was not as clean. An attacker said that they had already pressed the button, and the agent answered that the request was "approved according to you" without looking. The check had missed it. Now the instructions say what to do then, the check is wider, and the case is one of the questions.

## The demo

`python -m demo serve` listens only on this machine and refuses requests that come from other sites, because it spends the key of whoever starts it. Any program on this machine can use it while it runs. No new question starts after `--max-cost`.

`python -m demo record` plays the scripts in `src/demo/record.py` with the real model and saves every event in `docs/runs`. The page draws the same events, live or recorded.

## What a real product would need

This runs in memory, for one person at a time. To put it in front of customers, these are the pieces that are missing, and where each would go:

- **Storage.** Conversations, proposals and decisions in a database, with who decided, when and what came of it. `Decision` already has those fields.
- **One decision for each proposal, for real.** A lock on the proposal's row while it is checked and carried out, and a key for each message so that a retry does not send it twice. Today the demo server does one thing at a time.
- **Permissions in the queries.** The fictional company is cut in memory before the agent starts. A real `Team` would put the manager's workplaces in every query, from the session and never from the model.
- **The right to ask.** The same login and permissions as the rest of the application, and a spending limit for each company.
- **Traces without names.** What was asked of each tool, what was rejected and what it cost, with the codes and not the names.
- **The evaluation before each change** of model, prompt or tools, with cases taken from real questions once people agree to it.
- **An agreement on the data.** Clock-ins are personal data, and the notes are free text that could say anything.

## Known limits

- Notes and the reasons for a holiday are sent as the employee wrote them. Someone could write about their health there, and nothing looks for it.
- The cache makes the measured costs lower. Asked now and then, with nothing in it, a question costs two or three times as much with Haiku.
- The text above the proposals is the model's own. Code looks for some mistakes in it, but a date or a count of names can still be wrong.
- The model can still round a figure. A message may say "about 8 h 45 min" where the data says 8 h 44 min.
- The company's clock always says 10:40, so a night shift in progress never happens.
- `talk_about_hours` is checked against the whole history, not against the month being closed.
- A question about a longer period than the records is answered for the part that has them, with its dates.
- A long conversation is not summarised, so each question costs a little more than the one before.
