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
