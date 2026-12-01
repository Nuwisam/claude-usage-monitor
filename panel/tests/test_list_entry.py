"""The line `--list` prints is a line panel.json takes."""
import json

import pytest

from panel import __main__ as M, config as C
from panel.drivers import turzx_usb


class Target:
    backend = "turzx-usb"
    port_path = "3.2"


@pytest.mark.parametrize("model", turzx_usb.models())
def test_a_printed_entry_validates_as_pasted(model):
    entry = json.loads(M._entry_line(Target(), model))
    assert C.Config({"stream_token": "t", "stream_url": "https://x/api/stream",
                     "account_1": {"key": "u:o"}, "panels": [entry]}).validate() == []


def test_a_glass_the_default_view_draws_names_no_view():
    assert "view" not in json.loads(M._entry_line(Target(), "5.2"))


def test_a_driver_of_one_model_names_neither():
    class One(Target):
        backend = "ax206"
    assert json.loads(M._entry_line(One(), None)) == {"backend": "ax206",
                                                      "port_path": "3.2"}


def test_a_model_nobody_knows_is_still_printed():
    assert json.loads(M._entry_line(Target(), "00ff"))["model"] == "00ff"
