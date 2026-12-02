# panel — Claude limits and sessions on USB displays

A headless client that draws on screens sitting on a desk. It has two **views**, and
each screen shows one of them:

- **bands** — the state of the limits, from a subscription to `/api/stream`. Layout
  **4a** from the mockup: two accounts in bands, the percentage next to the block,
  credits at the bottom of the band. Two canvases: 480×320 for the 3.5-inch screens
  and 1280×720 for the TURZX 5.2", the same layout with its own set of numbers;
- **sessions** — a tile per Claude Code tab open in VS Code, from this machine's own
  files and no stream at all. One canvas, 1920×462, the TURZX 9.2". See
  [Session tiles](#session-tiles).

There is one renderer per **view and canvas**. Screens asking for the same pair share
one renderer.

```
python -m panel                          loop (same as what the scheduled task runs)
python -m panel --list                   which screens are visible and on what ports
python -m panel --identify ax206#0       paint a big number on the given screen
python -m panel --probe [--backend ax206]  test card: colors, bars, descenders, rectangles
python -m panel --once                   one frame of real data (session tiles: for 10 s), then exit
```

One rendered frame goes to **every screen of its view and canvas**, as the same object —
so the payload and the rotations are packed once between them. Each screen has
its own connection, its own backoff and its own memory of what it shows. The
drivers live in [`panel/drivers/`](panel/drivers) — one file per screen type,
and the registry is an explicit dictionary in `__init__.py`.

Without hardware:

```
python tools/render-png.py --scene states --zoom 3 --rgb565 --out out.png
python tools/render-png.py --view sessions --scene ten --out tiles.png
python tools/replay.py %LOCALAPPDATA%\claude-usage-monitor\panel.log.sse
python -m pytest tests -q
```

## Hardware — what you need to know before something breaks

Module: `USB\VID_1908&PID_0102`, GEMBIRD/QDtech "USB-Display", **Appotech
AX206** chip. The protocol is a proprietary SCSI command `0xCD` wrapped in a
CBW/CSW pair of the USB Bulk-Only Mass Storage transport; the starting point is
[`dpf-ax`](https://github.com/dreamlayers/dpf-ax), but **this firmware differs
from the one described there** and those differences are the biggest source of
surprises here.

| | |
|---|---|
| resolution | 480 × 320, RGB565 **high byte first**, no rotation |
| full frame | 307 200 B → **~355 ms** for a dark layout (≈2.8 fps) |
| pixel packing | 1.55 ms (`bytes.translate` + one OR on big integers; numpy unnecessary) |
| brightness | `SETPROPERTY`/`BRIGHTNESS`, 0–7 |
| handle | **exclusive** — either AIDA64 or us |
| device driver | libusb-win32 (`libusb0.sys`) — the same one AIDA64 uses |
| client library | **libusb-1.0** (the `libusb` package from `requirements.txt`) |

**The driver and the library are two different things**, and confusing them is
an easy trap to fall into here. The device stays under libusb-win32; only the
library we talk to it through has changed. The libusb-1.0 Windows backend
supports devices bound to `libusb0.sys` (measured: 1200 frames,
`missed_csw = 0`), so switching the driver to WinUSB is unnecessary and would
break AIDA64.

There is exactly one reason for changing the library: `libusb_get_port_numbers()`
gives the **port chain** from the same handle we open. The 0.1 API from
libusb-win32 gave no topology at all (`bus-0`, `devnum=0`) — the module had to
be looked up in the Windows registry and matched to the handle by ordering.

**Frame time depends on content**, despite a constant byte count on the wire.
Measured on this module, same 307 200 B blit: test card (dark) 354 ms, full
black 356 ms, bands of saturated colors 514 ms. The target layout is dark, so
~355 ms is what applies. Synthetic tests with saturated bands measure the worst
case — and they are exactly what made us briefly think there was a regression
that never existed, after the migration (libusb-win32 gave 503–533 ms on the
same bands).

**Draws full frames only.** The rectangle in the blit command is not an area to
redraw — it sets a *drawing window* that the firmware pours the whole stream
into, wrapping it. A smaller window therefore shows the **tail** of the
payload, not its start (a zero-padded payload gives a black window — that is
what the first, misleading results looked like). The transfer always has to be
307 200 B, so a blit into a 480×60 window costs exactly as much as the full
screen. A rectangle equal to exactly one window's worth is not confirmed
either. `blit()` therefore rejects partial rectangles instead of silently doing
nothing.

**A missing CSW is our bug, not the panel's whim.** The identical command
confirms normally, until a blit with the wrong byte count goes out before it;
after that the pipe stays silent until `reset()`. Read the `missed_csw` counter
as "we sent something wrong."

**Of the `dpf-ax` command set only blit and brightness work.** `FILLRECT`
(0x11), `COPYRECT` (0x13) and the `FGCOLOR` property are not confirmed even
after a reset. The geometry-query command is **unreliable**: sometimes it
returns the correct 480×320, sometimes it stays silent, and a failed attempt
corrupts the next transaction — which is why geometry is configuration, and
`probe_geometry()` is called at the very end of `--probe`.

**The screen holds its last frame** with no host attached. The client
deliberately does not clear it on exit: once the desk machine is shut down,
the last known state stays on.

The existing [`pyax206`](https://github.com/sayajinpt/pyax206) library
implements the identical protocol (the blit command matches byte for byte),
but it does not work on this unit: its `init()` treats a missing CSW as a
critical error and blows up on every attempt, even after a clean reset.

## The second screen: Turing rev A over a serial port

A different device in every respect except the pixel format. Measured on the unit
on this desk; the driver is [`panel/drivers/turing_rev_a.py`](panel/drivers/turing_rev_a.py).

| | |
|---|---|
| identity | `USB\VID_1A86&PID_5722\USB35INCHIPSV2`, CompatibleIds `USB\Class_02&SubClass_02&Prot_01` |
| driver | in-box **usbser.sys** (CDC-ACM), no CH34x install on a fresh machine |
| BusReportedDeviceDesc | `UsbMonitor`; Device Manager shows it as "USB Serial Device (COMn)", localized on a non-English Windows |
| resolution | 320 × 480 **portrait**; our 480 × 320 layout is rotated 90° host-side |
| pixels | RGB565 **low byte first** (the AX206 wants the other order) |
| wire | 115200 8N1 with rtscts — **the configured baud is ignored**, 1 M and 2 M measure the same |
| throughput | **6.1 µs/byte, zero fixed overhead**; full frame 307 200 B = 1.87 s |
| partial updates | **real** — a rect updates exactly that rect |
| brightness | percent, 0..100, inverted on the wire |
| acknowledgement | **none, ever** |

**It is rev A, and that was measured, not assumed.** It ignores the rev B
handshake (`0xCA 'HELLO' … 0xCA`) at 115200 and at 1 Mbaud, and it draws
correctly for every rev A command we send. Rev B is a different command set
(`0xCA`–`0xCE`) and will get its own file next to this one, never a flag inside it.

**Nothing is acknowledged, so nothing detects a wrong frame.** There is no CSW
analogue and no read-back: an unplugged, upside-down or desynchronised screen
accepts bytes exactly like a healthy one. Two consequences the code is built
around:

- A **torn write is not recoverable by reopening the port.** The firmware counts
  pixel bytes; closing the COM port does not touch the MCU, so the next command's
  6 bytes get eaten as pixels and the stream desynchronises for good — with an
  odd offset that means permanently byte-swapped colour. The driver pads the exact
  remainder (the count survives in pyserial's `_overlapped_write.InternalHigh`
  even though the exception drops it) and forces a full repaint. **If the padding
  fails too, only unplugging the screen fixes it.**
- **Every write is time-bounded.** pyserial's default `write_timeout=None` waits
  forever on Windows, and with rtscts a screen that deasserts CTS would freeze the
  tick loop — and with it *the other screen*, silently, with the scheduled task
  seeing a live process and never restarting it. The tray supervisor now catches a
  frozen loop by its heartbeat and restarts the client after 120 s (see "The tray
  icon and the watchdog"), but that is two minutes of a dark second screen for
  every stall; the bounded write is still what keeps it drawing.

`RESET` (101) is never sent (unmeasured, and firmware in the middle of a payload
would eat it as pixels). `SET_ORIENTATION` (121) is never sent either: rotation
is host-side and measured, and without acknowledgement a coordinate-space
mistake would show up as a scrambled screen rather than an error.

**Identity is the port chain, same as the AX206.** pyserial reports `1-8.4`; we
keep `8.4` and drop the bus for exactly the reason `Hub_#` was dropped before.
`USB35INCHIPSV2` is a firmware constant, so it filters (other WCH serial devices
share the VID/PID and must never receive bitmap commands) but never selects.
Verified on **one** unit — a second identical screen has not been tested.

### Partial updates: what actually gets written

A full frame every second is impossible here (1.87 s), and unnecessary. The
client diffs the packed 565 buffer in device space on an 8 × 8 tile grid,
coalesces tiles into rectangles without ever covering a clean pixel, and cuts each
rectangle straight out of the full-frame payload. Measured on real frames
(cost = bytes × 6.1 µs):

| change | rectangles | bytes | scan | on the wire |
|---|---|---|---|---|
| one tick (seconds counter) | 3 | 1 536 | 2.3 ms | 9 ms |
| clock minute rollover | 3 | 1 792 | 2.0 ms | 11 ms |
| `base` → `states` | 63 | 87 680 | 4.5 ms | 535 ms |
| `base` → `edges` | 69 | 129 920 | 5.8 ms | 793 ms |

So the steady state is ~1 % of a tick and a **scene change costs 0.5–1.2 s** — the
top of that range is the bands → alert card transition (~59 % dirty, ~51
rectangles, ~1.1 s), which is the most expensive one this client draws. Rare, always cheaper
than a full frame, and the loop drops ticks rather than catching up. Above 256
rectangles or 85 % of the frame the client sends the whole frame instead: past that
many rectangles the Python loop stops being worth it.

**The threshold is 85 %, not 60 %, and the old wording here was wrong.** It said a
bounding box on a scene change *is* the whole frame — true for a bounding-box
coalescer, and this one is not that: `coalesce()` provably never covers a clean
pixel, and the wire is linear at 6.1 µs/byte with only a 6 B rectangle header, so
a set of crops is **never** heavier than the full frame. The measurement that
forced the change: the bands → alert card transition measured 62.5 % dirty in 45
crops, landing above the old 60 % threshold and turning 1.17 s of crops into a
1.87 s full frame for nothing. The exact figures move with the scene — the header
clock's width is part of the bands frame — and widening the face to a full date
re-measured the same transition at ~59 % in ~51 rectangles, ~1.1 s. That is why
`tests/test_alert.py` pins the BAND (`0.55 < fraction < FULL_AT`), not the number.

**The periodic full repaint is timed from the last FULL write**, not from the last
write. With partial updates the clock writes something every minute, so timing it
off "last write" would mean it never fires — and on a link that confirms nothing,
that repaint is the only way back from a silent desync.

## The third screen: TURZX 5.2" over WinUSB

The first screen here that is not 480 × 320, and the reason the client renders one
frame per canvas. Driver: [`panel/drivers/turzx_usb.py`](panel/drivers/turzx_usb.py),
whose header carries the full packet map.

| | |
|---|---|
| identity | `1CBE:0050`, vendor class FF/00/00, high speed |
| driver | **WinUSB**, not libusb-win32 — the library is still libusb-1.0 |
| endpoints | bulk `0x01` out, `0x81` in, interface 0, max packet 512 |
| resolution | 720 × 1280 **portrait**; the 1280 × 720 layout is rotated 90° host-side |
| payload | a whole-frame **PNG**, preceded by a 512-byte DES-CBC header |
| throughput | ~72 kB at compress level 1; ~70 ms of firmware per frame, ~14 fps |
| partial updates | none — whole frames only |
| brightness | percent, 0..100 |
| acknowledgement | **yes, and it is the only flow control there is** |

Three things measured on this unit that appear in no reference source, all of them
silent when got wrong:

- **The PNG must be RGBA.** A three-channel one is accepted and acknowledged with the
  same 0xC8, then drawn as a stack of ghosts stepping down the glass — the firmware
  walks the decoded buffer four bytes to the pixel.
- **Brightness rides in header byte `[8]`**, the same field an upload uses for its
  payload size. At the wrong offset the device acknowledges and goes dark.
- **Frames fired back to back queue their acknowledgements** until the bulk write
  itself stalls (measured: 36 queued, then an 8 s timeout). One ack per frame, always,
  and the IN endpoint is drained on open or every read answers the previous command.

Everything above is from **one** unit; the model table matches on the VID/PID pair, so
an unmeasured TURZX is not seen rather than drawn wrongly.

## The fourth screen: TURZX 9.2" over WinUSB

The same driver, the same packet, the same single acknowledgement, another glass. A
model is a row in `turzx_usb.MODELS` and a key in the selector, `"model": "9.2"` — an
entry without it means the 5.2", which is what every panel.json written before the key
existed meant. The client draws the **session tiles** on it and nothing else.

| | |
|---|---|
| identity | `1CBE:0092`, otherwise as the 5.2" |
| resolution | 462 × 1920 **portrait**; the 1920 × 462 layout is rotated 90° host-side |
| one frame | **89 ms** from write to acknowledgement (n=80, max 108), one a second and back to back alike |
| payload | ~165 kB for a full board of tiles at compress level 1 |
| a tick of tiles | ~200 ms altogether: 23 drawing, 11 packing, 14 decoding and encoding, the rest the glass and the machine's other work |

Two angles meet here and are easy to mix up. The **quarter turn** is the driver's: it is
how this model's framebuffer lies on its glass. **`rotate: 180`** is the owner's: how the
screen stands on the desk. Only their sum reaches the renderer.

**A frame of noise stops it answering.** A 3.7 MB PNG of random pixels was acknowledged,
and the ten ordinary frames after it were not. Reopening the handle brings it straight
back, which is what `reset()` does after three missed acknowledgements. Nothing drawn
here comes within a factor of ten of that size.

**`index` counts within a model** — in `--list`, in `--identify` and in the selector
alike. With both models on the bus, `--identify turzx-usb#0` alone means the 5.2";
add `--model 9.2`.

## Where the data comes from

The bands live off the server; the session tiles live off this machine, and that half is
under [Session tiles](#session-tiles). What follows is the bands'.

`GET /api/stream?account=<key>&account=<key>` with `Authorization: Bearer`, where a key is
`<account uuid>:<org uuid>` (contract v4).
This is the **only read** endpoint that accepts a token — the other ten are SSO-only,
`/api/status` among them (`backend/app/routers/read.py:37-39`), so the panel has
nowhere to poll from and does
not need to: every `account` frame carries the full `AccountStatus` card, so a
lost frame is harmless.

- A `bye` after 900 s is **normal** — we reconnect right away, with no "link
  down" flicker.
- A 35 s socket timeout (over two ping intervals). Without it a half-open TCP
  connection through Apache would hang forever, and the panel would keep
  showing stale numbers with full confidence.
- Reading the stream goes through `read1()`, not `read()`. `read(n)` waits for
  the full `n` bytes, so later cards and pings would sit stuck in the buffer,
  and the panel would be stuck on the first frame **looking alive**.

## What a band carries

A band does not have one fixed set of rows. It carries the 5-hour session, the
weekly window, and then whatever the account actually has:

- **A model's own weekly limit** — Fable today — gets a rung of its own. It is
  picked by `kind == "weekly_scoped"` and never by a name, and its label is
  derived from the data (`view.scoped_label`), so the model that ships next
  appears on the glass without a new build. Where an account has several, the
  highest one wins: the rung answers "what stops me first", and the rest are
  diagnostics, which stay in the web UI. A window nobody reports any more is
  dropped **before** that comparison rather than after it — its row survives
  forever once it has carried a value, so a withdrawn series left in the running
  would outrank a live one and take the rung down with it.
- **Credits**, once a weekly pool is exhausted.
- **No 5-hour window at all.** Ultra has had none since 2026-10-31. The backend then
  turns the session rung of the cascade `off`, and the band drops the session rung.
  The week moves into the top slot at the session's size and in its accent, because
  it is now the limit that binds. The label still says `WEEK`. There is nothing to
  pair the week with, so glue does not apply. A session that was simply never measured
  is not this case: its rung is `unknown`, not `off`, and it keeps its hatched rung.

With both at once the band carries four things, and the two weekly windows then
share ONE row of two tracks under one label and one countdown — `WEEK / FABLE`.
Not to save room (three separate rungs and the credits fit on both canvases, 151 px
of the narrow band's 160) but to read: the two are the same seven days at two
scopes, and side by side, how much is the week and how much is the model is one
glance instead of a jump down the band.

| key | default | off |
|---|---|---|
| `glue_aligned_weekly_pair` | `true` | each weekly window keeps a rung of its own |

**`aligned` is not decoration.** The shared row has one countdown, so it is only
honest while both windows close at the same instant. When they drift apart the
pair comes back apart by itself, whatever the switch says — the setting can
withhold the gluing, never force it.

The comparison carries a tolerance, and must keep it: Anthropic's boundary
wobbles, and about one reading in eight has the two windows a second apart
("16:00:00" from one series, "15:59:59" from the other; 88 % agree exactly, and
across 909 readings they were never further apart than that one second). Exact
equality was tried and split every pair on the panel. The threshold is five
seconds, measured for this question rather than borrowed — the backend's
`parsing.same_reset_window` looks like the same test but asks whether anything
**moved**, where the unit of change is a whole window, and its 300 s default is
wide enough to glue two countdowns a reader could tell apart. A window
with **no** boundary counts as aligned — Anthropic gives none at 0 % usage, so that
is an absence and not a second deadline.

A boundary already **spent** is a third case, and it does not behave like a
missing one. The two windows do not roll over in a single reading, so for the
span of a probe interval one side can still hold last week's instant while the
other already holds next week's.

- **Both spent** — aligned. Neither window has a live deadline, so the shared
  row has no countdown it could get wrong.
- **Exactly one spent** — **not** aligned, and the pair comes apart. A glued row
  has one countdown, and here no caption is honest: the live deadline lies about
  the rolled-over track, while "reset has passed" lies about a track with a week
  still to run. A pair that cannot be captioned truthfully is not glued.

So the band does reshape briefly at every rollover, and that is the intended
behaviour rather than a wobble to damp: for those few seconds the two windows
genuinely have different deadlines, and the two rungs say so. Suppressing it
would mean drawing one countdown that is a whole week wrong for one of its
tracks.

## A blocked Claude Code session

The panel shows not only usage but also the fact that **Claude is waiting on
you**: a tool permission request, `AskUserQuestion` or `ExitPlanMode`. The
signal is collected by `client/usage-probe.py` on the machine running the
session, sent to the backend, which fans it out as an `alert` frame
(`docs/API.md` § 3.2). **The session can be running on a remote machine** —
the panel sees only what arrived over the stream.

The presentation is two-stage, and that is a decision, not a phase:

1. The card **takes over the whole screen** for `alert_takeover_sec` — a number
   of seconds (300 by default), `0` (the marker right away, no card) or
   `"infinity"` (the card stays up until you answer, and usage is invisible for
   that whole time). The layout is chosen by the **number of waiting blocks**:
   one — the project name as the hero, a `Detail` tile and a `Mode` strip; two —
   two equal halves; three — a list with the reason in a fixed column; four and
   more — the three newest plus a counter for the rest.

   For `alert_flash_sec` the card **blinks**, that is, it swaps the blank frame
   for one **flooded with the accent**: the banner and the rail on the left edge
   (6 px at 480×320, 14 px at 1280×720) turn `ACCENT`, and the text in the
   banner turns to the background color.
   The rail is there **in both frames** — in the resting one it is
   `NEUTRAL_900` — so the flood changes the color, not the layout, and the card
   keeps a fixed left edge even after the window expires. Without blinking, the
   card comes in quietly, because it is as dark as the rest of the screen. The
   value is a number of seconds (20 by default), `0` disables it, and
   `"infinity"` blinks for the card's whole life. It lights up once per block
   **key**, so a "waiting N min" tick does not blink anything.

   **Two frames blink, not a stepped animation.** The panel repaints line by
   line, so intermediate frames would tear over the sweep. The flood is ~13 % of
   the frame (the banner plus the repainted rail), i.e. about 0.24 s on the
   Turing and 355 ms on the AX206 — both make it within a tick.
   A full-screen flash is structurally impossible here: that is by definition a
   full frame, and the Turing paints it progressively over 1.87 s (verified on
   the hardware).
2. It then collapses to an **accent bar on the left edge of the account band**
   that reported the block (4 px at 480×320, 9 px at 1280×720); the account
   name turns `ACCENT_100`, and the
   reason appears in capitals on the line with the plan name. The bar sits in
   the margin area, so the band's layout does not shift by a pixel, and it has
   the band's full height. The state stops being *takeover*; it does not stop
   being *true* — usage comes back on screen, and the fact that something is
   waiting is still visible.
   **There is no red in the project**: all the signalling runs on the accent
   ramp.

The window is counted from the server's `since`, not from the moment the panel
saw the entry: otherwise restarting the panel would resurrect the card for a
block from an hour ago.

**The window belongs to the set, not to the entry.** As long as any waiting
block still fits in the window, the card lists **all** of them — including the
ones that already burned out on their own counter. A new block therefore opens
the window for the whole set, not just for itself. Without this, three of the
four layouts were dead: two blocks would have to start within the same
five-minute window, and with sequential work that does not happen. It does not
extend the card's time on screen — the predicate "the card stays" is the
same, only its content changes.

Rows go **newest first**; the reason has no effect on this, and an entry
without `since` lands at the end. Every block was already shown solo when it
came in, so when truncating to three rows the ones worth showing are the ones
you have not seen yet. After a panel restart the same rule applies in reverse:
a restart alone does not resurrect the card, but the first fresh block will
pull in entries from hours earlier too.

- **`blocked_debounce_sec` (2 s)** — how long a block must last before the card
  comes in. Without it, permission granted right away would give a full-screen
  flash. **There is no threshold on the way out** — the card is a pure function
  of what is still waiting, so answering hands the screen back on the next tick.
- **`session_alerts: false`** turns the whole feature off — the frame is then
  ignored and the panel behaves exactly as before. This is a **display** flag;
  the source is switched off separately, with the `session_status` key in
  `config.json` on the machine running the session. Two flags, because those
  can be two different machines.

An alert **with no match** to any configured account lands on the **top**
band. The rule is deliberately simple: a static machine → band mapping would
drift out of sync after the first `/login`, and switching accounts is routine
here. The account comes from `oauthAccount` read on the machine running the
session — `accountUuid` and `organizationUuid` together, rule 7 in `AGENTS.md`.
When both bands belong to one user (a Team seat and a private plan share the
uuid) only the organization tells them apart; a probe older than v17 does not
send it, and the alert lands on the first band of that uuid.

The waiting time on each row is **coarse-grained** ("a moment" / "4 min" /
"1 h 05 min" / "2 d 3 h"), and that is not a matter of taste: the AX206 cannot do
partial updates, so every change to the text is a full 355 ms, and one such label
per row ticking in seconds would turn ~2.5 % USB load into ~35 % for the card's
whole time on screen. That is the cost under `clock_seconds: false`; with the
seconds on, the card is already writing every second and another moving string adds
nothing, because a frame costs the same whether one string on it moved or three. Rows go newest first, so the first one says what arrived
most recently, and its label says how long that block has been going.

The banner carries the **time now**, the same face as the header clock — the card
takes the whole screen, so without it a blocked session would leave the desk with
no clock at all. That makes it a live clock and it is charged for like one: with
`clock_seconds` on, the card writes a frame every second for as long as it is up.
With `alert_flash_sec` blinking, part of that rate is being paid anyway — but only
for the blink's own window, 20 s by default against the card's 300 s. It used to show
the start of the oldest wait instead; that reading is not lost, it lives on the
rows, one age per entry rather than one aggregate for the set.

The card's design and all four layouts are described in
`docs/PANEL-ALERT-HANDOUT.md`, with images pushed through the panel's
quantization. A preview without hardware:

```
python tools/render-png.py --alert solo   --zoom 3 --rgb565 --out ../docs/handout/card-solo.png
python tools/render-png.py --alert pair   --zoom 3 --rgb565 --out ../docs/handout/card-pair.png
python tools/render-png.py --alert list   --zoom 3 --rgb565 --out ../docs/handout/card-list.png
python tools/render-png.py --alert many   --zoom 3 --rgb565 --out ../docs/handout/card-many.png
python tools/render-png.py --alert solo --flood --zoom 3 --rgb565 --out ../docs/handout/card-flooded.png
python tools/render-png.py --marker upper --zoom 3 --rgb565 --out ../docs/handout/bands-marker-upper.png
python tools/render-png.py --marker lower --zoom 3 --rgb565 --out ../docs/handout/bands-marker-lower.png
python tools/render-png.py --scene scoped --zoom 3 --rgb565 --out ../docs/handout/bands-no-alert.png

python tools/render-png.py --scene scoped --canvas 1280x720 --out ../docs/handout/bands-no-alert-wide.png
python tools/render-png.py --alert pair   --canvas 1280x720 --out ../docs/handout/card-pair-wide.png

python tools/render-png.py --view sessions --scene six    --out ../docs/handout/tiles-six-wide.png
python tools/render-png.py --view sessions --scene ten    --out ../docs/handout/tiles-ten-wide.png
python tools/render-png.py --view sessions --scene agents --out ../docs/handout/tiles-agents-wide.png
```

The wide ones take neither `--rgb565` nor `--zoom`: the TURZX is fed a whole-frame PNG, so
1280 × 720 and 1920 × 462 are the frames themselves.

If an alert got stuck, the escape hatch is on the machine running the session,
not here: `del %LOCALAPPDATA%\claude-usage-monitor\session-status\*`.

## Session tiles

![Five tabs: one working with five agents, two waiting for theirs, one editing, one finished](../docs/handout/tiles-agents-wide.png)

A panel entry with `"view": "sessions"` shows a tile for every Claude Code tab open in VS
Code on **this** machine. Nothing here needs the server, the stream or the contract
version: with the network down the bands say so and the tiles go on.

### What a tile carries

| part | what it is |
|---|---|
| title | the tab's own name, on one line |
| project · branch | a harness worktree goes by the name of its repository; a detached checkout is on no branch and shows none |
| state | a mark, a word and a timer — [below](#the-states) |
| box | the call in progress: the tool and its command, file or pattern |
| agents | a row per unfinished agent: what it was sent to do, and the tool it uses now |
| background | a row per command or monitor left running, and for how long |
| text | the question, or the last thing Claude said; after a compaction, the tokens before and after |
| earlier calls | the session's last calls with their hour, the newest last |
| foot | the permission mode; the model's family, the effort and the tokens in the window; the model and the effort in the accent when a [`model_warn`](#model_warn) rule names them |

- **A field that is not known is left out** — rule 4 of `AGENTS.md`. There is no percentage
  of the context at all: the size of the window is written down nowhere on this machine.
- **A call is cut down to what tells it apart**: a command starts where it does something,
  a file goes by its name. One that asks for permission keeps its start; only its end may
  be cut, and then it ends in `…`.
- **Agents come before the background rows**, which stand only when there are no agents,
  and are the session's own, not an agent's. An agent with no tool named is thinking.
- **The earlier calls fill what room is left**, on full tiles only. They run across turns,
  because an agent's end and a message from another session start a turn each. On a
  permission they replace `Answer in VS Code.`
- **The mode is the last prompt's**, because that is where it is written. An approved plan
  goes back to the mode before it; cycling the mode by hand shows with the next prompt.

### The states

Decided from the top (`sessions.decide`):

| # | on the tile | when |
|---|---|---|
| 1 | `Asks permission`, `Question`, `Plan to approve` | the probe holds a block for the session, or the harness's own status is `waiting` |
| 2 | `Compacting…` | a command left the prompt queue and no record followed for 2 s |
| 3 | `Waiting for agents` | agents are unfinished and the session only waits: idle, its turn over, or every open call an `Agent` |
| 4 | `Waiting…` | busy, but the turn is over or the open calls only wait |
| 5 | `Working…` | busy, with a call open |
| 6 | `Thinking…` | busy, with none: the model itself is at work |
| 7 | `Compacted` | the conversation was compacted and nothing was asked since |
| 8 | `Your turn` | idle, with how long ago |
| 9 | no word, glyph or clock | the registry gives no status, or one the panel does not know |

- **Of several blocks** the loudest wins, then the oldest. The permission's triangle blinks
  once a second.
- **A granted permission is over when the registry says busy again**, from more than a
  second after the entry, or when it says waiting from then on and a newer entry is what
  it waits for: no hook fires on the answer, and the entry stays until the call ends. The
  main agent's only; an agent's stays up until its call ends.
- **With no transcript to read and no block**, a tile says no more than the registry does:
  `Busy…` instead of rows 5 and 6, `Waiting for you` with a `!`
  instead of `Asks permission`.
- **`Waiting…` needs the transcript**: the registry says busy for as long as a background
  agent runs.
- **A command in the background does not hold back `Your turn`**: the registry says idle,
  and a dev server runs all day.
- **`Compacting…` is read from silence.** A running `/compact` leaves nothing else on disk,
  and nothing else is followed by silence: of some 1590 prompts measured, every other one
  was followed by a record within a second.

### Sizes and order

| tabs | full tiles | halves | |
|---|---|---|---|
| 1–6 | all | – | share the width equally; a wider tile is the same tile with more air |
| 7–12 | the `12 - n` oldest | the rest | six columns |
| 13 and more | – | 11 | the twelfth slot counts the rest |

**A state never changes a size**, so a tile is where the eye left it: the board moves when
a tab is opened or closed and at no other time. Counted instead of drawn are finished tabs
first (the longest silent ahead), then working ones; a tab that waits for a person goes
last. The count says `+N idle` only when every one of them is.

**The order is the order the tabs were opened in**, `startedAt` of the process behind
each. After a restart of VS Code it is the order they were restored in. Dragging a tab
along the editor's bar changes nothing here.

### Where it is read from

| what | where | note |
|---|---|---|
| which tabs, since when, the name, the status | `sessions/<pid>.json` | rewritten in place |
| calls, text, mode, model, effort, tokens, branch | the **tail** of `projects/<slug>/<session>.jsonl` | appended live, a record per block |
| agents | `<session>/subagents/agent-<id>.meta.json`, the tail of `agent-<id>.jsonl` | one level down for a workflow's |
| what is waited for | `%LOCALAPPDATA%\claude-usage-monitor\session-status\` | the probe's entries |

The first three are under `~/.claude` (`$CLAUDE_CONFIG_DIR` when set), and none of them is
documented. A registry record caught in the middle of a rewrite keeps its last good value
for 10 s. Without a probe the registry's own `waiting` is enough.

A thread of its own reads once a second (`sessions.Watcher`), 8–18 ms a pass with ten tabs
open. The first pass takes ~0.4 s: it goes back 8 MiB in every transcript, because a
background command is announced once, at its start.

**What counts as an open tab** — every condition at once (`sessions.is_open_tab`):

- `entrypoint` is `claude-vscode`. Not enough on its own: a `claude -p` started from
  inside a tab inherits it and registers as interactive;
- it does not run in this application's directory — that is the probe's own
  `claude -p "/usage"`, about once a minute;
- the process lives and is the one the record is about: its creation time equals
  `procStart`, measured equal to the unit. An `OpenProcess` that succeeds proves neither;
- its nearest ancestor that is an editor or a Claude Code process is an editor, every
  parent older than its child;
- it is at least `min_age_sec` old.

**When an agent is over** — any one of these (`sessions.AgentReader`):

- its meta says `finished` or `stoppedByUser`;
- the session's own transcript carries its end signal;
- it ran in the foreground and its caller has the result (that is all an Esc leaves
  behind), or is over itself;
- its transcript was there and is gone;
- it has been silent since before the tab's process started;
- it has been silent for `agent_stale_min`.

The last two are the safety net: a killed session leaves agents that never report
anything, and a tile must not wait for them for ever. A record without a description is a
helper the harness runs for itself and is not listed. Agents keep the order of their
**transcripts** — a meta file is replaced when its agent ends, so its own creation time is
the last thing that happened.

**Nobody is stood in the way of.** Files are opened with every sharing flag, read and
closed, and nothing is opened that did not change since (`winlocal.open_shared` has the
measurement: what such a handle permits and the one thing it does not).

### When there is nothing to show

| on the glass | what it means |
|---|---|
| the previous image | the first pass has not finished (a moment after a start) |
| `No open sessions` | the registry was read and holds no open tab |
| `no local data` | the registry cannot be read, it shows no open tab but holds a record that cannot be read, Windows would not say whether any of its records is an open tab, or the reader has not answered for 10 s |
| `STOPPED` with a date | Stop or Quit from the tray, Ctrl-C of a client run by hand, or `--once` 10 s after its frame; never a board with stopped timers |

**Known gaps:**

- a block can outlive a denial or an Esc, because no hook fires on either. The tile and the
  alert card read the same entry and are wrong together;
- an **automatic** compaction happens inside a turn and leaves nothing on disk until it is
  over, so its tile says `Thinking…`.

## Refreshing

A tick every second, but **only what differs** goes to the screen. How much
that buys depends on the hardware: the AX206 draws full frames only, so the
saving is in not sending an identical one; the serial screen accepts
rectangles, so a typical tick is ~1.5 kB instead of 307 kB.

**The measurement below is `clock_seconds: false`** — at rest, 3 frames per
45 s, ~2.5 % of AX206 USB time. With the seconds on, "what differs" differs
every second by construction, so that saving is gone and the figure to read
is the ~35 % one in the table below.

Seconds stay where they are in the mockup: in the countdown below an hour, and
in the reading age below a minute. They come in exactly when you are working —
which is when they are most needed. Outside work the values roll into minutes
and hours on their own, and the panel goes quiet.

The exception is the two **clock faces**, and both are `fmt.panel_clock`:
`30.08.2026 21:07:33`. One sits in the band header, the other in the alert
banner; both read **now** and both tick independently of work. They are never on
the screen together — the card is a full takeover — so they carry the same shape
to be comparable from memory.

The face has **two independent switches in panel.json**, because its halves are
not the same purchase:

| key | default | off | what it costs |
|---|---|---|---|
| `clock_seconds` | `false` | `30.08.2026 21:07` | a write once a **second** instead of once a minute, whichever face is up |
| `clock_date` | `true` | `21:07:33` | nothing — the date moves at midnight and never in between |

Only the seconds are ever charged for: ~70 ms of TURZX firmware out of every
second (about 7 %), and on the AX206, which has no partial updates, a full 355 ms
blit each time — ~2.5 % of USB time becomes ~35 %, permanently. It is off out of the
box: defaults are merged under your panel.json, so an opt-out would have handed
that 35 % to every file written before the key existed. **Want the ticking
second, `clock_seconds: true`** — and on a full-frame-only panel expect to pay
for it. On the alert card part of that rate is already being paid:
`alert_flash_sec` blinks the banner on the same one-second phase, but only for
its own window — 20 s by default against the card's 300 s. Set to `"infinity"`
the blink runs for the card's whole life and the clock adds nothing; at the
default the clock pays for all but the first 20 s.

The date is free either way, so it stays or goes on taste alone; what it does
spend is width, in the header out of the account name's budget and in the banner
out of the card's title. Both switches govern both faces.

**The session tiles tick on purpose**, and they are the one exception to "nothing but a
clock moves more than once a minute". `sessions.seconds` is their own switch: on (the
default), a frame a second for as long as any tile works or waits; off, the timers step in
minutes and the spinner stands still, while the blink of a permission stays. It is safe as
a default, unlike `clock_seconds`, because tiles exist only after someone adds a screen
for them. Neither switch reads the other. A board of finished tabs costs nothing between
its minutes — and every tile has minutes of its own, counted from when it fell silent, so
that is at most one frame per tile per minute and not one a minute for all.

## Drawing rules that must not be simplified

- **The panel has no separate freshness states in the drawing.** Currency is
  carried entirely by the reading-age label next to the account. When the
  backend does not know the current value (`utilization: null`, the account
  has been silent longer than `CLIENT_SILENT_SEC`), the panel shows the **last
  measurement** (`rawUtilization`) like any other number, and the "12 h ago"
  next to it says what it is worth.
- **Never zero instead of not knowing** (rule 4 in `AGENTS.md`) — the above
  reinforces that rule, it does not weaken it: an account silent for 12 h with
  a week at 100 % shows 100 %, not a reassuring zero. The hatched track with a
  diagonal and the words `unknown` are reserved for a series that **never**
  had a measurement — there really is nothing to draw, and the `%` sign
  then disappears ("unknown %" is a real pitfall).
- **The plan is always visible.** "40 %" means something different on Max 20×
  than on a Team seat. An unknown tier is shown raw, rather than disappearing
  (rule 5).
- **Age is counted from `confirmedAt`, never from `capturedAt`** — dedup does
  not store a sample when the value is unchanged, so `capturedAt` can be hours
  older.
- **The countdown anchors on `serverNow`**, and only ticks locally. The anchor
  sits on `time.monotonic()`, so an NTP jump will not shift the countdowns.
- **The link marker differs by shape, not color** (dot / ring / crossed out).
  When the stream drops, the reading age grows on both accounts at once, and
  it looks identical to "you stopped working".
- **A session tile leaves out what it does not know.** No zero, no dash, no
  placeholder: no model, no tokens, no branch means no string there.
- **The marks on the session tiles are vectors** (triangle, list, star, dot, ring of dots,
  chevron, and the two of the mode), like every other icon here: the faces the panel draws
  with have no `◌` or `├` worth drawing. The exceptions are the question's `?` and the `!`
  of `Waiting for you`, which are characters and are drawn as such.
- **Every color on a tile is mixed for that tile's background** (`theme.TilePalette`).
  The same percentage over two backgrounds is two colors, and there are four
  backgrounds and as many boxes.
- **The timers on the tiles run off this machine's clock**, not off `serverNow`: so do
  the stamps they are counted from.

## Installation

```powershell
.\deploy\install-task.ps1          # venv outside the repo + logon scheduled task
.\deploy\install-task.ps1 -Uninstall
.\deploy\restart-panel.ps1         # stop, kill a hung client, start, wait for the first display frame
```

`deploy\restart-panel.cmd` is the same restart for a double-click.

### The tray icon and the watchdog

The client is not the task's process any more. The task starts a **guardian**,
the guardian starts the **tray supervisor**, and the supervisor starts the
**client** — the process that draws, the same `run.pyw` as before:

```
scheduled task "Claude Panel AX206"
  -> panel-guard.pyw   guardian (panel/guard.py)       keeps the supervisor alive
       -> panel-tray.pyw   tray supervisor (panel/tray.py)  keeps the client alive, has the icon
            -> panel-run.pyw   client (run.pyw)              draws
```

Why three: the client dies of `MemoryError` when the whole machine runs short of
memory, and the task's own "restart on failure" never brought it back (it restarts
a task whose start failed, not one whose process ended). The supervisor restarts
the client; and since one process cannot restart itself, the guardian restarts
the supervisor. The guardian is the end of that chain on purpose: no icon, no
Pillow, no renderer — it sleeps on a process handle and reads a file every 5 s.
Nothing watches the guardian itself: killed, it takes the other two with it, and
the scheduler does not bring the task back (measured: nothing within 3 minutes).
`Start-ScheduledTask`, or the next logon, does.

**Each level watches the one below in the same three ways** (`panel/keep.py`):

- **the exit code.** Any exit is a failure and is restarted after 2, 5, 10, 30,
  then every 60 s, for as long as it takes; five minutes of healthy running puts
  the ladder back at 2 s. Two exits are not failures: the client's `2` (a
  configuration error, already on the glass as a card) is retried when
  `panel.json` changes, at the latest every 10 min; its `0` means it found
  `panel.lock` held by another instance, which is waited out — or, after a Stop,
  that it drew its stopped frame (that exit is the supervisor's own request and is
  handled where the request was made).
- **a heartbeat file.** The client touches `panel.heartbeat` after a tick, at
  most every 5 s; the supervisor touches `tray.heartbeat`. **120 s without a
  change is a hang**, and the process is killed and restarted. A start gets 180 s
  for its first beat, because the launcher alone waits up to 120 s for the
  network drive. The file's mtime is compared with its previous value, never with
  the wall clock, and a gap in the watcher's own polling (sleep, hibernation)
  restarts the count.
- **a job object.** Each process is started suspended, put into a fresh job with
  kill-on-close, and only then resumed (`panel/winjob.py`). Killing the job takes
  the venv stub and the interpreter together, and when a watcher dies by any
  route, everything below it dies with it — there is never a client drawing, and
  holding `panel.lock`, with nobody watching it.

A dead stream thread also ends the client: the SSE thread catches only network
errors, and a `MemoryError` there used to leave the main loop ticking — and the
heartbeat healthy — over numbers that never moved again.

**The icon** is the web UI's favicon, and says the state by the shape of its
bar: filled while the client runs, an outline while a
restart is pending, the empty track when stopped. The tooltip says since
when, and how many restarts with the last reason. Right-click:

| item | what it does | how long it holds |
|---|---|---|
| Restart panel | kills the client and starts a new one at once | — |
| Stop panel | the client draws its **stopped frame** and exits | until Start; it survives a restart of the supervisor |
| Start panel | (instead of Stop while stopped) | — |
| Open panel log / Open tray log | `panel.log` (or `log_path`) / `panel-tray.log` | — |
| Quit | like Stop, then ends the supervisor and the guardian; the task goes back to Ready | until the next logon or `Start-ScheduledTask` |

**The stopped frame keeps the numbers and takes out everything that would rot.** A
stopped panel keeps its last frame, and frozen, credible-looking numbers are what
rule 4 of `AGENTS.md` exists against — but the numbers themselves are true as of
the stop, and a full-screen card would throw them away. So on Stop the supervisor
asks the client (`panel.stop`), and the client paints the bands one last time with
every relative word replaced: the reading age reads **STOPPED** in the accent —
followed by the data's own time (`STOPPED · data 21:06`, with the date when it is
another day) whenever the numbers were older than the stop, because the frozen clock
says when the panel stopped, not when the numbers were taken — each
reset is a full date (`reset 26.07.2026 21:59`, not "in 52 min · at 21:59"), the link
mark is down, and the header clock stays at the moment of the stop. **The session tiles
keep nothing** — a timer that stopped looks exactly like one that runs — so their screen
gets a `STOPPED` card with the date and time, whatever the bands have to keep. A client that
does not answer within 10 s, has no data yet, or finds that a screen refused the
stopped frame, is killed instead, and a **"Panel stopped"** card goes up on every
screen — over a stopped frame a working screen may already show, so that no screen
is left with live-looking numbers — with an absolute time (`25.11.2026 21:07`, never
"at 21:07": a static card may still be on the glass tomorrow). A restart draws neither — the new client keeps the old frame
until it has data, as it always did. After five failures in a row a **"Panel
restarting"** card goes up once, so a client that keeps dying before its first
frame does not leave stale numbers behind; the guardian does the same with
**"Panel supervisor failing"**.

**Quit and stop mean exactly what they say, whichever way they are given.** The
guardian ends only when the supervisor exits with its dedicated quit code *and*
`tray.state` records the quit for this guardian's epoch — a plain `0` is what any
ordinary exit produces, so it is a failure here, and is restarted.
`Stop-ScheduledTask` kills the guardian, and the jobs take the rest down; the
task's trigger is still "at logon" only, so nothing comes back before you start it.

**Without the icon** — pystray did not load, or Explorer is not there — the
supervisor keeps the panel alive anyway and says so in `panel-tray.log`. The menu's
commands also work through a file:

```powershell
Set-Content $env:LOCALAPPDATA\claude-usage-monitor\tray.cmd stop    # or start, restart, quit
```

**Before editing `panel/` on the machine that runs it**, Quit from the tray: the
working tree is what runs, and the watchers restart a crashing client or
supervisor on half-saved files. Afterwards, `deploy\restart-panel.ps1` (it restarts
all three; the icon's Restart restarts only the client).

Three logs, one per process, because a rotating log cannot have two writers:
`panel.log` (client, unchanged), `panel-tray.log` (supervisor: starts, exit codes,
hangs, the client's peak memory every hour and at exit) and `panel-guard.log`
(guardian).

Configuration: `%LOCALAPPDATA%\claude-usage-monitor\panel.json` — the same
directory as the probe's `config.json`, but a **separate file**: the stream
token has a different scope than the ingest token, and the probe's file gets
overwritten when it is updated.

```json
{
  "stream_url": "https://usage.example.org/claude-usage/api/stream",
  "stream_token": "<the STREAM_TOKENS entry labeled panel>",
  "account_1": {
    "key": "<account uuid>:<org uuid>",
    "name": "you@example.org"
  },
  "account_2": {
    "key": "<account uuid>:<org uuid>",
    "name": "billing@example.org"
  },
  "panels": [
    {
      "backend": "ax206",
      "port_path": "3.4",
      "brightness": 5
    },
    {
      "backend": "turing-rev-a",
      "name": "right",
      "port_path": "8.4",
      "brightness": 40,
      "rotate": 180
    },
    {
      "backend": "turzx-usb",
      "name": "sessions",
      "model": "9.2",
      "view": "sessions",
      "brightness": 85,
      "rotate": 180
    }
  ],
  "sessions": {
    "seconds": true,
    "agent_stale_min": 30,
    "min_age_sec": 3,
    "context_warn_tokens": 800000,
    "history_descriptions": true,
    "short_commands": true,
    "short_paths": true,
    "model_warn": {
      "*": {"effort_above": "medium", "models": ["fable"]},
      "plan": {}
    }
  }
}
```

**`view` says what a screen shows**: `"bands"` (the default) or `"sessions"`. It is not
chosen by size, but not every size goes with every view: the tiles are drawn on
1920×462 only, the bands on 480×320 and 1280×720, and any other pair is a configuration
error naming the ones that exist. `"sessions"` needs no stream, but the file still needs
its token and an account — the rest of the desk does.

**`sessions` is a section of its own** for how the tiles behave; which screen draws them
stays in `panels`. It is merged key by key, so a file may name only what it changes, and
an unknown key inside it is an error like everywhere else.

| key | default | what it does, and what it costs |
|---|---|---|
| `seconds` | `true` | ticking timers and the spinner, a frame a second while anything works; `false` for minute steps |
| `agent_stale_min` | `30` | after how many silent minutes an agent that never reported an end leaves its tile |
| `min_age_sec` | `3` | how old a session has to be to become a tile; `0` for at once |
| `context_warn_tokens` | `0` | above this many tokens the count turns to the accent; `0` for never |
| `history_descriptions` | `true` | the earlier calls go by their descriptions; `false` for the commands |
| `short_commands` | `true` | a command without its leading `cd`, `set -e` and assignments |
| `short_paths` | `true` | Read, Write and Edit name the file without its path |
| `model_warn` | `{}` | per permission mode, which model or effort turns to the accent — [below](#model_warn); `{}` for never |

- `seconds` needs `tick_sec` of at most 1; `agent_stale_min` is at least 1, and a
  judgment, not a measurement.
- The two `short_` keys apply to the box and to the earlier calls, and
  `history_descriptions` to the earlier calls alone.
- **A call that asks for permission is shown from its start**, whatever these say; one too
  long to show ends in `…`.

#### model_warn

For a session left on the wrong model: a plan made on a large model at a high effort, the
work after it meant for a smaller one, and the switch forgotten. A rule turns the model and
the effort in a session tile's foot to the accent; the example above warns about Fable and
about any effort above `medium` in every mode except plan.

- **The keys are permission modes**, spelled as Claude Code writes them, case included:
  `auto`, `plan`, `default`, `acceptEdits`, `bypassPermissions`, `dontAsk`. The words on the
  chip (`ask`, `edits`, `bypass`) are not modes and never match. A name the panel does not
  know is accepted, so a new mode works without a release, and a misspelled one never
  matches.
- **`*` is every other mode, and a mode that is not known.** A mode's own entry replaces
  `*` whole, so `"plan": {}` silences plan mode, and `{}` never warns.
- **A rule** says `effort_above` (one of `low`, `medium`, `high`, `xhigh`, `max`: an effort
  above it warns) and `models` (a list of model families, case ignored), either or both. An
  effort the panel does not know is above every threshold: nothing shows that it is within
  the rule.
- **After a plan is approved, the rule is the one of the mode before the plan**, because
  that is the mode the session tile shows until the next prompt names one. A session that
  started in plan mode has no mode before it, so for that whole first turn the mode is not
  known and `*` answers. A lenient entry for the mode before the plan silences that turn.
- **The model and the effort are the last answer's.** A model changed in the tab shows, and
  stops warning, with the first answer it gives.
- **To take this out**, remove the key from `panel.json` first and only then go back to an
  older build: an older build rejects the key as unknown and shows the configuration error
  card instead of the session tiles.

**One program per screen.** A USB display's interface is claimed by whoever opens it:
another program drawing on the same screen, even once at logon, either takes it from the
panel or is refused. Retire it before adding the entry.

**`key` is the account's identity** — `<account uuid>:<org uuid>`, both from
`oauthAccount` in `~/.claude.json`, or straight from
`curl $B/api/accounts | jq -r '.[] | .key'`. The uuid alone is refused: it names
the user, and one user in two organizations has one. A `key` ending in `:` is
legal (an account the server saw with no organization). Two bands sharing an
email look alike, so give each its own `name`.

**`rotate` says how the screen is mounted**, in degrees counter-clockwise,
**added on top of the rotation the driver applies anyway** (`turing-rev-a` has
its own 90°, so `180` gives 270°). Only **`0` or `180`** are allowed — a quarter
turn would need a portrait layout, and the three that exist are all landscape
(480×320, 1280×720 and 1920×462); changing the angle alone would give either
scaling (this layout is hairline strokes, it would not survive that) or a payload
whose length does not fit the rectangle. Omitted means `0`. To check without changing the file:
`python -m panel --identify turing-rev-a#0 --rotate 180`.

**Brightness is per screen, because the scales are not comparable**: `ax206` is
0..7 (a firmware property), `turing-rev-a` is 0..100 %. Omitted means "this
driver's default". A top-level `brightness` next to `panels` is a
**configuration error**, not a compromise — `5` would mean mid-range on one
screen and nearly off on the other.

**`clock_seconds` and `clock_date` are the two halves of the clock face**,
independent, `clock_date` `true` by default and `clock_seconds` `false`: out of
the box you get `30.08.2026 21:07`, with `clock_seconds: true`
`30.08.2026 21:07:33`, `21:07:33` without the date, `21:07` with neither. Each
sets both faces at once — the header clock and the time in the alert banner —
because two different clock shapes in one product read as a bug.

Two keys and not one because the halves cost nothing like each other. **Only the
seconds are charged for**, on whichever face is up — the header clock, and the
alert banner once a card takes the screen. Neither waits for work to happen, so
they mean one write a second instead of one a minute — ~7 % of the TURZX, and on
the AX206, with no partial updates, a full 355 ms blit each time and ~35 % of USB
time instead of ~2.5 %. That is why they are opt-in: your panel.json is merged
over the defaults, so an opt-out default would start that blit on every AX206
configured before the key existed, and validation cannot object — such a file is
entirely correct. The date is free on the wire; it spends width in the header,
out of the account name's budget, and nothing else.

**The old shape (`"device": {...}` plus a top-level `brightness`) still
works** and turns into a one-entry `ax206` list. Migrating it automatically is safe,
because it had exactly one possible meaning — there was one driver. That is
the difference from `location`, where the value itself was untrustworthy.
`device` and `panels` together is an error: merging them would mean guessing.
An unknown key in the selector is also an error — it used to match nothing
and silently fall through to "the only thing visible".

**Accounts are two named fields, not a list** — the shape of the
configuration is the shape of the screen here, so a third account cannot be
added by accident. After `/login` to a new account you have to point at it
here and restart the client: the subscription is fixed when the connection is
made, and SSE has no back-channel.

**The screen is pointed at in the configuration, and the client never reaches
for another one.** Eventually there will be two identical modules on the bus
(one under a different program), and both carry the same `WCH32` serial
number — that is a firmware constant, not a per-unit number. Windows derives
both the instance ID (`USB\VID_1908&PID_0102\WCH32`) and the `ContainerID`
from that serial, so **both of those values will be identical for the two
modules** and, as selectors, do not tell them apart at all.

The key is therefore `port_path` — a port chain, e.g. `"3.4"`: port 3 of the
controller, port 4 of the hub on that port. Three things to know about it:

- **It contains no enumeration counter.** The previous version took
  `LocationInformation` from the registry (`"Port_#0004.Hub_#0005"`), where
  `Hub_#NNNN` is a hub instance index assigned at detection. That index jumped
  with the plug untouched, and the client stopped seeing its module. The old
  `"location"` in `panel.json` now ends in a **readable configuration error**
  with instructions, not a silent migration.
- **The bus number does not enter the key** — it is a synthetic index of the
  controller, the same nature as `Hub_#`. `--list` shows it as diagnostics.
  Should two modules give the same chain (possible only with two USB
  controllers sharing the same port number), the selection ends in an error —
  never a shot in the dark.
- **Moving the plug changes the key.** That is unavoidable when identifying by
  topology, which is why `--list` prints a line ready to paste in — with `model` in it,
  for a driver that has several.

Measured: `ports=(3,4)` matches the count from `DEVPKEY_Device_LocationPaths`
(`...#USB(3)#USB(4)`) and survives a device reset despite the USB address
jumping. Verified for **one** module at a time. The difference from the
previous version is qualitative, though: there is no longer anything to pair
up, because the chain comes from the same enumeration as the handle being
opened. Which module on the desk is which is, either way, settled only by
`--identify` — no reading resolves that.

The installer accepts a screen count: `.\deploy\install-task.ps1 -Panels 3`.
Without it, "OK" after the first line from the log would mean "drawing one out
of two". The script deliberately does not read `panel.json` — on a first
install that file does not exist yet.

The scheduled task must have "run **only when the user is logged on**" (the
network drive is mapped per session, and USB requires an interactive session)
and "stop after 3 days" turned off — enabled by default, it would kill the
panel every week.

## Diagnostics

| symptom | where to look |
|---|---|
| panel black / stale content | the tray icon's tooltip; `panel.log`, then `panel-tray.log`; is another program holding the module |
| no tray icon | `panel-tray.log` (pystray did not load: the panel is still supervised), `panel-guard.log`; is the task running; after a Quit nothing runs until the next logon or `Start-ScheduledTask` |
| the client restarts every few minutes | `panel-tray.log`: the exit code or "no heartbeat", and the client's peak memory; `panel.log` around the same time for the traceback |
| STOPPED next to the account name | someone chose Stop or Quit in the tray; the frozen clock in the header says when; the "data" time after the word says how old the numbers already were |
| "Panel stopped" card on the glass | Stop or Quit, with a client that did not answer, had no data yet, or met a screen that refused its stopped frame; the time on the card says when — `panel-tray.log` says which |
| "panel held by another process" | another program or a second instance of the client |
| `missed_csw` rising | we sent the wrong byte count — a bug in the code, not in the hardware (AX206 only; the serial screen confirms nothing) |
| serial screen: colors swapped, image "shifted" | byte drift after a torn write. A full repaint does **not** fix this — unplug and replug the screen |
| one screen draws, the other does not | each panel has its own backoff; look in the log for the line with its tag (`turing-rev-a 8.4: …`) |
| numbers stand still, age keeps rising | the stream is alive, but the probe is silent — that is the correct picture |
| "unknown" on both accounts | no frames; check the token and the keys in `panel.json` (a bare `uuid` from before contract v4 is refused by validation) |
| a hard failure with no trace | `panel.log.fault` (faulthandler — there is no console under `pythonw`) |
| the 9.2" stays dark or shows somebody else's picture | `panel.log` for the line tagged with its `name`: `panel held by another process` means another program drawing on the same screen |
| `no local data` on the tiles | the registry (`~/.claude/sessions`, or `$CLAUDE_CONFIG_DIR/sessions`) cannot be read, a record in it cannot (a harness that writes them differently: compare one with `sessions.Record`), Windows would not answer about its processes, or the reader thread ended — `panel.log` says `session thread is gone`; under the tray the client restarts by itself |
| `No open sessions` with tabs open | the filter says no to every one. The usual reason is a harness that writes `entrypoint` or `procStart` differently: compare a record with `sessions.is_open_tab`; `panel.log` has the harness version |
| a tab without a tile | is it a terminal session (only VS Code tabs get one), is it younger than `min_age_sec`, is there a 13th |
| a tile that does not go away | its process still runs: the record alone never keeps a tile |
| a tile stuck on `Asks permission` | a block that outlived a denial or an Esc; the same entry drives the alert card, and the escape hatch is the same |
| a tile stuck on `Waiting for agents` | an agent without an end; it leaves after `agent_stale_min` of silence |
