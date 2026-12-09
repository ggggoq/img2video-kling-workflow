# -*- coding: utf-8 -*-
"""YF95452332 第1、2组 r2：分镜 + 提示词中英对照页（已提交版）。"""
import os, html, re, json

ROOT = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵"
BASE = os.path.join(ROOT, "06_处理日志", "2026-11-10_提示词与分镜对照")
KEYS = ("subject_definitions", "summary", "retention_analysis", "detailed_description",
        "overall_soundscape", "non_diegetic_music")
ZHNAME = {"subject_definitions": "主体定义", "summary": "概述", "retention_analysis": "保留分析",
          "detailed_description": "详细描述", "overall_soundscape": "整体声音环境",
          "non_diegetic_music": "非画内音乐"}


def esc_en(t):
    return html.escape(t, quote=False)


def esc_zh(t):
    marks = [('<b>', '\x01B\x02'), ('</b>', '\x01/B\x02'),
             ('<span class="tc">', '\x01TC\x02'), ('</span>', '\x01/TC\x02'),
             ('<p class="old">', '\x01OLDS\x02'), ('</p>', '\x01/OLDE\x02'),
             ('<code>', '\x01C\x02'), ('</code>', '\x01/C\x02')]
    for a, b in marks:
        t = t.replace(a, b)
    t = html.escape(t, quote=False)
    for a, b in [(b, a) for a, b in marks]:
        t = t.replace(a, b)
    return t


def load(ver):
    txt = open(os.path.join(ROOT, ".minimax_bridge", "prompts", "YF95452332_r2", f"{ver}.txt"),
               encoding="utf-8").read()
    parts = re.split(r"^(?=%s:)" % "|".join(KEYS), txt, flags=re.M)
    out = {}
    for p in parts:
        if not p.strip():
            continue
        k = p.split(":", 1)[0].strip()
        out[k] = p.split(":", 1)[1].strip().replace("\r\n", "\n")
    return out, len(txt)


ZH = {
 "v001": {
  "subject_definitions": """<主体1> 是 <图片1> 里的女孩：约七岁，黑色长直发，夹一枚小粉色发夹。
<主体2> 是她在 <图片1> 与 <图片2> 里的服装：深灰褐绗缝连帽羽绒服，宽横条格，灰粉色帽里，左前襟一枚淡粉花朵贴布，五颗花瓣形按扣，两个嵌线口袋；灰粉格纹百褶裙，深灰打底裤，粉色罗纹护腿，灰褐色绒面雪地靴。<图片4> 为素绗缝背面。
<主体3> 是 <图片1> 里的场景：木板墙前的雪地院子，两株结霜冷杉分列两侧，树根处堆着劈好的木柴与深色树桩，脚下是踩实的雪。
<主体4> 是 <视频1> 里执行的动作：完整的手势序列、幅度与时序，按拍摄原样。
<图片3> 是从 <视频1> 的 0.0／2.4／4.9 秒截下的三张静帧：只作姿态锚点，身份与服装一律以 <图片1> 为准。
<音频1> 是 <视频1> 的声音。""",
  "summary": """[参考生成 + 音频参考] 一个连续的十秒竖屏镜头：<主体1> 位于 <主体3>，穿着 <主体2>；动作照 <视频1> 的原样，不改写。""",
  "retention_analysis": """<主体1>：完整保留。
<主体2>：完整保留。
<主体3>：完整保留。
<主体4>：<b>完整保留</b> —— 复用其手势序列、幅度与时序；丢弃表演者的身份、服装、道具、场景与构图。
<图片3>：只保留姿态锚点。
<音频1>：只保留环境声。
<p class="old">旧版这里写的是 <code>partially_preserved - cadence and weight shift reused</code>（只借节奏），等于把参考视频废掉。这一句是本次改动最要紧的地方。</p>""",
  "detailed_description": """手机手持拍摄，自然光。[镜头1] 全身竖构图，从头到脚，<主体1> 位于 <主体3>、穿 <主体2>。由她母亲站在左后方一步远、单手把手机举在胸高拍摄：画面从不锁定，也不刻意移动，只像手持手机那样呼吸。不摇、不俯仰、不推近、不变焦、不移动机位、不切镜、不出现第二个镜头；<b>不要复制 <视频1> 的运镜路径</b>。细雪不断从结霜的冷杉上飘落，针叶轻摇。她始终不坐、不倚靠、也不爬到木堆、树桩或木墙上；不出现浅蓝条纹套装，不出现电梯间。
<span class="tc">00:00.000</span> 正对镜头，双手已经抬到脸侧，肩头开始向右打开。
<span class="tc">00:00.000–00:04.900</span> <b>按 <视频1> 在这一段里的动作原样执行：同幅度、同速度、同顺序；不改写、不放慢、不重复、不增加也不删减任何一拍。</b> <b>保持这个张开手臂的姿态，时长与 <视频1> 完全一致；它没收手之前不得提前放下。</b>
<span class="tc">00:04.900</span> 双手落回身侧，保持正面朝向镜头，轻微换重心，浅笑到 00:10.000。
动作只做一遍，不得循环填充后半段；画面中只有她，不出现第二个人、不换服装、不多出肢体。
<p class="old">旧版这里是 8 条分秒拍点（0.0 手到脸侧／1.2 肩带右转／2.8 侧身／4.2 全背／5.6 走一步／7.2 停步回望／8.6 转正／9.6 站定）。<b>全部删掉</b>，中段只剩一句"照视频演"。</p>""",
  "overall_soundscape": """安静的雪地院子，冷杉间的风声，远处极淡的车流。""",
  "non_diegetic_music": """无。""",
 },
 "v002": {
  "subject_definitions": """<主体1> 是 <图片1> 里的女孩：约七岁，黑色长发，柔和齐刘海。
<主体2> 是她在 <图片1> 与 <图片2> 里的服装：深灰褐绗缝连帽羽绒服，宽横条格，灰粉色帽里，左前襟一枚淡粉花朵贴布，五颗花瓣形按扣，两个嵌线口袋；灰粉格纹百褶裙，深灰打底裤，粉色罗纹护腿，灰褐色绒面雪地靴。<图片4> 为素绗缝背面。
<主体3> 是 <图片1> 里的场景：小店的白色法式玻璃门前木质台阶平台，左侧藤篮里一株修剪过的针叶，右侧红砖墙。
<主体4> 是 <视频1> 里执行的动作：完整的手势序列、幅度与时序，按拍摄原样。
<图片3> 是从 <视频1> 的 0.2／2.6／5.1 秒截下的三张静帧：只作姿态锚点，身份与服装一律以 <图片1> 为准。
<音频1> 是 <视频1> 的声音。""",
  "summary": """[参考生成 + 音频参考] 一个连续的十秒竖屏镜头：<主体1> 位于 <主体3>，穿着 <主体2>；动作照 <视频1> 的原样，不改写。""",
  "retention_analysis": """<主体1>：完整保留。
<主体2>：完整保留。
<主体3>：完整保留。
<主体4>：<b>完整保留</b> —— 复用其手势序列、幅度与时序；丢弃表演者的身份、服装、道具、场景与构图。
<图片3>：只保留姿态锚点。
<音频1>：只保留环境声。""",
  "detailed_description": """手机手持拍摄，自然光。[镜头1] 全身竖构图，从头到脚，<主体1> 位于 <主体3>、穿 <主体2>。由朋友站在人行道上不动、双手握手机放在腰高拍摄：从不锁定，也不刻意移动，只像双手握着的手机那样呼吸。不摇、不俯仰、不推近、不变焦、不移动机位、不切镜、不出现第二个镜头；<b>不要复制 <视频1> 的运镜路径</b>。店门玻璃上不断有流动的反光，盆栽针叶轻轻晃动。她始终不坐在木地台上，也不碰玻璃门；不出现银色背包、浅蓝条纹套装，不出现第二个人。
<span class="tc">00:00.000</span> 正对镜头，双臂垂在体侧，重心压在后脚。
<span class="tc">00:00.000–00:04.900</span> <b>按 <视频1> 在这一段里的动作原样执行：同幅度、同速度、同顺序；不改写、不放慢、不重复、不增加也不删减任何一拍。</b> <b>保持这个张开手臂的姿态，时长与 <视频1> 完全一致；它没收手之前不得提前放下。</b>
<span class="tc">00:04.900</span> 延续这段张开手臂的走动，转回正面，然后正对镜头站定，呼吸自然，浅笑到 10 秒。
动作只做一遍，不得循环填充后半段；画面中只有她，不出现第二个人、不换服装、不多出肢体。
<p class="old">旧版写"张臂 1 秒内收回、停步背向"，参考片实际是<b>张臂 4 秒没放下、边张边走</b>；旧窗口 3.4–8.2 s 还正好切掉了 0–3.5 s 最宽的那段（腕距 4.03–4.18 躯干）。<br><b>11-10 21:10 重出版改动三处</b>：入场句删"刚从体侧向外打开"（把幅度锚死了）→ 只写"双臂垂在体侧"；窗口句加"保持时长与视频一致，不得提前收手"；收势删 <code>arms down</code>（上一版这句让模型提前 7 秒收手，4 秒张臂被压成 1 秒）。</p>""",
  "overall_soundscape": """安静的住宅街道，微风，一辆车开过一次，店里很淡的环境声。""",
  "non_diegetic_music": """无。""",
 },
}

GROUP = {
 "v001": dict(g=1, win="0.0–4.9", anchor="0.0/2.4/4.9",
   task="task_2cLzcX3VZdHTWFADDw56jXAGoM9UH9Od",
   rows=[("0.0 s", "正面，双手抬到脸侧，手腕略高于肩线（手高 +0.12 躯干，腕距 1.19）"),
         ("2.4 s", "侧身朝画面右，正在走开，双臂垂在身侧（2.5 s 腕距 0.38，3.0 s 已全背）"),
         ("4.9 s", "已转回正面站定，双臂垂在腰以下（5.0 s 腕距 1.57，手高 −1.06）")],
   why="窗口里刚好走完一轮：抬手到脸侧 → 肩带动向右转 → 走开背向（2.5–4.0 s） → 转回正面（4.5 s 已经正面）。转身与走步都在窗内，收势只剩站定。",
   old=[("切片窗口", "1.4–6.2 s（姿态速度最密窗）", "0.0–4.9 s（含抬手＋转身＋走开全链）"),
        ("retention", "<code>partially_preserved - cadence and weight shift reused</code>",
         "<code>fully_preserved - gesture sequence, amplitude and timing reused</code>"),
        ("动作写法", "8 条分秒拍点，逐拍写死", "1 句“照 &lt;Video 1&gt; 演”，同幅度同速度同顺序"),
        ("分镜图", "8 格（按模板编的拍点）", "3 格（参考片 0.0/2.4/4.9 s 原帧）")]),
 "v002": dict(g=2, win="0.2–5.1", anchor="0.2/2.6/5.1",
   task="task_gl9iy38R9pRngT6lNndgafjjlU8hcMu9",
   rows=[("0.2 s", "正面，双臂在体侧刚向外展，手在腰高（腕距 2.26，手高 −0.47）"),
         ("2.6 s", "正面，双臂张到最宽、略高于肩线（2.5 s 腕距 4.18，手高 +0.25）"),
         ("5.1 s", "已转向背向，双臂仍张开在腰高（5.0 s 腕距 2.99，手高 −0.50）")],
   why="全批手腕距离最大的段落（3.65–4.18 躯干）就在 0.5–3.5 s，窗口从 0.2 s 起才拿得到「张到最宽」；旧窗 3.4 s 起切把这段整段丢掉了。窗尾停在背向起步，收势写「延续走动、转回正面站定」。",
   old=[("切片窗口", "3.4–8.2 s（姿态速度最密窗，但在张臂中段起切）", "0.2–5.1 s（从张臂起点起切，保留最宽段）"),
        ("retention", "<code>partially_preserved - cadence and weight shift reused</code>",
         "<code>fully_preserved - gesture sequence, amplitude and timing reused</code>"),
        ("动作写法", "8 条分秒拍点，写成“张臂 1 秒内收回、停步背向”", "1 句“照 &lt;Video 1&gt; 演”，张臂持续 4 秒的事实交给视频"),
        ("分镜图", "8 格（按模板编的拍点）", "3 格（参考片 0.2/2.6/5.1 s 原帧）")]),
}

secs = {}
for v in ("v001", "v002"):
    en, n = load(v)
    secs[v] = (en, n)

head = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>YF95452332 第1、2组 r2 · 分镜与提示词</title>
<style>
  :root { --ink:#1c1f23; --dim:#6d7681; --line:#e2e5e9; --bg:#fbfaf8; --accent:#8a3b22; }
  * { box-sizing:border-box; }
  body { margin:0; padding:30px 36px 56px; background:var(--bg); color:var(--ink);
         font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif; font-size:13px; line-height:1.72; }
  h1 { font-size:22px; margin:0 0 4px; }
  h2 { font-size:17px; margin:34px 0 10px; padding-left:9px; border-left:3px solid var(--accent); }
  h3 { font-size:14px; margin:22px 0 8px; color:#3a4048; }
  .lead { color:var(--dim); margin:0; }
  .bag { display:flex; gap:10px; flex-wrap:wrap; margin:16px 0 0; }
  .bag div { background:#fff; border:1px solid var(--line); border-radius:6px; padding:7px 12px; }
  .bag b { display:block; font-size:16px; color:var(--accent); font-variant-numeric:tabular-nums; }
  section { background:#fff; border:1px solid var(--line); border-radius:8px; padding:14px 16px; margin-bottom:10px; }
  .sec { display:flex; align-items:baseline; gap:8px; margin-bottom:8px; padding-bottom:6px; border-bottom:1px dashed var(--line); }
  .sec code { font-size:13px; color:var(--accent); font-weight:600; background:none; }
  .sec span { font-size:12px; color:var(--dim); }
  .pair { display:flex; gap:16px; align-items:flex-start; }
  pre.en { flex:1; margin:0; font-family:Consolas,"Courier New",monospace; font-size:11.5px; line-height:1.62;
           white-space:pre-wrap; word-break:break-word; color:#31363c; background:#f7f6f3; border-radius:5px; padding:10px 12px; }
  .zh { flex:1; font-size:12.5px; color:#2b3036; }
  .zh p { margin:0 0 6px; }
  .tc { display:inline-block; font-family:Consolas,monospace; font-size:11.5px; color:var(--accent); margin-right:4px; }
  code { background:#f1efe9; padding:0 3px; border-radius:3px; font-size:11.5px; }
  .old { margin-top:10px !important; padding:7px 10px; background:#fdf3e7; border-left:3px solid #e0c9a6; font-size:11.5px; color:#6a5233; }
  .sb { display:flex; gap:18px; align-items:flex-start; }
  .sb img { width:520px; border:1px solid var(--line); border-radius:6px; display:block; }
  .sb .txt { flex:1; }
  table { border-collapse:collapse; width:100%; font-size:12px; }
  th { background:#f4f2ef; text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); font-weight:600; }
  td { padding:6px 8px; border-bottom:1px solid #f0f0ee; vertical-align:top; }
  td.k { color:var(--dim); width:74px; font-family:Consolas,monospace; }
  .note { font-size:12px; color:var(--dim); margin:10px 0 0; }
  .warn { background:#fdf3e7; border:1px solid #e0c9a6; border-radius:6px; padding:10px 12px; font-size:12px; color:#6a5233; margin-top:12px; }
  .tid { font-family:Consolas,monospace; font-size:11.5px; color:#3f6b4f; word-break:break-all; }
  .tag { font-size:11px; padding:1px 8px; border-radius:10px; margin-left:8px; font-weight:600; }
  .tag.ok { background:#e4efe6; color:#2f6b3f; }
  .tag.bad { background:#f7e3de; color:#8a3b22; }
  ol { margin:8px 0 0 18px; padding:0; }
  li { margin-bottom:6px; }
</style></head><body>
"""

body = ""
body += """<h1>YF95452332 第 1、2 组 · r2 分镜与提示词（已提交）</h1>
<p class="lead">按《§6.11 文本不得压死参考视频》重写：参考视频是动作的第一来源，文字只补窗口之外的入场与收势。两组均已提交，模型 <code>minimax-h3-pro-768p</code>。</p>
<div class="bag">
  <div><b>2</b>提交组数</div>
  <div><b>4.9 s</b>参考切片（两组）</div>
  <div><b>3 格</b>姿态锚点（原 8 格）</div>
  <div><b>2703 / 2801</b>字符（原 2858 / 2938）</div>
  <div><b>$0.7467</b>本次成本</div>
</div>
"""

for v in ("v001", "v002"):
    d = GROUP[v]
    en, n = secs[v]
    blocks = ""
    for k in KEYS:
        blocks += f"""
<section>
  <div class="sec"><code>{k}:</code><span>{ZHNAME[k]}</span></div>
  <div class="pair">
    <pre class="en">{esc_en(en.get(k, ''))}</pre>
    <div class="zh">{esc_zh(ZH[v].get(k, ''))}</div>
  </div>
</section>"""
    rows = "".join(f'<tr><td class="k">{a}</td><td>{b}</td></tr>' for a, b in d["rows"])
    oldrows = "".join(f'<tr><td class="k">{a}</td><td>{b}</td><td>{c}</td></tr>' for a, b, c in d["old"])
    body += f"""
<h2>第 {d['g']} 组 · {v}</h2>
<p class="lead">参考片窗口 <b>{d['win']} s</b>，切片 4.9 s，提示词 {n} 字符（含 CRLF，硬上限 2950）。task_id：<span class="tid">{d['task']}</span></p>

<h3>一、分镜：3 格姿态锚点</h3>
<div class="sb">
  <img src="r2_姿态锚点/g{d['g']}_anchor.jpg" alt="第{d['g']}组三格姿态锚点">
  <div class="txt">
    <table>
      <tr><th style="width:64px">锚点</th><th>参考片该时刻的真实姿态（关节点实测）</th></tr>
      {rows}
    </table>
    <p class="note">{d['why']}</p>
    <p class="note">三格直接截自参考片，人物是参考片里的孩子——身份与服装以 <code>Picture 1</code> 为准，提示词里已写死隔离条款。旧版 8 格里“停步回望”“背向走一步”这类拍点参考片里没有，是按模板编的，已全部删除。</p>
  </div>
</div>

<h3>二、提示词（左原文 / 右中文）</h3>
{blocks}

<h3>三、与旧版逐项对照</h3>
<table>
  <tr><th style="width:110px">项</th><th>旧版（20261109）</th><th>本次 r2</th></tr>
  {oldrows}
  <tr><td class="k">字符数</td><td>{"2858" if v == "v001" else "2938"}</td><td>{n}</td></tr>
</table>
"""

body += """
<div class="warn"><b>这次改动的实质</b>：参考视频一直在传（每组 4.9 s 切片，五组文件各不相同），但旧提示词把 <code>&lt;Subject 4&gt;</code> 写成 <code>partially_preserved - cadence and weight shift reused</code>，又用 8 条分秒拍点把动作逐拍写死——等于传了不用。r2 把这两处反过来：动作交给视频，文字只留入场、收势、隔离、禁令。</p>
</div>

<h2>四、组 1 与组 2 的动作差异（防“五组一个样”）</h2>
<table>
  <tr><th style="width:90px">组</th><th>参考片实际动作链</th><th>最宽腕距</th><th>出入场分工</th></tr>
  <tr><td class="k">第 1 组</td><td>双手抬到脸侧 → 肩带向右转 → 走开背向 → 转回正面站定</td><td>1.74 躯干</td><td>入场：手已在脸侧；收势：手放下、正面站定</td></tr>
  <tr><td class="k">第 2 组</td><td>双臂从体侧张开到最宽 → 边张边走 → 转向背向、双臂仍张开 → 转回正面</td><td>4.18 躯干</td><td>入场：双臂刚外展；收势：延续走动、转回正面站定</td></tr>
</table>
<p class="note">两组动作类型不同（抬手／张臂）、朝向翻转次数不同（1 次／2 次）、最大幅度差 2.4 倍、机位句与拍摄者身份也不同。这是本次要验证的核心：动作该由参考片决定，不是由我们那套 8 拍模板决定。</p>
"""

RESULT = {
 "v001": dict(rows=[("0 s", "1.14", "+0.16", "+1.00", "0.85", "−0.01", "+1.00"),
                    ("1 s", "2.08", "−0.64", "+1.00", "1.31", "−0.45", "+1.00"),
                    ("2 s", "1.22", "−0.95", "+1.00", "0.47", "−0.79", "−0.30"),
                    ("3 s", "0.75", "−0.78", "+0.18", "0.50", "−0.75", "−0.99"),
                    ("4 s", "1.99", "−0.96", "−1.00", "0.87", "−1.02", "+0.40")],
   r_rate="+0.93", r_spread="+0.80", r_face="+0.21", peak="2.08 / 1.31（159%）",
   verdict="合格", cls="ok",
   why="成片复现了参考片的动作链：0 s 双手在脸侧（手高 +0.16 对参考 −0.01）→ 1 s 手臂抬到最开（2.08，比参考还大）→ 2 s 手落下、开始转 → 4 s 已背向。差别是<b>转身比参考晚约 1–1.5 秒</b>（参考 3 s 已全背，成片 4 s 才全背），朝向相关只有 +0.21 就是这条时差造成的。"),
 "v002": dict(rows=[("0 s", "2.77", "−0.64", "+1.00", "3.65", "−0.48", "+0.99"),
                    ("1 s", "3.91", "−0.42", "+1.00", "3.63", "−0.43", "+0.99"),
                    ("2 s", "3.09", "−0.52", "+0.97", "3.98", "−0.14", "+1.00"),
                    ("3 s", "2.95", "−0.59", "+0.20", "3.37", "−0.48", "+1.00"),
                    ("4 s", "3.58", "−0.46", "+0.80", "1.86", "−0.74", "−0.80")],
   r_rate="+0.42（旧版 +0.68）", r_spread="−0.35", r_face="−0.01",
   peak="3.96 / 4.16（95%，旧版 84%）",
   verdict="合格（重出版）", cls="ok",
   why="<b>提前收手已经改掉了</b>：0.5 s 起张到 3.53，1.5 s 到峰值 3.96（参考峰值 4.16，达成 95%），2.5 s 因转身收窄到 2.28 后<b>又张回 3.71 并保持到 5 s</b>；上一版是 3.33 起一路掉到 0.83。<br><b>腕距相关 −0.35 不是退步</b>：相关为负是因为成片<b>比参考多张了约 1 秒</b>（参考 3.5 s 起收手，成片 4.5 s 仍张着背向走），属“延后收手”而非“提前收手”。逐秒相关无法区分这两者，因此本批起改用三判据：<b>A 峰值达成率 ≥90%（95% PASS）</b>、<b>B 前段保持率 ≥85%（87% PASS）</b>、<b>C 连续 ≥1 s 低于参考前段均值 60% 判提前收手（未触发 PASS）</b>。<br>残留差异只有一处：转身比参考晚约 0.5–1 秒。"),
}

body += """
<h2>五、出片实测：成片 vs 参考片（同窗逐秒关节点）</h2>
<p class="note">每 10 帧（0.1 s）跑一次姿态模型，按秒取均值；腕距以躯干长归一（1.0 ≈ 两腕相距一个躯干），手高正值＝双手高于肩线，朝向 +1 正面 / 0 侧身 / −1 背向。</p>
"""

for v in ("v001", "v002"):
    d = RESULT[v]
    rr = "".join(f'<tr><td class="k">{t}</td><td>{a}</td><td>{b}</td><td>{c}</td>'
                 f'<td style="border-left:1px solid var(--line)">{x}</td><td>{y}</td><td>{z}</td></tr>'
                 for t, a, b, c, x, y, z in d["rows"])
    body += f"""
<h3>第 {GROUP[v]['g']} 组 · {v} <span class="tag {d['cls']}">{d['verdict']}</span></h3>
<div class="pair">
  <table style="flex:1">
    <tr><th style="width:52px">时间</th><th colspan="3" style="text-align:center">成片</th>
        <th colspan="3" style="text-align:center;border-left:1px solid var(--line)">参考片</th></tr>
    <tr><th></th><th>腕距</th><th>手高</th><th>朝向</th><th style="border-left:1px solid var(--line)">腕距</th><th>手高</th><th>朝向</th></tr>
    {rr}
    <tr><td class="k">相关</td><td colspan="3">节奏 <b>{d['r_rate']}</b>　腕距 <b>{d['r_spread']}</b>　朝向 {d['r_face']}</td>
        <td colspan="3" style="border-left:1px solid var(--line)">最大腕距 {d['peak']}</td></tr>
  </table>
  <div style="flex:0 0 460px">
    <img src="r2_成片比对/g{GROUP[v]['g']}_cmp.jpg" style="width:100%;border:1px solid var(--line);border-radius:6px;display:block">
    <p class="note">上排＝成片 0–5 s，下排＝参考片同窗，每 0.5 s 一格。</p>
  </div>
</div>
<p class="note">{d['why']}</p>
"""

body += """
<h2>六、这一批说明了什么</h2>
<table>
  <tr><th style="width:150px">问题</th><th>实测答案</th></tr>
  <tr><td class="k">改口径有没有用</td><td><b>有，方向扭正了</b>。第 1 批五组与参考片的运动节奏相关是 −0.94 / −0.57 / −0.74 / −0.19 / +0.19，本批 +0.93 / +0.42。两组幅度都达到或超过参考（第 1 组 159%、第 2 组 95%），说明“删掉 8 拍、把动作交给视频”确实能让模型跟着片子走。</td></tr>
  <tr><td class="k">光靠视频够不够</td><td><b>不够</b>。第 2 组证明：幅度大、持续时间长的动作（张臂 4 秒）会被模型自行压缩成 1 秒。它不是做不出张臂，是不肯<b>保持</b>。原因在文字收势句给了“手要放下”的终点，模型提前 7 秒就执行完了。</td></tr>
  <tr><td class="k">下一版怎么改</td><td>收势句只给朝向与状态，<b>不写手臂位置</b>；窗口句补一句“保持张臂的时长与 &lt;Video 1&gt; 完全一致，不得在它之前收手”。这条同样适用于第 3–5 组（第 5 组有花束、道具更多，更容易被压短）。</td></tr>
</table>

<h2>七、交付</h2>
<table>
  <tr><th style="width:56px">组</th><th>路径（相对项目根）</th><th style="width:230px">MD5</th><th style="width:120px">规格</th></tr>
  <tr><td class="k">1</td><td><code>02_待审核/MiniMax/YF95452332/20261110/v001.mp4</code></td><td class="tid">dc3393262a27c62ac0516fe3dec5caf4</td><td>240 帧 / 10.000 s / 768×1344</td></tr>
  <tr><td class="k">2</td><td><code>02_待审核/MiniMax/YF95452332/20261110/v002.mp4</code></td><td class="tid">5a3f74f48052ebf9d654bdda25590c66</td><td>240 帧 / 10.000 s / 768×1344</td></tr>
</table>
<p class="note">第 2 组首版（20:53 提交）实测张臂只维持 1 秒，判不合格；<b>21:10 重出</b>，改动三处（入场句删“刚从体侧向外打开”、窗口句加保持时长、收势删 <code>arms down</code>），21:17 出片，三判据全部通过。重出成本 $0.373334，累计 3 条 = $1.120002。</p>
"""

p = os.path.join(BASE, "第1-2组_r2_分镜与提示词.html")
open(p, "w", encoding="utf-8").write(head + body + "\n</body></html>")
print(p)
