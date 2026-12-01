"""Geometry of the session tiles, 1920x462 — measured on mockup 7b, in glass pixels.

A module of its own and not another table in `layout.py`: the bands and the tiles share
no shape. Six columns of two slots (fewer tabs share the width equally, mockup 7d); a full tile takes both slots of a column, a half tile
one. Half-open boxes, like everywhere else here: x1 and y1 are EXCLUSIVE.

The smallest text is 20 px. At about 215 ppi that is 2.4 mm, the same rule the 1280x720
bands follow.
"""

WIDTH, HEIGHT = 1920, 462
MARGIN = 14
GAP = 10
COLUMNS = 6
ROWS = 2
SLOTS = COLUMNS * ROWS
COL_W = (WIDTH - 2 * MARGIN - (COLUMNS - 1) * GAP) // COLUMNS       # 307
ROW_H = (HEIGHT - 2 * MARGIN - (ROWS - 1) * GAP) // ROWS            # 212
FULL_H = HEIGHT - 2 * MARGIN                                        # 434

EDGE = 5                # the coloured strip along a tile's top
RADIUS = 8
PAD_X = 16
GLYPH_W = 24            # the state mark's column
GLYPH_GAP = 6
BOX_PAD_X = 10
BOX_PAD_Y = 6
BOX_RADIUS = 7
BOX_LINE = 26
ROW_LINE = 26           # one agent
ROW_MARK = 22           # the agent mark's column
ROW_TOOL_GAP = 10
HISTORY_GAP = 12        # between the three parts of an earlier call
HISTORY_TOOL = 10       # characters of a tool's name, at most, with something after it
CHIP_PAD = 8            # the mode, in the foot
CHIP_H = 26
CHIP_RADIUS = 6
CHIP_GAP = 10
CHIP_ICON = 14
MESSAGE_X = 40
MESSAGE_TOP = 120

F_SUB = 20
F_MONO = 20
F_ROW = 20
F_FOOT = 20
F_MORE = 34
F_CARD = 44
F_CARD_BODY = 26


class Full:
    """Sizes of a tile that takes a whole column."""
    PAD_TOP, PAD_BOTTOM, GAP = 14, 12, 10
    TITLE = 25
    TITLE_LINE = 29
    TITLE_LINES = 2
    SUB_GAP, SUB_LINE = 3, 24
    STATE = (24, 22, 20)        # one size down before anything is truncated
    STATE_LINE = 34
    GLYPH_R = 11
    BODY = 21
    BODY_LINE = 28
    BODY_LINES = {"permission": 1, "question": 4, "idle": 5, "compacted": 1}
    BOX_LINES = {"permission": 3, "working": 2}
    FOOT_LINE = 24
    FOOTER = True
    ROWS = True                 # agents as a list
    HISTORY = True              # earlier calls, where room is left


class Half:
    """Sizes of a tile that takes one slot."""
    # Tighter than the mockup's 11/10/7: that is what lets a command, a count of agents
    # and the foot stand under each other in 212 px.
    PAD_TOP, PAD_BOTTOM, GAP = 8, 8, 5
    TITLE = 23
    TITLE_LINE = 28
    TITLE_LINES = 1
    SUB_GAP, SUB_LINE = 1, 24
    STATE = (22, 20)
    STATE_LINE = 28
    GLYPH_R = 10
    BODY = 20
    BODY_LINE = 26
    BODY_LINES = {"question": 2, "idle": 2, "compacted": 1}
    BOX_LINES = {"permission": 1, "working": 1}
    FOOT_LINE = 24
    FOOTER = True
    ROWS = False               # agents as a count, unless nothing else needs the room
    HISTORY = False


def slot_box(slot, full):
    """The box of the tile that starts at `slot` (counted down the columns)."""
    col, row = slot // ROWS, slot % ROWS
    x0 = MARGIN + col * (COL_W + GAP)
    y0 = MARGIN + row * (ROW_H + GAP)
    return (x0, y0, x0 + COL_W, y0 + (FULL_H if full else ROW_H))


def slots(n):
    """Which of `n` tiles are full, in the order the tabs were opened.

    There are twelve slots and a full tile takes two. Up to six tabs, all are full; from
    there the 12 - n OLDEST stay full and the rest become halves. Deliberately not a
    question of state: the board moves when a tab is opened or closed and at no other
    time, so a tile is where the eye left it.

    Beyond twelve this answers for eleven halves; the twelfth slot is the tile that
    counts the rest (`tiles.hidden`).
    """
    if n > SLOTS:
        return [False] * (SLOTS - 1)
    if n <= COLUMNS:
        return [True] * n
    return [i < SLOTS - n for i in range(n)]


def boxes(n):
    """[(box, full)] for the visible tiles, in order.

    Up to six tabs share the whole width equally; a wider tile is the same tile with more
    air. From seven there are six columns and never narrower ones."""
    if 0 < n <= COLUMNS:
        # Every edge is rounded from the same ruler, so the remainder is spread and the
        # last tile ends exactly at the margin.
        step = (WIDTH - 2 * MARGIN + GAP) / n
        edge = [MARGIN + int(round(i * step)) for i in range(n + 1)]
        return [((edge[i], MARGIN, edge[i + 1] - GAP, MARGIN + FULL_H), True)
                for i in range(n)]
    out, slot = [], 0
    for full in slots(n):
        out.append((slot_box(slot, full), full))
        slot += 2 if full else 1
    return out


def more_box():
    """The twelfth slot, when it counts what did not fit."""
    return slot_box(SLOTS - 1, False)
