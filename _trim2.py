# -*- coding: utf-8 -*-
import pathlib
BASE = pathlib.Path(r".minimax_bridge/prompts/NF96306130")
NEW = ("【第4张图】**背面真人穿着实拍**，只借这件衣服的背面形态。隔离条款（最高优先）：第4张里人物的帽子、发型、下装、鞋子、室内背景与台面物品**一律不得迁移**；"
       "成片人物与场景一律以第1张为准，冲突时以第1张为准。背面口径：两袖轮廓与松量、袖口收口、衣长与下摆位置、下摆罗纹与浅蓝边、绞花纹理背面连续性、面料垂坠褶皱照此执行；"
       "**背面为纯灰色绞花织纹，不得出现图案、刺绣、字母、贴布或参考图中不存在的结构**。")
for v in ("v004", "v005"):
    p = BASE / f"{v}.txt"
    s = p.read_text(encoding="utf-8")
    i = s.index("【第4张图】")
    j = s.index("\n", i)
    s = s[:i] + NEW + s[j:]
    p.write_text(s, encoding="utf-8", newline="\r\n")
    print(f"{v}: {len(p.read_bytes().decode('utf-8'))} 字符")
