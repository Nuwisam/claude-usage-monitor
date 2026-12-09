# usage-limits — the limits above the prompt

A Claude Code mod (a plugin of function hooks) that shows your usage-limit windows inside the
Claude Code tab:

- **the band above the prompt** — one row per window: its name, the percent, a bar that fills the
  row, and the reset (`reset in 4 d 2 h`);
- **the status line** under it — the same windows in one line, the reset of the most used one,
  and the age of the reading at the end (`Week 20% · Fable 21% · reset in 4 d 2 h · 1 min ago`).

It **measures nothing and sends nothing**. It draws numbers that are already on the machine.

## Install

At the prompt of a Claude Code session in a terminal:

```
/plugin install usage-limits --marketplace Nuwisam/claude-usage-monitor
```

Or from a shell:

```bash
claude plugin install usage-limits --marketplace Nuwisam/claude-usage-monitor
```

Answer `y` to add the marketplace and keep the user scope: the mod then loads in every session
started after, the VS Code tabs included — and in tabs already open, which pick it up without a
restart. To take it away:

```bash
claude plugin uninstall usage-limits
claude plugin marketplace remove usage-monitor
```

That leaves a copy in `~/.claude/plugins/cache/usage-monitor`, which can be deleted.

## Two modes

The mod picks one by itself, by what is on the machine.

**Standalone** — the mod alone. The numbers are the windows Claude Code took from the last reply
in this tab (`five_hour`, `seven_day`; whichever the account has). Nothing is read from disk but
one check that the probe's log is absent. A new tab shows `waiting for the first limits reading`
until its first reply; a tab that sat idle shows the numbers of its last reply, with their age.

**With the monitor** — when the [probe](../client/README.md#installation) runs on the machine,
the mod reads its log instead, which holds every window, a model's own week included, measured
about a minute after any tool call in any tab:

| File | What it takes | Why |
| --- | --- | --- |
| `usage-samples.jsonl` in the probe's directory (`%LOCALAPPDATA%\claude-usage-monitor` on Windows, `~/.local/state/claude-usage-monitor` elsewhere) | the newest `ok` record of the logged-in account, read from the last 64 kB of the file (1 MiB when that holds none) | the numbers |
| `.claude.json` in `CLAUDE_CONFIG_DIR`, else the home directory | `oauthAccount.accountUuid` and `organizationUuid`, nothing else | whose record to show — one log holds every account on the machine (AGENTS.md rule 7) |

A record of the account you are signed in to wins, however old: its age says what it is worth,
and the rows never swap sources by a threshold. So a probe that stopped measuring, or a log left
behind after the probe was removed, keeps its old rows with their age — delete the log when you
remove the probe. With records of another account only, the mod falls back to Claude Code's own
numbers, and with none of those either says `no reading for this account yet`.

Either way it never reads `.credentials.json` and never calls `api.anthropic.com` (rule 1). It
looks again every 30 s, and after every reply.

## What it shows, and what it does not

- Limit windows only: the session, the week, a week per model. Spend and credits stay on the
  panel and the web UI.
- With the monitor, which windows exist comes from `usage_raw` and the values from `usage`: the
  probe drops a window whose boundary passed from `usage`, so a missing window there is not a
  window the plan lacks.
- A number that was measured stays, with what it is worth beside it: the reading's age at the
  end of the status line, and `reset has passed` when the boundary went by after it (rule 4).
  Standalone, the age is the time of the reply that brought the numbers; when the mod loads into
  a session that already has them, it says `age unknown` until the next reply. A window never
  measured says `unknown` and has no bar. Nothing unknown is drawn as `0%`.
- It does nothing in the probe's own `claude -p "/usage"` child (`CUM_PROBE_CHILD`).

## Appearance

A mod cannot learn the editor's theme, so the colours follow the `appearance` option (`dark`,
the default, or `light`), set at install or in `/config`. Only the dark one has been seen in a
VS Code tab; the light one, the terminal and the other surfaces are covered by the tests alone.

The status line's width is never told to a mod. It is taken as 1.5 × the band's columns, less
the host's prefix — measured on a VS Code tab, where the line's font is narrower than the band's
cells. When the line does not fit, the reset goes first, then windows from the end as `+N`; the
age always stays.

## Checking it

```bash
claude plugin validate .       # from the repository root: the marketplace file
claude plugin validate mod     # manifest, hooks, and the type check once the engine laid its types
claude plugin test mod         # tests/*.test.ts(x), on a disk, a clock and an environment in memory
```

To see a change live, load the folder in a session: `claude --plugin-dir mod`. `claude plugin
validate` type-checks only where the engine has laid its types in `.claude-plugin/types/`,
which happens the first time a session loads the mod.
