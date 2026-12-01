"""Which agents of a session are unfinished, one rule at a time.

Every way an agent can be over has a test, because the cost of missing one is a tile that
waits for nobody, for ever — a false state its owner acts on.
"""
import json
import os

import pytest

from panel import sessions as S

NOW = 1_790_000_000.0                       # seconds
STALE_MS = 30 * 60000.0
STARTED = (NOW - 3600) * 1000.0             # the tab's process, an hour ago


class Desk:
    def __init__(self, tmp_path):
        self.dir = tmp_path / "subagents"
        self.dir.mkdir()
        self.mono = 0.0
        self.reader = S.AgentReader(str(self.dir), monotonic=lambda: self.mono)

    def agent(self, aid, age=5, meta_age=None, transcript=True, where=None, calls=(),
              **meta):
        d = self.dir if where is None else self.dir.joinpath(*where)
        d.mkdir(parents=True, exist_ok=True)
        body = {"agentType": "Explore", "description": "Look around", "spawnDepth": 1,
                "toolUseId": "toolu_x", "requestShape": "background"}
        body.update(meta)
        body = {k: v for k, v in body.items() if v is not None}
        mp, tp = d / ("agent-%s.meta.json" % aid), d / ("agent-%s.jsonl" % aid)
        if transcript:
            tp.write_text("".join(json.dumps(
                {"type": "assistant", "message": {"model": "m", "content": [
                    {"type": "tool_use", "id": str(i), "name": name, "input": {}}]}}) + "\n"
                for i, name in enumerate(calls)), encoding="utf-8")
            os.utime(tp, (NOW - age, NOW - age))
        mp.write_text(json.dumps(body), encoding="utf-8")
        stamp = NOW - (age if meta_age is None else meta_age)
        os.utime(mp, (stamp, stamp))
        return tp

    def poll(self, ended=None, started=STARTED, now=NOW, answered=None):
        # Past the re-check pause of cheap verdicts, so each poll answers for itself.
        self.mono += S.QUIET_RECHECK_SEC + 1
        return self.reader.poll(started, ended or {}, now * 1000.0, STALE_MS, answered)

    def ids(self, **kw):
        return [a.id for a in self.poll(**kw)]


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


def test_a_running_agent_with_its_tool(desk):
    desk.agent("a1", calls=["Read", "Grep"])
    a, = desk.poll()
    assert (a.description, a.kind, a.tool, a.depth) == ("Look around", "Explore", "Grep", 1)


def test_an_agent_that_thinks_has_no_tool(desk):
    desk.agent("a1")
    assert desk.poll()[0].tool is None


def test_no_directory_means_no_agents(tmp_path):
    reader = S.AgentReader(str(tmp_path / "nothing"))
    assert reader.poll(STARTED, {}, NOW * 1000, STALE_MS) == []


# -- the ways it can be over ---------------------------------------------------


def test_finished_in_its_meta(desk):
    desk.agent("a1", finished=True)
    assert desk.ids() == []


def test_stopped_by_the_user(desk):
    """Measured: such a meta never gets `finished`."""
    desk.agent("a1", stoppedByUser=True)
    assert desk.ids() == []


def test_the_parent_heard_its_end(desk):
    desk.agent("a1", age=5)
    assert desk.ids(ended={"a1": (NOW - 4) * 1000.0}) == []


def test_silent_since_before_the_tab_started(desk):
    """An earlier life of the session: the tab was reopened, its agents were not."""
    desk.agent("a1", age=7200)
    assert desk.ids() == []


def test_silent_for_too_long(desk):
    desk.agent("a1", age=31 * 60)
    assert desk.ids() == []


def test_a_foreground_call_that_got_its_answer_is_over(desk):
    """Esc: a result in the caller's transcript, and nothing in the meta, ever."""
    desk.agent("a1", requestShape="foreground")
    assert desk.ids() == ["a1"]
    assert desk.ids(answered={"toolu_x": (NOW - 5) * 1000.0}) == []


def test_a_background_call_is_answered_with_a_receipt(desk):
    desk.agent("a1")
    assert desk.ids(answered={"toolu_x": NOW * 1000.0}) == ["a1"]


def test_an_answered_agent_that_was_resumed_is_back(desk):
    desk.agent("a1", requestShape="foreground", age=2)
    assert desk.ids(answered={"toolu_x": (NOW - 60) * 1000.0}) == ["a1"]


def test_a_nested_foreground_agent_goes_with_its_caller(desk):
    desk.agent("a1", requestShape="foreground")
    desk.agent("b1", requestShape="foreground", spawnDepth=2, parentAgentId="a1",
               toolUseId="toolu_b")
    assert desk.ids() == ["a1", "b1"]
    assert desk.ids(answered={"toolu_x": NOW * 1000.0}) == []


def test_a_nested_agent_is_over_when_its_caller_has_the_result(desk):
    tp = desk.agent("a1")
    with open(tp, "a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "user", "timestamp": "2099-01-01T00:00:00Z", "message": {
            "content": [{"type": "tool_result", "tool_use_id": "toolu_b"}]}}) + "\n")
    os.utime(tp, (NOW - 1, NOW - 1))
    desk.agent("b1", requestShape="foreground", spawnDepth=2, parentAgentId="a1",
               toolUseId="toolu_b")
    assert desk.ids() == ["a1"]


def test_its_transcript_went_away(desk):
    tp = desk.agent("a1")
    assert desk.ids() == ["a1"]
    os.remove(tp)
    assert desk.ids() == []


def test_everything_went_away(desk):
    desk.agent("a1")
    assert desk.ids() == ["a1"]
    for f in desk.dir.iterdir():
        os.remove(f)
    assert desk.ids() == []


# -- the ways it only looks over -----------------------------------------------


def test_a_meta_without_a_transcript_is_a_start_and_not_an_end(desk):
    """The meta comes first, by up to half a second."""
    desk.agent("a1", transcript=False)
    assert desk.ids() == ["a1"]


def test_a_start_that_never_happened_goes_stale(desk):
    desk.agent("a1", transcript=False, age=31 * 60)
    assert desk.ids() == []


def test_a_finished_agent_that_was_resumed_is_back(desk):
    desk.agent("a1", finished=True, meta_age=60, age=2)
    assert desk.ids() == ["a1"]


def test_an_old_end_signal_is_about_an_earlier_life(desk):
    desk.agent("a1", age=2)
    assert desk.ids(ended={"a1": (NOW - 60) * 1000.0}) == ["a1"]


@pytest.mark.parametrize("text", ['{"descr', "[" * 100000], ids=["torn", "deep"])
def test_a_meta_caught_mid_rewrite_keeps_its_last_good_copy(desk, text):
    desk.agent("a1")
    assert desk.ids() == ["a1"]
    meta = desk.dir / "agent-a1.meta.json"
    meta.write_text(text, encoding="utf-8")
    os.utime(meta, (NOW - 1, NOW - 1))
    assert desk.ids() == ["a1"]


def test_a_quiet_agent_that_speaks_again_is_back(desk):
    """A cheap verdict is only good for a while: it is asked again."""
    tp = desk.agent("a1", age=31 * 60)
    assert desk.ids() == []
    os.utime(tp, (NOW - 1, NOW - 1))
    assert desk.ids() == ["a1"]


def nested(desk, caller, aid, depth, **kw):
    desk.agent(aid, requestShape="foreground", spawnDepth=depth, parentAgentId=caller,
               toolUseId="toolu_" + aid, **kw)


def test_a_caller_silent_behind_a_working_agent_is_not_over(desk):
    """It writes nothing while it waits, however long that takes."""
    desk.agent("a1", age=40 * 60)
    nested(desk, "a1", "b1", 2, age=35 * 60)
    nested(desk, "b1", "c1", 3, age=1)
    for _ in range(2):
        assert desk.ids() == ["a1", "b1", "c1"]


def test_a_caller_behind_a_silent_agent_goes_stale_with_it(desk):
    desk.agent("a1", age=40 * 60)
    nested(desk, "a1", "b1", 2, age=35 * 60)
    assert desk.ids() == []


@pytest.mark.parametrize("over", [dict(stoppedByUser=True), dict(finished=True),
                                  dict(age=7200)])
def test_a_caller_that_is_over_takes_its_agent_along(desk, over):
    desk.agent("a1", **dict(dict(age=40 * 60, meta_age=0), **over))
    nested(desk, "a1", "b1", 2, age=1)
    for _ in range(2):
        assert desk.ids() == []


def test_a_caller_that_is_only_not_listed_costs_its_agent_nothing(desk):
    desk.agent("a1", description=None, toolUseId=None)
    nested(desk, "a1", "b1", 2, age=1)
    assert desk.ids() == ["b1"]


# -- what is not an agent ------------------------------------------------------


def test_a_helper_of_the_harness_is_not_an_agent(desk):
    """No description and no call behind it. They never report an end either."""
    desk.agent("a1", description=None, toolUseId=None)
    assert desk.ids() == []


def test_other_files_are_ignored(desk):
    (desk.dir / "journal.jsonl").write_text("{}", encoding="utf-8")
    (desk.dir / "other.meta.json").write_text("{}", encoding="utf-8")
    assert desk.ids() == []


# -- order and bookkeeping -----------------------------------------------------


def test_the_sessions_own_agents_come_before_nested_ones(desk):
    desk.agent("a1", spawnDepth=3)
    desk.agent("a2", spawnDepth=1)
    desk.agent("a3", spawnDepth=2)
    assert desk.ids() == ["a2", "a3", "a1"]


def test_the_order_is_the_transcripts_and_survives_a_meta_rewrite(desk):
    """The meta is REPLACED when an agent ends or is resumed, so its creation time is
    the last thing that happened and not the first."""
    desk.agent("b1")
    first = desk.poll()[0].created_ms
    meta = desk.dir / "agent-b1.meta.json"
    body = meta.read_text(encoding="utf-8")
    other = desk.dir / "tmp"
    other.write_text(body, encoding="utf-8")
    os.replace(other, meta)
    os.utime(meta, (NOW, NOW))
    assert desk.poll()[0].created_ms == first


def test_agents_of_a_workflow_are_found_one_level_down(desk):
    desk.agent("a1", where=("workflows", "wf_1"))
    assert desk.ids() == ["a1"]


def test_readers_of_ended_agents_are_let_go(desk):
    desk.agent("a1")
    desk.agent("a2")
    desk.poll()
    assert set(desk.reader._tails) == {"a1", "a2"}
    desk.agent("a1", finished=True)
    desk.poll()
    assert set(desk.reader._tails) == {"a2"}


def test_an_answered_agent_is_not_read_from_scratch_every_second(desk, monkeypatch):
    desk.agent("a1", requestShape="foreground", calls=["Read"])
    over = {"toolu_x": NOW * 1000.0}
    assert desk.ids(answered=over) == []
    monkeypatch.setattr(S, "read_shared", lambda *a: (_ for _ in ()).throw(AssertionError))
    assert desk.ids(answered=over) == [] and set(desk.reader._tails) == {"a1"}
    assert desk.ids(answered=over, now=NOW + 3600) == []
    assert desk.reader._tails == {}, "until it is silent for long enough"


def test_six_hundred_dead_agents_cost_no_file_reads(desk, monkeypatch):
    for i in range(200):
        desk.agent("a%03d" % i, age=7200)
    monkeypatch.setattr(S, "read_shared", lambda *a: (_ for _ in ()).throw(AssertionError))
    assert desk.ids() == []


def test_a_meta_that_did_not_change_is_read_once(desk, monkeypatch):
    desk.agent("a1")
    desk.poll()
    real, seen = S.read_shared, []
    monkeypatch.setattr(S, "read_shared",
                        lambda p, *a: seen.append(p) or real(p, *a))
    desk.poll()
    assert [p for p in seen if p.endswith(".meta.json")] == []
