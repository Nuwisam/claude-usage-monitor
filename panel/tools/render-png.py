"""Render a scene to PNG — no panel and no network.

    python tools/render-png.py --scene base --out out.png --zoom 3
    python tools/render-png.py --view sessions --scene ten --out tiles.png

`--rgb565` pushes the image through the panel's packing and back, so the PNG
shows the real 5/6/5 quantization, not the prettier truth of a desktop screen.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from PIL import Image                                      # noqa: E402

from panel import fmt, render, status, tiles, views        # noqa: E402
from tests import fixtures, tile_scenes                    # noqa: E402


def blocked(key, reason, project, tool, machine, ago_s, **kw):
    return status.Blocked(key=key, reason=reason, project=project, tool=tool,
                          machine=machine, since=_shift(fixtures.NOW_ISO, ago_s),
                          account_uuid=None, **kw)


# Demo data shaped like the mockup: the same reasons, tools, name lengths
# and stamps, so a PNG can be laid against the design. The project names are MADE UP —
# just as the account addresses in fixtures.py come from example.org. Time anchor: fixtures.NOW_ISO.
def alert_scene(kind, now_ms, flood=False, seconds=True, date=True):
    """Alert card variants — one per layout."""
    kb = dict(key="a", reason="question", project="reporting-panel",
              tool="AskUserQuestion", machine="desktop", ago_s=245,
              detail="Dump scope: session only, session and week, or all the "
                     "limit windows",
              permission_mode="default")
    cum = dict(key="b", reason="plan", project="claude-usage-monitor",
               tool="ExitPlanMode", machine="laptop", ago_s=610,
               detail="A 6-step plan: layout.Alert, render._alert, AlertState, "
                      "geometry and quantization tests",
               agent_type="general-purpose", permission_mode="plan")
    gps = dict(key="c", reason="permission", project="photo-synchronizer-worktree",
               tool="Bash", machine="desktop", ago_s=20, detail="git status")

    if kind == "solo":
        items = [blocked(**kb)]
    elif kind == "pair":
        # In the mockup this block waits "a moment" — the same strings on both sides
        # let the render be compared to the design letter by letter.
        items = [blocked(**cum), blocked(**dict(kb, ago_s=28))]
    elif kind == "list":
        items = [blocked(**cum), blocked(**kb), blocked(**gps)]
    else:
        items = [blocked(**cum), blocked(**kb), blocked(**gps),
                 blocked("d", "permission", "cms-migration", "Edit", "laptop", 150),
                 blocked("e", "question", "notes-sync", "AskUserQuestion", "desktop", 98)]
    # The same order the running client uses (`status.parse_frame`): newest first. The
    # scene skips the parser, so without this the PNGs would teach an order the panel never draws.
    items.sort(key=lambda b: (b.since is None,
                              -b.since.timestamp() if b.since else 0.0,
                              b.key))
    return render.alert_state(items, now_ms, flood=flood, seconds=seconds, date=date)


def _shift(iso, seconds):
    from datetime import timedelta
    return fmt.parse_utc(iso) - timedelta(seconds=seconds)


def unpack_rgb565(payload, size):
    """The inverse of image_to_rgb565 — shows what the panel will really display."""
    w, h = size
    img = Image.new("RGB", size)
    px = img.load()
    for i in range(w * h):
        hi, lo = payload[2 * i], payload[2 * i + 1]
        r = hi & 0xF8
        g = ((hi & 0x07) << 5) | ((lo & 0xE0) >> 3)
        b = (lo & 0x1F) << 3
        px[i % w, i // w] = (r | (r >> 5), g | (g >> 6), b | (b >> 5))
    return img


def build(scene, now_ms, link="live", seconds=True, date=True):
    accounts = fixtures.SCENES[scene]()
    bands = []
    for i, acc in enumerate(accounts):
        if acc is None:
            bands.append(None)
            continue
        bands.append(render.band_state(acc, now_ms=now_ms, show_clock=(i == 0)))
    clock = fmt.panel_clock(fmt.parse_utc(fixtures.NOW_ISO), seconds, date)
    return render.ScreenState(clock=clock, link=link, bands=bands)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--view", default=views.BANDS, choices=(views.BANDS, views.SESSIONS),
                    help="which of the two views to draw; it decides the list of scenes "
                         "and the default canvas")
    ap.add_argument("--scene",
                    help="bands: %s; sessions: %s" % (", ".join(sorted(fixtures.SCENES)),
                                                      ", ".join(sorted(tile_scenes.SCENES))))
    ap.add_argument("--no-seconds", action="store_true",
                    help="sessions.seconds: false — minute steps and a still spinner")
    ap.add_argument("--out", default="panel.png")
    ap.add_argument("--zoom", type=int, default=1)
    ap.add_argument("--rgb565", action="store_true",
                    help="show the image after the panel's quantization")
    ap.add_argument("--link", default="live",
                    choices=("live", "reconnecting", "down"))
    ap.add_argument("--message", help="instead of the bands: a full-screen status card")
    ap.add_argument("--alert", choices=("solo", "pair", "list", "many"),
                    help="instead of the bands: a blocked-session card")
    ap.add_argument("--flood", action="store_true",
                    help="FULL frame: banner flooded with the accent plus the rail")
    # The clock face has two switches in panel.json, so the preview needs both — without
    # them this tool renders only the default, and the images in docs/handout/ stop being
    # "what the glass will show" for anyone who set either one.
    ap.add_argument("--no-clock-seconds", action="store_true",
                    help="clock_seconds: false — the face without seconds")
    ap.add_argument("--no-clock-date", action="store_true",
                    help="clock_date: false — the bare time, no date")
    ap.add_argument("--no-glue-pair", action="store_true",
                    help="glue_aligned_weekly_pair: false — the two weekly windows get "
                         "a rung each instead of sharing one row of two tracks")
    ap.add_argument("--marker", choices=("upper", "lower", "both"),
                    help="bands with the alert marker on the edge of the chosen band")
    ap.add_argument("--canvas", metavar="WxH",
                    help="which canvas to draw; picks the layout the same way the "
                         "client does (views.renderer_for). Default: 480x320 for the "
                         "bands, 1920x462 for the sessions")
    args = ap.parse_args()
    tiled = args.view == views.SESSIONS
    scenes = tile_scenes.SCENES if tiled else fixtures.SCENES
    scene = args.scene or ("six" if tiled else "base")
    if scene not in scenes:
        ap.error("--scene %s is not a scene of the %r view (have: %s)"
                 % (scene, args.view, ", ".join(sorted(scenes))))
    try:
        canvas = tuple(int(n) for n in (args.canvas or (
            "%dx%d" % views.TILE_CANVAS if tiled else "480x320")).lower().split("x"))
        if len(canvas) != 2 or min(canvas) < 1:
            raise ValueError
    except ValueError:
        ap.error("--canvas takes WxH, e.g. 480x320 or 1280x720")

    if tiled:
        if args.message:
            frame = views.card(canvas, args.message.split("|"))
        else:
            frame = views.renderer_for(args.view, canvas).frame(tiles.tiles_state(
                tile_scenes.snapshot(scene), tile_scenes.NOW_MS, tile_scenes.MONO,
                seconds=not args.no_seconds))
        return save(frame, args)

    now_ms = fmt.ms(fmt.parse_utc(fixtures.NOW_ISO))
    face = dict(seconds=not args.no_clock_seconds, date=not args.no_clock_date)
    state = build(scene, now_ms, args.link, **face)
    if args.marker:
        # The same dictionary as in the panel: `status.SHORT`, not a string typed in here.
        which = {"upper": (0,), "lower": (1,), "both": (0, 1)}[args.marker]
        for i in which:
            if state.bands[i] is not None:
                state.bands[i].alert = status.SHORT["permission" if i == 0 else "question"]
    if args.message:
        state.message = args.message.split("|")
    if args.alert:
        state.alert = alert_scene(args.alert, now_ms, flood=args.flood, **face)

    save(views.renderer_for(args.view, canvas,
                            glue_pair=not args.no_glue_pair).frame(state), args)


def save(frame, args):
    img = frame.image
    if args.rgb565:
        img = unpack_rgb565(frame.rgb565("be"), img.size)
    if args.zoom > 1:
        img = img.resize((img.width * args.zoom, img.height * args.zoom),
                         Image.NEAREST)
    img.save(args.out)
    print("%s  %dx%d  payload %d B" % (args.out, frame.image.width,
                                       frame.image.height, len(frame.rgb565("be"))))


if __name__ == "__main__":
    main()
