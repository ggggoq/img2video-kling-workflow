# QF92323954 G1 v001 R03 §6.9 空间层次退修补充回报

- 原工单：`DOT-20261114-QF92323954-G1G4-PREP-01`
- 状态：离线预检通过，待 Dot 复核；未冻结、未获线上放行。
- 范围：仅 G1 R03。本补充回报挂接现有 R03，不另建版本目录；原 R03 正式回报与旧清单字节已保留。

## 修订内容

提示词明确人物处于前景、花坛与小径在近层、树干及花木向后方延伸；自然手持轻动在这些真实层次间产生细微相对视差，不指定移动方向、幅度、频率或角度。只使用 Image 1 花园中实际存在的元素。分镜新增对应空间层次说明，九段动作卡原样保留。

动作窗口仍为同一源片连续 0–10 秒；Video 1 仍为 1.800–6.700 秒。帧249→250（8.333秒）源片取景硬切仍只作为源片切点：目标一镜到底，切后只保留画内真实可见的脚/裙摆动作，不补画外动作。

## 哈希与离线预检

- 提示词 SHA-256：`454d4b6bd45ca45b86577d9799842cef23f4a1c90c03e8033964e50a4162bd45`；含 CRLF 字符数 `2918/2950`。
- 分镜 SHA-256：`07ae000a12abe7b8bdac361f443e24d364d6450cb7f8f87debc985eadedbb119`，尺寸 1800×2625。
- 提示词规则检查：**PASS**，12 段连续覆盖 10.0 秒。
- `MiniMaxBridge.prepare()`：**offline_prepared_pending_Dot_review_not_frozen**；请求体 SHA-256 `d3b04a6bf966937ee38c5a563a2e200eecd829a090af54e7105458989f82a36f`，27456874 字节；请求体未写出，未联网。
- 当前整包清单 SHA-256：`f048e098b3f1ebe4d936252cfefa540e0a13acfa385cebe95ebae7e7c9e8213e`，包含 51 个文件（不含清单自身）。旧清单 `3c7e97d5343abff783f31f1274f6c1f5895cf8b31467dd52f24a76813ae96d60` 已原字节封存，前一份正式回报及其校验和未改动。
- R01/R02/其他组的 15/21/247 项哈希复核通过，未改动。

上传0、建单0、付费0、冻结0。没有生成视频，因此不声明输出音频、画面或最终验收通过。

## 证据

- [修订记录与前后哈希](<F:/桌面 历史资料/个人资料总/gggpt/项目/02图生视频-可灵/.minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03/source_review/space_parallax_revision_R03.json>)
- [更新后的提示词](<F:/桌面 历史资料/个人资料总/gggpt/项目/02图生视频-可灵/.minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03/prompt.txt>)
- [更新后的分镜](<F:/桌面 历史资料/个人资料总/gggpt/项目/02图生视频-可灵/.minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03/assets/action_storyboard.png>)
- [当前整包完整性清单](<F:/桌面 历史资料/个人资料总/gggpt/项目/02图生视频-可灵/.minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03/integrity_manifest_R03.json>)
- [修订前封存清单](<F:/桌面 历史资料/个人资料总/gggpt/项目/02图生视频-可灵/.minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03/source_review/pre_space_parallax_R03/archive_manifest.json>)
- [修订前全包快照](<F:/桌面 历史资料/个人资料总/gggpt/项目/02图生视频-可灵/.minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03/source_review/pre_space_parallax_R03_snapshot.json>)
