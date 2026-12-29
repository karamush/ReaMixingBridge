from __future__ import annotations

import math

import pytest

from reamix.plugins import (
    Q4_BAND_PARAMS,
    Q4_SHAPES,
    Q4_SLOPES,
    q4_band_params,
    q4_freq_norm,
    q4_gain_norm,
    q4_q_norm,
    q4_slope_norm,
    q4_summary,
)


def test_q4_frequency_mapping() -> None:
    assert q4_freq_norm(10.0) == 0.0
    assert q4_freq_norm(30000.0) == 1.0
    assert math.isclose(q4_freq_norm(1000.0), math.log(100.0) / math.log(3000.0))
    assert q4_freq_norm(1.0) == 0.0
    assert q4_freq_norm(50000.0) == 1.0
    # verified against Pro-Q 4: n=0.5 -> 547.72 Hz (10 * 3000^0.5)
    assert q4_freq_norm(10.0 * math.sqrt(3000.0)) == pytest.approx(0.5, abs=1e-9)


def test_q4_gain_and_q_mapping() -> None:
    assert q4_gain_norm(0.0) == 0.5
    assert q4_gain_norm(-30.0) == 0.0
    assert q4_gain_norm(30.0) == 1.0
    assert q4_gain_norm(-60.0) == 0.0
    assert q4_gain_norm(60.0) == 1.0
    assert q4_q_norm(1.0) == pytest.approx(0.5)
    assert q4_q_norm(0.025) == 0.0
    assert q4_q_norm(40.0) == 1.0
    assert q4_q_norm(0.001) == 0.0


def test_q4_shapes_and_slopes() -> None:
    assert Q4_SHAPES["bell"] == 0.0
    assert Q4_SHAPES["low_shelf"] == pytest.approx(1.0 / 12.0)
    assert Q4_SHAPES["low_cut"] == pytest.approx(2.0 / 12.0)
    assert Q4_SHAPES["high_shelf"] == pytest.approx(4.0 / 12.0)
    assert Q4_SHAPES["high_cut"] == pytest.approx(5.0 / 12.0)
    assert q4_slope_norm(24) == pytest.approx(0.4)
    with pytest.raises(ValueError):
        q4_slope_norm(18)
    assert set(Q4_SLOPES) == {0.0, 12.0, 24.0, 30.0, 36.0, 72.0, 96.0}


def test_q4_band_params_layout() -> None:
    bands = [
        {"type": "low_cut", "freq": 32, "slope": 24},
        {"type": "bell", "freq": 190, "gain_db": -4.0, "q": 1.0},
        {"type": "high_shelf", "freq": 7000, "gain_db": 4.0},
    ]
    params = q4_band_params(bands)
    # Slots 1..8 are cleared first (Used=0)
    cleared = [p for p in params if p["normalized"] == 0.0 and p["param"] in [i * Q4_BAND_PARAMS for i in range(8)]]
    assert len(cleared) == 8
    by_index = {p["param"]: p["normalized"] for p in params}
    # Band 1: Used/Enabled, low cut, 32 Hz, slope 24 dB/oct
    base = 0
    assert by_index[base + 0] == 1.0 and by_index[base + 1] == 1.0
    assert by_index[base + 2] == pytest.approx(q4_freq_norm(32))
    assert by_index[base + 5] == pytest.approx(Q4_SHAPES["low_cut"])
    assert by_index[base + 6] == pytest.approx(0.4)
    # Band 2: bell at 190 Hz, -4 dB, Q=1.0 (no slope override)
    base = Q4_BAND_PARAMS
    assert by_index[base + 3] == pytest.approx(q4_gain_norm(-4.0))
    assert by_index[base + 4] == pytest.approx(0.5)
    assert by_index[base + 5] == pytest.approx(0.0)
    assert base + 6 not in by_index
    # Band 3: high shelf at 7 kHz
    base = 2 * Q4_BAND_PARAMS
    assert by_index[base + 2] == pytest.approx(q4_freq_norm(7000))
    assert by_index[base + 5] == pytest.approx(Q4_SHAPES["high_shelf"])
    # No more than 8 bands
    with pytest.raises(ValueError):
        q4_band_params([{"type": "bell", "freq": 1000}] * 9)
    with pytest.raises(ValueError):
        q4_band_params([{"type": "unknown", "freq": 1000}])


def test_q4_summary() -> None:
    # Minimal synthetic fx.params-like list
    def p(name: str, value: float, formatted: str) -> dict:
        return {"name": name, "value": value, "formatted": formatted}

    params = [
        p("Band 1 Used", 1, "Used"), p("Band 1 Shape", 0.1667, "Low Cut"),
        p("Band 1 Frequency", 0.1, "32.000 Hz"), p("Band 1 Gain", 0.5, "0.00 dB"),
        p("Band 1 Q", 0.45, "0.707"), p("Band 1 Slope", 0.4, "24 dB/oct"),
        p("Band 2 Used", 1, "Used"), p("Band 2 Shape", 0.0, "Bell"),
        p("Band 2 Frequency", 0.3, "190.00 Hz"), p("Band 2 Gain", 0.43, "-4.00 dB"),
        p("Band 2 Q", 0.5, "1.000"),
        p("Band 3 Used", 0, "Unused"),
    ]
    text = q4_summary(params, bands=8)
    assert "B1: Low Cut, 32.000 Hz" in text
    assert "slope=24 dB/oct" in text
    assert "B2: Bell, 190.00 Hz, -4.00 dB" in text
    assert "B3" not in text
