# usage-limits — the limits above the prompt

A Claude Code mod (a plugin of function hooks) that shows the usage-limit windows the probe
last measured, inside the Claude Code tab:

- **the band above the prompt** — one row per window: its name, the percent, a bar that fills the
  row, and the reset (`reset in 4 d 2 h`);
- **the status line** under it — the same windows in one line, the reset of the most used one,
  and the age of the reading at the end (`Week 20% · Fable 21% · reset in 4 d 2 h · 1 min ago`).

It is an overlay, nothing more. It **measures nothing and sends nothing**: it reads the last
successful record the probe appended to its local log and draws it. The probe, the server and
the panel are untouched by it.

## What it reads

| File | What it takes | Why |
| --- | --- | --- |
| `usage-samples.jsonl` in the probe's directory (`%LOCALAPPDATA%\claude-usage-monitor` on Windows, `~/.local/state/claude-usage-monitor` elsewhere) | the newest `ok` record of the logged-in account, read from the last 64 kB of the file (1 MiB when that holds none) | the numbers |
| `.claude.json` in `CLAUDE_CONFIG_DIR`, else the home directory | `oauthAccount.accountUuid` and `organizationUuid`, nothing else | whose record to show — one log holds every account on the machine (AGENTS.md rule 7) |

It never reads `.credentials.json` and never calls `api.anthropic.com` (rule 1). It reads again
every 30 s, and only a file whose size or time changed.

## What it shows, and what it does not

- Rows come from `limits[]` only: the session, the week, a week per model (`Fable`). Spend and
  credits stay on the panel and the web UI.
- Which windows exist comes from `usage_raw`; the values from `usage`. The probe drops a window
  whose boundary passed from `usage`, so a missing window there is not a window the plan lacks.
- A number that was measured stays, with what it is worth beside it: the reading's age at the
  end of the status line, and `reset has passed` when the boundary went by after it (rule 4).
  A window never measured says `unknown` and has no bar. Nothing unknown is drawn as `0%`.
- With no record: `waiting for the first limits reading`. With records of another account only:
  `no reading for this account yet`.
- It does nothing in the probe's own `claude -p "/usage"` child (`CUM_PROBE_CHILD`).

## Appearance

A mod cannot learn the editor's theme, so the colours follow the `appearance` option (`dark`,
the default, or `light`), set in `/config`. Only the dark one has been seen in a VS Code tab; the
light one, the terminal and the other surfaces are covered by the tests alone.

The status line's width is never told to a mod. It is taken as 1.5 × the band's columns, less
the host's prefix — measured on a VS Code tab, where the line's font is narrower than the band's
cells. When the line does not fit, the reset goes first, then windows from the end as `+N`; the
age always stays.

## Checking it

```bash
claude plugin validate mod     # manifest, hooks, and the type check once the engine laid its types
claude plugin test mod         # tests/*.test.ts(x), on a disk, a clock and an environment in memory
```

To see it live, load the folder in a session: `claude --plugin-dir mod`, or put it where a
session hot-loads mods. `claude plugin validate` type-checks only where the engine has laid its
types in `.claude-plugin/types/`, which happens the first time a session loads the mod.
