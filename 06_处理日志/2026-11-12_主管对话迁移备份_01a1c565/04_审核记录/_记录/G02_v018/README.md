# YF96405110 G02 v018 冻结包

- 状态：本地预检通过；Stage A 尚未上传，Stage B 未创建。
- 动作源：本组连续 5.0–15.0s；参考窗 9.7–14.6s（4.9s）。
- 输入：四张同组图，顺序 `model_image, reverse_worn, front_flat, action_storyboard`，另带一段本组参考视频；不压缩。
- 使用23格每0.45秒的姿态线稿，源视频、服装、脸、道具和场景像素未进入分镜图。
- Paid create 生命周期：0/1；仅在 Stage A 冻结后使用一次；无自动重试。
- 用户授权证据：见 `stage_a_approval.json` 与 `authorization_state.json`。
- 当前模型：`minimax-h3-pro-768p`；10秒；9:16。
