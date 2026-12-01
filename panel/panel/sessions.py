"""What the open Claude Code tabs are doing, read from this machine's own files.

Nothing here talks to a network and nothing here writes. Three kinds of file, all of
them written by somebody else:

  * the harness's session registry, `~/.claude/sessions/<pid>.json` — which tabs exist,
    since when, what they are called, whether they work;
  * the transcript of each, `~/.claude/projects/<slug>/<session>.jsonl`, and of its
    agents, `<session>/subagents/agent-<id>.jsonl` with a `.meta.json` next to it —
    what is being done right now;
  * the probe's own block entries, `session-status/` — what a tab waits for.

None of the first two is documented. Everything is therefore read defensively, with one
rule above the others (AGENTS.md, rule 4): a field that is not there is LEFT OUT, and a
registry that cannot be read is "no local data" — never an empty desk and never a zero.

Reading is a thread's work (`Watcher`), like the stream's: a slow disk must not stop the
clock on the screen next to this one. What the thread produces is one immutable
`Snapshot`, handed over by replacing a reference.

Two facts about the files decided more of this code than any design did:

  * a transcript is appended LIVE, one record per content block, so its tail is the
    present; but a title can be megabytes away from that tail, which is why titles come
    from the registry;
  * an agent's meta file is REPLACED when the agent ends (so its creation time moves),
    while its transcript is not — hence agents are ordered by their transcripts.
"""
import collections
import json
import math
import os
import re
import threading
import time

from . import fmt
from .log import get as log
from .winlocal import Processes, read_shared

# --- what a tile can say -------------------------------------------------------------

PERMISSION, QUESTION, PLAN = "permission", "question", "plan"
WORKING, AGENTS, WAITING, IDLE = "working", "agents", "waiting", "idle"
COMPACTING, COMPACTED = "compacting", "compacted"
#: The registry says nothing about the tab, or a word nobody here knows.
UNKNOWN = "unknown"
#: A tab that waits for a person. Order = which one wins when several blocks are open.
BLOCKED = (PERMISSION, QUESTION, PLAN)
#: A tab where nothing happens and nothing is asked.
RESTING = (IDLE, COMPACTED)

#: A compaction writes nothing until it is over, except that the command leaves the queue.
#: Measured over 1590 removals: whatever else leaves it is followed by a record within a
#: second, always; a compaction by its boundary, 37 to 90 s later.
COMPACT_AFTER_SEC = 2.0
#: Judgment: a removal nothing ever followed must not spin for good. (An Esc is followed
#: at once, by the command's own records.)
COMPACT_MAX_SEC = 600.0
#: How long past its own timeout a monitor is still believed to run.
MONITOR_GRACE_MS = 30000.0

#: A tool that IS the question or the plan, whatever the harness calls the state.
_ASKING = {"AskUserQuestion": QUESTION, "ExitPlanMode": PLAN}
_AGENT_TOOLS = ("Agent", "Task")
#: Calls that do nothing but wait for something already running.
_WAIT_TOOLS = ("Monitor", "TaskOutput", "BashOutput", "ScheduleWakeup", "Sleep")
_TURN_ENDS = ("end_turn", "stop_sequence")

# The same keys in the same order as the probe's `detail_of`.
_DETAIL_KEYS = ("command", "file_path", "path", "url", "pattern", "description",
                "prompt", "plan")
_PATH_KEYS = ("file_path", "path")
#: Enough for any tile several times over; a heredoc of 200 kB must not be measured
#: glyph by glyph.
DETAIL_MAX = 400
#: The probe's own bound on an entry's `detail`, which it cuts without a mark.
PROBE_DETAIL_MAX = 120
TEXT_MAX = 1200
#: Above this a number in `usage` is not a count of tokens.
TOKENS_MAX = 10 ** 9

#: How long a record that stopped parsing keeps its last good value. A record is rewritten
#: in place, so a read can land in the middle of it.
TORN_GRACE_SEC = 10.0

#: The last calls remembered, and how many of them a tile can use. Across turns: an agent's
#: end and a message from another session start one each, often without a single call.
CALLS_KEPT = 16
HISTORY_MAX = 8

#: Wide, because a background command is announced once, at its start: a panel restarted
#: later has to reach back to it. Costs 28 ms per session on average, once.
FIRST_WINDOW = 8 * 1024 * 1024
WINDOW_GROWTH = 2
MAX_WINDOW = 16 * 1024 * 1024
AGENT_WINDOW = 1024 * 1024

#: A meta file replaced at the end is written within half a second of the transcript's
#: last record. A transcript that moved later than this after it belongs to an agent that
#: was RESUMED and works again.
FINISH_SLACK_MS = 5000
#: An end signal older than the transcript by more than this is about an earlier life too.
SIGNAL_SLACK_MS = 5000
#: How long a verdict reached without opening the file (stale, previous life) stands.
QUIET_RECHECK_SEC = 15.0

#: One of these is in every transcript record that matters.
_WORDS = (b'"assistant"', b'"user"', b'"attachment"', b'"queue-operation"',
          b'"compact_boundary"')

_TASK_ID = re.compile(r"<task-id>([\w-]+)</task-id>")
_NOTICE = re.compile(r"<task-notification>(.*?)</task-notification>", re.DOTALL)
#: What says that a background command is over. A monitor reports every event it sees, so
#: a notification alone does not; its own end carries a status or this event.
_OVER = re.compile(r"<status>(\w+)</status>|<event>\[(Monitor) ")
_ENDED_STATUSES = ("completed", "failed", "stopped", "killed", "error", "cancelled")


# --- paths ---------------------------------------------------------------------------

def config_home():
    """`$CLAUDE_CONFIG_DIR` or `~/.claude`. With the variable set, `~` is no fallback:
    another config dir holds another set of sessions."""
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude")


def slug(path):
    """Path -> the transcript directory's name: everything outside [A-Za-z0-9] is '-'."""
    return "".join(c if (c.isascii() and c.isalnum()) else "-" for c in path)


def same_dir(a, b):
    return (os.path.normcase(os.path.normpath(a))
            == os.path.normcase(os.path.normpath(b)))


_projects = {}
_walks = {}                                 # cwd -> the thread that looks for its name
#: Judgement: plenty for a disk that is there. Until a slower one answers, the tile carries
#: the last segment.
WALK_WAIT_SEC = 0.25
_WORKTREE = re.compile(r"[\\/]\.claude[\\/]worktrees[\\/]", re.IGNORECASE)


def project_name(cwd):
    """What the tile calls the place a tab works in.

    A harness worktree takes the name of the repository it hangs off — the directory is
    named after a branch or an agent, and the branch is on the tile already. Otherwise
    the nearest directory holding `.git`, file or directory alike, and failing that the
    last segment. Remembered per path: this walks the disk, and it runs every second.
    """
    if not cwd:
        return ""
    hit = _projects.get(cwd)
    if hit is not None:
        return hit
    path = os.path.normpath(cwd)
    m = _WORKTREE.search(path)
    if m:
        name = os.path.basename(path[:m.start()])
    elif path.startswith("\\\\"):
        # A share that is away answers each question after seconds, and this walk asks
        # one per level: it would hold up every other tile.
        name = os.path.basename(path)
    else:
        # A mapped letter or a link can lead to such a share too, and does not say so.
        # So the walk is another thread's, one at a time per path, and is waited for briefly.
        walk = _walks.get(cwd)
        if walk is None or not walk.is_alive():
            walk = _walks[cwd] = threading.Thread(
                target=_walk, args=(cwd, path), name="project-name", daemon=True)
            walk.start()
            walk.join(WALK_WAIT_SEC)
        return _projects.get(cwd) or os.path.basename(path) or path
    name = name or os.path.basename(path) or path
    _projects[cwd] = name
    return name


def _walk(cwd, path):
    """Find and remember the name of a path that has to be looked for on the disk."""
    if not os.path.exists(path):
        return                              # not remembered: it may come back
    name, probe = "", path
    while not name:
        if os.path.exists(os.path.join(probe, ".git")):
            name = os.path.basename(probe) or probe
            break
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    _projects[cwd] = name or os.path.basename(path) or path


def detail_of(tool, tool_input, cwd=None, limit=DETAIL_MAX):
    """One line about a call: the probe's rule, plus a path cut down to `cwd`."""
    if not isinstance(tool_input, dict):
        return ""
    if tool == "AskUserQuestion":
        return question_of(tool_input)
    for key in _DETAIL_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            if key in _PATH_KEYS and cwd:
                value = _relative(value, cwd)
            return " ".join(value.split())[:limit]
    return ""


_WORD = r"""(?:"[^"]*"|'[^']*'|[^\s;&|<>"'`()])+"""
#: What a command starts with before it does anything: going somewhere, naming a value.
#: Measured over 2595 commands too long for a tile: 57 % start like this.
_PREAMBLE = re.compile(
    r"\s*(?:(?:(?:cd|Set-Location)[ \t]+(?:-\w+[ \t]+)?|(?:export[ \t]+)?[A-Za-z_]\w*=)" + _WORD +
    r"|set[ \t]+-\w+)[ \t]*(?:&&|;|\r?\n)")
COMMAND_LOOK = 4000


#: How much of a call is shown: the `sessions` keys of the same names.
Look = collections.namedtuple("Look", "history_descriptions short_commands short_paths",
                              defaults=(True, True, True))


def look_of(settings):
    return Look(**{k: settings[k] for k in Look._fields if k in settings})


def gist_of(tool, tool_input, cwd=None, look=Look()):
    """`detail_of`, cut down to what tells two calls apart: a command to where it starts
    doing something, a file to its name.

    Never for a permission: there the whole of it is what is agreed to, and a `cd` in
    front changes what the rest means.
    """
    asked = tool_input if isinstance(tool_input, dict) else {}
    command, path = asked.get("command"), asked.get("file_path")
    if isinstance(command, str) and command.strip():
        if look.short_commands:
            rest = command[:COMMAND_LOOK]
            hit = _PREAMBLE.match(rest)
            while hit and rest[hit.end():].strip():
                rest = rest[hit.end():]
                hit = _PREAMBLE.match(rest)
            return _line(rest)
    elif look.short_paths and isinstance(path, str) and path.strip("\\/ "):
        return _line(re.split(r"[\\/]", path.rstrip("\\/ "))[-1])
    return detail_of(tool, asked, cwd)


def _relative(path, cwd):
    """`path` as seen from `cwd`, or unchanged when it lies elsewhere. No disk access."""
    p, root = os.path.normpath(path), os.path.normpath(cwd)
    if os.path.normcase(p).startswith(os.path.normcase(root) + os.sep):
        return p[len(root) + 1:]
    return path


def question_of(tool_input):
    questions = (tool_input or {}).get("questions")
    if isinstance(questions, list) and questions and isinstance(questions[0], dict):
        for key in ("question", "header"):
            value = questions[0].get(key)
            if isinstance(value, str) and value.strip():
                return " ".join(value.split())[:DETAIL_MAX]
    return ""


def family(model):
    """`claude-opus-5-5` -> `Opus`. Read off the id, so a model nobody has heard of
    needs no table here. None when the id has no such part."""
    for part in str(model or "").split("-"):
        if part.isalpha() and part.lower() != "claude":
            return part.capitalize()
    return None


# --- the registry --------------------------------------------------------------------

class Record:
    """One `<pid>.json`, the fields a tile needs."""

    __slots__ = ("pid", "session_id", "cwd", "started_ms", "proc_start", "entrypoint",
                 "name", "name_source", "status", "status_ms", "version")

    def __init__(self, raw):
        self.pid = int(raw["pid"])
        self.session_id = str(raw["sessionId"])
        self.cwd = str(raw.get("cwd") or "")
        self.started_ms = float(raw["startedAt"])
        self.proc_start = raw.get("procStart")
        self.entrypoint = raw.get("entrypoint")
        self.name = raw.get("name") if isinstance(raw.get("name"), str) else ""
        self.name_source = raw.get("nameSource")
        # None for the first moments of a tab's life; "busy", "idle" and "waiting" after.
        self.status = raw.get("status")
        at = raw.get("statusUpdatedAt")
        if not math.isfinite(self.started_ms):
            raise ValueError("startedAt")
        self.status_ms = (float(at) if isinstance(at, (int, float)) and math.isfinite(at)
                          else self.started_ms)
        self.version = raw.get("version")


class Registry:
    """The session registry, with a memory for records caught mid-rewrite."""

    def __init__(self, path, monotonic=time.monotonic):
        self.path = path
        self.monotonic = monotonic
        # file name -> (Record, when it last parsed, what the file looked like then)
        self._good = {}
        #: Whether the last read met a record it could make nothing of.
        self.unread = False

    def read(self):
        """[Record], or None when the directory itself cannot be read.

        None means "unknown" and never "empty": an empty list puts "No open sessions" on
        the glass, which is a claim.

        This is deliberately a different policy from the probe's `live_sessions`, which
        throws away the whole read over one bad record. The probe DELETES on the strength
        of an absence; this only draws.
        """
        try:
            with os.scandir(self.path) as it:
                names = [e.name for e in it
                         if e.name.endswith(".json") and e.name[:-5].isdigit()]
        except OSError:
            return None
        now = self.monotonic()
        out, good = [], {}
        self.unread = False
        for name in sorted(names):
            path, old, rec = os.path.join(self.path, name), self._good.get(name), None
            try:
                st = os.stat(path)
                look = (st.st_size, st.st_mtime_ns, st.st_ino)
                # Opened only when it changed: the harness rewrites these under us, and
                # on Windows a reader can be in its way (winlocal.open_shared).
                rec = (old[0] if old is not None and old[2] == look
                       else Record(json.loads(read_shared(path))))
                good[name] = (rec, now, look)
            except FileNotFoundError:
                continue
            except Exception:
                # Torn, or held for a moment. A known record keeps its last good value;
                # one never yet read waits for the next pass.
                if old is not None and now - old[1] <= TORN_GRACE_SEC:
                    rec = old[0]
                    good[name] = old
                else:
                    self.unread = True
            if rec is not None:
                out.append(rec)
        self._good = good
        return out


def is_open_tab(rec, processes, outdir, now_ms, min_age_sec):
    """Whether a record is a VS Code tab somebody has open. Every condition, at once.

    `entrypoint` alone says nothing: a `claude -p` started from inside a tab inherits
    `claude-vscode` and registers as interactive. The probe's own `claude -p "/usage"`
    does exactly that about once a minute, with `cwd` in this application's directory.

    None when a process question went unanswered: unknown, and never a no.
    """
    return (rec.entrypoint == "claude-vscode"
            and not same_dir(rec.cwd or ".", outdir)
            and now_ms - rec.started_ms >= min_age_sec * 1000.0
            and processes.alive(rec.pid, rec.proc_start)
            and processes.is_tab(rec.pid, rec.proc_start))


# --- transcripts ---------------------------------------------------------------------

class Command:
    """One command or monitor running in the background of a session."""

    __slots__ = ("id", "description", "started_ms", "until_ms")

    def __init__(self, id, description, started_ms, until_ms=None):
        self.id = id
        self.description = description
        self.started_ms = started_ms
        self.until_ms = until_ms            # a monitor's own timeout, None = no limit


class TranscriptTail:
    """The end of a transcript, kept up to date without reading it twice.

    Holds a path, a BYTE offset and the file's identity — never a handle. Lines are cut
    on b"\\n" before anything is decoded, so a multi-byte character across a read boundary
    is never split, and the offset never drifts.
    """

    def __init__(self, path, first=FIRST_WINDOW, limit=MAX_WINDOW):
        self.path = path
        self.first = first
        self.limit = limit
        self.ident = None
        self.offset = 0
        self._clear()

    def _clear(self):
        self.model = None
        self.effort = None
        self.context = None                 # tokens in the window, None = not known
        self.pending = collections.OrderedDict()    # tool_use id -> (name, input)
        self.text = ""                      # the last thing said this turn
        self.branch = None
        self.ended = {}                     # agent id -> ms of its end signal
        self.answered = {}                  # tool_use id -> ms of its result
        self.over_ms = None                 # when the last turn ended, None = in one
        self.commands = collections.OrderedDict()   # task id -> Command
        self.taken_ms = None                # when a prompt left the queue, unfollowed yet
        self.compacted = None               # (ms, tokens before, after), None = not since
        self.mode = None                    # the permission mode, None = not known
        self._mode_before = None            # what a plan mode was entered from
        self._calls = collections.deque(maxlen=CALLS_KEPT)  # (id, ms, name, input)
        self._spoke = False                 # an assistant record was seen

    def poll(self):
        """Read what was added. True while the file is there."""
        try:
            st = os.stat(self.path)
        except OSError:
            return False
        ident = (st.st_dev, st.st_ino)
        try:
            if (ident != self.ident or st.st_size < self.offset
                    or st.st_size - self.offset > self.limit):
                self._start(st.st_size)
                self.ident = ident
            elif st.st_size > self.offset:
                data = read_shared(self.path, self.offset, st.st_size - self.offset)
                self.offset += self._feed(data)
        except OSError:
            # Not there right now. The next pass asks again from the same offset.
            return False
        return True

    def _start(self, size):
        """The first read: a window off the end, widened until it holds an assistant
        record. The line the window cuts through is dropped."""
        window = self.first
        while True:
            begin = max(0, size - window)
            data = read_shared(self.path, begin, size - begin)
            self._clear()
            skip = 0
            if begin:
                cut = data.find(b"\n")
                skip = len(data) if cut < 0 else cut + 1
            used = self._feed(data[skip:])
            if self._spoke or begin == 0 or window >= self.limit:
                self.offset = begin + skip + used
                return
            window = min(window * WINDOW_GROWTH, self.limit)

    def _feed(self, data):
        """Consume the whole lines of `data`; returns how many bytes that was."""
        end = data.rfind(b"\n") + 1
        for raw in data[:end].splitlines():
            # Blobs of whole API requests sit between the records that matter and run to
            # a megabyte each. Their top-level type is the first thing on the line.
            # The rest is a filter and not a decision — what a record IS gets read from the
            # parsed one — so it asks about words and not about the spacing around them.
            if b'"api-request' in raw[:32] or not any(word in raw for word in _WORDS):
                continue
            try:
                rec = json.loads(raw)
            except (ValueError, RecursionError):        # the second: nested too deep
                continue
            if isinstance(rec, dict):
                self._record(rec)
        return end

    def _record(self, rec):
        kind = rec.get("type")
        if kind in ("assistant", "user", "attachment", "system"):
            self.taken_ms = None
        if kind == "system":
            if rec.get("subtype") == "compact_boundary":
                self._boundary(rec)
        elif kind == "assistant":
            self._assistant(rec)
        elif kind == "user":
            self._user(rec)
        elif kind == "attachment":
            att = rec.get("attachment")
            if isinstance(att, dict):
                if att.get("type") == "task_status":
                    if att.get("status") in _ENDED_STATUSES and att.get("taskId"):
                        self._end(att["taskId"], rec)
                        self.commands.pop(str(att["taskId"]), None)
                    elif att.get("status") == "running" and att.get("taskType") == "local_bash":
                        # What still runs is listed again after a compaction.
                        self._command(att.get("taskId"), "", att, rec)
                else:
                    self._end_in(att.get("prompt"), rec)
        elif kind == "queue-operation":
            self._end_in(rec.get("content"), rec)
            if rec.get("operation") == "dequeue":
                self.taken_ms = fmt.ms(fmt.parse_utc(rec.get("timestamp")))
        branch = rec.get("gitBranch")
        if kind in ("assistant", "user") and isinstance(branch, str) and branch:
            self.branch = branch

    def _assistant(self, rec):
        msg = rec.get("message")
        if not isinstance(msg, dict):
            return
        self._spoke = True
        self.compacted = None
        self.over_ms = (fmt.ms(fmt.parse_utc(rec.get("timestamp")))
                        if msg.get("stop_reason") in _TURN_ENDS else None)
        if msg.get("model") and msg["model"] != "<synthetic>":
            self.model = msg["model"]
            self.effort = rec["effort"] if isinstance(rec.get("effort"), str) else None
            usage = msg.get("usage")
            if isinstance(usage, dict):
                # OVERWRITTEN, never summed: one message is several records and each of
                # them repeats the whole message's usage (measured: 1246 messages,
                # identical on every block).
                parts = [usage.get(k) for k in ("input_tokens", "cache_read_input_tokens",
                                                "cache_creation_input_tokens")]
                # All three or not known: the sum of some is a smaller window, not this one
                # (measured: 106000 records, all three on every one).
                known = all(isinstance(p, int) and 0 <= p < TOKENS_MAX for p in parts)
                self.context = sum(parts) if known else None
        for block in _blocks(msg):
            if block.get("type") == "text" and str(block.get("text") or "").strip():
                self.text = " ".join(str(block["text"]).split())[:TEXT_MAX]
            elif block.get("type") == "tool_use" and block.get("id"):
                call = (str(block.get("name") or ""), block.get("input"))
                self.pending[str(block["id"])] = call
                self._calls.append((str(block["id"]),
                                    fmt.ms(fmt.parse_utc(rec.get("timestamp")))) + call)

    def _user(self, rec):
        if rec.get("turnOrigin"):
            # A turn starts. Calls the previous one left open were interrupted and will
            # never get their result; its last words are not this turn's.
            self.pending.clear()
            self.text = ""
            self.over_ms = None
            self.compacted = None
            if rec["turnOrigin"] == "task_notification":
                msg = rec.get("message")
                content = msg.get("content") if isinstance(msg, dict) else None
                self._end_in(content if isinstance(content, str) else
                             " ".join(str(b.get("text") or "") for b in _blocks(msg)), rec)
        if isinstance(rec.get("permissionMode"), str):
            # Written with a prompt only. Cycling it by hand shows with the next one.
            self._set_mode(rec["permissionMode"])
        told = rec.get("toolUseResult")
        for block in _blocks(rec.get("message")):
            if block.get("type") == "tool_result":
                call = str(block.get("tool_use_id"))
                name, asked = self.pending.pop(call, ("", None))
                if not block.get("is_error"):
                    if name == "EnterPlanMode":
                        self._set_mode("plan")
                    elif name == "ExitPlanMode" and self.mode == "plan":
                        # Approved. Back to what there was before, which may be unknown.
                        self.mode = self._mode_before
                if isinstance(told, dict):
                    self._receipt(told, name, asked, rec)
                at = fmt.ms(fmt.parse_utc(rec.get("timestamp")))
                if at is not None:
                    self.answered[call] = at

    def _set_mode(self, mode):
        if mode == "plan" and self.mode != "plan":
            self._mode_before = self.mode
        self.mode = mode

    def history(self, cwd=None, look=Look()):
        """[(ms, tool, detail)] of the calls the session has behind it, the newest last.

        A call's own description, where it has one, comes before its command: a row holds
        a couple of words."""
        done = [c for c in self._calls if c[0] not in self.pending]
        out = []
        for _, at, name, asked in done[-HISTORY_MAX:]:
            asked = asked if isinstance(asked, dict) else {}
            said = _line(asked.get("description")) if look.history_descriptions else ""
            out.append((at, name, said or gist_of(name, asked, cwd, look)
                        or _remark(name, asked)))
        return out

    def _receipt(self, told, name, asked, rec):
        """What a call's result says about things running in the background."""
        if told.get("backgroundTaskId"):
            self._command(told["backgroundTaskId"], name, asked, rec)
        elif name == "Monitor" and told.get("taskId"):
            self._command(told["taskId"], name, asked, rec,
                          None if told.get("persistent") else told.get("timeoutMs"))
        elif told.get("task_type") and told.get("task_id") and told.get("message"):
            # TaskStop: the one end nothing is notified of.
            self.commands.pop(str(told["task_id"]), None)

    def _command(self, task, name, asked, rec, timeout_ms=None):
        at = fmt.ms(fmt.parse_utc(rec.get("timestamp")))
        if not isinstance(task, str) or at is None or task in self.commands:
            return
        asked = asked if isinstance(asked, dict) else {}
        text = asked.get("description")
        if not isinstance(text, str) or not text.strip():
            text = detail_of(name, asked) or name or "a background command"
        timed = isinstance(timeout_ms, (int, float)) and math.isfinite(timeout_ms)
        self.commands[task] = Command(task, " ".join(text.split())[:DETAIL_MAX], at,
                                      at + timeout_ms if timed else None)

    def _boundary(self, rec):
        """The conversation was compacted: what stood in the window is not there now."""
        meta = rec.get("compactMetadata")
        meta = meta if isinstance(meta, dict) else {}
        before, after = (n if isinstance(n, int) and 0 <= n < TOKENS_MAX else None
                         for n in (meta.get("preTokens"), meta.get("postTokens")))
        self.compacted = (fmt.ms(fmt.parse_utc(rec.get("timestamp"))), before, after)
        self.context = after
        self.text = ""

    def _end_in(self, text, rec):
        if isinstance(text, str) and "<task-notification>" in text:
            for agent in _TASK_ID.findall(text):
                self._end(agent, rec)
            for notice in _NOTICE.findall(text):
                task, over = _TASK_ID.search(notice), _OVER.search(notice)
                if task and over and (over.group(2) or over.group(1) in _ENDED_STATUSES):
                    self.commands.pop(task.group(1), None)

    def running(self, started_ms, now_ms):
        """[Command] still running. One from before the tab's process started died with
        the process that ran it."""
        return [c for c in self.commands.values() if c.started_ms >= started_ms
                and (c.until_ms is None or now_ms <= c.until_ms + MONITOR_GRACE_MS)]

    def compacting(self, started_ms, now_ms):
        """When the compaction in progress began, or None."""
        at = self.taken_ms
        if (at is None or at < started_ms
                or not COMPACT_AFTER_SEC * 1000 <= now_ms - at <= COMPACT_MAX_SEC * 1000):
            return None
        return at

    def _end(self, agent, rec):
        at = fmt.ms(fmt.parse_utc(rec.get("timestamp")))
        if at is not None:
            self.ended[str(agent)] = max(at, self.ended.get(str(agent), 0.0))

    def current(self):
        """(tool, input) of the call in progress, or (None, None)."""
        if not self.pending:
            return None, None
        return self.pending[next(reversed(self.pending))]


def _line(text):
    """One bounded line of a string; empty for anything else."""
    return " ".join(text.split())[:DETAIL_MAX] if isinstance(text, str) else ""


#: Where the tools without any of the probe's fields keep what they were asked.
_REMARK_KEYS = ("summary", "message", "skill", "query")


def _remark(name, asked):
    """A row of the earlier calls for a tool `detail_of` has nothing on. Not part of
    `detail_of`, which is the probe's rule and stays it."""
    if name == "TodoWrite":
        return _todo(asked.get("todos"))
    return next((text for text in (_line(asked.get(k)) for k in _REMARK_KEYS) if text), "")


def _todo(todos):
    """`2/5 the task in progress`; with none in progress `5/5 done`, or the count alone."""
    items = [t for t in todos if isinstance(t, dict)] if isinstance(todos, list) else []
    if not items:
        return ""
    done = sum(t.get("status") == "completed" for t in items)
    now = next((_line(t.get("content")) for t in items
                if t.get("status") == "in_progress"), "")
    if not now and done == len(items):
        now = "done"
    return ("%d/%d %s" % (done, len(items), now)).strip()[:DETAIL_MAX]


def _blocks(msg):
    content = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


# --- agents --------------------------------------------------------------------------

class Agent:
    """One unfinished agent, as a row of a tile."""

    __slots__ = ("id", "description", "kind", "depth", "tool", "created_ms")

    def __init__(self, id, description, kind=None, depth=1, tool=None, created_ms=0.0):
        self.id = id
        self.description = description
        self.kind = kind
        self.depth = depth
        self.tool = tool                    # None = thinking
        self.created_ms = created_ms


class AgentReader:
    """The unfinished agents of one session.

    A session that ran reviews can have six hundred of these files, so the order of
    questions is by price: what the directory listing already says, then one stat, then
    one small file, then a transcript's tail — and the last only for agents that live.
    """

    def __init__(self, path, monotonic=time.monotonic):
        self.path = path                    # .../<session>/subagents
        self.monotonic = monotonic
        self._meta = {}                     # id -> (size, mtime, parsed meta)
        self._tails = {}                    # id -> TranscriptTail
        self._seen = set()                  # ids whose transcript has existed
        self._quiet = {}                    # id -> when a cheap "dead" verdict expires

    def poll(self, started_ms, ended, now_ms, stale_ms, answered=None):
        """[Agent], the session's own first, then nested ones, oldest first.

        `started_ms` is when the tab's process started: an agent silent since before that
        belongs to an earlier life of the session and died with it. `answered` is the
        session's own calls that got a result, as `ended` is its agents that reported.
        """
        files = self._list()
        found, over = {}, set()

        def ask(aid, silence_ms):
            hit = self._one(aid, *files[aid], started_ms, ended, now_ms, silence_ms)
            if hit:
                found[aid] = hit
            elif hit is False:
                over.add(aid)
            return hit
        for aid in files:
            ask(aid, stale_ms)
        # A caller writes nothing while it waits for a foreground agent, so its own silence
        # says nothing: the agent that works is the proof that its caller does.
        for _, meta, _ in list(found.values()):
            while meta.get("requestShape") == "foreground":
                parent = meta.get("parentAgentId")
                if parent not in files or parent in found or parent in over:
                    break
                self._quiet.pop(parent, None)
                hit = ask(parent, math.inf)
                if not hit:
                    break
                meta = hit[1]
        # Every agent read in this pass, those dropped below included: one that was only
        # answered is read again in the next, and a new tail starts with up to 1 MB of it.
        read = set(found)
        self._drop_answered(found, over, answered or {})
        out = [agent for agent, _, _ in found.values()]
        for aid in [a for a in self._tails if a not in read]:
            del self._tails[aid]
        for cache in (self._meta, self._quiet):
            for aid in [a for a in cache if a not in files]:
                del cache[aid]
        self._seen &= set(files)
        out.sort(key=lambda a: (a.depth, a.created_ms, a.id))
        return out

    def _drop_answered(self, found, over, answered):
        """Foreground agents whose caller got its answer, or is `over` itself — known to
        be, not merely unlisted.

        An Esc leaves exactly this behind: a result in the caller's transcript and nothing
        in the agent's meta, ever. Only foreground ones — a background call is answered at
        once, with a receipt. Passes until nothing changes, because each may orphan others.
        """
        while True:
            gone = []
            for aid, (_, meta, last_ms) in found.items():
                if meta.get("requestShape") != "foreground":
                    continue
                parent = meta.get("parentAgentId")
                if parent in over:
                    gone.append(aid)
                    continue
                tail = self._tails.get(parent)
                at = (answered if not parent else
                      tail.answered if tail is not None else {}).get(meta.get("toolUseId"))
                # A transcript that moved on later is an agent that was resumed.
                if at is not None and at >= last_ms - SIGNAL_SLACK_MS:
                    gone.append(aid)
            if not gone:
                return
            for aid in gone:
                del found[aid]
            over.update(gone)

    def _list(self):
        out, dirs = {}, [self.path]
        while dirs:
            here = dirs.pop()
            try:
                with os.scandir(here) as it:
                    for e in it:
                        if e.name.endswith(".meta.json") and e.name.startswith("agent-"):
                            try:
                                out[e.name[6:-10]] = (e.path, e.stat())
                            except OSError:
                                continue
                        elif e.is_dir() and (e.name == "workflows" or here != self.path):
                            # Agents a workflow runs sit in workflows/<run>/.
                            if here == self.path or os.path.basename(here) == "workflows":
                                dirs.append(e.path)
            except OSError:
                continue
        return out

    def _one(self, aid, meta_path, meta_st, started_ms, ended, now_ms, stale_ms):
        """(Agent, its meta, when it last wrote), False when it is known to be over, None
        when it is not listed for another reason: too long silent, or not an agent."""
        mono = self.monotonic()
        if self._quiet.get(aid, 0.0) > mono:
            return None
        transcript = meta_path[:-len(".meta.json")] + ".jsonl"
        try:
            # `os.stat`, not the listing's copy: NTFS refreshes a directory entry lazily,
            # so for a file being written the entry can be older than the file.
            tst = os.stat(transcript)
        except OSError:
            tst = None
        if tst is None and aid in self._seen:
            return False                    # it was there and is not: gone
        if tst is not None:
            self._seen.add(aid)
        last_ms = (tst or meta_st).st_mtime * 1000.0
        if last_ms < started_ms or now_ms - last_ms > stale_ms:
            self._quiet[aid] = mono + QUIET_RECHECK_SEC
            return False if last_ms < started_ms else None
        meta = self._read_meta(aid, meta_path, meta_st)
        if meta is None or not meta.get("description"):
            # No description: a helper the harness runs for itself, never an agent
            # somebody sent. Measured: none of those ever reports an end either.
            return None
        if meta.get("stoppedByUser"):
            return False
        if (meta.get("finished") is True
                and last_ms <= meta_st.st_mtime * 1000.0 + FINISH_SLACK_MS):
            return False
        if ended.get(aid, -1.0) >= last_ms - SIGNAL_SLACK_MS:
            return False
        tail = self._tails.get(aid)
        if tail is None:
            tail = self._tails[aid] = TranscriptTail(transcript, AGENT_WINDOW, AGENT_WINDOW)
        if tst is not None:
            tail.poll()
        depth = meta.get("spawnDepth")
        agent = Agent(aid, " ".join(str(meta["description"]).split())[:DETAIL_MAX],
                      kind=meta.get("agentType"),
                      depth=depth if isinstance(depth, int) else 1,
                      tool=tail.current()[0],
                      created_ms=_created(tst or meta_st) * 1000.0)
        return agent, meta, last_ms

    def _read_meta(self, aid, path, st):
        key = (st.st_size, st.st_mtime_ns)
        old = self._meta.get(aid)
        if old is not None and old[0] == key:
            return old[1]
        try:
            meta = json.loads(read_shared(path))
        except (OSError, ValueError, RecursionError):
            # Being replaced this very moment. The last good copy stands.
            return old[1] if old is not None else None
        if not isinstance(meta, dict):
            return None
        for name in ("parentAgentId", "toolUseId"):
            if not isinstance(meta.get(name), str):
                meta[name] = None
        self._meta[aid] = (key, meta)
        return meta


def _created(st):
    """Creation time. `st_ctime` is that on Windows only, and deprecated as such."""
    return getattr(st, "st_birthtime", st.st_ctime)


# --- blocks --------------------------------------------------------------------------

class Block:
    """One open entry of the probe's `session-status/`."""

    __slots__ = ("reason", "tool", "detail", "cut", "since_ms", "agent")

    def __init__(self, reason, tool, detail, since_ms, agent="main"):
        self.reason = reason
        self.tool = tool if isinstance(tool, str) else ""
        self.detail = " ".join(detail.split()) if isinstance(detail, str) else ""
        # Off the text as written: a cut can fall on a space, which the line above drops.
        # A detail of exactly that length may be whole; the entry does not say.
        self.cut = isinstance(detail, str) and len(detail) >= PROBE_DETAIL_MAX
        self.since_ms = since_ms
        self.agent = agent                  # "main", or the agent that is stopped


def read_blocks(path):
    """{session id: [Block]}. A missing directory is an empty answer, not an unknown one:
    the probe may simply not be installed, and the registry says "waiting" without it."""
    out = {}
    try:
        with os.scandir(path) as it:
            names = [e.name for e in it]
    except OSError:
        return out
    for name in names:
        parts = name[:-5].split("__") if name.endswith(".json") else ()
        if len(parts) != 3:
            continue
        try:
            raw = json.loads(read_shared(os.path.join(path, name)))
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(raw, dict) or raw.get("reason") not in BLOCKED:
            continue
        out.setdefault(parts[0], []).append(
            Block(raw["reason"], raw.get("tool"), raw.get("detail"),
                  fmt.ms(fmt.parse_utc(raw.get("since"))), parts[1]))
    return out


# --- one tab -------------------------------------------------------------------------

class Session:
    """Everything one tile draws. Built once, never changed."""

    __slots__ = ("id", "title", "project", "branch", "state", "since_ms", "tool",
                 "detail", "question", "text", "model", "context", "agents",
                 "started_ms", "pid", "commands", "compacted", "mode", "history",
                 "effort", "registry_only")

    def __init__(self, id="", title="", project="", branch=None, state=IDLE, since_ms=None,
                 tool=None, detail="", question="", text="", model=None, context=None,
                 agents=(), started_ms=0.0, pid=0, commands=(), compacted=None,
                 mode=None, history=(), effort=None, registry_only=False):
        self.id = id
        self.title = title
        self.project = project
        self.branch = branch
        self.state = state
        self.since_ms = since_ms
        self.tool = tool
        self.detail = detail
        self.question = question
        self.text = text
        self.model = model
        self.context = context
        self.agents = tuple(agents)
        self.started_ms = started_ms
        self.pid = pid
        self.commands = tuple(commands)
        self.compacted = compacted          # (tokens before, after) of state COMPACTED
        self.mode = mode
        self.effort = effort
        self.history = tuple(history)       # (ms, tool, detail), the newest last
        # No transcript and no block: that it is busy or waiting is known, at what is not.
        self.registry_only = registry_only


def decide(status, status_ms, blocks, pending, agents, over_ms=None, compacting_ms=None,
           compacted_ms=None):
    """(state, since_ms, the Block behind it or None). The rules, in order:

      1. the probe holds a block, or the harness says "waiting": a person is waited for;
      2. a compaction runs;
      3. there are unfinished agents and the session does nothing but wait for them;
      4. busy, but its turn is over or its calls only wait: waiting;
      5. busy;
      6. "compacted" when that was the last thing that happened;
      7. idle: your turn;
      8. no status, or one this code does not know: unknown, and without a time.

    `over_ms` is when the transcript's last turn ended. The registry goes on saying "busy"
    after that for as long as anything runs in the background (measured), so the registry
    alone cannot tell a session that thinks from one that waits.

    The same for a compaction: the registry says no more than "busy" all through it.

    Rule 3's second half asks for at least one pending call: `all()` over none is true,
    and a busy session that is thinking, with an agent in the background, is just working.

    A permission that was granted leaves its entry behind until the call ends: no hook fires
    on the answer. The registry does move, from "waiting" back to "busy" once no prompt is
    left, so a main-agent permission older than a "busy" is answered. The extra second:
    `since` is cut to whole ones. Older than a "waiting" it is answered when any other
    entry is not: that other is what the wait is for. With no other it may be the one all
    the same.
    """
    def older(b):
        return b.since_ms is not None and status_ms > b.since_ms + 1000

    if status == "busy" or (status == "waiting" and not all(map(older, blocks))):
        blocks = [b for b in blocks
                  if b.reason != PERMISSION or b.agent != "main" or not older(b)]
    if blocks:
        first = min(blocks, key=lambda b: (BLOCKED.index(b.reason),
                                           b.since_ms if b.since_ms is not None else 0.0))
        return first.reason, (first.since_ms if first.since_ms is not None
                              else status_ms), first
    names = [name for name, _ in pending]
    if status == "waiting":
        # No entry of the probe's: not installed, or the block is of a kind it does not
        # know. What is being waited for is the call nobody answered.
        reason = next((_ASKING[n] for n in reversed(names) if n in _ASKING), PERMISSION)
        return reason, status_ms, None
    if compacting_ms is not None:
        return COMPACTING, compacting_ms, None
    over = over_ms is not None and not names
    since = max(status_ms, over_ms) if over else status_ms
    if agents and (status != "busy" or over
                   or (names and all(n in _AGENT_TOOLS for n in names))):
        return AGENTS, since, None
    if status == "busy" and (over or (names and all(n in _WAIT_TOOLS for n in names))):
        return WAITING, since, None
    if status == "busy":
        return WORKING, status_ms, None
    if compacted_ms is not None:
        return COMPACTED, max(status_ms, compacted_ms), None
    if status == "idle":
        return IDLE, status_ms, None
    return UNKNOWN, None, None


def build(rec, blocks, tail, agents, now_ms=None, look=Look()):
    """A Session out of everything known about one tab. `tail` may be None."""
    pending = list(tail.pending.values()) if tail is not None else []
    commands, compacting, compacted, over_ms = (), None, None, None
    if tail is not None:
        compacted = tail.compacted
        # A prompt that just left the queue: what is over is the turn before it.
        over_ms = tail.over_ms if tail.taken_ms is None else None
        if now_ms is not None:
            commands = tail.running(rec.started_ms, now_ms)
            compacting = tail.compacting(rec.started_ms, now_ms)
    state, since_ms, block = decide(rec.status, rec.status_ms, blocks, pending, agents,
                                    over_ms, compacting, compacted[0] if compacted else None)
    tool, tool_input = tail.current() if tail is not None else (None, None)
    # One more for a permission, to know a call that was cut from one that just fits.
    limit = DETAIL_MAX + 1 if state == PERMISSION else DETAIL_MAX
    detail = (detail_of(tool, tool_input, rec.cwd, limit) if state in BLOCKED
              else gist_of(tool, tool_input, rec.cwd, look))
    question = ""
    if state in BLOCKED:
        if block is not None and block.tool:
            # The entry names the call that is waited for. The transcript may say it in
            # full, but only THAT call: the newest of the same tool may be another one,
            # and an agent's call is not in this transcript at all. A permission tile
            # showing some other command is worse than one showing half of the right one.
            tool, detail = block.tool, block.detail
            if state == PERMISSION and block.cut:
                detail += "…"
            if block.agent == "main" and block.detail:
                calls = {detail_of(n, i, rec.cwd, limit) for n, i in pending
                         if n == block.tool and detail_of(n, i).startswith(block.detail)}
                # Several that differ: the entry does not say which one it is.
                if len(calls) == 1:
                    detail = calls.pop()
        elif state == PERMISSION and len(pending) > 1:
            # Nothing names the call that is waited for: only what they all share is known.
            if any(n != tool for n, _ in pending):
                tool, detail = None, ""
            elif any(detail_of(n, i, rec.cwd, limit) != detail for n, i in pending):
                detail = ""
        if state == PERMISSION and len(detail) > DETAIL_MAX:
            detail = detail[:DETAIL_MAX - 1] + "…"
        if state == QUESTION:
            if block is not None:
                question = detail if block.detail else ""
            if not question:
                asked = next((i for n, i in reversed(pending)
                              if n == "AskUserQuestion"), None)
                question = question_of(asked)
    branch = tail.branch if tail is not None else None
    return Session(
        id=rec.session_id, title=rec.name, project=project_name(rec.cwd),
        # "HEAD" is what a detached checkout answers; it names no branch.
        branch=None if branch == "HEAD" else branch,
        state=state, since_ms=since_ms, tool=tool, detail=detail, question=question,
        text=tail.text if tail is not None else "",
        model=family(tail.model) if tail is not None else None,
        context=tail.context if tail is not None else None,
        agents=agents, started_ms=rec.started_ms, pid=rec.pid, commands=commands,
        compacted=compacted[1:] if state == COMPACTED else None,
        mode=tail.mode if tail is not None else None,
        effort=tail.effort if tail is not None else None,
        history=tail.history(rec.cwd, look) if tail is not None else (),
        registry_only=tail is None and block is None)


# --- the watcher ---------------------------------------------------------------------

class Snapshot:
    """What the watcher saw at one instant. `sessions` is None when the registry could
    not be read, or no record is known to be a tab and for one or more that could not be
    told, one nothing could be made of included — "unknown", which is not the same as
    none."""

    __slots__ = ("sessions", "at")

    def __init__(self, sessions, at):
        self.sessions = None if sessions is None else tuple(sessions)
        self.at = at                        # monotonic


class Watcher(threading.Thread):
    """Reads everything once a second and replaces `snapshot`.

    A thread of its own for the reason the stream has one: reading must not be able to
    stop the drawing. Whoever draws takes the reference once and works on that.
    """

    def __init__(self, settings, outdir, status_dir=None, home=None, processes=None,
                 period=1.0, clock=time.time, monotonic=time.monotonic):
        super().__init__(name="sessions", daemon=True)
        home = home or config_home()
        self.settings = settings
        self.outdir = outdir
        self.projects = os.path.join(home, "projects")
        self.status_dir = status_dir or os.path.join(outdir, "session-status")
        self.registry = Registry(os.path.join(home, "sessions"), monotonic)
        self.processes = processes if processes is not None else Processes()
        self.period = period
        self.clock = clock
        self.monotonic = monotonic
        self.snapshot = None
        self._halt = threading.Event()
        self._tails = {}                    # session id -> TranscriptTail
        # A reader remembers verdicts that rest on when its tab started, so two tabs of one
        # session have one each.
        self._agents = {}                   # (session id, pid) -> AgentReader
        self._said = set()                  # one log line per kind of trouble
        self._versions = set()              # harness versions already named in the log

    def stop(self):
        self._halt.set()

    def run(self):
        while not self._halt.is_set():
            self.scan()
            self._halt.wait(self.period)

    def scan(self):
        """One pass. Returns the new snapshot."""
        records = self.registry.read() if self.processes.available else None
        if records is None:
            self.snapshot = Snapshot(None, self.monotonic())
            return self.snapshot
        now_ms = self.clock() * 1000.0
        self.processes.refresh((r.pid, str(r.proc_start)) for r in records)
        told = [(r, is_open_tab(r, self.processes, self.outdir, now_ms,
                                self.settings["min_age_sec"])) for r in records]
        tabs = [r for r, is_open in told if is_open]
        if not tabs and (self.registry.unread
                         or any(is_open is None for _, is_open in told)):
            self.snapshot = Snapshot(None, self.monotonic())
            return self.snapshot
        # The order the tabs were opened in, which is the order on the glass.
        tabs.sort(key=lambda r: (r.started_ms, r.pid))
        blocks = read_blocks(self.status_dir)
        out = []
        for rec in tabs:
            self._note_version(rec)
            try:
                out.append(self._session(rec, blocks.get(rec.session_id, ()), now_ms))
            except Exception as e:
                # One tab's file must not take the others' tiles away, and the tab itself
                # is still known to exist: it keeps a tile made of the registry alone.
                self._once(("session", type(e).__name__),
                           "session tile: %s: %s", type(e).__name__, e)
                out.append(build(rec, blocks.get(rec.session_id, ()), None, ()))
        for cache, live in ((self._tails, {r.session_id for r in tabs}),
                            (self._agents, {(r.session_id, r.pid) for r in tabs})):
            for key in [k for k in cache if k not in live]:
                del cache[key]
        self.snapshot = Snapshot(out, self.monotonic())
        return self.snapshot

    def _session(self, rec, blocks, now_ms):
        tail = self._tail(rec)
        there = tail is not None and tail.poll()
        agents = ()
        if tail is not None:
            path = os.path.join(tail.path[:-len(".jsonl")], "subagents")
            key = (rec.session_id, rec.pid)
            reader = self._agents.get(key)
            if reader is None or reader.path != path:
                reader = self._agents[key] = AgentReader(path, self.monotonic)
            agents = reader.poll(rec.started_ms, tail.ended, now_ms,
                                 self.settings["agent_stale_min"] * 60000.0,
                                 tail.answered)
        return build(rec, blocks, tail if there else None, agents, now_ms,
                     look_of(self.settings))

    def _tail(self, rec):
        tail = self._tails.get(rec.session_id)
        if tail is None or not os.path.exists(tail.path):
            path = self._transcript(rec)
            if path is not None and (tail is None or path != tail.path):
                tail = self._tails[rec.session_id] = TranscriptTail(path)
        return tail

    def _transcript(self, rec):
        """Where a session's transcript is, or None while it has none yet."""
        name = rec.session_id + ".jsonl"
        direct = os.path.join(self.projects, slug(rec.cwd), name)
        if os.path.exists(direct):
            return direct
        # A session resumed from another directory keeps its first one. Looked for only
        # while there is no transcript at all, one listing of one directory per pass.
        try:
            with os.scandir(self.projects) as it:
                for e in it:
                    path = os.path.join(e.path, name)
                    if os.path.exists(path):
                        return path
        except OSError:
            pass
        return None

    def _note_version(self, rec):
        version = str(rec.version or "")
        if version and version not in self._versions:
            # Undocumented formats: the one line that says which harness they came from.
            # Once per version: two open tabs can be on two, for as long as both are open.
            self._versions.add(version)
            log().info("session tiles: Claude Code %s", version)

    def _once(self, key, *args):
        if key not in self._said:
            self._said.add(key)
            log().warning(*args)
