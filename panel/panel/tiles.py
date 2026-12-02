"""Session tiles: one per open Claude Code tab, drawn from a `sessions.Snapshot`.

The same split as the bands: `tiles_state` decides what the glass says and knows nothing
of pixels, `TilesRenderer` draws it and decides nothing. The frame it returns is the
ordinary `render.Frame`, so packing, rotation and "nothing changed, nothing sent" are the
ones every other screen uses.

Words on the glass are English and live in this file, in the two tables below.
"""
import re

from . import draw, fmt, layout_tiles as L, sessions as S, theme
from .config import EFFORTS
from .render import Frame

LABELS = {
    S.PERMISSION: "Asks permission",
    S.QUESTION: "Question",
    S.PLAN: "Plan to approve",
    S.AGENTS: "Waiting for agents",
    S.WAITING: "Waiting…",
    S.IDLE: "Your turn",
    S.COMPACTING: "Compacting…",
    S.COMPACTED: "Compacted",
    S.UNKNOWN: "",
}
ANSWER_HINT = "Answer in VS Code."

# A busy session: a call is open, or the model itself is at work. What the call is stands
# in the box.
THINKING = "Thinking…"
WORKING = "Working…"
#: What these two states say when only the registry's status is known.
REGISTRY_ONLY = {S.WORKING: "Busy…", S.PERMISSION: "Waiting for you"}
#: A tile's own state, never a session's: a person is waited for, nobody knows with what.
ASKS = "asks"
#: The glyph of the states whose glyph is a letter.
MARKS = {S.QUESTION: "?", ASKS: "!"}

# The permission modes, as short as a foot needs them. An unknown one is shown as written.
MODES = {"default": "ask", "acceptEdits": "edits", "bypassPermissions": "bypass",
         "dontAsk": "don't ask"}
MODE_MAX = 10
#: For a foot too narrow for the whole word. `Opus · medium · 917k` beside `auto` fits a
#: 307 px tile to the pixel; a longer model does not.
SHORT_EFFORT = {"medium": "med"}
EARLIER = "Earlier"
#: The `sessions.model_warn` entry for a mode with none of its own, and for no mode known.
ANY_MODE = "*"

NO_DATA =["no local data", "the open sessions cannot be read"]
STALE = ["no local data", "the session reader stopped answering"]
BROKEN = ["no local data", "the session tiles could not be drawn - see panel.log"]
EMPTY = ["No open sessions", "open a Claude Code tab in VS Code"]

#: A snapshot older than this says nothing about now any more.
STALE_SEC = 10.0

_PALETTES = {S.PERMISSION: theme.TILE_PERMISSION, S.QUESTION: theme.TILE_ASKING,
             S.PLAN: theme.TILE_ASKING, ASKS: theme.TILE_ASKING, S.WORKING: theme.TILE_WORKING,
             S.AGENTS: theme.TILE_WORKING, S.WAITING: theme.TILE_WORKING,
             S.COMPACTING: theme.TILE_WORKING, S.IDLE: theme.TILE_IDLE,
             S.COMPACTED: theme.TILE_IDLE, S.UNKNOWN: theme.TILE_IDLE}


def verb(tool):
    return WORKING if tool else THINKING


def tool_label(name):
    """`mcp__server__do_thing` -> `do_thing`. The rest are short enough to stand."""
    return name.rsplit("__", 1)[-1] if name and name.startswith("mcp__") else (name or "")


def clean(text):
    """Text as the faces on the glass can draw it: no control characters, nothing from
    the planes Segoe UI has no glyphs in (an emoji comes out as a box), one line."""
    if not text:
        return ""
    return " ".join("".join(c for c in " ".join(text.split())
                            if c == " " or (c.isprintable() and ord(c) < 0x10000
                                            and not 0xFE00 <= ord(c) <= 0xFE0F)).split())


_LINK = re.compile(r"!?\[([^\]]*)\]\([^)\s]*\)?")
_MARKS = re.compile(r"\*\*|`+|(?:^|(?<=\s))#{1,6}\s")


def plain(text):
    """A message without the markup nobody renders here: a link is its words, and the
    marks around code, emphasis and headings go. For prose only — in a command a
    backtick is part of the command."""
    return clean(_MARKS.sub("", _LINK.sub(r"\1", text or "")))


# --- what the glass says -------------------------------------------------------------

class Tile:
    """One tile's words."""

    __slots__ = ("state", "title", "sub", "label", "clock", "box_tool", "box_text", "body",
                 "agents", "commands", "model", "context", "full", "mode", "history",
                 "effort", "warn")

    def __init__(self, state, title="", sub="", label="", clock="", box_tool="",
                 box_text="", body="", agents=(), commands=(), model="", context="",
                 full=False, mode="", history=(), effort="", warn=False):
        self.state = state
        self.title = title
        self.sub = sub
        self.label = label
        self.clock = clock
        self.box_tool = box_tool
        self.box_text = box_text
        self.body = body
        self.agents = tuple(agents)         # (description, current tool or "")
        self.commands = tuple(commands)     # (description, how long); never beside agents
        self.model = model
        self.context = context
        self.full = full                    # the context is past the owner's threshold
        self.mode = mode
        self.effort = effort
        self.warn = warn                    # the model or the effort is one a rule names
        self.history = tuple(history)       # (hh:mm, tool, detail), the newest last


class TilesState:
    """A board. `message` stands instead of it; `more` is the label of the last slot."""

    __slots__ = ("tiles", "more", "message", "phase", "lit")

    def __init__(self, tiles=(), more=None, message=None, phase=0, lit=True):
        self.tiles = tuple(tiles)
        self.more = more
        self.message = message
        self.phase = phase                  # the spinner's step
        self.lit = lit                      # the bright half of the permission blink


def label_of(s):
    if s.registry_only and s.state in REGISTRY_ONLY:
        return REGISTRY_ONLY[s.state]
    return verb(s.tool) if s.state == S.WORKING else LABELS[s.state]


def warned(s, rules):
    """Whether the model or the effort of a session is one its mode's rule warns about.

    `rules` is `sessions.model_warn` as validation leaves it. The rule is the mode's own
    entry when there is one, even an empty one, else the `*` entry: the mode is often not
    known at all, through the whole first turn after a plan approved in a session that
    started in plan mode, and that is the turn the warning is for.

    An effort the list does not know is above every threshold: nothing shows that it is
    within the rule, and a warning that stays dark is the worse mistake.
    """
    if not rules:
        return False
    rule = rules[s.mode] if s.mode in rules else rules.get(ANY_MODE)
    if not rule:
        return False
    if s.model and s.model.lower() in rule["models"]:
        return True
    above = rule.get("effort_above")
    if above is None or not s.effort:
        return False
    return s.effort not in EFFORTS or EFFORTS.index(s.effort) > EFFORTS.index(above)


def tile_of(s, now_ms, seconds=True, context_warn=0, model_warn=None):
    """A session -> its tile. What is not known is left out, never drawn as a zero."""
    sub = " · ".join(p for p in (clean(s.project), clean(s.branch)) if p)
    state = ASKS if s.registry_only and s.state == S.PERMISSION else s.state
    t = Tile(state, title=clean(s.title) or clean(s.project), sub=sub,
             label=label_of(s),
             clock=(fmt.idle(s.since_ms, now_ms) if s.state in S.RESTING
                    else fmt.running(s.since_ms, now_ms, seconds)),
             model=s.model or "", context=fmt.tokens(s.context),
             full=bool(context_warn) and s.context is not None
             and s.context > context_warn,
             mode=MODES.get(s.mode, clean(s.mode)[:MODE_MAX]),
             effort=clean(s.effort)[:MODE_MAX],
             # The mode as Claude Code writes it, not the word on the chip.
             warn=warned(s, model_warn))
    if s.state not in (S.COMPACTING, S.COMPACTED):
        t.history = tuple((fmt.hm_ms(at), clean(tool_label(tool)), clean(detail))
                          for at, tool, detail in s.history)
    if s.state in (S.PERMISSION, S.WORKING, S.WAITING) and s.tool:
        t.box_tool = clean(tool_label(s.tool))
        t.box_text = clean(s.detail)
    if state == S.PERMISSION:
        t.body = ANSWER_HINT
    elif s.state == S.QUESTION:
        t.body = plain(s.question)
    elif s.state == S.IDLE:
        text = plain(s.text)
        t.body = "“%s”" % text if text else ""
    elif s.state == S.COMPACTED and s.compacted:
        # One number alone would not say which of the two it is.
        before, after = s.compacted
        if before is not None and after is not None:
            t.body = "%s → %s tokens" % (fmt.tokens(before), fmt.tokens(after))
    if s.state in (S.WORKING, S.AGENTS, S.WAITING):
        t.agents = tuple((clean(a.description), clean(tool_label(a.tool)))
                         for a in s.agents)
    if s.state not in S.BLOCKED and not t.agents:
        # In minutes, whatever `seconds` says: a dev server left running overnight must
        # not cost a frame a second.
        t.commands = tuple((clean(c.description),
                            fmt.running(c.started_ms, now_ms, seconds=False))
                           for c in s.commands)
    return t


def hidden(sessions):
    """Which sessions do not fit, when there are more than twelve.

    Finished ones first, the longest silent ahead; then working ones, the youngest ahead;
    a session that waits for a person last of all — it is the one thing on this glass
    that calls for getting up.
    """
    over = len(sessions) - (L.SLOTS - 1)
    if len(sessions) <= L.SLOTS:
        return set()
    def rank(s):
        if s.state in S.RESTING:
            return (0, s.since_ms if s.since_ms is not None else 0.0)
        return (2 if s.state in S.BLOCKED else 1, -s.started_ms)
    return {(s.id, s.pid) for s in sorted(sessions, key=rank)[:over]}


def tiles_state(snapshot, now_ms, mono, seconds=True, context_warn=0, model_warn=None):
    """A snapshot -> a board. None means "keep the glass as it is": there has been no
    snapshot yet and whatever is on it is better than a guess."""
    if snapshot is None:
        return None
    if mono - snapshot.at > STALE_SEC:
        return TilesState(message=STALE)
    if snapshot.sessions is None:
        return TilesState(message=NO_DATA)
    if not snapshot.sessions:
        return TilesState(message=EMPTY)
    gone = hidden(snapshot.sessions)
    shown = [s for s in snapshot.sessions if (s.id, s.pid) not in gone]
    more = None
    if gone:
        idle = all(s.state in S.RESTING for s in snapshot.sessions
                   if (s.id, s.pid) in gone)
        more = "+%d %s" % (len(gone), "idle" if idle else "more")
    # Both phases come from the clock, not from a frame counter: a lost tick would make a
    # counter drift away from the time (the same reason as the alert card's blink).
    return TilesState([tile_of(s, now_ms, seconds, context_warn, model_warn) for s in shown],
                      more=more, phase=int(mono) if seconds else 2, lit=int(mono) % 2 == 0)


# --- drawing -------------------------------------------------------------------------

class TilesRenderer:
    def __init__(self, width=L.WIDTH, height=L.HEIGHT):
        if (width, height) != (L.WIDTH, L.HEIGHT):
            # The same refusal as `render.layout_for`: positions measured for one canvas
            # draw a stranded picture on any other.
            raise ValueError("no tile layout for a %dx%d canvas; this build draws %dx%d"
                             % (width, height, L.WIDTH, L.HEIGHT))

    def frame(self, state):
        if state.message:
            return self.card(state.message)
        img, d = draw.new_canvas((L.WIDTH, L.HEIGHT), theme.PAGE)
        n = len(state.tiles) if state.more is None else L.SLOTS + 1
        for (box, full), tile in zip(L.boxes(n), state.tiles):
            self._tile(d, box, L.Full if full else L.Half, tile, state)
        if state.more is not None:
            self._more(d, L.more_box(), state.more)
        return Frame(img)

    def card(self, lines):
        """A full-screen message: a supervisor's card, a configuration error, STOPPED."""
        lines = lines if isinstance(lines, (list, tuple)) else [lines]
        img, d = draw.new_canvas((L.WIDTH, L.HEIGHT), theme.PAGE)
        room = L.WIDTH - 2 * L.MESSAGE_X
        f_title, f_body = draw.font(L.F_CARD), draw.font(L.F_CARD_BODY)
        y = L.MESSAGE_TOP
        d.text((L.MESSAGE_X, y), draw.ellipsize(str(lines[0]), f_title, room),
               font=f_title, fill=theme.PAGE_TEXT)
        y += L.F_CARD + 28
        for line in lines[1:]:
            # A configuration error is a sentence or three, and it is the whole point.
            for part in draw.wrap_lines(str(line), f_body, room, 3):
                if y > L.HEIGHT - L.MARGIN - L.F_CARD_BODY:
                    return Frame(img)
                d.text((L.MESSAGE_X, y), part, font=f_body, fill=theme.PAGE_TEXT_60)
                y += L.F_CARD_BODY + 12
        return Frame(img)

    # -- parts -------------------------------------------------------------

    def _more(self, d, box, label):
        x0, y0, x1, y1 = box
        draw.rounded(d, box, L.RADIUS, fill=theme.TILE_IDLE.bg)
        f = draw.font(L.F_MORE)
        d.text(((x0 + x1) // 2, (y0 + y1) // 2), label, font=f,
               fill=theme.TILE_IDLE.title, anchor="mm")

    def _tile(self, d, box, M, t, state):
        x0, y0, x1, y1 = box
        p = _PALETTES[t.state]
        draw.rounded(d, box, L.RADIUS, fill=p.edge)
        draw.rounded(d, (x0, y0 + L.EDGE, x1, y1), L.RADIUS, fill=p.bg)
        # The strip is straight where it meets the tile, rounded only along the top.
        draw.fill_rect(d, (x0, y0 + L.EDGE, x1, y0 + L.EDGE + L.RADIUS), p.bg)

        left, right = x0 + L.PAD_X, x1 - L.PAD_X
        room = right - left
        y = y0 + L.EDGE + M.PAD_TOP

        f = draw.font(M.TITLE)
        self._line(d, left, y, M.TITLE_LINE, draw.ellipsize(t.title, f, room), f, p.title)
        y += M.TITLE_LINE + M.SUB_GAP
        f = draw.font(L.F_SUB)
        self._line(d, left, y, M.SUB_LINE, draw.ellipsize(t.sub, f, room), f, p.sub)
        y += M.SUB_LINE + M.GAP

        self._state_row(d, (left, y, right), M, t, p, state)
        y += M.STATE_LINE + M.GAP

        # Everything below shares what is left above the footer.
        bottom = y1 - M.PAD_BOTTOM
        if M.FOOTER:
            self._foot(d, (left, bottom - M.FOOT_LINE, right), M, t, p)
            bottom -= M.FOOT_LINE + M.GAP

        if t.box_tool:
            y = self._box(d, (left, y, right, bottom), M, t, p)
        history = t.history if M.HISTORY else ()
        if t.body and not (history and t.state == S.PERMISSION):
            # Whatever runs in the background keeps at least its first row.
            keep = M.GAP + L.ROW_LINE if t.commands else 0
            y = self._body(d, (left, y, right, bottom - keep), M, t, p)
        if t.agents or t.commands:
            y = self._rows(d, (left, y, right, bottom), M, t, p)
        if history:
            self._history(d, (left, y, right, bottom), t, p)

    @staticmethod
    def _line(d, x, top, line, text, f, fill):
        draw.text(d, (x, draw.baseline_for_top(f, top, line)), text, f, fill, anchor="ls")

    def _state_row(self, d, at, M, t, p, state):
        left, top, right = at
        mid = top + M.STATE_LINE // 2
        centre = (left + M.GLYPH_R, mid)
        if t.state == S.PERMISSION:
            draw.triangle(d, centre, M.GLYPH_R, p.glyph if state.lit else p.glyph_dim)
        elif t.state == S.PLAN:
            draw.steps(d, centre, M.GLYPH_R, p.glyph)
        elif t.state in MARKS:
            f, mark = draw.font(M.STATE[0] + 4), MARKS[t.state]
            d.text((centre[0], draw.baseline_for_centre(f, mark, mid)), mark, font=f,
                   fill=p.glyph, anchor="ms")
        elif t.state in S.RESTING:
            draw.dot(d, centre, M.GLYPH_R // 2, p.glyph)
        elif t.state != S.UNKNOWN:          # nothing is known, so no glyph either
            draw.spinner(d, centre, M.GLYPH_R, p.glyph, state.phase)

        f = draw.font(M.STATE[0])
        base = draw.baseline_for_top(f, top, M.STATE_LINE)
        draw.text(d, (right, base), t.clock, f, p.clock, anchor="rs")
        x = left + L.GLYPH_W + L.GLYPH_GAP
        room = right - x - (draw.text_width(t.clock, f) + 10 if t.clock else 0)
        f = draw.fitting_font(t.label, M.STATE, room)
        draw.text(d, (x, base), draw.ellipsize(t.label, f, room), f, p.state, anchor="ls")

    def _foot(self, d, at, M, t, p):
        """The mode on the left; on the right the model, the effort and the tokens, with
        dots between. Short of room it is the model that gives way.

        The model and the effort are one string in one color, the accent when a rule warns
        about them; the dot before the tokens is part of it. The tokens have their own."""
        left, top, right = at
        f = draw.font(L.F_FOOT)
        base = draw.baseline_for_top(f, top, M.FOOT_LINE)
        x = right
        if t.context:
            draw.text(d, (x, base), t.context, f, theme.ACCENT if t.full else p.foot,
                      anchor="rs")
            x -= draw.text_width(t.context, f)
        chip = 0
        if t.mode:
            icon = L.CHIP_ICON + 6 if t.mode in draw.MODE_ICONS else 0
            chip = 2 * L.CHIP_PAD + icon + draw.text_width(t.mode, f)
            # Everything in it is centered on the small letters, which is where the eye puts
            # the middle of a lower-case word; the line's own middle is lower or higher
            # with the face.
            # (Their last row of pixels is the one ABOVE the baseline.)
            x_top, x_bottom = f.getbbox("x", anchor="ls")[1::2]
            edge = base + (x_top + x_bottom - 1) // 2
            draw.rounded(d, (left, edge - L.CHIP_H // 2, left + chip, edge + L.CHIP_H // 2 + 1),
                         L.CHIP_RADIUS, fill=p.chip)
            if icon:
                draw.MODE_ICONS[t.mode](d, (left + L.CHIP_PAD, edge), L.CHIP_ICON,
                                        p.chip_text)
            draw.text(d, (left + L.CHIP_PAD + icon, base), t.mode, f, p.chip_text,
                      anchor="ls")
            chip += L.CHIP_GAP
        if t.model:
            for effort in (t.effort, SHORT_EFFORT.get(t.effort, t.effort)):
                tail = (" · " + effort if effort else "") + (" · " if t.context else "")
                room = x - left - chip - draw.text_width(tail, f)
                if draw.text_width(t.model, f) <= room:
                    break
            if room > 0:
                draw.text(d, (x, base), draw.ellipsize(t.model, f, room) + tail, f,
                          theme.ACCENT if t.warn else p.foot, anchor="rs")

    def _box(self, d, at, M, t, p):
        """The command: the tool's name, then what it was asked, in a fixed-width face."""
        left, top, right, bottom = at
        f = draw.mono(L.F_MONO)
        room = right - left - 2 * L.BOX_PAD_X
        limit = M.BOX_LINES[S.PERMISSION if t.state == S.PERMISSION else S.WORKING]
        whole = (t.box_tool + " " + t.box_text).strip()
        lines = draw.wrap_chars(whole, f, room, limit)
        height = 2 * L.BOX_PAD_Y + len(lines) * L.BOX_LINE
        if top + height > bottom:
            return top
        box = (left, top, right, top + height)
        draw.rounded(d, box, L.BOX_RADIUS, fill=p.box, outline=p.box_edge)
        x, y = left + L.BOX_PAD_X, top + L.BOX_PAD_Y
        for i, line in enumerate(lines):
            base = draw.baseline_for_top(f, y, L.BOX_LINE)
            # The name is drawn apart, in its own color: two strings, so the second one
            # starts where the first one's ADVANCE ends and not where its ink does.
            name = line[:len(t.box_tool)] if i == 0 and line.startswith(t.box_tool) else ""
            draw.text(d, (x, base), name, f, p.box_tool, anchor="ls")
            draw.text(d, (x + f.getlength(name), base), line[len(name):], f, p.box_text,
                      anchor="ls")
            y += L.BOX_LINE
        return top + height + M.GAP

    def _body(self, d, at, M, t, p):
        left, top, right, bottom = at
        f = draw.font(M.BODY)
        limit = M.BODY_LINES.get(t.state, 0)
        limit = min(limit, max(0, (bottom - top) // M.BODY_LINE))
        if not limit:
            return top
        y = top
        for line in draw.wrap_lines(t.body, f, right - left, limit):
            self._line(d, left, y, M.BODY_LINE, line, f, p.body)
            y += M.BODY_LINE
        return y + M.GAP

    def _rows(self, d, at, M, t, p):
        """The agents, as in the CLI's own list: a mark, what it was sent to do, and on
        the right what it is doing. As many as fit, the rest as a count. With no agents,
        the same list of what runs in the background, and for how long."""
        left, top, right, bottom = at
        fit = max(0, (bottom - top) // L.ROW_LINE)
        if not fit:
            return top
        f = draw.font(L.F_ROW)
        rows = t.agents or t.commands
        mark = draw.dotted_ring if t.agents else draw.chevron
        if (t.agents and not M.ROWS and t.box_tool) or (fit == 1 and len(rows) > 1):
            count = ("%d agent%s" % (len(rows), "" if len(rows) == 1 else "s")
                     if t.agents else "%d in background" % len(rows))
            mark(d, (left + 8, top + L.ROW_LINE // 2), 7, p.glyph)
            self._line(d, left + L.ROW_MARK, top, L.ROW_LINE, count, f, p.row_tool)
            return top + L.ROW_LINE + M.GAP
        shown = rows if len(rows) <= fit else rows[:fit - 1]
        y = top
        for description, tool in shown:
            mark(d, (left + 8, y + L.ROW_LINE // 2), 7, p.glyph)
            base = draw.baseline_for_top(f, y, L.ROW_LINE)
            room = right - left - L.ROW_MARK
            if tool:
                # Half of the row at most: the description is what tells two agents apart.
                tool = draw.ellipsize(tool, f, room // 2)
                draw.text(d, (right, base), tool, f, p.row_tool, anchor="rs")
                room -= draw.text_width(tool, f) + L.ROW_TOOL_GAP
            draw.text(d, (left + L.ROW_MARK, base), draw.ellipsize(description, f, room),
                      f, p.row, anchor="ls")
            y += L.ROW_LINE
        if len(shown) < len(rows):
            self._line(d, left + L.ROW_MARK, y, L.ROW_LINE,
                       "+ %d more" % (len(rows) - len(shown)), f, p.row_tool)
            y += L.ROW_LINE
        return y + M.GAP

    def _history(self, d, at, t, p):
        """The calls before this one, the newest last, under a heading. Only in room that
        nothing else wanted."""
        left, top, right, bottom = at
        fit = (bottom - top) // L.ROW_LINE - 1
        if fit < 1:
            return
        f, mono = draw.font(L.F_ROW), draw.mono(L.F_MONO)
        self._line(d, left, top, L.ROW_LINE, EARLIER, f, p.row_tool)
        rows = t.history[-fit:]
        em = mono.getlength("0")
        x_tool = left + max(draw.text_width(at_, f) for at_, _, _ in rows) + L.HISTORY_GAP
        y = top + L.ROW_LINE
        for at_, name, detail in rows:
            base = draw.baseline_for_top(f, y, L.ROW_LINE)
            draw.text(d, (left, base), at_, f, p.row_tool, anchor="ls")
            name = draw.ellipsize(name, mono, em * L.HISTORY_TOOL + 1 if detail
                                  else right - x_tool)
            draw.text(d, (x_tool, base), name, mono, p.row, anchor="ls")
            x_text = int(x_tool + mono.getlength(name)) + L.HISTORY_GAP
            draw.text(d, (x_text, base), draw.ellipsize(detail, mono, right - x_text), mono,
                      p.row_tool, anchor="ls")
            y += L.ROW_LINE
