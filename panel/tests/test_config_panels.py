"""The `panels` list: migration from the old single-screen shape, and validation.

The rule the whole file is about: validate() APPENDS problems and never raises.
Under pythonw there is no console, so an exception here becomes a traceback
nobody sees plus a task that restarts every minute - which is exactly what the
older single-screen version did before its numeric checks were tamed.
"""
import pytest

from panel import config as C


def base(**over):
    data = {"stream_token": "t", "stream_url": "https://x/api/stream",
            "account_1": {"key": "u:o"}}
    data.update(over)
    return C.Config(data)


def problems(**over):
    return base(**over).validate()


# --- migration --------------------------------------------------------------


def test_old_shape_becomes_one_panel():
    cfg = base(device={"port_path": "3.4"}, brightness=6)
    spec, = cfg.panels
    assert spec.backend == "ax206"
    assert spec.selector == {"port_path": "3.4"}
    assert spec.brightness == 6
    assert [p for p in cfg.validate() if "panels" in p] == []


def test_old_shape_without_a_device_still_yields_a_panel():
    """One module, no selector - the case the client shipped with."""
    spec, = base().panels
    assert spec.backend == "ax206" and spec.selector == {}


def test_migration_happens_in_the_constructor():
    """Not in validate(): run.pyw's error card and the tests build a Config and
    never validate it, and `panels` has to exist for them too."""
    assert C.Config({}).panels


def test_a_stray_backend_inside_device_cannot_flip_the_driver():
    spec, = base(device={"backend": "turing-a", "port_path": "3.4"}).panels
    assert spec.backend == "ax206"


def test_two_screens_told_apart_by_model_alone_have_two_tags():
    cfg = base(panels=[{"backend": "turzx-usb"},
                       {"backend": "turzx-usb", "model": "9.2", "view": "sessions"}])
    assert cfg.validate() == []
    assert [s.tag for s in cfg.panels] == ["turzx-usb", "turzx-usb 9.2"]


def test_a_port_says_more_than_a_model():
    spec, = base(panels=[{"backend": "turzx-usb", "model": "9.2", "view": "sessions",
                          "port_path": "3.2"}]).panels
    assert spec.tag == "turzx-usb 3.2"


def test_device_and_panels_together_is_an_error():
    """Never merged, never one-wins: both were written by someone who meant
    something, and picking would be guessing."""
    ps = problems(device={"port_path": "3.4"},
                  panels=[{"backend": "ax206", "port_path": "3.4"}])
    assert any("device" in p and "panels" in p for p in ps)


def test_legacy_location_survives_migration():
    ps = problems(device={"location": "Port_#0004.Hub_#0005"})
    assert any("location" in p and "port_path" in p for p in ps)


def test_legacy_location_inside_a_panel_entry_too():
    ps = problems(panels=[{"backend": "ax206", "location": "Port_#0004.Hub_#0005"}])
    assert any("location" in p for p in ps)


# --- validation -------------------------------------------------------------


def test_unknown_backend_lists_the_known_ones():
    ps = problems(panels=[{"backend": "turing-z"}])
    assert any("turing-z" in p and "ax206" in p for p in ps)


def test_empty_list_is_an_error():
    assert any("panel" in p for p in problems(panels=[]))


def test_panels_must_be_a_list():
    assert any("list" in p for p in problems(panels={"backend": "ax206"}))


def test_unknown_selector_key_is_rejected():
    """It used to match nothing and fall through to "the only device there is",
    so a typo quietly aimed the client at whatever was plugged in."""
    ps = problems(panels=[{"backend": "ax206", "prot_path": "3.4"}])
    assert any("prot_path" in p and "port_path" in p for p in ps)


def test_two_entries_for_one_device_are_rejected():
    ps = problems(panels=[{"backend": "ax206", "port_path": "3.4"},
                          {"backend": "ax206", "port_path": "3.4"}])
    assert any("the same device" in p for p in ps)


def test_two_entries_without_selectors_are_not_flagged():
    """Two different drivers, each with a single device - the normal two-screen
    desk. Only an identical selector means a collision."""
    ps = problems(panels=[{"backend": "ax206"}, {"backend": "ax206", "index": 1}])
    assert not any("the same device" in p for p in ps)


@pytest.mark.parametrize("value", ["bright", None, float("inf"), float("nan"), 9])
def test_bad_brightness_is_a_problem_not_an_exception(value):
    ps = problems(panels=[{"backend": "ax206", "port_path": "3.4",
                           "brightness": value}])
    if value is None:
        assert not any("brightness" in p for p in ps)     # omitted = driver default
    else:
        assert any("brightness" in p for p in ps)


def test_top_level_brightness_with_panels_is_an_error():
    """The scales are not comparable: 5 is mid-range on one screen and nearly
    dark on another, so a single top-level number cannot mean both."""
    ps = problems(brightness=5, panels=[{"backend": "ax206"}])
    assert any("per panel" in p for p in ps)


def test_top_level_brightness_still_checked_in_the_old_shape():
    assert any("brightness" in p for p in problems(brightness=9))


# --- orientation ------------------------------------------------------------


def test_a_half_turn_reaches_the_spec_and_not_the_selector():
    """The trap: any key not explicitly excluded becomes a selector, where
    select() ignores it silently and the panel is picked by something else."""
    spec, = base(panels=[{"backend": "ax206", "port_path": "3.4",
                          "rotate": 180}]).panels
    assert spec.rotate == 180
    assert spec.selector == {"port_path": "3.4"}


def test_rotate_is_not_an_unknown_key():
    ps = problems(panels=[{"backend": "ax206", "port_path": "3.4", "rotate": 180}])
    assert not any("unknown keys" in p for p in ps)


def test_an_omitted_angle_means_the_ordinary_mounting():
    spec, = base(panels=[{"backend": "ax206"}]).panels
    assert spec.rotate == 0


def test_a_quarter_turn_says_why_not():
    """Not "invalid value": someone asking for 90 wants a portrait screen, and the
    answer is that the layout does not exist, not that they mistyped."""
    ps = problems(panels=[{"backend": "turing-rev-a", "rotate": 90}])
    assert any("rotate" in p and "portrait" in p for p in ps)


@pytest.mark.parametrize("value", ["upside-down", float("nan"), True])
def test_a_nonsense_angle_is_a_problem_not_an_exception(value):
    ps = problems(panels=[{"backend": "ax206", "rotate": value}])
    assert any("rotate" in p for p in ps)


def test_two_entries_differing_only_by_the_angle_are_still_one_device():
    """Orientation is not identity: pointing two entries at one screen and turning
    one of them would mean the screen flips with every tick."""
    ps = problems(panels=[{"backend": "ax206", "port_path": "3.4"},
                          {"backend": "ax206", "port_path": "3.4",
                           "rotate": 180}])
    assert any("the same device" in p for p in ps)


def test_broken_width_does_not_break_panel_validation():
    """The canvas is validated further down; asking a driver for its capabilities
    must not be the place that trips over "480"."""
    ps = problems(width="wide", panels=[{"backend": "ax206", "brightness": 5}])
    assert any("width" in p for p in ps)


# --- the canvas each screen asks for ----------------------------------------


def test_screens_of_two_sizes_are_both_accepted():
    """The point of the whole per-canvas change: a 480x320 screen next to a 1280x720
    one is a valid desk, not a configuration error."""
    ps = problems(panels=[{"backend": "ax206", "port_path": "3.4"},
                          {"backend": "turzx-usb", "port_path": "5"}])
    assert [p for p in ps if "canvas" in p] == []


def test_a_screen_asking_for_a_canvas_nobody_draws_is_a_problem():
    """A driver names its own canvas. If nothing can draw that size the client would
    otherwise render a frame of the wrong shape and every screen would report success."""
    from panel import drivers, render

    assert tuple(drivers.get("ax206").caps_for((800, 480)).canvas) == (800, 480), \
        "the AX206 takes the canvas it is given, which is what makes this reachable"
    assert (800, 480) not in render.LAYOUTS

    ps = problems(width=800, height=480, panels=[{"backend": "ax206"}])
    assert any("800x480" in p and "canvas" in p for p in ps)


# --- views and models --------------------------------------------------------

WIDE = {"backend": "turzx-usb", "model": "9.2", "view": "sessions"}


def test_a_screen_of_tiles_next_to_a_screen_of_bands_is_a_valid_desk():
    assert problems(panels=[{"backend": "turzx-usb", "port_path": "5"}, WIDE]) == []


def test_view_defaults_to_the_bands():
    assert [p.view for p in base(panels=[{"backend": "ax206"}, WIDE]).panels] == [
        "bands", "sessions"]


def test_the_bands_are_not_drawn_on_the_tiles_canvas():
    ps = problems(panels=[{"backend": "turzx-usb", "model": "9.2"}])
    assert any("1920x462" in p and "'bands'" in p for p in ps)


def test_the_tiles_are_not_drawn_on_a_bands_canvas():
    ps = problems(panels=[{"backend": "ax206", "view": "sessions"}])
    assert any("480x320" in p and "'sessions'" in p and "1920x462" in p for p in ps)


def test_an_unknown_view_is_named():
    ps = problems(panels=[{"backend": "ax206", "view": "tiles"}])
    assert any("view='tiles'" in p for p in ps)


def test_an_unknown_model_is_one_sentence_and_not_an_exception():
    ps = problems(panels=[dict(WIDE, model="8.8")])
    assert any("8.8" in p and "9.2" in p for p in ps)


@pytest.mark.parametrize("model", [[], {}, True, "", float("nan")])
def test_a_nonsense_model_never_raises(model):
    assert problems(panels=[dict(WIDE, model=model)])


def test_a_model_is_refused_by_a_driver_that_has_only_one():
    ps = problems(panels=[{"backend": "ax206", "model": "9.2"}])
    assert any("unknown keys model" in p for p in ps)


def test_the_default_model_spelled_out_is_the_same_device():
    """Otherwise two entries would fight over one screen with nothing pointing at it."""
    ps = problems(panels=[{"backend": "turzx-usb", "port_path": "5"},
                          {"backend": "turzx-usb", "port_path": "5", "model": "5.2"}])
    assert any("points at the same device" in p for p in ps)


def test_two_models_on_the_same_port_are_two_devices():
    ps = problems(panels=[{"backend": "turzx-usb", "port_path": "5"},
                          dict(WIDE, port_path="5")])
    assert [p for p in ps if "same device" in p] == []


# --- the sessions section ----------------------------------------------------


def test_no_section_means_the_defaults():
    cfg = base(panels=[WIDE])
    assert cfg.sessions == C.DEFAULTS["sessions"] and cfg.validate() == []


def test_a_partial_section_keeps_the_other_defaults():
    """`dict.update` would have replaced the whole section with the file's one key."""
    cfg = base(panels=[WIDE], sessions={"seconds": False})
    assert cfg.sessions["seconds"] is False
    assert cfg.sessions["agent_stale_min"] == C.DEFAULTS["sessions"]["agent_stale_min"]
    assert cfg.validate() == []


def test_two_configs_do_not_share_the_default_section():
    a, b = base(panels=[WIDE]), base(panels=[WIDE])
    a.sessions["seconds"] = "poisoned"
    assert b.sessions["seconds"] is True
    assert C.DEFAULTS["sessions"]["seconds"] is True


def test_validation_does_not_write_into_the_defaults():
    base(panels=[WIDE], sessions={"min_age_sec": 7}).validate()
    assert C.DEFAULTS["sessions"]["min_age_sec"] == 3


@pytest.mark.parametrize("section", [[], "yes", 5, None, True])
def test_a_section_of_the_wrong_type_is_a_problem_and_builds_anyway(section):
    """The error card builds a Config out of a file nobody validated."""
    cfg = base(panels=[WIDE], sessions=section)
    assert any("sessions must be an object" in p for p in cfg.validate())


def test_an_unknown_key_inside_the_section_is_named():
    ps = problems(panels=[WIDE], sessions={"second": True})
    assert any("second" in p and "agent_stale_min" in p for p in ps)


@pytest.mark.parametrize("section,word", [
    ({"seconds": "false"}, "true or false"),
    ({"history_descriptions": 1}, "true or false"),
    ({"short_commands": "yes"}, "true or false"),
    ({"short_paths": None}, "true or false"),
    ({"agent_stale_min": "soon"}, "must be a number"),
    ({"agent_stale_min": 0}, ">= 1"),
    ({"agent_stale_min": True}, "must be a number"),
    ({"min_age_sec": -1}, ">= 0"),
    ({"context_warn_tokens": -1}, ">= 0"),
    ({"context_warn_tokens": "800k"}, "must be a number"),
    ({"min_age_sec": float("inf")}, "finite"),
    ({"min_age_sec": None}, "must be a number"),
    ({"model_warn": None}, "must be an object"),
    ({"model_warn": ["fable"]}, "must be an object"),
    ({"model_warn": {"*": ["fable"]}}, "must be an object"),
    ({"model_warn": {"": {}}}, "not a permission mode"),
    ({"model_warn": {" auto": {}}}, "not a permission mode"),
    ({"model_warn": {"*": {"effort": "high"}}}, "unknown keys"),
    ({"model_warn": {"*": {"effort_above": "ultra"}}}, "only low"),
    ({"model_warn": {"*": {"effort_above": None}}}, "only low"),
    ({"model_warn": {"*": {"effort_above": "Medium"}}}, "only low"),
    ({"model_warn": {"*": {"models": "fable"}}}, "list of model names"),
    ({"model_warn": {"*": {"models": None}}}, "list of model names"),
    ({"model_warn": {"*": {"models": ["fable", " "]}}}, "list of model names"),
    ({"model_warn": {"*": {"models": [5]}}}, "list of model names"),
    ({"model_warn": {"*": {"models": ["claude-fable-5-2"]}}}, "the family"),
    ({"model_warn": {"*": {"models": ["fable5"]}}}, "the family"),
])
def test_bad_values_inside_the_section(section, word):
    ps = problems(panels=[WIDE], sessions=section)
    assert any(p.startswith("sessions.") and word in p for p in ps), ps


def test_zero_age_is_allowed():
    assert problems(panels=[WIDE], sessions={"min_age_sec": 0}) == []


@pytest.mark.parametrize("rules", [None, True, 5, "fable", ["fable"]])
def test_warning_rules_of_the_wrong_type_build_anyway(rules):
    """The nested copy in __init__ must not be where such a file falls over."""
    cfg = base(panels=[WIDE], sessions={"model_warn": rules})
    assert any(p.startswith("sessions.model_warn") for p in cfg.validate())


def test_the_warning_rules_are_stored_ready_to_use():
    cfg = base(panels=[WIDE], sessions={"model_warn": {
        "*": {"effort_above": "medium", "models": [" Fable "]}, "plan": {},
        "someNewMode": {"models": []}}})
    want = {"*": {"effort_above": "medium", "models": ("fable",)},
            "plan": {"models": ()}, "someNewMode": {"models": ()}}
    assert cfg.validate() == [] and cfg.sessions["model_warn"] == want
    assert cfg.validate() == [] and cfg.sessions["model_warn"] == want, "twice is once"


def test_the_warning_rules_are_not_shared_with_the_defaults():
    a = base(panels=[WIDE])
    a.sessions["model_warn"]["*"] = {"effort_above": "low", "models": ()}
    assert C.DEFAULTS["sessions"]["model_warn"] == {}
    assert base(panels=[WIDE]).sessions["model_warn"] == {}
    written = {"*": {"models": ["fable"]}}
    base(panels=[WIDE], sessions={"model_warn": written}).validate()
    assert written == {"*": {"models": ["fable"]}}, "the file's own dict is not rewritten"


def test_a_section_without_a_screen_of_tiles_does_nothing_and_is_fine():
    assert problems(panels=[{"backend": "ax206"}], sessions={"seconds": False}) == []


def test_the_example_is_a_configuration_that_validates():
    import json
    data = json.loads(C.example())
    data["account_1"]["key"], data["account_2"]["key"] = "a:b", "c:d"
    assert C.Config(data).validate() == []


def test_a_driver_with_its_own_geometry_is_not_measured_against_the_configured_canvas():
    """A screen with a fixed size is drawn at that size. Before per-canvas rendering
    this pair could only have been a mismatch."""
    ps = problems(width=480, height=320,
                  panels=[{"backend": "turzx-usb", "port_path": "5"}])
    assert [p for p in ps if "canvas" in p] == []
