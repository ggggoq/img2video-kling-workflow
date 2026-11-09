# 文件夹导入与命名：最终 Sol 放行门禁

> 历史审查记录（2026-10-26）。本文保留当时的放行证据和旧流程描述；固定 10 秒、旧时长压缩和其他旧假设不再生效。当前要求以 [`docs/当前需求与审查口径.md`](../../当前需求与审查口径.md) 和最终验收报告为准。

日期：2026-10-26  
项目：`F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵`  
**verdict：PASS**  
Critical：0；Important：0。

允许主代理按用户已有批量授权导入并提交三个一次性付费任务。

本结论解除上一轮两个 Important 的代码验收阻断，适用于 Task 2 brief 已明确授权的 JF95496780、YF95452332、YF96400660 第二源组。主代理继续完成正式离线动作语义审核、提示词与 SHA 绑定、一次性创建和待审核交付；已有批量授权无需再逐份请求用户确认。本轮没有创建付费任务。

## 范围与证据来源

已读取最新 Task 2 brief、Task 2 report（含第二轮修复、退出码隔离、六项效率约定）、上一轮 Sol reacceptance、项目 AGENTS、项目内可灵技能及相关 diff。引用报告位置：`docs/superpowers/plans/2026-10-26-kling-folder-import-naming-task-2-report.md:221`、`:234`、`:244`、`:263`；上一轮两个阻断为 `docs/superpowers/plans/2026-10-26-kling-folder-import-naming-sol-reacceptance.md:18`、`:27`。

本轮按 verification-before-completion 与 systematic-debugging 的证据要求执行只读审查；只新增本报告，未修改代码、测试、配置或原始素材。测试合成文件写入本轮专属临时目录。没有联网、读取真实凭据、调用可灵/MCP/API、上传真实素材、复制/导入真实素材、提交或清理工作树。对旧 `02_待审核\YF96400660\v001\YF96400660_v001.mp4` 没有打开、读取、移动、覆盖或删除；仅列出其父目录中 `v001` 的名称以检查版本占用。

## I-1：连续镜头正式保存门禁

实现证据：`src/kling_workflow/prompting.py:43` 定义切镜、连续性和否定语义规则；`:530` 读取嵌套 `video_manifest.videos[].semantic_review`；`:558` 对每项语义先处理明确剪辑/切镜，再判断未被否定的连续镜头。`prompting.py:118` 在生成 Markdown 前拒绝连续参考的多分镜。正式调用为 `src/kling_workflow/workflow.py:401`、`:417`、`:428`、`:441`，不是只在独立渲染器内校验。

本轮使用项目现有纯合成 Gemini 式夹具，在 `.pytest_cache/sol-final-gate-20261026-c41e-formal` 下分别执行 `Workflow.prepare → save_prompt`；完整保留程序生成清单，16 个语义字段显式填写，客户端和凭据存储均为 None。新进程结果：

| 嵌套“镜头连续性与真实切镜”值 | shots | 正式保存结果 |
| --- | --- | --- |
| 连续镜头，全程无切镜 | 两个 5 秒镜头 | 拒绝；没有正式提示词/动作分析 Markdown |
| 全程一镜到底，无真实切镜 | 两个 5 秒镜头 | 拒绝；没有正式提示词/动作分析 Markdown |
| 单一连续镜头，但出现剪辑/切镜 | 两个 5 秒镜头 | 可保存；没有误判为必须单镜头 |
| 全程一镜到底，无真实切镜 | 一个 10 秒镜头 | 可保存；metadata.shots 长度为 1 |

四案全部符合预期，`FORMAL_SAVE_CASES=4 PASS`、`PROBE_EXIT=0`。对应渲染层回归位于 `tests/test_prompting.py:184`、`:212`；聚焦套件同时复跑，未只依赖 Luna 的测试摘要。

## I-2：退出异常的捕获边界与生产读取路径

`pyproject.toml:20` 当前默认值为 `addopts = "-ra --capture=sys"`。这是 pytest 捕获方式的调整，不进入生产生成请求、下载或媒体解码逻辑。没有通过强制成功退出、忽略最终进程码或修改生产成功条件来绕过异常。

历史证据与本轮证据须区分：

- Luna 的最新报告 `task-2-report.md:236` 至 `:242` 记录从全量缩到一个伪视频工作流用例：旧 FD 捕获在 `1 passed` 后以 `-1073741816` 退出，同用例 `-s`/`--capture=sys` 退出 0；坏 MP4 的 OpenCV 原生 stderr 为 `moov atom not found`。冻结后唯一全量记录位于 `task-2-report.md:255` 至 `:261`：`490 passed, 6 skipped`，`PYTEST_EXIT=0`。这些是实施报告中的历史证据，本轮未重跑全量。
- 本轮以两个独立唯一 basetemp 重试旧 FD 捕获：一次禁用缓存插件，一次保留插件并使用独立 cache_dir。均为 `1 passed`、`PYTEST_EXIT=0`，**本轮未复现历史异常**；不能把它写成独立复现成功，也不能仅从 Windows 状态码推断原生故障模块。
- 同一个最小用例使用当前默认 sys 捕获：`1 passed in 3.79s`，保留原生 `moov atom not found` 提示，`PYTEST_EXIT=0`。`tests/test_workflow.py:1184` 至 `:1190` 明确断言坏/伪视频审核 `keyframes=[]`、`keyframes_available=false` 且无截图，未伪造视觉证据。
- 真实编码 MP4 定位测试、完整 video_analysis/validation/local_audit 分组为 `65 passed, 2 skipped`，退出 0。`tests/test_validation.py:146` 覆盖真实 OpenCV 首/中/尾定位；`tests/test_local_audit.py:50` 覆盖本地抽帧。生产抽帧在 `src/kling_workflow/local_audit.py:34` 至 `:67` 用 finally 释放 capture；不可读输入返回空证据。
- 三个真实源视频各用独立 Python 子进程，带 60 秒超时，读取至 EOF、释放 capture，再调用真实本地抽帧函数，仅在内存中产生 5 帧；三个子进程、外层预检进程全部退出 0，stderr 为空。没有把真实文件复制成测试夹具。

判断：历史差分把异常范围定位到 Windows/OpenCV 原生 stderr 与 pytest FD 捕获的交互；本轮没有进一步声称获得原生故障模块或稳定复现。当前默认捕获已避开该交互，伪视频失败为空证据、真实视频解码与抽帧均正常退出，生产入口本身不使用 pytest FD 捕获。上述证据足以将当前门禁中的尾部退出异常可信隔离为测试捕获问题，没有发现需要阻止本批次生产生成的新风险。生产解码子进程化未在本轮实现，不将测试分组误称为生产重构。

## 八项真实批次修复未回归

聚焦四模块由上一轮 95 项增至本轮 `99 passed, 1 skipped`（新增四个连续性参数用例），退出 0；另复跑核心 11 项，退出 0。

| 修复 | 当前实现与 fresh 证据 |
| --- | --- |
| 标准说明 TXT 允许、未知文本拒绝 | `src/kling_workflow/importer.py:753`、`:772`、`:779`；允许说明与未知文件回归通过，真实两组带 TXT 的目录预检通过。 |
| prepare 只选本组，缺 SHA/不符停止 | `src/kling_workflow/workflow.py:174`、`:2179`；`src/kling_workflow/assets.py:149`；两主图 SKU 按组 prepare 回归通过。 |
| 付费前组内图片/静态图/视频 SHA 重验 | `src/kling_workflow/workflow.py:589`、`:1814`、`:1823`；未选组变化不误阻断、选中组 SHA 改变停止的回归通过。 |
| 无硬链接 fallback 并发清理保护 | `src/kling_workflow/importer.py:425`、`:488`、`:510`、`:693`、`:708`；媒体、需求文件、参考组清单抢占回归通过。 |
| 嵌套自然连续性语义 | `src/kling_workflow/prompting.py:530`；本报告 I-1 四案正式保存验证通过。 |
| JPG 扩展名 MPO | `src/kling_workflow/assets.py:522`、`:525`；合成真实 MPO 容器扫描/API 准备回归通过；真实 JF 三张实拍只读确认格式为 MPO。 |
| 静态动作图独立关联 | `src/kling_workflow/assets.py:95`、`:205`；`src/kling_workflow/workflow.py:269`、`:2199`；YF 五图结构回归通过，静态动作图不挤占 1+3 生成图片集合。 |
| 原名显式角色映射复制导入 | `src/kling_workflow/importer.py:46`、`:127`；规范化导入、源不变、同款细节复用、新组和新版本回归通过；真实原名只调用只读识别/建议，未执行导入。 |

核心 11 项继续覆盖完整确认提示词与 SHA 实际 payload、待审核视频替换拒绝、正常待审核发布和显式审核、外部 MCP 假任务落盘、参考视频集合/哈希付费前重验（4 个参数）、防重复创建、扁平历史侧车、v999/v1000 数值版本分配。离线审核仍在 `src/kling_workflow/local_audit.py:168` 写“需要人工复核”。

## 真实三个源目录只读预检

源根目录：`F:\桌面 历史资料\个人资料总\gggpt\项目\01图生视频\01_素材库`。沿用上一轮已逐张视觉确认的角色映射（`sol-reacceptance.md:63` 至 `:90`），本轮重新核对文件名、普通文件条件、图片实际容器/尺寸、逻辑 SKU、建议名和视频可读性；不把文件名规则重新当作视觉识别。

| 源文件夹 | 文件与图片技术预检 | 完整解码/真实抽帧 | 当前预计落点 |
| --- | --- | --- | --- |
| `JF95496780` | 7 文件：4 图、1 MP4、2 标准 TXT；主图 PNG 2448×3264，三实拍 MPO 6240×4160 | 450/450 帧，30 FPS，15.0 秒，720×960；内存抽帧 5；子进程退出 0 | 逻辑 SKU 自身；`group-0001`；`v001` |
| `YF95452332` | 6 文件：5 图、1 MP4；主图及静态动作图 PNG 2448×3264，三细节 JPEG；4 张生成图 + 1 张独立静态动作图 | 450/450 帧，30 FPS，15.0 秒，720×960；内存抽帧 5；子进程退出 0 | 逻辑 SKU 自身；`group-0001`；`v001` |
| `YF96400660 2` | 7 文件：4 图、1 MP4、2 标准 TXT；主图 PNG 1792×2400，三细节 JPEG；与第一源组三细节 SHA 相同 | 450/450 帧，30 FPS，15.0 秒，720×1280；内存抽帧 5；子进程退出 0 | 逻辑 SKU `YF96400660`；业务第二组，新制 `group-0001`；输出 `v002` |

三个目录共 20 个文件，预检前后逐文件 SHA-256、大小、mtime_ns 完全一致；13 张图片只读解码，未写回。当前 20 文件元数据/哈希清单的聚合 SHA 为 `8d88b3c4d065f0213ff1e8353be263db4033c07a5ac3a0d981e2baa82388657d`。三视频 SHA 与上一轮报告一致：

- JF95496780：`c46b85748b0826fc11cca6bee02d1ebce8a4d2f6d04e72f572e0d25438ed5654`。
- YF95452332：`488bd89de9b4f0407db1803d90db7f6590d2047e5bf9ae817370984ad326c1dc`。
- YF96400660 第二源组：`7864bec2ee913f524ef05bcd6483752893282b8529defd1eef77605eb5cfd62f`。

YF 第一/第二源组三细节仍相同并与上轮记录一致：正面 `e910cd108bfddefb3bae06c59c5cf194d38c7835590a04e06a07de6a6ad5fed3`；背面 `aa8fb16deea7e42d70d28b80d1a5752be8d026e815a0c4cc33514ce2d8b9088b`；面料 `7784926ebd6101b2b1993c784a6cac58a56243df22f68f4dea246cb647ab4b29`。

当前 02 项目的正式 `01_素材库` 不存在，三个 SKU 的新制 group 清单均未建立；所以业务第二源组首次导入的清单号为 `group-0001`，不能虚报为 group-0002 或已复用旧式素材。`src/kling_workflow/importer.py:669` 按实际清单编号；`:476` 记录 source_folder。只列目录名确认 `02_待审核\YF96400660` 已有 `v001`；`src/kling_workflow/task_store.py:99` 至 `:130` 把旧式目录占用计入数值版本，故当前必须新分配 v002。正式导入时仍由排他分配器复核最新占用，绝不覆盖旧 v001。

## 本轮 fresh 命令与退出摘要

均从项目根目录执行。pytest 基础命令为 `& .\.venv\Scripts\python.exe -B -X faulthandler -m pytest -q`，每条命令后立即采集 `$LASTEXITCODE` 并打印 `PYTEST_EXIT`；未忽略非零退出。所有 basetemp 使用本轮独立名称，未复用/删除 Luna 或上一轮 Sol 的临时目录。

| 检查/命令范围 | basetemp 后缀（前缀 `.pytest_cache/sol-final-gate-20261026-c41e-`） | 摘要与进程码 |
| --- | --- | --- |
| 最小 workflow 用例，`-o 'addopts=-ra --capture=fd' -p no:cacheprovider` | `fd` | 1 passed，2.58 秒；0 |
| 同最小 workflow，`-k gemini_style_generation_publishes_only_to_pending_then_explicitly_approves -o addopts=-ra`；独立 cache_dir | `fd-exact` | 1 passed, 98 deselected，2.67 秒；0；本次省去 `-X faulthandler` |
| 同一个最小 workflow，项目默认 sys，`-p no:cacheprovider` | `sys` | 1 passed，3.79 秒；0；坏视频原生提示保留 |
| `tests/test_importer.py tests/test_assets.py tests/test_gemini_parity.py tests/test_prompting.py -p no:cacheprovider` | `focus` | 99 passed, 1 skipped，24.77 秒；0 |
| `tests/test_video_analysis.py tests/test_validation.py tests/test_local_audit.py -p no:cacheprovider` | `video` | 65 passed, 2 skipped，5.76 秒；0 |
| 上述八个 nodeid/参数化组成的核心 11 项，`-p no:cacheprovider` | `core` | 11 passed，14.25 秒；0 |
| 内存脚本复用 Gemini 合成夹具，正式 prepare/save_prompt 四案 | `formal` | 4/4 符合预期；PROBE_EXIT=0 |
| 内存只读预检脚本；每真实视频 `subprocess.run(..., timeout=60)` 完整解码及内存抽帧 | 无落盘衍生文件 | 三子进程 0，外层 PREFLIGHT_EXIT=0；20 源文件前后一致 |

三项跳过均为当前 Windows 无符号链接/junction/reparse point 创建权限。表内存在重复用例，不相加宣称独立测试总数。本轮遵循最终门禁不复跑全量的要求；冻结后 `490 passed, 6 skipped / exit 0` 明确作为 Luna 报告证据引用。

两次诊断命令准备问题也保留说明：第一次选用不存在父目录的嵌套 basetemp，在测试 setup 前退出 1；已换为上述独立平级 basetemp。首次内存正式保存脚本使用沙箱系统 TEMP 子目录时遭写权限拒绝，未到达保存判定；已改为本项目独立合成临时目录，四案退出 0。这两项不是测试业务失败，也未拿它们替代正式结果。

## 六项效率建议：立即采用与独立优化边界

六项已写入 `task-2-report.md:263` 至 `:270`；本最终报告将其作为后续执行流程继续采用，不在门禁期扩展代码范围。

| 建议 | 本批次处理 |
| --- | --- |
| 真实素材先只读预检 | **立即采用**；本轮已完成三源技术预检，正式导入前再核对源 SHA、角色和占用，变化即停止。 |
| 三级测试 | **立即采用**快逻辑 → 结构/批次集成 → 慢视频/工作流；分组新进程，记录摘要与实际退出码。 |
| 视频 SHA-256 分析缓存 | **生成后独立优化**；需定义采样/分析版本、参数失效、缓存完整性与源 SHA 重验，不在最终门禁期追加实现，也不宣称已节省解码。 |
| 慢视频独立分组/每视频独立子进程 | **立即采用诊断与验收方式**；本轮三真实视频已独立进程验证。生产子进程改造另行评估，不把测试分组等同已经改造生产。 |
| 冻结后唯一最终验收 | **立即采用并维持冻结**；本轮只核验两 Important 和既有门禁，没有追加功能，没有再跑全量。 |
| 三类脱敏夹具 | **立即以现有合成测试组合执行**：普通款号；同款第二组/相同细节复用/新版本；MPO+静态动作图+标准 TXT/未知 TXT 拒绝及并发边界。固定夹具封装可独立整理，不引入真实内容。 |

## 主代理生成前清单

1. 按 brief 已有授权只处理上述三个源文件夹。以本报告/上一轮已确认的显式角色映射调用正式导入入口；不改源名，不混入旧组动作。源变化或角色未知时停止该款。
2. 正式导入后核对 source_folder、逻辑 SKU、reference group、全部源/目标 SHA、版本占用；JF/YF954 当前预计 v001，YF964 必须 v002 或更高新版本。旧付费 v001 完整保留。
3. 对每段参考生成的全部 0.25 秒高密度证据逐张查看，填写完整 16 字段；真实预检的 450 帧可读性与本轮 5 帧内存抽取不是完整动作语义审核。15.0 秒按顺序映射至不超过 10 秒，保留可见动作；连续参考只保存一个 shot，真实切镜须有证据。
4. 保存并核对最终完整提示词、款号、版本、比例、时长和 SHA；将这份正文/SHA 绑定到一次性付费任务。已有批量授权允许继续，无需额外逐份用户确认。创建只执行一次；返回不明保留记录，不能自动重试创建或换渠道重复付费。
5. 生成后下载并做真实技术校验、动作联系表与动作/服装核对；只进入 `02_待审核\SKU\vNNN.mp4`，保留历史记录与离线审核产物，`audit_status` 仍为需要人工复核。用户明确审核通过前不写入正式审核通过目录。

未做线上 MPO/账户/MCP 服务实证的外部差异仍按 Task 2 报告披露；它们没有被本地测试冒充为线上成功。代码冻结继续保持，SHA 缓存等非关键优化移至本批次之后。

## 最终差异检查

`git diff --check`：退出码 0，无 whitespace 错误；仅有既有 LF→CRLF 提示。本轮只新增本报告，未改变任何实现或真实素材。最终结论为 **PASS**。
