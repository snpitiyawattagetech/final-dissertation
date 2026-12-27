"""Tests for rolling-origin splits and metrics."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.evaluation import metrics as M
from src.evaluation.splits import make_folds, train_rows
from src.evaluation.splits import test_rows as fold_test_rows


@pytest.fixture()
def df():
    origins = pd.date_range("2018-01-01", periods=300, freq="7D")
    rows = [{"district_code": d, "origin_week": o.strftime("%Y-%m-%d"),
             "target_week": (o + pd.Timedelta(days=7)).strftime("%Y-%m-%d"), "y_target": 1.0}
            for d in ("LK-11", "LK-12") for o in origins]
    return pd.DataFrame(rows)


def test_training_never_sees_test_targets(df):
    folds = make_folds(df, "2022-01-03", "2023-12-25", refit_every=4, warmup_weeks=12)
    assert len(folds) > 20
    for f in folds:
        tr, te = train_rows(df, f), fold_test_rows(df, f)
        assert tr.target_week.max() <= f.origin                # everything in training was observable at T0
        assert te.target_week.min() > f.origin                 # every test target is in the future
        assert len(te) == 2 * len(f.test_origins)


def test_folds_are_contiguous_and_non_overlapping(df):
    folds = make_folds(df, "2022-01-03", "2023-12-25", refit_every=4, warmup_weeks=12)
    allo = [o for f in folds for o in f.test_origins]
    assert len(allo) == len(set(allo))
    assert allo == sorted(allo)


def test_expanding_window_grows(df):
    folds = make_folds(df, "2022-01-03", "2023-12-25", refit_every=4, warmup_weeks=12)
    sizes = [len(train_rows(df, f)) for f in folds]
    assert all(b > a for a, b in zip(sizes, sizes[1:]))


def test_sliding_window_fixed_start_moves(df):
    folds = make_folds(df, "2022-01-03", "2023-12-25", 4, 12, window_type="sliding", window_weeks=104)
    assert folds[-1].train_start > folds[0].train_start


def test_basic_metrics():
    y, p = np.array([10, 20, 30]), np.array([12, 18, 33])
    assert M.mae(y, p) == pytest.approx(7 / 3)
    assert M.rmse(y, p) == pytest.approx(np.sqrt((4 + 4 + 9) / 3))
    assert M.bias(y, p) == pytest.approx(1.0)
    assert M.coverage(y, [5, 25, 25], [15, 30, 35]) == pytest.approx(2 / 3)


def test_diebold_mariano_detects_better_model():
    rng = np.random.default_rng(1)
    e_bench = rng.normal(0, 10, 200)
    e_good = rng.normal(0, 5, 200)
    stat, p = M.diebold_mariano(e_good, e_bench)
    assert stat < 0 and p < 0.001
    stat2, p2 = M.diebold_mariano(e_bench, e_bench + rng.normal(0, 0.01, 200))
    assert p2 > 0.05
