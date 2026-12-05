"""Where files live, and the guard that keeps file access inside data/."""

from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_DIR / "data"
BRIDGES_DIR = DATA_DIR / "bridges"


def safe_path(rel_or_abs: str | Path) -> Path:
    """Resolve a path (relative paths are relative to data/) and refuse anything outside data/.

    Use for every path that comes from the model, the cache or the UI.
    """
    p = Path(rel_or_abs)
    resolved = (p if p.is_absolute() else DATA_DIR / p).resolve()
    if not resolved.is_relative_to(DATA_DIR.resolve()):
        raise ValueError(f"Path is outside data/: {rel_or_abs}")
    return resolved


def rel_to_data(p: Path) -> str:
    """Path relative to data/, as stored in citations: 'bridges/docs/...'."""
    return safe_path(p).relative_to(DATA_DIR.resolve()).as_posix()
