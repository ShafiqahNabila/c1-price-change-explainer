"""One settings loader for everyone.

Order: environment variables (developers, .env) first, then the user's settings.json
(installed program, written by the first-run pop-up). Setting names are the same in
both places and in .env.example.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "PriceChangeExplainer"
KEYS = ["LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_PROVIDER", "LLM_TIMEOUT_SECONDS",
        "SAP_EXPORT_DIR", "COMPANY_FILES_DIR", "USE_SAMPLE_DATA", "LOG_DIR", "DAILY_AI_CALL_LIMIT"]
DEFAULTS = {
    "LLM_MODEL": "gpt-5-mini",
    "LLM_BASE_URL": "https://api.openai.com/v1",
    "LLM_PROVIDER": "openai",
    "LLM_TIMEOUT_SECONDS": "40",
    "USE_SAMPLE_DATA": "false",
    "DAILY_AI_CALL_LIMIT": "200",
}


def bundle_dir() -> Path:
    """Folder holding read-only program files (prompts, sample data, templates)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def user_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_NAME


def settings_path() -> Path:
    override = os.environ.get("PCE_SETTINGS_FILE")
    return Path(override) if override else user_data_dir() / "settings.json"


def _load_dotenv():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    if not getattr(sys, "frozen", False):
        load_dotenv(bundle_dir() / ".env", override=False)


def read_settings_file() -> dict:
    path = settings_path()
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return {k: str(v) for k, v in data.items() if k in KEYS and v is not None}
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def get_settings() -> dict:
    _load_dotenv()
    file_values = read_settings_file()
    out = {}
    for k in KEYS:
        env = os.environ.get(k)
        out[k] = env if env not in (None, "") else file_values.get(k, DEFAULTS.get(k, ""))
    return out


def save_settings(values: dict) -> Path:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    current = read_settings_file()
    current.update({k: str(v) for k, v in values.items() if k in KEYS})
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    return path


def is_configured(s: dict | None = None) -> bool:
    s = s or get_settings()
    has_data = s.get("USE_SAMPLE_DATA", "").lower() == "true" or (s.get("SAP_EXPORT_DIR") and s.get("COMPANY_FILES_DIR"))
    has_ai = bool(s.get("LLM_API_KEY")) or s.get("LLM_PROVIDER") == "fake"
    return bool(has_data and has_ai)


def data_dirs(s: dict | None = None) -> tuple[Path, Path]:
    s = s or get_settings()
    if s.get("USE_SAMPLE_DATA", "").lower() == "true":
        base = bundle_dir() / "sample_data"
        return base / "exports", base / "company_files"
    return Path(s.get("SAP_EXPORT_DIR", "")), Path(s.get("COMPANY_FILES_DIR", ""))


def log_dir(s: dict | None = None) -> Path:
    s = s or get_settings()
    if s.get("LOG_DIR"):
        return Path(s["LOG_DIR"])
    if getattr(sys, "frozen", False):
        return user_data_dir() / "logs"
    return bundle_dir() / "logs"


def mask(key: str) -> str:
    return ("•" * 8 + key[-4:]) if key and len(key) > 4 else ("•" * 8 if key else "")
