import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pce.dataset import load_dataset  # noqa: E402


@pytest.fixture(scope="session")
def sample_ds():
    return load_dataset(ROOT / "sample_data" / "exports", ROOT / "sample_data" / "company_files")


@pytest.fixture(autouse=True)
def isolated_appdata(tmp_path, monkeypatch):
    """Never touch the real user's settings or logs during tests; never call the real AI."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    for k in ("LLM_API_KEY", "LLM_BASE_URL", "PCE_EXPORTS_DIR", "PCE_COMPANY_DIR", "PCE_USE_SAMPLE", "PCE_LOG_DIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)
