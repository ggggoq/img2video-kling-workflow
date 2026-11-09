# Task 1 实施报告：成本优化工作流、全文件参考分析和视频缓存

## 结果摘要

已实现按视频 SHA-256、分析版本及解码配置隔离的结构化分析缓存；当前款号目录预检；可灵整数秒时长约束；角色/步骤日志；以及无水印下载 fail-closed。没有创建“一个参考视频建立一个动作模板”的文件、字段或跨款号模板。全程未使用网络、MCP、凭证或真实付费接口。

## 修改文件

- `src/kling_workflow/video_cache.py`（新增）：缓存读取、写入、来源/配置/版本核对及完整记录校验。
- `src/kling_workflow/video_analysis.py`：分析命中时复用缓存，未命中才解码，并缓存必要的结构化结果及联系表。
- `src/kling_workflow/assets.py`、`src/kling_workflow/importer.py`：只枚举当前款号直接子文件；分类正/背面、动作视频、场景图片/视频、面料和无关文件；不确定文件进入 `needs_review`。
- `src/kling_workflow/workflow.py`：跨款号复用同一视频的分析缓存，同时保留逐款服装一致性检查；记录本地查询/下载步骤；未得到明确无水印标记或发现水印验证失败时不登记成功。
- `src/kling_workflow/prompting.py`、`src/kling_workflow/models.py`、`src/kling_workflow/validation.py`：允许浮点证据，但只允许精确整数秒生成请求；删除固定 10 秒上限；不取整、不压缩、不改变速度。
- `src/kling_workflow/client.py`：保留服务端明确的无水印状态，只有明确标记无水印时才暴露可用下载 URL。
- `src/kling_workflow/processing_log.py`、`src/kling_workflow/cli.py`：增加受限 `model`、`role`、`reason` 结果日志，约束 Sol 审核单次，并把日志注入本地命令工作流。
- `04系统配置/全局固定规则.md`、`04系统配置/图生视频规则.md`、`04系统配置/当前款号任务信息模板.md`：新增三层规则与当前款号模板。
- `.agents/skills/kling-image-to-video/SKILL.md`、`项目运行说明.md`：更新时长、速度、职责与审核门禁说明。
- 测试：`tests/test_video_cache.py`、`tests/test_video_analysis.py`、`tests/test_assets.py`、`tests/test_importer.py`、`tests/test_prompting.py`、`tests/test_workflow.py`、`tests/test_skill_contract.py`、`tests/test_cli.py`、`tests/test_client.py`、`tests/test_validation.py`、`tests/test_gemini_parity.py`。

## TDD 红 / 绿证据

- 先加入缓存命中/失效、当前目录分类、时长精确表达、角色日志、水印门禁及取消 10 秒上限测试。生产实现前，聚焦测试出现 5 个与缺失行为直接相关的失败（退出码 1）；水印门禁单独出现 2 个预期失败（退出码 1）；处理日志单测在缺少 `record_step` 时以 `AttributeError` 失败（退出码 1）；12 秒验证用例因旧 10.25 秒上限失败（退出码 1）。
- 实现后聚焦套件通过：缓存测试注入解码器验证命中时调用数为 0，并覆盖 SHA/版本/配置变化、记录不全及相同内容跨款号复用；款号一致性仍分别检查。
- 新增缓存/分类/时长行为小组 6 项通过（退出码 0）；`tests/test_prompting.py` 46 项通过（退出码 0）；视频分析/素材/导入小组 85 项通过、1 项因 Windows junction 权限跳过（退出码 0）；新日志与实际本地 query/download 行为 2 项通过（退出码 0）。
- 初次完整聚焦绿测发现一个操作指南文本契约遗漏，补齐“不得删减”说明并单测确认通过（退出码 0）。

## 最终验证

- 聚焦命令：`$env:PYTEST_ADDOPTS='--basetemp=.pytest-tmp'; .\.venv\Scripts\python.exe -m pytest -q tests/test_video_cache.py tests/test_video_analysis.py tests/test_assets.py tests/test_importer.py tests/test_prompting.py tests/test_workflow.py tests/test_skill_contract.py` — **退出码 0；241 passed, 1 skipped**（191.99 秒）。跳过项是 Windows 创建目录 junction 所需权限，不是功能失败。
- 真实目录结构批次：`$env:PYTEST_ADDOPTS='--basetemp=.pytest-tmp-real-batch'; .\.venv\Scripts\python.exe -m pytest -q tests/test_gemini_parity.py tests/test_importer.py tests/test_workflow.py` — **退出码 0；138 passed**（176.98 秒）。该批次覆盖仓库款号素材结构、导入及完整工作流；未提交外部任务。
- `git diff --check` — **退出码 0**；无空白错误。工作区仍存在实施前脏改动及测试生成的临时/素材目录；仅将本报告列出的任务相关文件加入提交，其他路径保留未暂存。

## IMPLEMENTER 自审

- **需求符合：**缓存键由源内容哈希、分析版本和解码配置组成；缺失/无效记录按 miss 处理；当前款号扫描不递归、不跨目录推断；时长请求在客户端请求构造前拒绝不可精确表达的非整数秒；默认不使用 fast/ultrafast；水印未知、URL 缺失或本地验证发现水印时均拒绝登记完成。
- **范围控制：**不加入动作模板；缓存仅复用视频分析证据，不复用服装语义检查；保留显式付费生成门禁、原始速度、原图比例和款号隔离。
- **隐私与失败策略：**日志只允许有限长度的结果、证据、异常、时间及职责元信息，检测拒绝秘密/URL；缓存异常不覆盖原始素材；日志错误按安全失败处理。
- **提交范围：**只暂存本任务代码、规则、相关测试和本报告；不包含其他未相关工作区改动。

## 未解决风险

- 当前实现能依据服务端无水印元数据 fail-closed，并拒绝本地验证器显式报告的 `watermark_detected=true`；但现有本地视频验证器没有独立、经过验证的右下角可灵 AI 水印视觉检测器，因此不能声称自动识别了所有实际水印。元数据缺失仍会拒绝下载，残余风险是服务端错误地标记无水印且本地检查未检测到。
- Sol 单次审核限制是 `ProcessingLog` 实例生命周期内的限制；跨多个重新创建的日志实例不做全局持久化计数。规则文件声明每个款号任务只进行一次审核，但更强的持久化审计计数仍需后续设计。
- 测试中的 1 个 junction 用例受当前 Windows 权限限制而跳过；其余聚焦与目录结构批次均通过。

## Sol 复审 Fix round 1（2026-10-27）

### 修复内容

- `src/kling_workflow/prompting.py`、`src/kling_workflow/workflow.py`：动作参考视频时长成为分镜总时长唯一来源，二者必须完全一致；4.5 秒参考 + 5 秒分镜在 payload 构造/付费请求前失败；多个动作视频时长冲突进入待处理；场景视频只用于分析，不参与动作参考时长选择。不取整、截断、补末帧或改变速度。
- `src/kling_workflow/assets.py`、`src/kling_workflow/importer.py`、`src/kling_workflow/workflow.py`：场景视频从正式角色导入到资产准备、分析和绑定流程；旧格式款号目录将已绑定 MP4/MOV 排除在图片扫描之外；正/背面只由图片媒体类型命中，视频/文本不会误分类成服装图。旧格式 `prepare()` 只接受当前款号目录中的参考视频，不枚举共享 `01效果参考视频`。
- `src/kling_workflow/workflow.py`、`src/kling_workflow/cli.py`：Sol 最终审核结果绑定款号、版本与提示词 SHA 并持久化；重建工作流后仍保持审核状态，生成/外部任务注册前必须存在 approved 记录；增加明确的人工无水印复核记录入口。下载成功门禁要求服务端 `watermark_enabled=False` 和本地/人工 `verified_no_watermark`；未检测、unknown、带水印、无服务端证明都 fail-closed，不登记成功。
- `src/kling_workflow/processing_log.py`、`src/kling_workflow/cli.py`：Luna 初稿、Sol 审核、Web/source 查询与本地 query/download 都记录职责、原因和结果，并在适用时绑定 SKU、版本、提示词 SHA。兼容旧布局的时间戳版本名，避免审核状态和处理日志版本不一致。
- `src/kling_workflow/video_analysis.py`、`src/kling_workflow/video_cache.py`、`src/kling_workflow/prompting.py`：缓存命中要求绝对路径、大小、mtime、duration/FPS/分辨率/比例、完整解码状态、关键帧、动作时间轴、分镜表、镜头角度、人物朝向、衔接和最终结论等完整字段；缺项按 miss。缓存复用只复用视频证据，服装语义仍按 SKU 单独检查。
- `src/kling_workflow/prompting.py`、`src/kling_workflow/client.py`：工作流本地策略明确写入 `standard`；因 API payload 合同没有速度字段，客户端不会伪造/发送未支持字段，也不会使用 fast/ultrafast。
- 测试更新/新增：`tests/test_assets.py`、`tests/test_cli.py`、`tests/test_client.py`、`tests/test_gemini_parity.py`、`tests/test_importer.py`、`tests/test_prompting.py`、`tests/test_skill_contract.py`、`tests/test_workflow.py`。没有新增或复用“一个参考视频建立一个动作模板”。

### TDD 红 / 绿证据

- 新增/收紧复审回归覆盖后、修复前的红灯：定向运行 10 个复审用例时 **10 failed，退出码 1**。包括参考 4.5/分镜 5 秒未拒绝、缓存缺字段仍命中、场景视频未能正式导入、重建工作流后没有持久 Sol 门禁、共享目录回退、动作参考时长冲突和未知水印验证状态通过等。
- 时间戳目录职责日志边界先加测试后运行：`tests/test_skill_contract.py::test_processing_log_preserves_legacy_timestamp_task_context` 因时间戳版本不在安全版本格式内失败（退出码 1）；新增旧格式扫描测试 `tests/test_assets.py::test_legacy_image_scan_ignores_bound_video_media` 因 MP4 被当作不支持图片失败（退出码 1）。随后仅扩展时间戳安全格式，并让图片扫描识别视频媒体但不把它们计入图片数。
- 聚焦复审命令（包括 4.5 秒时长、标准速度、媒体优先分类、当前款号正式目录只读集成、完整缓存合同、场景视频导入/准备/分析、持久 Sol 审核、旧共享目录拒绝、水印未知 fail-closed、时间戳职责日志）：**14 passed，退出码 0**。
- 随后因新门禁暴露旧合成夹具不一致，更新夹具与断言（让测试视频时长和分镜相符、为有意成功的付费测试写入 Sol 审核/无水印证明、允许场景图片角色正式准备）；对应失败回归批次修复后 **25 passed，退出码 0**。

### 最终验证

- 完整本地批次：`$env:PYTEST_ADDOPTS='--basetemp=.pytest-tmp-fix-batch-final'; .\.venv\Scripts\python.exe -m pytest -q` — **退出码 0；534 passed, 6 skipped，272.78 秒**。6 项跳过均为当前 Windows junction/symlink/reparse-point 创建权限不具备。
- 真实目录只读集成测试：`tests/test_assets.py::test_readonly_integration_on_formal_materials_directory` 直接使用正式项目 `01_素材库/JF95496780`，验证实际素材角色解析并对比读取前后的文件名、大小和 mtime；**测试通过，目录内容未改动**。它是本次唯一真实素材样本；其他 pytest `tmp_path` 工作流/导入夹具是合成布局，不将合成夹具称为真实目录验收。
- `git diff --check` — **退出码 0**；无空白错误（Git 仅提示现有工作树文件使用 CRLF 的 line-ending warning）。

### IMPLEMENTER 自审与未解决风险

- **唯一时长源：**实际选中的 action-reference 行绑定其时长；多条 action 行必须同长，否则清晰报待处理；scene-reference 行不会覆盖动作时长；分镜总长不匹配在请求构造前被拒绝。
- **范围与资产：**只读取显式当前 SKU 路径/清单；没有共享效果目录回退。真实只读样本验证正式 `01_素材库/JF95496780` 中主图、正反服装细节、面料图与动作视频映射，合成导入测试覆盖 scene video 到正式分析路径。
- **审核/交付：**Sol approved 记录与 SKU/版本/提示词 SHA 一致才可付费；审核不随 Workflow 重建消失。服务端无水印声明必须是 false 且待审核文件需要明确 `verified_no_watermark`；本地 validator 尚不做可靠像素级水印检测，因此实际需通过人工复核命令记录待审核文件证据。unknown 不会自动完成或归档。
- **速度与缓存：**标准速度作为工作流本地规则显式保存；远端 API 未提供可验证速度字段，故不发送未支持 payload 字段。缓存必需字段齐全才命中，不缓存/复用服装一致性结论。没有创建动作模板。
- **剩余风险：**人工水印复核的可靠性依赖操作者真实检查最终候选视频；系统可校验复核状态、候选哈希及服务端声明，但不能替代人眼。没有真实可灵服务端/付费调用，也没有真实视频自动水印视觉检测器的验收；按用户要求未联网、未调用 MCP/凭证/付费接口。Windows 链接权限造成 6 个测试跳过。

## Fix round 2：Sol scoped re-review

### 修复文件

- `src/kling_workflow/workflow.py`：外部任务登记不再储存或信任 CLI/调用方布尔值；只从已认证客户端查询返回的结构化 `RemoteVideo.watermark_enabled` 生成任务编号绑定证明。导入结果 unknown 时保留候选、进入 `validation_pending`；人工复核绑定候选 SHA 后，`resume_local_validation()` 仅本地重新执行真实视频校验、写 `视频校验.json`、发布正式结果和写审计记录。证明缺失、未知、候选身份改变或人工复核缺失时都 fail-closed。`resume()` 对 `validation_pending` 明确拒绝远程查询。
- `src/kling_workflow/cli.py`、`04系统配置/运行可灵工作流.ps1`：移除可由操作者自报的 `--watermark-enabled false`；增加 `resume-local-validation`、`本地恢复水印复核` 和 `人工水印复核` 操作入口。
- `src/kling_workflow/processing_log.py`、`src/kling_workflow/workflow.py`：处理日志 API 不再接受或序列化 `prompt_sha256`；处理日志只写“SHA 已核对”等非敏感证明，任务 metadata 中的 SHA 绑定保留。
- `src/kling_workflow/video_analysis.py`、`src/kling_workflow/video_cache.py`：缓存区分 `semantic_pending` 与 `semantic_complete`。基础解码缓存可命中但 `semantic_hit=False`；语义命中要求结构化 review 六字段完整且动作时间轴、分镜、角度、朝向、衔接、结论均非占位。服装一致性检查仍独立按 SKU 执行。
- `.agents/skills/kling-image-to-video/SKILL.md`、`项目运行说明.md`：补齐服务端证明前置条件、unknown 候选保留、逐帧人工复核、纯本地恢复步骤、无证明不可发布、standard 本地策略及语义缓存边界。
- 测试：更新 `tests/test_cli.py`、`tests/test_skill_contract.py`、`tests/test_workflow.py`、`tests/test_video_cache.py`；新增 `tests/test_processing_log_round2.py`。未创建“一个参考视频建立一个动作模板”。

### TDD 红 / 绿证据

- 先新增语义状态/占位内容缓存测试、处理日志不接受 SHA 测试和 CLI 不能自报水印测试。首次有效红灯命令 `.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round2 tests/test_video_cache.py tests/test_processing_log_round2.py tests/test_cli.py::test_external_registration_cli_has_no_self_asserted_watermark_flag` 中，缓存 manifest 缺少 `semantic_analysis_status`、语义占位仍可存作完整、CLI 接受 `--watermark-enabled false` 等失败，退出码 1。处理日志用例初次运行暴露了测试初始化方式错误（非生产行为失败）；修正用例后，最终正向/负向日志断言均通过。
- 外部结果端到端用例覆盖 authenticated query proof → 导入 unknown → 保留 pending → 人工复核绑定候选 → 纯本地视频校验、发布和报告。语义与日志/CLI红灯覆盖旧代码直接缺失行为；该端到端用例是在实现期间加入，未将其单独宣称为实现前红灯。
- 聚焦绿灯：`.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round2-verify tests/test_video_cache.py tests/test_processing_log_round2.py tests/test_cli.py::test_external_task_cli_requires_current_confirmation_and_uses_offline_workflow tests/test_cli.py::test_external_registration_cli_has_no_self_asserted_watermark_flag tests/test_skill_contract.py::test_processing_log_preserves_legacy_timestamp_task_context tests/test_workflow.py::test_external_api_task_uses_local_version_prompt_hash_and_pending_gate` — **退出码 0；10 passed**。最终 API query 任务名/自声明 proof 负断言/请求速度字段断言更新后再次聚焦运行，**退出码 0；11 passed**。
- 全量批次：`.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round2-final` — **退出码 0；538 passed, 6 skipped，311.38 秒**。6 个跳过均是 Windows 环境无法创建 symlink/junction/reparse point；没有真实 API/MCP/付费调用。
- `git diff --check` — **退出码 0**。全量套件中的正式目录样本 `test_readonly_integration_on_formal_materials_directory` 使用 `01_素材库/JF95496780` 真实只读目录；外部恢复、语义占位和缓存完整完成用例为本地合成夹具，不将它们称为真实目录验证。

### IMPLEMENTER 自审与未解决风险

- `ProcessingLog.record_step()` 不再接受 SHA 参数；现有用户提供的任务 metadata SHA 保持不变。测试对记录 JSONL 检查 `prompt_sha256` 不存在。
- API `RemoteVideo` 查询若没有服务端明确 `watermark_info.enabled=false`，证明不会成立；API 实际合同/服务端真实性未在线验证。MCP 外部任务在没有可核验查询返回时会保持 pending，人工复核不覆盖服务端证明要求。
- 本地 `standard` 是防止本地规则选择 fast/ultrafast 的策略，不是远端实际速度的证明；可灵合同没有本次可验证的 speed 字段，远端速度映射仍待权威接口确认，程序不向 API 伪造该字段。
- 人工逐帧检查依赖操作者诚实执行；没有可靠像素级水印检测器。真实视频技术校验仍必须成功，不会因人工复核而跳过。
- `semantic_complete` 验证的是结构化语义记录合同；目前自动解码只写 `semantic_pending`，不会伪造完整语义。服装/人物一致性仍按 SKU 单独复核。
- 技能压力场景的完整“无技能/有技能”代理评估未运行：该轮明确禁止创建子代理；新增的可执行操作契约和测试用例已本地检查。未实现动作模板。
- `04系统配置/运行可灵工作流.ps1` 在轮次开始前已经有与本任务无关的未提交导入命令扩展；保留了工作区原改动并在该文件中添加本轮人工复核/本地恢复命令，但为避免把先前用户改动混入 fix commit，本轮未暂存该脚本。此两条包装命令需在后续明确整合时提交；CLI 与技能/运行说明已在本提交内。

## Fix round 3：Sol scoped re-review 2

### 修复文件

- `src/kling_workflow/video_cache.py`：新增受控 `promote_semantic_review()`。只接受同一内容 SHA、分析版本、解码配置下已有的 `semantic_pending` 记录；必须提供当前 16 个 `SEMANTIC_FIELDS` 且不含待复核/待填写等占位的语义审核。动作时间轴需可解析为带秒数和动作描述的结构化条目，按相邻时间点与视频时长构造结构化分段 shot table；机位、朝向、镜头连续性及结论需要有真实内容。晋升原子替换缓存记录；不完整、占位、身份不符仍为非语义命中。跨款号相同 SHA 可完成晋升与命中，但服装/人物一致性并不写入共享缓存。
- `src/kling_workflow/workflow.py`：`save_prompt()` 在 16 项语义审查通过并持久保存任务分析之后，实际调用缓存晋升 API。纯本地恢复改为必填 SKU + 版本，使用该版本侧车并核对记录归属；可选 `task_id` 若提供必须完全匹配，不读取最新版本、不查询远端、不重新提交。
- `src/kling_workflow/cli.py`：`resume-local-validation` 现在必需 `--sku --version`，允许可选 `--task-id` 并传递到工作流校验。
- `04系统配置/运行可灵工作流.ps1`：只把本轮必要最小增量纳入暂存版本：人工水印复核/本地恢复命令入口及 ValidateSet、所需参数；本地恢复要求 `-Version` 并可附 `-TaskId`。工作区原有的其他包装器改动保留在未暂存区域，没有带入本轮 commit。
- `.agents/skills/kling-image-to-video/SKILL.md`、`项目运行说明.md`：恢复命令示例要求明确版本，可选 task ID 与指定版本绑定；明确禁止按最新版本替代待处理旧版本。
- 测试：`tests/test_video_cache.py`、`tests/test_workflow.py`、`tests/test_cli.py`。没有新增或实现“一个参考视频建立一个动作模板”。

### TDD 红 / 绿证据

- 缺缓存晋升 API、CLI 版本参数与旧版恢复签名时，命令 `.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round3-red tests/test_video_cache.py::test_pending_semantic_cache_can_be_promoted_for_same_analysis_across_skus tests/test_video_cache.py::test_semantic_cache_promotion_rejects_incomplete_review_or_identity tests/test_workflow.py::test_saving_real_structured_semantic_review_promotes_existing_decode_cache tests/test_workflow.py::test_external_api_task_uses_local_version_prompt_hash_and_pending_gate tests/test_cli.py::test_resume_local_validation_cli_targets_explicit_version_and_optional_task_id` 得到 **7 failed，退出码 1**；失败中明确包含晋升 API 不存在、`resume_local_validation` 不接受 `task_id`、CLI 不接受版本/task-id。此初始 workflow 夹具还多带一个非规范字段，随后按实际 16 字段合同修正，再验证生产晋升路径。
- 修正语义字段夹具后，移除 workflow 晋升调用的端到端红灯命令 `.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round3-workflow-red tests/test_workflow.py::test_saving_real_structured_semantic_review_promotes_existing_decode_cache` 因缓存仍为 `semantic_pending` 而失败（退出码 1）；恢复调用后通过。
- 跨 SKU 晋升命令 `.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round3-cross-red tests/test_video_cache.py::test_pending_semantic_cache_can_be_promoted_for_same_analysis_across_skus` 在仅同款路径允许晋升时失败（退出码 1）；按 SHA/分析版本/解码配置绑定并更新当前路径元数据后通过。
- shot table 红灯命令 `.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round3-shot-red tests/test_video_cache.py::test_pending_semantic_cache_can_be_promoted_for_same_analysis_across_skus` 证明此前晋升仍只生成无动作说明的默认单行 shot table（退出码 1）；从审核时间轴构造带边界和描述的分段后，定向三用例 **3 passed，退出码 0**。
- 泛化语义负例命令 `.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round3-generic-red "tests/test_video_cache.py::test_semantic_cache_promotion_rejects_incomplete_review_or_identity[generic]"` 证明“根据证据填写第八项观察结果”曾返回晋升成功（退出码 1）；拒绝泛化占位并改为具体 16 项观察后缓存聚焦批次 **11 passed，退出码 0**。
- 聚焦用例：`.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round3-green4 tests/test_video_cache.py tests/test_workflow.py::test_saving_real_structured_semantic_review_promotes_existing_decode_cache tests/test_workflow.py::test_external_api_task_uses_local_version_prompt_hash_and_pending_gate tests/test_cli.py::test_resume_local_validation_cli_targets_explicit_version_and_optional_task_id` — **12 passed，退出码 0**。
- 最终受影响批次：`$env:PYTHONIOENCODING='utf-8'; .\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round3-final-focus tests/test_video_cache.py tests/test_video_analysis.py tests/test_workflow.py tests/test_cli.py tests/test_skill_contract.py tests/test_prompting.py tests/test_gemini_parity.py` — **318 passed, 2 skipped，退出码 0（294.23 秒）**。2 项跳过是当前 Windows 环境不能创建目录符号链接。
- 正式目录只读集成：`.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round3-formal tests/test_assets.py::test_readonly_integration_on_formal_materials_directory` — **1 passed，退出码 0**；正式素材目录样本无写入。
- 包装脚本 PowerShell 7 门禁烟测：选择 `本地恢复水印复核`、提供 SKU 但不提供版本时命中“必须提供 v001 格式版本号”安全拒绝，退出码 1（预期拒绝，不触发 Python/CLI）。Windows PowerShell 5.1 对仓库原有无 BOM UTF-8 中文脚本显示解析错误；本轮未修改整个用户脚本编码，需在 PowerShell 7 中执行，或另行授权做编码兼容整理。
- 最终 `git diff --check` 与 `git diff --cached --check` 均为**退出码 0**。本轮创建的 pytest 临时目录已清理。

### IMPLEMENTER 自审与未解决风险

- 语义缓存 pending 不会被当作 semantic hit。结构化审核保存成功后才尝试晋升；不满足 16 字段、时间轴结构、关键语义锚点、内容 SHA / 分析版本 / 解码配置或仍是 pending 占位时拒绝。测试验证了完整晋升、跨 SKU 内容复用、缺字段、占位内容、版本配置不符以及完整保存工作流。
- 动作时间轴晋升解析当前要求时间项使用“秒”单位且带可见动作描述、时间递增且不超视频时长；不符合该本地结构时缓存仍保持 `semantic_pending`，任务审核/保存本身不会被缓存命中强行替代。分镜/镜头表由审核时间轴相邻时间段构造，并保留动作描述；“镜头连续性与真实切镜”字段单独作为衔接判断。
- 本地恢复现在只定位指定版本；可选 task ID 不一致时在任何校验、发布或状态变更之前失败。v001 待处理、v002 已存在的合成端到端测试证明只完成 v001，且不增加 API 查询、下载或生成调用。
- 日常包装脚本原有其他未提交更改均保留未暂存；暂存快照只包括新增人工复核/本地恢复入口、其 ValidateSet/参数以及指定版本/task-id 传递。报告、技能说明、运行说明和 Python 实现一并属于本轮任务改动。
- 剩余风险：语义审核内容仍由操作者/上游分析者填写，本地解析仅验证结构与非占位锚点，不是独立视觉事实证明；未联网、未调用 MCP/凭证/真实付费接口。动作时间轴的自然语言时间样式若不符合当前解析规则会让缓存继续 pending，而不是错误晋升。Windows PowerShell 5.1 的无 BOM UTF-8 解析兼容性仍待独立处理。未创建动作模板。

## Fix round 4：Sol scoped re-review 3

### 修复内容

- `src/kling_workflow/workflow.py`：`save_prompt()` 现在把待晋升分析与任务保存的原始 `metadata.video_manifest` 逐行比对；仅当状态、精确路径、SHA-256、文件名和绝对路径都与任务清单一致，且可信来源文件解析后仍处于当前 SKU 的 `01_素材库/<SKU>` 或 `02款号参考图/<SKU>` 根目录内，才将该可信解析路径交给语义缓存晋升 API。没有任务清单、行数不一致、字段篡改、跨 SKU 路径、越界/重解析路径时只跳过晋升，不对候选路径计算 SHA 或读缓存源文件。
- `tests/test_workflow.py`：新增 legacy 恶意跨 SKU 路径负例，监视真实缓存哈希入口并断言外款路径未被读取、共享条目仍为 `semantic_pending`、`save_prompt` 未提交视频生成；新增 legacy 当前 SKU 正例，证明经任务 manifest 绑定的正常源仍能晋升。原 Gemini 工作流晋升端到端测试保留。
- 没有更改或实现“一个参考视频建立一个动作模板”。

### TDD 红 / 绿与验证

- 先增加两项 legacy 回归，再执行：`..\ .venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round4-red tests/test_workflow.py::test_legacy_semantic_review_cannot_read_or_promote_another_sku_video tests/test_workflow.py::test_legacy_semantic_review_promotes_video_bound_to_current_sku` — **退出码 1；1 failed、1 passed**。红灯是目标缺陷：恶意 `KF2` 源文件确实进入缓存层 SHA 读取；合法本款晋升正例通过。
- 最小绑定修复后聚焦：`\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round4-green tests/test_workflow.py::test_legacy_semantic_review_cannot_read_or_promote_another_sku_video tests/test_workflow.py::test_legacy_semantic_review_promotes_video_bound_to_current_sku tests/test_workflow.py::test_saving_real_structured_semantic_review_promotes_existing_decode_cache` — **退出码 0；3 passed**。
- 受影响批次：`\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest-tmp-round4-focused tests/test_workflow.py tests/test_video_cache.py tests/test_video_analysis.py tests/test_prompting.py` — **退出码 0；200 passed（167.16 秒）**。ffmpeg 对合成无效 MP4 夹具输出 `moov atom not found` 诊断文本；pytest 全部通过。
- `git diff --check` — **退出码 0**。

### IMPLEMENTER 自审与风险

- 候选行在任何缓存哈希/源读取前必须与准备阶段保存的任务清单匹配。旧布局不再因为缺少 Gemini 语义合同校验而允许任意 `video_manifest` 路径触发晋升。缓存仍按内容 SHA 跨 SKU 复用，但晋升的源路径必须属于当前 SKU 和当前任务清单。
- 回归断言覆盖外款文件未进入缓存 SHA 读取入口，外款已存在的 pending 项未被晋升，并证明同款真实路径仍能正常晋升。负例停留在提示词保存阶段；视频生成调用列表为空。没有调用真实客户端或付费 API。
- 仍保留前轮风险：语义内容真实性依赖人工/上游审阅；无水印需人工复核，未实现像素级自动证明；可灵远端速度字段合同待确认；Windows PowerShell 5.1 无 BOM UTF-8 解析兼容性未处理。未联网、未调用 MCP、凭证或付费服务。
- 本轮没有运行完整 pytest 套件；批次限于 workflow、video cache、video analysis 与 prompting 受影响测试。此前被保留的工作区无关修改未纳入本轮改动。
- PowerShell 下实际使用的解释器前缀为 `\.\.venv\Scripts\python.exe`；上面各条命令中的前缀排版有误，测试退出码和结果来自该解释器的实际运行输出。
