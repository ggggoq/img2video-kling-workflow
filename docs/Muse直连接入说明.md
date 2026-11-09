# Muse Video Pro 项目接入说明

## 能力状态

- 供应商公开目录在 2026-11-04 列出 `muse-video-pro`，列出的时长为 5、8、10、20、30、40、50、60 秒。目录来自公开 GET，不要求密钥；“模型已列出”不表示当前账号凭据有效、有生成权限或有额度。只读证据见 `06_处理日志/2026-11-04_Muse接入主管核查/`。
- 已安装的本地 Aimaxhug Muse 脚本列出 9:16 等画幅和最多 4 张参考图。Muse 真实创建、上传、查询、下载及成片效果本轮均未在线验证。
- 公开目录列出的 5 秒和 8 秒不适用于项目当前入口。三图图像路径固定为 10 秒、9:16、3 张素材；视频续写只接受 20、30、40、50、60 秒，目标总时长至少 20 秒且源视频必须短于目标；不自动裁剪、变速或改目标秒数。

## 新增组件

- `src/kling_workflow/muse_bridge.py`：离线素材预检、审核提示词 SHA、`.muse_bridge` 版本记录、单次提交、任务查询、候选下载与技术门禁。
- `src/kling_workflow/muse_client.py`：固定 Muse API 路由、原始视频上传、项目安全下载器调用。图像直接以原文件字节 Base64 放进 `images`，不经过压缩上传器。
- `src/kling_workflow/muse_credentials.py`：Muse 专用 Windows 凭据项优先；没有时只读复用现有 Aimaxhug 凭据。新凭据用遮罩窗口写入 Muse 专用项，不写 `.env`，不覆盖 Omni/Seedance。
- `04系统配置/运行Muse工作流.ps1`：Muse 专用入口，不改现有可灵工作流入口。
- `tests/test_muse_bridge.py`、`tests/test_muse_client.py`、`tests/test_muse_credentials.py`、`tests/test_muse_cli.py`：全程假客户端/假传输，不发真实网络请求，也不读取真实凭据。

## 离线预检

先准备用户原始素材和 UTF-8 提示词文件。三图入口把素材绑定为：模特图、反面平铺、主管审核过的真实彩色动作分镜（不使用小人版）。预检完整解码 JPEG/PNG/WEBP 图片，计算原图 SHA-256 和大小；发送时使用原字节 Base64，不改分辨率或质量。提示词正文不得包含印花、刺绣或图案描述，固定规则会由桥接器追加。审核提示词另存于 `.muse_bridge/previews/<款号>/<版本>.prompt.txt`，预检记录只保存其 SHA、素材角色和素材指纹。

入口兼容 Windows PowerShell 5.1，脚本采用带 BOM 的 UTF-8 编码；参数缺失或命令不支持时由 Python CLI 记录安全拒绝日志。

```powershell
powershell -ExecutionPolicy Bypass -File "04系统配置\运行Muse工作流.ps1" `
  -Command "三图离线预检" -Sku "KF00000000" -Version "v001" `
  -PromptFile "提示词.txt" -ModelImage "模特图.png" `
  -ReverseFlat "反面平铺.png" -ActionStoryboard "动作分镜.png"
```

这条命令不读凭据、不上传素材、不连接模型、不创建任务。输出提供最终提示词 SHA、素材指纹及提示词审核文件路径。修改提示词或任一素材后，原版本预检不能用于提交。

视频续写预检也只在本地完整解码源视频并测量时长，不上传：

```powershell
powershell -ExecutionPolicy Bypass -File "04系统配置\运行Muse工作流.ps1" `
  -Command "视频续写离线预检" -Sku "KF00000000" -Version "v002" `
  -PromptFile "提示词.txt" -ModelImage "模特图.png" `
  -ReverseFlat "反面平铺.png" -SourceVideo "动作源视频.mp4" -Seconds 20
```

源视频长度等于或超过目标时会拦截；少于目标但余量不足 2 秒时只提示，不改素材或秒数。视频模式把原视频按原字节上传，不用默认压缩器，并要求提交时同时显式确认上传、付费生成及“这是续写”的语义。

## 受控提交与查询

收到用户针对具体素材和款号的明确生成指令后，才使用预检 SHA 和显式确认开关提交。例如：

```powershell
powershell -ExecutionPolicy Bypass -File "04系统配置\运行Muse工作流.ps1" `
  -Command "提交三图任务" -Sku "KF00000000" -Version "v001" `
  -PromptFile "提示词.txt" -ModelImage "模特图.png" `
  -ReverseFlat "反面平铺.png" -ActionStoryboard "动作分镜.png" `
  -PromptSha256 "<预检返回的64位SHA>" -ConfirmPaidRequest
```

当前没有款号的 Muse 生成或素材上传授权；上面是后续接口用法，本轮没有执行。若提交时没有可用凭据，程序会打开 Muse 专用遮罩输入窗口；取消不会写入。已有 Aimaxhug 凭据只在进程内读取使用，不会打印、放进命令行、日志或环境文件。

创建前先取得同款同版本独占锁，并持久化 `creation_unknown`。接口返回任务号后，先保存任务主记录和单独回执，再允许后续查询。无任务号、创建超时或创建响应解析失败都禁止自动重提。视频上传遇到结果未知也禁止自动重传。HTTP 状态、传输错误和远端任务失败分别记录；只有查询结果回显完全匹配任务号，才能接受终态或候选媒体。

```powershell
powershell -ExecutionPolicy Bypass -File "04系统配置\运行Muse工作流.ps1" `
  -Command "继续查询" -Sku "KF00000000" -Version "v001"
```

查询不创建任务。候选媒体下载到隔离暂存区后，必须完整解码，并核对 9:16、目标时长（本地容差 ±0.5 秒）及文件非空；通过后只进入 `02_待审核/Muse/<款号>/`。未通过的文件不会进入审核目录。桥接器不提供自动审核通过或移入 `03_审核通过` 的命令。

## 仍需主管/人工确认

本地测试覆盖请求字段类型、素材字节保持、任务幂等、任务号回显、状态分类、凭据取消、视频完整解码门禁和候选审核目录。它们不证明供应商真实生成权限、模型实际遵循提示词、背面图案连续性、动作迁移、无水印或 BGM 效果。候选先由主管检查画面和背面细节；BGM 大师仅在主管指定成片与原音窗口后处理；最终交付仍需独立验收。
