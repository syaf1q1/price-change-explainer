"""One settings loader for developers and installed users.

Order: environment variables (and a .env file in the working folder, for developers),
then %APPDATA%\\PriceChangeExplainer\\settings.json (written by the first-run pop-up),
then defaults. Setting names are the same everywhere and match .env.example.
The API key is never written to logs and never sent back to the browser in full.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "PriceChangeExplainer"
KEYS = ["LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_TIMEOUT_SECONDS", "LLM_MAX_RETRIES",
        "LLM_PRICE_IN_PER_MTOK", "LLM_PRICE_OUT_PER_MTOK", "LLM_DAILY_CALL_LIMIT",
        "PCE_EXPORTS_DIR", "PCE_COMPANY_DIR", "PCE_USE_SAMPLE", "PCE_PORT", "PCE_LOG_DIR"]
DEFAULTS = {"LLM_MODEL": "gpt-4.1-mini", "LLM_BASE_URL": "", "LLM_TIMEOUT_SECONDS": "60", "LLM_MAX_RETRIES": "2",
            "LLM_PRICE_IN_PER_MTOK": "0.40", "LLM_PRICE_OUT_PER_MTOK": "1.60", "LLM_DAILY_CALL_LIMIT": "300",
            "PCE_PORT": "8765", "PCE_USE_SAMPLE": "0"}


def app_root() -> Path:
    """Folder holding the program (and sample_data). Works from source and from PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings_path() -> Path:
    return data_dir() / "settings.json"


def _read_dotenv(path: Path) -> dict:
    out = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if v[:1] in ('"', "'") and v[0] in v[1:]:
            v = v[1:v.index(v[0], 1)]          # quoted value: keep everything inside the quotes
        else:
            v = "" if v.startswith("#") else re.split(r"\s#", v, maxsplit=1)[0].strip()  # drop "  # comment"
        out[k.strip()] = v
    return out


@dataclass
class Settings:
    values: dict = field(default_factory=dict)
    origin: dict = field(default_factory=dict)   # where each value came from: env | settings.json | default

    def get(self, key: str, default: str | None = None) -> str | None:
        v = self.values.get(key)
        return v if v not in (None, "") else default

    @property
    def api_key(self) -> str | None:
        return self.get("LLM_API_KEY")

    @property
    def model(self) -> str:
        return self.get("LLM_MODEL", DEFAULTS["LLM_MODEL"])

    def masked_key(self) -> str:
        k = self.api_key
        return ("•" * 8 + k[-4:]) if k and len(k) > 8 else ("set" if k else "not set")

    @property
    def use_sample(self) -> bool:
        return str(self.get("PCE_USE_SAMPLE", "0")).lower() in {"1", "true", "yes"}

    def folders(self) -> tuple[Path | None, Path | None]:
        if self.use_sample:
            root = app_root() / "sample_data"
            return root / "exports", root / "company_files"
        e, c = self.get("PCE_EXPORTS_DIR"), self.get("PCE_COMPANY_DIR")
        return (Path(e) if e else None, Path(c) if c else None)

    @property
    def complete(self) -> bool:
        e, c = self.folders()
        return bool(self.api_key) and e is not None and c is not None

    def log_dir(self) -> Path:
        d = Path(self.get("PCE_LOG_DIR") or (data_dir() / "logs"))
        d.mkdir(parents=True, exist_ok=True)
        return d


def load_settings(env_file: Path | None = None) -> Settings:
    s = Settings()
    stored = {}
    p = settings_path()
    if p.is_file():
        try:
            stored = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            stored = {}
    dotenv = _read_dotenv(env_file or Path.cwd() / ".env")
    for k in KEYS:
        if os.environ.get(k):
            s.values[k], s.origin[k] = os.environ[k], "env"
        elif dotenv.get(k):
            s.values[k], s.origin[k] = dotenv[k], "env"
        elif stored.get(k) not in (None, ""):
            s.values[k], s.origin[k] = str(stored[k]), "settings.json"
        elif k in DEFAULTS:
            s.values[k], s.origin[k] = DEFAULTS[k], "default"
    return s


def save_settings(updates: dict) -> None:
    """Write only known keys to the user's settings.json (never to the install folder)."""
    p = settings_path()
    current = {}
    if p.is_file():
        try:
            current = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            current = {}
    for k, v in updates.items():
        if k in KEYS:
            current[k] = v
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
    tmp.replace(p)
