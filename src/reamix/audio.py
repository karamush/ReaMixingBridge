"""Objective audio analysis for rendered mixes and stems.

The tools here do not replace ears: they measure what can be measured (loudness,
true peak, clipping, spectrum, stereo/phase, dynamics) and draw inspectable
pictures (waveform + short-term level, spectrogram, average spectrum).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import soundfile as sf
from scipy import signal

try:  # optional at import time, but listed as a dependency
    import pyloudnorm as pyln
except Exception:  # pragma: no cover
    pyln = None

TRAPEZOID = getattr(np, "trapezoid", None) or np.trapz
CLIP_THRESHOLD = 0.9999  # about -0.0009 dBFS

# name, low_hz, high_hz
BANDS: list[tuple[str, float, float]] = [
    ("sub", 20.0, 60.0),
    ("bass", 60.0, 120.0),
    ("low_mid", 120.0, 250.0),
    ("mid", 250.0, 500.0),
    ("upper_mid", 500.0, 2000.0),
    ("presence", 2000.0, 4000.0),
    ("brilliance", 4000.0, 8000.0),
    ("air", 8000.0, 12000.0),
    ("ultra_air", 12000.0, 20000.0),
]


def _finite(v: float | None) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _db_amp(x: float) -> float | None:
    return _finite(20.0 * math.log10(x)) if x > 0 else None


def _db_pow(x: float) -> float | None:
    return _finite(10.0 * math.log10(x)) if x > 0 else None


def read_audio(path: str | Path) -> tuple[np.ndarray, int]:
    """Read an audio file as float64 (frames, channels)."""

    data, sr = sf.read(str(path), always_2d=True, dtype="float64")
    return data, int(sr)


# --------------------------------------------------------------------------- loudness


def _k_weighting(data: np.ndarray, sr: int) -> np.ndarray:
    """ITU-R BS.1770 K-weighting (shelf + RLB high-pass) for arbitrary sample rate."""

    # Stage 1: high-shelf pre-filter
    f0 = 1681.974450955533
    g = 3.999843853973347
    q = 0.7071752369554196
    k = math.tan(math.pi * f0 / sr)
    vh = 10.0 ** (g / 20.0)
    vb = vh ** 0.4996667741545416
    a0 = 1.0 + k / q + k * k
    b_shelf = [
        (vh + vb * k / q + k * k) / a0,
        2.0 * (k * k - vh) / a0,
        (vh - vb * k / q + k * k) / a0,
    ]
    a_shelf = [1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0]

    # Stage 2: RLB high-pass
    f0 = 38.13547087602444
    q = 0.5003270373238773
    k = math.tan(math.pi * f0 / sr)
    a0 = 1.0 + k / q + k * k
    b_hp = [1.0 / a0, -2.0 / a0, 1.0 / a0]
    a_hp = [1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0]

    out = np.empty_like(data)
    for ch in range(data.shape[1]):
        y = signal.lfilter(b_shelf, a_shelf, data[:, ch])
        out[:, ch] = signal.lfilter(b_hp, a_hp, y)
    return out


def _channel_weights(channels: int) -> list[float]:
    if channels == 5:
        return [1.0, 1.0, 1.0, 1.41, 1.41]
    if channels == 6:  # L R C LFE Ls Rs
        return [1.0, 1.0, 1.0, 0.0, 1.41, 1.41]
    return [1.0] * channels


def loudness_range_lra(data: np.ndarray, sr: int) -> float | None:
    """EBU Tech 3342 style loudness range from K-weighted 3 s blocks, 1 s hop."""

    block = int(round(3.0 * sr))
    hop = int(round(1.0 * sr))
    n = data.shape[0]
    if n < block or hop <= 0:
        return None
    y = _k_weighting(data, sr)
    weights = np.asarray(_channel_weights(data.shape[1]), dtype=np.float64)
    # Cumulative sum of squared samples per channel -> fast moving mean square.
    y2 = y * y
    csum = np.vstack([np.zeros((1, y.shape[1])), np.cumsum(y2, axis=0)])
    count = 1 + (n - block) // hop
    starts = np.arange(count, dtype=np.int64) * hop
    mean_sq = (csum[starts + block] - csum[starts]) / float(block)
    energy = mean_sq @ weights
    loud = np.full(count, -np.inf, dtype=np.float64)
    positive = energy > 0
    loud[positive] = -0.691 + 10.0 * np.log10(energy[positive])

    gated = loud > -70.0
    if not np.any(gated):
        return None
    integrated_gate = -0.691 + 10.0 * math.log10(float(np.mean(energy[gated]))) - 20.0
    gated &= loud > integrated_gate
    vals = loud[gated]
    if vals.size < 2:
        return 0.0
    return _finite(float(np.percentile(vals, 95) - np.percentile(vals, 10)))


def integrated_lufs(data: np.ndarray, sr: int) -> float | None:
    if pyln is None or data.shape[0] < int(0.4 * sr) or data.shape[1] > 2:
        return None
    try:
        meter = pyln.Meter(sr)
        return _finite(float(meter.integrated_loudness(data)))
    except Exception:
        return None


# --------------------------------------------------------------------------- peaks


def true_peak_dbtp(data: np.ndarray, sr: int, oversample: int = 4) -> float | None:
    """Inter-sample peak estimate using 4x polyphase oversampling per channel."""

    n = data.shape[0]
    if n == 0:
        return None
    peak = 0.0
    block = 1 << 19
    overlap = 256
    for ch in range(data.shape[1]):
        x = data[:, ch]
        for start in range(0, n, block):
            a = max(0, start - overlap)
            b = min(n, start + block + overlap)
            seg = x[a:b]
            up = signal.resample_poly(seg, oversample, 1)
            if up.size:
                m = float(np.max(np.abs(up)))
                if m > peak:
                    peak = m
    return _db_amp(peak)


# --------------------------------------------------------------------------- spectrum


def _welch(x: np.ndarray, sr: int, nperseg: int) -> tuple[np.ndarray, np.ndarray]:
    return signal.welch(
        x,
        fs=sr,
        window="hann",
        nperseg=nperseg,
        noverlap=nperseg // 2,
        detrend=False,
        scaling="density",
    )


def _band_integral(f: np.ndarray, p: np.ndarray, lo: float, hi: float) -> float:
    mask = (f >= lo) & (f <= hi)
    if np.count_nonzero(mask) < 2:
        return 0.0
    return float(TRAPEZOID(p[mask], f[mask]))


def _spectral_report(data: np.ndarray, sr: int) -> dict[str, Any]:
    n = data.shape[0]
    if n < 64:
        return {"spectral_centroid_hz": None, "bands": []}
    nperseg = int(min(8192, n))
    nperseg = max(256, nperseg - (nperseg % 2))
    if nperseg > n:
        nperseg = n
    f, psd_total = _welch(data[:, 0], sr, nperseg)
    psd_total = psd_total.copy()
    per_channel_psd = [psd_total]
    for ch in range(1, data.shape[1]):
        _, p = _welch(data[:, ch], sr, nperseg)
        psd_total += p
        per_channel_psd.append(p)

    total_energy = float(TRAPEZOID(psd_total, f))
    centroid = None
    if total_energy > 0:
        centroid = _finite(float(TRAPEZOID(psd_total * f, f) / total_energy))

    stereo = data.shape[1] >= 2
    if stereo:
        _, pxx = _welch(data[:, 0], sr, nperseg)
        _, pyy = _welch(data[:, 1], sr, nperseg)
        _, pxy = signal.csd(
            data[:, 0],
            data[:, 1],
            fs=sr,
            window="hann",
            nperseg=nperseg,
            noverlap=nperseg // 2,
            detrend=False,
            scaling="density",
        )

    bands: list[dict[str, Any]] = []
    for name, lo, hi in BANDS:
        energy = _band_integral(f, psd_total, lo, hi)
        if total_energy > 0:
            energy_db = _finite(10.0 * math.log10(energy / total_energy)) if energy > 0 else None
            pct = _finite(100.0 * energy / total_energy)
        else:
            energy_db = None
            pct = None
        entry: dict[str, Any] = {
            "name": name,
            "low_hz": lo,
            "high_hz": hi,
            "energy_db_rel": energy_db,
            "energy_pct": pct,
        }
        if stereo:
            e_xx = _band_integral(f, pxx, lo, hi)
            e_yy = _band_integral(f, pyy, lo, hi)
            e_xy = _band_integral(f, np.real(pxy), lo, hi)
            if e_xx > 0 and e_yy > 0:
                entry["correlation"] = _finite(float(e_xy / math.sqrt(e_xx * e_yy)))
            else:
                entry["correlation"] = None
        bands.append(entry)

    return {"spectral_centroid_hz": centroid, "bands": bands}


# --------------------------------------------------------------------------- metrics


def analyze_audio(data: np.ndarray, sr: int, *, file: str | None = None) -> dict[str, Any]:
    """Compute objective metrics for an in-memory audio array (frames, channels)."""

    data = np.asarray(data, dtype=np.float64)
    if data.ndim == 1:
        data = data[:, None]
    n, channels = data.shape
    if sr <= 0:
        raise ValueError("sample_rate must be positive")

    abs_data = np.abs(data)
    sample_peak = float(np.max(abs_data)) if n else 0.0
    peak_db = _db_amp(sample_peak)
    true_peak = true_peak_dbtp(data, sr) if n else None

    rms_all = math.sqrt(float(np.mean(data * data))) if n else 0.0
    rms_db = _db_amp(rms_all)

    frame_energy = np.sum(data * data, axis=1) if n else np.zeros(0)
    active = abs_data.max(axis=1) > 1e-5 if n else np.zeros(0, dtype=bool)
    silence_ratio = _finite(1.0 - float(np.mean(active))) if n else None

    clip_count = int(np.count_nonzero(abs_data >= CLIP_THRESHOLD)) if n else 0

    channel_rms = []
    channel_peak = []
    dc_offsets = []
    for ch in range(channels):
        x = data[:, ch]
        channel_rms.append(_db_amp(math.sqrt(float(np.mean(x * x)))))
        channel_peak.append(_db_amp(float(np.max(np.abs(x)))))
        dc_offsets.append(_finite(float(np.mean(x))))

    integrated = integrated_lufs(data, sr)
    lra = loudness_range_lra(data, sr)
    crest_db = _finite(peak_db - rms_db) if peak_db is not None and rms_db is not None else None
    peak_to_loudness = _finite(true_peak - integrated) if true_peak is not None and integrated is not None else None

    stereo: dict[str, Any] | None = None
    if channels >= 2:
        left = data[:, 0]
        right = data[:, 1]
        e_l = float(np.mean(left * left))
        e_r = float(np.mean(right * right))
        corr = None
        if e_l > 0 and e_r > 0:
            corr = _finite(float(np.mean(left * right) / math.sqrt(e_l * e_r)))
        mid = 0.5 * (left + right)
        side = 0.5 * (left - right)
        e_mid = float(np.mean(mid * mid))
        e_side = float(np.mean(side * side))
        rms_power = math.sqrt(0.5 * (e_l + e_r))
        rms_mono = math.sqrt(e_mid)
        mono_loss_db = None
        if rms_power > 0 and rms_mono > 0:
            mono_loss_db = _finite(20.0 * math.log10(rms_mono / rms_power))
        side_mid_db = None
        if e_side > 0 and e_mid > 0:
            side_mid_db = _finite(10.0 * math.log10(e_side / e_mid))
        balance_db = None
        if e_l > 0 and e_r > 0:
            balance_db = _finite(10.0 * math.log10(e_l / e_r))
        stereo = {
            "correlation": corr,
            "side_mid_db": side_mid_db,
            "mono_fold_loss_db": mono_loss_db,
            "balance_db": balance_db,
            "rms_mid_dbfs": _db_amp(math.sqrt(e_mid)) if e_mid > 0 else None,
            "rms_side_dbfs": _db_amp(math.sqrt(e_side)) if e_side > 0 else None,
        }

    spectral = _spectral_report(data, sr)

    warnings: list[str] = []
    if clip_count > 0:
        warnings.append(f"clipping: {clip_count} samples at or above {CLIP_THRESHOLD:.4f} FS")
    if true_peak is not None and true_peak > -1.0:
        warnings.append(f"true peak is above -1 dBTP ({true_peak:.2f} dBTP)")
    if stereo and stereo["mono_fold_loss_db"] is not None and stereo["mono_fold_loss_db"] < -2.0:
        warnings.append(
            f"mono fold-down loses {abs(stereo['mono_fold_loss_db']):.1f} dB (possible phase issue)"
        )
    if stereo and stereo["correlation"] is not None and stereo["correlation"] < 0.2:
        warnings.append(f"low stereo correlation ({stereo['correlation']:.2f})")
    max_dc = max((abs(v) for v in dc_offsets if v is not None), default=0.0)
    if max_dc > 1e-3:
        warnings.append(f"DC offset {max_dc:.4f} FS")
    if integrated is not None and integrated > -9.0:
        warnings.append(f"very loud integrated loudness ({integrated:.2f} LUFS)")

    out: dict[str, Any] = {
        "file": file,
        "duration_s": _finite(n / sr),
        "sample_rate": int(sr),
        "channels": int(channels),
        "frames": int(n),
        "peak_dbfs": peak_db,
        "true_peak_dbtp": true_peak,
        "rms_dbfs": rms_db,
        "crest_db": crest_db,
        "lufs_integrated": integrated,
        "lra_db": lra,
        "peak_to_loudness_db": peak_to_loudness,
        "clip_count": clip_count,
        "clip_threshold_fs": CLIP_THRESHOLD,
        "dc_offset": dc_offsets,
        "dc_offset_max_abs": _finite(max_dc),
        "silence_ratio": silence_ratio,
        "channel_rms_dbfs": channel_rms,
        "channel_peak_dbfs": channel_peak,
        "stereo": stereo,
        "spectral_centroid_hz": spectral["spectral_centroid_hz"],
        "bands": spectral["bands"],
        "warnings": warnings,
    }
    return out


# --------------------------------------------------------------------------- plots


def _lazy_pyplot():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _title_for(path: str | Path, title: str | None) -> str:
    return title if title else Path(path).name


def plot_waveform_and_levels(
    data: np.ndarray,
    sr: int,
    out_path: str | Path,
    *,
    title: str | None = None,
    max_points: int = 3000,
) -> Path:
    plt = _lazy_pyplot()
    data = np.asarray(data, dtype=np.float64)
    if data.ndim == 1:
        data = data[:, None]
    n, channels = data.shape
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if n == 0:
        raise ValueError("cannot plot empty audio")

    fig, (ax_wave, ax_rms) = plt.subplots(
        2, 1, figsize=(13, 6.2), sharex=True, gridspec_kw={"height_ratios": [2.1, 1.0]}
    )

    width = max(1, int(math.ceil(n / max_points)))
    usable = (n // width) * width
    t_edges = np.arange(0, usable + 1, width) / sr
    t_mid = (t_edges[:-1] + t_edges[1:]) / 2.0
    colors = ["#2b6cb0", "#c05621", "#2f855a", "#6b46c1"]
    for ch in range(min(channels, 4)):
        x = data[:usable, ch].reshape(-1, width)
        lo = x.min(axis=1)
        hi = x.max(axis=1)
        ax_wave.fill_between(t_mid, lo, hi, color=colors[ch % len(colors)], alpha=0.55 if channels <= 2 else 0.35, linewidth=0, label=f"ch{ch + 1}")
    ax_wave.set_ylim(-1.05, 1.05)
    ax_wave.set_ylabel("Amplitude (FS)")
    ax_wave.grid(True, alpha=0.25)
    ax_wave.legend(loc="upper right", fontsize=8, frameon=False, ncol=min(channels, 4))
    ax_wave.set_title(_title_for(out_path, title))

    # Short-term RMS (50 ms windows) of the mono sum, plus per-channel for mono.
    win = max(1, int(round(0.05 * sr)))
    mono = data.mean(axis=1)
    for label, sig, color in [("mono", mono, "#1a202c")] + (
        [(f"ch{c + 1}", data[:, c], colors[c % len(colors)]) for c in range(min(channels, 2))]
        if channels == 2
        else []
    ):
        m = (len(sig) // win) * win
        if m < win:
            continue
        blocks = sig[:m].reshape(-1, win)
        rms = np.sqrt(np.mean(blocks * blocks, axis=1))
        db = 20.0 * np.log10(np.maximum(rms, 1e-9))
        t = (np.arange(len(db)) + 0.5) * win / sr
        ax_rms.plot(t, db, color=color, linewidth=1.2, label=label, alpha=0.9)
    ax_rms.set_ylim(-72, 3)
    ax_rms.set_ylabel("RMS (dBFS)")
    ax_rms.set_xlabel("Time (s)")
    ax_rms.grid(True, alpha=0.25)
    ax_rms.legend(loc="lower right", fontsize=8, frameon=False, ncol=3)
    ax_rms.set_xlim(0, n / sr)

    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)
    return out_path


def plot_spectrogram(
    data: np.ndarray,
    sr: int,
    out_path: str | Path,
    *,
    title: str | None = None,
) -> Path:
    plt = _lazy_pyplot()
    from matplotlib.colors import Normalize

    data = np.asarray(data, dtype=np.float64)
    if data.ndim == 1:
        data = data[:, None]
    n = data.shape[0]
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if n < 256:
        raise ValueError("audio is too short for a spectrogram")
    mono = data.mean(axis=1)
    nperseg = int(min(4096, n))
    nperseg = max(256, nperseg - (nperseg % 2))
    if nperseg > n:
        nperseg = n
    nfft = max(nperseg, 4096)
    f, t, sxx = signal.spectrogram(
        mono,
        fs=sr,
        window="hann",
        nperseg=nperseg,
        noverlap=int(nperseg * 0.75),
        nfft=nfft,
        detrend=False,
        scaling="density",
        mode="psd",
    )
    db = 10.0 * np.log10(np.maximum(sxx, 1e-20))
    vmax = float(np.percentile(db, 99.9))
    vmin = vmax - 90.0

    fig, ax = plt.subplots(figsize=(13, 6.4))
    mesh = ax.pcolormesh(t, f, db, shading="auto", cmap="magma", norm=Normalize(vmin=vmin, vmax=vmax))
    ax.set_yscale("log")
    ax.set_ylim(20.0, min(20000.0, sr / 2.0))
    ax.set_xlim(0.0, n / sr)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Frequency (Hz)")
    ax.set_title(_title_for(out_path, title))
    ax.grid(True, which="major", color="white", alpha=0.12, linewidth=0.6)
    cbar = fig.colorbar(mesh, ax=ax, pad=0.01)
    cbar.set_label("Level (dB/Hz, relative)")
    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)
    return out_path


def plot_spectrum(
    data: np.ndarray,
    sr: int,
    out_path: str | Path,
    *,
    title: str | None = None,
) -> Path:
    plt = _lazy_pyplot()
    data = np.asarray(data, dtype=np.float64)
    if data.ndim == 1:
        data = data[:, None]
    n = data.shape[0]
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if n < 64:
        raise ValueError("audio is too short for a spectrum")
    nperseg = int(min(8192, n))
    nperseg = max(256, nperseg - (nperseg % 2))
    if nperseg > n:
        nperseg = n
    f, p = _welch(data[:, 0], sr, nperseg)
    psd = p.copy()
    for ch in range(1, data.shape[1]):
        _, p = _welch(data[:, ch], sr, nperseg)
        psd += p
    db = 10.0 * np.log10(np.maximum(psd, 1e-20))

    fig, ax = plt.subplots(figsize=(13, 5.4))
    ax.semilogx(f, db, color="#2b6cb0", linewidth=1.4)
    for i, (name, lo, hi) in enumerate(BANDS):
        if lo < sr / 2:
            ax.axvline(lo, color="gray", alpha=0.25, linewidth=0.7)
    ax.set_xlim(20.0, min(20000.0, sr / 2.0))
    top = float(np.max(db))
    ax.set_ylim(top - 60.0, top + 5.0)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("PSD (dB/Hz, sum of channels)")
    ax.set_title(_title_for(out_path, title))
    ax.grid(True, which="both", alpha=0.2)
    fig.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)
    return out_path


# --------------------------------------------------------------------------- files


def analyze_file(
    path: str | Path,
    *,
    report_dir: str | Path | None = None,
    make_plots: bool = True,
    title: str | None = None,
) -> dict[str, Any]:
    """Analyze one audio file. If make_plots/report_dir is given, write JSON + PNGs.

    Returns the metrics dictionary. When reports are written, the dictionary
    gains ``plots`` (paths) and ``report_json`` (path).
    """

    src = Path(path).expanduser().resolve()
    data, sr = read_audio(src)
    metrics = analyze_audio(data, sr, file=str(src))
    if not make_plots and report_dir is None:
        return metrics

    out_dir = Path(report_dir).expanduser().resolve() if report_dir is not None else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    base = src.stem
    plots: dict[str, str] = {}
    if make_plots:
        plots["waveform"] = str(plot_waveform_and_levels(data, sr, out_dir / f"{base}.waveform.png", title=title))
        try:
            plots["spectrogram"] = str(plot_spectrogram(data, sr, out_dir / f"{base}.spectrogram.png", title=title))
            plots["spectrum"] = str(plot_spectrum(data, sr, out_dir / f"{base}.spectrum.png", title=title))
        except ValueError:
            pass
    metrics["plots"] = plots
    report_path = out_dir / f"{base}.analysis.json"
    metrics["report_json"] = str(report_path)
    report_path.write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return metrics


def analyze_files(
    paths: Iterable[str | Path],
    *,
    report_dir: str | Path | None = None,
    make_plots: bool = True,
) -> list[dict[str, Any]]:
    return [analyze_file(p, report_dir=report_dir, make_plots=make_plots) for p in paths]


def format_metrics(metrics: dict[str, Any]) -> str:
    """Human-readable summary for CLI output."""

    def f(v: Any, fmt: str = ".2f", suffix: str = "") -> str:
        return "n/a" if v is None else (format(v, fmt) + suffix)

    lines = [
        f"File: {metrics.get('file')}",
        f"Format: {metrics.get('sample_rate')} Hz, {metrics.get('channels')} ch, {metrics.get('frames')} frames, {f(metrics.get('duration_s'), '.2f', ' s')}",
        "",
        "Level / loudness",
        f"  Sample peak:     {f(metrics.get('peak_dbfs'), '.2f', ' dBFS')}",
        f"  True peak (4x):  {f(metrics.get('true_peak_dbtp'), '.2f', ' dBTP')}",
        f"  RMS:             {f(metrics.get('rms_dbfs'), '.2f', ' dBFS')}",
        f"  Crest:           {f(metrics.get('crest_db'), '.2f', ' dB')}",
        f"  Integrated:      {f(metrics.get('lufs_integrated'), '.2f', ' LUFS')}",
        f"  LRA (approx.):   {f(metrics.get('lra_db'), '.2f', ' LU')}",
        f"  Peak - LUFS:     {f(metrics.get('peak_to_loudness_db'), '.2f', ' dB')}",
        f"  Clipping:        {metrics.get('clip_count')} samples >= {metrics.get('clip_threshold_fs')} FS",
        f"  Silence ratio:   {f((metrics.get('silence_ratio') or 0) * 100 if metrics.get('silence_ratio') is not None else None, '.1f', ' %')}",
        f"  DC max abs:      {f(metrics.get('dc_offset_max_abs'), '.5f')}",
    ]
    stereo = metrics.get("stereo")
    if stereo:
        lines += [
            "",
            "Stereo",
            f"  Correlation:     {f(stereo.get('correlation'), '.3f')}",
            f"  Side/Mid:        {f(stereo.get('side_mid_db'), '.2f', ' dB')}",
            f"  Mono fold loss:  {f(stereo.get('mono_fold_loss_db'), '.2f', ' dB')}",
            f"  Balance L/R:     {f(stereo.get('balance_db'), '.2f', ' dB')}",
        ]
    bands = metrics.get("bands") or []
    if bands:
        lines += ["", "Bands (relative energy)       share     level      corr"]
        for b in bands:
            lines.append(
                f"  {b['name']:<11} {b['low_hz']:>6.0f}-{b['high_hz']:<6.0f} "
                f"{f(b.get('energy_pct'), '6.2f', '%')}  {f(b.get('energy_db_rel'), '7.2f', ' dB')}  {f(b.get('correlation'), '6.3f')}"
            )
    if metrics.get("warnings"):
        lines += ["", "Warnings:"] + [f"  - {w}" for w in metrics["warnings"]]
    if metrics.get("report_json"):
        lines += ["", f"JSON report: {metrics['report_json']}"]
    plots = metrics.get("plots") or {}
    if plots:
        lines.append("Plots:")
        for k, v in plots.items():
            lines.append(f"  {k}: {v}")
    return "\n".join(lines)
