# Screenshots

The images [`README.md`](../../README.md) shows: the mod in a Claude Code tab, and the web UI.
None comes from real numbers — text baked into pixels passes every text-level check, and a real
frame carries account addresses, project names and machine names.

| File | What it shows | Source |
|---|---|---|
| [`mod-standalone.png`](mod-standalone.png) | The mod standalone: the 5-hour session and the week from Claude Code itself | a VS Code tab, invented numbers |
| [`mod-monitor.png`](mod-monitor.png) | The mod over the monitor's probe: the session, the week and one model's week | a VS Code tab, invented numbers |
| [`mod-limit.png`](mod-limit.png) | A used-up window: the session past 100% | a VS Code tab, invented numbers |
| [`live.png`](live.png) | Live: two accounts, the session hero, the cascade, the remaining windows | `/` (default mock) |
| [`live-credits.png`](live-credits.png) | The cascade after the weekly pool runs out: credits, and credits withdrawn by the organization | `/?mock=credits` |
| [`history.png`](history.png) | History: one series across all accounts, reset boundaries, and both kinds of gap | `/history` |

## The mod images

They are captures of a real VS Code tab, since nothing renders a Claude Code tab without the
editor. The numbers are invented: for the capture, the mod in `../../mod/` gets a temporary
patch that is not in the tree — for `mod-standalone.png`, `engineWindows` in
`mod/hooks/register.tsx` returns fixed windows and `probeLog` returns `null`; for the other two,
`configFile` and `logFile` point at a folder holding a `.claude.json` with an invented account
and a `usage-samples.jsonl` with one invented record of it. The tab is zoomed in (`Ctrl` + `+`)
so the text is sharp, the capture is cut to the band, the status line and the prompt box, and
the prompt box holds no project's name. Take the patch out before committing the mod.

## Regenerate the web UI images

`VITE_MOCKS=1` replaces the API layer with `frontend/src/mocks/`; no backend and no database are
needed. The mock variants are listed at the top of `frontend/src/mocks/status.ts`.

```bash
cd frontend
npm ci
VITE_MOCKS=1 npm run dev          # http://127.0.0.1:5173/claude-usage/
```

Then, from a second shell, with any Chrome or Chromium build (`chrome` below stands for its
executable, `$OUT` for an **absolute** path to this directory — Chrome resolves `--screenshot`
against its own working directory, and a relative path fails with *"Failed to write file"*):

```bash
FLAGS="--headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=2 --virtual-time-budget=6000"
U=http://127.0.0.1:5173/claude-usage

chrome $FLAGS --window-size=1280,700 --screenshot="$OUT/live.png"          "$U/"
chrome $FLAGS --window-size=1280,640 --screenshot="$OUT/live-credits.png"  "$U/?mock=credits"
chrome $FLAGS --window-size=1280,850 --screenshot="$OUT/history.png"       "$U/history"
```

The window heights are chosen so the frame ends just under the last row — Chrome captures the
viewport, not the full page, so a taller window adds an empty strip and a shorter one cuts a row
in half. Re-check them after any layout change. At scale factor 2 the files come out
2560x1400, 2560x1280 and 2560x1700.

`--force-device-scale-factor=2` is what makes the text sharp on a high-DPI screen; without it the
images look soft at GitHub's rendering width.

## Before committing a new one

Look at every image with your own eyes. Grep reads PNG bytes, never the text drawn into them, so
an account address, a machine name or a local path can travel in a screenshot through any check
that only reads text. The mock data uses `example.org` addresses and machine names like `desktop`
and `laptop`; anything else in the frame does not belong in the repo.

The desk-panel images live next door in [`../handout/`](../handout/) and have their own recipe in
[`../PANEL-ALERT-HANDOUT.md`](../PANEL-ALERT-HANDOUT.md).
