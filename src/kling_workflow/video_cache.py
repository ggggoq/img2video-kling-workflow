from __future__ import annotations

import hashlib
import json
import math
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from PIL import Image


_ANALYSIS_FIELDS = frozenset(
    {
        "status",
        "sha256",
        "backend_name",
        "frame_count",
        "fps",
        "width",
        "height",
        "duration_seconds",
        "sample_timestamps",
        "scene_boundaries",
        "contact_sheet",
        "absolute_path",
        "file_size_bytes",
        "mtime_ns",
        "aspect_ratio",
        "decode_status",
        "key_frames",
        "action_timeline",
        "shot_table",
        "camera_angle",
        "person_orientation",
        "transitions",
        "final_conclusion",
        "semantic_analysis_status",
        "semantic_review",
    }
)


@dataclass(frozen=True)
class CacheLookup:
    hit: bool
    record: dict[str, object] | None = None

    @property
    def semantic_hit(self) -> bool:
        return self.hit and isinstance(self.record, Mapping) and self.record.get("semantic_analysis_status") == "semantic_complete"


class VideoAnalysisCache:
    """Content-addressed local cache for reusable video analysis evidence."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def load(
        self,
        video_path: str | Path,
        analysis_version: str,
        decode_config: Mapping[str, object],
    ) -> CacheLookup:
        if not isinstance(analysis_version, str) or not analysis_version.strip():
            return CacheLookup(False)
        source = Path(video_path)
        try:
            digest = _sha256_file(source)
            key = _cache_key(digest, analysis_version, decode_config)
            entry_path = self.root / f"{key}.json"
            metadata = entry_path.lstat()
            if not stat.S_ISREG(metadata.st_mode):
                return CacheLookup(False)
            entry = json.loads(entry_path.read_text(encoding="utf-8"))
            if (
                not isinstance(entry, dict)
                or entry.get("schema_version") != 1
                or entry.get("source_sha256") != digest
                or entry.get("analysis_version") != analysis_version
                or entry.get("decode_config") != _normalize_config(decode_config)
            ):
                return CacheLookup(False)
            record = entry.get("record")
            if not _is_complete_record(record, digest):
                return CacheLookup(False)
            sheet = Path(str(record["contact_sheet"]))
            sheet_metadata = sheet.lstat()
            if not stat.S_ISREG(sheet_metadata.st_mode):
                return CacheLookup(False)
            try:
                sheet.resolve(strict=True).relative_to(self.root.resolve(strict=True))
                with Image.open(sheet) as image:
                    image.verify()
            except (OSError, RuntimeError, ValueError):
                return CacheLookup(False)
            bound = dict(record)
            source_stat = source.stat()
            bound.update(
                {
                    "path": str(source.resolve(strict=True)),
                    "absolute_path": str(source.resolve(strict=True)),
                    "file_size_bytes": int(source_stat.st_size),
                    "mtime_ns": int(source_stat.st_mtime_ns),
                }
            )
            return CacheLookup(True, bound)
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            return CacheLookup(False)

    def store(
        self,
        record: object,
        analysis_version: str,
        decode_config: Mapping[str, object],
    ) -> Path:
        value = record.to_dict() if callable(getattr(record, "to_dict", None)) else record
        if not isinstance(value, Mapping):
            raise ValueError("video analysis cache record must be a mapping")
        normalized = dict(value)
        source_path = Path(str(normalized.get("path", "")))
        digest = _sha256_file(source_path)
        if not _is_complete_record(normalized, digest):
            raise ValueError("video analysis cache record is incomplete or stale")
        source_stat = source_path.stat()
        if (
            normalized.get("absolute_path") != str(source_path.resolve(strict=True))
            or normalized.get("file_size_bytes") != source_stat.st_size
            or normalized.get("mtime_ns") != source_stat.st_mtime_ns
        ):
            raise ValueError("video analysis cache source identity metadata is stale")
        if not isinstance(analysis_version, str) or not analysis_version.strip():
            raise ValueError("analysis_version must be non-empty")
        config = _normalize_config(decode_config)
        key = _cache_key(digest, analysis_version, config)
        source_sheet = Path(str(normalized["contact_sheet"]))
        sheet_bytes = source_sheet.read_bytes()
        if not sheet_bytes:
            raise ValueError("video analysis cache contact sheet is empty")

        self.root.mkdir(parents=True, exist_ok=True)
        sheet_path = self.root / f"{key}.png"
        entry_path = self.root / f"{key}.json"
        if not sheet_path.exists():
            _write_exclusive(sheet_path, sheet_bytes)
        cached_record = dict(normalized)
        cached_record["contact_sheet"] = str(sheet_path)
        entry = {
            "schema_version": 1,
            "source_sha256": digest,
            "analysis_version": analysis_version,
            "decode_config": config,
            "record": cached_record,
        }
        payload = json.dumps(
            entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        if not entry_path.exists():
            _write_exclusive(entry_path, payload)
        return entry_path


def _normalize_config(config: Mapping[str, object]) -> dict[str, object]:
    if not isinstance(config, Mapping):
        raise ValueError("decode_config must be a mapping")
    normalized = json.loads(
        json.dumps(config, ensure_ascii=False, sort_keys=True, allow_nan=False)
    )
    if not isinstance(normalized, dict):
        raise ValueError("decode_config must be a mapping")
    return normalized


def _cache_key(
    digest: str, analysis_version: str, decode_config: Mapping[str, object]
) -> str:
    basis = json.dumps(
        [digest, analysis_version, _normalize_config(decode_config)],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(basis).hexdigest()


def _is_complete_record(record: object, expected_digest: str) -> bool:
    if not isinstance(record, Mapping) or not _ANALYSIS_FIELDS <= set(record):
        return False
    if record.get("status") != "success" or record.get("sha256") != expected_digest:
        return False
    numeric_fields = ("frame_count", "fps", "width", "height", "duration_seconds")
    if any(
        isinstance(record.get(field), bool)
        or not isinstance(record.get(field), (int, float))
        or not math.isfinite(float(record.get(field)))
        or record.get(field) <= 0
        for field in numeric_fields
    ):
        return False
    if any(
        not isinstance(record.get(field), int) or isinstance(record.get(field), bool)
        for field in ("frame_count", "width", "height")
    ):
        return False
    if not isinstance(record.get("sample_timestamps"), list) or not isinstance(
        record.get("scene_boundaries"), list
    ):
        return False
    if not isinstance(record.get("backend_name"), str) or not record["backend_name"].strip():
        return False
    absolute_path = record.get("absolute_path")
    if not isinstance(absolute_path, str) or not Path(absolute_path).is_absolute():
        return False
    for field in ("file_size_bytes", "mtime_ns"):
        value = record.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return False
    aspect_ratio = record.get("aspect_ratio")
    if (
        isinstance(aspect_ratio, bool)
        or not isinstance(aspect_ratio, (int, float))
        or not math.isfinite(float(aspect_ratio))
        or aspect_ratio <= 0
        or not math.isclose(float(aspect_ratio), record["width"] / record["height"], rel_tol=0, abs_tol=1e-9)
    ):
        return False
    if record.get("decode_status") != "complete":
        return False
    semantic_status = record.get("semantic_analysis_status")
    semantic_review = record.get("semantic_review")
    if semantic_status not in {"semantic_pending", "semantic_complete"} or not isinstance(semantic_review, Mapping):
        return False
    if not all(isinstance(record.get(field), list) for field in (
        "key_frames", "action_timeline", "shot_table"
    )):
        return False
    for field in ("camera_angle", "person_orientation", "transitions", "final_conclusion"):
        if not isinstance(record.get(field), str) or not record[field].strip():
            return False
    if semantic_status == "semantic_complete":
        required = {"动作时间轴", "分镜表", "镜头角度", "人物朝向", "衔接", "最终结论"}
        if set(semantic_review) != required or any(
            not isinstance(value, (str, list, dict)) or not value
            or "待人工语义分析" in str(value) or "待复核" in str(value)
            for value in semantic_review.values()
        ):
            return False
        if any(
            "待人工语义分析" in str(record[field]) or "待复核" in str(record[field])
            for field in ("action_timeline", "shot_table", "camera_angle", "person_orientation", "transitions", "final_conclusion")
        ):
            return False
    for field in ("sample_timestamps", "scene_boundaries"):
        values = record[field]
        if any(
            isinstance(item, bool)
            or not isinstance(item, (int, float))
            or not math.isfinite(float(item))
            or item < 0
            for item in values
        ):
            return False
    return isinstance(record.get("contact_sheet"), str) and bool(record["contact_sheet"])


def _sha256_file(path: Path) -> str:
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode):
        raise OSError("cache source must be a regular local file")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _write_exclusive(path: Path, payload: bytes) -> None:
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        try:
            path.unlink()
        except OSError:
            pass
        raise
