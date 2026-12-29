"""Helpers for configuring complex plugins through the bridge.

FabFilter Pro-Q 4 exposes 24 bands x 23 parameters.  This module builds a batch
``fx.set_params`` request from musical band descriptions so one EQ setup costs
one bridge round trip instead of dozens.

Band dict format (all fields except type/freq are optional):
    {"type": "bell", "freq": 300, "gain_db": -2.0, "q": 1.0}
    {"type": "low_cut", "freq": 90, "slope": 24}
    {"type": "high_shelf", "freq": 7000, "gain_db": 4.0, "q": 0.7}
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

Q4_NAME = "VST3: Pro-Q 4 (FabFilter)"
Q4_BAND_PARAMS = 23  # parameter count per band in Pro-Q 4 (v7.83, verified)
Q4_BANDS = 24

# Normalized Shape values (verified on REAPER 7.83 + Pro-Q 4)
Q4_SHAPES: dict[str, float] = {
    "bell": 0.0,
    "low_shelf": 1.0 / 12.0,
    "low_cut": 2.0 / 12.0,
    "high_shelf": 4.0 / 12.0,
    "high_cut": 5.0 / 12.0,
    "notch": 6.0 / 12.0,
    "band_pass": 8.0 / 12.0,
    "tilt_shelf": 9.0 / 12.0,
    "flat_tilt": 11.0 / 12.0,
    "all_pass": 1.0,
}
# Normalized Slope values (dB/oct for cut filters)
Q4_SLOPES: dict[float, float] = {0.0: 0.0, 12.0: 0.2, 24.0: 0.4, 30.0: 0.5, 36.0: 0.6, 72.0: 0.8, 96.0: 1.0}


def q4_freq_norm(hz: float) -> float:
    """10 Hz .. 30000 Hz logarithmically."""

    if hz <= 10.0:
        return 0.0
    if hz >= 30000.0:
        return 1.0
    return math.log(hz / 10.0) / math.log(3000.0)


def q4_gain_norm(db: float) -> float:
    """-30 dB .. +30 dB linearly."""

    return max(0.0, min(1.0, 0.5 + db / 60.0))


def q4_q_norm(q: float) -> float:
    """0.025 .. 40 logarithmically (1.0 -> 0.5)."""

    q = max(0.025, min(40.0, q))
    return math.log(q / 0.025) / math.log(1600.0)


def q4_slope_norm(db_oct: float) -> float:
    for key, val in Q4_SLOPES.items():
        if abs(key - db_oct) < 1e-6:
            return val
    raise ValueError(f"unsupported Pro-Q 4 slope {db_oct} dB/oct; use one of {sorted(Q4_SLOPES)}")


def q4_band_params(bands: Iterable[Mapping[str, Any]]) -> list[dict[str, float | int]]:
    """Build ``fx.set_params`` payload for Pro-Q 4 bands 1..N (clears bands 1..8 first)."""

    bands = list(bands)
    if len(bands) > 8:
        raise ValueError("this helper supports up to 8 used bands (slots 1..8)")
    out: list[dict[str, float | int]] = []
    # Clear slots 1..max(8, n) first so repeated calls on the same plugin are deterministic.
    for slot in range(1, 9):
        base = (slot - 1) * Q4_BAND_PARAMS
        out.append({"param": base + 0, "normalized": 0.0})  # Band N Used = off
    for i, band in enumerate(bands, start=1):
        base = (i - 1) * Q4_BAND_PARAMS
        btype = str(band["type"]).lower()
        if btype not in Q4_SHAPES:
            raise ValueError(f"unknown Pro-Q 4 band type: {btype}")
        enabled = bool(band.get("enabled", True))
        out += [
            {"param": base + 0, "normalized": 1.0},  # Used
            {"param": base + 1, "normalized": 1.0 if enabled else 0.0},  # Enabled
            {"param": base + 2, "normalized": q4_freq_norm(float(band["freq"]))},  # Frequency
            {"param": base + 3, "normalized": q4_gain_norm(float(band.get("gain_db", 0.0)))},  # Gain
            {"param": base + 4, "normalized": q4_q_norm(float(band.get("q", 0.707)))},  # Q
            {"param": base + 5, "normalized": Q4_SHAPES[btype]},  # Shape
        ]
        if "slope" in band and band["slope"] is not None:
            out.append({"param": base + 6, "normalized": q4_slope_norm(float(band["slope"]))})
    return out


def q4_summary(params: list[dict[str, Any]], bands: int | None = None) -> str:
    """Compact formatted summary of configured Pro-Q 4 bands from ``fx.params`` output."""

    by_name = {p["name"]: p for p in params}
    lines: list[str] = []
    max_bands = bands or 8
    for slot in range(1, max_bands + 1):
        pre = f"Band {slot} "
        used = by_name.get(pre + "Used", {}).get("value", 0)
        if not used:
            continue
        def fmt(key: str) -> str:
            return str(by_name.get(pre + key, {}).get("formatted", "?"))
        parts = [fmt("Shape"), fmt("Frequency"), fmt("Gain"), f"Q={fmt('Q')}"]
        if fmt("Shape") in ("Low Cut", "High Cut"):
            parts.append(f"slope={fmt('Slope')}")
        lines.append(f"B{slot}: " + ", ".join(parts))
    return " | ".join(lines)


def add_pro_q4(
    bridge: Any,
    track: int | str,
    bands: Iterable[Mapping[str, Any]],
    *,
    name: str = Q4_NAME,
    once: bool = False,
    verify: bool = True,
) -> dict[str, Any]:
    """Add a Pro-Q 4 instance to a track and program its bands.

    Returns the FX info dict (as from ``fx.add``) plus ``configured`` (formatted summary).
    """

    fx = bridge.fx_add(track, name, once=once) if once else bridge.fx_add(track, name)
    idx = fx["index"]
    bridge.call("fx.set_params", {"track": track, "fx": idx, "params": q4_band_params(bands)})
    result = dict(fx)
    if verify:
        params = bridge.fx_params(track, idx)
        result["configured"] = q4_summary(params)
    return result
