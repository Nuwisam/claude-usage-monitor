"""One rendered frame, N screens. No hardware.

The point of the fan-out is that the desk degrades one screen at a time: a panel
held by another program must not stop the one next to it, and it must not be able
to make a run look successful either.
"""
from panel import app as app_mod, config as C


class FakeLink:
    def __init__(self, tag, ok=True, canvas=(480, 320)):
        self.tag = tag
        self.ok = ok
        # Which canvas this screen wants drawn. The app groups its panels by this
        # before it renders anything, so a fake without one is never handed a frame.
        self.canvas = canvas
        self.frames = []
        self.forced = []
        self.closed = 0

    def send(self, frame, force=False):
        self.frames.append(frame)
        self.forced.append(force)
        return self.ok

    def close(self):
        self.closed += 1


def cfg(**over):
    data = {"stream_token": "t", "account_1": {"key": "u:o"},
            "panels": [{"backend": "ax206", "port_path": "3.4"},
                       {"backend": "ax206", "index": 1}]}
    data.update(over)
    return C.Config(data)


def app_with(links, **over):
    app = app_mod.App(cfg(**over))
    app.panels = links
    app.first_data_at = 1.0                # past the "hold the previous image" gate
    return app


def test_construction_builds_one_link_per_entry_and_touches_no_hardware():
    app = app_mod.App(cfg())
    assert [l.spec.backend for l in app.panels] == ["ax206", "ax206"]
    assert all(l.dev is None for l in app.panels)


def test_each_link_carries_its_own_mounting_angle():
    """One frame, two screens, one of them upside down. The angle belongs to the
    panel, not to the render: the frame handed out is the same object for both."""
    app = app_mod.App(cfg(panels=[{"backend": "ax206", "port_path": "3.4"},
                                  {"backend": "ax206", "index": 1,
                                   "rotate": 180}]))
    assert [l.spec.rotate for l in app.panels] == [0, 180]


def test_one_frame_reaches_every_panel():
    a, b = FakeLink("a"), FakeLink("b")
    frame = app_with([a, b]).tick()
    assert a.frames == [frame] and b.frames == [frame]


WIDE = (1280, 720)


def test_two_canvases_are_drawn_in_one_tick():
    """A wide screen next to a narrow one. Each gets a frame of ITS size, both built
    from the same screen state — not one frame stretched, and not two ticks."""
    narrow, wide = FakeLink("narrow"), FakeLink("wide", canvas=WIDE)
    app_with([narrow, wide]).tick()
    assert narrow.frames[0].image.size == (480, 320)
    assert wide.frames[0].image.size == WIDE
    assert narrow.frames[0] is not wide.frames[0]


def test_screens_on_one_canvas_share_the_frame_object():
    """Not merely equal frames: the payload and the rotations are memoised ON the
    frame, so two screens of a size have to pack the pixels once between them."""
    a, b, wide = FakeLink("a"), FakeLink("b"), FakeLink("wide", canvas=WIDE)
    app_with([a, b, wide]).tick()
    assert a.frames[0] is b.frames[0]


def test_a_canvas_is_rendered_once_however_many_screens_want_it():
    counted = []
    app = app_with([FakeLink("a"), FakeLink("b"), FakeLink("wide", canvas=WIDE)])
    app.tick()                                  # the first tick builds the renderers
    for canvas, renderer in list(app.renderers.items()):
        app.renderers[canvas] = _Counting(renderer, counted)
    app.tick()
    assert sorted(counted) == [(480, 320), WIDE], \
        "three screens on two canvases must cost two renders, not three"


class _Counting:
    """A renderer that records the canvas each `frame()` call was for."""

    def __init__(self, inner, log):
        self._inner = inner
        self._log = log

    def frame(self, state):
        out = self._inner.frame(state)
        self._log.append(out.image.size)
        return out


def test_the_wide_screen_gets_the_wide_layout_not_a_stretched_one():
    """Drawn by that canvas's own layout, not by the narrow one on a bigger sheet.
    A stretched frame would be the right SIZE and still wrong everywhere else."""
    from panel import layout as L, layout_wide as W

    app = app_with([FakeLink("narrow"), FakeLink("wide", canvas=WIDE)])
    app.tick()
    assert app.renderers[(C.BANDS, WIDE)].L is W
    assert app.renderers[(C.BANDS, (480, 320))].L is L


def test_a_failing_panel_does_not_stop_the_others():
    dead, alive = FakeLink("dead", ok=False), FakeLink("alive")
    app_with([dead, alive]).tick()
    assert len(alive.frames) == 1


def test_holding_draws_to_nobody():
    """Before the first data the previous run's image is better than anything we
    could draw, on every screen alike."""
    a = FakeLink("a")
    app = app_mod.App(cfg())
    app.panels = [a]
    assert app.tick() is None and a.frames == []


def test_run_once_forces_every_panel_and_reports_each(monkeypatch):
    a, dead = FakeLink("a"), FakeLink("dead", ok=False)
    app = app_with([a, dead])

    class NoStream:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr(app_mod.stream, "StreamClient", NoStream)
    got, frame, drew = app.run_once(wait_sec=0)
    assert got is True
    assert drew == [("a", True), ("dead", False)]
    assert a.forced == [True] and dead.forced == [True]
    assert a.closed == 1 and dead.closed == 1


# -- the stopped frame (Stop / Quit from the tray) ----------------------------


def fed(app):
    """The app with one real account in it, as a stream frame would leave it."""
    from tests import fixtures
    acc = fixtures.base()[0]
    app.cfg = cfg(account_1={"key": acc.key})
    app.accounts = {acc.key: acc}
    return app


def test_the_stopped_frame_keeps_the_numbers_and_says_stopped():
    """The owner's rule: Stop keeps the numbers on the glass, marked STOPPED, with
    nothing relative left — no age, no countdown — and the link mark down."""
    app = fed(app_with([FakeLink("a")]))
    state = app.stopped_screen()
    band = state.bands[0]
    assert band.stopped and band.ago.startswith("STOPPED · data ")
    assert " ago" not in band.ago, "no relative age on a frame nothing redraws"
    assert band.session is not None, "the numbers stay"
    lead, at = band.reset_session
    assert lead.startswith("reset ") and " in " not in lead and at is None
    assert state.link == "down" and state.alert is None and state.message is None


def test_the_stopped_clock_carries_the_date_even_without_clock_date():
    """A frozen "21:07" still up tomorrow reads as today's: the stopped face always
    has its date, whatever clock_date says for the live one."""
    app = fed(app_with([FakeLink("a")]))
    app.cfg = cfg(account_1=app.cfg._d["account_1"], clock_date=False)
    clock = app.stopped_screen().clock
    assert len(clock.split()) == 2 and clock.split()[0].count(".") == 2, clock


def test_paint_stopped_draws_every_screen_whole():
    a, b = FakeLink("a"), FakeLink("b")
    app = fed(app_with([a, b]))
    assert app.paint_stopped() is True
    assert a.forced == [True] and b.forced == [True]
    assert a.frames[0] is b.frames[0]


def test_a_stopped_frame_one_screen_refused_is_not_a_success():
    """One screen took it, the other kept its last LIVE frame: the supervisor has to
    be told (False -> keep.EXIT_STOPPED_BLANK -> its card on every screen)."""
    a, b = FakeLink("a"), FakeLink("b", ok=False)
    app = fed(app_with([a, b]))
    assert app.paint_stopped() is False
    assert a.forced == [True] and b.forced == [True]


def test_a_stopped_frame_no_screen_took_is_not_a_success():
    a, b = FakeLink("a", ok=False), FakeLink("b", ok=False)
    app = fed(app_with([a, b]))
    assert app.paint_stopped() is False


# -- session tiles next to the bands -------------------------------------------

BOARD = (1920, 462)


class TileLink(FakeLink):
    """A screen of session tiles. The plain FakeLink has no `view` on purpose: it is how
    a link looked before there were two, and it has to go on meaning the bands."""

    def __init__(self, tag, ok=True):
        super().__init__(tag, ok, canvas=BOARD)
        self.view = C.SESSIONS
        self.key = (C.SESSIONS, BOARD)


class FakeWatcher:
    def __init__(self, snapshot=None, alive=True):
        self.snapshot = snapshot
        self.alive = alive
        self.started = self.stopped = self.scans = 0

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def is_alive(self):
        return self.alive

    def scan(self):
        self.scans += 1
        return self.snapshot


def board(at):
    from panel import sessions as S
    return S.Snapshot([S.Session(id="a", title="A tab", project="p", state=S.IDLE,
                                 since_ms=0.0)], at)


def mixed(now=1000.0, snapshot=True, first_data=None):
    """A bands screen and a tiles screen, before any stream data."""
    clock = [now]
    app = app_mod.App(cfg(), monotonic=lambda: clock[0])
    bands, tiles = FakeLink("bands"), TileLink("tiles")
    app.panels = [bands, tiles]
    app.first_data_at = first_data
    app.watcher = FakeWatcher(board(now) if snapshot else None)
    return app, bands, tiles, clock


def test_tiles_draw_while_the_bands_are_on_hold():
    app, bands, tiles, _ = mixed()
    frame = app.tick()
    assert bands.frames == [], "the previous run's image stays until there is data"
    assert tiles.frames == [frame] and frame.image.size == BOARD


def test_a_tile_frame_does_not_end_the_hold_of_the_bands():
    """The latch is about the bands. Set by a tile frame it would put "waiting for first
    data" over the other screen's numbers on the second tick of every restart."""
    app, bands, tiles, clock = mixed()
    for _ in range(3):
        app.tick()
        clock[0] += 1
        app.watcher.snapshot = board(clock[0])
    assert bands.frames == [] and len(tiles.frames) == 3
    assert app.ever_painted is False


def test_both_views_draw_once_there_is_data():
    app, bands, tiles, _ = mixed(first_data=1.0)
    app.tick()
    assert bands.frames[0].image.size == (480, 320)
    assert tiles.frames[0].image.size == BOARD
    assert app.ever_painted is True


def test_the_tiles_wait_for_their_first_snapshot():
    app, bands, tiles, clock = mixed(snapshot=False)
    assert app.tick() is None and tiles.frames == []
    clock[0] += 9
    app.tick()
    assert tiles.frames == []


def test_a_reader_that_never_answers_is_said_out_loud():
    """Ten seconds in, the image of the previous run — with its timers — is the one thing
    that must not stand in for an answer."""
    app, bands, tiles, clock = mixed(snapshot=False)
    clock[0] += 11
    assert app.tiles_screen().message[0] == "no local data"
    app.tick()
    assert len(tiles.frames) == 1


def test_a_snapshot_that_stopped_moving_becomes_no_local_data():
    app, bands, tiles, clock = mixed()
    assert app.tiles_screen().message is None
    clock[0] += 10.5
    assert app.tiles_screen().message[0] == "no local data"


def test_a_board_that_cannot_be_drawn_does_not_take_the_bands_down():
    app, bands, tiles, _ = mixed(first_data=1.0)
    app.watcher.snapshot.sessions[0].since_ms = float("nan")
    app.tick()
    app.tick()
    assert len(bands.frames) == 2 and len(tiles.frames) == 2


def test_the_tiles_do_not_depend_on_the_contract():
    app, bands, tiles, _ = mixed(first_data=1.0)
    app.contract_mismatch = 99
    app.tick()
    assert app.tiles_screen().message is None and len(tiles.frames) == 1


def test_the_model_warning_rules_reach_the_tiles():
    app, _, _, _ = mixed()
    s = app.watcher.snapshot.sessions[0]
    s.model, s.effort = "Fable", "medium"
    assert app.tiles_screen().tiles[0].warn is False, "by default nothing is warned about"
    other = cfg(sessions={"model_warn": {"*": {"models": ["Fable"]}}})
    assert other.validate() == []
    app.cfg.sessions["model_warn"] = other.sessions["model_warn"]
    assert app.tiles_screen().tiles[0].warn is True


def test_stop_on_a_mixed_desk_marks_both():
    app, bands, tiles, _ = mixed()
    app = fed(app)
    app.panels, app.first_data_at = [bands, tiles], 1.0
    assert app.paint_stopped() is True
    assert bands.forced == [True] and tiles.forced == [True]
    assert tiles.frames[0].image.size == BOARD


def test_stop_before_any_data_leaves_no_live_tiles_behind():
    """False, so the supervisor draws its card everywhere; but the tiles are covered
    already, because a client run by hand has no supervisor."""
    app, bands, tiles, _ = mixed()
    assert app.paint_stopped() is False
    assert bands.frames == [] and tiles.forced == [True]


def test_stop_on_a_desk_of_tiles_alone_is_a_success():
    app, bands, tiles, _ = mixed()
    app.panels = [tiles]
    assert app.paint_stopped() is True


def test_the_stopped_tiles_carry_no_tiles():
    """A card and not the board: a timer that stopped looks exactly like a live one."""
    app, bands, tiles, _ = mixed()
    app.tick()
    live = tiles.frames[-1]
    app.paint_stopped()
    assert tiles.frames[-1].image.tobytes() != live.image.tobytes()
    assert app._stopped_card()[0] == "STOPPED"


class NoStream:
    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass

    def is_alive(self):
        return True


def test_run_once_on_tiles_alone_waits_for_no_stream(monkeypatch):
    app, bands, tiles, _ = mixed()
    app.panels = [tiles]
    watcher = app.watcher
    monkeypatch.setattr(app, "_build_watcher", lambda: watcher)
    monkeypatch.setattr(app_mod.stream, "StreamClient",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("stream")))
    got, frame, drew = app.run_once(wait_sec=30, hold_sec=0)
    assert got is True and drew == [("tiles", True)] and watcher.scans == 1
    assert watcher.started == 0, "one pass here and now, no thread"


def test_run_once_draws_both_views(monkeypatch):
    app, bands, tiles, _ = mixed(first_data=1.0)
    watcher = app.watcher
    monkeypatch.setattr(app, "_build_watcher", lambda: watcher)
    monkeypatch.setattr(app_mod.stream, "StreamClient", NoStream)
    got, frame, drew = app.run_once(wait_sec=0, hold_sec=0)
    assert drew == [("bands", True), ("tiles", True)]
    assert frame.image.size == (480, 320), "the first screen's"


def by_hand(monkeypatch, sleep=None):
    """A mixed desk for a client run by hand, and the stopped cards it drew."""
    app, bands, tiles, _ = mixed(first_data=1.0)
    watcher = app.watcher
    monkeypatch.setattr(app, "_build_watcher", lambda: watcher)
    monkeypatch.setattr(app_mod.stream, "StreamClient", NoStream)
    renderer, cards = app._renderer((C.SESSIONS, BOARD)), []
    real = renderer.card
    monkeypatch.setattr(renderer, "card", lambda lines: cards.append(real(lines)) or cards[-1])
    if sleep is not None:
        monkeypatch.setattr(app_mod.time, "sleep", sleep)
    return app, bands, tiles, cards


def test_run_once_shows_the_board_and_leaves_a_card(monkeypatch):
    held = []
    app, bands, tiles, cards = by_hand(
        monkeypatch, lambda sec: held.append((sec, len(tiles.frames), tiles.closed)))
    app.run_once(wait_sec=0)
    assert held == [(10.0, 1, 0)], "the live board is what the owner looks at"
    assert len(tiles.frames) == 2 and tiles.frames[-1] is cards[0]
    assert tiles.forced == [True, True] and tiles.closed == 1
    assert len(bands.frames) == 1, "the bands keep theirs"


def test_run_once_holds_nothing_it_did_not_draw(monkeypatch):
    held = []
    app, bands, tiles, cards = by_hand(monkeypatch, held.append)
    tiles.ok = False
    app.run_once(wait_sec=0)
    assert held == []


def test_an_interrupted_run_once_leaves_a_card(monkeypatch):
    import pytest

    def interrupt(sec):
        raise KeyboardInterrupt
    app, bands, tiles, cards = by_hand(monkeypatch, interrupt)
    with pytest.raises(KeyboardInterrupt):
        app.run_once(wait_sec=0)
    assert tiles.frames[-1] is cards[0] and tiles.closed == 1


def test_an_interrupt_over_the_card_still_closes_the_screens(monkeypatch):
    import pytest

    def interrupt():
        raise KeyboardInterrupt
    app, bands, tiles, cards = by_hand(monkeypatch, lambda sec: None)
    monkeypatch.setattr(app, "_stop_boards", interrupt)
    with pytest.raises(KeyboardInterrupt):
        app.run_once(wait_sec=0)
    assert bands.closed == 1 and tiles.closed == 1


def test_an_interrupted_client_leaves_a_card(monkeypatch):
    import pytest

    def interrupt(delay):
        raise KeyboardInterrupt
    app, bands, tiles, cards = by_hand(monkeypatch)
    monkeypatch.setattr(app, "_wait", interrupt)
    with pytest.raises(KeyboardInterrupt):
        app.run()
    assert len(tiles.frames) == 2 and tiles.frames[-1] is cards[0]
    assert tiles.closed == 1 and len(bands.frames) == 1


def test_an_interrupt_while_the_board_is_drawn_leaves_a_card(monkeypatch):
    """The other place a Ctrl-C lands: not in a wait but in a blit, on both ways in."""
    import pytest
    for start in (lambda app: app.run(), lambda app: app.run_once(wait_sec=0)):
        app, bands, tiles, cards = by_hand(monkeypatch)
        real = tiles.send

        def interrupted(frame, force=False):
            tiles.send = real
            real(frame, force)
            raise KeyboardInterrupt
        tiles.send = interrupted
        with pytest.raises(KeyboardInterrupt):
            start(app)
        assert len(tiles.frames) == 2 and tiles.frames[-1] is cards[0]
        assert tiles.closed == 1


def test_no_screen_of_tiles_means_no_reader():
    app = app_mod.App(cfg())
    assert app._build_watcher() is None


def test_a_dead_reader_ends_the_process_under_a_supervisor(monkeypatch):
    import pytest
    app, bands, tiles, _ = mixed()
    watcher = app.watcher
    watcher.alive = False
    monkeypatch.setattr(app, "_build_watcher", lambda: watcher)
    monkeypatch.setattr(app_mod.stream, "StreamClient", NoStream)
    monkeypatch.setattr(app_mod, "supervised", lambda: True)
    with pytest.raises(app_mod.WatcherDied):
        app.run()
    assert watcher.started == 1 and watcher.stopped == 1
    assert tiles.closed == 1


def test_a_dead_reader_without_a_supervisor_keeps_the_bands_going(monkeypatch):
    app, bands, tiles, clock = mixed(first_data=1.0)
    watcher = app.watcher
    watcher.alive = False
    monkeypatch.setattr(app, "_build_watcher", lambda: watcher)
    monkeypatch.setattr(app_mod.stream, "StreamClient", NoStream)
    monkeypatch.setattr(app_mod, "supervised", lambda: False)
    ticks = []

    def wait(delay):
        ticks.append(1)
        if len(ticks) == 3:
            app.stop.set()
    monkeypatch.setattr(app, "_wait", wait)
    app.run()
    assert len(bands.frames) == 3


def test_a_screen_of_tiles_with_an_unknown_model_still_constructs():
    """Construction must not raise: the stand-in canvas is one the VIEW can draw."""
    app = app_mod.App(cfg(panels=[{"backend": "turzx-usb", "model": "8.8",
                                   "view": "sessions"}]))
    assert app.panels[0].key == (C.SESSIONS, BOARD)


def test_the_configured_desk_of_two_views_gets_two_renderers():
    app = app_mod.App(cfg(panels=[
        {"backend": "turzx-usb", "port_path": "5"},
        {"backend": "turzx-usb", "model": "9.2", "view": "sessions"}]))
    assert set(app.renderers) == {(C.BANDS, (1280, 720)), (C.SESSIONS, BOARD)}


def test_no_data_means_no_stopped_frame():
    """Before the first data there are no numbers of ours: nothing is drawn, and the
    supervisor puts up its own card (keep.EXIT_STOPPED_BLANK)."""
    a = FakeLink("a")
    app = app_with([a])
    app.first_data_at = None
    assert app.stopped_screen() is None
    assert app.paint_stopped() is False
    assert a.frames == []
