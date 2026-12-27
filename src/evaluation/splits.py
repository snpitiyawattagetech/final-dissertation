"""Rolling-origin (expanding-window) fold generator (PROJECT_PLAN.md §11).

For each refit origin T0 (every `refit_every_weeks` weeks inside a phase):
  train = rows whose TARGET week <= T0      (everything observable at T0)
  test  = rows with origin weeks T0, T0+1w, ..., T0+(refit-1)w   (1-step-ahead each)
The model is refitted at each T0 and frozen for the following weeks; features of
each test row only use data up to that row's own origin.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class Fold:
    fold_id: int
    origin: str            # T0 (first forecast origin of the fold)
    train_start: str
    train_end: str         # last target week in training (= T0)
    test_origins: list[str]


def make_folds(df: pd.DataFrame, phase_start: str, phase_end: str, refit_every: int,
               warmup_weeks: int, window_type: str = "expanding", window_weeks: int = 156) -> list[Fold]:
    origins = sorted(df["origin_week"].unique())
    with_data = sorted(df.loc[df["y_target"].notna(), "origin_week"].unique()) if "y_target" in df else origins
    first_usable = with_data[min(warmup_weeks, len(with_data) - 1)]
    phase = [o for o in origins if phase_start <= o and
             (pd.Timestamp(o) + pd.Timedelta(days=7)).strftime("%Y-%m-%d") <= phase_end]
    folds = []
    for i in range(0, len(phase), refit_every):
        t0 = phase[i]
        if window_type == "sliding":
            start = max(first_usable, (pd.Timestamp(t0) - pd.Timedelta(weeks=window_weeks)).strftime("%Y-%m-%d"))
        else:
            start = first_usable
        folds.append(Fold(len(folds) + 1, t0, start, t0, phase[i:i + refit_every]))
    return folds


def train_rows(df: pd.DataFrame, fold: Fold, drop_missing_target: bool = True) -> pd.DataFrame:
    m = (df.origin_week >= fold.train_start) & (df.target_week <= fold.train_end)
    out = df[m]
    return out[out.y_target.notna()] if drop_missing_target else out


def test_rows(df: pd.DataFrame, fold: Fold) -> pd.DataFrame:
    return df[df.origin_week.isin(fold.test_origins)]


def resolve_periods(cfg: dict, df: pd.DataFrame) -> dict[str, str]:
    """Validation/test periods from config (per data source), snapped to the data's own week
    starts (Saturday weeks for the real data). test_end is capped at the last observed target."""
    v = cfg["validation"]
    weeks = pd.Series(sorted(df.target_week.unique()))
    snap = lambda d: weeks[weeks >= d].iloc[0]
    last = df.loc[df.y_target.notna(), "target_week"].max()
    end = weeks[weeks <= min(v["test_end"], last)].iloc[-1]
    return {"validation_start": snap(v["validation_start"]), "test_start": snap(v["test_start"]), "test_end": end}
