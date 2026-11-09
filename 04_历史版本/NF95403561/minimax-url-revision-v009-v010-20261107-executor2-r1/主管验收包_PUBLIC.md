# NF95403561 v009 / v010 URL修订主管验收包

## v009｜第4组

- 状态：`blocked_missing_correct_model_image`。
- 网络原始第4组递归仅6个文件、无子目录；唯一正面穿着图为蓝紫几何错款，未找到目标藕粉北欧提花毛衣的正确正面模特图。
- 结论：**第4组缺正确正面模特图，禁止提交。** 未跨组替换、未AI换衣、未上传错款 model_image。

## v010｜第5组

- 状态：`supervisor_preapproved_waiting_sequence`，视频生成 POST=0，task_id=0。
- 5项素材均以 `compress_media=False` 单次上传；服务器回报字节数与本地源文件一致；上传前后本地SHA256一致。
- Prompt SHA256：`bc3aecfbf17ac5551b4a8fd6cdae43b0d1f3725c3115e735f3322c4910c16cf9`
- URL请求体 SHA256：`849196b2c8ec473765d79f9e3754a4c2847a1d371d60937bf373144e6ca2190e`
- URL请求体字节数：`4925`
- 完整媒体URL仅保存在本地 PRIVATE 清单和 PRIVATE 请求体；本报告只保留URL存在、域名和URL哈希证据。

## 上传结果

- `model_image`：uploaded；源SHA256 `d2333a4672c0de2048c61967795c0b58c20bce5af457b80a5cc0a13e783b16f0`；源/服务器字节 `2178958`；URL存在 `True`；URL哈希 `0530dc57846f52d46a9eeeafa3cec95641b9f23f77dc5c482ad6555fd2da2827`
- `reverse_worn`：uploaded；源SHA256 `d6e52179a13400a3e4d5cec2dbed4fede03e8280a92a7ee66052c0ca5e308e6a`；源/服务器字节 `10706267`；URL存在 `True`；URL哈希 `03b260408768e9a7d90b0988662f7da8de39f2f190bde7f784f2dc46ec091e4c`
- `front_flat`：uploaded；源SHA256 `bd24b23c398f89cd1e7fed0d189a578a9d111368aedf7592bbf0ee484eb2ea20`；源/服务器字节 `342995`；URL存在 `True`；URL哈希 `0d7d2718713df578cb924f55a6ca5874d8810ad5794f47630dfcddc9ff8e3caf`
- `action_storyboard`：uploaded；源SHA256 `1a795183d175b4120d8944cd0fafa5d8cff8853548b1b30e8d19868b26b24bf8`；源/服务器字节 `2165909`；URL存在 `True`；URL哈希 `9d9559a63f4f61fcb188dd7f1bbb61d83587583c8b7db5301c33618b94432ff6`
- `reference_video`：uploaded；源SHA256 `05d04ff78713631cadfedcd4246a4964492d61eb9a8293133a97c60b60200ec3`；源/服务器字节 `38789663`；URL存在 `True`；URL哈希 `c9e0f3b228de70e7fb9fcf53e42b5394f87e365bccc692d838cc798ee5654601`

## 边界

- v004/v005保留为已否决Base64历史冻结包，没有覆盖。
- 未调用视频生成POST，未查询、未轮询、未自动重试生成。
- 当前包不能直接提交，必须经主管重新验收URL绑定和请求哈希。

## 主管预审状态更新

- v010 的商品素材、分镜、4.9秒参考视频、无跳跃规则、上传前后字节/哈希一致性及4,925字节URL请求已通过主管预审。
- 当前状态为 `supervisor_preapproved_waiting_sequence`，不构成视频生成POST授权。
- 必须先取得第1→第2→第3组依序成立且已持久化的任务号，再由主管对v010单独放行。
- PRIVATE URL清单与PRIVATE请求体保持原字节，不公开、不修改、不重新上传。
- v009继续保持 `blocked_missing_correct_model_image`。
