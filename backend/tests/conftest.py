import os
import sys

import pytest

SRC = os.path.join(os.path.dirname(__file__), "..", "src")
sys.path.insert(0, os.path.abspath(SRC))


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    """Every test starts in local mode with no API key and an isolated store dir."""
    monkeypatch.setenv("DHOOP_LOCAL", "1")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("MODEL_ID", raising=False)
    monkeypatch.delenv("MODEL_FALLBACKS", raising=False)
    monkeypatch.setenv("DHOOP_LOCAL_STORE", str(tmp_path / "store.json"))
    yield
