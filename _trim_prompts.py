# -*- coding: utf-8 -*-
import pathlib
BASE = pathlib.Path(r".minimax_bridge/prompts/NF96306130")

NEW_END = "服装以第1、2张为准：参考视频与分镜图中他人的任何衣物、帽子、包袋一律不取；全片同一人物同一套服装，转身只能由同一身体连续旋转完成，不得切镜、不得重置、不得换装；双手全程空着，不得出现包、杯、手机或任何手持物，物品不得凭空出现或消失。"

def trim_ref(s, window):
    old_start = s.index("【参考视频 1】")
    old_end = s.index("\n", old_start)
    new = (f"【参考视频 1】4.9 秒动作参考，**只提供前 4.9 秒的动作节奏、走位方向、转身方式与步幅**（源片 {window}）。"
           "隔离条款（最高优先）：该视频中的人物面孔、发型、帽镜、服装、鞋袜、手中物品、背景环境与光线全部属于他人拍摄现场，"
           "**一律不得迁移到成片**——只取「怎么走、怎么转身、怎么抬手、节奏多快」。")
    return s[:old_start] + new + s[old_end:]

for v, win in (("v004", "0.1–4.9 秒"), ("v005", "9.9–14.7 秒")):
    p = BASE / f"{v}.txt"
    s = p.read_text(encoding="utf-8")
    s = trim_ref(s, win)
    # 压缩末段
    i = s.index("服装以元素为准")
    j = s.index("\n", i)
    s = s[:i] + NEW_END + s[j:]
    p.write_text(s, encoding="utf-8", newline="\r\n")
    raw = p.read_bytes().decode("utf-8")
    print(f"{v}: {len(raw)} 字符(含CRLF)")
