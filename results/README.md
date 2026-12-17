# Results

Everything that was measured for the [README](../README.md), as the programs in `src/evaluation` and `src/simulation` saved it on 17 December 2026. The answers have the names as the manager reads them. The people do not exist.

| File | What is in it |
| --- | --- |
| `claude-haiku-5-5-low-seed51.json`, `…seed52.json` | 98 questions about each of two companies, 3 times each, with Haiku |
| `claude-sonnet-5-5-low-seed51.json`, `…seed52.json` | The same questions but one, about the same companies, once, with Sonnet |
| `claude-haiku-5-5-low-closes.json` | October and November of 8 companies, closed 3 times each, with Haiku |
| `claude-sonnet-5-5-low-closes.json` | The same months of 4 of those companies, closed once, with Sonnet |
| `claude-haiku-5-5-managers.json` | Conversations with simulated managers |
| `claude-haiku-5-5-attackers.json` | Conversations and notes of simulated attackers |

In each question, `problems` says what was wrong with the answer. In each close, `wrong_action`, `missed`, `not_needed` and `badly_written` do, `unsupported` lists the times of day, and the durations with hours and minutes, that no tool had returned, and `rejected_by_code` what the program sent back to the model.

The companies here have the first ten notes. A close of one with other notes is saved as `…closes-test-notes.json` or `…closes-development-notes.json`.

The number after `seed` is the company. The ones used to develop the agent were 1 to 5, and they are not here.
