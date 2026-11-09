# NF95403561 MiniMax H3 Pro 第4–5组离线预检包

- 状态：`awaiting_supervisor`；仅离线冻结，未读取凭据、未POST、无task_id。
- 原始素材只读范围：`\\192.168.2.19\团队文件-商品-2026\00-AI买家秀\2-种草视频\素材\NF95403561`；第4、5组各6个文件均已与项目本地副本逐字节核对一致。
- 权威标准：`docs/所有模型标准必看.md`，SHA256 `1b77cfb4c6337a04853046c39bd71079dd83c5ac1568fc0e56ff927c018d51e9`。
- 模型/请求：`minimax-h3-pro-768p`，10秒，9:16。
- 四图固定顺序：`model_image` → `reverse_worn` → `front_flat` → `action_storyboard`。
- 单参考视频：每组同组动作源 `0.000–4.900s`，无音轨；完整动作绑定为同组 `0.000–10.000s`。
- 两组全片无跳跃、起跳、腾空、落地、装载或缓冲段，因此无需5秒替换窗口。
- 提交闸门：在第1–3组task_id已知或主管明确放行第4–5组之前，禁止POST。

## 冻结哈希

- 第4组 / v004：prompt `a2d57995f6ee2a1f52bbaa563c556df2816deba219436d261486a5c23a7a3b62`；request body `57401792b1482c91bbc9c55ceea2060ea17df89544cc7c3f4052080090ef85c6`；reference video `3397675f5b32599fdf98494559f0bd8b5e1ec0c629c490e74ee1d960f399fbd0`。
- 第5组 / v005：prompt `bc3aecfbf17ac5551b4a8fd6cdae43b0d1f3725c3115e735f3322c4910c16cf9`；request body `dcb982625c039053eefc1d4c36315e9bd60a805958cf7318e6bdf88b5034853c`；reference video `05d04ff78713631cadfedcd4246a4964492d61eb9a8293133a97c60b60200ec3`。

## 必须由主管确认

- 第4组：model_image人物身上的毛衣花型/颜色与front_flat、reverse_worn冲突。当前冻结方案只保留model_image的人物/下装/鞋/场景，以front_flat作为整个正面商品依据、reverse_worn作为背面商品依据；未经主管确认不得提交。
- 第4组：按本次任务明确要求删除model_image中的米色小包与黄色手持物，人物全程空手。
- 第5组：reverse_worn只约束毛衣背面，不迁入其人物、头饰、裤子、鞋、包或场景。

## 请求边界

- reverse_flat和面料特写均记录为证据但不进入请求。
- 模型随机音频不作为最终音频；画面过审后再由本地流程替换同组对应窗口原音频。
- 本包中的`approval_template_DO_NOT_SUBMIT.json`保持`decision=awaiting_supervisor`，不能直接用于提交。
