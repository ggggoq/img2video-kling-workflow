"""Local media tools and model paths shared by Windows and macOS (2026-12-09)."""

import os
import shutil
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FFMPEG_SETUP_HINT = "找不到 FFmpeg：请加入 PATH，或设置 KLING_FFMPEG 指向可执行文件。"


def resolve_ffmpeg(
    explicit: str | None = None, *, project_root: Path = PROJECT_ROOT
) -> str | None:
    """Find FFmpeg; relative environment and config paths start at the project root."""
    candidates: list[Path] = []
    if isinstance(explicit, str) and explicit.strip():
        candidates.append(Path(explicit.strip()).expanduser())
    configured = os.environ.get("KLING_FFMPEG", "").strip()
    if configured:
        candidates.append(project_root / Path(configured).expanduser())
    config = project_root / "04系统配置" / "ffmpeg路径.txt"
    try:
        lines = config.read_text(encoding="utf-8-sig").splitlines()
        if lines and lines[0].strip():
            candidates.append(project_root / Path(lines[0].strip()).expanduser())
    except (OSError, UnicodeError):
        pass
    candidates.append(project_root / "tools" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate.absolute())
    return shutil.which("ffmpeg")


def require_ffmpeg() -> str:
    binary = resolve_ffmpeg()
    if binary is None:
        raise FileNotFoundError(FFMPEG_SETUP_HINT)
    return binary


def pose_landmarker_path() -> Path:
    configured = os.environ.get("KLING_POSE_MODEL", "").strip()
    if configured:
        model = PROJECT_ROOT / Path(configured).expanduser()
    else:
        model = PROJECT_ROOT / "models" / "pose_landmarker_lite.task"
        if not model.is_file() and os.name == "nt":
            legacy = Path("F:/jp_tmp_frames/models/pose_landmarker_lite.task")
            if legacy.is_file():
                model = legacy
    if not model.is_file():
        raise FileNotFoundError("缺少姿态模型：请放入 models/pose_landmarker_lite.task 或设置 KLING_POSE_MODEL。")
    return model
