"""Command line interface for the ReaMix bridge and audio analysis."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .audio import analyze_file, format_metrics
from .bridge import (
    Bridge,
    BridgeCommandError,
    BridgeError,
    BridgeTimeout,
    default_root,
    ipc_dir_resolution,
)
from .config import (
    clear_configured_ipc_dir,
    config_path,
    get_configured_ipc_dir,
    load_config,
    set_configured_ipc_dir,
)


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def _fmt_num(v: Any, fmt: str = ".2f", suffix: str = "") -> str:
    if v is None:
        return "n/a"
    try:
        return format(float(v), fmt) + suffix
    except (TypeError, ValueError):
        return str(v)


def _make_bridge(args: argparse.Namespace) -> Bridge:
    return Bridge(root=args.root, ipc_dir=args.ipc_dir, timeout=args.timeout)


def _track_selector(value: str) -> int | str:
    """CLI convenience: '3' -> 3, 'master' -> 'master', otherwise GUID/passthrough."""

    s = value.strip()
    if s.lower() == "master":
        return "master"
    if s.lstrip("+-").isdigit():
        return int(s)
    return s


def cmd_ping(args: argparse.Namespace) -> int:
    bridge = _make_bridge(args)
    pong = bridge.ping()
    if args.json:
        _print_json(pong)
        return 0
    project = pong.get("project", {})
    print(f"Bridge: {pong.get('bridge')} v{pong.get('version')} (REAPER {pong.get('reaper_version')})")
    print(f"Project: {project.get('name')} [{project.get('path')}]")
    print(
        f"Tracks: {project.get('track_count')}, tempo: {_fmt_num(project.get('tempo'), '.2f')} BPM, "
        f"length: {_fmt_num(project.get('length'), '.2f', ' s')}, SR: {project.get('sample_rate')} Hz"
    )
    tr = project.get("transport", {})
    print(f"Transport: {tr.get('state')} at {_fmt_num(tr.get('play_position'), '.3f', ' s')}")
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    action = args.config_action
    if action == "show":
        data: dict[str, Any] = {
            "config_path": str(config_path()),
            "exists": config_path().exists(),
            "values": load_config(),
            "configured_ipc_dir": str(get_configured_ipc_dir()) if get_configured_ipc_dir() else None,
        }
        try:
            resolved, source = ipc_dir_resolution()
            data["effective_ipc_dir"] = str(resolved)
            data["source"] = source
        except Exception as exc:  # pragma: no cover - defensive
            data["resolution_error"] = str(exc)
        if args.json:
            _print_json(data)
        else:
            print(f"config file       : {data['config_path']}")
            print(f"exists            : {data['exists']}")
            print(f"configured ipc_dir: {data['configured_ipc_dir'] or '(not set)'}")
            print(f"effective ipc_dir : {data.get('effective_ipc_dir')}")
            print(f"resolution source : {data.get('source')}")
        return 0
    if action == "set-ipc":
        path = Path(args.path).expanduser().resolve()
        if not path.exists():
            print(f"warning: folder does not exist yet: {path}", file=sys.stderr)
            print("         (it will be created by the Lua bridge on first run)", file=sys.stderr)
        saved = set_configured_ipc_dir(path)
        print(f"Saved ipc_dir to {config_path()}: {saved}")
        if path.name.lower() != "ipc":
            print("Note: the expected folder is the 'ipc' directory created by ReaMix Bridge.")
        return 0
    if action == "clear-ipc":
        removed = clear_configured_ipc_dir()
        print("Removed ipc_dir from config." if removed else "ipc_dir was not configured.")
        return 0
    raise SystemExit(f"unknown config action: {action}")


def cmd_doctor(args: argparse.Namespace) -> int:
    bridge = _make_bridge(args)
    if args.ipc_dir:
        source = "argument:--ipc-dir"
    elif args.root:
        source = "argument:--root"
    else:
        _, source = ipc_dir_resolution()
    info: dict[str, Any] = {
        "root": str(bridge.root),
        "ipc_dir": str(bridge.ipc_dir),
        "ipc_dir_source": source,
        "config_path": str(config_path()),
        "heartbeat_age_s": bridge.bridge_heartbeat_age(),
        "pending_commands": len(bridge.pending_commands()),
        "python": sys.version.split()[0],
    }
    for mod in ("numpy", "scipy", "soundfile", "pyloudnorm", "matplotlib"):
        try:
            m = __import__(mod)
            info[mod] = getattr(m, "__version__", "installed")
        except Exception as exc:  # pragma: no cover
            info[mod] = f"MISSING: {exc}"
    try:
        pong = bridge.ping()
        info["bridge"] = f"OK (REAPER {pong.get('reaper_version')}, bridge {pong.get('version')})"
        info["project"] = pong.get("project", {}).get("name")
    except BridgeError as exc:
        info["bridge"] = f"FAIL: {exc}"
    if args.json:
        _print_json(info)
    else:
        for k, v in info.items():
            print(f"{k}: {v}")
    return 0 if str(info["bridge"]).startswith("OK") else 2


def cmd_project(args: argparse.Namespace) -> int:
    info = _make_bridge(args).project_info()
    _print_json(info)
    return 0


def cmd_tracks(args: argparse.Namespace) -> int:
    tracks = _make_bridge(args).tracks()
    if args.json:
        _print_json(tracks)
        return 0
    print(f"{'#':>3}  {'vol dB':>8} {'pan':>6} {'M':>1} {'S':>1} {'fx':>2} {'it':>3}  name")
    for t in tracks:
        print(
            f"{t['index']:>3}  {_fmt_num(t.get('vol_db'), '8.2f'):>8} {_fmt_num(t.get('pan'), '6.2f'):>6} "
            f"{'M' if t.get('mute') else '-':>1} {int(t.get('solo') or 0):>1} {t.get('fx_count', 0):>2} "
            f"{t.get('item_count', 0):>3}  {t.get('name', '')}"
        )
    return 0


def cmd_track(args: argparse.Namespace) -> int:
    track = _make_bridge(args).track(_track_selector(args.track))
    _print_json(track)
    return 0


def cmd_fx(args: argparse.Namespace) -> int:
    fx = _make_bridge(args).fx_list(_track_selector(args.track))
    if args.json:
        _print_json(fx)
        return 0
    if not fx:
        print("(no FX)")
        return 0
    print(f"{'idx':>3} {'on':>2} {'params':>6}  name   [preset]")
    for f in fx:
        state = "on" if f.get("enabled") else "off"
        preset = f"  [{f.get('preset')}]" if f.get("preset") else ""
        print(f"{f['index']:>3} {state:>3} {f.get('param_count', 0):>6}  {f.get('name', '')}{preset}")
    return 0


def cmd_params(args: argparse.Namespace) -> int:
    params = _make_bridge(args).fx_params(_track_selector(args.track), args.fx)
    if args.json:
        _print_json(params)
        return 0
    print(f"{'idx':>3} {'value':>12} {'norm':>6} {'min':>10} {'max':>10}  formatted / name")
    for p in params:
        print(
            f"{p['index']:>3} {_fmt_num(p.get('value'), '.6g'):>12} {_fmt_num(p.get('normalized'), '.4f'):>6} "
            f"{_fmt_num(p.get('min'), '.4g'):>10} {_fmt_num(p.get('max'), '.4g'):>10}  "
            f"{p.get('formatted', '')}  |  {p.get('name', '')}"
        )
    return 0


def cmd_call(args: argparse.Namespace) -> int:
    if args.args_file:
        raw = Path(args.args_file).read_text(encoding="utf-8")
    else:
        raw = args.args or "{}"
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"--args is not valid JSON: {exc}")
    if not isinstance(parsed, dict):
        raise SystemExit("--args must be a JSON object")
    result = _make_bridge(args).call(args.command, parsed)
    _print_json(result)
    return 0


def cmd_set_param(args: argparse.Namespace) -> int:
    bridge = _make_bridge(args)
    if args.normalized is not None and args.value is not None:
        raise SystemExit("pass either VALUE (raw) or --normalized N, not both")
    selector = _track_selector(args.track)
    try:
        if args.normalized is not None:
            result = bridge.fx_set_param(selector, args.fx, args.param, normalized=args.normalized)
        else:
            if args.value is None:
                raise SystemExit("VALUE or --normalized N is required")
            result = bridge.fx_set_param(selector, args.fx, args.param, value=args.value)
    except (BridgeCommandError, BridgeTimeout) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json(result)
    else:
        print(
            f"[{result['index']}] {result.get('name')}: value={_fmt_num(result.get('value'), '.6g')} "
            f"norm={_fmt_num(result.get('normalized'), '.4f')} formatted={result.get('formatted')!r}"
        )
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    paths: list[Path] = []
    for pattern in args.files:
        p = Path(pattern)
        if p.is_dir():
            paths += sorted(x for x in p.iterdir() if x.suffix.lower() in {".wav", ".flac", ".aiff", ".aif", ".ogg", ".mp3"})
        else:
            matches = sorted(Path().glob(pattern)) if any(c in pattern for c in "*?[") else [p]
            if not matches:
                raise SystemExit(f"no files match: {pattern}")
            paths += matches
    if not paths:
        raise SystemExit("no audio files given")

    report_dir: Path | None
    make_plots = not args.no_plots
    if args.report_dir is not None:
        report_dir = Path(args.report_dir)
    elif make_plots:
        report_dir = Path("reports")
    else:
        report_dir = None

    results = []
    for p in paths:
        if not p.exists():
            raise SystemExit(f"file not found: {p}")
        try:
            metrics = analyze_file(p, report_dir=report_dir, make_plots=make_plots)
        except Exception as exc:
            raise SystemExit(f"failed to analyze {p}: {exc}")
        results.append(metrics)

    if args.json:
        _print_json(results if len(results) > 1 else results[0])
    else:
        for i, metrics in enumerate(results):
            if i:
                print("\n" + "=" * 78 + "\n")
            print(format_metrics(metrics))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reamix", description="REAPER ReaMix bridge and audio analysis")
    parser.add_argument("--version", action="version", version="reamix 0.1.0")
    parser.add_argument("--root", default=None, help="bridge root folder (default: REAMIX_ROOT / source checkout / cwd)")
    parser.add_argument("--ipc-dir", default=None, help="IPC directory (overrides config / env)")
    parser.add_argument("--timeout", type=float, default=30.0, help="bridge command timeout in seconds (default 30)")
    sub = parser.add_subparsers(dest="command_name", required=True)

    p = sub.add_parser("config", help="show/set the persisted IPC directory (user config, not repo)")
    cfg = p.add_subparsers(dest="config_action", required=True)
    c = cfg.add_parser("show", help="show config file and effective IPC directory")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_config)
    c = cfg.add_parser("set-ipc", help="save the IPC directory printed by 'Show ReaMix IPC Path.lua'")
    c.add_argument("path", help="path to the ipc folder")
    c.set_defaults(func=cmd_config)
    c = cfg.add_parser("clear-ipc", help="remove ipc_dir from the config file")
    c.set_defaults(func=cmd_config)

    p = sub.add_parser("ping", help="check the bridge and print project summary")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_ping)

    p = sub.add_parser("doctor", help="check heartbeat, dependency versions and bridge ping")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("project", help="print project info as JSON")
    p.set_defaults(func=cmd_project)

    p = sub.add_parser("tracks", help="list tracks")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_tracks)

    p = sub.add_parser("track", help="print one track as JSON (1-based index, GUID, or 'master')")
    p.add_argument("track")
    p.set_defaults(func=cmd_track)

    p = sub.add_parser("fx", help="list FX chain of a track (0-based FX indexes in params)")
    p.add_argument("track")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_fx)

    p = sub.add_parser("params", help="list FX parameters of track FX")
    p.add_argument("track")
    p.add_argument("fx", type=int)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_params)

    p = sub.add_parser("set-param", help="set an FX parameter (raw value or --normalized 0..1)")
    p.add_argument("track")
    p.add_argument("fx", type=int)
    p.add_argument("param", type=int)
    p.add_argument("value", nargs="?", type=float)
    p.add_argument("--normalized", type=float, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_set_param)

    p = sub.add_parser("call", help="send a raw bridge command: call <cmd> --args '{...}'")
    p.add_argument("command")
    p.add_argument("--args", default="{}", help="JSON object with arguments")
    p.add_argument("--args-file", default=None, help="read JSON arguments from file")
    p.set_defaults(func=cmd_call)

    p = sub.add_parser("analyze", help="measure and plot audio files (LUFS, true peak, spectrum, stereo)")
    p.add_argument("files", nargs="+", help="audio files, directory, or glob pattern")
    p.add_argument("--report-dir", default=None, help="where to write .analysis.json and PNG plots (default: ./reports)")
    p.add_argument("--no-plots", action="store_true", help="metrics only, no reports written unless --report-dir given")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_analyze)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except BridgeTimeout as exc:
        print(f"timeout: {exc}", file=sys.stderr)
        return 2
    except BridgeCommandError as exc:
        print(f"command failed [{exc.cmd}]: {exc}", file=sys.stderr)
        return 1
    except BridgeError as exc:
        print(f"bridge error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
