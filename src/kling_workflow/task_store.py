import json
import os
from datetime import datetime, timezone
from pathlib import Path

from kling_workflow.models import ProjectPaths, RunRecord, TaskStatus


_RECORD_NAME = "任务记录.json"
_WINDOWS_INVALID_FILENAME_CHARACTERS = frozenset('<>:"/\\|?*')
_WINDOWS_RESERVED_DEVICE_NAMES = frozenset(
    (
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "CONIN$",
        "CONOUT$",
        *(f"COM{digit}" for digit in range(1, 10)),
        *(f"LPT{digit}" for digit in range(1, 10)),
        "COM¹",
        "COM²",
        "COM³",
        "LPT¹",
        "LPT²",
        "LPT³",
    )
)


def _validate_sku_segment(sku: str) -> None:
    if not isinstance(sku, str) or not sku:
        raise ValueError("款号必须是有效的 Windows 单级目录名")

    reserved_stem = sku.split(".", maxsplit=1)[0].rstrip(" .").upper()
    if (
        sku in {".", ".."}
        or sku.endswith((" ", "."))
        or any(
            character in _WINDOWS_INVALID_FILENAME_CHARACTERS
            or ord(character) < 32
            for character in sku
        )
        or reserved_stem in _WINDOWS_RESERVED_DEVICE_NAMES
    ):
        raise ValueError("款号必须是有效的 Windows 单级目录名")


def _atomic_json(path: Path, payload: dict[str, object]) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


class TaskStore:
    def __init__(self, paths: ProjectPaths) -> None:
        self.paths = paths

    def create_run(self, sku: str, *, now: datetime | None = None) -> RunRecord:
        _validate_sku_segment(sku)

        timestamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%S")
        sku_dir = self.paths.results / sku
        sku_dir.mkdir(parents=True, exist_ok=True)
        run_dir = sku_dir / timestamp
        run_dir.mkdir(exist_ok=False)

        record = RunRecord(sku=sku, run_dir=run_dir, status=TaskStatus.ANALYZING)
        _atomic_json(run_dir / _RECORD_NAME, self._payload(record))
        return record

    def load(self, run_dir: Path) -> RunRecord:
        with (run_dir / _RECORD_NAME).open("r", encoding="utf-8") as stream:
            payload = json.load(stream)

        return RunRecord(
            sku=payload["sku"],
            run_dir=run_dir,
            status=TaskStatus(payload["status"]),
            prompt_sha256=payload.get("prompt_sha256"),
            element_external_id=payload.get("element_external_id"),
            element_task_id=payload.get("element_task_id"),
            video_external_id=payload.get("video_external_id"),
            video_task_id=payload.get("video_task_id"),
        )

    def update(
        self,
        run_dir: Path,
        *,
        status: TaskStatus | None = None,
        prompt_sha256: str | None = None,
        element_external_id: str | None = None,
        element_task_id: str | None = None,
        video_external_id: str | None = None,
        video_task_id: str | None = None,
    ) -> RunRecord:
        record = self.load(run_dir)
        for name, value in (
            ("status", status),
            ("prompt_sha256", prompt_sha256),
            ("element_external_id", element_external_id),
            ("element_task_id", element_task_id),
            ("video_external_id", video_external_id),
            ("video_task_id", video_task_id),
        ):
            if value is not None:
                setattr(record, name, value)

        _atomic_json(run_dir / _RECORD_NAME, self._payload(record))
        return record

    @staticmethod
    def _payload(record: RunRecord) -> dict[str, object]:
        return {
            "sku": record.sku,
            "run_dir": str(record.run_dir),
            "status": record.status.value,
            "prompt_sha256": record.prompt_sha256,
            "element_external_id": record.element_external_id,
            "element_task_id": record.element_task_id,
            "video_external_id": record.video_external_id,
            "video_task_id": record.video_task_id,
        }
