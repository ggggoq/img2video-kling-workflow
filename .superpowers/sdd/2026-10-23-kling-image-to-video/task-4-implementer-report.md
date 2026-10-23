# Task 4 实施报告

日期：2026-10-23

工作区：`.worktrees/implementation`

基线：`16455966bf2492a9c298e4f6527ecea28f771e17`

## 实施结果

- 新增 `CredentialStore`：固定使用 keyring 服务 `可灵图生视频` 和 `access-key` / `secret-key` 用户名；状态仅返回 `PRESENT` / `ABSENT`；缺项时安全报错；交互设置通过 `getpass` 隐藏输入。凭据测试注入假 keyring，没有访问系统凭据。
- 新增 HS256 JWT 生成：载荷严格为 `iss=AK`、`exp=now+1800`、`nbf=now-5`，固定时间测试验证签名、头和完整 claims。
- 新增固定北京域名的同步客户端和可注入 httpx 客户端：每次 API 请求重新取 token，所有请求设置 30 秒 connect/read/write/pool 超时；POST 不重试，网络或成功响应结构不完整时使用 `NetworkUnknownOutcome`。
- 元素创建使用 `frontal_image` 与顺序保留的 `refer_images[].image_url` Base64 字段和计划规定的 `tag_id=o_105`。视频创建直接发送 Task 3 payload。单任务查询允许 task ID 或 external task ID，按旧版 API 单任务路径查询。
- 下载使用流式 GET、不发送 Authorization，拒绝错误状态和 JSON/HTML 错误页，并以同目录临时文件加不覆盖式重命名发布；目标已存在时保留原文件。
- 响应模型仅保留任务/元素/视频 ID、状态、请求 ID、消息和扣费字段；签名下载 URL 在 `RemoteVideo` 的 repr 中隐藏。错误不输出请求头、请求体、JWT、图片 Base64 或下载 URL 查询串。

接口 schema 依据只读核对的[可灵旧版元素文档](https://kling.ai/document-api/apiReference/model/element)与[可灵旧版图生视频文档](https://kling.ai/document-api/api/video/3-0-omni/image-to-video/legacy)；未调用这些接口。

## TDD 与验证证据

- RED：在生产模块创建前运行三组 focused tests，收集阶段分别报出缺少 `kling_workflow.credentials`、`kling_workflow.auth`、`kling_workflow.client`，符合预期缺模块失败。
- GREEN：focused 命令 `python -m pytest tests/test_credentials.py tests/test_auth.py tests/test_client.py -q --basetemp .pytest-tmp-task4`：`23 passed`。
- 全量离线回归 `python -m pytest -q --basetemp .pytest-tmp-task4`：`142 passed, 1 skipped`。唯一 skip 是既有 Windows junction 测试；沙箱返回 WinError 1314（缺少创建符号链接权限）。
- 请求断言覆盖 `GET /v1/general/advanced-custom-elements?pageNum=1&pageSize=1`、`POST /v1/general/advanced-custom-elements`、元素按 task/external ID 查询、`POST /v1/videos/image2video`、视频按 task/external ID 查询，以及流式下载。测试断言创建 POST 各只发一次、GET 无副作用、Authorization Bearer header、北京固定域名、正确旧版 schema 和 30 秒超时。
- 脱敏断言让假 JWT、请求图片 Base64 和带签名查询串的下载 URL 出现在假接口错误消息中，验证它们不出现在异常字符串或 repr；同时保留安全 request ID。另验证视频对象 repr 隐藏签名链接，下载请求不发送 Authorization。
- 测试全部通过 httpx `MockTransport` 或假 keyring 完成；没有真实 API、付费请求、实际凭据读写或真实媒体下载。专用 pytest 临时目录已清理。

## 偏差与状态

- 为应对默认系统 Temp 在本运行环境不可写，测试临时目录显式放在 worktree 内；验证完成后已移除。
- 全量回归的 1 项 skip 是环境权限限制，不是 Task 4 失败。
- 源文件、测试文件 SHA-256：

| 文件 | SHA-256 |
|---|---|
| `src/kling_workflow/credentials.py` | `1B3E1C58F2944231DB081F63F8490FD3B900A4280E8B0A07CC657DB814F9D5F2` |
| `src/kling_workflow/auth.py` | `4015C24513EE7CFE1805044E780CC143C2CF458A7C493234CA3D16D6912C5E33` |
| `src/kling_workflow/client.py` | `1DE6A0A11AB49DC07880E277A6685590E4A6A2C34E374E2B146A7AEA8763146C` |
| `tests/test_credentials.py` | `3E7709B9AA71E53A816BF3D56957612C345DFB8FB216705A74F72DE6471163DA` |
| `tests/test_auth.py` | `D84FD9D7A8447D78441B581915F069F31E6B08B3925E57C1AC9A1B72FC3E8D29` |
| `tests/test_client.py` | `B7E998774F1FFEFFCC1534D88B6311208ABCBF4F3D47738604907F2D52F81661` |

提交与最终 clean/dirty 状态将在提交后复核。
