#!/usr/bin/env python3
"""NF96413070 G2 v005 R04 → v006：补回招牌 / 人物 / 门框 / 室内 四层相对视差。

R04 的问题：机位句只写「Slight handheld parallax only」，没有点名是哪几层在错位，
模型把人物压成了静态背景板上的贴片。修法：点名前中后三层，同时把句内冗词和
与其重复的光影片段压掉，保持 ≤2950 CRLF 字符；顺带补「拍摄者手/手机不入镜」
（本批已两次因这句话被画出拍摄者）。

用法： python _kf_fix_parallax.py [--write]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from kling_workflow.minimax_bridge import MiniMaxBridge  # noqa: E402

CAP = 2950
MANIFEST = (".minimax_bridge/staging/executor1_NF96413070_G2_v005_dot_revision_04_"
            "DOT-20261114-NF96413070-G2-REWRITE-01/manifest.json")
OLD, NEW = "v005", "v006"

EDITS = [
    ("Camera: A friend stays at one spot on the entrance walkway, facing the model, holding a vertical phone "
     "in one hand at chest height. Feet planted; never walks or follows. The frame carries the live "
     "unsteadiness of a phone held in the air; it never sits rock-steady. Slight handheld parallax only;",
     "Camera: A friend stays at one spot on the entrance walkway holding a vertical phone at chest height; "
     "neither the phone nor any hand or arm of the filmer ever enters the frame. Feet planted; never walks "
     "or follows. Live handheld unsteadiness. The door frame sits nearest the lens, the sign edge and the "
     "girl in the middle plane, the wood panels and the shop interior further back; natural handheld drift "
     "lets these planes shift slightly against each other;"),
    ("Picture 2 constrains only sweater back, Picture 3 only front detail, Picture 4 is a source-free pose "
     "map (blue=her left; magenta=her right).",
     "Picture 2 only sweater back, 3 only front detail, 4 a source-free pose map (blue=her left; "
     "magenta=her right)."),
    (" This contact is only the opening pose.", ""),
    ("Lighting, separate from camera motion: a faint daylight reflection shifts over the existing glass; a "
     "light patch also shifts across the wood panel and adjoining wall. Keep sign, door, panels, glazing, "
     "wall, floor and interior fixed; add no plants, people, new objects or text.",
     "Lighting, separate from camera motion: a faint daylight reflection shifts over the glass and a light "
     "patch shifts across the wood panel and wall. Keep all of them fixed; add no plants, people, objects "
     "or text."),
    ("Keep bow, sweater pattern, skirt, socks and shoes. No prop. Natural room tone; no speech or music.",
     "Keep bow, sweater, skirt, socks and shoes. No prop. Room tone; no speech or music."),
]


def main() -> int:
    write = "--write" in sys.argv
    mpath = ROOT / MANIFEST
    man = json.loads(mpath.read_text(encoding="utf-8"))
    prompt_file = ROOT / man["prompt_file"]
    text = prompt_file.read_bytes().decode("utf-8")
    before = len(text.encode("utf-8"))
    for a, b in EDITS:
        if a not in text:
            print(f"!! 未命中：{a[:70]}...")
            return 1
        text = text.replace(a, b)
    after = len(text.encode("utf-8"))
    print(f"NF96413070 G2 {OLD}→{NEW}: {before} → {after} 字符 (cap {CAP}) "
          f"{'OK' if after <= CAP else '超限'}")
    if after > CAP:
        return 1
    if not write:
        return 0
    d = mpath.parent
    new_prompt = d / f"prompt_{NEW}.txt"
    new_prompt.write_bytes(text.encode("utf-8"))
    man2 = dict(man)
    man2["version"] = NEW
    man2["prompt_file"] = new_prompt.relative_to(ROOT).as_posix()
    new_manifest = d / f"manifest_{NEW}.json"
    new_manifest.write_text(json.dumps(man2, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (d / f"revision_{NEW}.md").write_text(
        "# NF96413070 G2 v006（取代 v005 R04）\n\n"
        "- 病根：机位句只写 `Slight handheld parallax only`，没点名哪几层错位 → 人物被压成静态背景板贴片。\n"
        "- 处理：点名「门框最近 / 招牌与人物在中层 / 木饰面与室内在后层」，写自然手持漂移让三层互错；\n"
        "  同时压缩句内冗词与重复的光影片段，四图、参考片、动作窗、0.2–10.2 s 原音窗均未改。\n"
        "- 附带：补「拍摄者的手/手臂/手机不入镜」硬排除（本批已两次因该句被画出拍摄者）。\n",
        encoding="utf-8")
    prep = MiniMaxBridge(ROOT).prepare(new_manifest)
    print(f"   manifest → {new_manifest.relative_to(ROOT).as_posix()} prepare OK ver={prep.version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
