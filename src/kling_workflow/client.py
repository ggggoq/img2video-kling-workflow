from __future__ import annotations

import base64
import httpx
import json
import os
import re
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

from .assets import PreparedAssets


BASE_URL = "https://api-beijing.klingai.com"
ELEMENTS = "/v1/general/advanced-custom-elements"
VIDEOS = "/v1/videos/image2video"
_TIMEOUT = httpx.Timeout(connect=30.0, read=30.0, write=30.0, pool=30.0)
_VALID_STATUSES = frozenset({"submitted", "processing", "succeed", "failed"})
_JWT_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?![A-Za-z0-9_-])"
)
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[^\s,;]+")
_URL_PATTERN = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_LONG_BASE64_PATTERN = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{80,}={0,2}(?![A-Za-z0-9+/])")


class KlingError(RuntimeError):
    """A safe, user-facing Kling client error."""

    def __init__(self, message: str, *, request_id: str | None = None) -> None:
        self.request_id = request_id
        super().__init__(message)


class NetworkUnknownOutcome(KlingError):
    """A create POST may have reached Kling; callers must query before resuming."""

    def __init__(self, _message: str | None = None) -> None:
        super().__init__("可灵创建请求结果未知，请按 external_task_id 查询后再继续")


@dataclass(frozen=True)
class ConnectionResult:
    request_id: str | None
    message: str
    element_count: int


@dataclass(frozen=True)
class RemoteTask:
    task_id: str
    status: str
    external_task_id: str | None = None
    request_id: str | None = None
    message: str = ""
    final_unit_deduction: str | None = None
    final_balance_deduction: dict[str, str] | None = None


@dataclass(frozen=True)
class RemoteElement(RemoteTask):
    element_id: int | None = None


@dataclass(frozen=True)
class RemoteVideo(RemoteTask):
    video_id: str | None = None
    download_url: str | None = field(default=None, repr=False, compare=False)
    duration: str | None = None


class KlingClient:
    def __init__(
        self,
        base_url: str = BASE_URL,
        *,
        token_provider: Callable[[], str],
        http: object | None = None,
    ) -> None:
        if base_url.rstrip("/") != BASE_URL:
            raise KlingError("可灵 API 地址必须使用固定的北京域名")
        self.base_url = BASE_URL
        self._token_provider = token_provider
        self._http = http if http is not None else httpx.Client()

    def check_connection(self) -> ConnectionResult:
        payload = self._request(
            "GET", ELEMENTS, params={"pageNum": 1, "pageSize": 1}
        )
        data = payload.get("data")
        if not isinstance(data, list):
            raise KlingError("可灵连接检查返回的数据结构无效")
        return ConnectionResult(
            request_id=_safe_identifier(payload.get("request_id")),
            message=_safe_text(payload.get("message")),
            element_count=len(data),
        )

    def create_element(
        self, prepared: PreparedAssets, sku: str, external_task_id: str
    ) -> RemoteTask:
        if not isinstance(sku, str) or not sku or len(sku) > 20:
            raise KlingError("可灵元素名称必须为 1–20 个字符")
        _validate_external_id(external_task_id)
        if prepared.sku != sku:
            raise KlingError("款号与已准备的服装参考图不一致")
        references = tuple(prepared.references)
        if not 1 <= len(references) <= 3:
            raise KlingError("可灵元素必须包含 1 张正面图和 1–3 张其他参考图")

        try:
            frontal_b64 = base64.b64encode(prepared.frontal.api_path.read_bytes()).decode("ascii")
            reference_b64 = [
                base64.b64encode(item.api_path.read_bytes()).decode("ascii")
                for item in references
            ]
        except OSError:
            raise KlingError("无法读取已准备的可灵元素参考图") from None

        body: dict[str, object] = {
            "element_name": sku,
            "element_description": "服装多角度参考元素",
            "reference_type": "image_refer",
            "element_image_list": {
                "frontal_image": frontal_b64,
                "refer_images": [{"image_url": image} for image in reference_b64],
            },
            "external_task_id": external_task_id,
            "tag_list": [{"tag_id": "o_105"}],
        }
        payload = self._request("POST", ELEMENTS, json_body=body)
        try:
            return _parse_remote_task(payload)
        except KlingError:
            raise NetworkUnknownOutcome() from None

    def query_element(
        self, task_id: str | None = None, external_task_id: str | None = None
    ) -> RemoteElement:
        identifier = _select_identifier(task_id, external_task_id)
        payload = self._request("GET", f"{ELEMENTS}/{quote(identifier, safe='')}")
        task = _parse_remote_task(payload)
        element_id: int | None = None
        result = _safe_mapping(payload.get("data")).get("task_result")
        result_map = _safe_mapping(result)
        elements = result_map.get("elements")
        if elements is not None:
            if not isinstance(elements, list) or (elements and not isinstance(elements[0], Mapping)):
                raise KlingError("可灵元素查询返回的数据结构无效", request_id=task.request_id)
            if elements:
                raw_element_id = elements[0].get("element_id")
                if isinstance(raw_element_id, int) and not isinstance(raw_element_id, bool) and raw_element_id > 0:
                    element_id = raw_element_id
                else:
                    raise KlingError("可灵元素查询缺少有效 element_id", request_id=task.request_id)
        if task.status == "succeed" and element_id is None:
            raise KlingError("可灵元素任务已成功，但响应缺少 element_id", request_id=task.request_id)
        return RemoteElement(**task.__dict__, element_id=element_id)

    def create_video(self, payload: Mapping[str, object]) -> RemoteTask:
        if not isinstance(payload, Mapping):
            raise KlingError("可灵视频请求内容必须是字段映射")
        body = dict(payload)
        external_task_id = body.get("external_task_id")
        _validate_external_id(external_task_id)
        response = self._request("POST", VIDEOS, json_body=body)
        try:
            return _parse_remote_task(response)
        except KlingError:
            raise NetworkUnknownOutcome() from None

    def query_video(
        self, task_id: str | None = None, external_task_id: str | None = None
    ) -> RemoteVideo:
        identifier = _select_identifier(task_id, external_task_id)
        payload = self._request("GET", f"{VIDEOS}/{quote(identifier, safe='')}")
        task = _parse_remote_task(payload)
        video_id: str | None = None
        download_url: str | None = None
        duration: str | None = None
        result_map = _safe_mapping(_safe_mapping(payload.get("data")).get("task_result"))
        videos = result_map.get("videos")
        if videos is not None:
            if not isinstance(videos, list) or (videos and not isinstance(videos[0], Mapping)):
                raise KlingError("可灵视频查询返回的数据结构无效", request_id=task.request_id)
            if videos:
                video = videos[0]
                video_id = _safe_identifier(video.get("id"))
                raw_url = video.get("url")
                duration = _safe_text(video.get("duration"), limit=32) or None
                if not video_id or not isinstance(raw_url, str) or not _valid_https_url(raw_url):
                    raise KlingError("可灵视频查询缺少有效结果信息", request_id=task.request_id)
                download_url = raw_url
        if task.status == "succeed" and not download_url:
            raise KlingError("可灵视频任务已成功，但响应缺少下载结果", request_id=task.request_id)
        return RemoteVideo(
            **task.__dict__,
            video_id=video_id,
            download_url=download_url,
            duration=duration,
        )

    def query_video_by_external_id(self, external_task_id: str) -> RemoteVideo:
        return self.query_video(external_task_id=external_task_id)

    def download(self, url: str, destination: str | Path) -> Path:
        if not _valid_https_url(url):
            raise KlingError("可灵下载地址无效")
        target = Path(destination)
        if not target.parent.is_dir():
            raise KlingError("视频下载目标文件夹不存在")

        file_descriptor: int | None = None
        temporary_path: Path | None = None
        try:
            file_descriptor, raw_temporary = tempfile.mkstemp(
                prefix=f".{target.name}.", suffix=".download", dir=target.parent
            )
            temporary_path = Path(raw_temporary)
            with os.fdopen(file_descriptor, "wb") as output:
                file_descriptor = None
                with self._http.stream("GET", url, timeout=_TIMEOUT) as response:
                    try:
                        response.raise_for_status()
                    except httpx.HTTPStatusError:
                        raise KlingError(
                            f"可灵视频下载失败（HTTP {response.status_code}）"
                        ) from None
                    content_type = response.headers.get("content-type", "").lower()
                    if "json" in content_type or "text/html" in content_type:
                        raise KlingError("可灵下载地址返回了错误响应")
                    for chunk in response.iter_bytes():
                        if chunk:
                            output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            os.rename(temporary_path, target)
            temporary_path = None
            return target
        except FileExistsError:
            raise KlingError("下载目标文件已存在，已保留原文件") from None
        except KlingError:
            raise
        except httpx.HTTPError as exc:
            raise KlingError(f"可灵视频下载失败：{type(exc).__name__}") from None
        except (OSError, ValueError) as exc:
            raise KlingError(f"可灵视频下载失败：{type(exc).__name__}") from None
        finally:
            if file_descriptor is not None:
                try:
                    os.close(file_descriptor)
                except OSError:
                    pass
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, object] | None = None,
        json_body: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        try:
            token = self._token_provider()
        except Exception:
            raise KlingError("无法取得可灵访问令牌") from None
        if not isinstance(token, str) or not token:
            raise KlingError("无法取得可灵访问令牌") from None
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        sensitive_values = {token}
        sensitive_values.update(_image_values(json_body))
        try:
            response = self._http.request(
                method,
                f"{BASE_URL}{path}",
                headers=headers,
                params=params,
                json=json_body,
                timeout=_TIMEOUT,
            )
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError:
                status_code = response.status_code
                if method == "POST" and (status_code >= 500 or status_code == 408):
                    raise NetworkUnknownOutcome() from None
                raise KlingError(f"可灵请求失败（HTTP {status_code}）") from None
            response_payload = response.json()
        except NetworkUnknownOutcome:
            raise
        except KlingError:
            raise
        except httpx.HTTPError as exc:
            if method == "POST":
                raise NetworkUnknownOutcome() from None
            raise KlingError(f"可灵网络请求失败：{type(exc).__name__}") from None
        except (ValueError, json.JSONDecodeError):
            if method == "POST":
                raise NetworkUnknownOutcome() from None
            raise KlingError("可灵接口返回了无效 JSON") from None

        if not isinstance(response_payload, Mapping):
            if method == "POST":
                raise NetworkUnknownOutcome() from None
            raise KlingError("可灵接口返回的数据结构无效")
        code = response_payload.get("code")
        if isinstance(code, bool) or not isinstance(code, int) or code != 0:
            safe_request_id = _safe_identifier(
                response_payload.get("request_id"), sensitive_values=sensitive_values
            )
            safe_message = _safe_text(response_payload.get("message"), sensitive_values=sensitive_values)
            message = f"可灵接口失败：{safe_message or '未知错误'}"
            if safe_request_id:
                message += f"；request_id={safe_request_id}"
            raise KlingError(message, request_id=safe_request_id)
        return _safe_response(response_payload, sensitive_values)


def _parse_remote_task(payload: Mapping[str, object]) -> RemoteTask:
    data = _safe_mapping(payload.get("data"))
    task_id = _safe_identifier(data.get("task_id"))
    status = _safe_text(data.get("task_status"), limit=32)
    if not task_id or status not in _VALID_STATUSES:
        raise KlingError("可灵任务响应缺少有效 task_id 或 task_status")
    task_info = _safe_mapping(data.get("task_info"))
    external_task_id = _safe_identifier(task_info.get("external_task_id"))
    request_id = _safe_identifier(payload.get("request_id"))
    message = _safe_text(data.get("task_status_msg")) or _safe_text(payload.get("message"))
    unit_deduction = _safe_text(data.get("final_unit_deduction"), limit=64) or None
    balance_deduction = _safe_deduction(data.get("final_balance_deduction"))
    return RemoteTask(
        task_id=task_id,
        status=status,
        external_task_id=external_task_id,
        request_id=request_id,
        message=message,
        final_unit_deduction=unit_deduction,
        final_balance_deduction=balance_deduction,
    )


def _safe_deduction(value: object) -> dict[str, str] | None:
    if not isinstance(value, Mapping):
        return None
    safe: dict[str, str] = {}
    for key in ("quota", "list_price"):
        text = _safe_text(value.get(key), limit=64)
        if text:
            safe[key] = text
    return safe or None


def _safe_response(
    payload: Mapping[str, object], sensitive_values: set[str]
) -> dict[str, object]:
    safe_payload: dict[str, object] = {
        "code": 0,
        "request_id": _safe_identifier(
            payload.get("request_id"), sensitive_values=sensitive_values
        ),
        "message": _safe_text(
            payload.get("message"), sensitive_values=sensitive_values
        ),
    }
    raw_data = payload.get("data")
    if isinstance(raw_data, list):
        safe_payload["data"] = [{} for _ in raw_data]
        return safe_payload
    if not isinstance(raw_data, Mapping):
        safe_payload["data"] = None
        return safe_payload

    safe_data: dict[str, object] = {
        "task_id": _safe_identifier(
            raw_data.get("task_id"), sensitive_values=sensitive_values
        ),
        "task_status": _safe_text(
            raw_data.get("task_status"), limit=32, sensitive_values=sensitive_values
        ),
        "task_status_msg": _safe_text(
            raw_data.get("task_status_msg"), sensitive_values=sensitive_values
        ),
    }
    task_info = raw_data.get("task_info")
    if isinstance(task_info, Mapping):
        safe_data["task_info"] = {
            "external_task_id": _safe_identifier(
                task_info.get("external_task_id"), sensitive_values=sensitive_values
            )
        }
    for key in ("final_unit_deduction",):
        safe_data[key] = _safe_text(
            raw_data.get(key), limit=64, sensitive_values=sensitive_values
        ) or None
    balance = raw_data.get("final_balance_deduction")
    if isinstance(balance, Mapping):
        safe_data["final_balance_deduction"] = {
            key: _safe_text(
                balance.get(key), limit=64, sensitive_values=sensitive_values
            )
            for key in ("quota", "list_price")
            if _safe_text(
                balance.get(key), limit=64, sensitive_values=sensitive_values
            )
        }

    task_result = raw_data.get("task_result")
    if isinstance(task_result, Mapping):
        safe_result: dict[str, object] = {}
        raw_elements = task_result.get("elements")
        if isinstance(raw_elements, list):
            safe_result["elements"] = [
                {"element_id": item.get("element_id")}
                for item in raw_elements
                if isinstance(item, Mapping)
            ]
        raw_videos = task_result.get("videos")
        if isinstance(raw_videos, list):
            safe_videos: list[dict[str, object]] = []
            for item in raw_videos:
                if not isinstance(item, Mapping):
                    continue
                safe_videos.append(
                    {
                        "id": _safe_identifier(item.get("id"), sensitive_values=sensitive_values),
                        # The signed URL is kept only for download and is hidden by RemoteVideo.__repr__.
                        "url": item.get("url"),
                        "duration": _safe_text(
                            item.get("duration"), limit=32, sensitive_values=sensitive_values
                        ),
                    }
                )
            safe_result["videos"] = safe_videos
        safe_data["task_result"] = safe_result
    safe_payload["data"] = safe_data
    return safe_payload


def _safe_mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _safe_identifier(
    value: object, *, sensitive_values: set[str] | frozenset[str] = frozenset()
) -> str | None:
    text = _safe_text(value, limit=256, sensitive_values=sensitive_values)
    return text or None


def _safe_text(
    value: object,
    *,
    limit: int = 512,
    sensitive_values: set[str] | frozenset[str] = frozenset(),
) -> str:
    if value is None or isinstance(value, (dict, list, tuple, bytes, bytearray)):
        return ""
    text = str(value).strip()
    for sensitive in sorted((item for item in sensitive_values if item), key=len, reverse=True):
        text = text.replace(sensitive, "[已隐藏]")
    text = _JWT_PATTERN.sub("[已隐藏令牌]", text)
    text = _BEARER_PATTERN.sub("Bearer [已隐藏]", text)
    text = _URL_PATTERN.sub("[已隐藏链接]", text)
    text = _LONG_BASE64_PATTERN.sub("[已隐藏图片数据]", text)
    return text[:limit]


def _image_values(value: object) -> set[str]:
    found: set[str] = set()
    if isinstance(value, Mapping):
        for key, item in value.items():
            if "image" in str(key).lower():
                found.update(_string_values(item))
            else:
                found.update(_image_values(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            found.update(_image_values(item))
    return {item for item in found if item}


def _string_values(value: object) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, Mapping):
        return {item for nested in value.values() for item in _string_values(nested)}
    if isinstance(value, (list, tuple)):
        return {item for nested in value for item in _string_values(nested)}
    return set()


def _validate_external_id(value: object) -> None:
    if not isinstance(value, str) or not value or value != value.strip():
        raise KlingError("external_task_id 必须是非空文本")


def _select_identifier(task_id: str | None, external_task_id: str | None) -> str:
    if (task_id is None) == (external_task_id is None):
        raise KlingError("查询时必须且只能提供 task_id 或 external_task_id")
    identifier = task_id if task_id is not None else external_task_id
    if not isinstance(identifier, str) or not identifier or identifier != identifier.strip():
        raise KlingError("查询任务标识无效")
    return identifier


def _valid_https_url(value: str) -> bool:
    if not isinstance(value, str) or value != value.strip() or any(ord(char) < 32 for char in value):
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password
