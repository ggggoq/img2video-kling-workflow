# Task 1 独立 Sol 最终 scoped re-review：`8a03bef`

> 历史复审轮次记录；当前执行口径和最终结论以 `2026-10-27-kling-cost-optimized-duration-cache-final-acceptance.md` 为准。

范围：核对 `db4b137..8a03bef` 评审包、更新实施报告、Task 1 简报、2026-10-27 权威规范、当前 `AGENTS.md`、实际提交差异及相关测试。只做本地只读审查和 `git diff --check`；未联网、调用 MCP/凭证/付费接口，也未改实现文件。

## Verdict

- **规格符合性：FAIL，暂不批准完整验收。** 上轮三项直接问题已在提交快照中修复；但新加入的语义缓存晋升路径对旧布局任务未绑定当前款号的视频清单，可能读取并晋升其他款号的缓存，违反“每次只读当前款号及其对应缓存”的硬边界。
- **代码质量：CHANGES REQUIRED。** 晋升 API、原子替换、显式版本恢复和测试明显进步；仍需为晋升入口补可信清单/路径绑定及相应负例。现有单款正向测试不能覆盖跨款越界。

## Important finding（阻断）

1. **`save_prompt()` 的语义缓存晋升可由旧布局分析内容引入跨款号路径。** `workflow.py:443-444` 仅当 `source_layout == "gemini"` 才调用 `_validate_semantic_review(parsed_analysis, metadata)`，该校验会要求完整保留程序生成的 `video_manifest`；旧布局 `legacy_sku` 则只要自身 metadata 清单为 ready 即可保存提示词。新增 `workflow.py:546,562-574` 却对所有布局无条件遍历调用者提供的 `analysis.video_manifest.videos[].path`，未与当前任务 `metadata.video_manifest`、当前款号目录或选中视频 SHA 逐项比对。`video_cache.py:175-181` 在读取该路径并计算 SHA 后才检查缓存键，因此旧布局传入另一个款号、或其他本地可读视频路径时会读取该文件；如同内容缓存已有 pending，还可用这份分析晋升其共享语义记录。`prompting.py:219-224,361-379` 对嵌套 `video_manifest` 不作上述绑定校验。应在 `save_prompt` 发布及晋升前统一绑定所有布局的行数、路径、角色、SHA 与任务原始清单；至少在晋升前只接受经当前款号/当前任务清单核实的行，并增加旧布局跨款路径拒绝、原任务状态及缓存均不改变的测试。跨款**同内容**的合法缓存复用仍可通过内容哈希保留，但不能从未授权路径读取或晋升。

## Minor findings / 保留边界

- `_valid_semantic_review()` (`video_cache.py:381-401`) 与任务侧 `_validate_semantic_review()` (`workflow.py:3475-3537`) 的拒绝词表并不完全一致。缓存层只过滤列举的若干“待…”/泛化词和五个 anchor 的纯“未知”，其余字段的“同上”“正常展示即可”等仍可能被直接 `promote_semantic_review()` 接受为完成。日常 Gemini `save_prompt` 对这些词有更严校验；建议复用同一规范化校验器，避免缓存公共 API 比正式分析门禁更宽。对确实看不清的“未知”应保留合法表达，不宜笼统禁用。
- 晋升动作时间轴使用有限的“数字 + 秒 + 描述，以中文逗号/句号/分号分隔”解析；不匹配时保持 `semantic_pending`，不会假装命中。这是保守降级，但操作文档可说明格式要求。没有真实视觉事实检测，语义真实性仍由人工审查负责。
- 实施报告记录 PowerShell 7 烟测通过、Windows PowerShell 5.1 对既有无 BOM 中文脚本有解析兼容问题；本轮未独立运行包装脚本，也不把旧编码问题算作本次新增回退。若项目面向 5.1 用户，需在交付说明显式限定运行版本或另行兼容修复。

## 上轮三项复核结果

1. **语义缓存 pending→complete：主路径已接通。** `save_prompt()` 在任务分析/提示词与 metadata 持久落盘后调用 `_promote_semantic_cache()`；`VideoAnalysisCache.promote_semantic_review()` 以 SHA + 分析版本 + 解码配置查现有 pending，检查 16 项 `SEMANTIC_FIELDS`、占位内容、带秒数且递增的动作时间轴，构造含描述的分段表，原子替换为 complete。`tests/test_workflow.py:1461-1521` 走实际 `save_prompt()`，`tests/test_video_cache.py:229-319` 覆盖跨款同内容命中及缺项/占位/版本错的拒绝；已不再是手工六键 complete 测试。当前款号绑定缺口见 Important 1。
2. **PowerShell 包装脚本提交范围：通过。** `git show 8a03bef:'04系统配置/运行可灵工作流.ps1'` 确有 `人工水印复核`、`本地恢复水印复核` 的 `ValidateSet`、参数和 CLI 映射；恢复要求 `-Sku -Version`、可带 `-TaskId`。`git diff db4b137 8a03bef -- 04系统配置/运行可灵工作流.ps1` 只增加两项命令所需增量；当前工作区另有导入、命名、审核等未提交的历史脚本改动，`git diff 8a03bef --` 证明其仍保留在工作区而未夹入本提交。已提交文档示例与已提交脚本这两项命令一致；技能文件此前关于其他包装命令的说明仍依赖工作区未提交改动，属于另行整合边界。
3. **显式旧版本本地恢复：通过。** `workflow.py:1126-1160` 用输入 SKU/version 定位侧车，核对任务记录与可选 task-id，再进行仅本地证明/人工复核/候选 SHA/技术校验；不按最新版本替代，不查远端、不重新提交。CLI 和脚本均传版本；`tests/test_workflow.py:1442-1458` 先创建 v002，再以 v001 正确 task-id 恢复，并验证错误 task-id 保持 pending；`tests/test_cli.py:395-414` 覆盖参数转发和不建远程客户端。

## 前轮门禁回归（静态）

- 时长：动作参考仍是唯一时长来源；分镜总长必须精确相等，4.5 秒不能取整或加减速，固定 10 秒上限未回归。场景视频仍正式分类/分析但不成为动作时长源。
- Sol：生成及外部登记前仍要求绑定款号/版本/提示词 SHA 的持久 approved 记录，重建 Workflow 不重置审核。CLI 明确付费授权仍在。
- 日志：`ProcessingLog.record_step()` 未恢复 `prompt_sha256` 参数，独立 JSONL 仍无该字段；任务 metadata 的 SHA 绑定保留。
- 无水印：服务端明确无水印证明、候选 SHA 绑定人工复核和本地技术校验仍是发布前置；未知或仅有自报声明不发布。没有独立可靠像素水印检测器，仍需真实人工逐帧复核；本轮没有真实服务端验证。
- 默认速度：`standard` 只声明为本地策略；客户端不传伪造 speed 字段，无 fast/ultrafast 默认。远端实际速度待接口合同确认。
- 本款范围：原始资产扫描及无共享效果目录回退未见改动；新晋升路径例外见 Important 1。未见“一个参考视频一个动作模板”文件、字段或逻辑。

## 独立核查与限制

- `git diff --check db4b137 8a03bef`：退出码 0；提交快照和当前脏工作区包装脚本已分别核对。
- 本轮未复跑 pytest；实施报告所列受影响批次 **318 passed / 2 skipped**、正式目录样本 **1 passed** 是实施方证据，不是本轮独立测试结果。既有真实素材只读测试覆盖一个正式款号，不能代替外部服务端或真实视觉水印验收。

**结论：** 第三轮关闭了上轮三项直接 findings，但应先封住旧布局 `save_prompt`→语义缓存晋升的未绑定路径，再重新做最终验收。
