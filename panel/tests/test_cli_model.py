"""`--model` names a model, or it is an error: never a flag that does nothing."""
import pytest

from panel import __main__ as M, config as C


@pytest.fixture
def opened(monkeypatch):
    """What the command line would have opened."""
    seen = []
    monkeypatch.setattr(M.C, "load", lambda *a, **k: C.Config({"panels": [
        {"backend": "ax206", "port_path": "3.4"}]}))

    def open_panel(spec, opts):
        seen.append((spec.backend, spec.selector))
        raise OSError("no hardware in a test")
    monkeypatch.setattr(M.device, "open_panel", open_panel)
    return seen


@pytest.mark.parametrize("argv", [["--probe", "--model", "9.2"],
                                  ["--identify", "ax206#0", "--model", "9.2"],
                                  ["--probe", "--backend", "ax206", "--model", "9.2"]])
def test_a_driver_of_one_model_refuses_the_flag(argv, opened, capsys):
    assert M.main(argv) == 3
    assert opened == [], "and opens no other screen instead"
    assert "--model 9.2 means nothing to ax206" in capsys.readouterr().err


@pytest.mark.parametrize("argv,selector", [
    (["--probe", "--backend", "turzx-usb", "--model", "9.2"], {"model": "9.2"}),
    (["--identify", "turzx-usb#1", "--model", "9.2"], {"index": 1, "model": "9.2"})])
def test_a_driver_of_several_models_takes_it(argv, selector, opened):
    M.main(argv)
    assert opened == [("turzx-usb", selector)]


def test_without_the_flag_the_configured_screen_is_the_one(opened):
    M.main(["--probe"])
    assert opened == [("ax206", {"port_path": "3.4"})]
