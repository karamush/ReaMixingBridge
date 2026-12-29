"""Minimal read-only ReaMix example.

Configure the IPC folder once (path is printed by the REAPER action
"Show ReaMix IPC Path.lua"):

    reamix config set-ipc "<path-to-ipc>"

Then make sure REAPER is running with the "Karamush Mix Bridge.lua" action started.
"""

from __future__ import annotations

from reamix import Bridge


def main() -> None:
    bridge = Bridge(timeout=10)
    pong = bridge.ping()
    project = pong["project"]

    print(f"Bridge v{pong['version']} | REAPER {pong['reaper_version']} | ipc: {bridge.ipc_dir}")
    print(f"Project: {project['name']}")
    print(f"Tracks: {project['track_count']}, tempo: {project['tempo']:.2f} BPM, length: {project['length']:.1f} s")
    print(f"Transport: {project['transport']['state']}")

    print("\nTracks:")
    for track in bridge.tracks():
        print(
            f"  {track['index']:>2}  {track['name']:<24} "
            f"vol={track['vol_db']:+.2f} dB  fx={track['fx_count']}  items={track['item_count']}"
        )

    first_with_fx = next((t for t in bridge.tracks() if t["fx_count"]), None)
    if first_with_fx:
        track_index = first_with_fx["index"]
        print(f"\nFX on track {track_index} ({first_with_fx['name']}):")
        for fx in bridge.fx_list(track_index):
            print(f"  [{fx['index']}] {fx['name']}  params={fx['param_count']}  enabled={fx['enabled']}")


if __name__ == "__main__":
    main()
