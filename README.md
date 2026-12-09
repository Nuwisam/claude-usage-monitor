# Claude Usage Monitor

**Your Claude usage limits right above the prompt in Claude Code.** One command installs it and
nothing else has to run: the session, the week and when each resets, in the tab you are already
typing in.

![A Claude Code tab in VS Code: above the prompt, the 5-hour session at 42% and the week at 27%, each with a bar and its reset; under them one status line that ends in the reading's age](docs/screenshots/mod-standalone.png)

## 🧩 Install it

At the prompt of a Claude Code session in a terminal:

```
/plugin install usage-limits --marketplace Nuwisam/claude-usage-monitor
```

Or from a shell:

```bash
claude plugin install usage-limits --marketplace Nuwisam/claude-usage-monitor
```

Answer `y` to add the marketplace and keep the user scope. From then on it is in every Claude
Code session you start, the VS Code tabs included; a new tab fills in after its first reply.
The colours are tuned for a dark editor theme: for a light one, set `appearance` to `light` in
`/config`. What it reads, and why it sends nothing: [`mod/README.md`](mod/README.md).

## 🔀 Two modes

| | Standalone | With the monitor |
| --- | --- | --- |
| What runs | the mod alone | the mod and the monitor's probe |
| Numbers from | Claude Code itself: the last reply in this tab | the probe's log on this machine |
| Windows | what Claude Code reports: the 5-hour session, the week | all of them, a model's own week included |
| How fresh | after each reply in this tab | about a minute after any tool call, in any tab |

Nothing to switch: when the probe's log holds a reading of the account you are signed in to,
the mod shows it; otherwise it shows what Claude Code reports.

![The same band with the monitor's probe running: the 5-hour session at 63%, the week at 34% and the week of one model, Fable, at 41%](docs/screenshots/mod-monitor.png)

The probe needs no server: with no configuration it measures and keeps its log on the machine,
nothing more. Installing it: [`client/README.md`](client/README.md#installation).

![A used-up window: the 5-hour session at 100%, its number in the accent colour and its bar full, an hour to its reset](docs/screenshots/mod-limit.png)

## 🖥️ And the monitor, for every account and machine

**Your Claude limit on a small screen next to the monitor.** Always lit, always current — no tab
to open, no page to refresh, nothing to click. You just glance at it. And on a second screen, if
you like: what every one of your Claude Code sessions is doing. The monitor is the rest of this
repository, and it runs on a server of your own.

![The desk panel: two accounts, the session, the week, a model's own weekly window, credits, time to reset](docs/handout/bands-no-alert-wide.png)

## 🖥️ The panel is the whole point

A browser can tell you how much you have used. It cannot tell you *while you are working* — you
have to stop, switch, look, come back. A small USB display beside the keyboard removes that
whole loop: the number is simply in your field of view, the way a clock is. Two sizes of glass
carry it — 480 × 320 and 1280 × 720, the latter shown here — and the layout is drawn for
each, not scaled between them. A third, a wide strip, is for
[the sessions](#-and-what-every-session-is-doing).

What is on the glass, per account:

- ⏳ **The 5-hour session, where the account has one, and the weekly window,** each as a
  percentage and a bar. On an account with no 5-hour window (Ultra since 2026-10-31) the week
  takes the session's slot.
- 🧩 **A model's own weekly limit** — Fable today — when the account has one, on a rung of its
  own. It is picked by kind and labelled from the data, so the next model appears by itself.
- 🕐 **A live countdown to the reset** — seconds under an hour, so "wait it out or push on?"
  is a look, not a calculation.
- 💳 **Credits,** once a weekly pool is exhausted and the work starts costing money.
- ⚡ **A ticking second hand.** The panel redraws every second and repaints only what changed;
  a fresh measurement lands within about a minute of your last tool call.
- 🔎 **The age of the reading, always shown.** If a machine has gone quiet, the panel keeps the
  last measured number and says how old it is. It never invents a comfortable 0%.

Two accounts fit at once — say your own Max and a Team seat — each with its own machine and its
own reset clock. Hardware, wiring, `panel.json` and how to tell two identical units apart:
[`panel/README.md`](panel/README.md#installation).

## 🔔 It also tells you when Claude is waiting for you

![The panel showing two sessions waiting for a person: a question and a plan](docs/handout/card-pair-wide.png)

A stalled session looks exactly like a working one from across the room. When Claude is waiting on
a question, a permission or a plan to accept, the panel says so — which project, what kind of
block, and how long it has been sitting there — and the sessions can be running on entirely
different machines. Walking to the kitchen no longer costs twenty idle minutes. The design, in
pictures: [`docs/PANEL-ALERT-HANDOUT.md`](docs/PANEL-ALERT-HANDOUT.md).

## 🗂 And what every session is doing

![The 9.2-inch strip: ten Claude Code tabs as tiles, three of them waiting for a person, three working, four finished](docs/handout/tiles-ten-wide.png)

Ten tabs are ten things to keep track of, and the editor shows you one. A 9.2-inch strip gives
every Claude Code tab open in VS Code a tile of its own, so you know which one needs you before
you go looking for it.

- 🚦 **Who needs you, at a glance.** A permission, a question or a plan stands out by color and by
  shape; work is quiet, and *your turn* quieter still. Each has a timer.
- 🛠 **What it is doing, and what it did just before.** The command or the file in hand, the steps
  that led there and, when it is your turn, the last thing Claude said.
- 🤖 **Its agents, one row each,** with what every one of them is at — or, with none, the commands
  left running in the background.
- 🧠 **The mode, the model, its effort and the context,** in tokens. Past a threshold you choose,
  the count lights up.
- 🧱 **Always where you left it.** Tiles keep the order you opened the tabs in and move only when
  one is opened or closed. Up to six share the whole strip; twelve fit.

All of it is read from files already on the machine; none of it goes anywhere. Up close:
[`panel/README.md`](panel/README.md#session-tiles).

## 🌐 A web UI, for when you want the detail

![The Live view: two accounts, the current session, the cascade and the remaining windows](docs/screenshots/live.png)

Everything the panel has no room for: every window and bucket Anthropic reports, not just the two
that matter most, plus what happens after a window runs out — paid credits first, then a hard
stop, shown as the ladder it actually is.

![The cascade after the weekly pool is exhausted: credits, then the hard block](docs/screenshots/live-credits.png)

Above, the end of the ladder on two accounts. On the right the weekly pool is exhausted and the
credits have reached their ceiling — the next stop is a hard block. On the left the organization
has switched credits off, and the tile says so, instead of showing a silent zero.

## 📈 And history, if you like charts

![The History view: one series across accounts, with reset boundaries and gaps marked](docs/screenshots/history.png)

The last 6 hours, 24 hours, 7 or 30 days, one series at a time across every account. Gaps are
drawn as gaps — a period with no measurements looks different from a period of no usage, and the
legend says which is which.

## ✨ Whichever screen you look at

- 📊 **All your accounts at once.** Max, Team, work, private — whichever ones you sign in to.
  They are recognized by themselves; there is nothing to label, and switching accounts mid-day
  does not confuse the history.
- 💻 **Every machine you work on.** Desktop, laptop, a box you SSH into — each one reports into
  the account it is signed in to, so the number on the glass is the account's, not one
  machine's guess at it.
- 🤫 **A number you can trust.** When a reading is old or missing, it says so. It never shows a
  confident 0%, because that is exactly the number you would act on.

## 🔒 Is this safe for my account?

- **The mod only reads.** Standalone, it shows the numbers Claude Code already holds for the
  session; with the probe, the probe's log on the machine. It sends nothing and uses no token.
- **Nothing is ever sent to Anthropic's API.** The number is read from Claude Code itself, which
  already knows it.
- **Your login token is never used to log in anywhere.** It is not sent, not copied, and the
  refresh mechanism — the usual way people lose an account to a tool like this — is never
  touched. [Details](#how-the-measurement-is-taken).
- **Asking about the limit does not spend the limit.** Measured: zero model turns, zero cost.
  [How that works](#what-we-do-instead).
- **Your own machine, your own server.** Nothing goes to a third party;
  [without a server](#installing-the-client-on-a-new-machine) the probe just writes a local log.
- **The session tiles only read,** and only files already on this machine: no token, no request.
  They do put commands and replies on a screen on your desk, so mind who can see it.

## 🚀 Try it

Your own server, two commands ([the details](#server-deployment)):

```bash
cp .env.example .env      # MARIADB_*, AUTH_MODE, INGEST_TOKENS
docker compose up -d --build
```

Then connect a machine — requirements, tokens and hooks, step by step:
[`client/README.md`](client/README.md#installation).

And the screen on the desk, which is the part worth doing: an AX206 USB display, a Turing-style
serial panel or a TURZX, plugged into any machine that can reach the server —
[`panel/README.md`](panel/README.md#installation). The session tiles want a TURZX 9.2" on the
Windows machine VS Code runs on.

---

The rest of this file is the engineering side: what is built, why it is built this way, and how
to run it.

## How the measurement is taken

Data is collected by a probe run from a Claude Code hook **on the user's machine**. The probe
**sends no request to `api.anthropic.com`** — the measurement is delegated to Claude Code itself
(`claude -p "/usage"`, zero limit consumption), and the probe reads the result off disk, then sends
the monitor just that measurement.

No token ever leaves the machine, and **none is used to authenticate anything** on our side: the
request is made by the first-party client with its own, self-refreshing token. The token endpoint
is never called, so the main vector for losing an account — rotation of the one-time refresh
token — does not apply here at all.

## Status

| Piece | State |
|---|---|
| Claude Code mod — limits above the prompt, standalone or over the probe | working; seen in VS Code with a dark theme, the rest covered by tests |
| Probe + hooks (12 events, `async`) | working |
| Backend + MariaDB in Compose | working |
| Authorization gate: `none` / `header` / `verify` | working |
| Read API, contract v4 | working |
| UI — **Live** and **History** | working |
| Desk panels over SSE — AX206, Turing rev A and TURZX 5.2" | working |
| "Claude is waiting for you" alert — toast plus card, and a marker on the panel | working; four card layouts depending on the number of blocks |
| Session tiles on a TURZX 9.2" — a tile per Claude Code tab in VS Code | working; Windows, local files, undocumented formats |

Diagnostics (events, batches, machines, raw payloads) were deliberately left at `curl` —
see [docs/API.md](docs/API.md) § 10.

Panels: installation, `panel.json`, and **identifying a unit by its USB port chain** (`port_path`,
`--list`, `--identify`) — [`panel/README.md` → Installation](panel/README.md#installation).

A typical deployment puts this behind a reverse proxy with SSO, but that's one of three options,
not a project assumption. Installing it on your own machine needs nothing in front of the backend.

## Architecture

```
machine running Claude Code                          server
┌───────────────────────────────┐
│ 12 hooks (async), incl.       │
│PostToolUse, PermissionRequest │
│        ↓                      │      HTTPS + Bearer + X-Ingest-Key
│ client/usage-probe.py         │ ───────────────────────────────────►  Apache
│ · delegates `claude -p /usage`│                                         │
│ · reads cache + stdout        │       /claude-usage/api/ingest        ──► backend
│ · 60 s throttle               │       /claude-usage/api/session-alert ──► backend
│ · spool on failure            │       /claude-usage/api/*             ──► backend (gate)
│ · blocked-session alert       │       /claude-usage/                  ──► backend (statics)
└───────────────────────────────┘                          ┌──────────────┴──────────────┐
                                                            │ backend  FastAPI :8000       │
                                                            │   + built frontend           │
                                                            │ mariadb  (internal network)  │
                                                            └──────────────────────────────┘
```

The session tiles take a **second, local path**, and the server has no part in it:

```
machine running VS Code
┌──────────────────────────────────────────────────────────────┐
│ ~/.claude/sessions/*.json       which tabs, since when, busy │
│ ~/.claude/projects/**/*.jsonl   what each one is doing       │──► panel, session tiles
│ …/session-status/*.json         what each one waits for      │
└──────────────────────────────────────────────────────────────┘
```

**Two containers, not three.** The backend serves the UI statics (the `node` stage in its
Dockerfile builds them). A separate nginx with `auth_request` hides a trap: `$scheme`
inside the container is `http` and `$request_uri` carries no prefix — so the return after login
lands on the service's root. Here the gate is the backend itself, building `redirect_url` from
explicit `PUBLIC_ORIGIN` + `APP_BASE_PATH`.

## Why this way, not another

Approaches tried and rejected:

- **Statusline hook** — would be free (zero API calls), but **does not work in the VS Code
  extension**; it's a CLI/TUI-only feature ([#55643](https://github.com/anthropics/claude-code/issues/55643),
  closed as `not_planned`). The reference repo is built on exactly this mechanism, which is
  precisely why it isn't a path for us. It also only gives `five_hour` and `seven_day` — no
  cascade, no dollar quotas, no `is_active` and no `severity`.
- **Server-side poller** — would require holding tokens and **rotating the refresh token**,
  which is exactly what causes account loss.
- **Parsing local JSONL** — inaccurate **as a measurement of usage**; CCUM issue #202 documents a
  1.4% vs 12% gap against the server. The session tiles do read transcripts, for what a session
  is *doing*.
- **Calling `/api/oauth/usage` directly** — worked (probe version 2), but required using the
  OAuth token and impersonating `User-Agent: claude-code/…`. Anthropic's terms forbid using
  those tokens *"in any other product, tool, or service"*, with no exception for read-only use.
- **`--debug api` as a source** — checked, **does not dump the response body** of the endpoint.
  If it did, the whole two-source setup below would be unnecessary.

### What we do instead

The measurement is delegated to **Claude Code itself**: `claude -p "/usage"`. The command is
registered twice, and the `supportsNonInteractive` variant returns `{type:"text"}` →
`shouldQuery=false`, so **no model turn happens at all**. Measured: `num_turns=0`,
`duration_api_ms=0`, `total_cost_usd=0`, ~3.4 s per call. Measuring the limit does not consume
the limit.

The probe reads the result from two places, because freshness and completeness live in
different spots:

| Source | Freshness | Content |
|---|---|---|
| stdout of `/usage` | fresh on every call | percentages of the main windows |
| `~/.claude.json` → `cachedUsageUtilization` | ≤ 5 min | the full raw response body |

Claude Code's five-minute throttle applies to **writing to disk**, not to fetching — hence this
section. The probe merges one with the other, and the result has exactly the same shape as the
old HTTP response, so the backend's parser needed no changes.

## Key design decisions

**An open set of series.** The response has 17 top-level keys, 5 of which were known neither
from the validator inside the Claude Code binary nor from the reference repo. Series are rows
in the table, not columns — a new bucket at Anthropic's end needs no migration.

**Limits are a cascade.** 5-hour window (where the account has one) / weekly window → after exhaustion, credits
(`extra_usage` / `spend`) → hard block. That's why `spend` is a first-class series, and
`limits[].is_active` says what is really constraining *right now*.

**Four freshness states, and `unknown` is never zero.** The worst failure mode is showing a
false, confident-looking 0% — because that's the basis on which you'd launch a big task and
hit a wall. `ingest_batches` distinguishes "the client is quiet" (a reset can be inferred) from
"the client is running, but there are no samples" (a failure — we say "I don't know").

**Account identity from `oauthAccount` — `accountUuid` and `organizationUuid` together — never
from configuration.** On one machine you switch accounts through `/login`, and `settings.json`
is shared — a static label would assign half the samples to the wrong account and silently
poison both histories. The uuid alone is not enough either: one user with a Team seat and a
private plan has one `accountUuid` for both.

**A blocked session is a signal, not a datum.** When Claude is waiting on your approval, your
reply, or acceptance of a plan, the turn simply stalls — and if you have stepped away from
the desk, nothing tells you. The probe then raises a toast locally and sends an alert to the panel. It
travels through the backend, because **the session may be running on a remote machine while the
panel sits locally**, but **it never reaches the database**: the block clears the moment you
click "yes", so a table would mean migrations and a row lifecycle for a state that is meant to
leave no trace behind. Details: [docs/API.md § 3.2](docs/API.md), installation:
[`client/README.md`](client/README.md#installation).

**The session tiles have no hook of their own.** A hook runs inside somebody's work, on every tool
call, and the probe's whole budget rests on doing almost nothing there. Everything a tile shows is
on disk already — a registry of sessions, transcripts appended live — so a thread of the panel
reads that, at the panel's expense. The price is that none of those formats is documented: a field
that is not found is left out, and a registry that cannot be read says *no local data*, never *no
sessions*.

## Installing the client on a new machine

**[`client/README.md` → Installation](client/README.md#installation).** The whole procedure is
there: requirements, issuing a machine token on the server, configuration, a handshake that
checks the secrets before touching `settings.json`, the redirect, the hooks, and verification.
There is deliberately no summary here — it would drift out of sync with the original.

Without configuration the probe **sends nothing outward**: it measures and writes to a local
`usage-samples.jsonl`, and needs no server. To look at that log, `python client/analyze-samples.py`
is enough — the monitor isn't required for that.

One caveat, because it tends to surprise people: **the blocked-session signaller also works
without configuration**, and on Windows it raises toasts even then. Sending stays silent, but
notifications don't. `"session_status": false` in `config.json` turns those off, and the toast
alone is turned off by `"toast": false`.

## Server deployment

```bash
cp .env.example .env      # MARIADB_*, AUTH_MODE, INGEST_TOKENS
docker compose up -d --build
```

`AUTH_MODE` is **required and has no default**. Without it the container will not start —
that's deliberate, because only you know whether anything sits in front of the backend.

**Locally, with nothing in front of it.** `AUTH_MODE=none`. The port lands on
`127.0.0.1:8080`, so the UI works at <http://127.0.0.1:8080/claude-usage/> and is unreachable
from the network. Do not change `BACKEND_BIND` to `0.0.0.0` while the mode is still `none`.

**Behind a reverse proxy.** `AUTH_MODE=header` (the proxy supplies the address in a header — it
must *strip* that header from incoming requests) or `AUTH_MODE=verify` (the backend asks an
identity service). In both cases remove the published port, because the proxy reaches the
container over the Docker network — `BACKEND_BIND=` **isn't enough**, since `:-` fires on an
empty value too:

```yaml
# docker-compose.override.yml (untracked)
services:
  claude_usage_monitor_backend:
    ports: !reset []
```

A sample Apache `Include` sits in
[deploy/apache/](deploy/apache/claude-usage-monitor-include.conf.example);
you substitute `__INGEST_EDGE_KEY__` at deploy time. Step by step:
[docs/RUNBOOK.md](docs/RUNBOOK.md).

## Tests

```bash
cd backend
pip install -e ".[dev]"
pytest                    # env vars are set by tests/conftest.py

cd ../frontend && npm run typecheck
cd ../panel && pytest
```

464 backend tests and 1245 panel tests, including the normalizer and the write path, which run
against a **real payload** from a Max account (`backend/tests/fixtures/usage_max.json`), not an
invented one. Billing amounts in the fixtures are rescaled; the percentages stayed
original, so `spend.percent` still agrees with the `used/limit` pair beside it.

Several of them guard against bugs that once already reached a live deployment unnoticed — dedup and
the monotonicity guard against a wobbling `resets_at`, the SPA fallback swallowing API errors,
a timezone-bearing time in `/history` parameters, `unknown` rendered as zero, diagnostic
endpoints reading columns a migration had dropped. When changing code near these, start by
reading their names.

## License

MIT. This project is not affiliated with Anthropic.

The probe sends no request to `api.anthropic.com` and does not use the OAuth token to
authenticate anything — the measurement is delegated to Claude Code through its own channel.
The shape of the data we read from its cache, however, remains undocumented and may change
without warning — hence the archive of raw responses and the tolerant parser.
