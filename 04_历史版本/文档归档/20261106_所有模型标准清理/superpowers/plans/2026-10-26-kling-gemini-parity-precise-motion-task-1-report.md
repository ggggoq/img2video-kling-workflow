# 可灵与 Gemini 流程对齐实施报告

> 历史实施报告（2026-10-26）。本文保留当时的实现证据；当前需求以 [`docs/当前需求与审查口径.md`](../../当前需求与审查口径.md) 为准。

日期：2026-10-26  
项目：`F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵`  
对照项目：`F:\桌面 历史资料\个人资料总\gggpt\项目\01图生视频`

## 对照行为清单

- 输入根目录固定为 `01_素材库\款号\`。每款号只有一个素材文件夹，使用 `需求.txt` 显式映射主参考图、服装细节参考、场景参考和可选动作参考视频，另需 `审核标准.txt`；不按文件名、排序或子目录猜角色。素材文件夹只含映射到的原始媒体。
- 版本从 `02_待审核`、`03_审核通过`、`04_历史版本` 三处已使用编号中分配 `vNNN`，状态/失败也保留版本记录，不复用旧编号。历史记录在 `04_历史版本\款号\vNNN`，视频待审核成片在 `02_待审核\款号\vNNN\款号_vNNN.mp4`。
- 生成结果不能自动进入审核通过目录。明确的审核通过动作才可非覆盖复制待审核视频，并记录时间、路径、决策及源/目标 SHA-256；已有文件、状态不符或哈希不一致时停止。
- 修改旧版本必须显式指定 `--from vNNN`，旧版本仍须有历史记录和待审核视频、处于未批准状态，并有非空 `修改反馈.txt`；修改只能分配新版本，不覆盖历史或原视频。Gemini 参考实现另传 `previous_interaction_id`。
- `成片` 是既有目录，自动流程保持不动。
- 参考项目的 `audit_video.py` 在视频排他落盘后默认离线生成审核 HTML、JSON、问题截图和修改建议，并写入 `audit_status`；可选远程 Gemini 视觉审核须另行获准，AI 审核不会自动等同人工终审，也不会自动写入审核通过目录。
- 本任务前可灵工作树已存在大量未提交修改、删除及未跟踪内容。实施保留这些状态，没有 reset、checkout、clean、提交、推送或合并；测试只使用 pytest 临时夹具。

## 实施内容

- 对齐 Gemini 式素材角色映射和业务路径：`01_素材库`、`02_待审核`、`03_审核通过`、`04_历史版本`、`05_系统配置`、`成片`。保留可灵既有 `04系统配置` 作为运行脚本目录，未把它冒充业务配置目录，也未移动现存目录。
- 每次分析使用历史版本 `vNNN`；生成下载通过本地技术视频校验后发布到该版本的待审核目录。仅调用明确的 `审核通过` 命令才会 SHA 校验并排他复制到审核通过目录。
- 增加 `分析款号 ... -FromVersion vNNN` / CLI `prepare --from vNNN`。要求源历史记录完整、状态完成、未批准、待审核视频非空、修改反馈非空；新版本记录源版本、源视频 SHA-256、反馈及反馈 SHA-256。提示词和可灵 API 提示词均包含明确修改反馈；提交前重核源视频和反馈，变化则在读凭据及任何远端调用之前阻止。
- 视频证据采样默认间隔改为 `0.25s`，保留场景边界，并将时间轴、身体朝向/转身、左右手/持物换手、步伐、头视线、摆臂、整理衣服、插兜、机位、景别、构图、运镜、切镜与未知项设为必填语义复核槽位。连续单镜头不允许用多段分镜擅自造切镜；超长参考提示词写明映射和压缩比例，要求保留全部动作。
- 首帧保留主参考图的原始宽高比，不再补边到 9:16；需要缩小时只做等比缩放。提示词和视频结果技术校验使用主参考图比例；超出可灵图生视频支持范围的比例在付费提交前失败关闭。没有向请求中硬编码比例字段，依照首帧比例能力，并参考可灵官方公开接口说明：[Image-to-Video API](https://kling.ai/document-api/apiReference/model/imageToVideo)、[Kling 3.0 Omni Image-to-Video](https://kling.ai/document-api/api/video/3-0-omni/image-to-video/legacy)。
- 更新 PowerShell 包装脚本、技能说明、项目运行说明及测试夹具。离线测试使用合成图片/视频和假客户端，没有读取真实凭据、发起联网分析、上传本地素材或创建付费任务。

## 本轮覆盖文件

下列文件包含本任务实现/验收所涉及的改动；重要说明：这些路径在本任务开始前已处于混合未提交状态，报告不把其中所有现存 diff 归因于本任务。

- 源码：`src/kling_workflow/assets.py`、`src/kling_workflow/cli.py`、`src/kling_workflow/models.py`、`src/kling_workflow/prompting.py`、`src/kling_workflow/validation.py`、`src/kling_workflow/video_analysis.py`、`src/kling_workflow/workflow.py`、`04系统配置\运行可灵工作流.ps1`。
- 文档：`.agents/skills/kling-image-to-video/SKILL.md`、`项目运行说明.md`。
- 测试：`tests/test_gemini_parity.py`、`tests/test_assets.py`、`tests/test_cli.py`、`tests/test_prompting.py`、`tests/test_skill_contract.py`、`tests/test_video_analysis.py`、`tests/test_workflow.py`。
- 本报告：`docs/superpowers/plans/2026-10-26-kling-gemini-parity-precise-motion-task-1-report.md`。

## RED / GREEN 证据

所有测试命令均在项目根目录执行，使用项目虚拟环境，测试数据位于各自的 `.pytest_cache\kling-parity-*` 临时目录。

1. **版本修改和反馈进入请求**

   RED：

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_gemini_parity.py::test_from_version_requires_waiting_review_source_and_feedback_before_allocating tests/test_gemini_parity.py::test_modification_feedback_is_sent_in_video_api_prompt -q --tb=short --basetemp .pytest_cache\kling-parity-mod-api-red
   ```

   结果：版本测试因 `Workflow.prepare()` 尚无 `from_version` 参数失败；请求测试因 `build_video_payload()` 尚无修改反馈参数失败。

   GREEN：

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_cli.py::test_prepare_cli_accepts_explicit_modification_source_version tests/test_cli.py::test_powershell_entrypoints_keep_fixed_commands_and_offline_installer_contract tests/test_gemini_parity.py::test_from_version_allocates_new_history_version_and_binds_feedback_to_source tests/test_gemini_parity.py::test_from_version_requires_waiting_review_source_and_feedback_before_allocating tests/test_gemini_parity.py::test_prompt_includes_explicit_modification_feedback tests/test_gemini_parity.py::test_modification_feedback_is_sent_in_video_api_prompt -q --tb=short --basetemp .pytest_cache\kling-parity-mod-green
   ```

   结果：`6 passed`。随后补充“确认后源视频变化则零远端调用”的门禁测试；在源校验尚未接入时见到预期失败（继续提交路径到假客户端），接回校验后 GREEN：

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_gemini_parity.py::test_modified_source_change_blocks_submission_before_remote_calls -q --tb=short --basetemp .pytest_cache\kling-parity-mod-source-red-confirm
   ```

   RED 为未通过预期的“源视频或反馈变化”断言；接入 `generate()` 前置校验后的单测为 `1 passed`，最终相关聚焦组为 `18 passed`。

2. **CLI、包装脚本及文档操作**

   RED：

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_cli.py::test_prepare_cli_accepts_explicit_modification_source_version tests/test_cli.py::test_powershell_entrypoints_keep_fixed_commands_and_offline_installer_contract tests/test_gemini_parity.py::test_from_version_allocates_new_history_version_and_binds_feedback_to_source tests/test_gemini_parity.py::test_from_version_requires_waiting_review_source_and_feedback_before_allocating tests/test_gemini_parity.py::test_modification_feedback_is_sent_in_video_api_prompt -q --tb=short --basetemp .pytest_cache\kling-parity-mod-red2
   ```

   结果：`2 failed, 3 passed`；CLI 不接受 `--from`，PowerShell 包装器没有 `FromVersion`。

   GREEN：对应代码加入 `prepare --from`、`-FromVersion` 并保留普通分析的旧调用方式。文档测试先因两个说明文件都缺少 `-FromVersion v001` 失败（`2 failed`），补入修改流程及可灵接口限制后，文档聚焦测试通过；最终相关组计入完整测试。

3. **密集动作证据与画幅**

   RED：旧采样测试观察到约 1 秒间隔，未满足 `<=0.25s`；旧 1080×1920 补边行为、提示词/请求未携带主图维度、校验器无期望比例参数的原有行为分别使四项原始比例测试失败；连续镜头测试也未拒绝多段计划。

   GREEN：实现后聚焦组：

   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_video_analysis.py tests/test_prompting.py tests/test_assets.py tests/test_validation.py tests/test_gemini_parity.py -q --tb=short --basetemp .pytest_cache\kling-parity-motion-green
   ```

   结果：`132 passed, 3 skipped in 17.22s`。该组证据覆盖 0.25 秒采样、审核字段、连续镜头约束、原始比例首帧/提示词/请求及输出校验。

4. **兼容回归及全量验证**

   聚焦回归期间发现旧测试假设验证器不带比例参数、安装探针仍用旧时间戳目录；按新契约更新测试后两项通过（`2 passed`），恢复下载校验测试也通过（`1 passed`）。

   最终完整测试命令及原始摘要：

   ```powershell
   .\.venv\Scripts\python.exe -m pytest -q --tb=short --basetemp .pytest_cache\kling-parity-final-20261026
   ```

   ```text
   448 passed, 6 skipped in 226.95s
   ```

   6 项跳过均因当前 Windows 环境无法创建所需符号链接 / junction / 重解析目录权限，不是失败。`git diff --check` 无空白错误；仅报告现有文件 LF 将被转换为 CRLF 的环境提示。

## 未解决风险 / 需复核项

1. **旧视频续作的后端能力差异**：Gemini 参考实现传 `previous_interaction_id`。可灵当前调用是图生视频；实现把源视频 SHA、源版本和反馈绑定并在提交前复核，且将反馈加入提示词，但不上传源视频，也没有把源视频作为模型输入。因此它只能生成新的版本，不能保证真正基于旧视频连续编辑。这是明确且不可通过本地代码伪造消除的后端差异。
2. **自动审核产物未完全移植**：参考 `audit_video.py` 会产出 HTML/JSON、问题截图、修改建议并维护 `audit_status`；本任务保持可灵的本地技术校验与显式人工审核复制门禁，但没有新增该完整报告产物工作流，也没有移植可产生远端费用的 Gemini 视觉审核适配。这是“审核门禁/日常审核产物”尚未完全一致的项目差异。
3. **模型比例声明仍需运行时实证**：官方文档说明首帧图像受支持的输入比例范围；当前 request 不设固定 `aspect_ratio`，使用未经重采样的比例首帧，并在本地验证输出比例。本轮没有真实可灵调用，不能证明特定账户/模型配置一定按首帧返回该比例；比例不匹配会在本地审核时拒绝完成并保留候选视频。
4. **真实动作识别未做人工验收**：自动化验证使用合成视频/夹具。本轮没有把 YF96400660 等私密本地参考视频送交云端或生成实际动作分析结果；0.25 秒联系表仍需要操作人逐张检查并填写语义字段，不能把字段模板或测试通过视为已识别具体动作。

未进行提交、推送、合并、真实凭据读取、素材上传、可灵付费请求或用户素材/输出目录清理。
