# -*- coding: utf-8 -*-
"""YF95452332 第1组 r2：分镜 + 提示词中英对照页。"""
import os, html, re

def esc_en(t):
    return html.escape(t, quote=False)

def esc_zh(t):
    t = (t.replace('<b>', '\x01B\x02').replace('</b>', '\x01/B\x02')
          .replace('<span class="tc">', '\x01TC\x02').replace('</span>', '\x01/TC\x02')
          .replace('<p class="old">', '\x01OLDS\x02').replace('</p>', '\x01/OLDE\x02')
          .replace('<code>', '\x01C\x02').replace('</code>', '\x01/C\x02'))
    t = html.escape(t, quote=False)
    for a, b in [('\x01B\x02', '<b>'), ('\x01/B\x02', '</b>'),
                 ('\x01TC\x02', '<span class="tc">'), ('\x01/TC\x02', '</span>'),
                 ('\x01OLDS\x02', '<p class="old">'), ('\x01/OLDE\x02', '</p>'),
                 ('\x01C\x02', '<code>'), ('\x01/C\x02', '</code>')]:
        t = t.replace(a, b)
    return t

BASE = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵\06_处理日志\2026-11-10_提示词与分镜对照"
EN = open(os.path.join(r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵\.minimax_bridge\prompts\YF95452332_r2\v001.txt"),
          encoding="utf-8").read()

SEC = [
 ("subject_definitions", "主体定义",
  """<Subject 1> is the girl in <Picture 1>: about seven, long straight dark hair, a small pink clip.
<Subject 2> is her outfit in <Picture 1> and <Picture 2>: charcoal-taupe quilted hooded puffer, wide horizontal channels, dusty-pink hood lining, pale-pink flower appliqué at the left front, five petal snaps, two welt pockets; grey-pink plaid pleated skirt, dark-grey leggings, pink ribbed leg warmers, taupe suede snow boots. Plain quilted back in <Picture 4>.
<Subject 3> is the setting in <Picture 1>: a snow-covered yard against a timber-clad wall, two frosted firs flanking her, split logs and stumps at their bases, packed snow underfoot.
<Subject 4> is the action in <Video 1>: the whole gesture sequence, amplitude and timing, as filmed.
<Picture 3> is three stills cut from <Video 1> at 0.0/2.4/4.9 s: anchor poses only, identity and outfit from <Picture 1>.
<Audio 1> is the sound of <Video 1>.""",
  """<主体1> 是 <图片1> 里的女孩：约七岁，黑色长直发，夹一枚小粉色发夹。
<主体2> 是她在 <图片1> 与 <图片2> 里的服装：深灰褐绗缝连帽羽绒服，宽横条格，灰粉色帽里，左前襟一枚淡粉花朵贴布，五颗花瓣形按扣，两个嵌线口袋；灰粉格纹百褶裙，深灰打底裤，粉色罗纹护腿，灰褐色绒面雪地靴。<图片4> 为素绗缝背面。
<主体3> 是 <图片1> 里的场景：木板墙前的雪地院子，两株结霜冷杉分列两侧，树根处堆着劈好的木柴与深色树桩，脚下是踩实的雪。
<主体4> 是 <视频1> 里执行的动作：完整的手势序列、幅度与时序，按拍摄原样。
<图片3> 是从 <视频1> 的 0.0／2.4／4.9 秒截下的三张静帧：只作姿态锚点，身份与服装一律以 <图片1> 为准。
<音频1> 是 <视频1> 的声音。"""),

 ("summary", "概述",
  """[reference generation + audio reference] One continuous ten-second vertical shot of <Subject 1> in <Subject 3> wearing <Subject 2>; the movement follows <Video 1> as filmed, not rewritten.""",
  """[参考生成 + 音频参考] 一个连续的十秒竖屏镜头：<主体1> 位于 <主体3>，穿着 <主体2>；动作照 <视频1> 的原样，不改写。"""),

 ("retention_analysis", "保留分析",
  """<Subject 1>: fully_preserved.
<Subject 2>: fully_preserved.
<Subject 3>: fully_preserved.
<Subject 4>: fully_preserved - gesture sequence, amplitude and timing reused; performer identity, outfit, props, setting and framing dropped.
<Picture 3>: anchor poses only.
<Audio 1>: ambience only.""",
  """<主体1>：完整保留。
<主体2>：完整保留。
<主体3>：完整保留。
<主体4>：<b>完整保留</b> —— 复用其手势序列、幅度与时序；丢弃表演者的身份、服装、道具、场景与构图。
<图片3>：只保留姿态锚点。
<音频1>：只保留环境声。
<p class="old">旧版这里写的是 <code>partially_preserved - cadence and weight shift reused</code>（只借节奏），等于把参考视频废掉——这是本次改动最要紧的一处。</p>"""),

 ("detailed_description", "详细描述",
  """Handheld phone footage, available light. [Shot 1] Full-body vertical frame, head to shoes, in <Subject 3> wearing <Subject 2>. Filmed by her mother a step behind and left, phone in one hand at chest height: never locked, never deliberately moved, it only breathes like a hand-held phone. No pan, tilt, push-in, zoom, dolly, cut or second shot; do not copy the camera path of <Video 1>. Fine snow keeps drifting off the frosted firs and their needles sway. She never sits, leans or perches on the logs, stumps or timber wall; no ice-blue striped set, no lift lobby.
00:00.000 Front to the lens, hands already lifted beside her cheeks, her shoulders starting to open to the right.
00:00.000-00:04.900 Perform exactly what <Video 1> performs here: same amplitude, same tempo, same order; no rewrite, no slow motion, no repetition, no added or dropped beat.
00:04.900 Her hands drop to her sides, she keeps facing the lens, a small weight shift and a soft smile to 00:10.000.
The action runs once and is never looped to fill the second half; only she is in frame, no second person, no outfit change, no extra limb.""",
  """手机手持拍摄，自然光。[镜头1] 全身竖构图，从头到脚，<主体1> 位于 <主体3>、穿 <主体2>。由她母亲站在左后方一步远、单手把手机举在胸高拍摄：画面从不锁定，也不刻意移动，只像手持手机那样呼吸。不摇、不俯仰、不推近、不变焦、不移动机位、不切镜、不出现第二个镜头；<b>不要复制 <视频1> 的运镜路径</b>。细雪不断从结霜的冷杉上飘落，针叶轻摇。她始终不坐、不倚靠、也不爬到木堆、树桩或木墙上；不出现浅蓝条纹套装，不出现电梯间。
<span class="tc">00:00.000</span> 正对镜头，双手已经抬到脸侧，肩头开始向右打开。
<span class="tc">00:00.000–00:04.900</span> <b>按 <视频1> 在这一段里的动作原样执行：同幅度、同速度、同顺序；不改写、不放慢、不重复、不增加也不删减任何一拍。</b>
<span class="tc">00:04.900</span> 双手落回身侧，保持正面朝向镜头，轻微换重心，浅笑到 00:10.000。
动作只做一遍，不得循环填充后半段；画面中只有她，不出现第二个人、不换服装、不多出肢体。
<p class="old">旧版这里是 8 条分秒拍点（0.0 手到脸侧／1.2 肩带右转／2.8 侧身／4.2 全背／5.6 走一步／7.2 停步回望／8.6 转正／9.6 站定）。<b>全部删掉</b>，中段只剩一句"照视频演"。</p>"""),

 ("overall_soundscape", "整体声音环境",
  """Quiet snowy yard, wind in the firs, faint distant traffic.""",
  """安静的雪地院子，冷杉间的风声，远处极淡的车流。"""),

 ("non_diegetic_music", "非画内音乐",
  """N/A""",
  """无。"""),
]

blocks = ""
for key, zh_name, en, zh in SEC:
    blocks += f"""
<section>
  <div class="sec"><code>{key}:</code><span>{zh_name}</span></div>
  <div class="pair">
    <pre class="en">{esc_en(en)}</pre>
    <div class="zh">{esc_zh(zh)}</div>
  </div>
</section>"""

HTML = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>YF95452332 第1组 r2 · 分镜与提示词</title>
<style>
  :root {{ --ink:#1c1f23; --dim:#6d7681; --line:#e2e5e9; --bg:#fbfaf8; --accent:#8a3b22; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:30px 36px 56px; background:var(--bg); color:var(--ink);
         font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif; font-size:13px; line-height:1.72; }}
  h1 {{ font-size:22px; margin:0 0 4px; }}
  h2 {{ font-size:15px; margin:32px 0 10px; padding-left:9px; border-left:3px solid var(--accent); }}
  .lead {{ color:var(--dim); margin:0; }}
  .bag {{ display:flex; gap:10px; flex-wrap:wrap; margin:16px 0 0; }}
  .bag div {{ background:#fff; border:1px solid var(--line); border-radius:6px; padding:7px 12px; }}
  .bag b {{ display:block; font-size:16px; color:var(--accent); font-variant-numeric:tabular-nums; }}
  section {{ background:#fff; border:1px solid var(--line); border-radius:8px; padding:14px 16px; margin-bottom:10px; }}
  .sec {{ display:flex; align-items:baseline; gap:8px; margin-bottom:8px; padding-bottom:6px; border-bottom:1px dashed var(--line); }}
  .sec code {{ font-size:13px; color:var(--accent); font-weight:600; background:none; }}
  .sec span {{ font-size:12px; color:var(--dim); }}
  .pair {{ display:flex; gap:16px; align-items:flex-start; }}
  pre.en {{ flex:1; margin:0; font-family:Consolas,"Courier New",monospace; font-size:11.5px; line-height:1.62;
           white-space:pre-wrap; word-break:break-word; color:#31363c; background:#f7f6f3; border-radius:5px; padding:10px 12px; }}
  .zh {{ flex:1; font-size:12.5px; color:#2b3036; }}
  .zh p {{ margin:0 0 6px; }}
  .tc {{ display:inline-block; font-family:Consolas,monospace; font-size:11.5px; color:var(--accent); margin-right:4px; }}
  code {{ background:#f1efe9; padding:0 3px; border-radius:3px; font-size:11.5px; }}
  .old {{ margin-top:10px !important; padding:7px 10px; background:#fdf3e7; border-left:3px solid #e0c9a6; font-size:11.5px; color:#6a5233; }}
  .sb {{ display:flex; gap:18px; align-items:flex-start; }}
  .sb img {{ width:520px; border:1px solid var(--line); border-radius:6px; }}
  .sb .txt {{ flex:1; }}
  table {{ border-collapse:collapse; width:100%; font-size:12px; }}
  th {{ background:#f4f2ef; text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); font-weight:600; }}
  td {{ padding:6px 8px; border-bottom:1px solid #f0f0ee; vertical-align:top; }}
  td.k {{ color:var(--dim); width:70px; }}
  .note {{ font-size:12px; color:var(--dim); margin:10px 0 0; }}
  .warn {{ background:#fdf3e7; border:1px solid #e0c9a6; border-radius:6px; padding:10px 12px; font-size:12px; color:#6a5233; margin-top:12px; }}
  ol {{ margin:8px 0 0 18px; padding:0; }}
  li {{ margin-bottom:6px; }}
</style></head><body>

<h1>YF95452332 第 1 组 · r2 分镜与提示词</h1>
<p class="lead">按《§6.11 文本不得压死参考视频》重写。参考片窗口 0.0–4.9 s，切片 4.9 s，提示词 {len(EN)} 字符（含 CRLF，硬上限 2950）。尚未提交。</p>
<div class="bag">
  <div><b>0.0–4.9 s</b>参考切片窗口</div>
  <div><b>4.9 s</b>切片时长</div>
  <div><b>3 格</b>姿态锚点（原 8 格）</div>
  <div><b>1 句</b>替代原 8 条分秒拍点</div>
  <div><b>{len(EN)}</b>字符（原 2900+）</div>
</div>

<h2>一、分镜：从 8 格动作表改成 3 格姿态锚点</h2>
<div class="sb">
  <img src="r2_姿态锚点/g1_anchor.jpg" alt="第1组三格姿态锚点">
  <div class="txt">
    <table>
      <tr><th style="width:64px">锚点</th><th>参考片里该时刻的真实姿态（关节点实测）</th></tr>
      <tr><td class="k">0.0 s</td><td>正面，双手抬到脸侧，手腕高于肩线（手高 +0.12 躯干）；身后是金属门与木板墙</td></tr>
      <tr><td class="k">2.4 s</td><td>侧身朝画面右，双臂垂在身侧，正在走开（腕距 0.38 躯干）</td></tr>
      <tr><td class="k">4.9 s</td><td>已转回正面，双臂略开在腰以下，站定（腕距 1.57，手高 −1.06）</td></tr>
    </table>
    <p class="note"><b>为什么从 8 格降到 3 格</b>：原分镜的 8 个格子是按模板编的（″停步回望″″背向走一步″这些参考片里根本没有），等于用图再写一遍动作，和文字一起把视频压住了。现在三格只取参考片自己的三个时刻，作用是告诉模型"起手在哪、过程中在哪、收在哪"，动作细节一律交给视频。</p>
    <p class="note">三格直接截自参考片，人物是参考片里的孩子——身份与服装以 <code>Picture 1</code> 为准，提示词里已写死隔离条款。</p>
  </div>
</div>

<h2>二、提示词（左原文 / 右中文）</h2>
{blocks}

<h2>三、与旧版逐项对照</h2>
<table>
  <tr><th style="width:110px">项</th><th>旧版（20261109 已交付）</th><th>本次 r2</th></tr>
  <tr><td class="k">切片窗口</td><td>1.4–6.2 s（姿态速度最密窗）</td><td>0.0–4.9 s（含 0–1.0 s 手到脸侧＋2.0–4.0 s 转身，动作种类最多）</td></tr>
  <tr><td class="k">retention</td><td><code>partially_preserved - cadence and weight shift reused</code></td><td><code>fully_preserved - gesture sequence, amplitude and timing reused</code></td></tr>
  <tr><td class="k">动作写法</td><td>8 条分秒拍点，逐拍写死</td><td>1 句"照 &lt;Video 1&gt; 演"，同幅度同速度同顺序</td></tr>
  <tr><td class="k">文字分工</td><td>入场＋中段＋收势全部由文字管</td><td>文字只管入场 1 句、收势 1 句、隔离、禁令</td></tr>
  <tr><td class="k">分镜图</td><td>8 格（按模板编的拍点）</td><td>3 格（参考片 0.0/2.4/4.9 s 原帧）</td></tr>
  <tr><td class="k">字符数</td><td>2858</td><td>{len(EN)}</td></tr>
</table>

<h2>四、提交前还差什么</h2>
<ol>
  <li>切片：按 0.0–4.9 s 从 <code>_YF95452332动作参考_01.mp4</code> 切 4.9 秒，写进 manifest 与冻结包。</li>
  <li>四张图：<code>场景参考_01</code>（正面模特）、<code>服装细节_正面</code>（平铺）、<b>三格锚点图</b>（替代原分镜）、<code>场景参考_反面</code>（背面模特）。</li>
  <li>模型：<code>minimax-h3-pro-768p</code>，提交前跑 <code>tools/check_fixed_model.py YF95452332</code>。</li>
  <li>交付后：<code>tools/check_audio.py</code>（音轨取源片同起点连取 10 秒、零增益）＋ <code>tools/check_camera.py</code>（p90 1–8 px）。</li>
</ol>
<div class="warn"><b>两个需要你拍板的点</b>：① 分镜从 8 格降到 3 格，是否接受？（4 个图位仍然用满，只是第 3 张不再描述动作）② 本组动作幅度在五组里最低（腕距最高只有 1.24 躯干，没有张臂），想先验证"文字让位给视频"是否有效，第 2 组（腕距 3.42）比第 1 组更容易一眼看出成败。仍按你说的先做第 1 组也完全可以。</div>

</body></html>"""

p = os.path.join(BASE, "第1组_r2_分镜与提示词.html")
open(p, "w", encoding="utf-8").write(HTML)
print(p, len(HTML))
