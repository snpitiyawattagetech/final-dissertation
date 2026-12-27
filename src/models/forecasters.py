"""The forecasting models (PROJECT_PLAN.md §10), all behind one interface:

    model.fit(train_df)              # rows = (district, origin week) with features + y_target
    model.predict(test_df) -> DataFrame[y_pred, y_lower, y_upper]

`train_df` only ever contains rows whose target week is already observed at the
fold's forecast origin, so no model can see the future.
"""

from __future__ import annotations

import warnings

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from src.features.build import feature_columns, feature_group, uses_unit_identity


def _out(pred, lower=None, upper=None) -> pd.DataFrame:
    pred = np.clip(np.asarray(pred, dtype=float), 0, None)
    return pd.DataFrame({"y_pred": pred,
                         "y_lower": None if lower is None else np.clip(lower, 0, None),
                         "y_upper": upper})


# --------------------------------------------------------------------------- baselines
class SeasonalNaive:
    """y_hat(t+1) = y(t+1-52). Falls back to the last observed week if last year is missing."""
    name, pooled = "seasonal_naive", True

    def fit(self, train): return self

    def predict(self, test):
        return _out(test["cases_same_week_last_year"].fillna(test["cases_current_week"])
                    .fillna(test["cases_rolling_4_week_mean"]))


class Persistence:
    """y_hat(t+1) = y(t). Often the hardest baseline to beat one week ahead."""
    name, pooled = "persistence", True

    def fit(self, train): return self

    def predict(self, test):
        return _out(test["cases_current_week"].fillna(test["cases_rolling_4_week_mean"])
                    .fillna(test["cases_same_week_last_year"]))


# --------------------------------------------------------------------------- tree models
class RandomForestModel:
    """Pooled district-week Random Forest on log1p(y); district one-hot encoded.
    Imputation is fitted inside the pipeline, i.e. on the training fold only."""
    name, pooled = "random_forest", True

    def __init__(self, params: dict, seed: int, feature_set: str | None = None):
        self.params, self.seed, self.feature_set = params, seed, feature_set

    def fit(self, train):
        self.cols = feature_columns(train, self.feature_set)
        self.unit_id = uses_unit_identity(self.feature_set)
        steps = [("num", SimpleImputer(strategy="median", keep_empty_features=True), self.cols)]
        if self.unit_id:
            steps.append(("district", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["district_code"]))
        pre = ColumnTransformer(steps)
        self.pipe = Pipeline([("pre", pre),
                              ("rf", RandomForestRegressor(random_state=self.seed, n_jobs=-1, **self.params))])
        self.pipe.fit(self.design(train), np.log1p(train["y_target"]))
        return self

    def predict(self, test):
        return _out(np.expm1(self.pipe.predict(self.design(test))))

    def design(self, df):   # for explanations
        return df[self.cols + (["district_code"] if self.unit_id else [])]


class LightGBMModel:
    """Pooled gradient boosting (LightGBM). Poisson objective suits count data;
    district is a native categorical feature; NaNs handled natively."""
    name, pooled = "lightgbm", True

    def __init__(self, params: dict, seed: int, feature_set: str | None = None):
        self.params, self.seed, self.feature_set = params, seed, feature_set

    def _X(self, df):
        X = df[self.cols].copy()
        if self.unit_id:
            X["district_code"] = pd.Categorical(df["district_code"], categories=self.districts)
        return X

    def fit(self, train):
        self.cols = feature_columns(train, self.feature_set)
        self.unit_id = uses_unit_identity(self.feature_set)
        self.districts = sorted(train["district_code"].unique())
        self.model = lgb.LGBMRegressor(random_state=self.seed, **self.params)
        self.model.fit(self._X(train), train["y_target"],
                       categorical_feature=["district_code"] if self.unit_id else "auto")
        return self

    def predict(self, test):
        return _out(self.model.predict(self._X(test)))

    def design(self, df):
        return self._X(df)


# --------------------------------------------------------------------------- SARIMAX
class SarimaxModel:
    """Per-district regression with ARIMA errors on log1p(cases).

    Weekly s=52 seasonal ARIMA is slow and unstable, so yearly seasonality is
    captured with Fourier terms of the target week (K harmonics) instead.
    Exogenous weather lags are known at the origin. Parameters are frozen
    between refits; each 1-step forecast conditions on all data up to its origin.
    """
    name, pooled = "sarimax", False

    def __init__(self, params: dict, seed: int, feature_set: str | None = None):
        from src.config import load_config
        self.order = tuple(params["order"])
        self.k = params["fourier_k"]
        groups = set(load_config()["features"]["sets"][feature_set or "full"])
        self.exog_cols = [c for c in params["exog"] if feature_group(c) in groups]   # weather only if in the set

    def _exog(self, df):
        woy = pd.to_datetime(df["target_week"]).dt.isocalendar().week.astype(int).values
        cols = {}
        for k in range(1, self.k + 1):
            cols[f"s{k}"] = np.sin(2 * np.pi * k * (woy - 1) / 52.18)
            cols[f"c{k}"] = np.cos(2 * np.pi * k * (woy - 1) / 52.18)
        X = pd.DataFrame(cols, index=df.index)
        for c in self.exog_cols:
            X[c] = df[c].fillna(self.fill_[c]).values
        X[self.exog_cols] = (X[self.exog_cols] - self.mu_) / self.sd_
        return X

    def fit(self, train):
        from statsmodels.tsa.statespace.sarimax import SARIMAX
        train = train.sort_values("target_week")
        self.exog_cols = [c for c in self.exog_cols if train[c].notna().any()]   # drop weather if absent
        self.fill_ = train[self.exog_cols].mean()
        self.mu_, self.sd_ = self.fill_, train[self.exog_cols].std().replace(0, 1)
        self.y_hist = np.log1p(train["y_target"].values)           # NaN allowed (Kalman filter)
        self.X_hist = self._exog(train)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.res = SARIMAX(self.y_hist, exog=self.X_hist.values, order=self.order, trend="c",
                               enforce_stationarity=False, enforce_invertibility=False).fit(disp=False, maxiter=200)
        self.converged = bool(self.res.mle_retvals.get("converged", True))
        return self

    def predict(self, test, known_actuals: pd.Series | None = None):
        """test rows must be consecutive weeks for ONE district, in order.
        known_actuals[i] = observed y_target of row i (used to update the filter before row i+1)."""
        test = test.sort_values("target_week")
        Xt = self._exog(test).values
        res, preds, lo, hi = self.res, [], [], []
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for i in range(len(test)):
                fc = res.get_forecast(steps=1, exog=Xt[i:i + 1])
                m, ci = fc.predicted_mean[0], fc.conf_int(alpha=0.2)[0]
                preds.append(np.expm1(m)); lo.append(np.expm1(ci[0])); hi.append(np.expm1(ci[1]))
                if i < len(test) - 1:
                    y_new = np.log1p(known_actuals.iloc[i]) if known_actuals is not None else np.nan
                    res = res.append([y_new], exog=Xt[i:i + 1], refit=False)
        return _out(preds, lo, hi)


def make_model(name: str, cfg: dict, feature_set: str | None = None):
    seed = cfg["models"]["seed"]
    fs = feature_set or cfg["features"]["main_set"]
    return {
        "seasonal_naive": lambda: SeasonalNaive(),
        "persistence": lambda: Persistence(),
        "random_forest": lambda: RandomForestModel(cfg["models"]["random_forest"], seed, fs),
        "lightgbm": lambda: LightGBMModel(cfg["models"]["lightgbm"], seed, fs),
        "sarimax": lambda: SarimaxModel(cfg["models"]["sarimax"], seed, fs),
    }[name]()
