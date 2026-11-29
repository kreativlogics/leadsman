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

Security:

- `git` and `gh` are found on PATH alone and run by absolute path. The current folder, relative PATH entries and
  folders inside the repository are skipped, so a `git.exe` or `gh.exe` committed to a repository never runs on
  Windows; a tool found only there is refused, and `doctor` says why. `gh` starts outside the repository when
  `--repo` names it.
- A tracked symlink found by its name is followed only to a tracked file, so an ignored `.env` or key file behind it
  is never shown.
- Private keys: SSH2 and PuTTY key files are detected like PEM ones (one shared detector), and their pasted blocks are
  masked. A placeholder word such as "example" in or after a key block no longer turns its masking off, and a block
  without an END line is hidden up to where its key lines stop instead of to the end of the text.
- The report masks each field after every cut and each report entry on its own, so a mask can no longer span fields,
  hide the checks table or un-fence model-written text. Newlines and control characters go before masking.
- `cfgtool` prints config notes and errors with control characters as spaces and unmapped status names as JSON, and a
  `status_map` error quotes the name, so config or tracker text cannot forge output lines.
- Looking for secrets in a ticket is linear and keeps at most 256 values; `issue` cuts the issue before the scan.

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
