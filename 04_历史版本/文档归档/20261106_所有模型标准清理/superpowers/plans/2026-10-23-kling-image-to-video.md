# Kling Image-to-Video Workflow Implementation Plan

> 历史实施计划（2026-10-23），不再作为当前执行计划。本文保留当时的实施证据和测试样例；固定 10 秒、固定 9:16、旧的时长压缩和旧素材数量假设均已被 [`docs/当前需求与审查口径.md`](../../当前需求与审查口径.md) 及 2026-10-27 规格覆盖。

> 2026-10-26 鉴权迁移说明：本计划中关于 Access Key、Secret Key、JWT 和双凭据事务的内容已由当前设计文档中的“单 API Key Bearer 鉴权”替代。该文件保留为历史实施记录，不再作为当前凭据操作说明；实际操作以 `项目运行说明.md` 和已安装的 `kling-image-to-video` 技能为准。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reusable Codex natural-language workflow that analyzes local reference videos, drafts a reviewable Kling prompt, and only after explicit user approval creates and downloads a multi-image clothing showcase video.

**Architecture:** A project-local Python package owns deterministic scanning, preprocessing, task persistence, Kling legacy API calls, polling, download, and validation. A Codex skill owns the semantic review-video analysis and the human approval gate; all network code is dependency-injected so automated tests are offline. Multi-view garment images are first registered as a reusable Kling multi-image costume element, then referenced by a `kling-v3` image-to-video task.

**Tech Stack:** Windows 11, bundled Python 3.12.14, `httpx==0.28.1`, `keyring==25.7.0`, `PyJWT==2.10.1`, `Pillow==11.3.0`, `opencv-python-headless==4.12.0.88`, `pytest==8.4.2`, PowerShell 7, Markdown Codex skill.

**Spec:** `docs/superpowers/specs/2026-10-23-kling-image-to-video-design.md`

## Global Constraints

- Project root is `F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵`.
- API base URL is exactly `https://api-beijing.klingai.com`; do not silently switch regions or authentication schemes.
- The only credential values are Windows Credential Manager entries `可灵图生视频 / access-key` and `可灵图生视频 / secret-key`; values never enter arguments, logs, JSON, Markdown, Git, or chat. A fixed internal `credential-state` metadata entry contains no key material, is not exposed by CLI/status JSON, and locks reads/status to ABSENT during interrupted pair updates.
- Access Key / Secret Key authentication uses HS256 JWT with `iss=AK`, `exp=now+1800`, and `nbf=now-5`.
- A SKU must have exactly one filename containing `正面`, 2–4 total images, and no image may be silently omitted.
- Source reference images and videos are read-only; every conversion writes a derived copy under the current run directory.
- Default generation is `kling-v3`, `mode=pro`, `sound=off`, 9:16, and at most 10 seconds.
- Analysis and automated tests perform zero real network calls and zero billable Kling operations.
- Only a direct current user instruction `开始生成 + 款号` authorizes element/video POST requests.
- A POST is never blindly retried; recovery first queries the saved `external_task_id`.
- Existing runs and outputs are never overwritten or deleted.
- Parent project workflow applies: Sol plans and independently reviews; the user approved `gpt-6-luna/xhigh` to implement.

---

## File Map

```text
.gitignore                                      Generated/user/private exclusions
AGENTS.md                                       Project safety and collaboration rules
pyproject.toml                                  Editable package and pytest configuration
requirements.lock.txt                           Exact runtime/test pins
01效果参考视频/.gitkeep                           Fixed input directory
02款号参考图/.gitkeep                             Fixed input directory
03生成结果/.gitkeep                               Fixed output directory
04系统配置/安装环境.ps1                            Create/update the project venv
04系统配置/运行可灵工作流.ps1                      Chinese command wrapper
04系统配置/设置可灵凭据.ps1                        Interactive hidden credential setup
src/kling_workflow/__init__.py                  Package metadata
src/kling_workflow/models.py                    Typed records and status enum
src/kling_workflow/task_store.py                Atomic JSON/Markdown run persistence
src/kling_workflow/assets.py                    SKU scan, validation, derived images, hashes
src/kling_workflow/video_analysis.py            Decode, sample, scene metrics, contact sheets
src/kling_workflow/prompting.py                 Shot-plan contract and Kling request prompts
src/kling_workflow/credentials.py               Credential Manager access and redacted status
src/kling_workflow/auth.py                      Short-lived JWT generation
src/kling_workflow/client.py                    Kling HTTP transport and schema parsing
src/kling_workflow/workflow.py                  State machine, idempotency, polling, download
src/kling_workflow/validation.py                Local MP4 verification and SHA-256
src/kling_workflow/cli.py                       Fixed command-line interface
tests/                                          Offline unit and workflow tests
.agents/skills/kling-image-to-video/SKILL.md    Versioned source of the Codex skill
项目运行说明.md                                   Beginner-facing operating guide
```

---

### Task 1: Project Skeleton, Typed Records, and Atomic Task Store

**Files:**
- Create: `.gitignore`
- Create: `AGENTS.md`
- Create: `pyproject.toml`
- Create: `requirements.lock.txt`
- Create: `src/kling_workflow/__init__.py`
- Create: `src/kling_workflow/models.py`
- Create: `src/kling_workflow/task_store.py`
- Create: `tests/test_models.py`
- Create: `tests/test_task_store.py`
- Create: `01效果参考视频/.gitkeep`
- Create: `02款号参考图/.gitkeep`
- Create: `03生成结果/.gitkeep`

**Interfaces:**
- Produces: `TaskStatus`, `ShotPlan(index: int, duration: int, prompt: str)`, `RunRecord`, `ProjectPaths(root: Path)`, `TaskStore.create_run() -> RunRecord`, `TaskStore.load() -> RunRecord`, `TaskStore.update() -> RunRecord`.
- Consumes: only Python standard library.

- [ ] **Step 1: Create pinned packaging files and bootstrap the isolated environment**

`requirements.lock.txt` must contain exactly:

```text
httpx==0.28.1
keyring==25.7.0
PyJWT==2.10.1
Pillow==11.3.0
opencv-python-headless==4.12.0.88
pytest==8.4.2
```

`pyproject.toml` must contain:

```toml
[build-system]
requires = ["setuptools>=75", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "kling-image-to-video-workflow"
version = "0.1.0"
requires-python = ">=3.12,<3.13"
dependencies = [
  "httpx==0.28.1",
  "keyring==25.7.0",
  "PyJWT==2.10.1",
  "Pillow==11.3.0",
  "opencv-python-headless==4.12.0.88",
]

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
addopts = "-ra"
testpaths = ["tests"]
```

Create and populate the venv:

```powershell
& 'C:\Users\user063\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.lock.txt
& '.\.venv\Scripts\python.exe' -m pip install -e .
```

Expected: Python reports 3.12.x and imports `httpx`, `keyring`, `jwt`, `PIL`, `cv2`, and `pytest`. Dependency download requires the normal sandbox/network approval at execution time.

- [ ] **Step 2: Write failing model and store tests**

```python
def test_shot_plan_rejects_duration_below_one():
    with pytest.raises(ValueError, match="至少 1 秒"):
        ShotPlan(index=1, duration=0, prompt="模特正面站立")

def test_update_is_atomic_and_preserves_history(tmp_path):
    store = TaskStore(ProjectPaths(tmp_path))
    run = store.create_run("KF123456", now=datetime(2026, 10, 23, 9, 30, tzinfo=timezone.utc))
    store.update(run.run_dir, status=TaskStatus.WAITING_APPROVAL, prompt_sha256="a" * 64)
    loaded = store.load(run.run_dir)
    assert loaded.status is TaskStatus.WAITING_APPROVAL
    assert loaded.prompt_sha256 == "a" * 64
    assert not list(run.run_dir.glob("*.tmp"))
```

- [ ] **Step 3: Run the focused tests and verify RED**

Run:

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_models.py tests/test_task_store.py -q
```

Expected: collection fails because `kling_workflow.models` and `kling_workflow.task_store` do not exist.

- [ ] **Step 4: Implement the minimal records/store and project safety files**

`TaskStatus` must be a `StrEnum` containing:

```python
class TaskStatus(StrEnum):
    ANALYZING = "分析中"
    WAITING_APPROVAL = "等待用户确认"
    APPROVED = "已确认待提交"
    ELEMENT_SUBMITTING = "元素提交中"
    ELEMENT_PROCESSING = "元素生成中"
    VIDEO_SUBMITTING = "视频提交中"
    VIDEO_PROCESSING = "视频生成中"
    DOWNLOADING = "下载中"
    COMPLETED = "已完成"
    FAILED = "失败"
    TIMED_OUT = "超时待续查"
```

Use these public record shapes and atomic-write pattern:

```python
@dataclass(frozen=True)
class ShotPlan:
    index: int
    duration: int
    prompt: str

    def __post_init__(self) -> None:
        if self.duration < 1:
            raise ValueError("每段分镜至少 1 秒")

@dataclass(frozen=True)
class ProjectPaths:
    root: Path

    @property
    def results(self) -> Path:
        return self.root / "03生成结果"

@dataclass
class RunRecord:
    sku: str
    run_dir: Path
    status: TaskStatus
    prompt_sha256: str | None = None
    element_external_id: str | None = None
    element_task_id: str | None = None
    video_external_id: str | None = None
    video_task_id: str | None = None

def _atomic_json(path: Path, payload: dict[str, object]) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)
```

`TaskStore.update()` must write UTF-8 JSON to a sibling temporary file, flush and `os.fsync()`, then call `os.replace()`. `create_run()` must use `03生成结果/<sku>/YYYYMMDD-HHMMSS` and fail rather than reuse an existing directory.

`.gitignore` must exclude `.venv/`, `01效果参考视频/*`, `02款号参考图/*`, `03生成结果/*`, `*.mp4`, `*.mov`, `*.jwt`, `*.key`, `__pycache__/`, and `.pytest_cache/`, while re-including each `.gitkeep`.

- [ ] **Step 5: Run the focused tests and verify GREEN**

Run the Step 3 command. Expected: all tests pass.

- [ ] **Step 6: Commit the independently testable task**

```powershell
git add .gitignore AGENTS.md pyproject.toml requirements.lock.txt src tests 01效果参考视频 02款号参考图 03生成结果
git commit -m "chore: scaffold safe Kling workflow"
```

---

### Task 2: SKU Asset Validation and Non-Destructive Image Preparation

**Files:**
- Create: `src/kling_workflow/assets.py`
- Create: `tests/test_assets.py`

**Interfaces:**
- Consumes: `ProjectPaths` from Task 1.
- Produces: `ImageAsset(path: Path, role: str, sha256: str, width: int, height: int)`, `PreparedImage(source: Path, api_path: Path, role: str, source_sha256: str, derived_sha256: str)`, `PreparedAssets(sku: str, frontal: PreparedImage, references: tuple[PreparedImage, ...], first_frame: Path)`, `scan_sku_images(paths, sku) -> tuple[ImageAsset, ...]`, `prepare_api_images(assets, run_dir) -> PreparedAssets`, `element_fingerprint(prepared) -> str`.

- [ ] **Step 1: Write failing validation tests**

```python
def test_scan_requires_exactly_one_front_image(project, make_image):
    make_image(project.sku_dir("KF1") / "01侧面.jpg")
    make_image(project.sku_dir("KF1") / "02背面.jpg")
    with pytest.raises(AssetError, match="恰好一张.*正面"):
        scan_sku_images(project, "KF1")

def test_scan_rejects_more_than_four_without_dropping(project, make_image):
    for name in ["01正面.jpg", "02侧面.jpg", "03背面.jpg", "04细节.jpg", "05细节.jpg"]:
        make_image(project.sku_dir("KF1") / name)
    with pytest.raises(AssetError, match="最多 4 张"):
        scan_sku_images(project, "KF1")

def test_prepare_pads_front_to_nine_sixteen_without_touching_source(project, make_image, tmp_path):
    source = make_image(project.sku_dir("KF1") / "01正面.webp", size=(1200, 1200))
    make_image(project.sku_dir("KF1") / "02背面.jpg", size=(1200, 1600))
    before = sha256_file(source)
    prepared = prepare_api_images(scan_sku_images(project, "KF1"), tmp_path)
    assert Image.open(prepared.first_frame).size == (1080, 1920)
    assert sha256_file(source) == before
    assert prepared.frontal.suffix.lower() == ".png"
```

- [ ] **Step 2: Run the asset tests and verify RED**

Run:

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_assets.py -q
```

Expected: import failure for `kling_workflow.assets`.

- [ ] **Step 3: Implement deterministic scanning and derived copies**

Rules in code:

```python
ALLOWED_SOURCE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
API_SUFFIXES = {".jpg", ".jpeg", ".png"}
MIN_SIDE = 300
MAX_BYTES = 10 * 1024 * 1024
MIN_RATIO = 1 / 2.5
MAX_RATIO = 2.5
```

Sort with `(path.name.casefold(), path.name)`. Require 2–4 images and exactly one name containing `正面`. Use `ImageOps.contain()` and a neutral corner-sampled background to create a 1080×1920 first-frame copy without cropping. Convert WEBP to PNG. If a source exceeds API size, write a quality-stepped JPEG derived copy and stop if it cannot be reduced below 10 MB without going below 1080 px on the long side. Never modify source metadata or bytes.

`element_fingerprint()` must hash a canonical JSON containing SKU, ordered original SHA-256 values, derived SHA-256 values, role (`frontal`/`reference`), and transform parameters.

The scanner and preparation flow must follow this public structure:

```python
def scan_sku_images(paths: ProjectPaths, sku: str) -> tuple[ImageAsset, ...]:
    sku_dir = paths.root / "02款号参考图" / sku
    files = sorted(
        (p for p in sku_dir.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_SOURCE_SUFFIXES),
        key=lambda p: (p.name.casefold(), p.name),
    )
    if not 2 <= len(files) <= 4:
        raise AssetError(f"款号 {sku} 必须有 2–4 张参考图，可灵多图元素最多 4 张")
    fronts = [p for p in files if "正面" in p.stem]
    if len(fronts) != 1:
        raise AssetError(f"款号 {sku} 必须恰好一张文件名包含“正面”的图片")
    return tuple(_inspect_image(p, "frontal" if p == fronts[0] else "reference") for p in files)

def element_fingerprint(prepared: PreparedAssets) -> str:
    rows = [
        {"role": item.role, "source": item.source_sha256, "derived": item.derived_sha256}
        for item in (prepared.frontal, *prepared.references)
    ]
    canonical = json.dumps({"sku": prepared.sku, "images": rows, "first_frame": "1080x1920-pad"}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

- [ ] **Step 4: Run asset tests and verify GREEN**

Run the Step 2 command. Expected: all tests pass.

- [ ] **Step 5: Commit**

```powershell
git add src/kling_workflow/assets.py tests/test_assets.py
git commit -m "feat: validate and prepare garment references"
```

---

### Task 3: Offline Reference-Video Sampling and Prompt Contract

**Files:**
- Create: `src/kling_workflow/video_analysis.py`
- Create: `src/kling_workflow/prompting.py`
- Create: `tests/test_video_analysis.py`
- Create: `tests/test_prompting.py`

**Interfaces:**
- Consumes: `ShotPlan`, `ProjectPaths`.
- Produces: `VideoMetadata`, `AnalysisManifest`, `extract_analysis_manifest(video_paths, run_dir, decoder_factory)`, `validate_shots(shots, duration)`, `render_prompt_markdown()`, `build_video_payload()`.

- [ ] **Step 1: Write failing decoder and prompt-contract tests**

```python
def test_extract_manifest_keeps_source_hash_and_timestamped_frames(fake_decoder, tmp_path):
    manifest = extract_analysis_manifest([Path("reference.mp4")], tmp_path, lambda _: fake_decoder)
    assert manifest.videos[0].sample_timestamps == [0.0, 1.0, 2.0, 3.0]
    assert manifest.contact_sheets[0].exists()

def test_validate_shots_requires_exact_total_duration():
    shots = [ShotPlan(1, 4, "<<<element_1>>> 正面站立"), ShotPlan(2, 5, "缓慢转身")]
    with pytest.raises(PromptError, match="总时长必须等于 10 秒"):
        validate_shots(shots, duration=10)

def test_video_payload_uses_custom_multishot_and_no_free_prompt(prepared, shots):
    payload = build_video_payload(prepared, shots, element_id=163, external_task_id="run-1")
    assert payload["model_name"] == "kling-v3"
    assert payload["mode"] == "pro"
    assert payload["duration"] == "10"
    assert payload["multi_shot"] is True
    assert payload["shot_type"] == "customize"
    assert "prompt" not in payload
    assert payload["element_list"] == [{"element_id": 163}]
```

- [ ] **Step 2: Run focused tests and verify RED**

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_video_analysis.py tests/test_prompting.py -q
```

Expected: both modules are missing.

- [ ] **Step 3: Implement sampling, contact sheets, and strict shot schema**

Use an injected decoder protocol in tests and OpenCV in production. Production decoding must use `cv2.VideoCapture`; record the backend name, frame count, FPS, dimensions, duration, and SHA-256. Sample at 1-second intervals plus histogram-difference scene boundaries, deduplicate timestamps within 250 ms, and place timestamp labels below frames in a Pillow contact sheet. Decode failure must name the exact video path and must not create a prompt.

`validate_shots()` rules:

```python
if not 1 <= len(shots) <= 6:
    raise PromptError("分镜必须为 1–6 段")
if any(shot.duration < 1 for shot in shots):
    raise PromptError("每段分镜至少 1 秒")
if sum(shot.duration for shot in shots) != duration or duration > 10:
    raise PromptError(f"分镜总时长必须等于 {duration} 秒且不超过 10 秒")
if any(len(shot.prompt) > 512 for shot in shots):
    raise PromptError("单段提示词不得超过 512 个字符")
```

Every shot prompt must contain `<<<element_1>>>` and the fixed garment-protection suffix. `build_video_payload()` must read first-frame Base64 without a `data:` prefix and set `sound="off"`.

Use this payload shape:

```python
def build_video_payload(
    prepared: PreparedAssets,
    shots: Sequence[ShotPlan],
    element_id: int,
    external_task_id: str,
) -> dict[str, object]:
    duration = sum(shot.duration for shot in shots)
    validate_shots(shots, duration)
    return {
        "model_name": "kling-v3",
        "image": base64.b64encode(prepared.first_frame.read_bytes()).decode("ascii"),
        "multi_shot": True,
        "shot_type": "customize",
        "multi_prompt": [
            {"index": shot.index, "prompt": shot.prompt, "duration": str(shot.duration)}
            for shot in shots
        ],
        "negative_prompt": "",
        "element_list": [{"element_id": element_id}],
        "duration": str(duration),
        "mode": "pro",
        "sound": "off",
        "external_task_id": external_task_id,
        "watermark_info": {"enabled": False},
    }
```

- [ ] **Step 4: Run focused tests and verify GREEN**

Run the Step 2 command. Expected: all tests pass.

- [ ] **Step 5: Commit**

```powershell
git add src/kling_workflow/video_analysis.py src/kling_workflow/prompting.py tests/test_video_analysis.py tests/test_prompting.py
git commit -m "feat: analyze reference videos and validate storyboards"
```

---

### Task 4: Credential Manager, JWT, and Typed Kling Client

**Files:**
- Create: `src/kling_workflow/credentials.py`
- Create: `src/kling_workflow/auth.py`
- Create: `src/kling_workflow/client.py`
- Create: `tests/test_credentials.py`
- Create: `tests/test_auth.py`
- Create: `tests/test_client.py`

**Interfaces:**
- Produces: `CredentialStore.status() -> dict[str, str]`, `CredentialStore.read() -> tuple[str, str]`, `encode_token(ak, sk, now) -> str`, `KlingClient.check_connection()`, `KlingClient.create_element(prepared, sku, external_task_id) -> RemoteTask`, `KlingClient.query_element(task_id=None, external_task_id=None) -> RemoteElement`, `KlingClient.create_video(payload) -> RemoteTask`, `KlingClient.query_video(task_id=None, external_task_id=None) -> RemoteVideo`, `KlingClient.query_video_by_external_id(external_task_id) -> RemoteVideo`, `KlingClient.download(url, destination, *, allowed_root) -> Path`.
- Consumes: payload dictionaries produced by Task 3; low-level `api_transport` and `download_transport` injection points for offline tests plus injectable host resolver; configurable positive `max_download_bytes`. The module owns separate clients with no default auth, cookies, hooks, proxies, mounts, or environment-derived proxy configuration.

- [ ] **Step 1: Write failing security and request-schema tests**

```python
def test_status_never_returns_secret_values(fake_keyring):
    store = CredentialStore(fake_keyring)
    assert store.status() == {"access-key": "PRESENT", "secret-key": "PRESENT"}
    assert "actual-ak" not in repr(store.status())

def test_jwt_claims_are_short_lived():
    token = encode_token("ak", "sk", now=1_800_000_000)
    claims = jwt.decode(token, "sk", algorithms=["HS256"], options={"verify_exp": False, "verify_nbf": False})
    assert claims == {"iss": "ak", "exp": 1_800_001_800, "nbf": 1_799_999_995}

def test_create_element_uses_all_ordered_references(prepared):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={
            "code": 0, "message": "SUCCEED", "request_id": "req-safe",
            "data": {"task_id": "task-1", "task_status": "submitted",
                     "task_info": {"external_task_id": "element-run-1"}},
        }, request=request)
    transport = httpx.MockTransport(handler)
    client = KlingClient(
        "https://api-beijing.klingai.com",
        token_provider=lambda: "jwt",
        api_transport=transport,
        download_transport=httpx.MockTransport(handler),
    )
    client.create_element(prepared, "KF1", "element-run-1")
    body = json.loads(requests[-1].content)
    assert body["reference_type"] == "image_refer"
    assert len(body["element_image_list"]["refer_images"]) == len(prepared.references)
    assert body["tag_list"] == [{"tag_id": "o_105"}]
```

- [ ] **Step 2: Run focused tests and verify RED**

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_credentials.py tests/test_auth.py tests/test_client.py -q
```

Expected: missing modules.

- [ ] **Step 3: Implement redacted credential access, JWT, and API methods**

Use keyring only through the fixed service and usernames:

```python
SERVICE = "可灵图生视频"
ACCESS_USER = "access-key"
SECRET_USER = "secret-key"
STATE_USER = "credential-state"  # fixed internal transaction marker; never exposed in CLI/status JSON
```

Every API and download request explicitly disables redirects. Downloads require an explicit `allowed_root`, reject non-public URL destinations, send no client Authorization/auth/cookies, and enforce the configured byte limit before publishing a nonempty file.

JWT generation is exactly:

```python
def encode_token(access_key: str, secret_key: str, now: int | None = None) -> str:
    issued = int(time.time()) if now is None else now
    return jwt.encode(
        {"iss": access_key, "exp": issued + 1800, "nbf": issued - 5},
        secret_key,
        algorithm="HS256",
        headers={"alg": "HS256", "typ": "JWT"},
    )
```

The client must centralize safe request handling:

```python
def _request(self, method: str, path: str, **kwargs: object) -> dict[str, object]:
    headers = {"Authorization": f"Bearer {self._token_provider()}", "Content-Type": "application/json"}
    try:
        response = self._api_client.request(method, f"{self.base_url}{path}", headers=headers, **kwargs)
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPError as exc:
        raise KlingError(f"可灵网络请求失败：{type(exc).__name__}") from None
    if payload.get("code") != 0:
        raise KlingError(f"可灵接口失败：{payload.get('message', '未知错误')}；request_id={payload.get('request_id', '')}")
    return payload
```

Never include `kwargs`, request headers, response download URLs, or exception request bodies in the error string.

`CredentialStore.read()` raises `CredentialError("可灵凭据未完整配置，请先运行“设置可灵凭据”")` if either actual entry is absent. `set_interactive()` uses `getpass.getpass()` and never echoes values. Before either actual value changes, it writes and reads back the fixed `credential-state` marker; while marked, read refuses and the only public status fields remain `access-key`/`secret-key` as `ABSENT`. It deletes the marker only after both new values have been read back and matched. The marker is internal safety metadata—not a third credential—and must never appear in logs, chat, or status JSON.

`KlingClient` must set `Authorization: Bearer <fresh JWT>` immediately before each request but must redact authorization, Base64 image fields, JWT, and download query strings from all exceptions. Exact routes:

```python
ELEMENTS = "/v1/general/advanced-custom-elements"
VIDEOS = "/v1/videos/image2video"
```

Use 30-second connect/write/read timeouts for POST/GET. Validate `code == 0`; parse required IDs/status fields; preserve only safe `request_id`, `message`, and deduction fields. `check_connection()` performs only `GET /v1/general/advanced-custom-elements?pageNum=1&pageSize=1`.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run the Step 2 command. Expected: all tests pass and captured logs contain no fake AK, SK, JWT, or Base64 body.

- [ ] **Step 5: Commit**

```powershell
git add src/kling_workflow/credentials.py src/kling_workflow/auth.py src/kling_workflow/client.py tests/test_credentials.py tests/test_auth.py tests/test_client.py
git commit -m "feat: add secure Kling authentication and client"
```

---

### Task 5: Idempotent Workflow State Machine and Recovery

**Files:**
- Create: `src/kling_workflow/workflow.py`
- Create: `tests/test_workflow.py`

**Interfaces:**
- Consumes: Tasks 1–4 interfaces.
- Produces: `Workflow.prepare(sku)`, `Workflow.save_prompt(run_dir, analysis, shots)`, `Workflow.generate(sku, prompt_sha, paid_confirmation)`, `Workflow.resume(sku)`.

- [ ] **Step 1: Write failing approval, idempotency, and recovery tests**

```python
def test_prepare_is_offline_and_never_reads_credentials(workflow, creds, client):
    workflow.prepare("KF1")
    creds.read.assert_not_called()
    client.create_element.assert_not_called()
    client.create_video.assert_not_called()

def test_generate_requires_matching_prompt_hash(workflow, waiting_run, client):
    with pytest.raises(ApprovalError, match="提示词版本不一致"):
        workflow.generate("KF1", "wrong", paid_confirmation=True)
    client.create_element.assert_not_called()

def test_post_timeout_recovers_by_external_id_before_any_second_post(workflow, client, waiting_run):
    client.create_video.side_effect = NetworkUnknownOutcome("timeout")
    client.query_video_by_external_id.return_value = RemoteVideo(task_id="t1", status="processing")
    result = workflow.generate("KF1", waiting_run.prompt_sha256, paid_confirmation=True)
    assert result.status is TaskStatus.VIDEO_PROCESSING
    assert client.create_video.call_count == 1
    client.query_video_by_external_id.assert_called_once()

def test_resume_never_creates_a_new_paid_task(workflow, timed_out_run, client):
    workflow.resume("KF1")
    client.create_element.assert_not_called()
    client.create_video.assert_not_called()
```

- [ ] **Step 2: Run workflow tests and verify RED**

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_workflow.py -q
```

Expected: missing `kling_workflow.workflow`.

- [ ] **Step 3: Implement the explicit state machine**

`prepare()` scans SKU assets, hashes all reference videos, extracts contact sheets, writes `动作分镜分析-输入.json`, and returns the run directory without reading credentials.

`save_prompt()` validates the structured analysis and shots, writes `动作分镜分析.md` and `可灵提示词.md`, calculates the prompt SHA-256, and changes the state from `分析中` to `等待用户确认`.

`generate()` must enforce:

```python
if not paid_confirmation:
    raise ApprovalError("缺少用户当前明确的开始生成确认")
if run.status is not TaskStatus.WAITING_APPROVAL:
    raise ApprovalError("该任务不是等待确认状态")
if not hmac.compare_digest(run.prompt_sha256, prompt_sha):
    raise ApprovalError("提示词版本不一致，请重新显示并确认")
```

The idempotent creation branch must have this order:

```python
run = self.store.update(run.run_dir, status=TaskStatus.APPROVED, approved_at=self.clock.now_iso())
element = self._find_confirmed_cached_element(run.element_fingerprint)
if element is None:
    element_external = run.element_external_id or self.ids.new("element", run.sku)
    run = self.store.update(run.run_dir, element_external_id=element_external, status=TaskStatus.ELEMENT_SUBMITTING)
    element = self._create_or_recover_element(run, element_external)
video_external = run.video_external_id or self.ids.new("video", run.sku)
run = self.store.update(run.run_dir, video_external_id=video_external, status=TaskStatus.VIDEO_SUBMITTING)
remote = self._create_or_recover_video(run, video_external, element.element_id)
return self._poll_download_and_validate(run, remote)
```

`_create_or_recover_element()` and `_create_or_recover_video()` catch only `NetworkUnknownOutcome`; each first queries its saved external ID and returns the recovered task if found. A confirmed remote `not found` may be reported for manual retry, but this first release must not automatically issue a second POST.

Persist a UUID-based `external_task_id` before every allowed POST. Cache element IDs by element fingerprint in a non-secret `element-cache.json`; confirm a cached element by read-only query before reuse. Poll with injected `clock.sleep`, 10-second production intervals, and a 30-minute deadline. On remote failed status, record safe message/request/task IDs. On deadline, set `超时待续查`; `resume()` performs GET/download only.

- [ ] **Step 4: Run workflow tests and verify GREEN**

Run the Step 2 command. Expected: all tests pass, including explicit assertions that offline/recovery paths issue no POST.

- [ ] **Step 5: Commit**

```powershell
git add src/kling_workflow/workflow.py tests/test_workflow.py
git commit -m "feat: orchestrate idempotent Kling generation"
```

---

### Task 6: MP4 Validation, CLI, and PowerShell Entrypoints

**Files:**
- Create: `src/kling_workflow/validation.py`
- Create: `src/kling_workflow/cli.py`
- Create: `tests/test_validation.py`
- Create: `tests/test_cli.py`
- Create: `04系统配置/安装环境.ps1`
- Create: `04系统配置/运行可灵工作流.ps1`
- Create: `04系统配置/设置可灵凭据.ps1`

**Interfaces:**
- Consumes: `Workflow`, `CredentialStore`, `KlingClient`.
- Produces: `validate_video(path) -> VideoValidation`, CLI commands `init`, `prepare`, `save-prompt`, `credential-status`, `credential-set`, `check-connection`, `generate`, `resume`.

- [ ] **Step 1: Write failing validation and command-gate tests**

```python
def test_validate_rejects_non_nine_sixteen(fake_video_decoder, tmp_path):
    result = validate_video(tmp_path / "wide.mp4", decoder=fake_video_decoder(width=1920, height=1080, duration=10))
    assert result.ok is False
    assert "9:16" in result.errors[0]

def test_generate_cli_requires_explicit_confirmation(cli_runner, fake_workflow):
    result = cli_runner(["generate", "--sku", "KF1", "--prompt-sha", "a" * 64])
    assert result.exit_code == 2
    assert "--confirm-paid-request" in result.stderr
    fake_workflow.generate.assert_not_called()

def test_credential_status_output_is_redacted(cli_runner, fake_store):
    result = cli_runner(["credential-status"])
    assert result.stdout.strip() == '{"access-key":"PRESENT","secret-key":"PRESENT"}'
    assert "actual-secret" not in result.stdout + result.stderr
```

- [ ] **Step 2: Run focused tests and verify RED**

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_validation.py tests/test_cli.py -q
```

Expected: missing validation and CLI modules.

- [ ] **Step 3: Implement validation and fixed commands**

`validate_video()` uses OpenCV to decode the first, middle, and last frames; requires a non-empty file, positive frame count/duration, duration `<= 10.25`, and aspect ratio within 1% of 9:16. It writes `视频校验.json` with dimensions, duration, decoder backend, file size, SHA-256, and errors.

The CLI must return a single UTF-8 JSON result to stdout and human-readable Chinese errors to stderr. `generate` requires both `--prompt-sha` and `--confirm-paid-request`; this boolean only represents the direct user instruction observed by the Codex skill.

Build explicit subparsers, not free-form command execution:

```python
parser = argparse.ArgumentParser(prog="kling-workflow")
sub = parser.add_subparsers(dest="command", required=True)
sub.add_parser("init")
prepare = sub.add_parser("prepare")
prepare.add_argument("--sku", required=True)
save = sub.add_parser("save-prompt")
save.add_argument("--run", type=Path, required=True)
save.add_argument("--analysis", type=Path, required=True)
save.add_argument("--shots", type=Path, required=True)
sub.add_parser("credential-status")
sub.add_parser("credential-set")
sub.add_parser("check-connection")
generate = sub.add_parser("generate")
generate.add_argument("--sku", required=True)
generate.add_argument("--prompt-sha", required=True)
generate.add_argument("--confirm-paid-request", action="store_true", required=True)
resume = sub.add_parser("resume")
resume.add_argument("--sku", required=True)
```

PowerShell wrapper mapping:

```powershell
switch ($Command) {
  '初始化'     { $argsList = @('init') }
  '分析款号'   { $argsList = @('prepare', '--sku', $Sku) }
  '检查凭据'   { $argsList = @('credential-status') }
  '设置凭据'   { $argsList = @('credential-set') }
  '检查连接'   { $argsList = @('check-connection') }
  '开始生成'   { $argsList = @('generate', '--sku', $Sku, '--prompt-sha', $PromptSha, '--confirm-paid-request') }
  '继续查询'   { $argsList = @('resume', '--sku', $Sku) }
  default      { throw "不支持的命令：$Command" }
}
```

No wrapper accepts AK, SK, JWT, image Base64, or Authorization values.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run the Step 2 command. Expected: all tests pass.

- [ ] **Step 5: Commit**

```powershell
git add src/kling_workflow/validation.py src/kling_workflow/cli.py tests/test_validation.py tests/test_cli.py 04系统配置
git commit -m "feat: add verified CLI and Windows launchers"
```

---

### Task 7: Codex Skill and Beginner Operating Guide

**Files:**
- Create: `.agents/skills/kling-image-to-video/SKILL.md`
- Create: `tests/test_skill_contract.py`
- Create: `项目运行说明.md`
- Install after validation: `C:\Users\user063\.codex\skills\kling-image-to-video\SKILL.md`

**Interfaces:**
- Consumes: Task 6 wrapper commands and JSON outputs.
- Produces: natural-language triggers for analysis, approved generation, and resume.

- [ ] **Step 1: Invoke required skill-authoring guidance before editing**

The implementer must read completely:

```text
C:\Users\user063\.codex\skills\.system\skill-creator\SKILL.md
C:\Users\user063\.codex\skills\writing-skills\SKILL.md
```

Then write the failing contract test.

- [ ] **Step 2: Write the failing skill contract test**

```python
def test_skill_contains_review_and_paid_call_gates():
    text = Path(".agents/skills/kling-image-to-video/SKILL.md").read_text("utf-8")
    assert "分析款号" in text
    assert "开始生成 + 款号" in text
    assert "不得运行开始生成" in text
    assert "--confirm-paid-request" in text
    assert "view_image" in text
    assert "不要显示或记录 Access Key、Secret Key、JWT" in text
```

- [ ] **Step 3: Run the contract test and verify RED**

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_skill_contract.py -q
```

Expected: `SKILL.md` does not exist.

- [ ] **Step 4: Implement the skill workflow and guide**

The skill must instruct Codex to:

1. Resolve the project root exactly and run `分析款号`.
2. Read the non-secret manifest, use `view_image` on every generated contact sheet, and write structured shot analysis based only on visible reference evidence.
3. Create 1–6 shot prompts totaling no more than 10 seconds, pass them through `save-prompt`, and show the complete prompt plus SHA to the user.
4. Stop after presenting the prompt. It must say verbatim: `用户未明确发送“开始生成 + 款号”时，不得运行开始生成。`
5. Only after the direct instruction, run `开始生成` with the exact saved prompt SHA.
6. For `继续查询`, run only the resume path and never create a new task.
7. Never request, display, copy, or log AK, SK, JWT, Credential Manager values, or Authorization headers.

The versioned skill source must begin with this complete trigger and safety contract:

```markdown
---
name: kling-image-to-video
description: 使用可灵 API 完成服装多图生成视频工作流。用户说“分析款号”“生成可灵提示词”“开始生成 + 款号”“继续查询可灵任务”，或要求依据效果参考视频分析动作和分镜时使用。先离线分析并展示提示词；只有用户当前明确发送“开始生成 + 款号”后才允许付费提交。
---

# 可灵图生视频

## 安全闸门

- 用户未明确发送“开始生成 + 款号”时，不得运行开始生成。
- 不要显示或记录 Access Key、Secret Key、JWT、Authorization 或 Windows 凭据值。
- 分析阶段不得联网，不得读取凭据，不得产生可灵费用。
- 继续查询只能恢复已有任务，不得创建新任务。

## 分析流程

1. 运行 `分析款号`，读取返回的任务目录和非敏感清单。
2. 对清单中的每张联系表调用 `view_image`，只依据可见画面总结动作、分镜、景别、运镜和秒数。
3. 写入结构化分析 JSON 与分镜 JSON，运行 `save-prompt`。
4. 向用户完整展示提示词、款号、总时长和提示词 SHA，然后停止等待。

## 生成流程

只有用户当前消息明确包含“开始生成”和对应款号时，才运行 `开始生成 --prompt-sha <刚展示的 SHA> --confirm-paid-request`。完成后报告本地 MP4 路径和校验结果。
```

`项目运行说明.md` must give three copy-ready examples, the exact folder layout, image naming rules, credential setup as one visible action, the cost/IP notice, recovery behavior, and the four-image official limit.

- [ ] **Step 5: Run the contract and all skill validation tools**

Run:

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_skill_contract.py -q
```

Expected: PASS. Also run every validator required by `skill-creator`/`writing-skills`; expected: no schema or trigger failures.

- [ ] **Step 6: Commit the versioned skill source and guide**

```powershell
git add .agents/skills/kling-image-to-video/SKILL.md tests/test_skill_contract.py 项目运行说明.md
git commit -m "feat: add natural-language Kling Codex skill"
```

Do not install globally yet; Task 8 installs only the validated committed copy.

---

### Task 8: Full Offline Acceptance, Global Skill Installation, and Read-Only Connection Check

**Files:**
- Modify only if verification exposes a defect: files owned by Tasks 1–7 plus their matching tests.
- Install exact copy: `C:\Users\user063\.codex\skills\kling-image-to-video\SKILL.md`

**Interfaces:**
- Consumes: complete package, wrappers, and committed project skill.
- Produces: verified local installation; no billable task.

- [ ] **Step 1: Run the entire offline test suite from a clean process**

```powershell
& '.\.venv\Scripts\python.exe' -m pytest -q
```

Expected: all tests pass, no skipped security/idempotency tests, and fake transports confirm zero real network requests.

- [ ] **Step 2: Run source and secret scans**

```powershell
git status --short
git diff --check
rg -n -i "access.?key|secret.?key|authorization|bearer|jwt" . -g '!docs/superpowers/**' -g '!tests/**'
```

Expected: only variable names, fixed service labels, and redaction instructions; no credential-looking values. Git status contains no user assets, outputs, videos, images, tokens, or temporary files.

- [ ] **Step 3: Install the validated skill copy**

Create `C:\Users\user063\.codex\skills\kling-image-to-video` if absent, then copy the committed project `SKILL.md`. Compare SHA-256 of source and installed copy; expected hashes are identical. This step may require sandbox approval because it writes outside the project root.

- [ ] **Step 4: Open a visible terminal for one-time hidden credential entry**

Run `04系统配置\设置可灵凭据.ps1` in the user-visible Codex terminal. The user enters AK and SK directly into the hidden prompts; the agent must not read terminal input or ask the user to paste credentials into chat. Setup also writes a fixed, key-free internal transaction marker named `credential-state` under the same Windows Credential Manager service before changing either value; it is removed only after both entries are verified. This is safety metadata, not a third credential, and never appears in CLI output or status JSON. If setup is interrupted, both public statuses remain `ABSENT` until setup succeeds again.

- [ ] **Step 5: Verify credential presence and perform a read-only API check**

```powershell
& '.\04系统配置\运行可灵工作流.ps1' -Command 检查凭据
& '.\04系统配置\运行可灵工作流.ps1' -Command 检查连接
```

Expected: credential fields are exactly `PRESENT`, and the read-only GET returns a successful non-secret request ID/result. If Beijing does not support the required endpoint or authentication, record the observed non-secret error and stop; do not switch domains or create an element/video.

- [ ] **Step 6: Sol independent review**

The parent Sol agent must independently inspect the diff, re-run the full suite, verify the installed skill hash, verify credential output redaction, and prove that no real POST or media download occurred during acceptance.

- [ ] **Step 7: Commit only evidence-safe final fixes**

```powershell
git add -A
git commit -m "test: verify Kling workflow acceptance"
git status --short --branch
```

Expected: clean `main`. Do not add user inputs/outputs, connection responses containing account details, or credentials.
