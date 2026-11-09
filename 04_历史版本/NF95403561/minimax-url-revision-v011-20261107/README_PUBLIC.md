# NF95403561 v011 URL 冻结包（G1）

状态：请求已冻结，等待主管复核。本包只完成原图无损 URL 上传和轻量请求体冻结，未调用视频生成、查询或轮询。

## 固定绑定

- 模型：minimax-h3-pro-768p；时长：10 秒；画幅：9:16。
- 版本：G1/v011；四角色顺序：model_image、reverse_worn、front_flat、action_storyboard。
- prompt SHA-256：da9585cebbc655099f1ba3782421dc5d982645d841f81d3db68fa07af683e129。
- storyboard SHA-256：da9c92f5d2af57119f28d8af85ba5d244865cb7629abe58894abc01d667c7889。
- canonical request body：4,111 bytes；SHA-256：c3d7220dc03592c9d99c1479fc7088c6f885528d4ff708f11ecd131161ab15c8。
- Body 只含 model、prompt、duration、ratio、referenceImages，无 referenceVideos。
- 原 v006 内容及哈希通过；其 26,835,683-byte Base64 传输体积已被否决，原包未覆盖。

## 文件

- group-01/v011_request_preview_PUBLIC.json：脱敏公开预览和角色绑定。
- group-01/v011_upload_report_PUBLIC.json：上传状态、源哈希、MIME、URL 引用存在信息。
- group-01/v011_request_body_PRIVATE_DO_NOT_SUBMIT.json：唯一含完整临时媒体 URL 的轻量请求体，按敏感文件保管。
- group-01/v011_upload_manifest_PRIVATE.json：逐项上传回执和完整临时 URL，禁止复制到聊天。
- group-01/v011_prompt.txt：批准提示词原字节副本。
- freeze_v011.py：单次上传与冻结记录脚本；已有上传守卫，拒绝重复执行。
- v011_freeze_validation_PUBLIC.json：冻结后核验结果。
- request_freeze_evidence_PUBLIC.json：主管复核摘要。
- 原始图像与分镜仍引用只读 v006 冻结包，不重复编码、不转码、不压缩。

该 URL 包仍须主管复核后才能决定后续动作。不得将本包视为视频生成批准。
