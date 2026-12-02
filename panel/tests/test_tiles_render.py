"""The words on a tile and the pixels they become."""
import pytest
from PIL import ImageChops, Image

from panel import config as C, draw, fmt, layout_tiles as L, sessions as S, theme, tiles
from tests import tile_scenes as scenes

NOW = scenes.NOW_MS


def board(name, seconds=True, mono=scenes.MONO):
    return tiles.tiles_state(scenes.snapshot(name), NOW, mono, seconds)


def render(state):
    return tiles.TilesRenderer().frame(state)


def ink(img, box, bg):
    """The bounding box of everything that is not background inside `box`."""
    crop = img.crop(box)
    return ImageChops.difference(crop, Image.new("RGB", crop.size, bg)).getbbox()


# -- words ---------------------------------------------------------------------


def words(state, **kw):
    return tiles.tile_of(S.Session(id="x", title="T", project="p", state=state,
                                   since_ms=NOW - 72000, **kw), NOW)


@pytest.mark.parametrize("state,label", [
    (S.PERMISSION, "Asks permission"), (S.QUESTION, "Question"),
    (S.PLAN, "Plan to approve"), (S.AGENTS, "Waiting for agents"), (S.IDLE, "Your turn")])
def test_labels(state, label):
    assert words(state).label == label


@pytest.mark.parametrize("tool,verb", [
    ("Bash", "Working…"), ("Edit", "Working…"), ("Agent", "Working…"),
    (None, "Thinking…"), ("mcp__docs__search", "Working…")])
def test_verbs(tool, verb):
    assert words(S.WORKING, tool=tool).label == verb


@pytest.mark.parametrize("state,label", [
    (S.WORKING, "Busy…"), (S.PERMISSION, "Waiting for you"), (S.IDLE, "Your turn")])
def test_what_only_the_registry_says_is_not_guessed_further(state, label):
    assert words(state, registry_only=True).label == label


@pytest.mark.parametrize("count", [1, 12])
def test_a_tab_nothing_is_known_about_has_no_word_clock_or_glyph(monkeypatch, count):
    t = tiles.tile_of(S.Session(id="x", title="T", state=S.UNKNOWN, text="Done."), NOW)
    assert (t.label, t.clock, t.body, t.box_tool) == ("", "", "", "")
    for glyph in ("dot", "spinner", "triangle", "steps"):
        monkeypatch.setattr(draw, glyph, lambda *a: pytest.fail("a glyph"))
    render(tiles.TilesState([t] * count))


def test_a_tab_that_waits_for_nobody_knows_what_is_not_drawn_as_a_permission(monkeypatch):
    t = words(S.PERMISSION, registry_only=True)
    assert (t.state, t.body, t.box_tool) == (tiles.ASKS, "", "")
    assert tiles._PALETTES[t.state] is not tiles._PALETTES[S.PERMISSION]
    monkeypatch.setattr(draw, "triangle",
                        lambda *a: (_ for _ in ()).throw(AssertionError("a permission")))
    for count in (1, 12):
        render(tiles.TilesState([t] * count))


@pytest.mark.parametrize("tokens,warn,full", [
    (800001, 800000, True), (800000, 800000, False), (900000, 0, False),
    (None, 800000, False)])
def test_the_context_past_its_threshold(tokens, warn, full):
    s = S.Session(id="x", state=S.IDLE, context=tokens)
    assert tiles.tile_of(s, NOW, context_warn=warn).full is full


@pytest.mark.parametrize("palette", theme.TILES)
def test_the_accent_of_a_full_context_is_seen_on_every_tile(palette):
    assert theme.to_rgb565_pair(theme.ACCENT) not in (
        theme.to_rgb565_pair(palette.bg), theme.to_rgb565_pair(palette.foot))


def rules(raw):
    """`sessions.model_warn` as the panel gets it: through validation."""
    cfg = C.Config({"sessions": {"model_warn": raw}})
    cfg.validate()
    return cfg.sessions["model_warn"]


#: Plan mode on Fable, the work after it on Opus medium.
OWNER = {"*": {"effort_above": "medium", "models": ["fable"]}, "plan": {}}
FABLE_IN_AUTO = {"auto": {"models": ["fable"]}}


@pytest.mark.parametrize("mode,model,effort,raw,warn", [
    ("auto", "Fable", "medium", OWNER, True),
    ("auto", "Opus", "high", OWNER, True),
    ("auto", "Opus", "xhigh", OWNER, True),
    ("auto", "Opus", "medium", OWNER, False),
    ("auto", "Opus", "low", OWNER, False),
    ("auto", "Opus", None, OWNER, False),
    ("auto", "Opus", "", OWNER, False),
    # A plan approved in a session that started in plan mode: no mode is known.
    (None, "Fable", "xhigh", OWNER, True),
    (None, "Fable", "xhigh", FABLE_IN_AUTO, False),
    ("plan", "Fable", "xhigh", OWNER, False),
    ("plan", "Fable", "xhigh", FABLE_IN_AUTO, False),
    ("auto", "Opus", "xhigh",
     {"*": {"effort_above": "medium"}, "auto": {"effort_above": "xhigh"}}, False),
    ("auto", "Opus", "max", {"*": {"effort_above": "xhigh"}}, True),
    ("default", "Opus", "xhigh", {"default": {"effort_above": "medium"}}, True),
    ("default", "Opus", "xhigh", {"ask": {"effort_above": "medium"}}, False),
    ("auto", "Opus", "ultra", OWNER, True),
    ("auto", "Opus", "ultra", {"*": {"models": ["fable"]}}, False),
    ("auto", None, "xhigh", {"*": {"models": ["fable"]}}, False),
    ("auto", "Fable", "xhigh", {}, False)])
def test_the_model_warning(mode, model, effort, raw, warn):
    s = S.Session(id="x", state=S.IDLE, mode=mode, model=model, effort=effort)
    assert tiles.tile_of(s, NOW, model_warn=rules(raw)).warn is warn


def test_no_rules_no_warning():
    s = S.Session(id="x", state=S.IDLE, mode="auto", model="Fable", effort="max")
    assert tiles.tile_of(s, NOW).warn is False
    assert tiles.tiles_state(S.Snapshot([s], scenes.MONO), NOW, scenes.MONO).tiles[0].warn \
        is False


@pytest.mark.parametrize("warn,full", [(False, False), (True, False), (False, True),
                                       (True, True)])
def test_the_warning_colors_the_model_and_the_effort_only(monkeypatch, warn, full):
    t = tiles.tile_of(scenes.session("T", "p", "b", S.IDLE, 5, mode="auto", model="Opus",
                                     effort="xhigh", context=312000), NOW)
    t.warn, t.full = warn, full
    fills = {}
    real = draw.text

    def spy(d, xy, s, f, fill, anchor=None):
        fills[s] = fill
        return real(d, xy, s, f, fill, anchor)
    monkeypatch.setattr(draw, "text", spy)
    render(tiles.TilesState([t]))
    foot = tiles._PALETTES[S.IDLE].foot
    assert fills["Opus · xhigh · "] == (theme.ACCENT if warn else foot)
    assert fills["312k"] == (theme.ACCENT if full else foot)


def test_waiting_is_neither():
    t = words(S.WAITING, tool="Monitor", detail="until done")
    assert (t.label, t.box_tool) == ("Waiting…", "Monitor")


def test_an_mcp_tool_is_called_by_its_own_name():
    assert words(S.WORKING, tool="mcp__docs__search").box_tool == "search"


def test_a_plan_says_only_that_it_waits():
    t = words(S.PLAN, tool="ExitPlanMode", detail="1. do this")
    assert t.box_tool == "" and t.body == "" and t.clock == "1:12"


def test_unknown_is_left_out_and_never_a_zero():
    t = tiles.tile_of(S.Session(id="x", state=S.WORKING), NOW)
    assert (t.clock, t.context, t.model, t.sub, t.box_tool) == ("", "", "", "", "")


def test_the_board_says_nothing_before_the_first_snapshot():
    assert tiles.tiles_state(None, NOW, 0.0) is None


def test_the_three_faces_without_tiles():
    assert board("empty").message[0] == "No open sessions"
    assert board("stale").message[0] == "no local data"
    old = tiles.tiles_state(scenes.snapshot("six"), NOW, scenes.MONO + 10.5)
    assert old.message[0] == "no local data"


def test_an_unreadable_registry_is_not_an_empty_desk():
    assert board("stale").message != board("empty").message


@pytest.mark.parametrize("raw,want", [
    ("a\nb\tc", "a b c"), ("ok \U0001F600 done", "ok done"), ("x​y", "xy"),
    ("zażółć", "zażółć"), ("", ""), (None, "")])
def test_text_is_made_drawable(raw, want):
    assert tiles.clean(raw) == want


@pytest.mark.parametrize("raw,want", [
    ("[PR #321](https://example.org/a/b) is in", "PR #321 is in"),
    ("merged as `abc123`, **done**", "merged as abc123, done"),
    ("## Result it works", "Result it works"), ("issue #5 stays", "issue #5 stays"),
    ("a [cut link](https://exam", "a cut link"), ("2 * 3 and a_b", "2 * 3 and a_b"),
    ("", ""), (None, "")])
def test_prose_loses_its_markup(raw, want):
    assert tiles.plain(raw) == want


def test_a_command_keeps_its_backticks():
    assert words(S.WORKING, tool="Bash", detail="echo `date`").box_text == "echo `date`"


# -- times ---------------------------------------------------------------------


@pytest.mark.parametrize("s,live,coarse", [
    (0, "0 s", "<1 min"), (26, "26 s", "<1 min"), (60, "1:00", "1 min"),
    (72, "1:12", "1 min"), (3599, "59:59", "59 min"), (3600, "1 h 00", "1 h 00"),
    (3900, "1 h 05", "1 h 05"), (90000, "1 d 1 h", "1 d 1 h"), (-5, "0 s", "<1 min")])
def test_running(s, live, coarse):
    assert fmt.running(NOW - s * 1000, NOW) == live
    assert fmt.running(NOW - s * 1000, NOW, seconds=False) == coarse


@pytest.mark.parametrize("s,want", [(0, "now"), (59, "now"), (728, "12 min"),
                                    (3900, "1 h 05"), (200000, "2 d 7 h"), (-9, "now")])
def test_idle(s, want):
    assert fmt.idle(NOW - s * 1000, NOW) == want


@pytest.mark.parametrize("n,want", [(None, ""), (0, "0"), (12, "1k"), (312400, "312k"),
                                    (999499, "999k"), (999500, "1.00M"),
                                    (999999, "1.00M"), (1021000, "1.02M")])
def test_tokens(n, want):
    assert fmt.tokens(n) == want


# -- pixels --------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(scenes.SCENES))
def test_every_scene_draws_and_draws_the_same_again(name):
    a, b = render(board(name)), render(board(name))
    assert a.image.size == (1920, 462)
    assert a.image.tobytes() == b.image.tobytes()


@pytest.mark.parametrize("name", sorted(scenes.SCENES))
def test_nothing_is_drawn_outside_the_tiles(name):
    state = board(name)
    img = render(state).image
    if state.message:
        return
    n = len(state.tiles) if state.more is None else L.SLOTS + 1
    boxes = [b for b, _ in L.boxes(n)] + ([L.more_box()] if state.more else [])
    for x0, y0, x1, y1 in boxes:
        img.paste(theme.PAGE, (x0, y0, x1, y1))
    assert ink(img, (0, 0, 1920, 462), theme.PAGE) is None


def longest(state, full):
    """A tile with every field as long as it can get."""
    return tiles.tile_of(S.Session(
        id="x", title="Word " * 60, project="p" * 80, branch="b" * 80, state=state,
        since_ms=NOW - 86400000 * 12, tool="mcp__server__" + "t" * 80, detail="d" * 400,
        question="Question " * 60, text="Sentence " * 120, model="Longfamilyname",
        context=1021000, compacted=(1021000, 1021000), mode="averylongmodename",
        effort="averylongeffort",
        history=[(NOW, "mcp__server__" + "t" * 80, "d" * 400)] * 8,
        commands=[S.Command("b%d" % i, "Description " * 9, NOW - 86400000 * 12)
                  for i in range(40)],
        agents=[S.Agent("a%d" % i, "Description " * 9, tool="T" * 60) for i in range(40)]),
        NOW)


@pytest.mark.parametrize("state", [S.PERMISSION, S.QUESTION, S.PLAN, S.WORKING, S.AGENTS,
                                   S.IDLE, S.WAITING, S.COMPACTING, S.COMPACTED,
                                   S.UNKNOWN])
@pytest.mark.parametrize("count", [1, 3, 6, 12])
def test_the_longest_words_stay_inside_their_padding(state, count):
    full = count <= 6
    tile = longest(state, full)
    img = render(tiles.TilesState([tile] * count)).image
    x0, y0, x1, y1 = L.boxes(count)[0][0]
    bg = tiles._PALETTES[state].bg
    top = y0 + L.EDGE + L.RADIUS
    # The gutters on both sides of the text, and the strip under the last line.
    assert ink(img, (x0, top, x0 + L.PAD_X, y1 - L.RADIUS), bg) is None
    # (One pixel of it: the soft edge of a right-aligned letter.)
    assert ink(img, (x1 - L.PAD_X + 1, top, x1, y1 - L.RADIUS), bg) is None
    M = L.Full if full else L.Half
    assert ink(img, (x0 + L.RADIUS, y1 - M.PAD_BOTTOM + 6, x1 - L.RADIUS, y1), bg) is None


def drawn_rows(monkeypatch, session, count=1):
    """The strings the agent part of one tile puts on the glass, in order."""
    seen = []
    real = draw.text

    def spy(d, xy, s, f, fill, anchor=None):
        seen.append(s)
        return real(d, xy, s, f, fill, anchor)
    monkeypatch.setattr(draw, "text", spy)
    render(tiles.TilesState([tiles.tile_of(session, NOW)] * count))
    return seen


def test_agents_are_listed_with_what_they_do(monkeypatch):
    seen = drawn_rows(monkeypatch, scenes.waiting_for_agents())
    assert "Waiting for agents" in seen
    for tool in ("Read", "Grep", "Bash", "Glob"):
        assert tool in seen
    assert "Search for open TODOs" in seen


def test_the_rest_of_the_agents_is_a_count(monkeypatch):
    seen = drawn_rows(monkeypatch, scenes.many_agents())
    rows = [s for s in seen if s.startswith("Candidate")]
    assert "+ %d more" % (11 - len(rows)) in seen and len(rows) >= 6


def test_the_list_gets_more_room_when_there_is_no_box(monkeypatch):
    many = dict(agents=[S.Agent("a%d" % i, "Agent %d" % i) for i in range(30)])
    def rows(state, **kw):
        return sum(1 for s in drawn_rows(monkeypatch, scenes.session(
            "T", "p", "b", state, 5, **dict(many, **kw))) if s.startswith("Agent "))
    assert rows(S.AGENTS) > rows(S.WORKING, tool="Bash", detail="d" * 300) >= 4


def test_a_half_tile_with_a_command_counts_its_agents(monkeypatch):
    seen = drawn_rows(monkeypatch, scenes.working_with_agents(), count=12)
    assert "5 agents" in seen and "Review of the hooks" not in seen


def test_one_agent_is_one_agent(monkeypatch):
    one = scenes.session("T", "p", "b", S.WORKING, 5, tool="Bash", detail="ls",
                         agents=[S.Agent("a", "Look")])
    assert "1 agent" in drawn_rows(monkeypatch, one, count=12)


def test_waiting_for_agents_shrinks_before_it_is_truncated(monkeypatch):
    for count in (1, 12):
        assert "Waiting for agents" in drawn_rows(
            monkeypatch, scenes.waiting_for_agents(), count=count)


def background(n, state=S.IDLE, **kw):
    kw = dict({"text": "Sentence " * 120}, **kw)
    return scenes.session("T", "p", "b", state, 5, commands=[
        S.Command("b%d" % i, "Command %d" % i, NOW - 300000) for i in range(n)], **kw)


@pytest.mark.parametrize("count", [1, 12])
@pytest.mark.parametrize("state", [S.IDLE, S.COMPACTED, S.WORKING, S.WAITING, S.COMPACTING])
def test_a_background_command_is_seen(monkeypatch, state, count):
    seen = drawn_rows(monkeypatch, background(1, state, tool="Bash", detail="d" * 300), count)
    assert "Command 0" in seen and "5 min" in seen


def test_background_commands_that_do_not_fit_are_a_count(monkeypatch):
    assert "3 in background" in drawn_rows(monkeypatch, background(3), count=12)
    seen = drawn_rows(monkeypatch, background(9))
    assert "Command 0" in seen and any(s.endswith(" more") for s in seen)


def test_agents_come_before_background_commands(monkeypatch):
    seen = drawn_rows(monkeypatch, background(
        1, S.WORKING, agents=[S.Agent("a", "Look around")]))
    assert "Look around" in seen and "Command 0" not in seen


def test_a_background_command_does_not_tick():
    a = tiles.tiles_state(S.Snapshot([background(2)], 0.0), NOW, 1.0)
    b = tiles.tiles_state(S.Snapshot([background(2)], 0.0), NOW + 1000, 2.0)
    assert same(render(a), render(b))


def test_the_two_faces_of_a_compaction():
    t = words(S.COMPACTING, text="the last words")
    assert (t.label, t.body, t.clock) == ("Compacting…", "", "1:12")
    t = words(S.COMPACTED, text="the last words", compacted=(821294, 35544))
    assert (t.label, t.body, t.clock) == ("Compacted", "821k → 36k tokens", "1 min")
    assert words(S.COMPACTED, compacted=(None, 35544)).body == ""


@pytest.mark.parametrize("count", [1, 6, 12])
def test_a_title_is_one_line_however_long(monkeypatch, count):
    seen = drawn_rows(monkeypatch, scenes.session("Word " * 80, "p", "b", S.IDLE, 5), count)
    titles = [s for s in seen if s.startswith("Word")]
    assert len(titles) == count and all(s.endswith("…") for s in titles)


@pytest.mark.parametrize("count", [1, 12])
def test_a_plan_and_a_question_do_not_share_a_mark(monkeypatch, count):
    assert "?" not in drawn_rows(monkeypatch, scenes.plan(), count)
    marks = []
    for state in (S.PLAN, S.QUESTION):
        img = render(tiles.TilesState([tiles.tile_of(
            scenes.session("T", "p", "b", state, 5), NOW)] * count)).image
        x0, y0, _, _ = L.boxes(count)[0][0]
        M = L.Full if count <= 6 else L.Half
        top = y0 + L.EDGE + M.PAD_TOP + M.TITLE_LINE + M.SUB_GAP + M.SUB_LINE + M.GAP
        marks.append(img.crop((x0 + L.PAD_X, top, x0 + L.PAD_X + L.GLYPH_W,
                               top + M.STATE_LINE)).tobytes())
    assert marks[0] != marks[1]


CALLS = [(NOW - 60000 * (9 - i), "Read", "file%d.py" % i) for i in range(8)]


def test_the_calls_of_the_turn_fill_what_is_left(monkeypatch):
    seen = drawn_rows(monkeypatch, scenes.session(
        "T", "p", "b", S.WORKING, 5, tool="Bash", detail="ls", history=CALLS))
    assert tiles.EARLIER in seen and "file7.py" in seen
    rows = [s for s in seen if s.startswith("file")]
    assert rows == sorted(rows) and len(rows) >= 5, "the newest last"
    seen = drawn_rows(monkeypatch, scenes.session(
        "T", "p", "b", S.IDLE, 5, text="Done.", history=CALLS))
    assert "Earlier" in seen


def test_every_row_starts_right_after_its_own_tool(monkeypatch):
    def starts(*names):
        seen = {}
        real = draw.text

        def spy(d, xy, s, f, fill, anchor=None):
            seen[s] = xy[0]
            return real(d, xy, s, f, fill, anchor)
        with monkeypatch.context() as m:
            m.setattr(draw, "text", spy)
            render(tiles.TilesState([tiles.tile_of(scenes.session(
                "T", "p", "b", S.IDLE, 5, history=[
                    (NOW, n, "row%d" % i) for i, n in enumerate(names)]), NOW)] * 4))
        return seen
    alone, beside = starts("Bash", "Read"), starts("Bash", "SendMessage")
    assert alone["row0"] == alone["row1"] == beside["row0"] < beside["row1"]
    assert "SendMessa…" in beside
    five = starts("Bash", "Write")
    assert five["row0"] == alone["row0"] < five["row1"] < beside["row1"]


def test_a_tool_with_nothing_after_it_is_named_in_full(monkeypatch):
    s = scenes.session("T", "p", "b", S.IDLE, 5, history=[(NOW, "SendMessage", "")])
    assert "SendMessage" in drawn_rows(monkeypatch, s, 4)


def test_no_calls_no_heading_and_never_on_a_half(monkeypatch):
    s = scenes.session("T", "p", "b", S.WORKING, 5)
    assert tiles.EARLIER not in drawn_rows(monkeypatch, s)
    s = scenes.session("T", "p", "b", S.WORKING, 5, history=CALLS)
    assert tiles.EARLIER not in drawn_rows(monkeypatch, s, count=12)


def test_agents_come_before_the_calls(monkeypatch):
    many = [S.Agent("a%d" % i, "Agent %d" % i) for i in range(30)]
    seen = drawn_rows(monkeypatch, scenes.session("T", "p", "b", S.AGENTS, 5, agents=many,
                                                  history=CALLS))
    assert "Agent 0" in seen and tiles.EARLIER not in seen


def test_a_permission_shows_its_calls_or_says_where_to_answer(monkeypatch):
    def seen(**kw):
        return drawn_rows(monkeypatch, scenes.permission(**kw), count=6)
    assert tiles.ANSWER_HINT in seen()
    assert tiles.ANSWER_HINT not in seen(history=CALLS)
    assert tiles.EARLIER in seen(history=CALLS)


@pytest.mark.parametrize("raw,want", [("default", "ask"), ("auto", "auto"), ("plan", "plan"),
                                      (None, ""), ("acceptEdits", "edits"),
                                      ("somethingnewer", "somethingn")])
def test_modes(raw, want):
    assert words(S.IDLE, mode=raw).mode == want


@pytest.mark.parametrize("count", [1, 12])
def test_the_foot_is_mode_model_dot_tokens(monkeypatch, count):
    seen = drawn_rows(monkeypatch, scenes.session("T", "p", "b", S.IDLE, 5, mode="auto",
                                                  model="Opus", context=312000), count)
    assert {"auto", "Opus · ", "312k"} <= set(seen)
    seen = drawn_rows(monkeypatch, scenes.session("T", "p", "b", S.IDLE, 5, model="Opus"),
                      count)
    assert "Opus" in seen, "no tokens, no dot"


@pytest.mark.parametrize("count,model,effort,context,want", [
    (12, "Opus", "xhigh", 917000, "Opus · xhigh · "),
    (12, "Opus", "medium", 917000, "Opus · medium · "),
    (12, "Sonnet", "medium", 1021000, "Sonnet · med · "),
    (6, "Sonnet", "medium", 1021000, "Sonnet · med · "),
    (3, "Sonnet", "medium", 1021000, "Sonnet · medium · "),
    (12, "Opus", "high", None, "Opus · high"), (12, "Opus", None, 5000, "Opus · "),
    (12, "Opus", "", None, "Opus")])
def test_the_effort_stands_between_the_model_and_the_tokens(monkeypatch, count, model, effort,
                                                            context, want):
    seen = drawn_rows(monkeypatch, scenes.session(
        "T", "p", "b", S.IDLE, 5, mode="auto", model=model, effort=effort,
        context=context), count)
    assert want in seen


def test_short_of_room_the_model_gives_way(monkeypatch):
    seen = drawn_rows(monkeypatch, scenes.session(
        "T", "p", "b", S.IDLE, 5, mode="auto", model="Longfamilyname", effort="xhigh",
        context=1021000), 12)
    assert any(s.startswith("L") and s.endswith("… · xhigh · ") for s in seen)


# -- what moves ----------------------------------------------------------------


def same(a, b):
    return a.image.tobytes() == b.image.tobytes()


def test_the_permission_mark_blinks_once_a_second():
    a = render(board("six", mono=1000.0))
    b = tiles.TilesState(board("six").tiles, phase=board("six").phase, lit=False)
    assert not same(a, render(b))


def test_the_blink_survives_seconds_off():
    lit = board("six", seconds=False, mono=1000.0)
    dark = board("six", seconds=False, mono=1001.0)
    assert lit.lit and not dark.lit


def test_without_seconds_the_spinner_stands_still():
    assert board("ten", False, 1000.0).phase == board("ten", False, 1001.0).phase
    assert board("ten", True, 1000.0).phase != board("ten", True, 1001.0).phase


def test_a_board_of_finished_tabs_does_not_move_within_a_minute():
    """No frame goes out for an unchanged image, so this is what it costs to show a desk
    on which nothing happens: nothing."""
    snap = S.Snapshot([scenes.done(0), scenes.done(1)], 0.0)
    a = tiles.tiles_state(snap, NOW, 1.0)
    b = tiles.tiles_state(snap, NOW + 1000, 2.0)
    assert same(render(a), render(b))


def test_a_working_tab_moves_every_second():
    snap = S.Snapshot([scenes.editing()], 0.0)
    assert not same(render(tiles.tiles_state(snap, NOW, 1.0)),
                    render(tiles.tiles_state(snap, NOW + 1000, 2.0)))


# -- colors --------------------------------------------------------------------


@pytest.mark.parametrize("palette", theme.TILES)
def test_everything_on_a_tile_survives_quantization(palette):
    for fg, bg in palette.pairs():
        assert theme.to_rgb565_pair(fg) != theme.to_rgb565_pair(bg)


@pytest.mark.parametrize("palette", theme.TILES)
def test_a_tile_stands_out_from_the_page(palette):
    assert theme.to_rgb565_pair(palette.bg) != theme.to_rgb565_pair(theme.PAGE)
    assert theme.to_rgb565_pair(palette.box) != theme.to_rgb565_pair(palette.bg)


def test_the_four_kinds_are_four_colors():
    assert len({theme.to_rgb565_pair(p.bg) for p in theme.TILES}) == 4


# -- primitives ----------------------------------------------------------------


def test_wrapping_by_characters_loses_nothing_before_the_ellipsis():
    f = draw.mono(20)
    lines = draw.wrap_chars("abc" * 40, f, 200, 9)
    assert "".join(lines) == "abc" * 40
    assert all(draw.text_width(line, f) <= 200 for line in lines)


def test_wrapping_by_characters_takes_a_space_near_the_end():
    f = draw.mono(20)
    room = int(f.getlength("x" * 20))
    assert draw.wrap_chars("aaaaaaaaaaaaaaa bbbbbbbbbb", f, room, 3)[0] == "a" * 15
    assert draw.wrap_chars("aa bbbbbbbbbbbbbbbbbbbbbbbbbbbb", f, room, 3)[0] != "aa"


def test_wrapping_by_characters_ends_with_an_ellipsis():
    f = draw.mono(20)
    assert draw.wrap_chars("z" * 500, f, 200, 2)[-1].endswith("…")
    assert draw.wrap_chars("", f, 200, 2) == []


def test_the_mono_face_is_fixed_width():
    f = draw.mono(20)
    assert f.getlength("i") == f.getlength("M")


def test_the_renderer_refuses_another_canvas():
    with pytest.raises(ValueError, match="1280x720"):
        tiles.TilesRenderer(1280, 720)
