"""Client for the REAPER Karamush Mix Bridge (filesystem JSON queue).

Transport
---------
The REAPER-side Lua script polls ``ipc/queue/*.json`` from a ``reaper.defer``
loop, executes a command and atomically writes ``ipc/responses/<id>.json``.
This module only needs access to the same filesystem directory.

Protocol
--------
request:  {"id": "<safe-id>", "cmd": "tracks.list", "args": {...}}
response: {"id": "<safe-id>", "ok": true, "result": ...}
          {"id": "<safe-id>", "ok": false, "error": "..."}

Track selectors are 1-based numbers, track GUID strings, or ``"master"``.
FX, parameter, item, envelope and send indexes are 0-based (as in the REAPER API).
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Mapping

from .config import config_path, get_configured_ipc_dir

SAFE_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")


class BridgeError(RuntimeError):
    """Base class for bridge errors."""


class BridgeTimeout(BridgeError):
    """The bridge did not answer before the timeout."""


class BridgeCommandError(BridgeError):
    """REAPER's bridge answered with ok=false (the command itself failed)."""

    def __init__(self, message: str, *, cmd: str | None = None, request_id: str | None = None):
        self.cmd = cmd
        self.request_id = request_id
        super().__init__(message)


def _source_repo_root() -> Path | None:
    """Return the repository root when running from an editable/source checkout."""

    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file() and (parent / "src" / "reamix" / "bridge.py").is_file():
            return parent
    return None


def default_root() -> Path:
    """Default bridge root folder (the folder that contains ``ipc/``).

    Resolution: ``REAMIX_ROOT`` env → editable source checkout → current working
    directory.  Use ``REAMIX_ROOT`` when the Lua bridge is installed elsewhere
    (for example, via ReaPack), or set the exact IPC folder with
    ``REAMIX_IPC_DIR`` / ``reamix config set-ipc <path>``.
    """

    env = os.environ.get("REAMIX_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    source = _source_repo_root()
    if source is not None:
        return source
    return Path.cwd().resolve()


def ipc_dir_resolution() -> tuple[Path, str]:
    """Resolve the IPC folder and its source (for diagnostics / ``doctor``)."""

    env = os.environ.get("REAMIX_IPC_DIR")
    if env:
        return Path(env).expanduser().resolve(), "env:REAMIX_IPC_DIR"
    env_root = os.environ.get("REAMIX_ROOT")
    if env_root:
        return (Path(env_root).expanduser().resolve() / "ipc"), "env:REAMIX_ROOT/ipc"
    configured = get_configured_ipc_dir()
    if configured is not None:
        return configured.resolve(), f"config:{config_path()}"
    source = _source_repo_root()
    if source is not None:
        return (source / "ipc"), "source-checkout"
    return (Path.cwd().resolve() / "ipc"), "cwd/ipc"


def default_ipc_dir() -> Path:
    return ipc_dir_resolution()[0]


class Bridge:
    """Synchronous filesystem-queue client.

    Parameters
    ----------
    root:
        Project root folder. Ignored if ``ipc_dir`` is given.
    ipc_dir:
        Directory that contains ``queue/``, ``responses/``, ``tmp/``.
    timeout:
        Default timeout in seconds for a command round trip.
    """

    def __init__(
        self,
        root: str | os.PathLike[str] | None = None,
        *,
        ipc_dir: str | os.PathLike[str] | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.root = Path(root).expanduser().resolve() if root is not None else default_root()
        if ipc_dir is not None:
            self.ipc_dir = Path(ipc_dir).expanduser().resolve()
        elif root is not None:
            self.ipc_dir = self.root / "ipc"
        else:
            self.ipc_dir = default_ipc_dir()
        self.queue_dir = self.ipc_dir / "queue"
        self.responses_dir = self.ipc_dir / "responses"
        self.tmp_dir = self.ipc_dir / "tmp"
        self.heartbeat_path = self.ipc_dir / "bridge.alive"
        self.log_path = self.ipc_dir / "logs" / "bridge.log"
        for d in (self.queue_dir, self.responses_dir, self.tmp_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.timeout = float(timeout)
        self._counter = 0

    # ------------------------------------------------------------------ helpers

    def _new_id(self) -> str:
        self._counter += 1
        ts = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
        ns = time.time_ns() % 1_000_000_000
        return f"{ts}-{ns:09d}-{os.getpid()}-{self._counter:04d}-{uuid.uuid4().hex[:6]}"

    def bridge_heartbeat_age(self) -> float | None:
        """Seconds since the Lua bridge last wrote its heartbeat, or None if missing."""

        try:
            return max(0.0, time.time() - self.heartbeat_path.stat().st_mtime)
        except FileNotFoundError:
            return None

    def is_alive(self, max_age: float = 5.0) -> bool:
        age = self.bridge_heartbeat_age()
        return age is not None and age <= max_age

    def pending_commands(self) -> list[str]:
        return sorted(p.name for p in self.queue_dir.glob("*.json"))

    # -------------------------------------------------------------------- calls

    def call(
        self,
        cmd: str,
        args: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> Any:
        """Send one command and return its ``result``.

        Raises BridgeCommandError if REAPER reports an error, BridgeTimeout if
        no response arrives in time.
        """

        if not isinstance(cmd, str) or not cmd:
            raise ValueError("cmd must be a non-empty string")
        if args is None:
            args = {}
        if not isinstance(args, Mapping):
            raise TypeError("args must be a mapping/None")

        timeout = self.timeout if timeout is None else float(timeout)
        req_id = self._new_id()
        if not set(req_id) <= SAFE_CHARS:
            raise AssertionError("generated unsafe request id")

        payload = {"id": req_id, "cmd": cmd, "args": dict(args)}
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")

        tmp_path = self.tmp_dir / f"req-{req_id}.json.tmp"
        final_path = self.queue_dir / f"{req_id}.json"
        resp_path = self.responses_dir / f"{req_id}.json"

        with open(tmp_path, "wb") as fh:
            fh.write(raw)
        # Atomic publish: the Lua script ignores .tmp files and only lists *.json in queue/.
        os.replace(tmp_path, final_path)

        deadline = time.monotonic() + timeout
        while True:
            if resp_path.exists():
                try:
                    text = resp_path.read_text(encoding="utf-8")
                    response = json.loads(text)
                except (OSError, json.JSONDecodeError):
                    # Lua writes atomically via rename; a transient read error is retried briefly.
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.005)
                    continue
                try:
                    resp_path.unlink()
                except FileNotFoundError:
                    pass
                if response.get("ok"):
                    return response.get("result")
                err = response.get("error") or "unknown bridge error"
                raise BridgeCommandError(str(err), cmd=cmd, request_id=req_id)
            if time.monotonic() >= deadline:
                age = self.bridge_heartbeat_age()
                if age is None:
                    hint = (
                        "Bridge heartbeat is missing. Is REAPER running and the action "
                        "'Custom: Karamush Mix Bridge.lua' started?"
                    )
                elif age > 5.0:
                    hint = (
                        f"Bridge heartbeat is stale ({age:.1f}s). Re-run the action "
                        "'Karamush Mix Bridge.lua' in REAPER's Action List."
                    )
                else:
                    hint = "Bridge heartbeat is fresh, so REAPER is probably busy (render/modal dialog) or the script errored."
                raise BridgeTimeout(
                    f"No response to '{cmd}' within {timeout:.1f}s (request {req_id}). {hint} "
                    f"Check {self.log_path}."
                )
            time.sleep(0.008)

    # --------------------------------------------------------- convenience API

    def ping(self) -> dict[str, Any]:
        return self.call("ping", timeout=10.0)

    def project_info(self) -> dict[str, Any]:
        return self.call("project.info")

    def markers(self) -> dict[str, Any]:
        return self.call("project.markers")

    def save_project_as(self, path: str | os.PathLike[str]) -> dict[str, Any]:
        """Save the active project under a new name and make it the current project file."""

        return self.call("project.save_as", {"path": str(path)}, timeout=max(self.timeout, 60.0))

    def save_project_copy(self, path: str | os.PathLike[str]) -> dict[str, Any]:
        """Save a copy without changing the active project file or its dirty state."""

        return self.call("project.save_copy", {"path": str(path)}, timeout=max(self.timeout, 60.0))

    def transport(self) -> dict[str, Any]:
        return self.call("transport.get")

    def set_transport(self, **fields: Any) -> dict[str, Any]:
        return self.call("transport.set", fields)

    def tracks(self) -> list[dict[str, Any]]:
        return self.call("tracks.list")

    def track(self, track: int | str) -> dict[str, Any]:
        return self.call("track.get", {"track": track})

    def set_track(self, track: int | str, **fields: Any) -> dict[str, Any]:
        return self.call("tracks.set", {"track": track, **fields})

    def add_track(self, **fields: Any) -> dict[str, Any]:
        return self.call("tracks.add", fields)

    def fx_list(self, track: int | str) -> list[dict[str, Any]]:
        return self.call("fx.list", {"track": track})

    def fx_params(self, track: int | str, fx: int | str) -> list[dict[str, Any]]:
        return self.call("fx.params", {"track": track, "fx": fx})

    def fx_set_param(
        self,
        track: int | str,
        fx: int | str,
        param: int | str,
        value: float | None = None,
        *,
        normalized: float | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {"track": track, "fx": fx, "param": param}
        if normalized is not None:
            if value is not None:
                raise ValueError("pass either value (raw) or normalized, not both")
            args["normalized"] = normalized
        else:
            if value is None:
                raise ValueError("pass value (raw) or normalized")
            args["value"] = value
        return self.call("fx.param.set", args)

    def fx_add(self, track: int | str, name: str, **fields: Any) -> dict[str, Any]:
        return self.call("fx.add", {"track": track, "name": name, **fields})

    def fx_set_enabled(self, track: int | str, fx: int | str, enabled: bool) -> dict[str, Any]:
        return self.call("fx.set_enabled", {"track": track, "fx": fx, "enabled": enabled})

    def sends(self, track: int | str) -> list[dict[str, Any]]:
        return self.call("sends.list", {"track": track})

    def add_send(self, track: int | str, dest: int | str, **fields: Any) -> dict[str, Any]:
        return self.call("sends.add", {"track": track, "dest": dest, **fields})

    def items(self, track: int | str) -> list[dict[str, Any]]:
        return self.call("items.list", {"track": track})

    def add_item(
        self,
        track: int | str,
        file: str | os.PathLike[str],
        *,
        position: float = 0.0,
        length: float | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        """Insert an audio (or MIDI) media file into a track as a new item."""

        args: dict[str, Any] = {"track": track, "file": str(file), "position": position}
        if length is not None:
            args["length"] = length
        if name is not None:
            args["name"] = name
        return self.call("items.add", args)

    def set_item(self, track: int | str, item: int, **fields: Any) -> dict[str, Any]:
        return self.call("items.set", {"track": track, "item": item, **fields})

    def envelopes(self, track: int | str) -> list[dict[str, Any]]:
        return self.call("env.list", {"track": track})

    def envelope(self, track: int | str, **selector: Any) -> dict[str, Any]:
        return self.call("env.get", {"track": track, **selector})

    def render_settings(self) -> dict[str, Any]:
        return self.call("render.get_settings")

    def configure_render(self, **fields: Any) -> dict[str, Any]:
        return self.call("render.configure", fields)

    def start_render(self, *, timeout: float | None = None) -> dict[str, Any]:
        return self.call("render.start", {}, timeout=timeout or self.timeout)

    def render(
        self,
        *,
        timeout: float = 3600.0,
        wait: bool = True,
        poll: float = 0.25,
        **fields: Any,
    ) -> dict[str, Any]:
        """Configure render settings (optional fields), start render and wait for targets.

        Example: ``bridge.render(directory="renders", pattern="mix", bounds="project",
        format="evaw", sample_rate=48000, channels=2, tail_flag=0, add_to_project=0)``

        Returns ``{"settings": <render settings>, "files": [target paths...]}``.
        The REAPER action 42230 blocks REAPER's script loop while rendering, so the
        ``render.start`` call itself may take as long as the render.
        """

        settings = self.configure_render(**fields) if fields else self.render_settings()
        targets = [p for p in str(settings.get("targets") or "").split(";") if p]
        before: dict[str, tuple[int, int] | None] = {}
        for target in targets:
            p = Path(target)
            try:
                st = p.stat()
                before[target] = (st.st_mtime_ns, st.st_size)
            except OSError:
                before[target] = None
        self.start_render(timeout=timeout)
        if wait and targets:
            deadline = time.monotonic() + timeout
            while True:
                done = True
                for target in targets:
                    p = Path(target)
                    try:
                        st = p.stat()
                        cur = (st.st_mtime_ns, st.st_size)
                    except OSError:
                        cur = None
                    if cur is None or cur == before[target]:
                        done = False
                        break
                if done:
                    break
                if time.monotonic() >= deadline:
                    raise BridgeTimeout(
                        f"Render did not produce expected targets within {timeout:.1f}s: {targets}. "
                        "The render may still be running in REAPER; check the Render dialog/console."
                    )
                time.sleep(poll)
        return {"settings": settings, "files": targets}

    def run_action(self, action_id: int | str) -> dict[str, Any]:
        return self.call("action.run", {"id": action_id})

    def shutdown(self) -> dict[str, Any]:
        return self.call("shutdown", timeout=5.0)
