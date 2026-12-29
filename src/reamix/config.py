"""User-level reamix configuration (kept outside the repository).

The only setting right now is ``ipc_dir`` — the folder used by the REAPER-side
Karamush Mix Bridge.  Resolution order is implemented in
``reamix.bridge.ipc_dir_resolution()``:

1. ``REAMIX_IPC_DIR`` environment variable
2. ``REAMIX_ROOT`` environment variable (+ ``/ipc``)
3. ``ipc_dir`` from this config file (set with ``reamix config set-ipc <path>``)
4. ``<source checkout>/ipc`` when running from an editable clone
5. ``<current working directory>/ipc``
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

APP_DIR = "reamix"
CONFIG_FILENAME = "config.json"


def user_config_dir() -> Path:
    """Platform-appropriate user configuration directory for reamix."""

    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_DIR
        return Path.home() / "AppData" / "Roaming" / APP_DIR
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / APP_DIR


def config_path() -> Path:
    """Path to the config file; override with ``REAMIX_CONFIG``."""

    env = os.environ.get("REAMIX_CONFIG")
    if env:
        return Path(env).expanduser()
    return user_config_dir() / CONFIG_FILENAME


def load_config() -> dict[str, Any]:
    """Read the user config; missing/corrupt files are treated as empty."""

    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_config(data: dict[str, Any]) -> Path:
    """Write the user config atomically and return its path."""

    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def get_configured_ipc_dir() -> Path | None:
    value = load_config().get("ipc_dir")
    if isinstance(value, str) and value.strip():
        return Path(value).expanduser()
    return None


def set_configured_ipc_dir(path: str | os.PathLike[str]) -> Path:
    """Persist ``ipc_dir`` in the user config (does not create the folder)."""

    resolved = Path(path).expanduser().resolve()
    data = load_config()
    data["ipc_dir"] = str(resolved)
    save_config(data)
    return resolved


def clear_configured_ipc_dir() -> bool:
    """Remove ``ipc_dir`` from the user config; returns True if it was present."""

    data = load_config()
    if "ipc_dir" not in data:
        return False
    del data["ipc_dir"]
    save_config(data)
    return True
