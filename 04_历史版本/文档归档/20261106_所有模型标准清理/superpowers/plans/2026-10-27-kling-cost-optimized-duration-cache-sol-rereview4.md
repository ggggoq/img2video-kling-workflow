# Task 1 独立 Sol 最终 scoped re-review：`8979b38`（报告补充 `afbd4f6`）

> 当前最终复审证据；与 `2026-10-27-kling-cost-optimized-duration-cache-final-acceptance.md` 一致。后续文档不得重新引入固定 10 秒、固定 9:16、动作压缩或动作模板规则。

范围：已读 `review-8a03bef..8979b38.diff`、Task 1 简报、权威规范、当前 `AGENTS.md`、前轮 Sol 报告、更新实施报告，以及实际 Git 提交代码/测试。仅做本地只读审查和差异检查；未改实现文件，未联网、调用 MCP/凭证/付费接口，也未运行会写测试夹具的 pytest。

## Verdict

- **规格符合性：PASS（离线代码验收范围）。** 第三轮留下的 legacy 跨款号语义晋升越界已封闭；前轮时长、场景视频、Sol 持久审核、处理日志、无水印 fail-closed、standard 本地策略、素材隔离和无动作模板门禁未见回退。真实可灵服务端、远端速度和实际视觉水印效果不属于本轮离线证明。
- **代码质量：PASS WITH MINOR FINDINGS。** 本轮改动集中于一处晋升门禁、两项回归测试和实施报告，未夹带现有脏工作区修改；无新增 Critical/Important finding。以下 Minor/运营边界不阻断本次 Task 1 代码验收。

## 本轮核心验证

1. **任何候选视频 SHA/内容读取前先绑定当前任务清单。** `workflow.py:543-546` 在 `save_prompt()` 持久保存后调用 `_promote_semantic_cache(parsed_analysis, metadata, run.sku)`。新函数 `workflow.py:562-655` 先取任务保存的 `metadata.video_manifest` 与候选 `analysis.video_manifest`；要求两者视频行数一致、各行成功，且候选 `path`、`sha256` 与保存行精确相同，并检查 `name`、`absolute_path`。随后依据 `source_layout` 只选择 `01_素材库/<SKU>` 或 `02款号参考图/<SKU>`，验证源根安全，对最终路径拒绝 reparse、要求解析后在该根目录下且是普通文件；**只有通过这些条件才调用** `VideoAnalysisCache.promote_semantic_review()`。后者在 `video_cache.py:175-181` 才对传入路径计算 SHA。恶意候选的 `path/SHA` 与保存清单不匹配时直接跳过，不会进入缓存哈希/源文件内容读取。
2. **负例覆盖前轮真实缺陷。** `tests/test_workflow.py:1583-1623` 在 legacy `KF1` 的分析里替换为 `KF2` 视频路径/SHA；用 spy 监视 `video_cache._sha256_file`，断言外款路径在晋升阶段没有进入哈希入口，外款缓存保持 `semantic_pending`，且没有付费生成。实施报告记载该用例修复前红灯（跨款路径进入哈希），修复后与其他聚焦用例绿灯。测试随后对外款执行 `cache.load()` 属于测试自身检查，不应误读为生产晋升读取。
3. **正常本款仍可晋升。** `tests/test_workflow.py:1626-1643` 使用保存的 legacy 清单和当前 SKU 视频源，完整 16 项语义审核经 `save_prompt()` 后使原 pending 缓存变为 `semantic_complete`。既有 Gemini 保存/晋升测试及跨 SKU *同内容*缓存复用测试仍在，合法复用不等于读取别的款号原始视频。

## 前轮门禁回归

- `8a03bef..8979b38` 的生产代码只修改 `workflow.py` 上述晋升函数及其调用；时长计算、场景视频分类/正式分析、当前款号资产扫描、Sol 审核持久化和生成前门禁、ProcessingLog 无提示词 SHA、客户端无水印解析/人工复核/本地恢复、显式付费授权、standard 本地策略和不建立动作模板均未改动。按前轮测试/静态证据，4.5 秒不能取整付费、多动作时长冲突停止、场景视频不取代动作时长、旧共享效果目录无默认回退。
- 已提交 PowerShell 包装脚本仍含 `人工水印复核` 与按显式 SKU/version、可选 task-id 的 `本地恢复水印复核`；旧版本候选不会被“最新版本”替代。轮次四未触及脚本，工作区另外的未提交脚本改动仍保留。
- `git diff --check 8a03bef 8979b38` 和 `git diff --check 8979b38 afbd4f6` 均退出码 0；`afbd4f6` 只补正实施报告里的测试命令排版，不改变生产代码或测试。

## Minor findings / 明示限制

- 缓存公共 API 的 `_valid_semantic_review()` 与任务侧严格语义审核的泛化词拒绝集合仍未完全统一：直接调用缓存 API 时，“同上”等非 anchor 字段可能被视作非空内容。当前 Gemini `save_prompt()` 会另行拒绝这类泛化字段；legacy 晋升路径依赖缓存层校验。建议后续统一校验器并增设泛化值负例，但本轮跨款读取门禁不依赖这项改进。
- 语义内容、人工逐帧无水印检查本身仍需真人审阅；程序检查结构、证据状态和哈希绑定，不能独立证明视觉事实。远端实际 standard 速度也未由本地策略证明。Windows PowerShell 5.1 对项目既有无 BOM 中文包装脚本的兼容性未在本轮处理；实施方仅报告 PowerShell 7 烟测。
- 真实目录只读集成此前仅覆盖一个正式素材款号；本轮跨款恶意路径与缓存晋升测试均为离线合成夹具。实施报告给出本轮聚焦 **3 passed**、受影响批次 **200 passed**、`git diff --check` 通过；本次独立只读复审未复跑 pytest，故这些数值标注为实施方报告而非独立执行证据。

**结论：** 本次提交封闭了最后一个已知 Important 范围越界问题；可以按离线代码范围批准 Task 1。实际生产运行前仍须按说明完成服务端返回与人工视觉无水印核验，不得把本次通过写成真实付费服务端验收。
