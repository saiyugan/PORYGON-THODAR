"""ECG R-peak detection and time-domain HRV (offline research analysis).

* :func:`detect_r_peaks` - a Pan-Tompkins-style detector (band-pass 5-15 Hz,
  derivative, squaring, 150 ms moving-window integration, adaptive threshold,
  200 ms refractory period), then each peak is moved to the largest absolute
  band-passed sample within +-75 ms. Works on any sampling rate >= 100 Hz.
* :func:`match_peaks` - sensitivity / positive predictivity against reference
  beat annotations (150 ms tolerance, as in the usual ANSI/AAMI EC57 practice).
* :func:`hrv_time_domain` - SDNN, RMSSD, pNN50, mean NN, mean HR from
  NORMAL-TO-NORMAL intervals only. Requires at least ``min_duration_s`` of
  clean NN data (default 120 s; 300 s is the conventional short-term length and
  is flagged when not met). Never computed from averaged heart-rate values.

Not a medical device. Detector quality must be checked on annotated data
before trusting it on a new dataset (the pipeline does this on MIT-BIH).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional, Sequence

import numpy as np
from scipy.signal import butter, filtfilt, find_peaks


def _bandpass(x: np.ndarray, fs: float, lo: float = 5.0, hi: float = 15.0) -> np.ndarray:
    b, a = butter(2, [lo / (fs / 2), hi / (fs / 2)], btype="band")
    return filtfilt(b, a, x)


def detect_r_peaks(ecg: Sequence[float], fs: float) -> np.ndarray:
    x = np.asarray(ecg, float)
    if fs < 100:
        raise ValueError("sampling rate must be >= 100 Hz for R-peak detection")
    x = np.nan_to_num(x - np.nanmedian(x))
    bp = _bandpass(x, fs)
    d = np.gradient(bp)
    sq = d * d
    w = max(1, int(round(0.150 * fs)))
    mwi = np.convolve(sq, np.ones(w) / w, mode="same")
    refractory = int(round(0.200 * fs))
    # adaptive threshold: 30 % of a robust running peak level (10 s windows)
    seg = int(10 * fs)
    thr = np.empty_like(mwi)
    for i in range(0, len(mwi), seg):
        blk = mwi[i:i + seg]
        thr[i:i + seg] = 0.3 * np.percentile(blk, 98) if blk.size else 0
    cand, _ = find_peaks(mwi, distance=refractory)
    cand = cand[mwi[cand] > thr[cand]]
    half = int(round(0.075 * fs))
    peaks = []
    for c in cand:
        lo, hi = max(0, c - half), min(len(bp), c + half + 1)
        peaks.append(lo + int(np.argmax(np.abs(bp[lo:hi]))))
    peaks = np.unique(np.asarray(peaks, int))
    # enforce refractory after refinement
    keep = [peaks[0]] if peaks.size else []
    for p in peaks[1:]:
        if p - keep[-1] >= refractory:
            keep.append(p)
        elif abs(bp[p]) > abs(bp[keep[-1]]):
            keep[-1] = p
    return np.asarray(keep, int)


@dataclass
class MatchResult:
    reference_beats: int
    detected: int
    true_positive: int
    false_positive: int
    false_negative: int
    sensitivity: Optional[float]
    positive_predictivity: Optional[float]


def match_peaks(detected: np.ndarray, reference: np.ndarray, fs: float, tol_s: float = 0.150) -> MatchResult:
    det = np.sort(np.asarray(detected, int))
    ref = np.sort(np.asarray(reference, int))
    tol = int(round(tol_s * fs))
    used = np.zeros(len(det), bool)
    tp = 0
    j = 0
    for r in ref:
        while j < len(det) and det[j] < r - tol:
            j += 1
        k = j
        best = -1
        while k < len(det) and det[k] <= r + tol:
            if not used[k]:
                best = k
                break
            k += 1
        if best >= 0:
            used[best] = True
            tp += 1
    fp = int((~used).sum())
    fn = int(len(ref) - tp)
    se = tp / len(ref) if len(ref) else None
    ppv = tp / (tp + fp) if (tp + fp) else None
    return MatchResult(len(ref), len(det), tp, fp, fn, se, ppv)


@dataclass
class HRV:
    nn_count: int
    duration_s: float
    mean_nn_ms: Optional[float]
    mean_hr_bpm: Optional[float]
    sdnn_ms: Optional[float]
    rmssd_ms: Optional[float]
    pnn50_pct: Optional[float]
    status: str


def nn_intervals_from_peaks(peaks: np.ndarray, fs: float, labels: Optional[Sequence[str]] = None,
                            normal: str = "N") -> np.ndarray:
    """NN intervals (s). With labels: both beats must be normal. Without labels
    (detected peaks): physiologic range 0.3-2.0 s and successive change <= 20 %
    (a standard artefact/ectopy filter)."""
    p = np.asarray(peaks, float)
    rr = np.diff(p) / fs
    if labels is not None:
        lab = np.asarray(labels)
        ok = (lab[:-1] == normal) & (lab[1:] == normal)
        rr = np.where(ok, rr, np.nan)
    rr = np.where((rr >= 0.3) & (rr <= 2.0), rr, np.nan)
    if labels is None and rr.size > 1:
        prev = np.concatenate([[np.nan], rr[:-1]])
        jump = np.abs(rr - prev) / prev > 0.2
        rr = np.where(jump, np.nan, rr)
    return rr


def hrv_time_domain(nn_s: np.ndarray, min_duration_s: float = 120.0, short_term_s: float = 300.0) -> HRV:
    nn = np.asarray(nn_s, float)
    good = nn[np.isfinite(nn)]
    dur = float(good.sum())
    if good.size < 3 or dur < min_duration_s:
        return HRV(int(good.size), dur, None, None, None, None, None,
                   f"NOT COMPUTED: {dur:.0f} s of clean NN data < {min_duration_s:.0f} s")
    ms = good * 1000.0
    # successive differences only between consecutive valid intervals
    pairs = nn[:-1], nn[1:]
    sd = (pairs[1] - pairs[0]) * 1000.0
    sd = sd[np.isfinite(sd)]
    status = "OK" if dur >= short_term_s else f"OK (shorter than the {short_term_s:.0f} s short-term standard)"
    return HRV(int(good.size), dur, float(ms.mean()), float(60000.0 / ms.mean()), float(ms.std(ddof=1)),
               float(np.sqrt(np.mean(sd ** 2))) if sd.size else None,
               float(np.mean(np.abs(sd) > 50) * 100) if sd.size else None, status)


def as_dict(x) -> dict:
    return asdict(x)
