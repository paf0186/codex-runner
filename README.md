# codex-runner

Tools for running Codex jobs on this machine. They live in `~/codex-runner` (`~/astra` is a link to it, for older scripts),
and other tasks keep notes and workspaces in the same directory, so
`.gitignore` ignores everything except these files.

## run.sh

Runs one `codex exec` job in the foreground and records how it ended,
so a caller waiting on it (a harness background task) learns the
outcome.

    ~/codex-runner/run.sh NOTES_DIR WORKSPACE [PROMPT_FILE] [TIMEOUT_S]
    ~/codex-runner/run.sh --resume SESSION NOTES_DIR WORKSPACE PROMPT_FILE [TIMEOUT_S]
    ~/codex-runner/run.sh --attach PID NOTES_DIR
    ~/codex-runner/run.sh --usage

The prompt defaults to `NOTES_DIR/prompt.md` and the timeout to 21600
seconds. The job runs in `WORKSPACE` with `NOTES_DIR` also writable,
stdin closed and `--skip-git-repo-check`, and its final message goes to
`NOTES_DIR/final.md`. Each run logs to `NOTES_DIR/codex.N.log`. At the
end run.sh writes one line to `NOTES_DIR/status` and prints it: the
outcome, exit code, session id, tokens used, the plan's use (from
usage.py), the log path and the start of the final message.

| Outcome | Meaning |
|---|---|
| DONE | exited 0 with a final message |
| FILTERED | stopped by the provider's content filter |
| AUTH | the login was refused (401): a human must run `codex login` |
| LIMITED | stopped by the plan's rate limit |
| TIMEOUT | killed by the timeout |
| NO_FINAL | exited without a final message |
| FAILED | any other non-zero exit |

`--resume` continues a stopped job's session, with its context, given a
new prompt. The session id is in the status line. `--attach PID` waits
for a job started some other way to exit, then classifies the newest
`codex*.log` in `NOTES_DIR`; its exit code is not known, so the status
says `rc=unknown`.

`tokens=` is the total `codex exec` prints when it ends: input not
served from cache, plus output. A run that was stopped (TERM, the
timeout) prints none, so run.sh takes the last count the session
recorded in its rollout file (`runcost.py --tokens SESSION`), which
leaves out a request that was cut off in flight. When there is neither,
it says `tokens=unknown`; it does not say 0 for a run it could not
measure.

Environment:

- `CODEX_RUNNER_MODEL`: the model, default `gpt-6.3-astra`.
- `CODEX_RUNNER_EFFORT`: reasoning effort, default `xhigh`.
- `CODEX_RUNNER_SANDBOX`: `danger-full-access` (default), `workspace-write` or
  `read-only`.
- `CODEX_RUNNER_FAST=1`: the fast tier (`-c service_tier="priority"`),
  about twice the speed for more of the plan's use.
- `CODEX_RUNNER_SEARCH=1`: live web search (`-c web_search="live"`).
- `CODEX_RUNNER_EXIT=status`: run.sh's exit status says how the run
  ended (0 DONE, 10 FAILED, 11 NO_FINAL, 12 FILTERED, 13 AUTH, 14 LIMITED,
  124 TIMEOUT). Without it run.sh exits 0 once the status line is written.
- `CODEX_RUNNER_DAYBREAK=1`: adds `-c daybreak=true`. Daybreak refuses the
  default model, so set `CODEX_RUNNER_MODEL` too (for example `gpt-6.1-sol`).

run.sh lifts the `ulimit -v` cap, because Codex's code-mode host aborts
with SIGTRAP under one.

**Never edit run.sh in place.** Bash reads a running script by byte
offset, so an in-place edit changes what every running copy does next
(one re-ran Codex on 2026-10-15). Write the new version elsewhere and
`mv` it over run.sh.

## usage.py

    ~/codex-runner/usage.py           # weekly use, reset time, reset credits, tokens per day
    ~/codex-runner/usage.py --reset   # spend a reset credit, only once a limit is reached
    ~/codex-runner/usage.py --force   # query even when the guard below refuses

Asks a fresh `codex app-server` for `account/rateLimits/read` and
`account/usage/read` and prints one line. It refuses only when a codex
job is running and the login's access token expires within 48 hours
(or cannot be read), because the app server and the job might then
both refresh the token. Do not pass `--force` in that case.

## runcost.py

    ~/codex-runner/runcost.py NOTES_DIR...     # session id read from NOTES_DIR/status
    ~/codex-runner/runcost.py SESSION_ID...

Reads each run's rollout file under `~/.codex/sessions` and prints the
model, tool calls and how many of them were polls (`tail`, `wc -l`,
`sleep`, `write_stdin`), input and cached input tokens, and output
tokens. For models whose effect on the weekly meter was measured, it
adds an estimated share of the week. The `tokens=` in run.sh's status
line is not the input volume; this is.


Each `CODEX_RUNNER_*` setting also accepts its older name, `ASTRA_*`.
The directory was `~/astra` until 2026-12-29.
