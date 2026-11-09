# Seedance 安全串行批量提交 Implementation Plan

> 后续变更（2026-11-02）：本计划保留为实施当时的历史记录。当前项目已按用户新指令切换为 `Seedance-2.0-pro`、`720p`；仅 Aimaxhug Seedance 在分析前把非整数参考视频尾部裁到向下取整的 4–15 秒整数，原文件保留，其他模型不变。当前生效规则以 `docs/当前需求与审查口径.md` 为准。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不依赖供应商批量接口、幂等键或任务列表的前提下，让现有项目按编号参考组串行提交 Aimaxhug Seedance 任务，并在任一创建结果不明时立即停止整批。

**Architecture:** 继续由现有 `batch-generate` 完成全部参考组的本地预检；每组调用 Seedance 工作流的“只提交”模式，上传完成后仅执行一次创建 POST，持久化 `task_id` 后才允许进入下一组。任务查询仍走只读 GET；按款号续查时枚举所有已登记 Aimaxhug 任务，逐个恢复，不对缺少 `task_id` 的记录发起创建或猜测查询编号。

**Tech Stack:** Python 3.12、pytest、httpx、现有 `TaskStore`/`SeedanceWorkflow`/Windows Credential Manager。

**Spec:** `docs/当前需求与审查口径.md`、`docs/Seedance接口接入说明.md`

## Global Constraints

- 只有当前消息明确“开始生成 + 款号”并通过 `--confirm-paid-request` 时才能创建付费任务。
- 每个编号参考组独立绑定素材、提示词 SHA、版本、任务 ID 和输出；按编号升序串行提交。
- 每个参考组最多一次创建 POST；HTTP 502、超时、无 `task_id` 或响应不明统一进入 `creation_unknown`，立即停止后续参考组且禁止自动重提。
- 已取得的 `task_id` 必须先原子落盘；续查只允许 GET 已知 ID，间隔固定 10 秒。
- 固定 9:16、1080p；动作参考总时长必须精确为 4–15 秒整数，禁止取整或改速。
- 下载字段和无水印证明未验证时，只能记录远端完成，不能进入 `02_待审核`。
- 不修改、迁移或重提旧可灵任务和既有 `creation_unknown` 记录。
- 不读取、显示、记录或传递 API Key；测试使用合成数据和模拟传输，不访问真实生成接口。

---

### Task 1: 打开“仅提交”合同并保持交付闸门

**Files:**
- Modify: `src/kling_workflow/provider_config.py`
- Test: `tests/test_provider_routing.py`

**Interfaces:**
- Produces: `require_generation_contract() -> None`，只表示创建/查询提交合同已具备；`ProviderConfig.status()` 同时报告 `ready_for_batch_submission=True` 与 `ready_for_delivery=False`。

- [x] **Step 1: Write the failing test**

```python
def test_aimaxhug_status_opens_safe_submission_but_not_delivery(tmp_path):
    settings(tmp_path)
    status = cli._dispatch(Namespace(command="provider-status"), root=tmp_path)
    assert status["ready_for_batch_submission"] is True
    assert status["ready_for_delivery"] is False
    require_generation_contract()
```

- [x] **Step 2: Run test to verify it fails**

Run: `.venv\Scripts\python.exe -m pytest tests/test_provider_routing.py::test_aimaxhug_status_opens_safe_submission_but_not_delivery -q`

Expected: FAIL，因为状态字段不存在且 `require_generation_contract()` 仍抛出阻断异常。

- [x] **Step 3: Write minimal implementation**

将供应商状态拆成“可安全提交”和“可自动交付”两个维度；创建/查询合同闸门返回，不改动完成结果下载闸门。

- [x] **Step 4: Run test to verify it passes**

Run: `.venv\Scripts\python.exe -m pytest tests/test_provider_routing.py -q`

Expected: PASS。

### Task 2: 每组只提交并在取得任务 ID 后继续下一组

**Files:**
- Modify: `src/kling_workflow/seedance_workflow.py`
- Modify: `src/kling_workflow/cli.py`
- Test: `tests/test_seedance_product_workflow.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Produces: `SeedanceWorkflow.generate(..., submit_only: bool = False) -> RunRecord`。
- Consumes: `TaskStore.update(..., video_task_id=...)` 的原子记录；CLI `batch-generate` 固定传 `submit_only=True`。

- [x] **Step 1: Write failing workflow test**

```python
def test_submit_only_returns_after_task_id_without_get(tmp_path):
    flow, _ = make_flow(tmp_path)
    run = reviewed(flow)
    calls = attach_remote(flow, run)
    result = flow.generate("KF1", run.prompt_sha256, True, submit_only=True)
    assert result.status is TaskStatus.VIDEO_PROCESSING
    assert result.video_task_id == "task_test"
    assert [call[0] for call in calls] == ["UPLOAD", "UPLOAD", "POST"]
```

- [x] **Step 2: Run test to verify it fails**

Run: `.venv\Scripts\python.exe -m pytest tests/test_seedance_product_workflow.py::test_submit_only_returns_after_task_id_without_get -q`

Expected: FAIL，因为 `generate` 尚不接受 `submit_only`。

- [x] **Step 3: Implement minimal submit-only branch**

任务 ID 写入任务记录且 `workflow.json.stage=video_processing` 后，`submit_only=True` 立即返回；该分支之前的上传、审核、素材指纹、创建未知和禁止重提逻辑保持不变。

- [x] **Step 4: Write failing CLI stop test**

```python
def test_batch_stops_after_unknown_and_reports_prior_ids(...):
    # 第1组返回 task_1，第2组抛出 creation_unknown，第3组不得调用。
    # 断言退出码为2、stdout保留第1组回执、stopped_at为第2组。
```

- [x] **Step 5: Implement structured stopped batch result**

`batch-generate` 为每组传 `submit_only=True`，成功回执包含版本、状态和 `task_id`；当前组失败时输出已提交回执和停止位置，退出码为 2，不进入下一组。

- [x] **Step 6: Run focused tests**

Run: `.venv\Scripts\python.exe -m pytest tests/test_seedance_product_workflow.py tests/test_cli.py -q`

Expected: PASS。

### Task 3: 按款号续查全部已知 Seedance 任务

**Files:**
- Modify: `src/kling_workflow/seedance_workflow.py`
- Modify: `src/kling_workflow/cli.py`
- Test: `tests/test_seedance_workflow.py`
- Test: `tests/test_provider_routing.py`

**Interfaces:**
- Produces: `SeedanceWorkflow.resume_batch(sku: str) -> dict[str, object]`。
- Consumes: 每个任务持久化的 `generation_provider`、`generation_model`、`video_task_id` 和状态。

- [x] **Step 1: Write failing multi-run resume test**

```python
def test_resume_batch_queries_every_known_id_without_post(tmp_path):
    # 建立两个 VIDEO_PROCESSING 版本，分别绑定 task_1/task_2。
    # 模拟 GET failed，断言两个任务均被查询且请求方法全部为 GET。
```

- [x] **Step 2: Run test to verify it fails**

Run: `.venv\Scripts\python.exe -m pytest tests/test_seedance_workflow.py::test_resume_batch_queries_every_known_id_without_post -q`

Expected: FAIL，因为 `resume_batch` 尚不存在。

- [x] **Step 3: Implement deterministic resume enumeration**

按版本顺序枚举本款号的 Aimaxhug 任务；只处理安全 `task_id`，每个任务使用现有锁和只读 GET 恢复。缺 ID 的 `creation_unknown/upload_unknown` 只报告阻断，不触发 POST；单个任务完成响应缺少已验证交付字段时记录 `seedance_result_contract_pending` 并继续检查其他任务。

- [x] **Step 4: Route existing resume command**

当工作流提供 `resume_batch` 时，现有 `继续查询 -> resume --sku` 返回批量续查摘要；旧工作流仍使用原 `resume`。

- [x] **Step 5: Run focused tests**

Run: `.venv\Scripts\python.exe -m pytest tests/test_seedance_workflow.py tests/test_provider_routing.py tests/test_cli.py -q`

Expected: PASS。

### Task 4: 文档、回归和安全证据

**Files:**
- Modify: `docs/Seedance接口接入说明.md`
- Modify: `04系统配置/全局固定规则.md`

**Interfaces:**
- Produces: 明确的串行批量、停止条件、续查和未验证交付边界说明。

- [x] **Step 1: Update documentation**

写明批量不是供应商单次批量 API，而是本地逐组创建；保存 ID 后继续，未知结果立即停批；已知 ID 可批量续查；下载和无水印合同仍保持阻断。

- [x] **Step 2: Run focused regression**

Run: `.venv\Scripts\python.exe -m pytest tests/test_provider_routing.py tests/test_seedance_client.py tests/test_seedance_upload.py tests/test_seedance_workflow.py tests/test_seedance_product_workflow.py tests/test_cli.py -q`

Expected: PASS。

- [x] **Step 3: Run full regression**

Run: `.venv\Scripts\python.exe -m pytest -q --basetemp .review-seedance-20261102\pytest-final`

Expected: exit code 0；如原有环境权限导致失败，记录准确失败项，不把聚焦测试冒充全量通过。

- [x] **Step 4: Static verification**

Run: `.venv\Scripts\python.exe -m compileall -q src tests`

Expected: exit code 0。

### Task 5: 独立审查后的安全加固

**Files:**
- Modify: `src/kling_workflow/task_store.py`
- Modify: `src/kling_workflow/reference_groups.py`
- Modify: `src/kling_workflow/seedance_workflow.py`
- Modify: `src/kling_workflow/cli.py`
- Modify: `src/kling_workflow/provider_config.py`
- Test: `tests/test_task_store.py`
- Test: `tests/test_seedance_product_workflow.py`
- Test: `tests/test_cli.py`

- [x] **Step 1: Close all review findings**

补齐款号级跨进程锁、编号目录派生顺序、完整前序上下文验证、同款任意无安全任务编号未知状态全局冻结、原生 Seedance 模型/来源校验、旧外部任务登记阻断、保存模型续查和写穿透后读回校验。

- [x] **Step 2: Verify the hardened implementation**

定向用例、关联模块回归、静态编译和最终全量回归全部通过；不重复调用真实接口。

## Verification Evidence

- 聚焦四模块：`163 passed, 2 skipped`。
- Seedance 六模块回归：`405 passed, 2 skipped`，退出码 0。
- 审查前全量基线：`946 passed, 6 skipped, 1 warning`，退出码 0。
- 审查加固定向回归：`211 passed, 2 skipped`；后续关联回归：`215 passed, 2 skipped`；缺失供应商元数据冻结用例：`2 passed`。
- 最终全量回归：`959 passed, 6 skipped, 1 warning in 162.28s`，退出码 0；warning 为 Windows GBK 解码测试子进程输出，不是测试失败。
- 静态编译：项目内既有 `__pycache__` 无写权限，改用项目外 `pycache_prefix` 后 `compileall` 退出码 0。
- 全程仅使用模拟传输和合成测试数据；未调用真实上传或生成接口，未产生付费任务。

