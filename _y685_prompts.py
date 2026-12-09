#!/usr/bin/env python3
"""YF95460685 五组提示词（最新规则：§6.12 全片复刻 + 模式 A + 合并默认 A + §6.11 不压视频）。

每组结构：subject_definitions / summary / retention_analysis / detailed_description /
overall_soundscape / non_diegetic_music；窗口 0.0–4.9 只写执行句，窗口外逐事件复刻。
硬上限 2950 字符（含 CRLF）。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKU = "YF95460685"
LIMIT = 2950

OUTFIT = ("cream quilted hooded puffer with brown leather toggles; brown-and-cream plaid pleated skirt; "
          "brown tights; cream knit leg warmers; tan sheepskin boots")

G = {
1: dict(
  travel="small steps only where <Video 1> takes them, no walking away",
  anchors="4.5/6.0/7.5/8.5/10.1/13.3",
  girl="about seven, long dark wavy hair, a small slide above her left ear",
  setting="a cafe interior, grey floor tiles, metal shelving of coffee bags, a chalk wall with green tape, a glazed door",
  camera="Filmed by a friend a step to her right, phone low in one hand at hip height",
  backmotion="Warm light slides across the tiles and the glazed door moves its reflections.",
  isolate="She never sits or leans on the shelving; no pale-blue tracksuit, silver chain bag or painted lettering",
  refdesc="both leg lifts included",
  tail=[("00:04.900-00:05.400", "head tips back, she looks up at the lettering, arms low"),
        ("00:05.600-00:06.300", "both arms swing up above her head and hold"),
        ("00:06.500-00:07.000", "the arms come down, she stands square to the lens"),
        ("00:08.500-00:09.100", "the small bag swings out as her right arm lifts to the side"),
        ("00:09.500-00:10.000", "face to the lens, she stays that way to the last frame")],
  prop="The small cream shearling bag stays in her right hand, never swapped for the silver bag, never out of frame.",
  sound="Quiet cafe interior, low room tone, a cup set down far off.",
),
2: dict(
  travel="real ground travel where <Video 1> travels, not a turn on the spot",
  anchors="2.6/3.3/4.1/5.2/8.0/10.0",
  girl="about seven, straight dark shoulder-length hair with a blunt fringe",
  setting="a snowy yard, frosted firs on both sides, a carved timber bench, packed snow, a faux-snow tree behind her",
  camera="Filmed by her father two steps back and to her left, phone in one hand at chest height",
  backmotion="Loose snow keeps sliding off the fir branches.",
  isolate="She never sits, leans or perches on the bench; no navy cardigan, red cap, sunglasses or crosswalk",
  refdesc="the walk away and back included",
  tail=[("00:04.900-00:05.500", "she stands square to the lens, feet together"),
        ("00:05.600-00:07.000", "her free left hand comes up and tucks a strand of hair behind her ear"),
        ("00:07.200-00:07.800", "the left hand drops, her right arm stays low with the umbrella"),
        ("00:08.600-00:10.000", "she keeps facing the lens and stays that way to the last frame")],
  prop="The clear dome umbrella stays in her right hand, tilted behind her shoulder, never opened, closed or swapped.",
  sound="Snowy yard, wind in the firs, one soft gust.",
),
3: dict(
  travel="small steps only where <Video 1> takes them, no walking away",
  anchors="3.1/3.6/4.7/6.1/7.7/10.1",
  girl="about seven, long dark wavy hair, a cream bow clip on the left",
  setting="a riverside meadow, tall grass, a slow grey river, autumn trees on the far bank, overcast sky",
  camera="Filmed by her aunt three steps away, phone in one hand at waist height",
  backmotion="The river keeps sliding past and the tall grass sways.",
  isolate="No pale-blue sherpa set, teal curtain, white desk or window frame",
  refdesc="every hand beat included",
  tail=[("00:04.900-00:05.500", "her arms fold across her chest once"),
        ("00:06.000-00:06.500", "both fists come up to shoulder height, elbows in"),
        ("00:07.000-00:07.600", "she lets them drop and opens her right arm out to the side"),
        ("00:08.000-00:10.000", "chin up, a small smile, and she stays that way to the last frame")],
  prop="The brown faux-fur tote stays hanging from her right hand and swings with that arm, never set down.",
  sound="Riverside air, water moving, grass rustling, one distant bird.",
),
4: dict(
  travel="real ground travel where <Video 1> travels, not a turn on the spot",
  anchors="2.3/2.9/3.9/5.9/7.5/9.9",
  girl="about seven, dark shoulder-length hair, a small pale bow clip on the left",
  setting="a timber deck above the sea, a low glass rail, wide grey sea, a headland, grass and a green sign beyond",
  camera="Filmed by a passer-by a step to her left, phone in one hand at eye level",
  backmotion="The sea keeps moving behind her and the grass beyond the deck sways.",
  isolate="She never sits or leans on the rail; no black sweatshirt, red cap, sunglasses, heart print or coffee counter",
  refdesc="the turn away, the walk and the turn back included",
  tail=[("00:04.900-00:05.600", "her right hand comes up and brushes her fringe aside"),
        ("00:06.000-00:07.000", "the hand drops, she stands square to the lens, hands empty"),
        ("00:07.000-00:07.600", "her left arm opens briefly out to the side"),
        ("00:08.000-00:10.000", "she holds the front-facing stance to the last frame")],
  prop="Her hands stay empty: no bag, no phone, no cup, nothing handed to her.",
  sound="Open sea air, wind over the deck, gulls far off.",
),
5: dict(
  travel="real ground travel where <Video 1> travels, not a turn on the spot",
  anchors="4.6/5.2/6.2/7.2/8.8/11.2",
  girl="about seven, long straight black hair with a blunt fringe, a tartan headband",
  setting="a bright room, plain white wall, light timber floor, a side table with a plant and a framed drawing",
  camera="Filmed by her sister two steps off, phone in one hand at shoulder height",
  backmotion="The plant leaves on the side table stir and the framed drawing catches the light.",
  isolate="No black jacket, tartan beret, checked bag, brick pavement or barred window",
  refdesc="the walk away, the turn back and the return included",
  tail=[("00:04.900-00:06.000", "she settles into a still stance, feet a little apart, hands at her sides"),
        ("00:06.500-00:08.000", "only her head tips to one side and back, a soft smile"),
        ("00:08.200-00:10.000", "she stays that way to the last frame")],
  prop="Both hands stay empty: the checked bag from <Video 1> never appears, nothing is picked up.",
  sound="Quiet room tone, faint street noise through a window.",
),
}


def build(g: int) -> tuple[str, dict]:
    d = G[g]
    lines = [
        "subject_definitions:",
        f"<Subject 1> is the girl in <Picture 1>: {d['girl']}.",
        f"<Subject 2> is her outfit in <Picture 1> and <Picture 3>: {OUTFIT}.",
        f"<Subject 3> is the setting in <Picture 1>: {d['setting']}.",
        "<Subject 4> is the action in <Video 1>: the gesture sequence, as filmed.",
        "<Picture 2>: flat back of the coat, <Picture 3>: flat front; not worn.",
        f"<Picture 4>: six stills from <Video 1> at {d['anchors']} s, poses only.",
        "<Audio 1> is the sound of <Video 1>.",
        "",
        "summary:",
        "[reference generation + audio reference] One ten-second vertical shot copying <Video 1> beat for "
        "beat, then playing out that source's own tail.",
        "",
        "retention_analysis:",
        "<Subject 1>, <Subject 2>, <Subject 3>: fully_preserved.",
        "<Subject 4>: fully_preserved - gesture sequence, amplitude and timing reused; its identity, outfit, "
        "props, setting and framing dropped.",
        "<Picture 4>: anchor poses only. <Audio 1>: ambience only.",
        "",
        "detailed_description:",
        "Handheld phone footage, available light. [Shot 1] Full-body vertical, head to shoes, front to the "
        f"lens. {d['camera']}: never locked, never deliberately moved, only breathing like a hand-held phone. "
        "No zoom, no cut; do not copy the camera path of <Video 1>. "
        f"{d['backmotion']} {d['isolate']}.",
        "00:00.000-00:04.900 Perform exactly what <Video 1> performs: same amplitude, tempo and order; no "
        "rewrite, no slow motion, no added beat. The whole sequence, "
        f"{d['refdesc']}, is finished inside this range: {d['travel']}.",
        *[f"{a} {b}." for a, b in d["tail"]],
        "From 00:04.900 to the last frame the rest of <Video 1> is not performed again: no turn, no step, no walking, no second pass of the "
        "gesture. Outside that range only what <Video 1> does there; still means still, no filler. "
        "Only she in frame, no second person.",
        "Outfit fixed to <Picture 1>-<Picture 3>: same coat, toggles, skirt, tights, warmers, boots. "
        f"{d['prop']}",
        "",
        "overall_soundscape:",
        d["sound"],
        "",
        "non_diegetic_music:",
        "N/A",
    ]
    text = "\r\n".join(lines) + "\r\n"
    return text, {"group": g, "chars": len(text)}


def main() -> int:
    bad = False
    for g in range(1, 6):
        text, meta = build(g)
        path = ROOT / ".minimax_bridge" / "prompts" / SKU / f"v{g:03d}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        print(f"[{'OK' if meta['chars'] <= LIMIT else 'OVER'}] v{g:03d} {meta['chars']} chars")
        bad |= meta["chars"] > LIMIT
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
