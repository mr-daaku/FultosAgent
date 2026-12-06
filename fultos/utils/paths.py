"""Project path helpers — every runtime path derives from the repo root.

No hard-coded absolute paths anywhere else in the codebase; import from here.
"""

from __future__ import annotations

from pathlib import Path

#: Repository root (…/FultosAgent), derived from this file's location.
PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]

CONFIG_DIR: Path = PROJECT_ROOT / "config"
DATA_DIR: Path = PROJECT_ROOT / "data"
LOGS_DIR: Path = PROJECT_ROOT / "logs"
ASSETS_DIR: Path = PROJECT_ROOT / "assets"
SCRIPTS_DIR: Path = PROJECT_ROOT / "scripts"

ENV_FILE: Path = PROJECT_ROOT / ".env"
SETTINGS_FILE: Path = CONFIG_DIR / "settings.yaml"
PERMISSIONS_FILE: Path = CONFIG_DIR / "permissions.yaml"
MODELS_FILE: Path = PROJECT_ROOT / "models.json"
MCP_SERVERS_FILE: Path = PROJECT_ROOT / "mcp_servers.json"

# Sub-folders of data/ (see 07_FILE_TREE + 04_DATABASE §2)
_DATA_SUBDIRS = ("screenshots", "artifacts", "backups", "inbox", "downloads", "traces")


def ensure_runtime_dirs() -> None:
    """Create runtime directories (data/*, logs/) if missing. Safe to call often."""
    for sub in _DATA_SUBDIRS:
        (DATA_DIR / sub).mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def log_file(category: str) -> Path:
    """Path of the per-category log file, e.g. logs/mouse.log."""
    return LOGS_DIR / f"{category}.log"


def screenshot_dir(date_str: str) -> Path:
    """Dated screenshot folder: data/screenshots/<YYYY-MM-DD>/ (created on demand)."""
    path = DATA_DIR / "screenshots" / date_str
    path.mkdir(parents=True, exist_ok=True)
    return path


def artifact_dir(task_id: str) -> Path:
    """Per-task artifact folder: data/artifacts/<task_id>/ (created on demand)."""
    path = DATA_DIR / "artifacts" / task_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_file(relative: str = "data/fultos.db") -> Path:
    """Resolve the configured (relative) DB path against the project root."""
    path = Path(relative)
    return path if path.is_absolute() else PROJECT_ROOT / path
