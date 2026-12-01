"""Boards of session tiles for the previews and the tests.

PUBLISHED MATERIAL: `tools/render-png.py` draws the images in docs/handout from these, so
every project, title, branch and command here is invented, and none of them carries a
drive letter, a user name or a machine name.
"""
from panel import sessions as S

#: The instant every scene is drawn at, in epoch ms and in monotonic seconds.
NOW_MS = 1_790_000_000_000.0
MONO = 1000.0


def ago(seconds):
    return NOW_MS - seconds * 1000.0


def agent(i, description, tool=None, kind="Explore", depth=1):
    return S.Agent("a%02d" % i, description, kind=kind, depth=depth, tool=tool,
                   created_ms=ago(60 - i))


FIVE_AGENTS = (
    agent(1, "Map of the shared projects", "Read"),
    agent(2, "Review of the hooks", "Grep"),
    agent(3, "Inventory of the skills", "Bash"),
    agent(4, "Search for open TODOs"),
    agent(5, "Review of tests and CI", "Glob"),
)

#: What a turn has behind it. `fmt` writes the hour in the machine's own zone, so the
#: images show whichever hour that makes of NOW_MS.
CALLS = tuple((ago(60 * (6 - i)), tool, detail) for i, (tool, detail) in enumerate((
    ("Read", "package.json"), ("Grep", "openPort"), ("Edit", "card.ts"),
    ("Bash", "Run the alert tests"), ("Read", "state.ts"),
    ("Bash", "Show what changed"))))

_ORDER = [0]


def session(title, project, branch, state, seconds, **kw):
    _ORDER[0] += 1
    return S.Session(id="s%03d" % _ORDER[0], title=title, project=project, branch=branch,
                     state=state, since_ms=ago(seconds),
                     started_ms=ago(90000 - _ORDER[0]), pid=1000 + _ORDER[0], **kw)


def permission(**kw):
    return session("Alert card, the implementation", "usage-monitor", "feat/alert",
                   S.PERMISSION, 72, tool="Bash",
                   detail="npm install serialport@12.0.0 --save", model="Sonnet",
                   context=108000, **kw)


def question():
    return session("Security rules for the agents", "app-mobile", "main", S.QUESTION, 40,
                   tool="AskUserQuestion",
                   question="Should the rules block writes from the console too, or only "
                            "those that come from the application?",
                   model="Opus", context=36000)


def plan():
    return session("Pricing page, a rebuild", "storefront-www", "main", S.PLAN, 254,
                   tool="ExitPlanMode", model="Opus", context=44000)


def working_with_agents():
    return session("Review of the shared repositories", "toolbox", "main", S.WORKING, 26,
                   tool="Bash", agents=FIVE_AGENTS, model="Opus", context=62000,
                   detail="git --version; node --version; python --version; for i in 1 2 "
                          "3 4 5 6; do echo \"step $i/6\"; sleep 5; done")


def waiting_for_agents():
    return session("Review of the shared repositories", "toolbox", "main", S.AGENTS, 95,
                   agents=FIVE_AGENTS, model="Opus", context=71000)


def many_agents():
    return session("A review run, eleven at once", "cms-migration", "fix/wave-2", S.AGENTS,
                   640, model="Fable", context=1021000,
                   agents=[agent(i, "Candidate %d, the second round" % i,
                                 ("Bash", "Read", None, "mcp__docs__search")[i % 4],
                                 kind="fix-candidate") for i in range(11)])


def editing():
    return session("Panel hooks, writing the state", "panel-hooks", "feat/hooks", S.WORKING,
                   141, tool="Edit", detail="state_writer.py", model="Opus",
                   context=94000)


def searching():
    return session("Automated tests for the device farm", "app-mobile", "ci/farm",
                   S.WORKING, 63, tool="Grep", detail="describe\\(.*Login", model="Haiku",
                   context=51000)


_DONE = (
    ("README corrections", "panel-hooks", "main", 728,
     "I updated the README and added a section on choosing the port for the panel."),
    ("Search that forgives typos", "catalog-search", "main", 1820,
     "One typo per word is forgiven now and the index builds in four seconds."),
    ("Reports and their charts", "report-board", "main", 2400,
     "The board now counts orders separately for every version of the form."),
    ("Nightly backup, the restore", "backup-tools", "main", 3900,
     "Restoring works for the last 30 days."),
    ("Offline mode for the map", "map-viewer", "main", 5200,
     "Tiles are kept for a week and the stale ones go first; I wrote the steps down."),
    ("Dark theme, the last screens", "design-kit", "main", 8000,
     "All of the screens are done, with the contrast checked."),
    ("Invoice numbering, the leftovers", "billing", "fix/numbers", 9000,
     "All twelve cases pass and the migration is reversible."),
)


def done(i):
    title, project, branch, seconds, text = _DONE[i]
    return session(title, project, branch, S.IDLE, seconds, text=text, model="Haiku",
                   context=24000)


def six():
    return [permission(), question(), plan(), working_with_agents(), editing(), done(0)]


def ten():
    return [permission(), question(), plan(), working_with_agents(), editing(), searching(),
            done(0), done(1), done(2), done(3)]


def twelve():
    return ten() + [done(4), done(5)]


def thirteen():
    return twelve() + [done(6)]


def agents():
    return [working_with_agents(), waiting_for_agents(), many_agents(), editing(), done(0)]


SCENES = {"six": six, "ten": ten, "twelve": twelve, "thirteen": thirteen,
          "agents": agents, "empty": lambda: [], "stale": lambda: None}


def snapshot(name):
    """A scene as the watcher would hand it over. `stale` is a registry it cannot read."""
    _ORDER[0] = 0
    board = SCENES[name]()
    for i, s in enumerate(board or ()):
        s.mode = ("plan" if s.state == S.PLAN else "default" if s.state == S.PERMISSION
                  else "acceptEdits" if i % 5 == 4 else "auto")
        s.history = CALLS
        s.effort = ("xhigh", "medium", "high")[i % 3]
    return S.Snapshot(board, MONO)
