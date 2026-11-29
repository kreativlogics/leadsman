# Changelog

## 0.2.0 (2026-11-29)

- The report no longer hides a check the model marked **fail** without evidence the script could confirm: it shows
  `fail (not confirmed)` and says it still blocks Ready. A pass or warn without confirmed evidence still shows
  `unverified`. The findings result carries `claimed` (the model's status) next to `status`.
- Renamed or removed code: when a symbol the ticket names is not found, `prepare` adds a `history` lead with the newest
  local commit whose change added or removed that name (`git log -S`, local history only, at most five per ticket,
  names of four characters or more, code-like names first, 10 seconds in all; a lookup that does not finish says so). A lead points the model at a commit to read; it is never evidence.
- A file found by its name now cites its first line with text, or no line for an empty file or one holding a private
  key, instead of line 1 with no text. The same applies to a file named by path without a line.
- `plugin.json` declares `engines: {"claude-code": ">=2.1.271"}` (plugin options need 2.1.271; Claude Code enforces
  the range from 2.1.323 and earlier versions down to 2.1.76 ignore the field).
- A `claude plugin eval` suite in `evals/` at the repository root.

## 0.1.0 (2026-11-25)

First release.

- `/leadsman:check`: reads a ticket (pasted, a GitHub issue through `gh`, or a link through a tracker connector you
  already have), looks up what it names in the repository, runs seven checks and gives one decision: Ready, Fix then
  ready, Ask, Duplicate, Close or Park.
- Every cited `file:line` is confirmed by a script (a committed file git tracks, line exists, a quote on or near it);
  unconfirmed evidence is dropped and code checks without it become unverified.
- Ticket, findings and report files stay in the plugin's data folder. The skills write ticket and findings text to a temp
  file with the Write tool and `save --from` copies it in, so ticket text never goes through the shell. `git` and `gh` run with a minimal environment.
- Duplicate and Close need a disproof by a fresh read-only agent; otherwise they become Ask.
- No git repository: the verdict is capped. Stale base: a banner with the `git fetch` to run. Never fetches.
- Overlap search over the repository's GitHub issues and pull requests (read-only `gh`).
- Instruction-like lines in the ticket are quoted in the report and not followed; secret values are masked.
- `/leadsman:config`: detect, presets (solo, standard, strict), layered config where a project file can only tighten,
  tracker status mapping with confidence, and a doctor.
