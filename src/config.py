"""Load config/config.yaml and expose project paths.

Two datasets are kept in separate databases (never mixed):
  real  - denguedatahub weekly series 2011-2025 + NASA POWER weather   -> 03_database/dengue_real.db
  mock  - synthetic development data                                   -> 03_database/dengue_mock.db
The active dataset is chosen by (highest priority first): the `source` argument,
the DENGUE_SOURCE environment variable, or `data.source` in config.yaml.
"""

from __future__ import annotations

import copy
import hashlib
import os
import subprocess
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"
PATH_KEYS = ("raw_dir", "dengue_csv", "weather_csv", "weather_extension_csv", "ndcu_dir", "population_dir", "data_dir",
             "reference_dir", "db_path")


@lru_cache(maxsize=None)
def _load(source: str) -> dict:
    with open(CONFIG_PATH) as f:
        cfg = yaml.safe_load(f)
    if source not in cfg["data"]["sources"]:
        raise ValueError(f"Unknown data source '{source}'")
    s = dict(cfg["data"]["sources"][source])
    for k in PATH_KEYS:
        if k in s:
            s[k] = PROJECT_ROOT / s[k]
    cfg["study"] = {**cfg["study"], **s.pop("study")}
    cfg["validation"] = {**cfg["validation"], **s.pop("periods")}
    cfg["data"].update(s)
    cfg["data"]["source"] = source
    # real-data outputs go to the roadmap folders; mock outputs to a clearly separated sub-folder
    sub = "" if source == "real" else f"_{source}"
    cfg["outputs"] = {k: PROJECT_ROOT / v / sub if k != "backup_dir" else PROJECT_ROOT / v
                      for k, v in cfg["outputs"].items()}
    return cfg


def active_source() -> str:
    if os.environ.get("DENGUE_SOURCE"):
        return os.environ["DENGUE_SOURCE"]
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)["data"]["source"]


def load_config(source: str | None = None) -> dict:
    # returned object is shared (cached); callers must not mutate it
    return _load(source or active_source())


@contextmanager
def use_source(source: str):
    """Temporarily switch the active dataset (used by the dashboard to run the pipeline)."""
    old = os.environ.get("DENGUE_SOURCE")
    os.environ["DENGUE_SOURCE"] = source
    try:
        yield load_config(source)
    finally:
        if old is None:
            os.environ.pop("DENGUE_SOURCE", None)
        else:
            os.environ["DENGUE_SOURCE"] = old


def config_copy(source: str | None = None) -> dict:
    return copy.deepcopy(load_config(source))


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return "no-git"


def software_versions() -> dict:
    import platform
    from importlib.metadata import PackageNotFoundError, version
    out = {"python": platform.python_version()}
    for p in ("pandas", "numpy", "scikit-learn", "lightgbm", "statsmodels", "shap", "streamlit", "pdfplumber"):
        try:
            out[p] = version(p)
        except PackageNotFoundError:
            pass
    import sqlite3
    out["sqlite"] = sqlite3.sqlite_version
    return out


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
