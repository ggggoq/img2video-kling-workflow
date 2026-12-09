# 归档说明：YF95460685 第 1 组 v001 首次提交（502 无效）

- 归档时间：2026-11-11 19:05
- 归档原因：第 1 组 v001 于 **18:27:01** 向 `https://apis.aimaxhug.com/v1/videos` 提交，返回
  **HTTP 502 / 154 B openresty `502 Bad Gateway` HTML / 0.2 s**，未取得 `task_id`。
  主管 18:57 核对后台 **18:26:50–18:27:20 无消费行** → 上游未建单、未扣费。
  该次提交无任何可交付产物，属无效版本；按规则 12 归档，释放 canonical 位置以便重投。
- 本地记账（该次已计）：`generation_attempts=1`、`lifetime_paid_create_limit=1`、
  `lifetime_paid_create_posts_used=1`、`no_retry=true`、`state=creation_unknown`。
  这三项都是**本地侧计量**，与上游是否扣费无关。

## 归档内容与校验值

| 文件 | 原路径 | 大小 | SHA-256 |
|---|---|---|---|
| `task_v001.json` | `.minimax_bridge/tasks/YF95460685/v001.json` | 2,163 B | `535255d9eb27d1f5f31d1e73a0812a218d2f5534b3b00ffa4a7af8c22743d292` |
| `preview_v001.json` | `.minimax_bridge/previews/YF95460685/v001.json` | 1,684 B | `96969117c355cc0ed3a50187fb04940970932db8f0f9736000b3c41ae16c3df3` |
| `preview_v001.prompt.txt` | `.minimax_bridge/previews/YF95460685/v001.prompt.txt` | 2,948 B | `bdeffdaa5cf3c15ff0b86fa2673d16c824be26ab1e38302f14faa3202c54453f` |

- v001 无 `receipts/`、无 `approvals/`、无 `candidates/` 记录（提交未成功，本就不存在）。
- `_sha256_before.txt` 为归档前 `sha256sum` 原始输出，可复核三个文件未被改动。

## 归档后状态

- `.minimax_bridge/{tasks,previews,receipts}` 中 `YF95460685` 仅剩 v002–v005，第 1 组位置已清空，
  `_reject_existing_canonical_version` 不再阻挡 v001 重跑。
- 第 1 组素材、提示词、参考切片未动：
  `04_历史版本/YF95460685/minimax-G1-v001-20261111/`（四图 + `reference_video_4.5-9.4s.mp4`）
  与 `.minimax_bridge/prompts/YF95460685/v001.txt`（2,948 字符，sha 同 `bdeffdaa…453f`）保持可用。

## 重投前置（第 1 步已完成，其余等主管授权）

1. ✅ **已完成（19:06）**：归档 canonical 与首次 Stage A 产物 —— 本目录下
   `task_v001.json`、`preview_v001.json`、`preview_v001.prompt.txt`、
   `stage_a_v001_first/`（含 `request_body.json`、`asset_url_record.json`、`upload_preview.json`）、
   `stage_a_approval_v001_first.json`、`stage_b_approval_v001_first.json`。
   归档后 `.minimax_bridge` 中 v001 六路径全空，`_reject_existing_canonical_version` 不再阻挡。
2. **授权后再跑免费 Stage A**：`./.venv/Scripts/python.exe _y685_stage_a.py v001`
   —— 不要提前跑：临时素材 URL 有时效，等批准前 5 分钟内执行最稳。
   `_y685_stage_a.py` 已于 19:06 加固：已有 receipt 或输出目录已存在时**直接报错退出**，
   不再静默 skip（避免拿旧 URL 去提交付费 POST）。
3. 写 `stage_b_approval_v001.json`（含 `upload_preview_sha256`、`request_body_sha256`、
   `submit_url_tool_sha256`、`no_retry: true`）。
4. 只提一次；无论结果如何不再第三次（参照 `YF96405110` 的 `limit=2` 教训）。
5. 付费前必跑 `python tools/check_fixed_model.py YF95460685`，退出码非 0 禁提。
