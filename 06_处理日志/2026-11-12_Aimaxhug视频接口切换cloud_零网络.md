# Aimaxhug 视频接口切换 `.cloud`（零网络变更）

- 日期：2026-11-12（Asia/Shanghai）
- 授权范围：仅更新未来 Aimaxhug 视频创建/查询域名配置。
- 明确不授权：任何素材上传、创建 POST、任务查询、付费生成、SKU/分组提交或重试。

## 新执行合同

- 创建：`POST https://apis.aimaxhug.cloud/v1/videos`
- 查询：`GET https://apis.aimaxhug.cloud/v1/videos/{model}/{task_id}`
- 视频模型目录：使用同一 `.cloud` 视频路由族。
- 旧 `AIMAXHUG_API_BASE=.com` 不得把 MiniMax 视频路由恢复到 `.com`。
- 其他非视频接口不在本次域名变更范围内。

## 修改范围

- 规则追加：`docs/所有模型标准必看.md`、`AGENTS.md`、`04系统配置/全局固定规则.md`。
- 项目客户端：`seedance_client.py`、`minimax_client.py`、`muse_client.py`。
- 离线显示：`provider-status` 增加 `.cloud` 创建地址与查询模板；MiniMax `preview` 同步显示。
- 项目实际加载的 Aimaxhug 视频脚本：`minimax_video.py`、`omni_video.py`、`muse_video.py`。
- 技能现行说明：仅把视频创建、查询与视频模型目录示例改为 `.cloud`；历史记录不改。

## 测试先行证据

- RED：生产代码尚为 `.com` 时，聚焦离线测试 `23 failed, 209 passed`；失败原因均为旧视频域名或预检缺少新地址字段。
- GREEN：最小实现后同一组测试 `232 passed`。
- 所有 HTTP 客户端测试均使用 `httpx.MockTransport`；技能脚本测试只导入模块并验证端点拼接；未调用真实网络。

## 历史与额度保护

- 2026-11-11 已有 `.com` 请求、响应、冻结包、审批、attempt 与日志全部保留原文。
- `YF96405110` G1/v011 canonical 在变更前 SHA-256 为 `58d9c2d3a43dd1aedd4ea8ba5adc96971884c60ed571beab12ac9b1b4b9c6c5d`，状态仍为 `creation_unknown`、`used=2/limit=2`、`allowed_additional_posts=0`、`third_post_forbidden=true`、`task_id=null`。
- G2–G5 不提交；域名切换不恢复额度、不触发重提。

## 网络调用计数

- 上传：0
- 创建 POST：0
- 任务查询：0
- 付费生成：0
- 真实网络请求：0

## 完成后离线验证

- `python -m kling_workflow.cli provider-status` 实际输出：`video_create_endpoint=https://apis.aimaxhug.cloud/v1/videos`，`video_query_endpoint_template=https://apis.aimaxhug.cloud/v1/videos/{model}/{task_id}`；该命令按测试闸门不读取凭据、不创建客户端。
- 项目聚焦回归：`232 passed in 2.53s`。
- Aimaxhug 技能域名/Omni/Muse 聚焦回归：`33 passed in 0.54s`。
- 对项目 `src/`、`tools/`、`tests/` 及技能 `scripts/`、`references/`、`SKILL.md` 搜索旧 `https://apis.aimaxhug.com/v1/videos`：`NONE`。
- 扩展运行技能素材压缩套件时结果为 40 通过、2 失败；两项失败分别因当前解释器缺 `imageio_ffmpeg` 与图像压缩运行依赖，和视频域名无关。本次未安装依赖、未改素材压缩逻辑。
- `YF96405110/v011` canonical SHA-256 仍为 `58d9c2d3a43dd1aedd4ea8ba5adc96971884c60ed571beab12ac9b1b4b9c6c5d`；Attempt 02 `post_result.json` SHA-256 仍为 `2c5879935d9c49043389c07b229533591d6dac61e2a21498f611a5cf498670f6`。
