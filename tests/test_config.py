from __future__ import annotations

from pathlib import Path

from reamix.bridge import Bridge, default_root, ipc_dir_resolution
from reamix.config import (
    clear_configured_ipc_dir,
    config_path,
    get_configured_ipc_dir,
    load_config,
    set_configured_ipc_dir,
)


def _clean_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("REAMIX_IPC_DIR", raising=False)
    monkeypatch.delenv("REAMIX_ROOT", raising=False)
    monkeypatch.setenv("REAMIX_CONFIG", str(tmp_path / "config.json"))


def test_config_roundtrip_and_resolution_order(tmp_path, monkeypatch) -> None:
    _clean_env(monkeypatch, tmp_path)
    assert config_path() == tmp_path / "config.json"
    assert load_config() == {}
    assert get_configured_ipc_dir() is None

    # No config: editable/source checkout resolves to <repo>/ipc
    resolved, source = ipc_dir_resolution()
    assert source == "source-checkout"
    assert resolved == default_root() / "ipc"
    assert (default_root() / "pyproject.toml").is_file()

    # Config file value
    custom = tmp_path / "bridge" / "ipc"
    saved = set_configured_ipc_dir(custom)
    assert saved == custom.resolve()
    assert config_path().is_file()
    assert load_config()["ipc_dir"] == str(custom.resolve())
    resolved, source = ipc_dir_resolution()
    assert resolved == custom.resolve()
    assert source == f"config:{config_path()}"

    # REAMIX_ROOT overrides config (+ /ipc)
    root = tmp_path / "bridge-root"
    monkeypatch.setenv("REAMIX_ROOT", str(root))
    resolved, source = ipc_dir_resolution()
    assert resolved == (root.resolve() / "ipc")
    assert source == "env:REAMIX_ROOT/ipc"

    # REAMIX_IPC_DIR overrides everything
    exact = tmp_path / "exact-ipc"
    monkeypatch.setenv("REAMIX_IPC_DIR", str(exact))
    resolved, source = ipc_dir_resolution()
    assert resolved == exact.resolve()
    assert source == "env:REAMIX_IPC_DIR"

    # Clearing env falls back to config, then clear-ipc removes it
    monkeypatch.delenv("REAMIX_IPC_DIR")
    monkeypatch.delenv("REAMIX_ROOT")
    assert clear_configured_ipc_dir() is True
    assert clear_configured_ipc_dir() is False
    assert "ipc_dir" not in load_config()
    resolved, source = ipc_dir_resolution()
    assert source == "source-checkout"


def test_bridge_uses_configured_ipc_dir(tmp_path, monkeypatch) -> None:
    _clean_env(monkeypatch, tmp_path)
    configured = tmp_path / "custom" / "ipc"
    set_configured_ipc_dir(configured)

    b = Bridge()
    assert b.ipc_dir == configured.resolve()
    assert b.queue_dir.is_dir() and b.responses_dir.is_dir() and b.tmp_dir.is_dir()

    # Explicit ipc_dir always wins
    explicit = tmp_path / "explicit-ipc"
    assert Bridge(ipc_dir=explicit).ipc_dir == explicit.resolve()

    # Explicit root means <root>/ipc
    root = tmp_path / "my-root"
    assert Bridge(root=root).ipc_dir == (root / "ipc").resolve()


def test_default_root_prefers_env(tmp_path, monkeypatch) -> None:
    _clean_env(monkeypatch, tmp_path)
    root = tmp_path / "root"
    monkeypatch.setenv("REAMIX_ROOT", str(root))
    assert default_root() == root.resolve()
