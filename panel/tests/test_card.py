"""run.pyw's card: the one thing that is drawn when panel.json cannot be trusted.

A screen the card does not reach keeps its last LIVE frame, and on the session tiles that
is a board of timers that look as if they were running. So every case here asks the same
question: did BOTH glasses get it?
"""
import importlib.machinery
import importlib.util
import json
import os

import pytest

from panel import config as C, link as link_mod, views

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.fixture
def run_pyw():
    path = os.path.join(os.path.dirname(HERE), "run.pyw")
    loader = importlib.machinery.SourceFileLoader("run_pyw", path)
    spec = importlib.util.spec_from_loader("run_pyw", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@pytest.fixture
def sent(monkeypatch):
    """Every frame the card sends, by (backend, selector, rotate). No hardware."""
    out = []

    def send(self, frame, force=False):
        assert frame.image.size == tuple(self.canvas), "a card of the wrong size"
        out.append((self.spec.backend, dict(self.spec.selector), self.spec.rotate,
                    tuple(self.canvas)))
        return True

    monkeypatch.setattr(link_mod.PanelLink, "send", send)
    return out


def written(monkeypatch, tmp_path, text):
    path = tmp_path / "panel.json"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(C, "CONFIG_PATH", str(path))
    real = C.load
    monkeypatch.setattr(C, "load", lambda p=str(path): real(p))


def canvases(sent):
    return sorted({entry[3] for entry in sent})


DESK = [{"backend": "turzx-usb", "port_path": "5"},
        {"backend": "turzx-usb", "model": "9.2", "view": "sessions", "rotate": 180}]


def test_both_screens_of_the_desk_get_the_card(run_pyw, sent, monkeypatch, tmp_path):
    written(monkeypatch, tmp_path, json.dumps({"panels": DESK}))
    assert run_pyw._card(["Panel stopped", "from the tray"]) == (2, 2)
    assert canvases(sent) == [(1280, 720), (1920, 462)]


def test_the_wide_one_keeps_its_mounting(run_pyw, sent, monkeypatch, tmp_path):
    written(monkeypatch, tmp_path, json.dumps({"panels": DESK}))
    run_pyw._card(["Panel stopped"])
    assert [e[2] for e in sent if e[3] == (1920, 462)] == [180]


@pytest.mark.parametrize("view", [None, "nonsense", 5, "bands"])
def test_the_view_does_not_decide_about_a_card(view, run_pyw, sent, monkeypatch, tmp_path):
    """`view` is one of the fields that do not get through, so a card that needed it
    would never reach the tiles — and neither would the one saying it is wrong."""
    entry = {"backend": "turzx-usb", "model": "9.2"}
    if view is not None:
        entry["view"] = view
    written(monkeypatch, tmp_path, json.dumps({"panels": [entry]}))
    assert run_pyw._card(["Configuration error", "view"]) == (1, 1)
    assert canvases(sent) == [(1920, 462)]


def test_a_model_written_as_a_number_reaches_its_glass(run_pyw, sent, monkeypatch, tmp_path):
    written(monkeypatch, tmp_path,
            '{"panels": [{"backend": "turzx-usb", "model": 9.2, "view": "sessions"}]}')
    run_pyw._card(["Panel stopped"])
    assert canvases(sent) == [(1920, 462)]


@pytest.mark.parametrize("wrong", [{"model": "9.2in"}, {"model": ["9.2"]}, {"model": True},
                                   {"model": None}, {}])
def test_a_wrong_model_does_not_cost_its_glass_the_card(wrong, run_pyw, sent, monkeypatch,
                                                        tmp_path):
    """The glass no other entry names gets the card, mounted as the entry says; the one
    that is named keeps its own and is not drawn twice."""
    wide = dict({"backend": "turzx-usb", "view": "sessions", "rotate": 180}, **wrong)
    written(monkeypatch, tmp_path, json.dumps({"panels": [DESK[0], wide]}))
    assert run_pyw._card(["Configuration error"]) == (2, 2)
    assert sorted((e[3], e[2]) for e in sent) == [((1280, 720), 0), ((1920, 462), 180)]


def test_a_wrong_model_on_its_own_reaches_every_glass(run_pyw, sent, monkeypatch, tmp_path):
    written(monkeypatch, tmp_path,
            '{"panels": [{"backend": "turzx-usb", "model": "9.2in"}]}')
    run_pyw._card(["Configuration error"])
    assert canvases(sent) == [(1280, 720), (1920, 462)]


def test_a_wrong_model_at_a_port_is_looked_for_at_that_port(run_pyw, sent, monkeypatch,
                                                            tmp_path):
    """A second glass of a model another entry names, and the guess goes first."""
    written(monkeypatch, tmp_path, json.dumps({"panels": [
        DESK[0], {"backend": "turzx-usb", "model": "5.2in", "port_path": "7"}]}))
    run_pyw._card(["Configuration error"])
    assert [e[1] for e in sent] == [{"model": "5.2", "port_path": "7"},
                                    {"model": "9.2", "port_path": "7"},
                                    {"port_path": "5"}]


def test_an_unquoted_port_is_still_dropped(run_pyw, sent, monkeypatch, tmp_path):
    written(monkeypatch, tmp_path, '{"panels": [{"backend": "ax206", "port_path": 3.4}]}')
    run_pyw._card(["Panel stopped"])
    assert sent[0][1] == {}


def test_a_broken_file_still_reaches_every_glass(run_pyw, sent, monkeypatch, tmp_path):
    """Nothing survives of a file that does not parse, so the card goes to everything a
    driver can be — and a driver with two models is two things."""
    written(monkeypatch, tmp_path, "{ this is not JSON")
    drawn, total = run_pyw._card(["Configuration error"])
    assert drawn == total
    assert (1920, 462) in canvases(sent) and (1280, 720) in canvases(sent)


@pytest.mark.parametrize("canvas", [(480, 320), (1280, 720), (1920, 462)])
def test_there_is_a_card_for_every_canvas(canvas):
    frame = views.card(canvas, ["Configuration error", "a long explanation " * 30, "path"])
    assert frame.image.size == canvas
    assert len(frame.image.getcolors(1 << 20)) > 1, "something is drawn"
