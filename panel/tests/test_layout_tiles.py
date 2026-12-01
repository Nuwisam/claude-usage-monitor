"""Where the tiles go: sizes by number alone, order by opening, nothing off the glass."""
import pytest

from panel import layout_tiles as L, sessions as S, tiles
from tests import tile_scenes


# -- the rule of sizes ---------------------------------------------------------


@pytest.mark.parametrize("n,full", [(0, 0), (1, 1), (5, 5), (6, 6), (7, 5), (8, 4),
                                    (10, 2), (11, 1), (12, 0)])
def test_how_many_are_full(n, full):
    flags = L.slots(n)
    assert len(flags) == n and sum(flags) == full
    assert flags == sorted(flags, reverse=True), "the oldest tabs are the full ones"


@pytest.mark.parametrize("n", range(1, 13))
def test_twelve_slots_are_never_exceeded(n):
    assert sum(2 if f else 1 for f in L.slots(n)) <= L.SLOTS


@pytest.mark.parametrize("n", (13, 14, 40))
def test_beyond_twelve_there_are_eleven_and_a_count(n):
    assert L.slots(n) == [False] * 11


@pytest.mark.parametrize("n", range(1, 15))
def test_boxes_lie_on_the_glass_and_apart(n):
    boxes = [b for b, _ in L.boxes(n)]
    if n > 12:
        boxes.append(L.more_box())
    for x0, y0, x1, y1 in boxes:
        assert L.MARGIN <= x0 < x1 <= L.WIDTH - L.MARGIN
        assert L.MARGIN <= y0 < y1 <= L.HEIGHT - L.MARGIN
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert (a[2] + L.GAP <= b[0] or b[2] + L.GAP <= a[0]
                    or a[3] + L.GAP <= b[1] or b[3] + L.GAP <= a[1]), (a, b)


def test_the_board_fills_the_glass_exactly():
    xs = [b for b, _ in L.boxes(6)]
    assert xs[0][0] == L.MARGIN and xs[-1][2] == L.WIDTH - L.MARGIN
    assert L.boxes(12)[1][0][3] == L.HEIGHT - L.MARGIN
    assert (L.COL_W, L.ROW_H, L.FULL_H) == (307, 212, 434), "the mockup's numbers"


@pytest.mark.parametrize("n,widths", [(1, {1892}), (2, {941}), (3, {624}), (4, {465, 466}),
                                      (5, {370, 371}), (6, {307})])
def test_up_to_six_tabs_share_the_width_equally(n, widths):
    boxes = [b for b, _ in L.boxes(n)]
    assert {b[2] - b[0] for b in boxes} <= widths
    assert boxes[0][0] == L.MARGIN and boxes[-1][2] == L.WIDTH - L.MARGIN
    assert all(b[0] - a[2] == L.GAP for a, b in zip(boxes, boxes[1:]))


def test_tiles_run_down_the_columns():
    (a, _), (b, _), (c, _) = L.boxes(12)[:3]
    assert a[0] == b[0] and a[1] < b[1] and c[0] > a[0]


# -- what is hidden ------------------------------------------------------------


def tab(i, state, since=0.0):
    return S.Session(id="s%d" % i, state=state, since_ms=since, started_ms=float(i))


def ids(board):
    return {sid for sid, _ in tiles.hidden(board)}


def test_nothing_is_hidden_up_to_twelve():
    assert tiles.hidden([tab(i, S.IDLE) for i in range(12)]) == set()


def test_the_longest_idle_go_first():
    board = [tab(i, S.IDLE, since=100.0 - i) for i in range(13)]
    assert ids(board) == {"s12", "s11"}, "the two silent since the earliest"


def test_working_tabs_go_before_blocked_ones_youngest_first():
    board = [tab(i, S.PERMISSION) for i in range(5)]
    board += [tab(i, S.WORKING) for i in range(5, 13)]
    assert ids(board) == {"s12", "s11"}


def test_a_tab_that_waits_for_a_person_goes_last():
    board = [tab(0, S.QUESTION)] + [tab(i, S.IDLE) for i in range(1, 20)]
    assert "s0" not in ids(board)


def test_two_records_of_one_session_do_not_hide_each_other():
    board = [tab(i, S.IDLE, since=float(i)) for i in range(12)]
    board.append(S.Session(id="s0", state=S.IDLE, since_ms=500.0, pid=99))
    state = tiles.tiles_state(S.Snapshot(board, 0.0), tile_scenes.NOW_MS, 0.0)
    assert len(state.tiles) == 11 and state.more == "+2 idle"


def test_the_count_never_calls_a_waiting_tab_idle():
    now = tile_scenes.NOW_MS
    idle = S.Snapshot([tab(i, S.IDLE, now) for i in range(13)], 0.0)
    assert tiles.tiles_state(idle, now, 0.0).more == "+2 idle"
    mixed = S.Snapshot([tab(i, S.PERMISSION, now) for i in range(13)], 0.0)
    assert tiles.tiles_state(mixed, now, 0.0).more == "+2 more"


def test_the_visible_ones_keep_their_order():
    now = tile_scenes.NOW_MS
    snap = S.Snapshot([tab(i, S.IDLE if i % 2 else S.WORKING, now) for i in range(14)], 0.0)
    state = tiles.tiles_state(snap, now, 0.0)
    assert len(state.tiles) == 11
    gone = tiles.hidden(snap.sessions)
    want = [s.state for s in snap.sessions if (s.id, s.pid) not in gone]
    assert [t.state for t in state.tiles] == want


def test_a_state_never_changes_a_size():
    """The board moves when a tab opens or closes, and at no other time."""
    for n in range(1, 14):
        assert len(set(map(tuple, (L.slots(n), L.slots(n))))) == 1
    import inspect
    assert list(inspect.signature(L.slots).parameters) == ["n"]
