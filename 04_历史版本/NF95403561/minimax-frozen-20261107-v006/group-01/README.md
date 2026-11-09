# NF95403561 第1组 v006 请求冻结包

- 状态：正式请求字节已冻结，等待主管后续单独批准提交；本轮未POST，未创建 task_id。
- 模型：MiniMax H3 Pro 768p；请求10秒；9:16。
- 图像集合：新四图，严格按 model_image → reverse_worn → front_flat → action_storyboard；没有 reverse_flat。
- 参考视频：无。manifest 不含 reference_video；预览应为 reference_video=null / mode=reference_images；请求体不得有 referenceVideos。
- 绑定：prompt SHA-256 da9585cebbc655099f1ba3782421dc5d982645d841f81d3db68fa07af683e129；storyboard SHA-256 da9c92f5d2af57119f28d8af85ba5d244865cb7629abe58894abc01d667c7889；完整 request body SHA-256 36dd9058adcaf1a72a217bfbc9db04396902c60631f6f78c02ec6a09c87cbddb。
- 复用主管验收修订包的准确提示词、四张图片和同组动作源。四张参考图、提示词、分镜均逐字节/字节复用；internal version 从候选包 v001 改为 v006，不改变请求体。

正式 manifest：04_历史版本/NF95403561/minimax-frozen-20261107-v006/group-01/manifest.json
主管审阅 canonical preview：.minimax_bridge/previews/NF95403561/v006.json
版本映射：02_待审核/MiniMax/NF95403561/_版本对照.md

## Canonical v006 冻结完成

- Canonical preview：.minimax_bridge/previews/NF95403561/v006.json
- Canonical preview SHA-256：f59837aaed40e2fd8a2a382ec3009f726ff576f21d9961c3d03c6dd36986b603
- 实际 request body SHA-256 与主管指定值一致；referenceVideos 缺失证据见 referenceVideos_excluded.json 与 request_freeze_evidence.json。
- POST=0，task_id=无。
