from __future__ import annotations

import hashlib
import io
import math
import os
import re
import stat
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps


_ALLOWED_SUFFIXES = frozenset({".mp4", ".mov"})
_SAMPLE_INTERVAL_SECONDS = 1.0
_SCENE_BOUNDARY_THRESHOLD = 0.60
_MIN_SAMPLE_GAP_SECONDS = 0.25
_THUMBNAIL_SIZE = (320, 240)
_SHEET_COLUMNS = 3
_CELL_PADDING = 10
_LABEL_HEIGHT = 28
_SEMANTIC_FIELDS = (
    "动作顺序",
    "朝向变化",
    "景别与机位",
    "运镜方式",
    "剪辑节奏",
    "建议分镜",
    "应避免的动作",
)
_SEMANTIC_INSTRUCTION = (
    "仅根据联系表可见证据分析参考视频；逐个视频记录动作顺序、朝向变化、景别与机位、"
    "运镜方式、剪辑节奏、建议分镜和应避免的动作。看不清或无法判断的内容明确标为未知，"
    "不得补造画外信息。多个视频出现冲突时分别记录，不要擅自拼接。"
)


class VideoAnalysisError(ValueError):
    """A safe, user-actionable reference-video analysis or output error."""

    def __init__(self, message: str, *, sha256: str | None = None) -> None:
        super().__init__(message)
        self.sha256 = sha256


@dataclass
class VideoMetadata:
    path: Path
    status: str
    sha256: str | None = None
    backend_name: str | None = None
    frame_count: int | None = None
    fps: float | None = None
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    sample_timestamps: list[float] = field(default_factory=list)
    scene_boundaries: list[float] = field(default_factory=list)
    contact_sheet: Path | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, object]:
        result = asdict(self)
        result["path"] = str(self.path)
        result["contact_sheet"] = str(self.contact_sheet) if self.contact_sheet else None
        return result


@dataclass
class AnalysisManifest:
    videos: list[VideoMetadata]

    @property
    def contact_sheets(self) -> list[Path]:
        return [
            video.contact_sheet
            for video in self.videos
            if video.status == "success" and video.contact_sheet is not None
        ]

    @property
    def failures(self) -> list[VideoMetadata]:
        return [video for video in self.videos if video.status == "failed"]

    @property
    def status(self) -> str:
        if not self.videos or len(self.failures) == len(self.videos):
            return "failed"
        if self.failures:
            return "partial"
        return "ready"

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "status": self.status,
            "semantic_analysis": {
                "instruction": _SEMANTIC_INSTRUCTION,
                "fields": list(_SEMANTIC_FIELDS),
                "per_video_template": {field_name: "" for field_name in _SEMANTIC_FIELDS},
            },
            "videos": [
                {
                    **video.to_dict(),
                    "semantic_review": {field_name: "" for field_name in _SEMANTIC_FIELDS},
                }
                for video in self.videos
            ],
            "failures": [
                {"path": str(video.path), "error": video.error}
                for video in self.failures
            ],
        }


def extract_analysis_manifest(
    video_paths: Iterable[Path],
    run_dir: Path,
    decoder_factory: Callable[[Path], object] | None = None,
) -> AnalysisManifest:
    """Read local MP4/MOV files and create deterministic timestamped contact sheets.

    The decoder factory is injectable for fully offline tests. Source videos are
    read-only; each file's digest is checked again after decoding.
    """
    sources = [Path(video_path) for video_path in video_paths]
    if not sources:
        raise VideoAnalysisError("未提供参考视频，无法生成动作分镜分析")
    output_dir = Path(run_dir)
    local_sources = [source for source in sources if not _is_network_path(source)]
    _validate_output_directory(output_dir, local_sources)
    factory = decoder_factory or _opencv_decoder_factory

    metadata: list[VideoMetadata] = []
    rendered: list[tuple[Path, bytes, tuple[Path, ...]]] = []
    for index, source in enumerate(sources, start=1):
        if _is_network_path(source):
            metadata.append(
                VideoMetadata(
                    path=source,
                    status="failed",
                    error=f"参考视频必须是本地文件，拒绝访问网络路径：{source}",
                )
            )
            continue
        try:
            record, sheet_bytes = _analyze_video(source, index, factory, output_dir)
        except VideoAnalysisError as exc:
            metadata.append(
                VideoMetadata(
                    path=source,
                    status="failed",
                    sha256=exc.sha256,
                    error=str(exc),
                )
            )
            continue
        metadata.append(record)
        if sheet_bytes is not None and record.contact_sheet is not None:
            rendered.append((Path(record.contact_sheet.name), sheet_bytes, (source,)))

    if rendered:
        _publish_contact_sheets(output_dir, rendered)
    return AnalysisManifest(videos=metadata)


def _analyze_video(
    path: Path,
    index: int,
    decoder_factory: Callable[[Path], object],
    output_dir: Path,
) -> tuple[VideoMetadata, bytes | None]:
    if not path.is_file():
        raise VideoAnalysisError(f"参考视频不存在或不是普通文件：{path}")

    try:
        source_hash = _sha256_file(path)
    except OSError as exc:
        raise VideoAnalysisError(f"无法读取参考视频：{path}") from exc
    if path.suffix.lower() not in _ALLOWED_SUFFIXES:
        raise VideoAnalysisError(
            f"参考视频格式无效，仅支持 MP4、MOV：{path}", sha256=source_hash
        )
    try:
        if path.stat().st_size == 0:
            raise VideoAnalysisError(f"参考视频为空文件：{path}", sha256=source_hash)
    except OSError as exc:
        raise VideoAnalysisError(f"无法检查参考视频文件：{path}", sha256=source_hash) from exc

    decoder = None
    try:
        decoder = decoder_factory(path)
        if not _decoder_is_open(decoder):
            raise VideoAnalysisError(f"参考视频无法解码或文件无效：{path}")
        backend_name = _backend_name(decoder)
        frame_count, fps, width, height = _read_properties(decoder, path)
        duration = frame_count / fps
        samples, boundaries = _decode_samples(
            decoder, frame_count, fps, width, height, path
        )
        if not samples:
            raise VideoAnalysisError(f"参考视频没有可读取的画面：{path}")
        try:
            after_hash = _sha256_file(path)
        except OSError as exc:
            raise VideoAnalysisError(f"解码后无法复核参考视频：{path}") from exc
        if source_hash != after_hash:
            raise VideoAnalysisError(f"参考视频在分析期间发生变化，已停止：{path}")

        sheet = _make_contact_sheet(samples)
        safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", path.stem).strip("_")[:48] or "video"
        sheet_path = output_dir / f"{index:02d}-{safe_stem}-{source_hash[:12]}.png"
        record = VideoMetadata(
            path=path,
            status="success",
            sha256=source_hash,
            backend_name=backend_name,
            frame_count=frame_count,
            fps=fps,
            width=width,
            height=height,
            duration_seconds=duration,
            sample_timestamps=[round(item[0], 3) for item in samples],
            scene_boundaries=[round(timestamp, 3) for timestamp in boundaries],
        )
        # The index avoids collisions when two input files share a stem.
        record.contact_sheet = sheet_path
        buffer = io.BytesIO()
        sheet.save(buffer, format="PNG", optimize=False, compress_level=9)
        return record, buffer.getvalue()
    except VideoAnalysisError as exc:
        raise VideoAnalysisError(str(exc), sha256=source_hash) from exc
    except Exception as exc:
        raise VideoAnalysisError(f"参考视频解码失败：{path}") from exc
    finally:
        if decoder is not None:
            try:
                decoder.release()
            except Exception:
                pass


def _opencv_decoder_factory(path: Path):
    return cv2.VideoCapture(str(path))


def _decoder_is_open(decoder: object) -> bool:
    is_opened = getattr(decoder, "isOpened", None)
    return bool(is_opened()) if callable(is_opened) else True


def _backend_name(decoder: object) -> str:
    getter = getattr(decoder, "getBackendName", None)
    if callable(getter):
        try:
            name = getter()
            if name:
                return str(name)
        except Exception:
            pass
    return type(decoder).__name__


def _read_properties(decoder: object, path: Path) -> tuple[int, float, int, int]:
    getter = getattr(decoder, "get", None)
    if not callable(getter):
        raise VideoAnalysisError(f"参考视频解码器缺少元数据接口：{path}")
    try:
        frame_count_value = float(getter(cv2.CAP_PROP_FRAME_COUNT))
        fps = float(getter(cv2.CAP_PROP_FPS))
        width_value = float(getter(cv2.CAP_PROP_FRAME_WIDTH))
        height_value = float(getter(cv2.CAP_PROP_FRAME_HEIGHT))
    except Exception as exc:
        raise VideoAnalysisError(f"无法读取参考视频元数据：{path}") from exc
    if not all(math.isfinite(value) for value in (frame_count_value, fps, width_value, height_value)):
        raise VideoAnalysisError(f"参考视频元数据无效（帧数、帧率或画面尺寸）：{path}")
    frame_count, width, height = int(round(frame_count_value)), int(round(width_value)), int(round(height_value))
    if frame_count < 1 or fps <= 0 or width < 1 or height < 1:
        raise VideoAnalysisError(f"参考视频元数据无效（帧数、帧率或画面尺寸）：{path}")
    return frame_count, fps, width, height


def _decode_samples(
    decoder: object,
    frame_count: int,
    fps: float,
    width: int,
    height: int,
    path: Path,
) -> tuple[list[tuple[float, object]], list[float]]:
    reader = getattr(decoder, "read", None)
    if not callable(reader):
        raise VideoAnalysisError(f"参考视频解码器缺少逐帧读取接口：{path}")
    fixed_indices = {
        min(frame_count - 1, int(round(second * fps)))
        for second in range(max(1, math.ceil(frame_count / fps)))
    }
    fixed_indices.add(0)
    candidates: dict[int, tuple[object, set[str]]] = {}
    previous_histogram = None
    boundaries: list[float] = []

    for frame_index in range(frame_count):
        try:
            ok, frame = reader()
        except Exception as exc:
            raise VideoAnalysisError(f"参考视频读取第 {frame_index} 帧失败：{path}") from exc
        if not ok or frame is None:
            raise VideoAnalysisError(f"参考视频在第 {frame_index} 帧截断或损坏：{path}")
        frame = _normalize_frame(frame, path)
        if frame.size == 0:
            raise VideoAnalysisError(f"参考视频含空画面（第 {frame_index} 帧）：{path}")
        frame_height, frame_width = frame.shape[:2]
        if frame_width != width or frame_height != height:
            raise VideoAnalysisError(f"参考视频画面尺寸与元数据不一致：{path}")

        timestamp = frame_index / fps
        reasons: set[str] = set()
        if frame_index in fixed_indices:
            reasons.add("interval")

        histogram = _gray_histogram(frame)
        if previous_histogram is not None:
            difference = cv2.compareHist(
                previous_histogram, histogram, cv2.HISTCMP_BHATTACHARYYA
            )
            if difference >= _SCENE_BOUNDARY_THRESHOLD:
                boundaries.append(timestamp)
                reasons.add("scene_boundary")
        previous_histogram = histogram

        if reasons:
            candidates[frame_index] = (frame.copy(), reasons)

    selected: list[tuple[float, object, set[str]]] = []
    for frame_index in sorted(candidates):
        timestamp = frame_index / fps
        frame, reasons = candidates[frame_index]
        if selected and timestamp - selected[-1][0] < _MIN_SAMPLE_GAP_SECONDS:
            selected[-1][2].update(reasons)
            continue
        selected.append((timestamp, frame, set(reasons)))
    return [(timestamp, frame) for timestamp, frame, _ in selected], boundaries


def _normalize_frame(frame: object, path: Path) -> np.ndarray:
    if isinstance(frame, Image.Image):
        return np.asarray(frame.convert("RGB"))
    try:
        array = np.asarray(frame)
    except Exception as exc:
        raise VideoAnalysisError(f"参考视频画面格式无效：{path}") from exc
    if array.ndim == 2:
        return cv2.cvtColor(array, cv2.COLOR_GRAY2RGB)
    if array.ndim != 3 or array.shape[2] not in {3, 4}:
        raise VideoAnalysisError(f"参考视频画面格式无效：{path}")
    if array.shape[2] == 4:
        return cv2.cvtColor(array, cv2.COLOR_BGRA2RGB)
    return cv2.cvtColor(array, cv2.COLOR_BGR2RGB)


def _gray_histogram(rgb_frame: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(rgb_frame, cv2.COLOR_RGB2GRAY)
    histogram = cv2.calcHist([gray], [0], None, [32], [0, 256])
    cv2.normalize(histogram, histogram)
    return histogram


def _make_contact_sheet(samples: list[tuple[float, object]]) -> Image.Image:
    columns = min(_SHEET_COLUMNS, len(samples))
    rows = math.ceil(len(samples) / _SHEET_COLUMNS)
    cell_width = _THUMBNAIL_SIZE[0] + 2 * _CELL_PADDING
    cell_height = _THUMBNAIL_SIZE[1] + _LABEL_HEIGHT + 2 * _CELL_PADDING
    sheet = Image.new(
        "RGB", (columns * cell_width, rows * cell_height), (246, 246, 246)
    )
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    for index, (timestamp, frame) in enumerate(samples):
        image = (
            frame.convert("RGB")
            if isinstance(frame, Image.Image)
            else Image.fromarray(np.asarray(frame)).convert("RGB")
        )
        thumbnail = ImageOps.contain(image, _THUMBNAIL_SIZE, method=Image.Resampling.LANCZOS)
        column, row = index % _SHEET_COLUMNS, index // _SHEET_COLUMNS
        left = column * cell_width + (cell_width - thumbnail.width) // 2
        top = row * cell_height + _CELL_PADDING
        sheet.paste(thumbnail, (left, top))
        label = f"{timestamp:07.3f} s"
        draw.text(
            (column * cell_width + _CELL_PADDING, top + _THUMBNAIL_SIZE[1] + 3),
            label,
            fill=(20, 20, 20),
            font=font,
        )
    return sheet


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_output_directory(output_dir: Path, sources: list[Path]) -> None:
    if ".." in output_dir.parts:
        raise VideoAnalysisError(f"输出路径包含父目录跳转，拒绝写入：{output_dir}")
    _reject_reparse_components(output_dir)
    try:
        resolved_output = output_dir.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise VideoAnalysisError(f"无法安全解析输出路径：{output_dir}") from exc
    for source in sources:
        try:
            resolved_source = source.resolve(strict=False)
            source_parent = source.parent.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise VideoAnalysisError(f"无法核对参考视频和输出路径：{source}") from exc
        if (
            _is_within(resolved_source, resolved_output)
            or _is_within(resolved_output, source_parent)
            or _same_existing_file(resolved_source, resolved_output)
        ):
            raise VideoAnalysisError(f"输出路径与源视频目录重合，拒绝写入：{output_dir}；源视频：{source}")
    if output_dir.exists() and not output_dir.is_dir():
        raise VideoAnalysisError(f"输出路径不是文件夹，拒绝写入：{output_dir}")


def _is_network_path(path: Path) -> bool:
    normalized = str(path).replace("\\", "/")
    if normalized.startswith("//"):
        return True
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:/", normalized):
        return re.match(r"^[A-Za-z]:/", normalized) is None
    return False


def _reject_reparse_components(path: Path) -> None:
    absolute = path if path.is_absolute() else Path.cwd() / path
    for component in reversed((absolute, *absolute.parents)):
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise VideoAnalysisError(f"无法检查输出路径组件：{component}") from exc
        attributes = getattr(metadata, "st_file_attributes", 0)
        if stat.S_ISLNK(metadata.st_mode) or attributes & 0x400:
            raise VideoAnalysisError(f"输出路径经过符号链接或 Windows 重解析点，拒绝写入：{component}")


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _same_existing_file(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise VideoAnalysisError(f"无法比较源文件与输出路径：{first}") from exc


def _publish_contact_sheets(
    output_dir: Path, outputs: list[tuple[Path, bytes, tuple[Path, ...]]]
) -> None:
    absolute_outputs = [
        (output_dir / name, payload, sources) for name, payload, sources in outputs
    ]
    expected_hashes = {
        target: hashlib.sha256(payload).hexdigest()
        for target, payload, _ in absolute_outputs
    }
    reusable: set[Path] = set()
    for target, _, sources in absolute_outputs:
        if _existing_output_matches(target, expected_hashes[target], sources):
            reusable.add(target)
    needed = [
        item for item in absolute_outputs if item[0] not in reusable
    ]
    if not needed:
        return

    created_dirs: list[Path] = []
    staged: list[tuple[Path, Path, tuple[int, int]]] = []
    published: list[tuple[Path, tuple[int, int]]] = []
    succeeded = False
    current_path = needed[0][0]
    try:
        _ensure_directory(output_dir, created_dirs)
        _validate_output_directory(
            output_dir, [source for _, _, sources in absolute_outputs for source in sources]
        )
        for target, payload, _ in needed:
            current_path = target
            _reject_reparse_components(target)
            temp_path, identity = _write_unique_temp(target, payload)
            staged.append((temp_path, target, identity))
        for temp_path, target, identity in staged:
            current_path = target
            _reject_reparse_components(target)
            published.append((target, identity))
            try:
                _publish_exclusive(temp_path, target)
            except FileExistsError:
                if _existing_output_matches(
                    target,
                    expected_hashes[target],
                    next(sources for path, _, sources in absolute_outputs if path == target),
                ):
                    _remove_temp(temp_path)
                    continue
                raise VideoAnalysisError(f"现有输出内容冲突，已保留原文件：{target}")
            _remove_temp(temp_path)
        succeeded = True
    except VideoAnalysisError:
        raise
    except OSError as exc:
        raise VideoAnalysisError(f"无法保存参考视频联系表：{current_path}") from exc
    finally:
        if not succeeded:
            for temp_path, _, _ in staged:
                _remove_temp(temp_path)
            for target, identity in reversed(published):
                _remove_owned_file(target, identity)
            for directory in reversed(created_dirs):
                try:
                    directory.rmdir()
                except OSError:
                    pass


def _existing_output_matches(
    path: Path, expected_hash: str, sources: tuple[Path, ...]
) -> bool:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise VideoAnalysisError(f"无法检查现有联系表：{path}") from exc
    if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
        raise VideoAnalysisError(f"联系表不能是链接或重解析点：{path}")
    if not stat.S_ISREG(metadata.st_mode):
        raise VideoAnalysisError(f"现有联系表不是普通文件，已保留原内容：{path}")
    if any(_same_existing_file(path, source) for source in sources):
        raise VideoAnalysisError(f"联系表与源视频文件别名相同，拒绝写入：{path}")
    if _sha256_file(path) != expected_hash:
        raise VideoAnalysisError(f"现有输出内容冲突，已保留原文件：{path}")
    return True


def _ensure_directory(path: Path, created_dirs: list[Path]) -> None:
    missing: list[Path] = []
    current = path
    while True:
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            missing.append(current)
            if current.parent == current:
                raise VideoAnalysisError(f"无法定位输出文件夹：{path}")
            current = current.parent
            continue
        except OSError as exc:
            raise VideoAnalysisError(f"无法检查输出文件夹：{current}") from exc
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
            raise VideoAnalysisError(f"输出文件夹经过链接或重解析点：{current}")
        if not stat.S_ISDIR(metadata.st_mode):
            raise VideoAnalysisError(f"输出路径组件不是文件夹：{current}")
        break
    for directory in reversed(missing):
        try:
            directory.mkdir()
            created_dirs.append(directory)
        except FileExistsError:
            metadata = directory.lstat()
            if (
                not stat.S_ISDIR(metadata.st_mode)
                or stat.S_ISLNK(metadata.st_mode)
                or getattr(metadata, "st_file_attributes", 0) & 0x400
            ):
                raise VideoAnalysisError(f"输出文件夹路径冲突，拒绝写入：{directory}")
        except OSError as exc:
            raise VideoAnalysisError(f"无法创建输出文件夹：{directory}") from exc


def _write_unique_temp(target: Path, payload: bytes) -> tuple[Path, tuple[int, int]]:
    descriptor: int | None = None
    temp_path: Path | None = None
    succeeded = False
    try:
        descriptor, raw_path = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp-", dir=target.parent
        )
        temp_path = Path(raw_path)
        stream = None
        try:
            stream = os.fdopen(descriptor, "wb")
        finally:
            if stream is None:
                os.close(descriptor)
        descriptor = None
        with stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        identity = _file_identity(temp_path)
        succeeded = True
        return temp_path, identity
    except OSError as exc:
        raise VideoAnalysisError(f"无法创建联系表临时文件：{target}") from exc
    finally:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        if not succeeded and temp_path is not None:
            _remove_temp(temp_path)


def _publish_exclusive(temp_path: Path, target: Path) -> None:
    if os.name == "nt":
        os.rename(temp_path, target)
    else:
        os.link(temp_path, target)


def _file_identity(path: Path) -> tuple[int, int]:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise VideoAnalysisError(f"无法检查联系表临时文件：{path}") from exc
    return metadata.st_dev, metadata.st_ino


def _remove_temp(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _remove_owned_file(path: Path, identity: tuple[int, int]) -> None:
    try:
        metadata = path.lstat()
        if (metadata.st_dev, metadata.st_ino) == identity and stat.S_ISREG(metadata.st_mode):
            path.unlink()
    except OSError:
        pass
