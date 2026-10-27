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
