# v018 同一任务查询 HTTP 402 记录

- SKU/组别/版本：JF96463785 / 第3组 / v018
- task_id：`task_kXL7R3JnDJ2UCDHEkzvESmnOd5vWZ06q`
- 创建：POST 已返回 HTTP 200、`state=task_known`；本地 `generation_attempts=1`。
- 首次状态查询曾返回 HTTP 200、`remote_status=in_progress`。之后同 ID 查询两次均返回 HTTP 402、`state=http_error`：2026-11-05 14:23:49.344165 UTC 和 2026-11-05 14:29:49.610214 UTC（第二次为按主管指示执行的唯一复查）。
- 失败请求：GET `/v1/videos/minimax-h3-pro-768p/task_kXL7R3JnDJ2UCDHEkzvESmnOd5vWZ06q`。这是从客户端 `API_BASE + VIDEO_ROUTE/{model}/{task_id}` 路由核对得到的 path-only；本记录不含鉴权头或完整 URL。
- 安全日志：`06_处理日志/20261105T142349.343166Z-minimax-resume-23457b6b8e8b.jsonl` 与 `06_处理日志/20261105T142946.713567Z-minimax-resume-ac1c57ae0294.jsonl` 仅保存命令状态和时间，没有保存响应体、供应商错误 message 或 request_id。wrapper 输出仅提供 HTTP 402 / `http_error`；request_id 未记录，不能补造。
- 任务记录仍为 `state=processing`、最后已知 `remote_status=in_progress`、`last_query_http_status=402`、`last_query_state=http_error`、`candidate_path=null`。这表示状态查询失败，不等同于供应商生成失败；目前没有候选文件。
- 用户操作判断：现有证据没有明确要求充值、换账号或做其他账户操作，也不足以确认需要用户操作；费用/扣款状态未证实。本记录不推断余额不足。
- 后续：不再重复查询，不再次 POST，不创建替代任务，不更改账号、模型或共享配置。等待供应商/账户侧可核实的原因或后续明确指示。


## 一次性诊断 GET 响应（2026-11-05）

按主管授权，用原 `MiniMaxClient.get_task` 对同一 task_id 再做一次 GET；未改客户端源码、凭据或共享配置。该路径与本地客户端契约 `/v1/videos/{model}/{task_id}` 一致；此前同一路径曾返回 HTTP 200 / `in_progress`，因此现有证据不指向路由不匹配。

- 请求时间：2026-11-05 22:37:58.269 Asia/Shanghai（2026-11-05T14:37:58.269Z）；响应时间：22:37:59.587 Asia/Shanghai。
- 接口：`GET /v1/videos/minimax-h3-pro-768p/task_kXL7R3JnDJ2UCDHEkzvESmnOd5vWZ06q`
- HTTP 状态：`402`；响应格式：JSON；供应商 error.code：未返回。
- 供应商 error.message：`余额不足，当前剩余 ¥0.85，最低需要 ¥1.0`
- request_id：`ab874be8cdbf40e2a0cf112fc5645b18`
- 仅保存了上述白名单字段、内容类型和时间；未保存原始响应体、鉴权头、cookie或签名链接。白名单记录：`v018_query_diagnostic_2026-11-05.json`；安全日志：`06_处理日志/20261105T143758269Z-minimax-diagnostic-get-v018.jsonl`。

这次明确的用户/账户操作需求是：若要继续查询/下载，需由有权限的账户持有人先确认并将供应商可用余额补至至少 ¥1.00（当前提示至少差 ¥0.15）。我没有充值或更改账户。该错误只说明本次查询被余额门槛拒绝；不能由此判断生成失败、远端任务最终状态或费用/扣款明细。当前仍没有候选文件；停止后续 GET/POST，等待账户侧处理后再决定是否继续同一 task_id。
## MiniMax 素材规格与 v018 实际请求复核

核查对象是 `.minimax_bridge/tasks/JF96463785/v018.json` 对应的已提交 POST；根据该任务的 manifest、审批快照和回执重建 JSON，再用回执保存的请求体 SHA-256 比对，结果一致。未用另一份预览代替实际提交体；没有改动或重发素材。

| 槽位 | 实际文件格式与像素 | 原文件字节 | Base64 字符 | 输入宽高比（宽/高） |
|---|---:|---:|---:|---:|
| model_image | JPEG，1792×2400 | 778,542 | 1,038,056 | 0.7467 |
| reverse_worn | JPEG，1792×2390 | 1,097,291 | 1,463,056 | 0.7498 |
| front_flat | JPEG，1200×1200 | 325,186 | 433,584 | 1.0000 |
| action_storyboard | JPEG，2680×3372 | 1,813,822 | 2,418,432 | 0.7948 |

原图合计 4,014,841 字节；Base64 内容合计 5,353,128 字符。包含 data URI、JSON 字段和提示词的完整 JSON 请求体为 5,361,087 字节（5.11 MiB；不含 HTTP 头/TLS 封装）。请求体仅有 `model`、`prompt`、`duration`、`ratio`、`referenceImages` 五个字段，`referenceImages` 为上述四张；无第5张、`reverse_flat` 平铺反面、视频或额外媒体字段。该复算 SHA 与 v018 审批、任务及回执记录一致。

v017 与 v018 的四张图逐槽位 SHA-256 完全相同，素材没有新增或替换。v017 有生成候选，但其本地技术验收记录为未通过；这不改变“四图指纹一致”的比较结论。

### 当前供应商公开规格

Aimaxhug 官方 [MiniMax H3 文档](https://docs.aimaxhug.cloud/js/data/minimax.js)说明 `referenceImages` 最多 5 张，支持公网 URL 或 Base64；官方[视频模型配置](https://apis.aimaxhug.cloud/v1/videos/models)对 `minimax-h3-pro-768p` 列出 `max_images=5`，并列出生成输出比例。官方文档允许最多5张；项目当前对 Pro 768p 的操作规则收敛为4张，依据是历史五图请求曾遇502/504，但这些状态码本身不能证明图片数量是唯一原因。v018的4张符合该项目操作规则。官方文档未明确参考图每边像素限制、输入图宽高比、可接受文件格式清单、单图字节上限或整请求体字节上限。模型配置中的比例是输出比例，不应当作参考图比例限制。项目桥接器当前的本地格式支持为静态 JPEG/PNG/WEBP；本次四图均为 JPEG。代码中 256–5760 像素校验只针对 `minimax-h3-2k`，依据该模型的历史供应商错误；不能把它说成 Pro 768p 的官方文档约束。既往约 6 MB 的成败记录是经验数据，不是已证实的官方硬上限。

### 402 所处阶段

v018 创建 POST 曾返回 HTTP 200 并取得 task_id；本次 HTTP 402 来自其后的状态 GET。GET 请求按现有客户端构造为模型/task_id 路径，不带参考图或图片请求体。供应商直接返回的是余额门槛错误，不是 `content[3].image_url` 图片尺寸错误；因此这次 402 不能归因于素材数量或体积，也不能据此证明异步生成已通过所有上游素材校验或已经成功。现阶段证据仅证明该次状态查询被余额门槛拒绝。
