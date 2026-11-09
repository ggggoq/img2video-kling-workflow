# Aimaxhug Seedance 接入说明

更新时间：2026-11-02。当前阶段：**本地接口适配、入口切换和安全串行批量提交已实现；真实上传合同已验证。视频创建成功响应、下载字段和无水印合同尚未验证，因此允许在用户明确授权后逐组提交，但完成结果仍不得自动交付。**

## 已确认的接口

- 创建：`POST https://apis.aimaxhug.cloud/v1/videos`，Bearer 认证，JSON 请求。
- 官方 `https://apis.aimaxhug.cloud/openapi.json`（2026-10-31 核对）公开了视频创建与查询路径，并把鉴权参数列为 `authorization` 请求头；其中没有 `/api/v2/upload/file`。OpenAPI 中的 `X-API-Key` 只出现在 `/social/{fox_path}`，不能用于推断视频上传认证。
- 官网当前列出的模型白名单及分辨率：`Seedance-2.0-mini`（480p/720p）、`Seedance-2.0-fast`（480p/720p）、`Seedance-2.0-pro`（480p/720p/1080p/4k）、`Seedance-2.5`（480p/720p），以及 channel2 的 `seedance-mini-2`（480p/720p）、`seedance-fast-2`（480p/720p）、`seedance2-0-pro-2`（480p/720p/1080p）。当前项目明确选择 `Seedance-2.0-pro`、`720p`，不是 `seedance2-0-pro-2`。
- 创建任务读取 `task_id`，兼容 `id`；两者同时出现而不一致时不猜测、不重提。
- 查询：`GET /v1/videos/{model}/{task_id}`。当前标准模型文档使用 `queued`、`processing`、`SUCCESS`、`failed`/`FAILED`，完成示例字段为 `video_url`；内部将 `SUCCESS` 映射为 succeed。channel2 模型独立兼容用户确认的 `submitted`、`processing`、`completed`、`failed`，将 `completed` 映射为 succeed。两套状态不能交叉猜测。
- 查询间隔固定 10 秒；超时保留编号供续查。创建请求没有自动重试。
- 当前 `Seedance-2.0-pro` 标准通道请求使用 `image_url`、`reference_image_urls`、`reference_videos`、`reference_audios`，提示词引用采用 `@imageN`、`@videoN`。channel2 才使用 `images`、`referenceVideos`、`referenceAudios`；未知字段拒绝发送。
- API 能力范围不等于本项目业务要求。本项目固定 9:16、720p，创建载荷必须显式发送两项。
- 仅 Aimaxhug Seedance 在离线分析和提示词生成前，把非整数动作参考视频尾部裁到 `floor(source_seconds)`；目标必须为 4–15 秒。原文件保留，派生视频不改速并重新分析，分镜、提示词、上传文件和请求 `duration` 必须绑定同一个派生文件。其他模型不使用此规则。

## 现有入口

保留脚本名称和目录结构。先运行不联网的配置检查：

```powershell
$ProjectRoot = 'F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵'
& "$ProjectRoot\04系统配置\运行可灵工作流.ps1" -Command 检查接口
```

配置为 `04系统配置/视频接口.json`，只允许供应商、模型、分辨率、比例及轮询间隔，不允许凭据或素材 URL。配置缺失时仍使用 Aimaxhug 安全默认值，绝不恢复旧可灵付费入口。`检查接口` 分别报告 `ready_for_batch_submission=true` 与 `ready_for_delivery=false`；`ready_for_generation=false` 继续表示端到端生成交付尚未完成，不能把“可提交”误报为“可交付”。

分析、参考组选择、提示词保存/审核、本地校验、审核通过和拒绝归档仍复用原流程。`SeedanceWorkflow` 当前业务范围支持每组 1–9 张图片、1–3 个实际动作/场景参考视频，包含场景图及动作参考图；审核前固定数组顺序、角色、素材指纹、模型及完整提示词 SHA。当前标准通道把主参考图放入 `image_url`、其余图片放入 `reference_image_urls`，上传后的视频地址放入 `reference_videos`。创建只调用一次。批量模式在每组 `task_id` 原子落盘后立即进入下一组，不等待上一组成片；历史 channel2 合成诊断曾在创建 POST 返回 HTTP 502 且无任务编号，该记录继续锁定为 `creation_unknown`，不自动回退或重提。

`检查凭据`、`设置凭据` 指向独立的 Windows 凭据服务 `Aimaxhug视频生成`；原可灵凭据不迁移、不覆盖。凭据仅由用户在自己的可见终端隐藏输入，不放入配置、命令参数或聊天。首次窗口因 Windows PowerShell 5.1 读取无 BOM 中文脚本失败而未执行保存；脚本已补 UTF-8 BOM，并通过只读命令验证。用户重新隐藏输入后，状态已确认 PRESENT，没有观察或代填密钥。

当前没有供应商提供的独立只读连接检查路径，`检查连接` 将明确说明缺失，不能通过生成测试连通性。

## 安全串行批量提交

- 这里的“批量”是本地队列按编号参考组升序逐组调用单任务创建接口，不是假设供应商存在单次多任务批量 API。
- `开始生成 + 款号` 仍须先对全部候选组完成深度离线预检和 Seedance 专用整数秒派生；审核记录、提示词及 SHA、图片派生文件、视频派生文件及双重指纹、模型绑定、4–15 秒整数时长和最终本地载荷必须全部通过，任一组失败时整批在读取凭据前停止。每组真正提交前在锁内再次检查关键证据。
- 编号参考组只能走 `batch-generate`，不能用旧单条 `generate` 绕过顺序。顺序以当前款号直接子文件夹的数字为准，不以 `group_id` 创建先后猜测；指定 `--number` 也必须核对所有更小编号组。
- 每次创建在款号级跨进程锁内执行。该款任意参考组只要存在无安全任务编号的 `upload_unknown` 或 `creation_unknown`，整款全部新建任务冻结；同一参考组存在未结束任务时也禁止新版本 POST。并发进程和程序重启后同样按磁盘记录拦截。
- 每组上传后只调用一次创建 POST。只有返回并成功持久化安全 `task_id`，该组才计入已提交并允许继续下一组。
- 任务编号记录使用原子替换；Windows 使用写穿透替换，POSIX 同步文件和父目录，并在继续下一组前从磁盘回读核对。
- HTTP 502、超时、响应无编号、编号无效或编号落盘失败时，当前组保持 `creation_unknown` 或相应未知状态，命令以失败退出并输出已经安全登记的前序任务；后续组不再提交。
- `继续查询 + 款号` 枚举该款号全部已登记 Aimaxhug `task_id`，逐个执行只读 GET。缺少编号的未知任务只进入阻断摘要，不会触发创建，也不会阻止查询其他已知编号。
- 查询仍按每个任务 10 秒间隔及原超时策略运行。当前标准通道远端 `SUCCESS`（channel2 为 `completed`）但下载字段或无水印证明未验证时记录 `seedance_result_contract_pending`，继续检查其他任务，不写入 `02_待审核`。

## 任务归属与恢复

- 旧可灵任务和 `creation_unknown` 记录保持原样，不批量迁移、不重提。
- 原生 Aimaxhug 续查要求任务元数据明确包含 `generation_provider=aimaxhug`、原始 `generation_model` 和安全 `video_task_id`。每条任务按自身保存的模型查询；即使之后切换默认模型，也不能据当前配置猜测或拒绝旧任务模型。
- 前序组只有同时满足原生 Aimaxhug Seedance 来源、保存模型位于项目白名单、安全任务编号、没有 `external_provider`/`video_external_id` 时，才能解锁下一组。Aimaxhug 模式拒绝旧 `register-external-task` 登记入口，外部或旧可灵编号不能冒充 Seedance 前序任务。
- 所有任务按自身保存的模型拼接查询路径；支持某模型名称不代表已连通服务端或已验证生成质量。
- 没有公开 external_task_id 查询合同，禁止把本地外部业务编号当远程任务编号。
- 新任务持久化、完整角色到图片/视频数组的构建、审核前的新平台引用映射，以及单次创建的协调路径已由离线测试覆盖。上传结果不明、创建结果不明及编号落盘失败不会触发重提；编号已保存而后续元数据写入失败时，可按原编号续查。
- 新平台提示词必须在新版本中形成并重新审核，不能把历史 Kling 提示词在付费提交时临时替换。模型切换也不能复用另一模型已确认的提示词 SHA。
- 实际上传及 `data.tmp_url/name/type/size` 包装已验证；安全串行创建只允许通过项目的审核与任务持久化入口。视频创建成功字段映射及下载交付仍需合同验证后开放；不得直接调用底层客户端绕过本项目闸门。
- 适配器内为离线测试准备了保守的完成结果兼容解析。这些候选字段**不是已证实的平台字段**；工作流在 completed 时只记录远端状态，继续阻断下载和交付，不写无水印证明。

## 用户最新补充与待实测项

1. 标准通道官方示例给出 `SUCCESS` 和 `video_url`，channel2 的 `data.status=completed` 来自用户确认；当前 `Seedance-2.0-pro` 的真实完整成功 JSON、视频下载有效性与无水印证明仍待实际响应验证。
2. 本地 MP4 上传地址已确认：`https://base-api.aimaxhug.com/api/v2/upload/file`，共用视频生成凭据。官网链接的官方示例仓库（`github.com/3334004690/skill`，2026-10-31 核对）包含完整 `shared_client.py`：使用 `Authorization: Bearer <API_KEY>`、multipart 字段 `file`，要求 HTTP 200 且响应 `status=200`，再读取 `data.tmp_url/name/type/size`。更换凭据后的第三次合成上传返回 HTTP 200，响应形状与该包装一致，已取得临时地址；上传合同与当前凭据的上传权限已验证。该仓库元数据另列 `base-api-2.aimaxhug.com`，实际上传代码和本次成功请求均使用 `base-api.aimaxhug.com`。
3. 用户确认没有音频控制参数。请求不发送 `enable_audio`、`keepOriginalSound`；原音/指定纯音乐只能在审核提示词提出，成片效果须实际验证，不得据此删除原音或音乐质量要求。
4. 历史 channel2 2.5 兼容信息保留为旧通道记录；当前项目使用标准模型 `Seedance-2.0-pro`，不据此混用 channel2 字段。

历史 channel2 测试曾获用户明确授权。诊断入口 `python -m kling_workflow.seedance_probe --confirm-paid-test` 当时只允许一次 4 秒合成素材测试；已有任务编号后只查该 task_id，不重新提交。输出在 `.review-seedance-20261031/live-probe`，不进入商品输出目录。前两次真实上传均返回 HTTP 401，没有发送生成 POST。用户第三次隐藏输入凭据并明确要求重试后，`retry-2` 合成上传返回 HTTP 200，随后向 `/v1/videos` 发送了唯一一次生成 POST；该创建请求返回 HTTP 502，响应只有 `error.message/type` 形状，没有 `task_id`。状态已锁定为 `creation_unknown / generation_attempts=1 / upload_verified=true`，禁止再次提交。该历史授权和结果不构成当前标准模型的新付费授权或成功证明。

2026-11-02 只读复核（无生成、无费用）：分别请求 `GET /v1/videos/{model}/probe_nonexistent_task`，`seedance2-0-pro-2` 与 `seedance2-5-pro-2` 均返回 **HTTP 502**，响应体同样是 `error.message/error.type` 形状；同一时段 `GET /v1/models` 与 `GET /v1/videos/seedance2-0-pro-2` 返回 **404 + `detail`**，说明网关正常在路由、只是视频路由的上游模型通道报错。因此 `retry-2` 的创建 502 与本地请求体、字段名、认证头无关，属于平台侧上游故障。该通道异常期不做创建重试，避免在服务端行为不明时重复扣费。

用户提供的 `ai_image.py` 是图片调用示例：生成路径为 `/api/v1/imageToImage`，上传相对路径为 `/api/v2/upload/file`。附件本身缺少 `shared/client.py`、`shared/download.py`、`shared/markers.py`；官网链接的官方仓库现已补足这些依赖并确认上传线格式，但仍没有改变 Seedance 视频创建/查询合同。附件中打印素材临时地址、模拟进度和自动二次上传的行为没有移入本项目。

## 保留的业务要求与历史差异

- 原图、参考视频、历史结果和已有未提交修改保留；每组独立版本，完成视频进入待审核，只有用户明确审核通过后归档。
- 动作参考必须实际输入生成接口，不能退化成只传图片或纯文字模仿。
- 提示词全文和 SHA 绑定、服装/物品连续性、Sol 审核、音频/水印/视觉复审维持现有规则。
- 当前唯一新增的时长例外是用户明确授权的 Aimaxhug Seedance 尾部向下取整裁剪；它不扩大到可灵或其他模型。音频强度及连续性门槛中的旧供应商专用参数仍不能直接套用到 Seedance。
- 旧自动校验仅证明它覆盖的项目，不能据旧测试通过推定所有视频规则都已实现。真实生成后还需核对实际 9:16、720p、整数时长、可听音频及完整视觉复审。

验证结果见 [本地接入检查记录](superpowers/plans/2026-10-31-seedance-local-validation.md)；本说明不包含任何真实凭据、素材地址或远程生成结果。该记录不代表整项迁移完成。
