"""Forecast metrics and the Diebold-Mariano test (PROJECT_PLAN.md §11)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats


def mae(y, p) -> float:
    return float(np.mean(np.abs(np.asarray(y) - np.asarray(p))))


def rmse(y, p) -> float:
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(p)) ** 2)))


def bias(y, p) -> float:
    return float(np.mean(np.asarray(p) - np.asarray(y)))


def coverage(y, lo, hi) -> float:
    y, lo, hi = map(lambda a: np.asarray(a, dtype=float), (y, lo, hi))
    ok = ~np.isnan(lo) & ~np.isnan(hi)
    return float(np.mean((y[ok] >= lo[ok]) & (y[ok] <= hi[ok]))) if ok.any() else np.nan


def seasonal_naive_scale(history: pd.DataFrame) -> float:
    """MASE denominator: in-sample MAE of the seasonal-naive forecast over the training period."""
    h = history.dropna(subset=["y_target", "cases_same_week_last_year"])
    return mae(h.y_target, h.cases_same_week_last_year)


def diebold_mariano(e_model, e_bench, h: int = 1) -> tuple[float, float]:
    """DM test on absolute-error loss with the Harvey-Leybourne-Newbold small-sample correction.
    Negative statistic => model has lower loss than the benchmark. Two-sided p-value.
    e_* : forecast errors aligned in time (here: weekly mean error across districts)."""
    d = np.abs(np.asarray(e_model)) - np.abs(np.asarray(e_bench))
    d = d[~np.isnan(d)]
    n = len(d)
    if n < 10:
        return np.nan, np.nan
    dbar = d.mean()
    # long-run variance with h-1 autocovariance lags (h=1 -> sample variance)
    gamma0 = np.mean((d - dbar) ** 2)
    lrv = gamma0 + 2 * sum(np.mean((d[k:] - dbar) * (d[:-k] - dbar)) for k in range(1, h))
    dm = dbar / np.sqrt(lrv / n)
    hln = np.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    stat = dm * hln
    p = 2 * stats.t.sf(np.abs(stat), df=n - 1)
    return float(stat), float(p)
