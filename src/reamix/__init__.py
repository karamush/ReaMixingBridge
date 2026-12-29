"""ReaMix: file-queue bridge to REAPER + objective audio analysis."""

from .audio import analyze_audio, analyze_file, analyze_files, format_metrics, read_audio
from .bridge import (
    Bridge,
    BridgeCommandError,
    BridgeError,
    BridgeTimeout,
    default_ipc_dir,
    default_root,
    ipc_dir_resolution,
)
from .config import (
    clear_configured_ipc_dir,
    config_path,
    get_configured_ipc_dir,
    load_config,
    save_config,
    set_configured_ipc_dir,
    user_config_dir,
)
from .plugins import add_pro_q4, q4_band_params, q4_summary

__all__ = [
    "Bridge",
    "BridgeError",
    "BridgeCommandError",
    "BridgeTimeout",
    "default_root",
    "default_ipc_dir",
    "ipc_dir_resolution",
    "user_config_dir",
    "config_path",
    "load_config",
    "save_config",
    "get_configured_ipc_dir",
    "set_configured_ipc_dir",
    "clear_configured_ipc_dir",
    "analyze_audio",
    "analyze_file",
    "analyze_files",
    "format_metrics",
    "read_audio",
    "add_pro_q4",
    "q4_band_params",
    "q4_summary",
]

__version__ = "0.1.0"
