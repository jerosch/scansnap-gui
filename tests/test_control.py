"""Control socket round trip: GUI client <-> daemon handler, no scanner."""
import collections
import os
import shutil
import tempfile
import threading

import pytest

from scanui import client, daemon, profiles


@pytest.fixture
def short_runtime_dir():
    # AF_UNIX paths are limited to ~108 bytes; pytest's tmp_path can be longer.
    base = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    d = tempfile.mkdtemp(prefix="ssg-", dir=base)
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def fake(tmp_path, short_runtime_dir, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", short_runtime_dir)
    monkeypatch.setattr(profiles, "PATH", tmp_path / "profiles.json")
    d = daemon.Daemon.__new__(daemon.Daemon)  # skip network setup
    d.lock = threading.Lock()
    d.scan_lock = threading.Lock()
    d.logbuf = collections.deque(maxlen=50)
    d.seq = 0
    d.my_name = "testhost"
    d.started = []
    d.state = {"running": True, "scanner": "192.0.2.7", "host_id": "ab" * 8,
               "host_name": "testhost", "selected": "ab" * 8, "selected_name": "testhost",
               "ours": True, "bound": True, "scanning": False, "paper": True,
               "asleep": False, "connected": True, "last_file": None, "last_error": None}
    d.do_scan = lambda prof: d.started.append(prof)
    d.serve_control()
    return d


def test_status_round_trip_and_log_paging(fake):
    fake.log("hello")
    st = client.status(0)
    assert st["ok"] and st["ours"] and st["bound"]
    texts = [t for _, t in st["log"]]
    assert any(t.endswith("hello") for t in texts)
    again = client.status(st["seq"])
    assert again["log"] == []


def test_scan_request_starts_a_scan_with_that_profile(fake):
    r = client.scan(profiles.Profile(name="Belege", output_dir="~/x", duplex=False, resolution=600))
    assert r["ok"], r
    for _ in range(50):
        if fake.started:
            break
        threading.Event().wait(0.02)
    p = fake.started[0]
    assert (p.name, p.duplex, p.resolution) == ("Belege", False, 600)


def test_scan_refused_while_the_panel_points_elsewhere(fake):
    fake.state.update(ours=False, selected="cd" * 8, selected_name="WIN-PC")
    r = client.scan(profiles.Profile())
    assert not r["ok"]
    assert "WIN-PC" in r["error"] and "testhost" in r["error"]


def test_scan_refused_while_scanning(fake):
    fake.scan_lock.acquire()
    try:
        r = client.scan(profiles.Profile())
    finally:
        fake.scan_lock.release()
    assert not r["ok"] and "already" in r["error"]


def test_unknown_command(fake):
    r = client.request({"cmd": "dance"})
    assert not r["ok"]


def test_client_reports_daemon_down(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "nothing"))
    with pytest.raises(client.DaemonDown):
        client.status()


def test_button_uses_the_marked_profile(fake):
    profiles.save([profiles.Profile(name="A"), profiles.Profile(name="B", button=True)])
    assert fake.button_profile().name == "B"
