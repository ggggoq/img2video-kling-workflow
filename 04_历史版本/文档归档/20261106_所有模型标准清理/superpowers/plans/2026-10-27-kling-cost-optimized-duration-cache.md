# 可灵图生视频成本优化与参考文件夹全分析 Implementation Plan

> 状态：实施与最终验收已完成。下方复选框已按最终验收报告同步；最终测试证据和剩余风险见 `2026-10-27-kling-cost-optimized-duration-cache-final-acceptance.md`。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让当前款号参考文件夹的所有相关素材被一次性、隔离地分析，并通过 SHA-256 缓存、Luna/Sol 分工和参考视频原始时长继承来减少额度消耗且保持生成可靠性。

**Architecture:** 新增独立的视频分析缓存层，缓存只保存视频证据和结构化动作结果，不保存服装语义或“动作模板”。素材预检按当前款号文件夹建立分类清单，提示词渲染使用动作参考视频的可精确表达时长；工作流在付费门禁前执行一次 Sol 审核，之后由本地程序轮询和下载。

**Tech Stack:** Python 3.11、现有 `kling_workflow` 模块、pytest、OpenCV/现有解码后端、JSON 日志；不新增联网依赖，不修改固定依赖版本。

**Spec:** `docs/superpowers/specs/2026-10-27-kling-cost-optimized-duration-cache.md`

## Global Constraints

- 只读取当前款号文件夹、对应参考文件、当前说明、对应缓存和当前规则文件；批量逐款隔离。
- 当前款号目录中的正面、背面、动作参考视频、场景参考图片或视频、面料参考图必须全部预检和分类；无关文件只记录，不送入分析。
- 动作参考视频时长和速度原样继承；不固定 10 秒；不可精确表达时长时在付费提交前失败，不取整、不压缩。
- 只有明确的生成命令才允许真实提交；测试不得调用真实接口。
- 不实施“一个参考视频建立一个动作模板”。
- 保留原图比例、物品连续性、款号隔离、结果目录和处理日志契约。
- 默认速度为标准，不使用 Fast 或 Ultrafast。
- 成片下载必须是可灵无水印结果；无水印地址缺失或校验失败时 fail-closed，不交付带水印视频。
- 处理日志不得保存提示词 SHA；SHA 只能保存在当前任务元数据中用于版本绑定。
- 不删除、覆盖现有素材、视频、缓存或日志。

## 文件地图

- Create: `src/kling_workflow/video_cache.py` — 缓存键、缓存读写、完整性校验和命中/失效结果。
- Modify: `src/kling_workflow/video_analysis.py` — 输出结构化基础信息、关键帧、动作时间轴、分镜与缓存所需证据。
- Modify: `src/kling_workflow/assets.py` / `src/kling_workflow/importer.py` — 当前款号文件夹内全部文件分类：正面、背面、动作参考视频、场景参考图片/视频、面料参考图、无关文件。
- Modify: `src/kling_workflow/workflow.py` — 当前款号范围、缓存复用、单次 Sol 审核门禁、参考时长传递和本地无水印轮询下载。
- Modify: `src/kling_workflow/prompting.py` / `src/kling_workflow/client.py` — 非固定 10 秒、速度不变、整数时长不可精确表达时 fail-closed、默认 standard。
- Modify: `src/kling_workflow/processing_log.py` / `src/kling_workflow/cli.py` — 紧凑日志和 Luna/Sol/Web 职责记录。
- Create/Modify: `04系统配置/全局固定规则.md`, `04系统配置/图生视频规则.md`, `04系统配置/当前款号任务信息模板.md` — 分层规则摘要，避免依赖长聊天记录。
- Test: `tests/test_video_cache.py`, `tests/test_video_analysis.py`, `tests/test_assets.py`, `tests/test_importer.py`, `tests/test_prompting.py`, `tests/test_workflow.py`, `tests/test_skill_contract.py` — 红绿循环、缓存命中/失效、全文件分类、时长速度、角色与门禁。

### Task 1: 实现成本优化工作流、全文件参考分析和视频缓存

**Files:** 按上方文件地图；实现者可在现有模块中保持兼容地落点，但不得扩大扫描范围或引入动作模板。

**Interfaces:**

- `VideoAnalysisCache` 提供 `load(video_path, analysis_version, decode_config) -> CacheLookup` 与 `store(record, analysis_version, decode_config) -> Path`；`CacheLookup.hit` 为真时不得创建第二个解码器。
- 当前款号预检返回包含 `garment_front`, `garment_back`, `action_reference`, `scene_reference`, `fabric_reference`, `unrelated` 的结构化清单，并把场景图片和场景视频分别标记媒体类型。
- 工作流的动作时长校验接受 `float` 证据；只有可由可灵请求精确表达的整数秒才允许构造付费 payload，其他情况返回可操作错误并保持未提交状态。
- 角色字段使用 `model`, `role`, `reason` 记录到处理日志；日志禁止密钥、令牌、下载地址、原始请求和隐藏推理。

- [x] **Step 1: 写失败测试**

  先新增/修改测试，覆盖：

  1. 相同 SHA、分析版本和解码配置第二次读取命中缓存，注入解码器调用计数保持 0；SHA 或分析版本变化时失效并重新分析。
  2. 一个当前款号目录含正面、背面、动作视频、场景图片、场景视频、面料图和无关文本时，分类清单包含全部相关文件，且无关文件只进入 `unrelated`。
  3. 4 秒动作参考生成 4 秒 payload，提示词明确“保持原始速度/不得加速”；参考时长 4.5 秒时在提交前抛出精确时长错误，不产生创建请求。
  4. 不同款号复用同一视频缓存，但服装图片仍分别执行一致性检查；不会产生“动作模板”文件或字段。
  5. 仅当前款号路径和对应缓存被读取；日志记录 Luna 初稿、一次 Sol 审核和本地查询/下载职责，默认速度不是 fast/ultrafast。
  6. 下载阶段只接受可灵明确标记的无水印 URL；缺失、仅有带水印 URL 或下载后水印校验失败时不得登记为完成。

- [x] **Step 2: 运行失败测试**

  使用项目虚拟环境运行：

  ```powershell
  .\.venv\Scripts\python.exe -m pytest -q tests/test_video_cache.py tests/test_video_analysis.py tests/test_assets.py tests/test_importer.py tests/test_prompting.py tests/test_workflow.py tests/test_skill_contract.py
  ```

  预期新增断言在现有实现上失败，失败原因必须是缺少缓存、全文件分类、非固定时长或角色记录行为，而不是测试拼写错误。

- [x] **Step 3: 实现最小代码**

  按以下顺序实现：

  1. 用 SHA-256、分析版本和解码配置生成缓存文件名；缓存内容保存规范要求的元数据和结构化动作/分镜字段。读取前验证路径、SHA、版本、配置和必需字段，验证失败按 miss 处理。
  2. 在当前款号预检中只枚举该目录，按文件扩展名、文件名和可解码媒体内容分类；不能仅靠命名时，把候选文件记录为需 Sol 复核而不是跨目录猜测。
  3. 让工作流先查询缓存，命中则复用，不调用完整逐帧分析；未命中才执行一次解码并写入缓存。语义服装检查与视频缓存分离。
  4. 将动作参考实际时长写入任务信息和提示词。删除固定 10 秒上限及压缩/加速措辞；对可灵仅支持整数秒的接口，非整数时长在付费门禁前返回明确错误。
  5. 保持显式生成命令门禁、原图比例、物品连续性后缀、款号隔离、结果落盘和每次处理日志。轮询与下载走本地程序，不通过重复模型对话。
  7. 写入三层规则文件，声明 Luna/Sol/Web 的唯一职责、单次外部分析和单次 Sol 审核、缓存命中条件、当前款号范围、无水印下载门禁和暂停条件；不要加入“一个参考视频一个动作模板”。

- [x] **Step 4: 运行聚焦测试**

  重新运行 Step 2 命令，随后只运行新增行为的测试节点，记录退出码、通过数和失败数。所有新增测试必须通过，不能调用网络或真实付费接口。

- [x] **Step 5: 运行真实目录结构批次测试**

  使用仓库现有真实结构夹具和当前款号目录，运行素材分类、视频分析缓存、提示词和工作流批次测试；测试只读素材，不写入既有输出，不提交可灵任务。

- [x] **Step 6: 自检与提交**

  运行 `git diff --check`，检查默认速度、固定 10 秒上限、动作模板和敏感日志字段；按现有脏工作区只提交本任务新增/修改文件，不触碰无关用户改动。把红绿证据、测试命令、修改文件、剩余风险写入 `docs/superpowers/plans/2026-10-27-kling-cost-optimized-duration-cache-task-1-report.md`。

### 最终验收（由主代理执行）

- [x] 生成任务评审包并由 Sol 独立评审规格符合性和代码质量；发现 Critical/Important 时只按评审意见修复并复审。
- [x] 代码冻结后运行一次全量测试；若原生媒体测试异常退出，隔离并如实报告，不把部分测试称为全量通过。
- [x] 最终报告逐项回答规范中的 10 个验收问题，并列出未解决问题。
