# Task 2：文件夹识别、命名导入与流程缺口修复报告

> 历史实施报告（2026-10-26）。本文保留当时的测试和缺口证据；不覆盖当前规则。当前要求以 [`docs/当前需求与审查口径.md`](../../当前需求与审查口径.md) 及最终验收报告为准。

日期：2026-10-26  
项目：`F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵`  
对照项目：`F:\桌面 历史资料\个人资料总\gggpt\项目\01图生视频`（只读）  
结论：`DONE_WITH_CONCERNS`。代码、离线测试及文档已收口；授权批次仍须 Sol 独立复核及真实素材离线预检后才能执行。

## 对照项目行为清单

- 每个逻辑款号仅有一个 `01_素材库\SKU` 文件夹；`需求.txt` 自动映射主图、服装细节、场景和动作视频，`审核标准.txt` 自动存在。参考角色由人/视觉检查确认，不凭排序猜测。
- 待审核视频：`02_待审核\SKU\v001.mp4`；审核通过：`03_审核通过\SKU\SKU_v001.mp4`；平面历史记录：`04_历史版本\SKU\v001.json`。新版本分析侧车放在 `04_历史版本\SKU\.workflow\v001`，不把版本改成正式输出目录。
- 版本号综合三个正式输出位置的占用情况按数值递增；不同参考组保留独立清单，源路径、文件 SHA、目标文件和视频版本可追溯。同款细节按 SHA 复用，不同场景/动作在同一 SKU 素材目录中编号并形成新版本。
- 生成完成只进入待审核。审核动作需校验当前待审核视频 SHA 与原始生成/技术验证记录相符，然后排他复制；文件缺失、变更、记录缺失或目标冲突均停止。自动离线审核的 `audit_status` 始终是“需要人工复核”，不得替代人工通过。
- 日常操作为：给出文件夹路径 → 视觉分类并输出逐项可复制命名建议 → 用户自行改名后调用“导入并分析” → 展示完整提示词、款号/版本/时长/比例/SHA 后等待当前消息的款号级付费授权。
- 动作联系表以约 0.25 秒高密度证据记录完整动作和镜头；静态动作参考图片不是视频。连续参考不擅自切镜；长于 10 秒需明示压缩映射且保留动作顺序。

上述业务路径依据 `01图生视频` 的真实 `video_factory.py`、`audit_video.py` 和测试核对。没有修改该只读参考项目。

## 修改文件

Task 2 本轮新增/调整：

- 新增 `src/kling_workflow/importer.py`：文件夹款号识别、逐项复制式命名建议、显式角色映射导入、临时目录/排他发布、同款组清单、同哈希服装细节复用、按组离线分析。
- `src/kling_workflow/cli.py`：导入入口可接收经视觉检查确认的 `--roles-json`；修复 `.workflow\vNNN` 提示词路径校验时错误地用 `.workflow` 作为 SKU 的问题。
- `src/kling_workflow/workflow.py`：拒绝“正常展示即可”等新增泛化语义字段占位值。
- `src/kling_workflow/importer.py`：参考组编号并发冲突的失败清理只删除本次实际创建且身份匹配的清单，保留其他导入进程刚创建的文件。
- `src/kling_workflow/local_audit.py`：离线审核未传入帧时，从本地生成视频均匀提取关键帧；解码器不可用/不可读时不访问网络并保留空帧结果。
- `04系统配置\运行可灵工作流.ps1`：`导入并分析` 允许传入角色映射。
- `.agents/skills/kling-image-to-video/SKILL.md`、`项目运行说明.md`：补入四步流程、标准命名、平面输出路径、单 SKU 多参考组、静态图片类型、当前消息授权及人工审核边界。
- `tests/test_importer.py`、`tests/test_cli.py`、`tests/test_gemini_parity.py`、`tests/test_skill_contract.py`、`tests/test_task_store.py`、`tests/test_local_audit.py`：新增/修订相应回归测试和符合正式目录结构的测试夹具。

任务开始前工作树已处于大量混合修改状态；本清单只标识本轮新增/调整，不把已有 dirty diff 全部归为 Task 2。未重置、切换、清理、提交、推送或合并。

## RED / GREEN 证据

所有 Task 2 测试均使用同一个 pytest 临时目录：`.pytest_cache\kling-folder-import-naming-task2-20261026`。以下命令均从项目根目录执行，除注明外结果为离线假数据。

### A. 角色映射与规范化导入

RED：先加源文件非标准命名、角色明确、源文件保持不变的导入测试，再运行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k explicit_offline_role_mapping --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`1 failed, 7 deselected`，失败为 `import_standard_folder()` 不接受 `role_assignments`，确认功能缺失。初版实现后的再次 RED 暴露返回 `mapping` 仍用了源文件名而非规范目标名；修正后聚焦 GREEN：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k "explicit_offline_role_mapping or second_reference_group or import_stages" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`3 passed, 5 deselected`。

RED：为验证正式“导入并分析”传递角色映射，新增集成测试后运行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k passes_explicit_role_mapping --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`1 failed, 8 deselected`，失败为 `import_and_prepare()` 不接受映射参数。GREEN：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`9 passed`。覆盖新命名复制、源文件不变、参考组历史、第二参考组、服装细节 SHA 复用及仅分析新组。

最终交付前再补并发安全回归：在排他创建 `group-0001.json` 前模拟另一导入者抢先创建该文件。RED 为 `1 failed, 9 deselected`，清理后测试读到 `FileNotFoundError`，证实旧清理逻辑误删了并发文件；实现文件身份跟踪后，重跑 `tests/test_importer.py` 为 `10 passed`。

### B. CLI、PowerShell 与文件夹四步文档

RED：先加 CLI 映射透传测试；无 `--roles-json` 参数时测试返回 CLI 参数错误（测试断言失败）。随后先加包装器契约断言并运行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_cli.py -k powershell_entrypoints_keep_fixed --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`1 failed, 87 deselected`，包装器没有把 `RolesJson` 传入导入命令。GREEN：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_cli.py -k "import_and_prepare_cli_passes_role_assignments or powershell_entrypoints_keep_fixed" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`2 passed, 86 deselected`。CLI 假工作流确认没有创建客户端、读凭据或发起网络调用。

文档 RED：更新前 `tests/test_skill_contract.py` 有 `3 failed, 2 passed`，指出 `.workflow` 运行目录、四步文件夹流程和规范平面输出描述缺失。文档改后，该测试进一步暴露 `_load_prompt_inputs()` 将 `.workflow` 误判成 SKU 的路径错误；修正 CLI 路径解析、按新目录更新测试夹具后 GREEN：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_skill_contract.py --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`5 passed`。

### C. 语义字段门禁和版本号

RED：先新增“正常展示即可”不得作为 16 个逐视频字段内容的回归测试：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_gemini_parity.py -k rejects_generic_semantic_fillers --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`1 failed, 17 deselected`，原校验器未拒绝泛化语句。加入最小拒绝规则后 GREEN：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_gemini_parity.py -k "rejects_generic_semantic_fillers or cannot_be_saved_without_per_video_semantic_review" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`2 passed, 16 deselected`。

版本 RED/GREEN：版本实现本已按整数排序，本轮先补回归测试（没有为了制造 RED 回退现有正确实现），检查 v999 与 v1000 并分配 v1001：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_task_store.py -k numeric_order_across_v999 --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`1 passed, 32 deselected`。此项没有额外生产代码修改。

### D. 其余审查项的 TDD 证据（继承 Task 1 实现）

这些代码在 Task 1 已先写针对性 RED，再最小实现；原 RED 说明及聚焦 GREEN 记录在同目录的 `2026-10-26-kling-gemini-parity-precise-motion-task-1-report.md`。本 Task 2 未重写这部分实现，新增全量回归覆盖。为避免伪造历史日志，下面标明旧报告保存到的证据粒度：

1. **30 FPS / ≤0.25 秒证据**：Task 1 报告记录原行为出现约 `0.4666667` 秒空档为 RED；GREEN 聚焦命令为 `python -m pytest tests/test_video_analysis.py tests/test_prompting.py tests/test_assets.py tests/test_validation.py tests/test_gemini_parity.py -q --tb=short --basetemp .pytest_cache\kling-parity-motion-green`，`132 passed, 3 skipped`。Task 1 报告没有保存该 RED 命令原始完整行，本报告不补造。
2. **已确认完整提示词与 SHA 进入请求**：回归测试 `tests/test_workflow.py::test_real_video_payload_contains_exact_confirmed_prompt_and_matching_sha` 比较实际假客户端收到的 prompt 与确认文档全文及 SHA。修改反馈内容有独立 RED/GREEN 命令和结果见 Task 1 报告。完整提示词测试 GREEN 纳入本报告最终全套测试；Task 1 报告未单独保存该断言的 RED 命令，故作为历史证据缺项披露。
3. **新旧目录解析**：旧任务初始化后仍可保存的回归为 `tests/test_cli.py::test_legacy_run_remains_saveable_after_init_creates_empty_materials_root`；新 `.workflow` 路径解析的 RED 是 `tests/test_skill_contract.py` 在 `_load_prompt_inputs()` 上失败，GREEN 为上述 `5 passed`。
4. **仅主图的早期门禁**：`tests/test_gemini_parity.py::test_primary_only_project_materials_are_blocked_during_offline_analysis` 验证在分析阶段阻止，完整 GREEN 由全量测试覆盖。Task 1 报告未单独保留该项 RED 命令，作为历史证据粒度缺项披露。
5. **审核 SHA 绑定**：`tests/test_workflow.py::test_approval_rejects_pending_video_replaced_after_generation` 验证替换视频被拒绝；生成记录缺 SHA 的测试为 `tests/test_gemini_parity.py::test_approval_rejects_completed_record_without_generation_sha_proof`。Task 1 报告覆盖审核契约与最终通过结果，但没有单独记录这两项的 RED 命令。
6. **平面真实输出路径**：正式路径与 `.workflow` 侧车契约由 `tests/test_task_store.py::test_gemini_layout_reserves_flat_history_record_and_sidecar_run`、技能契约和全量测试覆盖。Task 1 报告中的旧式路径描述已被本 Task 2 本报告/操作文档更正；旧式历史产物未迁移。
7. **离线审核产物**：模块缺失的 RED 为运行 `tests/test_local_audit.py` 时 `ModuleNotFoundError: kling_workflow.local_audit`；GREEN 同命令 `1 passed`。重复调用 RED 为幂等性测试遇到 `FileExistsError`；加入同 SHA 安全复用后的同命令 `1 passed`。Workflow 自动产物 RED 为待审核落盘后 `local_audit.is_file == False`；GREEN：`tests/test_local_audit.py tests/test_workflow.py -k "local_audit or gemini_style_generation_publishes_only_to_pending_then_explicitly_approves"` 得 `2 passed, 97 deselected`。
   本轮追加关键帧提取回归：先运行 `tests/test_local_audit.py -k extracts_local_output_keyframes` 得 `1 failed, 1 deselected`，证实默认审计仅生成空截图目录；增加从本地视频均匀取帧后，针对测试路径表示的断言写错曾短暂失败，修正断言后运行 `tests/test_local_audit.py` 得 `2 passed`。提取全程只读本地输出文件，不进行网络请求。
8. **MCP/本地统一状态**：外部任务登记 RED 为 `Workflow.register_external_task` 不存在；后续测试覆盖本地记录绑定 prompt SHA、外部 task ID、待审核发布和审核门禁。恢复门禁 RED 是 `resume()` 未阻止外部 MCP/API 状态进入 API 恢复；GREEN 对应外部工作流测试 `1 passed`。CLI 外部命令初版 RED 为命令未知；修复并使结果导入使用仅本地校验后，CLI 外部命令组 `2 passed, 85 deselected`，PowerShell 静态契约 `1 passed`。外部调用测试均是假状态，不使用 MCP/网络/凭据。
9. **逐视频语义审核**：无完整语义清单的 RED 是 `save_prompt()` 未抛出 `视频逐项语义复核`，GREEN 为该测试 `1 passed`；泛化占位另有上节记录的 RED/GREEN。
10. **数值版本顺序**：上节新增 `v999 → v1000 已占用 → 新建 v1001` 回归测试通过；无生产代码改动。

### E. 全套离线测试及差异核验

首轮全量在测试夹具仍保留旧路径/计数器结构时得到 `6 failed, 469 passed, 6 skipped`。失败集中于 5 个 CLI 断言少计新的本地校验工作流计数器，和安装探针仍用旧版 `04_历史版本\SKU\v001` 路径；修正夹具至本报告规定的扁平历史记录 + `.workflow\vNNN` 后，旧任务、分析输入路径及安全付费门禁聚焦测试均通过。

最终完整命令：

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

最初全量夹具修正后的结果：`475 passed, 6 skipped in 227.39s`。随后新增并发清理防护及其测试后的中间全量为 `476 passed, 6 skipped in 219.59s`。加入本地输出关键帧提取回归后，按同一命令作最终全量验证，最终结果为：`477 passed, 6 skipped in 219.24s`。6 个跳过均为当前 Windows 环境无权创建符号链接/junction 的平台限制。离线 wheelhouse 安装子测试单独复核为 `1 passed, 87 deselected in 26.78s`。

```powershell
git diff --check
```

退出码 `0`。只有既有 CRLF 转换提示，无 whitespace 错误。

## 未解决差异与执行边界

- **真实批次未执行**：`JF95496780`、`YF95452332`、`YF96400660 2` 的付费批次授权以 Sol 独立复核无 Critical/Important 且真实素材离线预检通过为前提。本轮没有打开、复制、重命名或导入这三组真实素材，没有生成视频，也没有调用 MCP/API。流程代码和假数据测试通过不等于真实素材预检完成。由 Sol 审查后再按用户授权继续。
- **真实动作语义仍需人工逐帧填验**：测试使用合成图/视频；联系表和 16 字段只是复核输入，不构成已识别动作。自动/离线审核始终不得宣称人工通过。
- **未进行线上模型实证**：没有调用可灵，也没有联网上传本地素材。代码为固定图生视频模型约束输入原图比例范围并在付费前拦截范围外首帧；生成后仍用主图比例技术校验。可灵账户/服务端对具体来源图片及模型的运行时行为只能在用户授权付费后验证，因此需要保留候选并在比例不符时停止审核。
- **后端能力差异**：MCP OAuth 和 API Key 都由外部平台任务归一登记到本地状态机；本地测试覆盖任务 ID / prompt SHA / 结果落盘，但没有对真实 MCP OAuth 服务做在线联调。可灵图生视频不会接收 Gemini 的 `previous_interaction_id`，修改反馈仅能作为新版本提示词，不能承诺旧视频连续续作。
- **历史 TDD 日志粒度**：Task 1 原报告未保留上述第 2、4、5 项各自的原始 RED 命令行；没有在本报告伪造。其对应测试最终已全量通过，生产修改证据保留于 Task 1 报告。

没有读取真实凭据、联网测试、上传私密素材、调用 MCP/API、创建付费任务或操作用户的真实 YF96400660 v001 视频产物。

## Sol NO 修复轮次

本轮仅处理独立验收列出的 8 项 Important；没有触碰真实素材源或既有 `YF96400660\v001` 产物，没有联网、读取凭据、调用 MCP/API 或发起付费请求。所有命令从项目根目录运行，复用唯一 basetemp：`.pytest_cache\kling-folder-import-naming-task2-20261026`。

### RED / GREEN

1. **说明文本安全忽略、未知文件继续拒绝**：在 `tests/test_importer.py` 增加含 `需求.txt`、`审核标准.txt`、显式角色映射及未知 `notes.txt` 的组合。RED：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k "allowlisted_instruction_text or unknown_nonmedia" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `1 failed, 1 passed, 10 deselected`；失败显示获准说明文本被当作不支持文件。
   GREEN：同命令 → `2 passed, 10 deselected`。只忽略两个确切允许的说明名，未知文本仍拒绝，源内容不变。
2. **按参考组扫描和准备**：加入 SKU 已有两张主图、只准备第二组的测试。RED：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k validates_only_the_selected_group --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `1 failed, 12 deselected`，旧路径扫描全 SKU 后拒绝多主图。
   GREEN（与第 3 项聚焦验证）：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py tests/test_gemini_parity.py -k "validates_only_the_selected_group or paid_gate_checks_selected_group or prepare_uses_only_the_selected_imported_reference_group" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `3 passed, 29 deselected`。
3. **付费前按组筛选并 SHA fail-closed**：测试先改未选组素材应仍可准备/过门禁，再改选中组素材应由准备与付费门禁拒绝。RED：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k paid_gate_checks_selected_group --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `1 failed, 13 deselected`，旧门禁比较整个 SKU。
   GREEN：见第 2 项的三测试聚焦命令，结果 `3 passed, 29 deselected`。清单文件在扫描前后均校验 SHA 和组 ID。
4. **无硬链接回退并发清理不删除外来同名文件**：分别覆盖媒体目标和 `需求.txt` 目标，在排他创建时模拟外部文件抢先创建。RED：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k "fallback_cleanup_preserves_concurrent" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `2 failed, 14 deselected`，旧失败回滚删除了外部文件。
   GREEN：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k "fallback_cleanup_preserves_concurrent or collision_cleanup_preserves_concurrent" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `3 passed, 13 deselected`。只回滚本次排他创建且身份匹配的路径。
5. **连续参考的嵌套语义位置**：新增 `analysis.video_manifest.videos[].semantic_review` 含“单一连续镜头”而不得产生多镜头的回归。RED：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_prompting.py -k nested_continuous_reference --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `1 failed, 25 deselected`，未识别嵌套说明。
   GREEN：同命令 → `1 passed, 25 deselected`。修复只读取正确语义层级；测试使用规范短语。
6. **`.jpg` 扩展名承载 MPO 容器**：生成离线合成 MPO、扩展名 `.jpg` 的真实容器组合，检查扫描/API 准备和源哈希。RED：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_assets.py -k real_mpo_container --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `1 failed, 34 deselected`，旧代码拒绝 `MPO`。
   GREEN：同命令 → `1 passed, 34 deselected`。安全接受 JPEG/MPO；副本保留 MPO 字节与像素，源不改。尚未在线验证可灵服务端对该容器的接收能力。
7. **静态动作图为关联角色且不占生成参考上传数**：加入 YF95452332 形态的五张图组合测试（主图、三张服装图、一张静态动作参考）及动作视频，显式角色映射无须手动改名。RED：
   `.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py -k static_action_reference_is_group_linked --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026` → `1 failed, 16 deselected`，原映射表不识别 `动作参考图`。
   GREEN：同命令 → `1 passed, 16 deselected`。静态图进入组清单并参与 SHA 校验，但不进入限额为 4 的生成图元素。
8. **用户原名文件通过显式角色映射复制导入**：Task 2 首轮已先添加对应 RED/GREEN，本轮没有重复改生产代码；原始证据见上文“角色映射与规范化导入”：RED `tests/test_importer.py -k explicit_offline_role_mapping` 为 `1 failed, 7 deselected`；GREEN `-k "explicit_offline_role_mapping or second_reference_group or import_stages"` 为 `3 passed, 5 deselected`。本轮第 1、7 项又加入了含允许说明文本和静态动作图的非标准源名集成覆盖；复制规范化，不改源。

### 本轮改动文件

- `src/kling_workflow/importer.py`：精确允许两类说明 TXT；扩展静态动作图角色识别；修正排他回退的并发失败清理。
- `src/kling_workflow/assets.py`：可选参考组过滤、MPO 容器识别、静态动作参考独立字段且不进入生成图集合。
- `src/kling_workflow/workflow.py`：按所选组扫描/验证、组 SHA 前后校验，并把所选组规则应用到付费前检查。
- `src/kling_workflow/prompting.py`：识别 `video_manifest.videos[].semantic_review` 中的连续镜头语义。
- `tests/test_importer.py`、`tests/test_assets.py`、`tests/test_prompting.py`：上述合成离线回归。

### 聚焦与全量验证

八项后的聚焦套件：

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_importer.py tests/test_assets.py tests/test_gemini_parity.py tests/test_prompting.py --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026
```

结果：`95 passed, 1 skipped in 22.66s`。跳过项是当前 Windows 无创建符号链接/junction 权限。

冻结实现后的全量命令（明确采集 pytest 子进程码）：

```powershell
& .\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026; $pytestCode=$LASTEXITCODE; Write-Output "PYTEST_EXIT=$pytestCode"; exit $pytestCode
```

pytest 完整摘要：`486 passed, 6 skipped in 234.44s (0:03:54)`；6 个跳过均为 Windows 当前无法创建符号链接/junction/reparse point 的权限限制。没有测试失败摘要。**环境异常**：摘要后解释器以 `-1073741816` 退出（Windows `0xC0000008` invalid-handle 状态），所以全量测试结果内容是全通过，但执行器退出码不为 0；上一轮同样打印 `486 passed, 6 skipped` 后记录普通退出码 `1`。轻量显式角色测试以退出码 `0` 结束。该环境/测试进程尾部退出异常未定位，列为 concern，不将命令宣称为干净退出。

报告追加并校正命令路径后，最终执行 `git diff --check` 退出码 `0`。输出只有既有 LF→CRLF 提示，无空白错误。未解决的外部风险：未联网验证服务端是否接受原样 MPO 容器；真实授权素材仍未读取/导入，真实付费批次须继续等待 Sol 复核和素材预检。未新增网络、凭据、MCP/API 或付费边界调用。

## Sol NO 第二轮修复与退出码隔离

本轮只处理 Sol 指出的连续镜头自然语义误判和全量 pytest 进程异常退出，不扩展生产范围。测试均为本地合成数据，不读取真实源/凭据，不联网、不调用 MCP/API、不付费。复用唯一 basetemp：`.pytest_cache\kling-folder-import-naming-task2-20261026`。

### 连续镜头判断 RED / GREEN

- RED（测试先行）：
  `& .\.venv\Scripts\python.exe -m pytest -q tests/test_prompting.py -k "natural_nested_continuity_synonyms or explicit_real_cut" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026; $pytestCode=$LASTEXITCODE; Write-Output "PYTEST_EXIT=$pytestCode"; exit $pytestCode`
  结果 `4 failed, 26 deselected`、退出 `1`：两种嵌套自然同义表达未阻止多镜头；同时“连续镜头但转身处剪辑”等明确切镜也被原固定短语逻辑误判。
- GREEN：为连续参考 cue 建立稳健语义匹配，并让明确剪辑/切镜词优先否决连续判定；加入两种正例和两种明确切镜反例。
  `& .\.venv\Scripts\python.exe -m pytest -q tests/test_prompting.py -k "natural_nested_continuity_synonyms or explicit_real_cut or nested_continuous_reference" --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026; $pytestCode=$LASTEXITCODE; Write-Output "PYTEST_EXIT=$pytestCode"; exit $pytestCode`
  结果 `5 passed, 25 deselected`、退出 `0`；完整 `tests/test_prompting.py` 为 `30 passed`、退出 `0`。

### OpenCV 伪视频异常退出的最小复现与修复

- 原异常二分：模块集合 A（assets/CLI/client/credentials/parity/importer/local_audit）`255 passed, 4 skipped`、退出 `0`；集合 B 含 workflow 在全通过摘要后复现异常。进一步缩至 `tests/test_workflow.py` 的 `test_gemini_style_generation_publishes_only_to_pending_then_explicitly_approves`：断言均通过后进程退出 `-1073741816`。相同测试用 `-s` 或 `--capture=sys` 均退出 `0`，且 OpenCV 明确输出合成坏 MP4 的 `moov atom not found`。差分表明是 pytest 默认 FD 级捕获与 Windows/OpenCV 原生 stderr 句柄的进程退出冲突，不是业务断言失败。
- 增强该工作流回归：伪视频的审核报告必须 `keyframes=[]`、`keyframes_available=false` 且没有截图文件。实现侧本地抽帧函数已有 `finally` 释放 OpenCV capture；坏/不可读文件失败为无证据，不可伪造关键帧。
- RED（恢复旧 FD 捕获）：
  `& .\.venv\Scripts\python.exe -m pytest -q tests/test_workflow.py -k gemini_style_generation_publishes_only_to_pending_then_explicitly_approves -o addopts=-ra --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026; $pytestCode=$LASTEXITCODE; Write-Output "PYTEST_EXIT=$pytestCode"; exit $pytestCode`
  测试体 `1 passed, 98 deselected`，随后进程 `PYTEST_EXIT=-1073741816`，重现 RED。
- GREEN：将 pytest 默认采集切换为 Python 层 `--capture=sys`（`pyproject.toml`），不抑制或伪造 OpenCV 业务错误。相同命令（不加 `-o` 覆盖）结果 `1 passed, 98 deselected`、`PYTEST_EXIT=0`。完整 `tests/test_workflow.py` 单独进程为 `99 passed in 138.92s`、退出 `0`；伪视频只产生空关键帧证据。
- 真视频回归：真实本地编码 MP4 的 OpenCV 首/中/尾目标帧定位测试 `1 passed`、退出 `0`；`tests/test_local_audit.py` 为 `2 passed`、退出 `0`。视频读取的 finally-release 行为仍在，正常解码路径未改变。

### 三级离线测试、冻结与最终结果

实现冻结后，按快逻辑、结构集成、OpenCV/慢工作流隔离执行；每条命令单独启动 pytest 进程，并复用唯一 basetemp。摘要与进程码均记录如下：

| 层级 | 命令范围 | 结果 | 退出 |
| --- | --- | --- | --- |
| 核心逻辑 | `tests/test_prompting.py tests/test_gemini_parity.py tests/test_task_store.py` | 81 passed | 0 |
| 结构集成 | `tests/test_assets.py tests/test_importer.py tests/test_cli.py tests/test_client.py` | 225 passed, 4 skipped | 0 |
| 视频验证/分析 | `tests/test_validation.py tests/test_video_analysis.py` | 63 passed, 2 skipped | 0 |
| 慢工作流与伪视频 | `tests/test_workflow.py` | 99 passed | 0 |

所有实现改动冻结后仅执行一次最终全量：

```powershell
& .\.venv\Scripts\python.exe -m pytest -q --basetemp=.pytest_cache\kling-folder-import-naming-task2-20261026; $pytestCode=$LASTEXITCODE; Write-Output "PYTEST_EXIT=$pytestCode"; exit $pytestCode
```

结果 `490 passed, 6 skipped in 229.74s`，`PYTEST_EXIT=0`。6 个跳过均为当前 Windows 权限不允许创建符号链接/junction/reparse point。OpenCV 对三个工作流合成伪视频打印 `moov atom not found`，但输出空证据且 pytest 正常退出。随后报告更新后执行 `git diff --check`，退出 `0`；仅有原工作树 LF→CRLF 提示。

### 后续执行效率约定（用户提出的六项）

1. **真实素材预检只读**：在任何真实导入前先记录来源目录/角色/尺寸/哈希等元数据；先确认安全分类，再进入复制导入，不把合成测试结果当真实验收。
2. **三级测试**：快逻辑、结构/CLI 集成、慢视频/工作流分组，分组独立运行并记录各自退出码；冻结后再做一次最终全量。
3. **SHA 缓存**：仅在后续独立优化中评估可安全失效的缓存；本轮没有新增生产 SHA 缓存逻辑。
4. **OpenCV 隔离及释放**：坏输入和慢视频验证单独进程运行，保证 capture/writer 在 `finally` 或等价路径释放；无效媒体只能产出空证据并且不能拖垮主会话。当前本轮按独立 pytest 进程分组验证，生产抽帧函数 finally-release 已保留。
5. **冻结验收顺序**：修复 RED/GREEN → 分组测试 → 冻结实现 → 唯一一次全量 → diff-check/报告；最终全量后不再改生产实现。
6. **三类脱敏夹具**：准备普通标准输入、含说明 TXT/并发冲突等边界输入、损坏/不支持媒体输入；只用脱敏合成内容覆盖流程，不携带真实素材或凭据。

本轮解决了 Sol 指出的两个 Important 阻断；早先全量异常的历史记录仍保留用于审计，但其退出问题已由上述差分验证、配置最小修复和最终全量 `exit 0` 收敛。Task 2 其他历史未解决差异（真实服务端对 MPO 的接受情况、真实素材/付费批次尚未执行、人工语义审核及无真实 MCP 联调）仍按前文保留，不宣称已消除。
