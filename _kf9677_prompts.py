#!/usr/bin/env python3
"""KF96467710 四组提示词生成（统一模板 + 四组变量）。

款：粉色木耳边半高领针织打底 + 黑色阔腿卫裤（左大腿白色线描小兔刺绣、背面两个后贴袋）
    + 裸粉色平底乐福鞋。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKU = "KF96467710"

OUTFIT = (
    "a pale dusty-pink fine-knit long-sleeve top, mock neck finished with a soft lettuce ruffle, "
    "long sleeves ending in the same small ruffle at the cuff, slim through the body, cropped just "
    "below the waist, the knit smooth and plain; black wide-leg sweatpants with an elasticated "
    "smocked waistband, two slanted side pockets, a straight wide leg to the ankle and two plain "
    "patch pockets on the back, with one white line-art rabbit embroidered on the front of her left "
    "thigh and two small white motifs near the bottom of the right leg; blush-pink flat slip-on "
    "shoes with a rounded toe"
)

G = {
    1: dict(
        window="4.00",
        girl=("about eight, fair skin, black hair parted and braided into a crown across the top with "
              "two braids falling in front of her shoulders, small gold stud earrings, a soft "
              "closed-mouth smile, a small burgundy floral-print top-handle bag hanging from her left hand"),
        outfit=OUTFIT,
        setting=("an outdoor garden lane - a tall cream rendered arch pilaster on her left, a beige wall "
                 "and a timber fence panel behind her, a wide dark reddish-brown timber gate with a black "
                 "metal frame on her right, a bed of white pebbles along the foot of the wall, large pale "
                 "grey stone paving underfoot, flat overcast daylight"),
        short="the arch pilaster, the beige wall, the dark timber gate, the white pebbles and the grey paving",
        neg="no glass door, no shop front, no street, no second wall",
        beats=[
            ("00:00.000", "00:00.700", "She stands a little turned from the lens, her right hand loose at her side, her weight on her right foot."),
            ("00:00.700", "00:01.600", "Her shoulders swing to her right and she comes round on the spot to half profile, her back beginning to show."),
            ("00:01.600", "00:02.400", "She turns on until her back is to the lens, the plain pink back of the top and the two back pockets of the black trousers facing the camera."),
            ("00:02.400", "00:02.900", "She stands with her back to the lens, feet planted, a small settling of her shoulders."),
            ("00:02.900", "00:03.900", "She comes back round the same way to half profile, arms hanging."),
            ("00:03.900", "00:04.900", "She finishes the turn to face the lens, her feet staying on the same paving stones."),
            ("00:04.900", "00:05.600", "She stops square to the lens, one small step in place, chin up."),
            ("00:05.600", "00:06.600", "Both hands rise to the sides of her head and her palms rest against her hair beside her ears."),
            ("00:06.600", "00:07.400", "Her hands slide down her hair and drop back to her sides."),
            ("00:07.400", "00:08.400", "She opens both arms out to the sides at hip height, palms forward, and holds them there."),
            ("00:08.400", "00:09.200", "Her arms come back down and she stands square to the lens."),
            ("00:09.200", "00:10.000", "She settles, chin up, eyes on the camera, as the last frame arrives."),
        ],
        sound="An outside garden lane - the scuff of her shoes on the stone paving, a light breeze in the shrubs and a faint distant street murmur.",
    ),
    2: dict(
        window="2.00",
        girl=("about eight, fair skin, a straight black fringe cut level at the brows, long straight black "
              "hair falling past her shoulders, dark sunglasses pushed up on top of her head, a calm "
              "closed-mouth look, a black hooded cropped puffer jacket worn open over her top"),
        outfit=(OUTFIT + "; the black hooded cropped puffer jacket worn open over it, horizontal quilting, "
                "silver snap buttons, a high stand collar and a hood lying flat at the back; black chunky "
                "suede trainers instead of the flats"),
        setting=("an outdoor courtyard corner - a raw white-grey mottled plaster wall on her left, a tall "
                 "glass window and door in a white frame behind her, its panes showing green plants and a "
                 "dark table inside, one large chrome ring handle on the glass to her right, smooth grey "
                 "concrete underfoot, flat daylight"),
        short="the raw plaster wall, the white-framed glass, the chrome ring handle and the grey concrete",
        neg="no shop front, no street, no second wall, no indoor room",
        beats=[
            ("00:00.000", "00:00.800", "She stands square to the lens, her right hand raised beside her cheek with the fingers loosely curled."),
            ("00:00.800", "00:01.600", "Her right hand drops back to her side."),
            ("00:01.600", "00:02.400", "Her left hand rises beside her cheek and her head tilts a little to her right, eyes on the camera."),
            ("00:02.400", "00:03.200", "Both hands come down and she opens her arms out to the sides at hip height, palms up."),
            ("00:03.200", "00:04.050", "Her arms stay out to the sides while her hands turn palm-up once, small and loose."),
            ("00:04.050", "00:04.900", "Her hands turn palm-down once and her arms stay out at hip height."),
            ("00:04.900", "00:06.000", "Her arms come back down and hang at her sides."),
            ("00:06.000", "00:07.200", "Her right hand rises again beside her cheek, fingers loosely curled."),
            ("00:07.200", "00:08.400", "The hand drops, her weight shifts onto her left leg and her hip goes out a little."),
            ("00:08.400", "00:09.300", "She comes back square to the lens, both arms loose."),
            ("00:09.300", "00:10.000", "She settles with a small lift of her chin as the last frame arrives."),
        ],
        sound="A quiet courtyard - the soft scuff of her trainers on the concrete, the faint tick of the glass door in its frame and a distant street murmur.",
    ),
    3: dict(
        window="0.00",
        girl=("about seven, fair skin, a straight black fringe, long black hair falling past her shoulders "
              "with a small clip above one ear, thin round metal-framed glasses, a soft closed-mouth smile, "
              "a small burgundy floral-print top-handle bag hanging from her left hand"),
        outfit=OUTFIT,
        setting=("a small cafe inside - a light oak counter running along her left with a green basket of "
                 "green fruit on it, a warm cream plaster wall behind, a dark green panel leaning against "
                 "the wall, a black coffee machine and a light oak cabinet to her right, a menu board of "
                 "small photographs high on the wall, beige speckled terrazzo tiles underfoot, warm "
                 "indoor light"),
        short="the oak counter, the cream plaster wall, the green panel, the oak cabinet and the terrazzo tiles",
        neg="no second counter, no shop front, no street, no extra furniture",
        beats=[
            ("00:00.000", "00:01.000", "She stands turned a little from the lens, her right hand raised beside her head with two fingers loosely up."),
            ("00:01.000", "00:01.800", "Her hand drops back to her side and she settles, weight on her right leg."),
            ("00:01.800", "00:02.600", "Her hip goes out to her left, shoulders tipping with it, chin up."),
            ("00:02.600", "00:03.400", "Both hands come up and rest at her waist, elbows out, and she holds them there until the end of the beat."),
            ("00:03.400", "00:04.900", "Her hands slide down and hang at her sides; her shoulders turn a little to her right and come straight back."),
            ("00:04.900", "00:06.200", "She comes round to half profile to the lens and then back to face it, feet staying on the same tiles."),
            ("00:06.200", "00:07.400", "Her right hand rises to the rim of her glasses and she pushes them up her nose."),
            ("00:07.400", "00:08.600", "Her hand drops and she stands square to the lens with a small shrug of one shoulder."),
            ("00:08.600", "00:10.000", "She settles, eyes on the camera, chin up, as the last frame arrives."),
        ],
        sound="A small cafe - a low room hum, the faint hiss of an espresso machine further off, one cup set down on a counter and the soft scuff of her shoes on the terrazzo.",
    ),
    4: dict(
        window="4.50",
        girl=("about eight, fair skin, long black hair worn loose with a soft wave and two small black "
              "clips holding it back above her ears, a straight fringe, a calm closed-mouth smile"),
        outfit=OUTFIT,
        setting=("a plain indoor room - a wall of cream-white vertical slat panelling running behind her, "
                 "pale speckled terrazzo flooring with a dark scalloped trim strip along its edge, flat "
                 "even indoor light"),
        short="the cream slat wall and the pale terrazzo floor",
        neg="no doorway, no window, no furniture, no street",
        beats=[
            ("00:00.000", "00:01.400", "Seen from behind at a slight angle, she takes two small steps in place, her arms swinging low."),
            ("00:01.400", "00:02.400", "She turns on her right foot and comes round until she faces the lens."),
            ("00:02.400", "00:03.600", "She stops square to the lens, both arms hanging, her feet close together."),
            ("00:03.600", "00:04.900", "She brings her hands to her waist, one over the other, and holds them there."),
            ("00:04.900", "00:06.000", "Her hands come apart and drop to her sides; one small step in place."),
            ("00:06.000", "00:07.200", "Her right hand rises to her ear, the fingers sliding into her hair."),
            ("00:07.200", "00:08.400", "Her hand slides down along the hair and falls back to her side."),
            ("00:08.400", "00:09.200", "She stands square to the lens, chin up, eyes on the camera, one small sway of her shoulders."),
            ("00:09.200", "00:10.000", "She settles still as the last frame arrives."),
        ],
        sound="A quiet indoor room - the soft scuff of her shoes on the terrazzo and a faint low room hum.",
    ),
}

HEAD = """subject_definitions:
<Subject 1> is the girl in <Picture 1>: {girl}.
<Subject 2> is her outfit in <Picture 1>: {outfit}. Exactly as in <Picture 1>.
<Subject 3> is the setting in <Picture 1>: {setting}.
<Subject 4> is the action in <Video 1>: the standing, the turns and the small hand gestures only, as filmed.
<Picture 2>: the same black trousers seen from behind, framed from the waist down on another wearer - the trousers only, no scene information, no top and no stripes.
<Picture 3>: the outfit laid flat - the black trousers alone, front view, not worn.
<Picture 4>: eight grey stills of this same girl showing her standing pose and silhouette only - background removed, garment colour removed, pose and body line only. A pose library, not a timeline.
<Audio 1> is the sound of <Video 1>, used only to read its timing.

summary:
[reference generation] One ten-second vertical shot copying <Video 1> from its first frame through 00:04.9, then carrying on with the motions written below, with her whole body kept in frame head to shoes throughout. Hands, arms, head direction and gaze are specified beat by beat and outrank any looser reading of the reference.

retention_analysis:
<Subject 1>, <Subject 2>, <Subject 3>: fully_preserved.
<Subject 4>: fully_preserved - the standing, the turns and the small hand gestures reused with their timing; its identity, outfit, setting and framing dropped.
<Picture 4>: pose only - colour removed, so the pink knit and the black trousers are not taken from it. <Audio 1>: timing only; its music and ambience are not reused.

detailed_description:
Handheld phone footage, available light. [Shot 1] Full-body vertical, head to shoes, front to the lens. Filmed by a passer-by standing three steps back, the phone held up one-handed at chest height, that hand never at rest: the picture carries the live unsteadiness of a phone held in the air and never sits rock-steady. The person filming keeps both feet planted and does not walk, follow, step back or travel with her: she moves inside the frame, the frame never chases her. No push-in, no pull-back, no zoom, no re-framing, no cut. The phone and the hand holding it stay out of frame; only she is visible in every frame. The framing holds her whole body, head to the soles of her shoes, from the first frame to the last: she never grows in the frame and her shoes never drop below the bottom edge. Do not copy the camera path of <Video 1>. The background stays flat and still and the light does not change.
Same tempo as <Video 1>, no slow motion, no easing in or out. Each beat starts and ends at the seconds written; do not stretch a beat, do not hold any pose past its stated end.
"""

TAIL = """Outfit fixed to <Picture 1>-<Picture 3>: the pale dusty-pink fine-knit top with its ruffled mock neck and ruffled cuffs; the black wide-leg trousers with the smocked waistband, the side pockets, the two back patch pockets and the white line-art rabbit embroidered on the front of her left thigh; the blush-pink flat shoes. The top stays one even dusty pink, front and back the same, plain and smooth, with no stripes, no ribbing across the body, no print and no shine. The trousers stay one solid black from waist to hem, front and back the same, with no fade, no grey patches and no sheen, and the white embroidery stays thin and small on her left thigh only. {setting_hold}. She stays within one step of where she starts. Only she in frame: no passer-by, no second child, no mannequin, no camera in shot.

overall_soundscape:
{sound}

non_diegetic_music:
N/A
"""


def main() -> int:
    out = ROOT / ".minimax_bridge" / "prompts" / SKU
    out.mkdir(parents=True, exist_ok=True)
    for g, d in G.items():
        ver = f"v{g:03d}"
        body = HEAD.format(girl=d["girl"], outfit=d["outfit"], setting=d["setting"])
        body += "".join(f"{a}-{b} {c}\n" for a, b, c in d["beats"])
        body += TAIL.format(
            setting_hold=(f"The setting is {d['short']}, and it stays the same for the whole ten seconds: "
                          f"{d['neg']}, no second person anywhere in the frame at any moment; the background "
                          "never swaps and never slides away"),
            sound=d["sound"],
        )
        p = out / f"{ver}.txt"
        p.write_text(body, encoding="utf-8", newline="\n")
        print(f"{ver}: {len(body)} 字符")
    return 0


if __name__ == "__main__":
    sys.exit(main())
