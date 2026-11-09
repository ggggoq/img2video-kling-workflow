# Omni 项目直连接入说明

本入口独立于可灵与 Seedance 工作流。它复用已安装的 `aimaxhug-generation/scripts/omni_video.py` 请求构造/响应解析器、`AimaxhugClient(api_key=...)` 和 Windows 凭据库；本地 manifest、任务记录和处理日志均不保存 API Key、提示词正文、图片 Base64 或结果下载 URL。

项目虚拟环境需按 `requirements.lock.txt` 安装，其中 `requests==2.34.2` 是真实 Aimaxhug HTTP 客户端的运行依赖。真实客户端依赖缺失时会在读取凭据前拒绝联网操作。导入已安装 Omni 模块时会暂时禁用其 dotenv 自动加载，并恢复原环境状态；显式内存注入 API Key 不读取 `.env`。

## 输入 manifest

所有路径相对项目根目录，manifest 本身、提示词和图片必须是项目内的普通文件。每个款号/版本只允许一次创建尝试。提示词 SHA-256 必须与 Sol 对同一版本提示词的审核记录一致。

```json
{
  "schema_version": 1,
  "sku": "KF0001",
  "version": "v001",
  "model": "omni-fast-no-water",
  "prompt_file": "04_历史版本/KF0001/v001/提示词.txt",
  "prompt_review": {
    "reviewer": "Sol",
    "decision": "approved",
    "sha256": "将提示词UTF-8原文的SHA-256填入此处"
  },
  "images": {
    "model_image": "01_素材库/KF0001/模特图.png",
    "reverse_flat": "01_素材库/KF0001/反面平铺.png",
    "action_storyboard": "01_素材库/KF0001/动作分镜.jpg"
  }
}
```

`images` 只接受三个固定角色：模特图、反面平铺、动作分镜。请求中模特图放入 `image_url`，反面平铺和动作分镜按此顺序放入 `images`；不接受正面平铺、面料图、源动作视频或额外图片。当前输入职责按 [Omni 飞书图片职责规则](Omni飞书图片职责规则.md) 执行。

## 项目入口

```powershell
# 纯本地校验：提示词审核绑定、三图角色、文件和请求约束
& '.\04系统配置\运行可灵工作流.ps1' -Command Omni离线预检 -ManifestPath '相对项目根目录的manifest.json'

# 唯一只读联网操作：GET https://apis.aimaxhug.cloud/v1/videos/models，不上传素材、不创建视频
& '.\04系统配置\运行可灵工作流.ps1' -Command Omni只读检查 -OmniModel omni-fast-no-water

# 只有另有当次明确付费提交授权后，才可调用以下命令
& '.\04系统配置\运行可灵工作流.ps1' -Command Omni提交 -ManifestPath '相对项目根目录的manifest.json' -ConfirmPaidRequest

# 只查询 .omni_bridge 本地记录中的已有任务号
& '.\04系统配置\运行可灵工作流.ps1' -Command Omni继续查询 -Sku KF0001 -Version v001
```

`Omni设置凭据` 在凭据状态为 `ABSENT` 时才打开可取消、字符遮蔽的输入窗口，并通过现有事务写入 Windows 凭据库；`PRESENT` 时只返回状态。输入内容不会回显到控制台或日志。

## 状态和失败处理

- 同款号和版本先取得独占提交锁；锁内检查主记录、正式任务回执、恢复暂存回执，任何一项存在均禁止再次提交并要求人工核对。锁覆盖创建请求与任务号持久化；意外退出遗留锁时不自动删锁重试。
- 创建前，`.omni_bridge/tasks/<SKU>/<版本>.json` 先持久化为 `creation_unknown`。唯一一次 POST 后，如果没有有效 `task_id`，记录保持未知并锁住该版本；禁止自动重试或推断扣费状态。
- 收到任务号后先以不覆盖的原子方式保存 `<版本>.task.json` 回执，再更新主记录并开始 GET。若主记录替换失败，`Omni继续查询` 可从该回执或其已 fsync 的暂存文件恢复任务号；不能恢复时仍禁止重试。
- 请求提示词在已安装 builder 处理后恢复为审核通过的 UTF-8 原文，并再次核对 SHA-256；首尾空白和换行也属于审核字节。
- 已知任务返回完成结果时，下载地址仅保存在内存。候选文件在进入 `02_待审核` 前须完整顺序解码所有视频帧，并实测为 9:16、10.000 秒；文件先复制到审核目录内的暂存文件，再原子发布到唯一文件名，不覆盖已有内容。输出状态始终是“待人工审核”。
- 每个离线预检、只读检查、提交拒绝、提交和续查均写独立安全日志。付费创建状态从 `not_observed` 更新为 `creation_unknown` 或 `task_known`；提示词文本/SHA、凭据、Base64、响应体和媒体 URL 不写入日志。

## 当前核验边界

已安装的 Omni 脚本明确给出创建与任务查询路径，但它的 `list-models` 是本地列表。只读检查调用程序 API host `https://apis.aimaxhug.cloud/v1/videos/models`，不使用网页控制台 host `api.aimaxhug.cloud`，也不使用共享客户端的上传服务相对路径默认值。公开 OpenAPI 中的该 operation 描述为 Seedance 模型列表，因此只读检查仅报告该端点的 HTTP 访问状态以及响应是否列出了请求模型；这不证明 Omni 生成、图片上传、成片字段或下载合同。未出现明确 Omni 模型时状态为 `not_established`。本集成的离线契约测试不代表真实服务端合同已经核验。

2026-11-04主管已独立验收本地接入修复，42项测试及额外重复提交/安全参数检查通过；使用已有Windows安全凭据的真实只读模型查询返回HTTP200，明确列出`omni-fast-v2v-no-water`。没有执行凭据窗口、图片上传或视频创建；首次真实生成、下载及成片效果仍未验证。详见`06_处理日志/2026-11-04_Omni主管复验/主管复验.md`。

## 已登记的供应商错误样例

供应商后台排错入口见 [Omni供应商后台与排错入口](Omni供应商后台与排错入口.md)。用户提供的截图记录过 `task_sBXErGPX2T0TpEdvdpRDKRUWrz6qXmFl` 的 `Reference upload failed: image reference 3 (reference): context deadline exceeded`。这仅能说明第三个图片引用处理超时；完整错误详情、精确计费、服务端阶段和引用对应关系尚未核实。不要与旧任务 `task_WJW2A88FViSX1iulHaTlvhe5pyYkR7TX` 混用。

排错网页为 `api.aimaxhug.cloud`；程序创建和查询 API 仍按各自已确认的 API 合同主机配置，不从网页地址推导或替换 API host。控制台 `Request ID` 与视频 `task_id` 是不同标识，必须展开同一完整 `task_id` 的记录后再报告错误和费用。现有登录会话之外不得尝试登录或读取凭据；后台排错为只读操作，不代表允许再次生成或上传。
