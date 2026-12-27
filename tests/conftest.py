"""Tests run against the MOCK configuration unless a test asks for another source explicitly
(e.g. config_copy("real")). Synthetic data never reaches the real database."""

import os

os.environ.setdefault("DENGUE_SOURCE", "mock")
