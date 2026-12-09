#!/usr/bin/env python3
"""YF95452332 第 1 组 r3e 提示词 + 三格姿态锚点（2026-11-11 主管裁决 A 方案）。

主管 17:52「参考动作视频里同样的动作可以接受合并」→ 选 A：保参考段。
- 参考段 0.0–4.9 s 严格 1:1，整段动作（含转身、背向走位、转回正面）必须在此区间内做完。
- 参考段外 4.9–10.0 s 只写站定：手放下、换脚、头侧一下、微笑；明确 no turn / no step /
  no walking / the rest of <Video 1> is not performed again，把源片第二遍合并掉。
- 与 r3d 的唯一差别就是参考段外那一段（r3d 写了转身四步，导致转身被推到 6.7 s）。
锚点仍为 0.0 / 3.5（背向行进帧）/ 4.6（转回正面），用来把"窗口内完成转身走位"锚住。
硬上限 3000 字符含 CRLF，项目一律 ≤2950。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FF = str(Path.home() / ".workbuddy/binaries/python/versions/3.13.12/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe")
SRC = ROOT / "01_素材库/YF95452332/1/_YF95452332动作参考_01.mp4"
OUT = ROOT / "06_处理日志/2026-11-11_第1组r3e重排"
PROMPT_DIR = ROOT / ".minimax_bridge/prompts/YF95452332_r3e"
PROMPT_DIR.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)

START, END = 0.0, 4.9
TIMES = [0.0, 3.5, 4.6]
P3 = "/".join(f"{t:.1f}" for t in TIMES)

S1 = "about seven, long straight dark hair, a small pink clip"
OUTFIT = ("charcoal-taupe quilted hooded puffer, dusty-pink hood lining, "
          "pale-pink flower appliqué, five petal snaps; "
          "grey-pink plaid pleated skirt, dark-grey leggings, pink ribbed leg warmers, "
          "taupe suede snow boots")
S3 = ("a snow-covered yard by a timber-clad wall, two frosted firs, "
      "split logs and stumps, packed snow")
CAM = ("Filmed by her mother a pace behind and left, phone at chest height, "
       "head to shoes as she moves: never locked, only breathing like a hand-held phone. "
       "No zoom, no cut, no second shot; do not copy the camera path of <Video 1>.")
BG = "Fine snow drifts off the firs, needles sway."
FORBID = ("She never sits, leans or perches on the logs, stumps or timber wall; "
          "no ice-blue striped set, no lift lobby.")
SOUND = "Snowy yard, wind in the firs, distant traffic."

TXT = f"""subject_definitions:
<Subject 1> is the girl in <Picture 1>: {S1}.
<Subject 2> is her outfit in <Picture 1> and <Picture 2>: {OUTFIT}. Plain quilted back in <Picture 4>.
<Subject 3> is the setting in <Picture 1>: {S3}.
<Subject 4> is the action in <Video 1>: the whole gesture sequence, amplitude and timing, as filmed, continuing past the cut.
<Picture 3> is three stills cut from <Video 1> at {P3} s: anchor poses only.
<Audio 1> is the sound of <Video 1>.

summary:
[reference generation + audio reference] One ten-second vertical shot of <Subject 1> in <Subject 3> wearing <Subject 2>; the movement copies <Video 1>, then carries on after it.

retention_analysis:
<Subject 1>: fully_preserved.
<Subject 2>: fully_preserved.
<Subject 3>: fully_preserved.
<Subject 4>: fully_preserved - gesture sequence, amplitude, timing reused; identity, outfit, props, setting, framing dropped.
<Picture 3>: anchor poses only.
<Audio 1>: ambience only.

detailed_description:
Handheld phone footage, available light. [Shot 1] Full-body vertical frame, head to shoes, in <Subject 3> wearing <Subject 2>. {CAM} {BG} {FORBID}
00:00.000 Front to the lens, both hands already beside her cheeks.
00:00.000-00:04.900 Perform exactly what <Video 1> performs here: same amplitude, same tempo, same order; no rewrite, no slow motion, no repetition, no added or dropped beat. The whole sequence, the walk included, is finished inside this range: real ground travel away from the lens and back, not a turn on the spot.
00:04.900-00:10.000 Left square to the lens where <Video 1> ends and stays that way to the last frame: hands settling at her sides, weight easing from foot to foot, only her head tipping to one side and back, a soft smile. No turn, no step, no walking; the rest of <Video 1> is not performed again.
Outside 00:04.900-00:10.000 only that one long hold: stillness stays stillness, no filler, no second pass of the gesture. The action runs once, never looped; only she in frame, no second person, no outfit change, no extra limb.

overall_soundscape:
{SOUND}

non_diegetic_music:
N/A
"""

raw = TXT.replace("\r\n", "\n").replace("\n", "\r\n")
n = len(raw)
print("字符数(含CRLF):", n, "| 不含CRLF:", len(TXT), "| 上限 2950")
if n > 2950:
    print("!! 超限，需继续压缩", n - 2950, "字符")
    if "--force" not in sys.argv:
        sys.exit(1)

p = PROMPT_DIR / "v001.txt"
with open(p, "w", encoding="utf-8", newline="") as f:
    f.write(raw)
print("提示词:", p)

if "--anchor" in sys.argv:
    dst = OUT / "g1_anchor.jpg"
    args = []
    for t in TIMES:
        args += ["-ss", f"{t:.2f}", "-i", str(SRC)]
    fc = ";".join(
        f"[{i}:v]scale=640:1138:force_original_aspect_ratio=increase,crop=640:1138,"
        f"drawtext=text='{TIMES[i]:.1f}s':x=20:y=20:fontsize=48:"
        f"fontcolor=yellow:box=1:boxcolor=black@0.55,setsar=1[v{i}]" for i in range(3))
    fc += ";[v0][v1][v2]hstack=inputs=3[o]"
    r = subprocess.run([FF, "-v", "error"] + args + ["-filter_complex", fc, "-map", "[o]",
                        "-frames:v", "1", "-q:v", "2", "-y", str(dst)], capture_output=True, text=True)
    print("锚点:", dst, "rc=", r.returncode)
