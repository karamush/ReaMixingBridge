from __future__ import annotations

import json
import math

import numpy as np
import pytest
import soundfile as sf

from reamix.audio import (
    analyze_audio,
    analyze_file,
    format_metrics,
    plot_spectrogram,
    plot_spectrum,
    plot_waveform_and_levels,
)

SR = 48000


def sine(freq: float = 1000.0, seconds: float = 3.0, sr: int = SR, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    return amp * np.sin(2.0 * np.pi * freq * t)


def test_sine_levels_and_loudness() -> None:
    x = sine(1000.0, 3.0, SR, 0.1)
    data = np.stack([x, x], axis=1)
    m = analyze_audio(data, SR, file="sine.wav")
    assert m["channels"] == 2
    assert abs(m["peak_dbfs"] - (-20.0)) < 0.05
    assert abs(m["rms_dbfs"] - (-23.01)) < 0.05
    assert m["true_peak_dbtp"] is not None and abs(m["true_peak_dbtp"] - (-20.0)) < 0.1
    # 1 kHz stereo sine, -23.01 dBFS RMS per channel -> about -20.05 LUFS (K-weighting at 1 kHz)
    assert m["lufs_integrated"] is not None and abs(m["lufs_integrated"] - (-20.05)) < 0.3
    assert m["lra_db"] is not None and m["lra_db"] < 0.5
    assert m["clip_count"] == 0
    assert m["warnings"] == []
    stereo = m["stereo"]
    assert stereo is not None
    assert abs(stereo["correlation"] - 1.0) < 1e-6
    assert stereo["side_mid_db"] is None
    assert abs(stereo["mono_fold_loss_db"]) < 0.01
    json.dumps(m, allow_nan=False)


def test_clipping_detected() -> None:
    x = sine(440.0, 1.0, SR, 1.2)
    m = analyze_audio(x, SR)
    assert m["clip_count"] > 0
    assert m["peak_dbfs"] is not None and m["peak_dbfs"] > 0.0
    assert any("clipping" in w for w in m["warnings"])
    assert m["stereo"] is None
    json.dumps(m, allow_nan=False)


def test_silence_is_serialisable() -> None:
    data = np.zeros((SR, 2))
    m = analyze_audio(data, SR)
    assert m["peak_dbfs"] is None
    assert m["rms_dbfs"] is None
    assert m["lufs_integrated"] is None
    assert m["lra_db"] is None
    assert m["stereo"]["correlation"] is None
    assert m["silence_ratio"] == 1.0
    json.dumps(m, allow_nan=False)


def test_antiphase_mono_cancellation_warns() -> None:
    x = sine(500.0, 2.0, SR, 0.4)
    data = np.stack([x, -x], axis=1)
    m = analyze_audio(data, SR)
    stereo = m["stereo"]
    assert stereo["correlation"] < -0.999
    assert stereo["mono_fold_loss_db"] is None
    assert any("correlation" in w or "mono" in w for w in m["warnings"])
    json.dumps(m, allow_nan=False)


def test_bands_and_lra_dynamic_signal() -> None:
    t = np.arange(8 * SR) / SR
    low = 0.4 * np.sin(2 * np.pi * 80.0 * t)
    high = 0.05 * np.sin(2 * np.pi * 6000.0 * t)
    # first 4 s loud low tone, last 4 s quiet high tone
    env = np.where(t < 4.0, 1.0, 0.1)
    x = (low + high) * env
    data = np.stack([x, x], axis=1)
    m = analyze_audio(data, SR)
    bands = {b["name"]: b for b in m["bands"]}
    assert bands["bass"]["energy_pct"] > 80.0
    assert m["lra_db"] is not None and m["lra_db"] > 5.0
    json.dumps(m, allow_nan=False)


def test_analyze_file_writes_reports_and_plots(tmp_path) -> None:
    t = np.arange(2 * SR) / SR
    x = 0.3 * np.sin(2 * np.pi * 440.0 * t)
    data = np.stack([x, 0.8 * x], axis=1)
    wav = tmp_path / "mix.wav"
    sf.write(wav, data, SR, subtype="FLOAT")
    report_dir = tmp_path / "reports"
    m = analyze_file(wav, report_dir=report_dir, make_plots=True)
    assert (report_dir / "mix.analysis.json").exists()
    assert (report_dir / "mix.waveform.png").stat().st_size > 5000
    assert (report_dir / "mix.spectrogram.png").stat().st_size > 5000
    assert (report_dir / "mix.spectrum.png").stat().st_size > 5000
    saved = json.loads((report_dir / "mix.analysis.json").read_text(encoding="utf-8"))
    assert saved["sample_rate"] == SR
    text = format_metrics(m)
    assert "LUFS" in text and "Warnings" not in text


def test_short_audio_does_not_crash(tmp_path) -> None:
    data = np.zeros((100, 1))
    m = analyze_audio(data, SR)
    assert m["duration_s"] == pytest.approx(100 / SR)
    with pytest.raises(ValueError):
        plot_spectrogram(np.zeros((64, 1)), SR, tmp_path / "x.png")


def test_plots_on_noise(tmp_path) -> None:
    rng = np.random.default_rng(0)
    data = rng.normal(0, 0.1, size=(SR, 2))
    for fn in (plot_waveform_and_levels, plot_spectrogram, plot_spectrum):
        out = fn(data, SR, tmp_path / f"{fn.__name__}.png")
        assert out.exists() and out.stat().st_size > 5000
