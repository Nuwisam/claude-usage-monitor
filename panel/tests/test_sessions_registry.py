"""Which records of the session registry are tabs, and what a half-written one means.

Records carry the shape of real ones with every value invented: ids, paths, names.
"""
import json
import os

import pytest

from panel import sessions as S, winlocal

NOW = 1_790_000_000_000.0
OUTDIR = os.path.join("C:" + os.sep, "app", "claude-usage-monitor")


def raw(**over):
    d = {"pid": 4242, "sessionId": "11111111-2222-3333-4444-555555555555",
         "cwd": os.path.join("C:" + os.sep, "work", "project"),
         "startedAt": NOW - 60000, "procStart": "134400000000000000",
         "version": "2.1.332", "kind": "interactive", "entrypoint": "claude-vscode",
         "name": "A tab", "nameSource": "auto", "status": "idle",
         "statusUpdatedAt": NOW - 5000, "updatedAt": NOW - 5000}
    d.update(over)
    return d


class Procs:
    available = True

    def __init__(self, alive=True, tab=True):
        self._alive, self._tab = alive, tab

    def refresh(self, wanted):
        pass

    def alive(self, pid, started):
        return self._alive

    def is_tab(self, pid, started):
        return self._tab


def is_tab(record, procs=None, min_age=3):
    return S.is_open_tab(S.Record(record), procs or Procs(), OUTDIR, NOW, min_age)


# -- the filter ----------------------------------------------------------------


def test_an_open_tab():
    assert is_tab(raw())


def test_a_terminal_session_is_not_a_tab():
    assert not is_tab(raw(entrypoint="cli"))


def test_a_dead_process_is_not_a_tab():
    """A record the harness left behind after a kill."""
    assert not is_tab(raw(), Procs(alive=False))


def test_a_child_of_another_session_is_not_a_tab():
    assert not is_tab(raw(), Procs(tab=False))


@pytest.mark.parametrize("cwd", [OUTDIR, OUTDIR.upper(), OUTDIR + os.sep,
                                 os.path.join(OUTDIR, "x", "..")])
def test_the_probes_own_measurement_is_not_a_tab(cwd):
    """It registers as interactive and claude-vscode about once a minute."""
    if os.name != "nt" and cwd == OUTDIR.upper():
        pytest.skip("case matters here")
    assert not is_tab(raw(cwd=cwd))


def test_a_record_younger_than_the_threshold_waits():
    assert not is_tab(raw(startedAt=NOW - 2999))
    assert is_tab(raw(startedAt=NOW - 3000))
    assert is_tab(raw(startedAt=NOW), min_age=0)


# -- reading the directory -----------------------------------------------------


def put(directory, name, text):
    (directory / name).write_text(text, encoding="utf-8")


def test_only_numbered_records_count(tmp_path):
    put(tmp_path, "4242.json", json.dumps(raw()))
    put(tmp_path, ".in_use", "{}")
    put(tmp_path, "4242.abc.key", "{}")
    put(tmp_path, "notes.json", json.dumps(raw(pid=1)))
    assert [r.pid for r in S.Registry(str(tmp_path)).read()] == [4242]


def test_an_unreadable_directory_is_unknown_and_not_empty(tmp_path):
    """Rule 4: "No open sessions" is a claim, and this is not a measurement of it."""
    assert S.Registry(str(tmp_path / "missing")).read() is None


def test_an_empty_directory_is_empty(tmp_path):
    assert S.Registry(str(tmp_path)).read() == []


def test_a_torn_record_keeps_its_last_good_value_for_a_while(tmp_path):
    now = [100.0]
    reg = S.Registry(str(tmp_path), monotonic=lambda: now[0])
    put(tmp_path, "4242.json", json.dumps(raw(status="busy")))
    assert reg.read()[0].status == "busy"
    put(tmp_path, "4242.json", '{"pid": 42')
    now[0] += 5
    assert reg.read()[0].status == "busy", "caught in the middle of a rewrite"
    now[0] += 6
    assert reg.read() == [], "but not for ever"


def test_a_torn_record_never_seen_before_waits_for_the_next_pass(tmp_path):
    reg = S.Registry(str(tmp_path))
    put(tmp_path, "4242.json", "")
    put(tmp_path, "4243.json", json.dumps(raw(pid=4243)))
    assert [r.pid for r in reg.read()] == [4243]


def test_a_removed_record_is_gone_at_once(tmp_path):
    reg = S.Registry(str(tmp_path))
    put(tmp_path, "4242.json", json.dumps(raw()))
    assert reg.read()
    os.remove(tmp_path / "4242.json")
    assert reg.read() == []


def test_missing_fields_are_unknown_and_not_an_error(tmp_path):
    """The shape is undocumented: what is not there is left out."""
    put(tmp_path, "4242.json", json.dumps(
        {"pid": 4242, "sessionId": "s", "startedAt": NOW}))
    rec, = S.Registry(str(tmp_path)).read()
    assert rec.name == "" and rec.status is None and rec.status_ms == NOW


# -- the process table ---------------------------------------------------------


class Table(winlocal.Processes):
    """The real walk over an invented desk: pid -> (parent, exe, created)."""

    def __init__(self, desk):
        super().__init__()
        self.desk = desk
        self.snapshots = 0

    def _snapshot(self):
        self.snapshots += 1
        return {p: (parent, exe) for p, (parent, exe, _) in self.desk.items()}

    def _times(self, pid):
        row = self.desk.get(pid)
        return (None, False) if row is None else (row[2], True)


TAB = {10: (5, "claude.exe", 300), 5: (4, "Code.exe", 200), 4: (1, "Code.exe", 100)}


def test_a_child_of_the_editor_is_a_tab():
    assert Table(TAB).is_tab(10, "300")


def test_a_child_of_a_claude_process_is_not():
    desk = dict(TAB)
    desk.update({30: (20, "claude.exe", 500), 20: (10, "python.exe", 400)})
    assert not Table(desk).is_tab(30, "500")


def test_an_orphan_is_not():
    """The usual case of a headless child: the hook that started it has ended."""
    assert not Table({30: (20, "claude.exe", 500)}).is_tab(30, "500")


def test_a_parent_younger_than_its_child_is_a_recycled_number():
    desk = {30: (5, "claude.exe", 500), 5: (1, "Code.exe", 900)}
    assert not Table(desk).is_tab(30, "500")


def test_an_unanswered_question_is_asked_again():
    table = Table({})
    assert table.is_tab(10, "300") is None
    table.desk = dict(TAB)
    table.refresh([(10, "300")])
    assert table.is_tab(10, "300")


def test_a_cycle_ends():
    assert not Table({1: (2, "a.exe", 5), 2: (1, "b.exe", 5)}).is_tab(1, "5")


def test_the_walk_is_remembered_per_process_and_not_per_number():
    table = Table(dict(TAB))
    assert table.is_tab(10, "300")
    table.refresh([(10, "300")])
    assert table.is_tab(10, "300") and table.snapshots == 1
    table.refresh([(10, "999")])
    table.desk = {10: (99, "claude.exe", 999)}
    assert not table.is_tab(10, "999"), "the number came back as somebody else"


def test_alive_compares_the_creation_time():
    table = Table(TAB)
    assert table.alive(10, "300") and table.alive(10, 300)
    assert not table.alive(10, "301")
    assert not table.alive(11, "300")


def test_a_process_that_would_not_answer_is_unknown_only_where_it_could_be_the_tab():
    desk = dict(TAB)
    desk[50] = (4, "svchost.exe", 600)
    table = Table(desk)
    table._times = lambda pid: (None, None)
    assert table.alive(10, "300") is None
    assert table.alive(50, "600") is False and table.alive(11, "300") is False
    table.desk = {}
    table.refresh([])
    assert table.alive(50, "600") is None, "and no table to tell it from"


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_the_real_table_knows_this_process():
    procs = winlocal.Processes()
    created, running = procs._times(os.getpid())
    assert running and procs.alive(os.getpid(), str(created))
    assert not procs.alive(os.getpid(), str(created + 1))
    assert os.getpid() in procs._snapshot()


# -- files somebody else is writing --------------------------------------------


@pytest.mark.skipif(os.name != "nt", reason="sharing modes are a Windows thing")
@pytest.mark.parametrize("act", [
    os.remove, lambda p: os.rename(p, p + ".away"),
    lambda p: open(p, "w").close()])
def test_a_file_being_read_can_still_be_removed_renamed_and_written(tmp_path, act):
    """The first two are what CPython's own open() refuses, and why open_shared exists.
    Replacing OVER a file being read is refused all the same — measured, and the reason
    nothing that did not change is opened."""
    path = str(tmp_path / "x.json")
    put(tmp_path, "x.json", "one")
    with winlocal.open_shared(path):
        act(path)


def test_a_record_that_did_not_change_is_not_opened(tmp_path, monkeypatch):
    reg = S.Registry(str(tmp_path))
    put(tmp_path, "4242.json", json.dumps(raw()))
    assert reg.read()
    monkeypatch.setattr(S, "read_shared", lambda *a: (_ for _ in ()).throw(AssertionError))
    assert [r.pid for r in reg.read()] == [4242]


def test_a_record_that_changed_is_read_again(tmp_path):
    reg = S.Registry(str(tmp_path))
    put(tmp_path, "4242.json", json.dumps(raw(status="idle")))
    reg.read()
    put(tmp_path, "4242.json", json.dumps(raw(status="waiting")))
    assert reg.read()[0].status == "waiting"


def test_a_missing_file_is_an_ordinary_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        winlocal.read_shared(str(tmp_path / "nothing"))


def test_reading_from_an_offset(tmp_path):
    put(tmp_path, "x", "0123456789")
    assert winlocal.read_shared(str(tmp_path / "x"), 3, 4) == b"3456"
