"""Render the active REAPER project through the current master chain and analyze it.

Usage:
    python examples/render_and_analyze.py --directory renders --pattern "mix_v1"
    python examples/render_and_analyze.py --bounds time_selection --pattern "chorus_check"

Notes:
- ``--pattern`` must be unique/new: REAPER may show a modal overwrite prompt if the
  target file already exists, which makes the bridge call time out.
- The pattern must be ASCII; REAPER replaces non-ASCII characters with ``_``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from reamix import Bridge, analyze_file, format_metrics


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--directory", default="renders", help="render output folder (default: ./renders)")
    p.add_argument("--pattern", required=True, help="render file name without extension (unique, ASCII)")
    p.add_argument("--bounds", default="project", choices=["project", "time_selection"], help="render bounds")
    p.add_argument("--sample-rate", type=int, default=44100)
    p.add_argument("--channels", type=int, default=2)
    p.add_argument("--report-dir", default="reports", help="where to write analysis JSON/PNG")
    p.add_argument("--timeout", type=float, default=900.0, help="render wait timeout in seconds")
    p.add_argument("--ipc-dir", default=None, help="override IPC folder (default: config/env)")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    bridge = Bridge(ipc_dir=args.ipc_dir, timeout=60)
    if not bridge.is_alive():
        print("Bridge heartbeat is missing/stale. Start 'Karamush Mix Bridge.lua' in REAPER first.", file=sys.stderr)
        return 2

    directory = Path(args.directory).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    report_dir = Path(args.report_dir).expanduser().resolve()
    target = directory / f"{args.pattern}.wav"
    if target.exists():
        print(f"Target already exists: {target}\nChoose a new --pattern (or delete the old file) to avoid REAPER's overwrite prompt.", file=sys.stderr)
        return 2

    result = bridge.render(
        bounds=args.bounds,
        directory=str(directory),
        pattern=args.pattern,
        format="evaw",
        sample_rate=args.sample_rate,
        channels=args.channels,
        tail_flag=0,
        add_to_project=0,
        normalize=0,
        dither=0,
        settings=0,
        timeout=args.timeout,
    )
    files = [Path(p) for p in result["files"]]
    print("Rendered:")
    for f in files:
        print(f"  {f}")

    for f in files:
        metrics = analyze_file(f, report_dir=report_dir, make_plots=True)
        print()
        print(format_metrics(metrics))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
