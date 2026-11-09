# Task 1 独立 Sol 最终 scoped re-review：`db4b137`

> 历史复审轮次记录；当前执行口径和最终结论以 `2026-10-27-kling-cost-optimized-duration-cache-final-acceptance.md` 为准。

评审范围：`d397434..db4b137`。已读评审包、Task 1 简报、2026-10-27 权威规范、当前工作区 `AGENTS.md`、实施报告，并以 Git 实际提交代码、测试和工作区状态交叉核对。只做本地静态审查和 `git diff --check`；未联网、调用 MCP/凭证/付费接口，也未修改实现文件。实施方所报 538 passed / 6 skipped 未在本轮独立复跑。

## Verdict

- **规格符合性：FAIL，暂不批准 Task 1 完整验收。** 外部候选的服务端证明、未知水印、人工复核、本地恢复门禁在核心 CLI/Workflow 中已闭环；日志 SHA 和本地 standard 策略已按边界修复。但提交版本的操作说明引用了尚未提交的包装脚本命令，且实际 16 项语义复核无法写回并升级现有缓存；同款号较早版本的待处理外部候选也没有本地恢复入口。
- **代码质量：CHANGES REQUIRED。** 安全失败处理和持久状态设计较上轮明显改善，`git diff --check d397434 db4b137` 退出码 0；但缓存状态转换、版本定位及已提交操作入口仍不完整，现有测试没有覆盖这些路径。

## Critical findings

无新增 Critical 安全绕过发现。现有未知水印、缺服务端证明、缺人工复核和候选 SHA 改变路径均以拒绝发布为设计目标；没有据合成测试声称真实服务端或像素水印检测已经验收。

## Important findings

1. **语义缓存无法由生产流程从 pending 晋升为 complete，未实现减少重复语义分析的闭环。** `video_analysis.py:255,322-330` 仅在解码时以默认 `semantic_pending` 调用缓存写入；`workflow.py:442,3443-3505` 虽校验任务分析中的逐视频 16 项 `semantic_review`，却没有回写 `VideoAnalysisCache`。而 `video_cache.py:161-162` 只在缓存 JSON 不存在时写入，同一 SHA/版本/解码配置已有 pending 条目时，后续即使调用 `store()` 也不能提升为 complete。另 `video_cache.py:245` 所要求的六个 review 键与 `video_analysis.py:40-57` 的 16 项实际语义复核字段不一致。`semantic_hit=True` 仅由手工构造六键测试 `tests/test_video_cache.py:175-209` 达成，不是日常工作流可达状态。建议设计明确的版本化/受控晋升 API，将真实语义复核映射并保存，保留服装/人物一致性逐款检查，并增加跨款号复用回归测试。
2. **提交快照中的日常包装脚本不能执行已写入文档的人工复核/恢复命令。** `.agents/skills/kling-image-to-video/SKILL.md:18,26-30` 和 `项目运行说明.md:20-33` 明确给出 `人工水印复核`、`本地恢复水印复核` 命令，但 `git show db4b137:'04系统配置/运行可灵工作流.ps1'` 的 `ValidateSet` 仅含旧的七项命令，分支亦没有两项映射。当前脏工作区的同名脚本*确实*含这两项，且实施报告承认它没有进入提交；因此目前机器上或许可运行，但干净检出 `db4b137` 会按文档报参数错误。应将包装脚本的相关变更与既有用户改动安全拆分、整合提交，或把已提交文档改为直接可执行的 CLI 指令并说明包装脚本尚不支持。
3. **本地恢复只选最新版本，较早版本的 pending 候选可能永久无法完成。** `complete_external_task()` 按显式 `sku/version/task_id` 导入，`verify_no_watermark()` 按显式 run 目录复核；新 `resume_local_validation(sku)` 却在 `workflow.py:1108-1114` 直接 `_find_latest_run(sku)`，CLI `resume-local-validation` 只有 `--sku` (`cli.py:283-284`)。若 v001 已导入候选并待人工复核，随后同款号创建 v002，v001 的复核仍可记录，却无法通过新命令发布。应接受并核对显式版本/任务身份，或证明产品规则禁止产生该状态并加测试；当前测试仅有单版本成功路径。

## Minor findings / 验收边界

- `video_cache.py:245-257` 的 `semantic_complete` 占位判断只拒绝“待人工语义分析”/“待复核”两类字串，单独的“未知”等泛化内容仍可被手工六键记录标为完成；与任务语义复核中“未知”作为可接受的诚实结论不同，缓存命中不应仅靠非空字符串断言实际分析完成。建议使缓存合同与真实结构化复核合同一致，并针对泛化值增加负例。
- Round 2 外部流程成功测试 `tests/test_workflow.py:1377-1453` 使用假客户端和假验证器；缺少服务端证明、人工复核缺失、候选被替换及多版本本地恢复的负例。生产门禁有相应检查，但测试证据仍有限。正式目录只读测试仅覆盖一个真实款号的资产解析，没有真实可灵返回或真实水印逐帧验收。
- `standard` 明确为**本地策略**；`client.py` 不传未核实的 speed 字段，也未默认 fast/ultrafast。远端实际速度取决于未在本轮核实的服务端合同，不得宣称远端 standard 已得到证明。人工无水印复核同理：没有独立视觉检测器，依赖操作者实际逐帧确认；这属于已明示的运营验收条件，不是本轮新增的代码绕过。

## 本轮已确认关闭的上轮问题

- **外部候选闭环与 fail-closed：** `workflow.py:1023-1093` 将外部候选复制为受控文件，缺绑定服务端 `watermark_enabled=False` 或本地验证未知时保留 `validation_pending`；`verify_no_watermark()` 保存任务编号与候选 SHA 绑定的人工记录；`resume_local_validation()` (`workflow.py:1108-1161`) 仅用本地候选与验证器生成报告、发布及审计，不调用远端；`resume()` 对外部 pending 明确拒绝远程查询。API 外部任务可经已认证客户端查询存证，MCP 无可核验证明时保持 pending，符合保守边界。较早版本例外见 Important 3。
- **CLI 自报水印已移除：** `register-external-task` 不再接受 `--watermark-enabled`；`_trusted_external_watermark()` 只接收当前任务编号匹配、标为 `authenticated_client_query` 的已保存查询结果。`tests/test_cli.py` 增加自报参数拒绝测试。服务端真实性和接口合同仍未在线验证。
- **处理日志不存提示词 SHA：** `ProcessingLog.record_step()` 已移除 `prompt_sha256` 参数；Workflow 的 JSONL 调用点不再传该字段；提示词 SHA 仅留在当前任务元数据用于审核绑定。`tests/test_processing_log_round2.py` 和 `tests/test_skill_contract.py` 有 API 拒绝及 JSONL 负断言，符合当前 `AGENTS.md:7` 与权威规范。
- **缓存状态不再把解码命中等同语义命中：** 自动分析默认 `semantic_pending`，`semantic_hit=False`；六键手工 complete 样本及含“待复核”的负例有测试。其生产晋升缺口见 Important 1。
- **此前已修复且本轮未回退：** 动作参考唯一时长和冲突拒绝、非整数秒付费前失败、场景视频正式导入、仅当前款号扫描、图片媒体类型优先、跨 Workflow 的 Sol 持久审核、明确付费门禁、无共享效果目录回退、无动作模板。以上依据前轮审查及本轮 diff 未见回退，不代表本轮重新执行全部端到端测试。

## 独立核查与限制

- `git show --stat/name-status db4b137`、`git diff d397434 db4b137`、`git show db4b137:'04系统配置/运行可灵工作流.ps1'`：已交叉核对提交内容与脏工作区脚本差异。
- `git diff --check d397434 db4b137`：退出码 0。
- 本轮只读审查未运行 pytest；实施报告的 **538 passed / 6 skipped** 是实施方报告值，不是本轮独立测试结论。未调用真实可灵、MCP、网络或付费接口。现有工作区无关脏改动全部保留。

**结论：** Round 2 关闭了上轮外部无水印自报、日志 SHA、纯本地恢复与操作说明缺失的核心安全问题；但上述三个 Important 使 `db4b137` 的提交快照仍不能作为“完整成本优化 + 可复现日常操作”的最终交付版本。
