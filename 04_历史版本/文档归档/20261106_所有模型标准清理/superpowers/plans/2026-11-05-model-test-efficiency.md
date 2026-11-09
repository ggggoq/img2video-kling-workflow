# 视频模型测试提效 Implementation Plan

> For agentic workers: use disjoint parallel workers and one integrated review. Execute the already approved six-point improvement; do not request a second planning approval.

**Goal:** 一次准备、多模型小批执行、自动查询、集中验收，保留原素材细节与付费创建保护。

**Architecture:** 在既有供应商 bridge 外新增批次协调层。缓存、供应商适配器、验收报告是独立模块；协调器负责唯一目录、全批预检、并发上限、单次创建和只查询恢复。既有 bridge 仍执行原审批与下载校验。

**Tech Stack:** 项目现有 Python、Pillow、OpenCV、pytest；不新增依赖。

**Spec:** 本对话用户批准的六项效率建议；项目 AGENTS.md；各供应商当前代码合同。

## Global Constraints

- 本轮只改代码并做离线验证，不上传、不付费生成；默认最大并发 2。
- 原始图片和已批准提示词不修改。预检缓存不得授予审批，处理副本必须保住细节清晰度。
- 未拿到任务号时不自动重提；已有任务只按登记 ID 查询。失败和状态未知都持久化。
- 每次批次使用时间戳加随机标识的独立目录；已有供应商 SKU/版本身份不能重复或自动改号重试。
- 不输出或保存凭据、签名下载地址、原始供应商响应。安全日志不记录 prompt SHA；绑定存于独立任务元数据。
- 保留当前未提交工作和其他并行任务；只新增本计划命名的文件，不 reset/clean/commit。
- 提交参数和验收参数分开；按每个已审核任务合同验收，不跨模型篡改动作/素材角色。
- 256..5760 图片边界只在已由真实反馈确认的 minimax-h3-2k 上生效。

## Tasks and interfaces

- [x] A 缓存：`model_test_cache.py` + 对应测试。`PreflightCache.get_or_compute(path, scope, analysis_version, analyser)` 返回新鲜内容指纹、analysis、cache_hit；`inspect_image`完整解码且检查已证实限制。内容改变、规则版本改变或损坏缓存必须重新分析。
- [x] B 供应商适配：`model_test_adapters.py` + 对应测试。`ProductionAdapters(root, cache).get(provider)` 提供 `preflight(job)`、`submit(job, paid_confirmation=...)`、`resume(job)`。预检返回 fingerprint 和 paid_ready，保持 MiniMax/Muse/Omni 原生审批闸门；未接入供应商明确拒绝。
- [x] C 初检/报告：`model_test_review.py` + 对应测试。`inspect_candidate(project_root,candidate,output_dir,policy=...)` 完整解码、关键帧和技术检查；人工状态始终 pending。`write_batch_report(run_dir,state)` 输出白名单 JSON/CSV/Markdown。
- [x] D 协调器与入口：`model_test_runner.py`、`model_test_cli.py`、独立 PowerShell 启动器和对应测试。prepare 全批离线；run 需要明确付费标记并在任何 POST 前核对所有绑定及审批；resume 永不创建。持久化 submitting 在调用前，task_id 在返回后立即保存，所有待启动任务遇到创建未知停止。
- [x] E 集成验收与说明：局部行为测试、故障/并发/恢复演练、真实第3组 v3007 的离线预检，以及一次集中代码审查。单独报告准备、提交、查询下载、等待和技术验收耗时，不把本地模拟当供应商生成成功。

## Validation commands

`python -m pytest tests/test_model_test_cache.py tests/test_model_test_adapters.py tests/test_model_test_review.py tests/test_model_test_runner.py tests/test_model_test_cli.py -q`

关键断言：缓存不复算但新内容失效；损坏缓存安全重建；越界素材先拦截；未批准全批零 POST；最多两个在途；同任务重复执行不再 POST；未知创建阻止未启动任务；恢复仅 GET；目录冲突不覆盖；报告不泄露秘密；技术通过仍待人工验收。

## Execution notes

Ruling: 在现有工作区新增互不重叠的模块而不新建 Git worktree，因为现有 bridge 多为未跟踪/未提交文件，普通 worktree 不包含本次必须复用的实现。成本：需通过文件归属和增量审查避免并行编辑冲突。

Ruling: 初版生产执行适配器限定当前可核实的 MiniMax/Muse/Omni bridge；Kling/Seedance 的不同运行合同不做猜测兼容。成本：该类入口需以后单独适配，批次会明确拒绝未支持项。

Ruling: 用户已经批准实施和委派，采用一次集中审查，不再次询问执行方式，不为每个内部步骤重复发起人工审批。

## Acceptance record — 2026-11-05

- 集成测试：326 passed, 1 skipped，18.65秒。跳过项为当前Windows无创建真实符号链接的权限；模拟reparse路径拒绝覆盖仍通过。范围：五个新增模块及MiniMax/Muse/Omni原生回归；未跑无关全仓测试。
- 集中审查发现并修复三个问题：原生技术失败被候选路径覆盖、worker保存任务号失败未立即停止排队创建、暂时验收不可用不能恢复。对应故障注入先复现失败，修复后通过，审查者复核无遗留P1/P2。
- 真实第3组 v3007 离线演练：首次预检3.063秒，重复0.250秒；含生成报告的总耗时3.525秒与0.589秒。首次0/6缓存命中，重复5/5命中；完整native元数据命中后不再单独探测动作视频，所以检查计数不同。
- 字节核验：4张输入图片、提示词与动作参考视频均未变化；禁网守卫记录连接尝试0次，生成提交0次。草稿 paid_ready=false，任务号为空。
- 实际入口验证：外部cwd的PowerShell providers成功；文档中Python模块的status命令成功；CLI输出不包含凭据、提示词指纹或签名URL。
- 证据：`docs/model-tests/2026-11-05-offline-check.json`；离线批次 `r20261105T081711-1ea59353b4bf4cba`。
- 本轮只验证本地流程和假客户端故障处理，未验证真实供应商排队/生成速度或计费。没有修改旧bridge、原图、原提示词或其他并行任务。
