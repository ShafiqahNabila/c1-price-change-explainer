import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

SAMPLE_EX = ROOT / "sample_data" / "exports"
SAMPLE_CO = ROOT / "sample_data" / "company_files"


@pytest.fixture(autouse=True)
def offline_settings(tmp_path, monkeypatch):
    """Every test uses the stand-in model (no cost, no network) and a temporary settings file."""
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("PCE_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.delenv("FAKE_MODEL_MODE", raising=False)
    for k in ("SAP_EXPORT_DIR", "COMPANY_FILES_DIR", "USE_SAMPLE_DATA"):
        monkeypatch.delenv(k, raising=False)
    yield


@pytest.fixture(scope="session")
def ds():
    from pce import dataset
    return dataset.load(SAMPLE_EX, SAMPLE_CO)
