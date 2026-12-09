# -*- coding: utf-8 -*-
"""按 §6.11 新口径生成 YF95452332 五组提示词（r2）与三格姿态锚点图。"""
import os, subprocess

FF = r"C:\Users\user063\.workbuddy\binaries\python\versions\3.13.12\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"
ROOT = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵"
SRC = os.path.join(ROOT, "01_素材库", "YF95452332")
PROMPT_DIR = os.path.join(ROOT, ".minimax_bridge", "prompts", "YF95452332_r2")
OUT = os.path.join(ROOT, "06_处理日志", "2026-11-10_提示词与分镜对照", "r2_姿态锚点")
os.makedirs(PROMPT_DIR, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

OUTFIT = ("charcoal-taupe quilted hooded puffer, wide horizontal channels, dusty-pink hood lining, "
          "pale-pink flower appliqué at the left front, five petal snaps, two welt pockets; grey-pink "
          "plaid pleated skirt, dark-grey leggings, pink ribbed leg warmers, taupe suede snow boots")

G = [
 dict(g=1, start=0.0, end=4.9,
   s1="about seven, long straight dark hair, a small pink clip",
   s3="a snow-covered yard against a timber-clad wall, two frosted firs flanking her, split logs and stumps at their bases, packed snow underfoot",
   cam=("Filmed by her mother a step behind and left, phone in one hand at chest height: never "
        "locked, never deliberately moved, it only breathes like a hand-held phone."),
   cam_zh="母亲站在左后方一步远，单手把手机举在胸高：画面从不锁定，也不刻意移动，只是像手持手机那样呼吸。",
   bg="Fine snow keeps drifting off the frosted firs and their needles sway.",
   bg_zh="细雪不断从结霜的冷杉上飘落，针叶轻轻摇动。",
   forbid=("She never sits, leans or perches on the logs, stumps or timber wall; no ice-blue striped set, no lift lobby."),
   forbid_zh="她始终不坐、不倚靠，也不爬到木堆、树桩或木墙上；<视频1>里表演者的任何东西都不保留：不出现浅蓝条纹套装，不出现电梯间。",
   ent="Front to the lens, hands already lifted beside her cheeks, her shoulders starting to open to the right.",
   ent_zh="正对镜头，双手已经抬到脸侧，肩头开始向右打开。",
   exit="Her hands drop to her sides, she keeps facing the lens, a small weight shift and a soft smile to 00:10.000.",
   exit_zh="双手落回身侧，始终正面朝向镜头，轻微换重心，浅笑到 10 秒。",
   sound="Quiet snowy yard, wind in the firs, faint distant traffic.",
   sound_zh="安静的雪地院子，冷杉间的风声，远处很淡的车流。",
   anchor=["0.0 s 正面，双手抬到脸侧，手腕高于肩线", "2.4 s 侧身向右，双臂垂在身侧", "4.9 s 转回正面，双臂略开，手在腰以下"]),

 dict(g=2, start=0.2, end=5.1,
   s1="about seven, long dark hair with soft straight bangs",
   s3="a timber step platform before a white French glass door of a small shop, a clipped conifer in a wicker basket at left, red brick wall at right",
   cam=("Filmed by a friend standing still on the pavement, phone gripped in both hands at waist "
        "height: never locked, never deliberately moved, it only breathes like a phone in two hands."),
   cam_zh="朋友站在人行道上不动，双手握手机放在腰高：从不锁定，也不刻意移动，只是像双手握着的手机那样呼吸。",
   bg="The shop-door glass keeps catching moving reflections and the conifer needles stir.",
   bg_zh="店门玻璃上不断有流动的反光，盆栽针叶轻轻晃动。",
   forbid=("She never sits on the step platform, never touches the glass door; no silver backpack, no striped set, no second person."),
   forbid_zh="她始终不坐在木地台上，也不碰玻璃门；不出现银色背包、浅蓝条纹套装，不出现第二个人。",
   hold=" Hold the open-armed pose exactly as long as <Video 1> holds it; do not bring the arms down before it does.",
   hold_zh="保持这个张开手臂的姿态，时长与 <视频1> 完全一致；它没收手之前不得提前放下。",
   ent="Facing the lens with her arms down at her sides, weight on the back foot.",
   ent_zh="正对镜头，双臂垂在体侧，重心压在后脚。",
   exit=("She carries the same open-armed walk through and turns back to the lens, then stands "
         "facing it, breathing, a soft smile to 00:10.000."),
   exit_zh="延续这段张开手臂的走动，转回正面，然后正对镜头站定，呼吸自然，浅笑到 10 秒。",
   sound="Quiet residential street, a light breeze, a car passing once, faint shop ambience.",
   sound_zh="安静的住宅街道，微风，一辆车开过一次，店里很淡的环境声。",
   anchor=["0.2 s 正面，双臂在体侧刚外展、手在腰高", "2.6 s 正面，双臂张开到最宽（约 4.1 倍躯干）", "5.1 s 已背向，双臂张开在腰高"]),

 dict(g=3, start=8.0, end=12.9,
   s1="about seven, long dark hair held back by a grey bow hairband",
   s3="a plain white wall indoors, a felt HAPPY CHRISTMAS garland with baubles and gingerbread cut-outs, a walnut door hung with a red stocking, pale polished floor tiles",
   cam=("Filmed by a companion half a step to her right, phone up at eye height in one hand: never "
        "locked, never deliberately moved, it only breathes like a hand-held phone."),
   cam_zh="同伴站在她右侧半步远，单手把手机举到眼高：从不锁定，也不刻意移动，只像手持手机那样呼吸。",
   bg="The felt garland sways a little and reflections crawl across the polished floor tiles.",
   bg_zh="毛毡拉旗轻轻摆动，抛光地砖上有反光缓慢移动。",
   forbid=("She never sits, never touches wall, door or garland; hands stay empty - no plush toy, no basket, no striped set."),
   forbid_zh="她始终不坐，也不碰墙、门或拉旗；双手始终空着——不出现毛绒玩具、篮子、浅蓝条纹套装。",
   ent="Facing the lens, arms low and slightly apart, chin level.",
   ent_zh="正对镜头，双臂垂在身侧略微分开，下巴放平。",
   exit=("Her hands come together in front of her waist, she holds facing the lens with a soft "
         "smile to 00:10.000."),
   exit_zh="双手在腹前合拢，保持正面朝向镜头，浅笑到 10 秒。",
   sound="Quiet indoor room, soft fabric rustle, faint footsteps on tile.",
   sound_zh="安静的室内，布料轻响，地砖上很轻的脚步声。",
   anchor=["0.0 s 正面，双臂垂在身侧略分开", "2.4 s 正面，双臂抬到胸高、向外张开", "4.9 s 正面，双手在腹前合拢"]),

 dict(g=4, start=0.0, end=4.9,
   s1="about seven, long dark hair loose over her shoulders",
   s3="grey polished stone pavement outside a black-stone shopfront, a tall glass display window behind her, bare branches above",
   cam=("Filmed by a passer-by stopped at the kerb, phone low against the hip in one hand: never "
        "locked, never deliberately moved, only the small breathing of a held phone."),
   cam_zh="路人停在路边，单手把手机低低贴在胯侧：从不锁定，也不刻意移动，只有手持手机那点轻微呼吸。",
   bg="Traffic and passers-by slide across the display glass behind her and the bare branches move.",
   bg_zh="身后的橱窗玻璃上有车流和行人滑过，头顶枯枝在动。",
   forbid=("She never sits on the window ledge; no beige vest, no black skirt, no flowers."),
   forbid_zh="她不坐橱窗台沿；<视频1>表演者的东西一律不出现：不出现米白马甲、黑裙、花。",
   ent="Facing the lens, arms low and a little away from her body, already walking in place.",
   ent_zh="正对镜头，双臂垂在身侧略微离开身体，已经在原地起步。",
   exit="Her arms settle down to her sides, she keeps facing the lens, soft smile to 00:10.000.",
   exit_zh="双臂自然落到身侧，保持正面朝向镜头，浅笑到 10 秒。",
   sound="Open street, footsteps on stone, light traffic, wind in bare branches.",
   sound_zh="开阔街道，石面上的脚步声，轻车流，枯枝间的风声。",
   anchor=["0.0 s 正面，双臂垂而略开", "2.4 s 侧身，双臂随走动摆动", "4.9 s 转回正面，双臂张开在腰高"]),

 dict(g=5, start=8.4, end=13.3,
   s1="about seven, long dark hair, a soft grey knit beanie pulled low, a small pink clip above her left ear",
   s3="the doorway of a small coffee shop, cream door frame and glass doors, a dark doormat, warm light and a counter with staff moving inside, grey concrete paving",
   cam=("Filmed by someone waiting by the door, phone in one hand at chin height, arm relaxed: "
        "never locked, never deliberately moved, it only breathes like a held phone."),
   cam_zh="等人的人站在门口，单手把手机举到下巴高、手臂放松：从不锁定，也不刻意移动，只像手持手机那样呼吸。",
   bg="Warm light shifts inside the shop as someone moves behind the counter and the glass door reflects it.",
   bg_zh="店内暖光随柜台后的人移动而变化，玻璃门映出这层变化。",
   forbid=("Hands stay empty - no bouquet, no basket; she never sits on the step or leans on the frame; no pink cap, no blue hoodie."),
   forbid_zh="双手始终空着——不出现花束、篮子；她不坐台阶、不倚门框；不出现粉色棒球帽、蓝色卫衣。",
   ent="Facing the lens with both hands already raised to shoulder height, elbows soft.",
   ent_zh="正对镜头，双手已经抬到肩高，手肘放松。",
   exit=("Her hands come down and rest at her sides, she holds facing the lens with a soft smile "
         "to 00:10.000."),
   exit_zh="双手放下落到身侧，保持正面朝向镜头，浅笑到 10 秒。",
   sound="Coffee-shop doorway, door chime, low interior murmur, footsteps on concrete.",
   sound_zh="咖啡店门口，门铃轻响，店内低低的人声，混凝土上的脚步声。",
   anchor=["0.0 s 正面，双手抬到肩高", "2.4 s 正面，双手举过肩接近头顶（约 0.8 倍躯干）", "4.9 s 正面，双手落回腰侧"]),
]

TMPL = """subject_definitions:
<Subject 1> is the girl in <Picture 1>: {s1}.
<Subject 2> is her outfit in <Picture 1> and <Picture 2>: {outfit}. Plain quilted back in <Picture 4>.
<Subject 3> is the setting in <Picture 1>: {s3}.
<Subject 4> is the action in <Video 1>: the whole gesture sequence, amplitude and timing, as filmed.
<Picture 3> is three stills cut from <Video 1> at {p3}: anchor poses only, identity and outfit from <Picture 1>.
<Audio 1> is the sound of <Video 1>.

summary:
[reference generation + audio reference] One continuous ten-second vertical shot of <Subject 1> in <Subject 3> wearing <Subject 2>; the movement follows <Video 1> as filmed, not rewritten.

retention_analysis:
<Subject 1>: fully_preserved.
<Subject 2>: fully_preserved.
<Subject 3>: fully_preserved.
<Subject 4>: fully_preserved - gesture sequence, amplitude and timing reused; performer identity, outfit, props, setting and framing dropped.
<Picture 3>: anchor poses only.
<Audio 1>: ambience only.

detailed_description:
Handheld phone footage, available light. [Shot 1] Full-body vertical frame, head to shoes, in <Subject 3> wearing <Subject 2>. {cam} No pan, tilt, push-in, zoom, dolly, cut or second shot; do not copy the camera path of <Video 1>. {bg} {forbid}
00:00.000 {ent}
00:00.000-00:04.900 Perform exactly what <Video 1> performs here: same amplitude, same tempo, same order; no rewrite, no slow motion, no repetition, no added or dropped beat.{hold}
00:04.900 {exit}
The action runs once and is never looped to fill the second half; only she is in frame, no second person, no outfit change, no extra limb.

overall_soundscape:
{sound}

non_diegetic_music:
N/A
"""

rows = []
for d in G:
    p3 = "{:.1f}/{:.1f}/{:.1f} s".format(d["start"], d["start"] + 2.4, d["end"])
    txt = TMPL.format(outfit=OUTFIT, p3=p3, hold=d.get("hold", ""), **{k: d[k] for k in
                      ("s1", "s3", "cam", "bg", "forbid", "ent", "exit", "sound")})
    txt = txt.replace("\n", "\r\n")
    p = os.path.join(PROMPT_DIR, f"v{d['g']:03d}.txt")
    open(p, "w", encoding="utf-8", newline="").write(txt)
    n = len(txt.encode("utf-8"))  # 占位，稍后按字符数报
    chars = len(txt)
    rows.append((d["g"], d["start"], d["end"], chars))
    # 三格姿态锚点图
    src = os.path.join(SRC, str(d["g"]), "_YF95452332动作参考_01.mp4")
    dst = os.path.join(OUT, f"g{d['g']}_anchor.jpg")
    times = [d["start"], d["start"] + 2.4, d["end"]]
    args = []
    for t in times:
        args += ["-ss", f"{t:.2f}", "-i", src]
    fc = ";".join(f"[{i}:v]scale=640:1138,drawtext=text='{times[i]:.1f}s':x=20:y=20:fontsize=56:"
                  f"fontcolor=yellow:box=1:boxcolor=black@0.55,setsar=1[v{i}]" for i in range(3))
    fc += ";[v0][v1][v2]hstack=inputs=3[o]"
    r = subprocess.run([FF, "-v", "error"] + args + ["-filter_complex", fc, "-map", "[o]",
                        "-frames:v", "1", "-q:v", "2", "-y", dst], capture_output=True, text=True)
    print(f"组{d['g']}  {d['start']}-{d['end']}s  {chars} 字符  anchor={r.returncode}")

print("\n提示词目录:", PROMPT_DIR)
