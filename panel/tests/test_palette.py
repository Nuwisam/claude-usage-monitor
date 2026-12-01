"""One palette on both sides of the desk: theme.py is theme.css, and nothing else is."""
import pathlib
import re

import pytest

from panel import theme

REPO = pathlib.Path(__file__).resolve().parents[2]
CSS = dict(re.findall(r"--color-([a-z0-9-]+):\s*(#[0-9a-f]{6})\b",
                      (REPO / "frontend/src/styles/theme.css").read_text("utf-8")))

BASE = {name: value for name, value in re.findall(
    r"^([A-Z0-9_]+) = \((0x.*?)\)$",
    (REPO / "panel/panel/theme.py").read_text("utf-8"), re.M)}


@pytest.mark.parametrize("name", sorted(BASE))
def test_every_base_colour_is_the_web_uis(name):
    token = name.lower().replace("_", "-")
    assert "#%02x%02x%02x" % getattr(theme, name) == CSS.get(token), \
        "%s is not --color-%s" % (name, token)


def test_no_colour_is_written_anywhere_else_in_the_panel():
    """Everything else takes a constant. The test card's pure primaries are the one
    exception: they check the glass and are not part of the design."""
    literal = re.compile(r"\(\s*0x[0-9A-Fa-f]{2}\s*,|fill=\(|fill=[\"']|colour=\(|"
                         r"\(\d{1,3}, \d{1,3}, \d{1,3}\)")
    found = []
    for path in sorted((REPO / "panel/panel").glob("*.py")):
        if path.name in ("theme.py", "__main__.py"):
            continue
        for number, text in enumerate(path.read_text("utf-8").splitlines(), 1):
            code = text.split("#")[0]
            if literal.search(code) and "STATE =" not in code and '"""' not in code \
                    and "luma" not in code:
                found.append("%s:%d" % (path.name, number))
    assert found == []
