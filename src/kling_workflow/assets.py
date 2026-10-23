from __future__ import annotations

import hashlib
import io
import json
import os
from dataclasses import dataclass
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
    parents = {asset.path.parent.resolve() for asset in ordered}
    if len(parents) != 1:
        raise AssetError("一个款号的参考图必须来自同一文件夹")

    sku = ordered[0].path.parent.name
    frontal_asset = fronts[0]
    reference_assets = tuple(asset for asset in ordered if asset.role == "reference")
    all_assets = (frontal_asset, *reference_assets)

    prepared_payloads: list[tuple[ImageAsset, Path, bytes, str]] = []
    for index, asset in enumerate(all_assets, start=1):
        current_hash = sha256_file(asset.path)
        if current_hash != asset.sha256:
            raise AssetError(f"源图在扫描后发生变化，请重新扫描：{asset.path}")
        payload, suffix = _make_api_copy(asset)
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
    first_frame_bytes = _make_first_frame(frontal_payload)
    first_frame_path = Path(run_dir) / f"first-frame-{frontal_asset.sha256[:12]}.png"

    for _, api_path, payload, _ in prepared_payloads:
        _atomic_write(api_path, payload)
    _atomic_write(first_frame_path, first_frame_bytes)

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


def _inspect_image(path: Path, role: str) -> ImageAsset:
    try:
        with Image.open(path) as image:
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

    return ImageAsset(path=path, role=role, sha256=sha256_file(path), width=width, height=height)


def _make_api_copy(asset: ImageAsset) -> tuple[bytes, str]:
    source_suffix = asset.path.suffix.lower()
    try:
        with Image.open(asset.path) as opened:
            image = ImageOps.exif_transpose(opened).copy()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise AssetError(f"图片无法读取或已损坏：{asset.path}") from exc

    if asset.path.stat().st_size > MAX_BYTES:
        return _compress_as_jpeg(image, asset.path), ".jpg"

    if source_suffix == ".webp":
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        payload = buffer.getvalue()
        if len(payload) > MAX_BYTES:
            return _compress_as_jpeg(image, asset.path), ".jpg"
        return payload, ".png"

    try:
        payload = asset.path.read_bytes()
    except OSError as exc:
        raise AssetError(f"无法读取图片文件：{asset.path}") from exc
    return payload, source_suffix


def _compress_as_jpeg(image: Image.Image, source_path: Path) -> bytes:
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

    raise AssetError(
        f"无法将图片压缩到 10 MB 以内，且不能把长边缩到 1080 像素以下：{source_path}"
    )


def _to_rgb(image: Image.Image) -> Image.Image:
    if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    return image.convert("RGB")


def _make_first_frame(payload: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(payload)) as opened:
            image = ImageOps.exif_transpose(opened).copy()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise AssetError("无法从正面参考图制作首帧") from exc

    rgb = _to_rgb(image)
    background = _corner_median(rgb)
    fitted = ImageOps.contain(rgb, FIRST_FRAME_SIZE, method=Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", FIRST_FRAME_SIZE, background)
    offset = ((FIRST_FRAME_SIZE[0] - fitted.width) // 2, (FIRST_FRAME_SIZE[1] - fitted.height) // 2)
    canvas.paste(fitted, offset)

    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _corner_median(image: Image.Image) -> tuple[int, int, int]:
    points = (
        image.getpixel((0, 0)),
        image.getpixel((image.width - 1, 0)),
        image.getpixel((0, image.height - 1)),
        image.getpixel((image.width - 1, image.height - 1)),
    )
    channels = [sorted(point[channel] for point in points) for channel in range(3)]
    return tuple((values[1] + values[2]) // 2 for values in channels)


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.tmp")
    try:
        with temp_path.open("wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
    except OSError as exc:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise AssetError(f"无法保存衍生图片：{path}") from exc
