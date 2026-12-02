"""The end of a transcript: what is read from it, and how it survives being written.

The records have the keys of real ones; every word, id and path in them is invented.
"""
import json
import os

import pytest

from panel import sessions as S


def line(**rec):
    # Without spaces, as the harness writes it.
    return json.dumps(rec, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def assistant(*blocks, model="claude-opus-5-5", usage=None, **over):
    msg = {"role": "assistant", "id": "msg_1", "model": model, "content": list(blocks),
           "usage": usage or {"input_tokens": 3, "cache_read_input_tokens": 100000,
                              "cache_creation_input_tokens": 2000, "output_tokens": 50}}
    rec = {"parentUuid": "p", "type": "assistant", "message": msg, "gitBranch": "main",
           "timestamp": "2026-09-21T10:00:00.000Z"}
    rec.update(over)
    return line(**rec)


def text(s):
    return {"type": "text", "text": s}


def call(id, name="Bash", **inp):
    return {"type": "tool_use", "id": id, "name": name, "input": inp}


def result(id):
    return line(parentUuid="p", type="user", gitBranch="main", toolUseResult={},
                message={"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": id, "content": "ok"}]})


def prompt(origin="human", content="do it"):
    return line(parentUuid="p", type="user", turnOrigin=origin, gitBranch="main",
                timestamp="2026-09-21T10:00:05.000Z",
                message={"role": "user", "content": content})


def tail(tmp_path, *chunks, **kw):
    path = tmp_path / "t.jsonl"
    path.write_bytes(b"".join(chunks))
    t = S.TranscriptTail(str(path), **kw)
    assert t.poll()
    return t, path


def add(path, *chunks):
    with open(path, "ab") as f:
        f.write(b"".join(chunks))


# -- what is read --------------------------------------------------------------


def test_the_call_in_progress(tmp_path):
    t, path = tail(tmp_path, prompt(), assistant(call("1", command="ls")))
    assert t.current() == ("Bash", {"command": "ls"})
    add(path, result("1"))
    t.poll()
    assert t.current() == (None, None)


def test_several_calls_the_newest_unanswered_wins(tmp_path):
    t, path = tail(tmp_path, assistant(call("1", "Read")), assistant(call("2", "Grep")),
                   result("2"))
    assert t.current()[0] == "Read"


def test_model_context_text_and_branch(tmp_path):
    t, _ = tail(tmp_path, assistant(text("Done.\n\nAll of it.")))
    assert t.model == "claude-opus-5-5"
    assert t.context == 102003
    assert t.text == "Done. All of it."
    assert t.branch == "main"


def test_the_effort_is_the_last_answers(tmp_path):
    t, path = tail(tmp_path, assistant(text("a"), effort="xhigh"))
    assert t.effort == "xhigh"
    add(path, assistant(text("b"), model="<synthetic>"))
    t.poll()
    assert t.effort == "xhigh", "nobody's answer says nothing about it"
    for odd in (None, 5, {}):
        add(path, assistant(text("c"), effort=odd))
        t.poll()
        assert t.effort is None


def test_usage_is_overwritten_and_never_summed(tmp_path):
    """One message is several records, each repeating the whole message's usage."""
    t, _ = tail(tmp_path, assistant(text("a")), assistant(call("1")), assistant(call("2")))
    assert t.context == 102003


def test_a_synthetic_message_names_no_model_and_no_usage(tmp_path):
    t, _ = tail(tmp_path, assistant(text("a")),
                assistant(text("API trouble"), model="<synthetic>",
                          usage={"input_tokens": 0}))
    assert t.model == "claude-opus-5-5" and t.context == 102003


def test_no_usage_is_unknown_and_not_zero(tmp_path):
    t, _ = tail(tmp_path, prompt())
    assert t.context is None and t.model is None


@pytest.mark.parametrize("part", [10 ** 400, -1, "x", None])
def test_an_impossible_count_is_not_a_count(tmp_path, part):
    """Nor is the sum of the others, and the last answer's number is not this one's."""
    usage = {"input_tokens": 3, "cache_read_input_tokens": part,
             "cache_creation_input_tokens": 200}
    t, _ = tail(tmp_path, assistant(text("a")), assistant(text("b"), usage=usage))
    assert t.context is None
    del usage["cache_read_input_tokens"]
    t, _ = tail(tmp_path, assistant(text("b"), usage=usage))
    assert t.context is None


def test_a_new_turn_forgets_what_the_last_one_left_open(tmp_path):
    """Esc leaves a call with no result for ever."""
    t, path = tail(tmp_path, assistant(call("1"), text("working on it")))
    add(path, prompt())
    t.poll()
    assert t.current() == (None, None) and t.text == ""


def test_a_turn_is_over_until_the_next_one(tmp_path):
    rec = json.loads(assistant(text("done")))
    rec["message"]["stop_reason"] = "end_turn"
    t, path = tail(tmp_path, assistant(text("a")))
    assert t.over_ms is None
    add(path, line(**rec))
    t.poll()
    assert t.over_ms is not None
    add(path, prompt())
    t.poll()
    assert t.over_ms is None


def test_a_tool_result_is_not_a_new_turn(tmp_path):
    t, path = tail(tmp_path, assistant(text("first"), call("1")))
    add(path, result("1"))
    t.poll()
    assert t.text == "first"


def test_the_spacing_of_the_json_does_not_matter(tmp_path):
    """The filter in front of the parser is a filter: a harness that starts writing
    spaces must not turn every tile blank."""
    rec = json.loads(assistant(text("spaced")))
    t, _ = tail(tmp_path, json.dumps(rec).encode() + b"\n")
    assert t.text == "spaced"


def test_a_line_nested_too_deep_is_skipped_like_any_bad_line(tmp_path):
    deep = b'{"type":"user","toolUseResult":' + b"[" * 100000 + b"]" * 100000 + b"}\n"
    t, path = tail(tmp_path, assistant(text("before")))
    add(path, deep, assistant(text("after")))
    assert t.poll() and t.text == "after" and t.offset == path.stat().st_size


def test_the_last_branch_seen_stands_when_a_record_has_none(tmp_path):
    t, path = tail(tmp_path, assistant(text("a")))
    add(path, line(type="assistant", message={"content": []}))
    t.poll()
    assert t.branch == "main"


# -- agents reporting their end ------------------------------------------------

NOTE = ("<task-notification>\n<task-id>a1b2c3</task-id>\n"
        "<tool-use-id>toolu_1</tool-use-id>\n<status>completed</status>")


def test_the_end_of_an_agent_in_each_of_its_shapes(tmp_path):
    at = "2026-09-21T10:00:00.000Z"
    for rec in (
            line(type="queue-operation", operation="enqueue", content=NOTE, timestamp=at),
            line(type="attachment", timestamp=at,
                 attachment={"type": "task_status", "taskId": "a1b2c3",
                             "status": "completed"}),
            line(type="attachment", timestamp=at,
                 attachment={"type": "queued_command", "prompt": NOTE}),
            line(type="user", turnOrigin="task_notification", timestamp=at,
                 message={"content": NOTE})):
        t, _ = tail(tmp_path, rec)
        assert list(t.ended) == ["a1b2c3"], rec


def test_a_running_status_is_not_an_end(tmp_path):
    t, _ = tail(tmp_path, line(type="attachment", timestamp="2026-09-21T10:00:00Z",
                               attachment={"type": "task_status", "taskId": "a1",
                                           "status": "running"}))
    assert t.ended == {}


def test_a_message_quoting_a_notification_ends_nothing(tmp_path):
    t, _ = tail(tmp_path, assistant(text(NOTE)), prompt(content=NOTE))
    assert t.ended == {}


# -- how it is read ------------------------------------------------------------


def test_only_the_window_is_read_and_its_cut_line_is_dropped(tmp_path):
    old = assistant(call("old", command="x" * 5000))
    t, _ = tail(tmp_path, old, assistant(call("new")), first=600)
    assert list(t.pending) == ["new"]


def test_the_window_grows_until_somebody_spoke(tmp_path):
    noise = line(type="data-flow-records", blob="y" * 4000)
    t, _ = tail(tmp_path, assistant(text("said long ago")), noise, noise, first=1000)
    assert t.text == "said long ago"


def test_the_window_stops_growing_at_its_limit(tmp_path):
    noise = line(type="data-flow-records", blob="y" * 4000)
    t, _ = tail(tmp_path, assistant(text("too far back")), noise, noise,
                first=1000, limit=2000)
    assert t.text == ""


def test_a_half_written_line_waits_for_its_other_half(tmp_path):
    whole = assistant(text("zażółć gęślą jaźń"))
    t, path = tail(tmp_path, assistant(text("before")), whole[:-30])
    assert t.text == "before"
    add(path, whole[-30:])
    t.poll()
    assert t.text == "zażółć gęślą jaźń"


def test_a_write_split_inside_a_character(tmp_path):
    whole = assistant(text("łąka"))
    cut = whole.index("ł".encode("utf-8")) + 1
    t, path = tail(tmp_path, assistant(text("before")), whole[:cut])
    add(path, whole[cut:])
    t.poll()
    assert t.text == "łąka"


def test_a_window_that_starts_inside_a_character(tmp_path):
    body = assistant(text("ł" * 300))
    for first in range(40, 60):
        t, _ = tail(tmp_path, assistant(text("a")), body, assistant(text("end")),
                    first=first)
        assert t.text == "end"


# -- what runs in the background -----------------------------------------------

T0 = 1789984800000.0        # 2026-09-21T10:00:00Z


def receipt(call_id, **told):
    return line(parentUuid="p", type="user", timestamp="2026-09-21T10:00:00.000Z",
                toolUseResult=told, message={"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": call_id, "content": "ok"}]})


def notice(task, body):
    return line(type="queue-operation", operation="enqueue",
                timestamp="2026-09-21T10:01:00.000Z",
                content="<task-notification>\n<task-id>%s</task-id>\n%s\n"
                        "</task-notification>" % (task, body))


def started(**inp):
    return (assistant(call("1", **inp)),
            receipt("1", stdout="", backgroundTaskId="b1"))


def names(t, started_ms=0.0, now_ms=T0 + 1000):
    return [c.description for c in t.running(started_ms, now_ms)]


def test_a_background_command_is_called_what_it_was_described_as(tmp_path):
    t, _ = tail(tmp_path, *started(command="sleep 9", description="Wait for CI"))
    assert names(t) == ["Wait for CI"]
    assert t.running(0.0, T0)[0].started_ms == T0


def test_without_a_description_it_is_called_by_its_command(tmp_path):
    t, _ = tail(tmp_path, *started(command="npm run dev"))
    assert names(t) == ["npm run dev"]


def test_a_command_that_answered_is_not_in_the_background(tmp_path):
    t, _ = tail(tmp_path, assistant(call("1", command="ls")), receipt("1", stdout="x"))
    assert names(t) == []


@pytest.mark.parametrize("status,left", [("completed", []), ("failed", []), ("killed", []),
                                         ("running", ["ci"])])
def test_the_notification_ends_it(tmp_path, status, left):
    t, path = tail(tmp_path, *started(command="x", description="ci"))
    add(path, notice("b1", "<status>%s</status>" % status))
    t.poll()
    assert names(t) == left


def test_taskstop_ends_it_and_notifies_nobody(tmp_path):
    t, path = tail(tmp_path, *started(command="x"))
    add(path, assistant(call("2", "TaskStop", task_id="b1")),
        receipt("2", task_id="b1", task_type="local_bash", message="Successfully stopped"))
    t.poll()
    assert names(t) == []


def test_a_command_of_an_earlier_process_died_with_it(tmp_path):
    t, _ = tail(tmp_path, *started(command="x"))
    assert names(t, started_ms=T0 + 1) == []


def test_what_still_runs_is_listed_again_after_a_compaction(tmp_path):
    t, _ = tail(tmp_path, line(
        type="attachment", timestamp="2026-09-21T10:00:00.000Z",
        attachment={"type": "task_status", "taskId": "b1", "taskType": "local_bash",
                    "description": "Dev server", "status": "running"}))
    assert names(t) == ["Dev server"]


def test_a_monitor_outlives_its_events_and_not_its_end(tmp_path):
    t, path = tail(tmp_path, assistant(call("1", "Monitor", description="errors in the log")),
                   receipt("1", taskId="m1", timeoutMs=1800000, persistent=False))
    add(path, notice("m1", "<event>ERROR one</event>"))
    t.poll()
    assert names(t) == ["errors in the log"]
    assert names(t, now_ms=T0 + 1800000 + S.MONITOR_GRACE_MS + 1) == []
    add(path, notice("m1", "<event>[Monitor expired after 30m]</event>"))
    t.poll()
    assert names(t) == []


def test_a_receipt_of_another_shape_starts_nothing(tmp_path):
    t, _ = tail(tmp_path, assistant(call("1")), receipt("1", backgroundTaskId=["b"]),
                assistant(call("2", "Monitor")), receipt("2", taskId=5, timeoutMs="x"))
    assert names(t) == []


# -- the turn and its mode -----------------------------------------------------


def test_the_calls_behind_are_the_answered_ones_and_a_turn_does_not_forget_them(tmp_path):
    t, path = tail(tmp_path, prompt(), assistant(call("1", "Read", file_path="a.py")),
                   result("1"), assistant(call("2", command="ls")))
    assert t.history() == [(T0, "Read", "a.py")]
    add(path, result("2"))
    t.poll()
    assert [h[1] for h in t.history()] == ["Read", "Bash"]
    for origin in ("human", "peer", "task_notification"):
        add(path, prompt(origin))
    t.poll()
    assert [h[1] for h in t.history()] == ["Read", "Bash"]


def test_only_the_last_calls_are_remembered(tmp_path):
    t, _ = tail(tmp_path, *[c for i in range(40) for c in (
        assistant(call(str(i), command="c%d" % i)), result(str(i)))])
    assert [h[2] for h in t.history()] == ["c%d" % i for i in range(40 - S.HISTORY_MAX, 40)]


def test_a_call_behind_goes_by_its_description_or_by_its_command(tmp_path):
    t, _ = tail(tmp_path, assistant(call("1", command="cd /x && pytest", description="Run\ntests"),
                                    call("2", command="ls", description=" "),
                                    call("3", "Read", file_path="a.py")),
                result("1"), result("2"), result("3"))
    assert [h[2] for h in t.history()] == ["Run tests", "ls", "a.py"]
    assert [h[2] for h in t.history(look=S.Look(history_descriptions=False))] == [
        "pytest", "ls", "a.py"]
    assert t.history(look=S.Look(False, False, False))[0][2] == "cd /x && pytest"


@pytest.mark.parametrize("summary,want", [("The review is in", "The review is in"),
                                          (None, ""), (5, "")])
def test_a_message_behind_goes_by_its_summary(tmp_path, summary, want):
    t, _ = tail(tmp_path, assistant(call("1", "SendMessage", to="x", summary=summary)),
                result("1"))
    assert [h[2] for h in t.history()] == [want]


def todo(status, content="Task"):
    return {"content": content, "status": status, "activeForm": "Doing"}


@pytest.mark.parametrize("name,inp,want", [
    ("TodoWrite", {"todos": [todo("completed"), todo("in_progress", "Wait for CI"),
                             todo("pending")]}, "1/3 Wait for CI"),
    ("TodoWrite", {"todos": [todo("completed"), todo("completed")]}, "2/2 done"),
    ("TodoWrite", {"todos": [todo("completed"), todo("pending")]}, "1/2"),
    ("TodoWrite", {"todos": [todo("in_progress", 5), "x", None]}, "0/1"),
    ("TodoWrite", {"todos": []}, ""), ("TodoWrite", {"todos": "x"}, ""),
    ("Skill", {"skill": "review", "args": "x"}, "review"),
    ("ToolSearch", {"query": "select:TaskStop", "max_results": 3}, "select:TaskStop"),
    ("SendMessage", {"to": "x", "message": "All\ngreen"}, "All green"),
    ("ListAgents", {}, "")])
def test_what_a_call_without_the_usual_fields_goes_by(tmp_path, name, inp, want):
    t, _ = tail(tmp_path, assistant({"type": "tool_use", "id": "1", "name": name,
                                     "input": inp}), result("1"))
    assert t.history()[0][2] == want
    assert t.history(look=S.Look(False, False, False))[0][2] == want


def moded(mode):
    return line(type="user", turnOrigin="human", permissionMode=mode,
                message={"role": "user", "content": "x"})


def refused(id):
    return line(type="user", message={"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": id, "is_error": True, "content": "no"}]})


def test_the_mode_is_the_last_prompts(tmp_path):
    t, path = tail(tmp_path, assistant(text("a")))
    assert t.mode is None
    add(path, moded("default"), moded("auto"), prompt())
    t.poll()
    assert t.mode == "auto", "a record that says nothing changes nothing"


def test_a_plan_mode_ends_when_the_plan_is_approved(tmp_path):
    t, path = tail(tmp_path, moded("auto"), moded("plan"), moded("plan"),
                   assistant(call("1", "ExitPlanMode")), refused("1"))
    assert t.mode == "plan"
    add(path, assistant(call("2", "ExitPlanMode")), result("2"))
    t.poll()
    assert t.mode == "auto"
    add(path, assistant(call("3", "EnterPlanMode")), result("3"))
    t.poll()
    assert t.mode == "plan"


def test_after_a_plan_approved_out_of_nowhere_the_mode_is_not_known(tmp_path):
    t, _ = tail(tmp_path, moded("plan"), assistant(call("1", "ExitPlanMode")), result("1"))
    assert t.mode is None


def test_the_turn_after_such_a_plan_is_warned_about(tmp_path):
    """What `sessions.model_warn` is for: a plan on Fable xhigh, approved, and the work
    goes on in the same model. No mode is known in that turn, so `*` has to answer it."""
    from panel import config, tiles
    cfg = config.Config({"sessions": {"model_warn": {
        "*": {"effort_above": "medium", "models": ["fable"]}, "plan": {}}}})
    cfg.validate()

    def warned(t):
        return tiles.warned(S.Session(id="x", mode=t.mode, model=S.family(t.model),
                                      effort=t.effort), cfg.sessions["model_warn"])

    t, path = tail(tmp_path, moded("plan"), assistant(
        call("1", "ExitPlanMode"), model="claude-fable-5-2", effort="xhigh"))
    assert t.mode == "plan" and not warned(t)
    add(path, result("1"))
    t.poll()
    assert t.mode is None and warned(t)
    add(path, assistant(text("a"), model="claude-opus-5-5", effort="xhigh"))
    t.poll()
    assert warned(t), "only the model was changed"
    add(path, assistant(text("b"), model="claude-opus-5-5", effort="medium"))
    t.poll()
    assert not warned(t)


# -- compaction ----------------------------------------------------------------


def taken():
    return line(type="queue-operation", operation="dequeue",
                timestamp="2026-09-21T10:00:00.000Z")


def boundary(**meta):
    return line(type="system", subtype="compact_boundary",
                timestamp="2026-09-21T10:00:40.000Z", compactMetadata=meta)


def test_a_command_taken_from_the_queue_and_followed_by_nothing_compacts(tmp_path):
    t, path = tail(tmp_path, assistant(text("a")), taken())
    assert t.compacting(0.0, T0 + 1000) is None, "an ordinary prompt looks the same at first"
    assert t.compacting(0.0, T0 + 2000) == T0
    # Typed while it runs: it queues, and changes nothing.
    add(path, line(type="queue-operation", operation="enqueue",
                   timestamp="2026-09-21T10:00:20.000Z", content="next"))
    add(path, line(type="last-prompt", lastPrompt="x"))
    t.poll()
    assert t.compacting(0.0, T0 + 30000) == T0
    add(path, boundary(preTokens=821294, postTokens=35544))
    t.poll()
    assert t.compacting(0.0, T0 + 41000) is None


def test_an_ordinary_prompt_is_followed_at_once(tmp_path):
    t, _ = tail(tmp_path, taken(), prompt())
    assert t.compacting(0.0, T0 + 5000) is None


def test_a_compaction_is_not_believed_for_ever(tmp_path):
    t, _ = tail(tmp_path, taken())
    assert t.compacting(0.0, T0 + S.COMPACT_MAX_SEC * 1000 + 1) is None
    assert t.compacting(T0 + 1, T0 + 5000) is None, "of an earlier process"


def test_an_esc_ends_a_compaction_at_once(tmp_path):
    """Measured: the command's own records are written the moment it is cancelled."""
    t, path = tail(tmp_path, assistant(text("a")), taken())
    add(path, prompt(origin=None, content="<command-name>/compact</command-name>"),
        line(type="system", subtype="local_command", content="cancelled"))
    t.poll()
    assert t.compacting(0.0, T0 + 5000) is None
    assert t.compacted is None and t.text == "a"


def test_what_a_compaction_leaves(tmp_path):
    t, path = tail(tmp_path, assistant(text("a")),
                   boundary(preTokens=821294, postTokens=35544))
    assert t.compacted == (T0 + 40000, 821294, 35544)
    assert t.context == 35544 and t.text == ""
    add(path, prompt(origin=None, content="<command-name>/compact</command-name>"))
    t.poll()
    assert t.compacted, "the command's own records follow the boundary"
    add(path, prompt())
    t.poll()
    assert t.compacted is None


def test_a_compaction_in_the_middle_of_a_turn_is_over_with_the_next_words(tmp_path):
    t, path = tail(tmp_path, prompt(), boundary())
    assert t.compacted == (T0 + 40000, None, None) and t.context is None
    add(path, assistant(text("on")))
    t.poll()
    assert t.compacted is None and t.context == 102003


def test_a_file_that_shrank_is_read_from_scratch(tmp_path):
    t, path = tail(tmp_path, assistant(text("a" * 500), call("1")))
    path.write_bytes(assistant(text("new")))
    t.poll()
    assert t.text == "new" and t.current() == (None, None)


def test_a_file_that_was_replaced_is_read_from_scratch(tmp_path):
    t, path = tail(tmp_path, assistant(text("old"), call("1")))
    other = tmp_path / "other"
    other.write_bytes(assistant(text("new")) + assistant(text("x" * 2000)))
    os.replace(other, path)
    t.poll()
    assert t.current() == (None, None) and t.text == "x" * S.TEXT_MAX


def test_nothing_new_costs_no_read(tmp_path, monkeypatch):
    t, _ = tail(tmp_path, assistant(text("a")))
    monkeypatch.setattr(S, "read_shared", lambda *a: (_ for _ in ()).throw(AssertionError))
    assert t.poll()


def test_a_missing_file_is_no_transcript(tmp_path):
    t = S.TranscriptTail(str(tmp_path / "none.jsonl"))
    assert t.poll() is False
    assert t.current() == (None, None)


def test_a_file_that_cannot_be_read_right_now_is_asked_again(tmp_path, monkeypatch):
    t, path = tail(tmp_path, assistant(text("a")))
    add(path, assistant(text("b")))
    real = S.read_shared
    monkeypatch.setattr(S, "read_shared",
                        lambda *a: (_ for _ in ()).throw(PermissionError()))
    assert t.poll() is False and t.text == "a"
    monkeypatch.setattr(S, "read_shared", real)
    assert t.poll() and t.text == "b"


def test_rubbish_lines_are_stepped_over(tmp_path):
    t, _ = tail(tmp_path, b'{"type":"user" broken\n', b'["type":"assistant"]\n',
                b'[1, "\\"type\\":\\"assistant\\""]\n',
                line(type="assistant", message="not an object"),
                line(type="assistant", message={"content": "not a list"}),
                line(type="user", message={"content": [5, None]}),
                assistant(text("fine")))
    assert t.text == "fine"


def test_an_api_blob_is_skipped_without_being_parsed(tmp_path, monkeypatch):
    blob = b'{"type":"api-request-blob","body":"' + b"z" * 1000 + b'\\"type\\":\\"user\\""}\n'
    seen = []
    real = json.loads
    monkeypatch.setattr(S.json, "loads", lambda raw: seen.append(raw) or real(raw))
    tail(tmp_path, blob, assistant(text("a")))
    assert len(seen) == 1
