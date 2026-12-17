import json

import pytest

from scanui import profiles


@pytest.fixture(autouse=True)
def tmp_store(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles, "PATH", tmp_path / "profiles.json")


def test_defaults_have_exactly_one_button_profile():
    ps = profiles.load()
    assert sum(p.button for p in ps) == 1
    assert ps[0].button


def test_old_file_without_button_field_loads():
    profiles.PATH.write_text(json.dumps([
        {"name": "A", "output_dir": "~/a", "duplex": True, "resolution": 300},
        {"name": "B", "output_dir": "~/b", "duplex": False, "resolution": 150},
    ]))
    ps = profiles.load()
    assert [p.name for p in ps] == ["A", "B"]
    assert [p.button for p in ps] == [True, False]


def test_unknown_keys_are_ignored():
    profiles.PATH.write_text(json.dumps([{"name": "A", "colour": "red"}]))
    assert profiles.load()[0].name == "A"


def test_only_the_first_marked_profile_keeps_the_button():
    ps = [profiles.Profile(name="A", button=True), profiles.Profile(name="B", button=True)]
    profiles.save(ps)
    assert [p.button for p in profiles.load()] == [True, False]


def test_invalid_resolution_falls_back_to_300():
    profiles.save([profiles.Profile(name="A", resolution=1200)])
    assert profiles.load()[0].resolution == 300


@pytest.mark.parametrize("dpi", profiles.RESOLUTION_CHOICES)
def test_valid_resolutions_survive(dpi):
    profiles.save([profiles.Profile(name="A", resolution=dpi)])
    assert profiles.load()[0].resolution == dpi


def test_corrupt_file_gives_defaults():
    profiles.PATH.write_text("{not json")
    assert [p.name for p in profiles.load()] == [p.name for p in profiles.DEFAULT_PROFILES]
