from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from reamix.bridge import Bridge, BridgeCommandError, BridgeTimeout


class FakeReaper(threading.Thread):
    """Minimal simulator of the Lua bridge queue consumer."""

    def __init__(self, ipc_dir: Path, *, fail_cmd: str | None = None, delay: float = 0.0):
        super().__init__(daemon=True)
        self.ipc = ipc_dir
        self.fail_cmd = fail_cmd
        self.delay = delay
        self.stop_event = threading.Event()
        self.seen: list[dict] = []

    def run(self) -> None:
        while not self.stop_event.is_set():
            files = sorted((self.ipc / "queue").glob("*.json"))
            for path in files:
                req = json.loads(path.read_text(encoding="utf-8"))
                self.seen.append(req)
                path.unlink()
                if self.delay:
                    time.sleep(self.delay)
                if req["cmd"] == self.fail_cmd:
                    resp = {"id": req["id"], "ok": False, "error": "simulated failure"}
                else:
                    resp = {"id": req["id"], "ok": True, "result": {"echo": req["cmd"], "args": req.get("args", {})}}
                tmp = self.ipc / "tmp" / f"resp-{req['id']}.tmp"
                tmp.write_text(json.dumps(resp), encoding="utf-8")
                (self.ipc / "responses" / f"{req['id']}.json").write_text(tmp.read_text(encoding="utf-8"), encoding="utf-8")
                tmp.unlink()
            time.sleep(0.005)


def test_call_roundtrip_and_order(tmp_path) -> None:
    ipc = tmp_path / "ipc"
    bridge = Bridge(ipc_dir=ipc, timeout=3.0)
    fake = FakeReaper(ipc)
    fake.start()
    try:
        r1 = bridge.call("ping", {"x": 1})
        r2 = bridge.call("project.info")
        r3 = bridge.call("tracks.set", {"track": 1, "mute": True, "name": "Тест"})
    finally:
        fake.stop_event.set()
        fake.join(timeout=1)
    assert r1 == {"echo": "ping", "args": {"x": 1}}
    assert r2["echo"] == "project.info"
    assert r3["args"]["name"] == "Тест"
    assert [s["cmd"] for s in fake.seen] == ["ping", "project.info", "tracks.set"]
    # responses consumed
    assert list((ipc / "responses").glob("*.json")) == []
    assert list((ipc / "queue").glob("*.json")) == []


def test_command_error_raised(tmp_path) -> None:
    ipc = tmp_path / "ipc"
    bridge = Bridge(ipc_dir=ipc, timeout=3.0)
    fake = FakeReaper(ipc, fail_cmd="boom")
    fake.start()
    try:
        with pytest.raises(BridgeCommandError, match="simulated failure") as ei:
            bridge.call("boom", {})
        assert ei.value.cmd == "boom"
    finally:
        fake.stop_event.set()
        fake.join(timeout=1)


def test_timeout_without_responder(tmp_path) -> None:
    ipc = tmp_path / "ipc"
    bridge = Bridge(ipc_dir=ipc, timeout=0.25)
    with pytest.raises(BridgeTimeout, match="heartbeat is missing"):
        bridge.call("ping", {})
    # command is still in queue (it may be picked up later by a real bridge)
    assert len(list((ipc / "queue").glob("*.json"))) == 1
    assert bridge.is_alive() is False


def test_heartbeat_alive(tmp_path) -> None:
    ipc = tmp_path / "ipc"
    bridge = Bridge(ipc_dir=ipc, timeout=0.25)
    bridge.heartbeat_path.write_text(str(int(time.time())), encoding="utf-8")
    assert bridge.is_alive(max_age=5.0)
    assert bridge.bridge_heartbeat_age() is not None
