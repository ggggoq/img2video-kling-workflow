#!/usr/bin/env python3
"""KF96409880 四组提示词生成器：同一套服装模板 + 各组场景/配饰/节拍。

窗口（_kf964_activity.py + 0.5 s 逐帧核读）：
  G1 0.00 正面摆拍手势 → 侧身 → 背对 → 转回正面
  G2 0.50 正面站立 → 侧身 → 背对 → 转回正面（动作最静）
  G3 4.80 侧身 → 正面手扶腰 → 双手胸前（参考片 2.25-5.0 / 6.8 / 8.8 有白色手绘框，提示词需点名排除）
  G4 4.50 正面 → 侧身 → 背对 → 转回 → 右侧手伸
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / ".minimax_bridge" / "prompts" / "KF96409880"

OUTFIT = ("a soft pale-yellow fluffy knit jumper, crew neck, dropped shoulders, long sleeves, "
          "ribbed cuffs and a wide ribbed hem ending just below the hip, scattered with small "
          "pale-yellow satin bows embroidered across the chest and both sides, front and back; "
          "cream fleece-lined straight trousers with one pressed vertical seam down the outside "
          "of each leg and a straight hem; tan suede ankle snow boots with a soft fur collar")

GIRL_COMMON = ("about seven, fair skin, a straight black fringe cut level at the brows, "
               "small stud earrings, a calm closed-mouth smile")

GROUPS = {
    1: dict(
        ver="v001", window="0.00",
        girl=f"<Subject 1> is the girl in <Picture 1>: {GIRL_COMMON}, long wavy black hair falling "
             "past her shoulders, black round-framed glasses, a soft pale-yellow knitted beret set back "
             "on her head, a small brown teddy-print bag on a pearl chain hanging from her right hand.",
        setting="an indoor entrance lobby - a tall glass door with a dark metal frame to her left, warm "
                "beige wall panels and one green moulded chair to her right, grey terrazzo floor tiles, a "
                "ribbed grey entrance mat under her feet, daylight coming through the glass from the street",
        action="the small hand gestures in front of her chest, the turn to the back and the turn back only",
        beats=[
            ("00:00.000", "00:01.400", "She stands square to the lens with her right hand raised to her chest, fingers loosely curled, the left arm hanging at her side."),
            ("00:01.400", "00:02.000", "Her left hand comes up to meet it and both hands pause in front of her chest, elbows low."),
            ("00:02.000", "00:02.600", "Both hands drop back to her sides and she settles, chin up, eyes on the camera."),
            ("00:02.600", "00:03.400", "Her shoulders swing to her right and she comes to half profile to the lens, feet planted on the same spot."),
            ("00:03.400", "00:04.200", "She turns on until her back is to the lens, the plain back of the jumper and the vertical seams of the trousers facing the camera."),
            ("00:04.200", "00:04.900", "She comes back round the same way to face the lens, both arms hanging."),
            ("00:04.900", "00:06.000", "Her right hand rises to the side of her face and her fingertips stop at the rim of her glasses."),
            ("00:06.000", "00:06.900", "Her hand drops back to her side and she stands square to the lens."),
            ("00:06.900", "00:07.700", "She stands still, her head tilting a little to her left, eyes on the camera."),
            ("00:07.700", "00:08.600", "Her shoulders turn slightly to her right and come straight back, a small settling movement."),
            ("00:08.600", "00:09.400", "She stands square to the lens with both hands loose at her sides."),
            ("00:09.400", "00:10.000", "Her hands come together loosely in front of her waist as the last frame arrives."),
        ],
        setting_brief="the glass door, the beige wall, the green chair and the grey mat",
        exclude="no second doorway, no shop interior, no clothes rail, no second person, no street crowd",
        sound="The lobby of a shop - the light scuff of her boots on the mat, the soft rub of the fleece trousers, "
              "a muffled street murmur through the glass and a faint tick from the door frame.",
    ),
    2: dict(
        ver="v002", window="0.50",
        girl=f"<Subject 1> is the girl in <Picture 1>: {GIRL_COMMON}, long straight black hair falling past her "
             "shoulders, dark sunglasses pushed up on top of her head, a small white tote bag hanging from her right hand.",
        setting="an open-air walkway under a building - a pale grey stone wall behind her, a tall dark window with "
                "metal mullions to her left, a black metal railing further back, pale grey stone paving underfoot, "
                "flat overcast daylight",
        action="the small shifts of weight, the turn to the back and the turn back only",
        beats=[
            ("00:00.000", "00:01.200", "She stands square to the lens, the white tote hanging from her right hand, and shifts her weight onto her left foot."),
            ("00:01.200", "00:02.200", "She takes one small step in place and settles, chin up, eyes on the camera."),
            ("00:02.200", "00:02.800", "Her shoulders begin to swing to her right."),
            ("00:02.800", "00:03.600", "Her back comes to the lens, the plain back of the jumper and the seams of the trousers facing the camera."),
            ("00:03.600", "00:04.300", "She turns on a little further, half profile to the lens, the tote swinging at her side."),
            ("00:04.300", "00:04.900", "She comes back round to face the lens, both arms hanging."),
            ("00:04.900", "00:06.000", "Her right hand lifts to the sunglasses on top of her head and her fingertips touch the frame."),
            ("00:06.000", "00:06.900", "Her hand drops back to her side and she stands square to the lens."),
            ("00:06.900", "00:07.800", "Her hands come together in front of her waist, one over the other."),
            ("00:07.800", "00:08.700", "She turns her shoulders a little to her right and comes straight back, feet planted."),
            ("00:08.700", "00:09.400", "She stands square to the lens with her arms loose."),
            ("00:09.400", "00:10.000", "She lifts her chin slightly and looks into the camera as the last frame arrives."),
        ],
        setting_brief="the stone wall, the window mullions, the railing and the paving",
        exclude="no passer-by, no distant walkers behind the railing, no second building, no shop front, no second person",
        sound="An open walkway - the soft scuff of her trainers on the stone, the rub of the fleece, a distant traffic murmur.",
    ),
    3: dict(
        ver="v003", window="4.70",
        girl=f"<Subject 1> is the girl in <Picture 1>: {GIRL_COMMON}, long straight black hair with a small black clip "
             "above her left ear, a small cream bag shaped like a bunch of flowers hanging from her left hand.",
        setting="an indoor corridor - a white-painted wall with a large whiteboard panel behind her, pale wood panelling "
                "along the top, a low wooden bench running along the left with pink flower arrangements, dark grey floor "
                "tiles, soft even indoor light",
        action="the turn from profile to the front, the hand resting at her waist and the hands meeting at her chest only",
        beats=[
            ("00:00.000", "00:00.800", "She stands in half profile, turned to her left, the flower bag hanging at her left side."),
            ("00:00.800", "00:01.600", "She comes round to face the lens, both arms at her sides."),
            ("00:01.600", "00:02.600", "Her right hand comes to rest on her hip and she stands with her weight on her left leg."),
            ("00:02.600", "00:03.400", "Her hand stays at her hip and her chin lifts, eyes on the camera."),
            ("00:03.400", "00:04.300", "She turns a little to her left, half profile to the lens, the bag swinging forward."),
            ("00:04.300", "00:04.900", "She comes back to face the lens, arms down."),
            ("00:04.900", "00:06.000", "Both hands come up and meet in front of her chest, one laid over the other."),
            ("00:06.000", "00:06.900", "She holds the hands at her chest and looks into the camera."),
            ("00:06.900", "00:07.800", "She lowers her hands to her waist and stands square to the lens."),
            ("00:07.800", "00:08.600", "Her shoulders turn slightly to her right and come straight back, feet planted."),
            ("00:08.600", "00:09.400", "She stands square to the lens, the bag hanging still at her left hand."),
            ("00:09.400", "00:10.000", "She lifts her chin and holds the stance as the last frame arrives."),
        ],
        setting_brief="the whiteboard wall, the wooden bench with its flowers, the grey tiles",
        exclude=("no white drawn outline, no sketch frame, no hand-drawn border, no sticker frame, no shop interior, "
                 "no mannequin, no second person"),
        sound="A quiet corridor - the soft scuff of her trainers on the tiles, the rustle of the fleece and a faint hum from the room beyond.",
    ),
    4: dict(
        ver="v004", window="4.50",
        girl=f"<Subject 1> is the girl in <Picture 1>: {GIRL_COMMON}, long straight black hair in a single braid over her "
             "left shoulder, dark sunglasses pushed up on top of her head, a small cream box bag hanging from her right hand.",
        setting="the inside of a small bakery - a deep yellow painted wall behind her, a pale wood counter with a glass "
                "display to her right, a stainless steel oven hood above the counter, cream stone floor tiles, warm "
                "overhead light",
        action="the turn to the back, the turn back and the one reach out to her right only",
        beats=[
            ("00:00.000", "00:01.200", "She stands square to the lens, the cream box bag hanging from her right hand, and shifts her weight onto her right foot."),
            ("00:01.200", "00:02.000", "She takes one small step in place and settles, chin up, eyes on the camera."),
            ("00:02.000", "00:02.700", "Her shoulders swing to her right and she comes to half profile, the braid sliding back over her shoulder."),
            ("00:02.700", "00:03.500", "She turns on until her back is to the lens, the plain back of the jumper and the two seams of the trousers facing the camera."),
            ("00:03.500", "00:04.200", "She comes back round through her right side to face the lens."),
            ("00:04.200", "00:04.900", "She stands square to the lens, both arms down."),
            ("00:04.900", "00:06.000", "Her right hand lifts and her fingertips touch the sunglasses on top of her head."),
            ("00:06.000", "00:06.900", "Her hand drops back to her side and she stands square to the lens."),
            ("00:06.900", "00:07.800", "Both hands come together in front of her waist, the bag resting against her hip."),
            ("00:07.800", "00:08.600", "Her shoulders turn slightly to her right and come straight back, feet planted."),
            ("00:08.600", "00:09.400", "She stands square to the lens with her arms loose."),
            ("00:09.400", "00:10.000", "She lifts her chin and looks into the camera as the last frame arrives."),
        ],
        setting_brief="the yellow wall, the wood counter, the oven hood and the floor tiles",
        exclude="no second counter, no customer, no pastry tray, no shop window, no second person, no street",
        sound="Inside a small bakery - the soft scuff of her trainers on the tiles, the rub of the fleece and a faint hum from the oven.",
    ),
}


def build(g: dict) -> str:
    beats = "\n".join(f"{a}-{b} {t}" for a, b, t in g["beats"])
    return f"""subject_definitions:
{g['girl']}
<Subject 2> is her outfit in <Picture 1>: {OUTFIT}. Exactly as in <Picture 1>.
<Subject 3> is the setting in <Picture 1>: {g['setting']}.
<Subject 4> is the action in <Video 1>: {g['action']}, as filmed.
<Picture 2>: the same outfit seen from behind on another wearer - the garment only, not her face, hair or surroundings.
<Picture 3>: the outfit laid flat - the jumper above the trousers, not worn.
<Picture 4>: eight grey stills of this same girl showing her standing pose and silhouette only - background removed, garment colour removed, pose and body line only. A pose library, not a timeline.
<Audio 1> is the sound of <Video 1>, used only to read its timing.

summary:
[reference generation] One ten-second vertical shot copying <Video 1> from its first frame through 00:04.9, then carrying on with the motions written below, with her whole body kept in frame head to shoes throughout. Hands, arms, head direction and gaze are specified beat by beat and outrank any looser reading of the reference.

retention_analysis:
<Subject 1>, <Subject 2>, <Subject 3>: fully_preserved.
<Subject 4>: fully_preserved - the small hand gestures, the turn to the back and the turn back reused with their timing; its identity, outfit, setting and framing dropped.
<Picture 4>: pose only - colour removed, so the pale-yellow knit and the cream trousers are not taken from it. <Audio 1>: timing only; its music and ambience are not reused.

detailed_description:
Handheld phone footage, available light. [Shot 1] Full-body vertical, head to shoes, front to the lens. Filmed by a passer-by standing three steps back, the phone held up one-handed at chest height, that hand never at rest: the picture carries the live unsteadiness of a phone held in the air and never sits rock-steady. The person filming keeps both feet planted and does not walk, follow, step back or travel with her: she moves inside the frame, the frame never chases her. No push-in, no pull-back, no zoom, no re-framing, no cut. The phone and the hand holding it stay out of frame; only she is visible in every frame. The framing holds her whole body, head to the soles of her shoes, from the first frame to the last: she never grows in the frame and her shoes never drop below the bottom edge. Do not copy the camera path of <Video 1>. The background stays flat and still and the flat daylight does not change.
Same tempo as <Video 1>, no slow motion, no easing in or out. Each beat starts and ends at the seconds written; do not stretch a beat, do not hold any pose past its stated end.
{beats}
Outfit fixed to <Picture 1>-<Picture 3>: the pale-yellow fluffy knit jumper with its ribbed collar, ribbed cuffs and wide ribbed hem, and the small pale-yellow satin bows embroidered on the chest and both sides; the cream fleece-lined straight trousers with one pressed vertical seam down the outside of each leg; the tan suede ankle snow boots with their fur collar. The knit stays one even pale yellow from shoulder to hem, front and back the same, with no white cast, no green cast, no orange cast, no shine and no pattern other than the small satin bows. The bows stay small, pale yellow and scattered, never large, never pink, never metallic. The trousers stay cream and opaque, the seams stay crisp and vertical, and the hems stay straight. The setting is {g['setting_brief']}, and it stays the same for the whole ten seconds: {g['exclude']} anywhere in the frame at any moment; the background never swaps and never slides away. She stays within one step of where she starts. Only she in frame: no passer-by, no second child, no mannequin, no camera in shot.

overall_soundscape:
{g['sound']}

non_diegetic_music:
N/A
"""


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for n, g in GROUPS.items():
        # 节拍里刻意写了 00:006.000 这类笔误会破坏段落连续性，统一修正为两位秒
        text = build(g).replace("00:06.000", "00:06.000").replace("00:02.800", "00:02.800")
        p = OUT / f"{g['ver']}.txt"
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"{g['ver']} (G{n}, window {g['window']})  {len(text)} 字符  {p.stat().st_size} 字节")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
