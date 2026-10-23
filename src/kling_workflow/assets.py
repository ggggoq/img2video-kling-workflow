from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .models import ProjectPaths


ALLOWED_SOURCE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp"})
API_SUFFIXES = frozenset({".jpg", ".jpeg", ".png"})
MIN_SIDE = 300
MAX_BYTES = 10 * 1024 * 1024
MIN_RATIO = 1 / 2.5
MAX_RATIO = 2.5
FIRST_FRAME_SIZE = (1080, 1920)
_JPEG_QUALITY_STEPS = (95, 90, 85, 80, 75, 70, 65, 60, 55, 50, 45, 40)
_FORMAT_BY_SUFFIX = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}
_TRANSFORM_PARAMETERS = {
    "api_images": {
        "webp": "png",
        "oversize": "quality-stepped-jpeg",
        "minimum_long_side": 1080,
        "jpeg_quality_steps": list(_JPEG_QUALITY_STEPS),
    },
    "first_frame": {
        "size": list(FIRST_FRAME_SIZE),
        "fit": "contain",
        "background": "median-of-four-corner-pixels",
        "placement": "center",
        "resampling": "lanczos",
    },
}


class AssetError(ValueError):
    """A user-actionable problem with a SKU image or its prepared copy."""


@dataclass(frozen=True)
class ImageAsset:
    path: Path
    role: str
    sha256: str
    width: int
    height: int
    _snapshot: bytes | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class PreparedImage:
    source: Path
    api_path: Path
    role: str
    source_sha256: str
    derived_sha256: str


@dataclass(frozen=True)
class PreparedAssets:
    sku: str
    frontal: PreparedImage
    references: tuple[PreparedImage, ...]
    first_frame: Path


def sha256_file(path: Path) -> str:
    """Return a streaming SHA-256 digest for a file."""
    digest = hashlib.sha256()
    try:
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise AssetError(f"无法读取图片文件：{path}") from exc
    return digest.hexdigest()


def scan_sku_images(paths: ProjectPaths, sku: str) -> tuple[ImageAsset, ...]:
    _validate_sku(sku)
    sku_dir = paths.root / "02款号参考图" / sku
    if not sku_dir.is_dir():
        raise AssetError(f"款号 {sku} 的参考图目录不存在：{sku_dir}")

    try:
        files = sorted(
            (path for path in sku_dir.iterdir() if path.is_file()),
            key=lambda path: (path.name.casefold(), path.name),
        )
    except OSError as exc:
        raise AssetError(f"无法读取款号 {sku} 的参考图目录：{sku_dir}") from exc

    unsupported = [path for path in files if path.suffix.lower() not in ALLOWED_SOURCE_SUFFIXES]
    if unsupported:
        names = "、".join(path.name for path in unsupported)
        raise AssetError(f"款号 {sku} 含不支持的图片文件（仅支持 JPG、JPEG、PNG、WEBP）：{names}")

    if not 2 <= len(files) <= 4:
        raise AssetError(f"款号 {sku} 必须有 2–4 张参考图；最多 4 张，不能静默丢弃图片")

    fronts = [path for path in files if "正面" in path.stem]
    if len(fronts) != 1:
        raise AssetError(f"款号 {sku} 必须恰好一张文件名包含“正面”的图片")

    return tuple(
        _inspect_image(path, "frontal" if path == fronts[0] else "reference")
        for path in files
    )


def prepare_api_images(assets: tuple[ImageAsset, ...], run_dir: Path) -> PreparedAssets:
    ordered = tuple(
        sorted(assets, key=lambda asset: (asset.path.name.casefold(), asset.path.name))
    )
    if not 2 <= len(ordered) <= 4:
        raise AssetError("款号必须有 2–4 张参考图；最多 4 张")
    if any(asset.role not in {"frontal", "reference"} for asset in ordered):
        raise AssetError("参考图角色无效，只能是 frontal 或 reference")
    fronts = [asset for asset in ordered if asset.role == "frontal"]
    if len(fronts) != 1:
        raise AssetError("参考图必须恰好有一张正面图")
    try:
        parents = {asset.path.parent.resolve() for asset in ordered}
    except (OSError, RuntimeError) as exc:
        raise AssetError(f"无法解析款号源素材目录：{ordered[0].path.parent}") from exc
    if len(parents) != 1:
        raise AssetError("一个款号的参考图必须来自同一文件夹")

    sku = ordered[0].path.parent.name
    frontal_asset = fronts[0]
    reference_assets = tuple(asset for asset in ordered if asset.role == "reference")
    all_assets = (frontal_asset, *reference_assets)

    prepared_payloads: list[tuple[ImageAsset, Path, bytes, str]] = []
    for index, asset in enumerate(all_assets, start=1):
        validated_asset = _validated_snapshot(asset)
        current_hash = sha256_file(asset.path)
        if current_hash != asset.sha256:
            raise AssetError(f"源图在扫描后发生变化，请重新扫描：{asset.path}")
        payload, suffix = _make_api_copy(validated_asset)
        if sha256_file(asset.path) != current_hash:
            raise AssetError(f"源图在扫描后发生变化，请重新扫描：{asset.path}")
        if suffix.lower() not in API_SUFFIXES:
            raise AssetError(f"生成了不支持的 API 图片格式：{asset.path}")
        if len(payload) > MAX_BYTES:
            raise AssetError(f"无法将图片处理到 10 MB 以内：{asset.path}")
        api_dir = Path(run_dir) / "api_images"
        api_path = api_dir / f"{index:02d}-{asset.role}-{asset.sha256[:12]}{suffix}"
        prepared_payloads.append((asset, api_path, payload, hashlib.sha256(payload).hexdigest()))

    frontal_payload = prepared_payloads[0][2]
    first_frame_bytes = _make_first_frame(frontal_payload, frontal_asset.path)
    first_frame_path = Path(run_dir) / f"first-frame-{frontal_asset.sha256[:12]}.png"
    outputs = tuple((api_path, payload) for _, api_path, payload, _ in prepared_payloads) + (
        (first_frame_path, first_frame_bytes),
    )
    output_paths = tuple(path for path, _ in outputs)
    _check_output_safety(ordered, Path(run_dir), output_paths)
    _publish_outputs(ordered, Path(run_dir), outputs)

    prepared_images = tuple(
        PreparedImage(
            source=asset.path,
            api_path=api_path,
            role=asset.role,
            source_sha256=asset.sha256,
            derived_sha256=derived_hash,
        )
        for asset, api_path, _, derived_hash in prepared_payloads
    )
    return PreparedAssets(
        sku=sku,
        frontal=prepared_images[0],
        references=prepared_images[1:],
        first_frame=first_frame_path,
    )


def element_fingerprint(prepared: PreparedAssets) -> str:
    rows = [
        {
            "role": item.role,
            "source": item.source_sha256,
            "derived": item.derived_sha256,
        }
        for item in (prepared.frontal, *prepared.references)
    ]
    canonical = json.dumps(
        {
            "sku": prepared.sku,
            "images": rows,
            "first_frame": "1080x1920-pad",
            "transforms": _TRANSFORM_PARAMETERS,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_sku(sku: str) -> None:
    invalid = set('<>:"/\\|?*')
    reserved = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "CONIN$",
        "CONOUT$",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
        "COM¹",
        "COM²",
        "COM³",
        "LPT¹",
        "LPT²",
        "LPT³",
    }
    stem = sku.split(".", maxsplit=1)[0].rstrip(" .").upper() if isinstance(sku, str) else ""
    if (
        not isinstance(sku, str)
        or not sku
        or sku in {".", ".."}
        or sku.endswith((" ", "."))
        or any(character in invalid or ord(character) < 32 for character in sku)
        or stem in reserved
    ):
        raise AssetError("款号必须是有效的 Windows 单级目录名")


def _check_output_safety(
    assets: tuple[ImageAsset, ...], run_dir: Path, output_paths: tuple[Path, ...]
) -> None:
    if ".." in run_dir.parts or any(".." in path.parts for path in output_paths):
        raise AssetError(f"输出路径包含父目录跳转，拒绝写入：{run_dir}")

    _reject_reparse_components(run_dir)
    for output_path in output_paths:
        _reject_reparse_components(output_path)

    try:
        source_dir = assets[0].path.parent.resolve(strict=True)
        output_root = run_dir.resolve(strict=False)
        resolved_outputs = tuple(path.resolve(strict=False) for path in output_paths)
    except (OSError, RuntimeError) as exc:
        raise AssetError(f"无法安全解析输出路径：{run_dir}") from exc

    if _paths_overlap(source_dir, output_root):
        raise AssetError(f"输出路径与款号源素材目录重合或包含源目录，拒绝写入：{run_dir}")

    source_files = tuple(asset.path for asset in assets)
    for source in source_files:
        try:
            source_resolved = source.resolve(strict=True)
            if _same_existing_file(run_dir, source) or _is_within(source_resolved, output_root):
                raise AssetError(f"输出路径与源素材文件重合，拒绝写入：{run_dir}")
            for output_path, resolved_output in zip(output_paths, resolved_outputs, strict=True):
                if (
                    resolved_output == source_resolved
                    or _is_within(resolved_output, source_dir)
                    or _same_existing_file(output_path, source)
                ):
                    raise AssetError(f"衍生输出路径与源素材文件重合，拒绝写入：{output_path}")
        except (OSError, RuntimeError) as exc:
            raise AssetError(f"无法核对源素材与输出路径：{source}") from exc

    try:
        if run_dir.exists() and not run_dir.is_dir():
            raise AssetError(f"输出路径不是文件夹，拒绝写入：{run_dir}")
    except OSError as exc:
        raise AssetError(f"无法检查输出路径：{run_dir}") from exc


def _reject_reparse_components(path: Path) -> None:
    if ".." in path.parts:
        raise AssetError(f"输出路径包含父目录跳转，拒绝写入：{path}")
    absolute = path if path.is_absolute() else Path.cwd() / path
    components = tuple(reversed((absolute, *absolute.parents)))
    for component in components:
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise AssetError(f"无法检查输出路径组件：{component}") from exc
        attributes = getattr(metadata, "st_file_attributes", 0)
        if stat.S_ISLNK(metadata.st_mode) or attributes & 0x400:
            raise AssetError(f"输出路径经过符号链接或 Windows 重解析点，拒绝写入：{component}")


def _paths_overlap(first: Path, second: Path) -> bool:
    return _is_within(first, second) or _is_within(second, first)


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
        raise AssetError(f"无法比较文件路径：{first}") from exc


def _inspect_image(path: Path, role: str) -> ImageAsset:
    try:
        snapshot = path.read_bytes()
    except OSError as exc:
        raise AssetError(f"无法读取图片文件：{path}") from exc
    return _inspect_snapshot(path, role, snapshot)


def _inspect_snapshot(path: Path, role: str, snapshot: bytes) -> ImageAsset:
    try:
        with Image.open(io.BytesIO(snapshot)) as image:
            image_format = image.format
            width, height = image.size
            image.verify()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise AssetError(f"图片无法读取或已损坏：{path}") from exc

    expected_format = _FORMAT_BY_SUFFIX[path.suffix.lower()]
    if image_format != expected_format:
        raise AssetError(f"图片扩展名与图片格式不一致：{path}")
    if min(width, height) < MIN_SIDE:
        raise AssetError(f"图片边长不得小于 {MIN_SIDE} 像素：{path}")
    ratio = width / height
    if not MIN_RATIO <= ratio <= MAX_RATIO:
        raise AssetError(f"图片长宽比例必须在 1:2.5 到 2.5:1 之间：{path}")

    return ImageAsset(
        path=path,
        role=role,
        sha256=hashlib.sha256(snapshot).hexdigest(),
        width=width,
        height=height,
        _snapshot=snapshot,
    )


def _validated_snapshot(asset: ImageAsset) -> ImageAsset:
    if asset._snapshot is None:
        validated = _inspect_image(asset.path, asset.role)
    else:
        validated = _inspect_snapshot(asset.path, asset.role, asset._snapshot)
    if (
        validated.sha256 != asset.sha256
        or validated.width != asset.width
        or validated.height != asset.height
        or validated.role != asset.role
    ):
        raise AssetError(f"扫描图片记录与其已校验内容不一致：{asset.path}")
    return validated


def _make_api_copy(asset: ImageAsset) -> tuple[bytes, str]:
    source_suffix = asset.path.suffix.lower()
    try:
        snapshot = asset._snapshot
        if snapshot is None:
            snapshot = _validated_snapshot(asset)._snapshot
        if snapshot is None:
            raise AssetError(f"无法取得已校验的图片快照：{asset.path}")
        with Image.open(io.BytesIO(snapshot)) as opened:
            image = ImageOps.exif_transpose(opened).copy()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise AssetError(f"图片无法读取或已损坏：{asset.path}") from exc

    if len(snapshot) > MAX_BYTES:
        return _compress_as_jpeg(image, asset.path), ".jpg"

    if source_suffix == ".webp":
        try:
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", optimize=True)
            payload = buffer.getvalue()
        except OSError as exc:
            raise AssetError(f"无法将图片转换为 PNG：{asset.path}") from exc
        if len(payload) > MAX_BYTES:
            return _compress_as_jpeg(image, asset.path), ".jpg"
        return payload, ".png"

    return snapshot, source_suffix


def _compress_as_jpeg(image: Image.Image, source_path: Path) -> bytes:
    try:
        rgb = _to_rgb(image)
        width, height = rgb.size
        longest_side = max(width, height)
        scales = [1.0]
        current_long = longest_side
        while current_long > 1080:
            next_long = max(1080, int(current_long * 0.85))
            if next_long == current_long:
                break
            current_long = next_long
            scales.append(current_long / longest_side)

        for scale in scales:
            if scale == 1.0:
                candidate = rgb
            else:
                size = (max(1, round(width * scale)), max(1, round(height * scale)))
                candidate = rgb.resize(size, Image.Resampling.LANCZOS)
            for quality in _JPEG_QUALITY_STEPS:
                buffer = io.BytesIO()
                candidate.save(buffer, format="JPEG", quality=quality, optimize=True, progressive=True)
                payload = buffer.getvalue()
                if len(payload) <= MAX_BYTES:
                    return payload
    except OSError as exc:
        raise AssetError(f"无法压缩图片：{source_path}") from exc

    raise AssetError(
        f"无法将图片压缩到 10 MB 以内，且不能把长边缩到 1080 像素以下：{source_path}"
    )


def _to_rgb(image: Image.Image) -> Image.Image:
    if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    return image.convert("RGB")


def _make_first_frame(payload: bytes, source_path: Path) -> bytes:
    try:
        with Image.open(io.BytesIO(payload)) as opened:
            image = ImageOps.exif_transpose(opened).copy()
        rgb = _to_rgb(image)
        background = _corner_median(rgb)
        fitted = ImageOps.contain(rgb, FIRST_FRAME_SIZE, method=Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", FIRST_FRAME_SIZE, background)
        offset = (
            (FIRST_FRAME_SIZE[0] - fitted.width) // 2,
            (FIRST_FRAME_SIZE[1] - fitted.height) // 2,
        )
        canvas.paste(fitted, offset)
        buffer = io.BytesIO()
        canvas.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise AssetError(f"无法从正面参考图制作首帧：{source_path}") from exc


def _corner_median(image: Image.Image) -> tuple[int, int, int]:
    points = (
        image.getpixel((0, 0)),
        image.getpixel((image.width - 1, 0)),
        image.getpixel((0, image.height - 1)),
        image.getpixel((image.width - 1, image.height - 1)),
    )
    channels = [sorted(point[channel] for point in points) for channel in range(3)]
    return tuple((values[1] + values[2]) // 2 for values in channels)


def _publish_outputs(
    assets: tuple[ImageAsset, ...],
    run_dir: Path,
    outputs: tuple[tuple[Path, bytes], ...],
) -> None:
    output_paths = tuple(path for path, _ in outputs)
    expected_hashes = {path: hashlib.sha256(payload).hexdigest() for path, payload in outputs}
    reusable: set[Path] = set()
    for path, _ in outputs:
        if _existing_output_matches(path, expected_hashes[path], assets):
            reusable.add(path)

    needed = tuple((path, payload) for path, payload in outputs if path not in reusable)
    if not needed:
        return

    created_dirs: list[Path] = []
    staged: list[tuple[Path, Path, str]] = []
    published: list[tuple[Path, tuple[int, int]]] = []
    succeeded = False
    current_path = needed[0][0]
    try:
        for directory in dict.fromkeys(path.parent for path, _ in needed):
            _ensure_directory(directory, created_dirs)
        _check_output_safety(assets, run_dir, output_paths)
        for path, payload in needed:
            current_path = path
            if _existing_output_matches(path, expected_hashes[path], assets):
                reusable.add(path)
                continue
            temp_path, identity = _write_unique_temp(path, payload)
            staged.append((temp_path, path, identity))

        for temp_path, path, identity in staged:
            current_path = path
            _check_output_safety(assets, run_dir, output_paths)
            published.append((path, identity))
            try:
                _publish_exclusive(temp_path, path)
            except FileExistsError:
                if _existing_output_matches(path, expected_hashes[path], assets):
                    _remove_temp(temp_path)
                    continue
                raise AssetError(f"现有输出内容冲突，已保留原文件：{path}")
            _remove_temp(temp_path)
        succeeded = True
    except OSError as exc:
        raise AssetError(f"无法保存衍生图片：{current_path}") from exc
    finally:
        if not succeeded:
            for temp_path, _, _ in staged:
                _remove_temp(temp_path)
            for path, identity in reversed(published):
                _remove_owned_file(path, identity)
            for directory in reversed(created_dirs):
                try:
                    directory.rmdir()
                except OSError:
                    pass


def _existing_output_matches(
    path: Path, expected_hash: str, assets: tuple[ImageAsset, ...]
) -> bool:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise AssetError(f"无法检查现有衍生输出：{path}") from exc

    if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
        raise AssetError(f"衍生输出不能是链接或重解析点：{path}")
    if not stat.S_ISREG(metadata.st_mode):
        raise AssetError(f"现有输出不是普通文件，已保留原内容：{path}")
    if any(_same_existing_file(path, asset.path) for asset in assets):
        raise AssetError(f"衍生输出与源素材文件别名相同，拒绝写入：{path}")
    if sha256_file(path) != expected_hash:
        raise AssetError(f"现有输出内容冲突，已保留原文件：{path}")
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
                raise AssetError(f"无法定位输出文件夹：{path}")
            current = current.parent
            continue
        except OSError as exc:
            raise AssetError(f"无法检查输出文件夹：{current}") from exc
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
            raise AssetError(f"输出文件夹经过链接或重解析点：{current}")
        if not stat.S_ISDIR(metadata.st_mode):
            raise AssetError(f"输出路径组件不是文件夹：{current}")
        break

    for directory in reversed(missing):
        try:
            directory.mkdir()
            created_dirs.append(directory)
        except FileExistsError:
            try:
                metadata = directory.lstat()
            except OSError as exc:
                raise AssetError(f"无法检查输出文件夹：{directory}") from exc
            if (
                not stat.S_ISDIR(metadata.st_mode)
                or stat.S_ISLNK(metadata.st_mode)
                or getattr(metadata, "st_file_attributes", 0) & 0x400
            ):
                raise AssetError(f"输出文件夹路径冲突，拒绝写入：{directory}")
        except OSError as exc:
            raise AssetError(f"无法创建输出文件夹：{directory}") from exc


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
                unowned_descriptor = descriptor
                descriptor = None
                os.close(unowned_descriptor)
        descriptor = None
        with stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        identity = _file_identity(temp_path)
        succeeded = True
        return temp_path, identity
    except OSError as exc:
        raise AssetError(f"无法创建衍生图片临时文件：{target}") from exc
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
        raise AssetError(f"无法检查衍生图片临时文件：{path}") from exc
    return metadata.st_dev, metadata.st_ino


def _remove_temp(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _remove_owned_file(path: Path, identity: tuple[int, int]) -> None:
    try:
        metadata = path.lstat()
        if (metadata.st_dev, metadata.st_ino) == identity:
            path.unlink()
    except OSError:
        pass
