#!/usr/bin/env python3
"""为两个「拍摄者入镜」不合格组做修正版提示词 + 新版本 manifest（不覆盖已签字字节）。

病根：提示词把机位写成「A friend holds a vertical phone at chest height」，
模型照字面把拍摄者的手和手机画进画面（参考片与实际素材里都没有手和手机）。
修法：在原句后补一句硬排除，并压缩同段冗词，保持 ≤2950 CRLF 字符。

  QF92323954 G2 v002 → v006
  KF94413070 G3 v006 → v007

用法： python _kf_fix_filmer_hand.py [--write]
不带 --write 只做试算与校验。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from kling_workflow.minimax_bridge import MiniMaxBridge  # noqa: E402

CAP = 2950

# (sku, 旧版本, 新版本, manifest 相对路径)
CASES = [
    ("QF92323954", "v002", "v006",
     ".minimax_bridge/staging/executor2_QF92323954_20261114/G2_v002_R04/manifest.json"),
    ("KF94413070", "v006", "v007",
     ".minimax_bridge/staging/executor2_KF94413070_G3_v006_R02_20261114/manifest.json"),
]

EDITS = {
    "QF92323954": [
        ("A friend holds a vertical phone one-handed at chest height. The handheld frame has live unsteadiness. "
         "The filmer stays on one spot and does not follow or move with her; the frame never chases her. "
         "No push-in, pull-back, zoom, re-framing or cut.",
         "A friend holds a vertical phone one-handed at chest height; neither the phone nor any hand or arm "
         "of the filmer is ever inside the frame. The frame has live handheld unsteadiness. The filmer stays "
         "on one spot and never follows her; no push-in, pull-back, zoom, re-framing or cut."),
    ],
    "KF94413070": [
        ("A friend stands in front of her holding a vertical phone in one hand at chest height. The frame "
         "carries the live unsteadiness of a hand-held phone and never sits rock-steady.",
         "A friend stands in front of her holding a vertical phone at chest height; neither the phone nor any "
         "hand or arm of the filmer ever enters the frame. Live handheld unsteadiness; never rock-steady."),
        # 补句后超限，压缩同段两处重复的景深描述凑回 cap
        ("The foreground girl moves against depth-separated wood wall/cabinet, built-in bench and tiled floor, "
         "showing natural person/background parallax.",
         "She moves against depth-separated wood wall, bench and tiled floor, giving natural parallax."),
        ("Preserve the wood cabinetry, built-in bench and tiled floor with their foreground-to-background "
         "depth parallax.",
         "Keep that cabinetry, bench and floor depth parallax."),
    ],
}


def main() -> int:
    write = "--write" in sys.argv
    bridge = MiniMaxBridge(ROOT)
    for sku, old, new, rel in CASES:
        mpath = ROOT / rel
        man = json.loads(mpath.read_text(encoding="utf-8"))
        prompt_file = ROOT / man["prompt_file"]
        text = prompt_file.read_bytes().decode("utf-8")
        before = len(text.encode("utf-8"))
        for a, b in EDITS[sku]:
            if a not in text:
                print(f"!! {sku} 未命中替换片段：{a[:60]}...")
                return 1
            text = text.replace(a, b)
        after = len(text.encode("utf-8"))
        status = "OK" if after <= CAP else "超限"
        print(f"{sku} {old}→{new}: {before} → {after} 字符 (cap {CAP}) {status}")
        if after > CAP:
            return 1
        if not write:
            continue
        d = mpath.parent
        new_prompt = d / f"prompt_{new}.txt"
        new_prompt.write_bytes(text.encode("utf-8"))
        man2 = dict(man)
        man2["version"] = new
        man2["prompt_file"] = new_prompt.relative_to(ROOT).as_posix()
        new_manifest = d / f"manifest_{new}.json"
        new_manifest.write_text(json.dumps(man2, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        # manifest 只允许固定 schema 的键，修订说明写到旁注文件
        (d / f"revision_{new}.md").write_text(
            f"# {sku} {new}（取代 {old}）\n\n"
            "- 病根：原提示词把机位写成「朋友举手机在胸前拍摄」，模型照字面把拍摄者的手和手机画进画面。\n"
            f"  实测参考片与实际素材里都没有手和手机，属提示词诱发。\n"
            f"- 处理：补硬排除句（禁拍摄者的手 / 手臂 / 手机入镜），并压缩同段冗词，"
            f"{before} → {after} 字符（cap {CAP}）。四图、参考片、动作窗与角色顺序全部未改。\n",
            encoding="utf-8")
        prep = bridge.prepare(new_manifest)
        print(f"   manifest → {new_manifest.relative_to(ROOT).as_posix()}  prepare OK "
              f"ver={prep.version} roles={list(prep.roles)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
