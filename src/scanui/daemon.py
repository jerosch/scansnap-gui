"""scansnap-daemon: the scanner's host, as ScanSnap Home would be.

Runs under this machine's own host_id and follows the panel:

  * Every GET_HW_STATUS reply carries the host_id SELECTED on the panel
    (offset +0x20 of the status block). Another host selected: stay quiet --
    no registration attempts (claims keep the panel on "Processing..."), and
    the scan button is that host's.
  * Our host selected and not yet bound: bind like ScanSnap Home does,
    claim -> session -> conn_user write -> register(0) -> op 0x30. If we own
    no profile (ScanSnap Home deletes ours whenever it connects -- a profile
    write replaces every host's profiles, panelbeater#27), the write
    re-creates one; without it the panel never gets past "waiting for
    connection".
  * Our host missing from the host list: re-enrol, so it can be selected.
  * Scan button on the panel -> scan with the profile marked for the button
    in the GUI's profiles.json.

A local control socket lets the GUI read the state and start scans; it is a
Unix socket in $XDG_RUNTIME_DIR, one JSON request and one JSON reply per
connection:

    {"cmd": "status", "since": <log seq>}  -> state + new log lines
    {"cmd": "scan", "profile": {...}}       -> starts a scan with that profile

Keep-alive: UDP 52217 every 11 s. Status: one persistent TCP 53218 channel,
GET_HW_STATUS every 1.2 s; button = status byte 4 bit 0.
"""
from __future__ import annotations

import collections
import copy
import datetime
import json
import os
import socket
import socketserver
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

from panelbeater import output
from panelbeater.config import Config
from panelbeater.protocol import (
    INTENT_CLAIM,
    OP_REGISTER,
    OP_SCSI,
    OP_UNREGISTER,
    PORT_CONTROL,
    PORT_DISCOVER,
    PORT_REQUEST,
    discover,
    frame,
    local_ip_and_mac,
    parse_frame,
    registration_payload,
    signed,
    tcp_request,
)
from panelbeater.scanning import scan_to_dir
from panelbeater.session import Session

from . import profiles as profile_store
from .daemon_path import socket_path

OP_READY = 0x30
POLL = 1.2           # status poll interval, seconds
BIND_RETRY = 10.0    # wait between failed binds
LIST_CHECK = 60.0    # how often to check that we are still in the host list
RESOLUTIONS = tuple(profile_store.RESOLUTION_CHOICES)
SWITCHING = "ff" * 8  # status block value while the panel changes host


# ScanSnap Home's "Scan to Folder" profile as captured from the scanner; the
# panel takes its scan choices from here. Ids and owner are filled in.
PROFILE_TEMPLATE = {
    "classification_type": 1,
    "color_id": 1,
    "disp_order": 1,
    "feed": "normal",
    "feed_select": ["normal", "continuous", "manual"],
    "host_address": "",
    "icon_id": 7,
    "operate_limit": 0,
    "prof_desc": "Native Linux scanning (scansnap-gui)",
    "prof_id": "",
    "prof_name": "Linux Scan",
    "prof_revision": 0,
    "prof_type": 0,
    "scan_info": [{
        "color_mode": "auto",
        "color_mode_select": ["auto", "color", "gray", "monochrome"],
        "doc_type": "document",
        "paper_handling": "both",
        "paper_handling_select": ["both", "single"],
        "resolution": "auto",
        "resolution_select": ["auto", "normal", "fine", "superfine", "excellent"],
        "service_name": "",
    }],
    "scan_limit": 0,
    "sdk_prof": 0,
    "use_default": False,
    "user_id": "",
    "user_name": "",
}


class Daemon:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.host = cfg.get("scanner") or ""
        if self.host in ("", "auto"):
            found = discover(timeout=3.0)
            if not found:
                raise SystemExit("no scanner found on the network; set `scanner` in the config")
            self.host = found[0]
        self.my_id = cfg.get("panel_host_id") or cfg.host_id
        self.host_id = bytes.fromhex(self.my_id)
        self.my_name = cfg.get("host_name") or socket.gethostname()
        self.ip, self.mac, _ = local_ip_and_mac(self.host)
        off = datetime.datetime.now().astimezone().utcoffset()
        self.tz = struct.pack(">i", -int(off.total_seconds()))
        self.unreg_payload = self.mac + b"\x00" * 5 + b"\x01" + b"\x00" * 4

        self.stop = threading.Event()
        self.scan_lock = threading.Lock()
        self.lock = threading.Lock()
        self.logbuf: collections.deque = collections.deque(maxlen=500)
        self.seq = 0
        self.names: dict[str, str] = {}
        self.state = {
            "running": True,
            "scanner": self.host,
            "host_id": self.my_id,
            "host_name": self.my_name,
            "selected": None,
            "selected_name": None,
            "ours": False,
            "bound": False,
            "scanning": False,
            "paper": None,
            "asleep": None,
            "connected": False,
            "last_file": None,
            "last_error": None,
        }
        self.log(f"scanner {self.host}; this host {self.ip} {self.mac.hex()} "
                 f"id={self.my_id} name={self.my_name}")

    # ---- small helpers ------------------------------------------------------
    def log(self, *a) -> None:
        text = " ".join(str(x) for x in a)
        line = f"[{time.strftime('%H:%M:%S')}] {text}"
        print(line, flush=True)
        with self.lock:
            self.seq += 1
            self.logbuf.append((self.seq, line))

    def set(self, **kw) -> None:
        with self.lock:
            self.state.update(kw)

    def _status(self, reply) -> int | None:
        p = parse_frame(reply)
        return signed(p[0]) if p else None

    def reg(self, intent: int = 0) -> int | None:
        p = bytearray(registration_payload(self.ip, self.mac, self.host_id, intent=intent))
        p[0x64:0x68] = self.tz  # -(UTC offset), as ScanSnap Home sends it
        return self._status(tcp_request(self.host, PORT_REQUEST, OP_REGISTER, bytes(p)))

    def unreg(self) -> int | None:
        return self._status(tcp_request(self.host, PORT_REQUEST, OP_UNREGISTER,
                                        self.unreg_payload))

    def read_doc(self) -> dict:
        return Session(self.host, self.my_id).host_list() or {}

    def remember_names(self, doc: dict) -> None:
        for u in doc.get("conn_user", {}).get("users", []):
            if u.get("host_id"):
                self.names[u["host_id"]] = u.get("name") or u["host_id"]

    def our_profiles(self, doc: dict) -> list:
        return [p for p in doc.get("profiles", [])
                if p.get("prof_id") == self.cfg.get("prof_id")
                or p.get("user_name") == self.my_name]

    def new_profile(self) -> dict:
        p = copy.deepcopy(PROFILE_TEMPLATE)
        p.update(prof_id=self.cfg.get("prof_id"), user_id=self.cfg.get("user_id"),
                 user_name=self.my_name, host_address=self.ip)
        return p

    def write_under_claim(self, doc: dict) -> int:
        if self.reg(INTENT_CLAIM) != 0:
            raise RuntimeError("claim refused")
        try:
            s = Session(self.host, self.my_id)
            s.open_session(self.cfg.get("user_id"))
            return s.write_host_list(doc)
        finally:
            self.unreg()

    # ---- host list / binding --------------------------------------------------
    def ensure_enrolled(self) -> None:
        doc = self.read_doc()
        self.remember_names(doc)
        users = doc.get("conn_user", {}).get("users", [])
        if any(u.get("host_id") == self.my_id for u in users):
            return
        self.log(f"not in the host list ({[u.get('name') for u in users]}); re-enrolling")
        doc.setdefault("conn_user", {})["users"] = users + [{
            "app_ver": 1, "color_id": 4, "host_id": self.my_id, "icon_id": 1,
            "name": self.my_name, "prof_stat": 1, "scloud_user": ""}]
        # Profiles go back as read: the selected host's. Others' are lost
        # either way -- a write always replaces the whole list (#27).
        st = self.write_under_claim(doc)
        self.log(f"  enrol write {st}; choose '{self.my_name}' on the scanner's panel")

    def bind(self) -> None:
        doc = self.read_doc()
        self.remember_names(doc)
        if doc.get("conn_user", {}).get("select", {}).get("id") != self.my_id:
            raise RuntimeError("panel no longer points at us")
        mine = self.our_profiles(doc)
        if not mine:
            self.log("  no profile for this host (ScanSnap Home removes it when it "
                     "connects); creating 'Linux Scan'")
            doc["profiles"] = doc.get("profiles", []) + [self.new_profile()]
        else:
            for p in mine:
                p["host_address"] = self.ip
        st = self.write_under_claim(doc)
        if st != 0:
            raise RuntimeError(f"conn_user write {st}")
        r0 = self.reg(0)
        if r0 != 0:
            raise RuntimeError(f"register(0) {r0}")
        tcp_request(self.host, PORT_REQUEST, OP_READY, self.mac + b"\x00" * 10)
        self.log("bound: the panel is connected to this host")

    # ---- scanning -------------------------------------------------------------
    def button_profile(self) -> profile_store.Profile:
        profs = profile_store.load()
        for p in profs:
            if p.button:
                return p
        return profs[0]

    def start_scan(self, prof: profile_store.Profile, why: str) -> str | None:
        """Start a scan in the background. Returns an error text or None."""
        st = self.state
        if not st["ours"]:
            name = st["selected_name"] or st["selected"] or "another host"
            return f"the scanner's panel is set to {name}; choose {self.my_name} there"
        if not st["bound"]:
            return "not connected to the scanner yet"
        if self.scan_lock.locked():
            return "a scan is already running"
        self.log(f">>> scan ({why}) with profile '{prof.name}'")
        threading.Thread(target=self.do_scan, args=(prof,), daemon=True).start()
        return None

    def do_scan(self, prof: profile_store.Profile) -> None:
        with self.scan_lock:
            self.set(scanning=True, last_error=None)
            res = prof.resolution if prof.resolution in RESOLUTIONS else 300
            cfg = Config({**self.cfg.values, "output_dir": prof.output_dir,
                          "resolution": str(res)})
            work = Path(tempfile.mkdtemp(prefix="scansnap-"))
            try:
                n = scan_to_dir(self.host, self.my_id, str(work / "page"),
                                prof_id=cfg.get("prof_id"), user_id=cfg.get("user_id"),
                                max_sheets=int(cfg.num("max_sheets", 100)),
                                skip_register=True, resolution=res, log=self.log)
                if not n:
                    self.set(last_error="nothing scanned (paper in the hopper?)")
                    self.log("scan produced nothing")
                    return
                pages = sorted(str(p) for p in work.glob("page-*.jpg"))
                if not prof.duplex:
                    fronts = [p for p in pages if int(Path(p).stem.split("-")[-1]) % 2 == 1]
                    self.log(f"  one-sided profile: dropping {len(pages) - len(fronts)} back side(s)")
                    pages = fronts
                final = output.finish(pages, time.strftime("%Y%m%d-%H%M%S"), cfg, log=self.log)
                if final:
                    self.log(f">>> saved: {final}")
                    self.set(last_file=str(final))
            except Exception as exc:  # noqa: BLE001 -- a worker must never die silently
                self.log(f"  scan failed: {exc}")
                self.set(last_error=str(exc))
            finally:
                for p in work.glob("*"):
                    p.unlink(missing_ok=True)
                try:
                    work.rmdir()
                except OSError:
                    pass
                self.set(scanning=False)

    # ---- loops ----------------------------------------------------------------
    def keepalive(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        pkt = (b"ssNR" + b"\x00\x00\x00\x01" + socket.inet_aton(self.ip) + self.mac
               + b"\x00\x00" + b"\x00\x00\x00\xff" + b"\x01\x00\x00\x00"
               + b"\x00\x00\x00\x00")
        sock.settimeout(3.0)
        while not self.stop.is_set():
            try:
                sock.sendto(pkt, (self.host, PORT_DISCOVER))
                sock.recvfrom(1024)
            except OSError:
                pass
            self.stop.wait(11.0)

    def status_request(self) -> bytes:
        cdb = bytes([0xC2, 0, 0, 0, 0, 0, 0, 0, 0x30, 0])
        p = bytearray(48)
        p[0:6] = self.mac
        p[8:12] = socket.inet_aton(self.ip)
        p[16:20] = struct.pack(">I", len(cdb))
        p[20:24] = struct.pack(">I", 0x30)
        p[32:32 + len(cdb)] = cdb
        return frame(OP_SCSI, bytes(p))

    def run(self) -> None:
        threading.Thread(target=self.keepalive, daemon=True).start()
        req = self.status_request()
        selected = None
        was_pressed = False
        next_bind = 0.0
        next_list_check = 0.0
        while not self.stop.is_set():
            try:
                ctl = socket.create_connection((self.host, PORT_CONTROL), timeout=10)
                ctl.settimeout(5)
                try:
                    ctl.recv(4096)  # greeting
                except socket.timeout:
                    pass
                self.log("status channel: connected")
                self.set(connected=True)
                while not self.stop.is_set():
                    ctl.sendall(req)
                    try:
                        reply = ctl.recv(65536)
                    except socket.timeout:
                        raise ConnectionError("status channel timeout")
                    parsed = parse_frame(reply)
                    if not parsed or len(parsed[2]) < 0x48:
                        time.sleep(POLL)
                        continue
                    g = parsed[2][0x18:0x18 + 0x30]
                    sel = g[0x20:0x28].hex()
                    now = time.monotonic()
                    self.set(paper=not (g[3] & 0x80), asleep=bool(g[4] & 0x80))

                    if now >= next_list_check:
                        next_list_check = now + LIST_CHECK
                        try:
                            self.ensure_enrolled()
                        except Exception as exc:  # noqa: BLE001
                            self.log("  host-list check:", exc)

                    if sel == SWITCHING:
                        # the panel reports all-ones while it changes host
                        if selected != SWITCHING:
                            self.log("panel: switching host …")
                            if selected == self.my_id and self.state["bound"]:
                                self.log("  panel switched away; standing by")
                            selected = SWITCHING
                            self.set(selected=sel, selected_name=None, ours=False, bound=False)
                    elif sel != selected:
                        if sel not in self.names:
                            try:
                                self.remember_names(self.read_doc())
                            except Exception:  # noqa: BLE001
                                pass
                        name = self.names.get(sel, sel)
                        self.log(f"panel selection: {name}" + ("  (this host)" if sel == self.my_id else ""))
                        if selected == self.my_id and self.state["bound"]:
                            self.log("  panel switched away; standing by")
                        selected = sel
                        next_bind = 0.0
                        self.set(selected=sel, selected_name=name, ours=sel == self.my_id,
                                 bound=False)

                    if sel == self.my_id and not self.state["bound"] and now >= next_bind \
                            and not self.scan_lock.locked():
                        try:
                            self.bind()
                            self.set(bound=True)
                        except Exception as exc:  # noqa: BLE001
                            self.log("  bind:", exc, f"- retry in {BIND_RETRY:.0f} s")
                            next_bind = now + BIND_RETRY

                    pressed = bool(g[4] & 0x01)
                    if pressed and not was_pressed:
                        if sel == self.my_id and self.state["bound"]:
                            err = self.start_scan(self.button_profile(), "panel button")
                            if err:
                                self.log("  button:", err)
                        else:
                            self.log("button pressed for another host -- ignored")
                    was_pressed = pressed
                    time.sleep(POLL)
            except Exception as exc:  # noqa: BLE001
                self.log("status channel:", exc, "- reconnect in 3 s")
                self.set(bound=False, connected=False)
                self.stop.wait(3.0)

    # ---- control socket -------------------------------------------------------
    def handle(self, req: dict) -> dict:
        cmd = req.get("cmd")
        if cmd == "status":
            since = int(req.get("since", 0))
            with self.lock:
                st = dict(self.state)
                lines = [[s, t] for s, t in self.logbuf if s > since]
                st["seq"] = self.seq
            st["scanning"] = self.scan_lock.locked()
            st["log"] = lines
            st["ok"] = True
            return st
        if cmd == "scan":
            raw = req.get("profile") or {}
            try:
                prof = profile_store.Profile(**{k: v for k, v in raw.items()
                                                if k in profile_store.Profile.__dataclass_fields__})
            except TypeError as exc:
                return {"ok": False, "error": f"bad profile: {exc}"}
            err = self.start_scan(prof, "requested by the GUI")
            return {"ok": err is None, "error": err}
        return {"ok": False, "error": f"unknown command {cmd!r}"}

    def serve_control(self) -> None:
        path = socket_path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        daemon = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                try:
                    line = self.rfile.readline(65536)
                    reply = daemon.handle(json.loads(line or b"{}"))
                except Exception as exc:  # noqa: BLE001
                    reply = {"ok": False, "error": str(exc)}
                self.wfile.write(json.dumps(reply).encode() + b"\n")

        srv = socketserver.ThreadingUnixStreamServer(str(path), Handler)
        os.chmod(path, 0o600)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.log(f"control socket: {path}")


def main() -> None:
    cfg = Config.load()
    try:
        d = Daemon(cfg)
    except OSError as exc:
        sys.exit(f"scansnap-daemon: {exc}")
    d.serve_control()
    try:
        d.run()
    except KeyboardInterrupt:
        d.stop.set()


if __name__ == "__main__":
    main()
