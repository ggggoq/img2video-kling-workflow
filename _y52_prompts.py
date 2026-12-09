# -*- coding: utf-8 -*-
"""生成 YF95452332 五组六段式提示词（Ref2VA）。CRLF 换行，字符数逐组打印。目标 <=2945。"""
import os

ROOT = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵"
OUT = os.path.join(ROOT, ".minimax_bridge", "prompts", "YF95452332")
os.makedirs(OUT, exist_ok=True)

CLOTHES = (
    "a charcoal-taupe quilted hooded puffer, wide horizontal channels, dusty-pink hood lining, "
    "a pale-pink flower appliqué on her left front, five petal snaps, two welt pockets; "
    "a grey-pink plaid pleated skirt; dark-grey leggings; pink ribbed leg warmers; taupe suede snow boots. "
    "The back in <Picture 4> is plain quilted"
)

CAMERA_BAN = ("No pan, tilt, push-in, zoom, dolly, cut or second shot; do not copy the camera path of <Video 1>")

G = {}

G["v001"] = {
    "subject1": "about seven, long straight dark hair, a small pink clip",
    "setting": ("a snow-covered yard against a timber-clad wall, two tall frosted firs flanking her, "
                "split logs and dark stumps at their bases, packed snow underfoot"),
    "bg": "Fine snow drifts off the firs and the needles sway",
    "shot": ("Shot by a friend a step behind her, phone held low at hip height in both hands: the frame is "
             "never locked or deliberately moved, it only breathes like a held phone"),
    "drop": "its ice-blue striped set, lift lobby and framing dropped",
    "beats": [
        ("00:00.000", "Facing the lens, both hands lifted beside her cheeks for one beat."),
        ("00:01.200", "Hands drop; her shoulders lead a turn to her right."),
        ("00:02.800", "Side-on, facing frame right, arms low."),
        ("00:04.200", "Fully back to the lens, the plain quilted back showing."),
        ("00:05.600", "One step away, arms swinging."),
        ("00:07.200", "She stops and glances back over her left shoulder."),
        ("00:08.600", "She turns square to the lens, arms at her sides."),
        ("00:09.600", "Standing still, soft smile to 00:10.000."),
    ],
    "ban": ("The hands-to-cheeks beat happens once, at 00:00.000; the turn twice, out at 00:01.200 and back at "
            "00:08.600; nothing repeats or pads the middle"),
    "no": "she never sits, leans or perches on the logs, stumps or timber wall",
    "sound": "Quiet snowy yard, wind in the firs, faint distant traffic",
}

G["v002"] = {
    "subject1": "about seven, long dark hair with soft straight bangs",
    "setting": ("the timber step platform before a white French glass double door of a small shop, a clipped "
                "conifer in a wicker basket on the left, a red brick wall on the right"),
    "bg": "The glass keeps catching the street and the conifer needles stir",
    "shot": ("Shot by a companion opposite her by the doorway, phone held up at eye level in one hand: the frame "
             "stays alive the way a phone in a hand stays alive, never steered"),
    "drop": "its ice-blue striped set, silver backpack, monstera and pebble floor dropped",
    "beats": [
        ("00:00.000", "Facing the lens, both arms opening out to hip width for one beat."),
        ("00:01.000", "The arms drop back to her sides."),
        ("00:02.200", "Her shoulders lead a turn to her right, going side-on."),
        ("00:03.600", "Fully back to the lens, the plain quilted back showing."),
        ("00:05.200", "One step away, arms swinging."),
        ("00:06.800", "She stops, still back to the lens."),
        ("00:08.400", "She glances back over her left shoulder and turns."),
        ("00:09.400", "Square to the lens, hands loosely together at her waist, smile to 00:10.000."),
    ],
    "ban": ("The arms-open beat happens once, at 00:00.000, closed within a second; the turn twice, out at "
            "00:02.200 and back at 00:08.400; nothing repeats"),
    "no": ("she never sits on the step platform or the basket; the white plush bunny from <Picture 1> stays in "
           "her left hand"),
    "sound": "Quiet side street, a door hinge",
}

G["v003"] = {
    "subject1": "about seven, long dark hair held back by a grey bow hairband",
    "setting": ("a plain white wall indoors, a felt HAPPY CHRISTMAS garland with baubles and gingerbread cut-outs, "
                "a dark walnut door hung with a red stocking, pale polished floor tiles"),
    "bg": "The garland sways and the tiles keep a slow shifting reflection",
    "shot": ("Shot by a friend just off her right, phone held at chest height in one hand: the framing is "
             "unplanned, it sits where a held phone sits"),
    "drop": "its ice-blue striped set, dark glass door and plush toy dropped",
    "beats": [
        ("00:00.000", "Standing side-on, facing frame right, arms at her sides."),
        ("00:01.400", "The turn continues to her right until her back is to the lens."),
        ("00:02.800", "Fully back to the lens, the plain quilted back showing."),
        ("00:04.200", "One step away, arms swinging."),
        ("00:05.600", "She stops and glances back over her left shoulder."),
        ("00:07.000", "She turns square to the lens, arms at her sides."),
        ("00:08.200", "Her weight eases onto her left foot."),
        ("00:09.000", "Her right hand rises to chest height in a small V for one beat."),
        ("00:09.700", "The hand drops, smile to 00:10.000."),
    ],
    "ban": ("The turn happens twice, out at 00:00.000 and back at 00:05.600; the small V once, at 00:09.000; "
            "nothing repeats or pads the middle"),
    "no": "she never sits, and her hand never touches the wall or the door",
    "sound": "Quiet indoor room, a faint hum, cloth movement",
}

G["v004"] = {
    "subject1": "about seven, long dark hair loose over her shoulders",
    "setting": ("grey polished stone pavement outside a shopfront clad in black stone, a tall glass display "
                "window behind her, bare branches above"),
    "bg": "Cars and passers-by keep sliding across the glass reflection and the branches shift",
    "shot": ("Shot by someone on the pavement beside her, phone held at shoulder height in one hand: it moves "
             "only because a hand holds it, never because someone steers it"),
    "drop": "its cream knit vest, black skirt, flower bed and Christmas window dropped",
    "beats": [
        ("00:00.000", "Facing the lens, arms at her sides."),
        ("00:01.300", "Her shoulders lead a turn to her right, going side-on."),
        ("00:02.800", "Fully back to the lens, the plain quilted back showing."),
        ("00:04.400", "One step away, arms swinging."),
        ("00:06.000", "She stops, still back to the lens."),
        ("00:07.400", "Back to the lens, her chin dipping slightly."),
        ("00:08.600", "She turns back, going side-on to the lens."),
        ("00:09.500", "Square to the lens, arms hanging, smile to 00:10.000."),
    ],
    "ban": ("The turn happens twice, out at 00:01.300 and back at 00:08.600; no wave, no arms opening, "
            "no hand near her head"),
    "no": "she never sits, leans on the glass or steps off the pavement",
    "sound": "City pavement, distant engines, heels passing",
}

G["v005"] = {
    "subject1": ("about seven, long dark hair, a soft grey knit beanie pulled low, a small pink clip above "
                 "her left ear"),
    "setting": ("the doorway of a small coffee shop, pale cream door frame and glass doors, a dark doormat, warm "
                "light and a counter with staff moving inside, grey concrete paving"),
    "bg": "Staff behind the counter keep moving through the glass and the interior light flickers",
    "shot": ("Shot by a friend a couple of steps back, phone held at waist height in two hands: it behaves like "
             "a phone resting in hands, not like a rig"),
    "drop": "its pale-blue sweatsuit, pink cap, lemon basket and framing dropped",
    "beats": [
        ("00:00.000", "Facing the lens, hands at her sides."),
        ("00:01.200", "Her shoulders lead a turn to her right, going side-on."),
        ("00:02.600", "Fully back to the lens, the white hood lining showing."),
        ("00:04.200", "One step away, arms swinging."),
        ("00:06.000", "A second step, still back to the lens."),
        ("00:07.400", "She stops, back to the lens."),
        ("00:08.600", "She turns square to the lens."),
        ("00:09.400", "Her right hand tucks a strand of hair behind her ear, smile to 00:10.000."),
    ],
    "ban": ("The turn happens twice, out at 00:01.200 and back at 00:08.600; the hair tuck once, at 00:09.400; "
            "nothing repeats or pads the middle"),
    "no": "she never sits on the doormat or the step, and no basket or fruit appears",
    "sound": "Cafe doorway, low chatter inside, a cup set down, passing footsteps",
}


def render(d):
    L = [
        "subject_definitions:",
        f"<Subject 1> is the girl in <Picture 1>: {d['subject1']}.",
        f"<Subject 2> is her outfit in <Picture 1> and <Picture 2>: {CLOTHES}.",
        f"<Subject 3> is the setting in <Picture 1>: {d['setting']}.",
        "<Subject 4> is the motion of <Video 1>: rhythm, cadence, weight shift.",
        "<Picture 3> is the storyboard for [Shot 1], 0.0-10.0 s.",
        "<Audio 1> is the sync track of <Video 1>.",
        "",
        "summary:",
        "[reference generation + audio reference] One continuous ten-second vertical shot of <Subject 1> in "
        "<Subject 3> wearing <Subject 2>, following <Subject 4> and <Picture 3>.",
        "",
        "retention_analysis:",
        "<Subject 1>: fully_preserved.",
        "<Subject 2>: fully_preserved.",
        "<Subject 3>: fully_preserved.",
        f"<Subject 4>: partially_preserved - cadence and weight shift reused; {d['drop']}.",
        "<Picture 3>: partially_preserved - pose timing reused; outfit and setting dropped.",
        "<Picture 4>: partially_preserved - plain quilted back only.",
        "<Audio 1>: reference - ambience only.",
        "",
        "detailed_description:",
        f"Handheld phone footage, available light. [Shot 1] Full-body vertical frame, head to shoes, in "
        f"<Subject 3> wearing <Subject 2>. {d['shot']}. {CAMERA_BAN}. {d['bg']}; {d['no']}.",
    ]
    for t, txt in d["beats"]:
        L.append(f"{t} {txt}")
    L.append(f"{d['ban']}. Only she is present: no second person, face swap, outfit change or extra limb. "
             "<Subject 2> identical on every frame.")
    L += ["", "overall_soundscape:", d["sound"] + ".", "", "non_diegetic_music:", "N/A"]
    return "\r\n".join(L) + "\r\n"


for ver, d in G.items():
    text = render(d)
    with open(os.path.join(OUT, f"{ver}.txt"), "w", encoding="utf-8", newline="") as f:
        f.write(text)
    n = len(text)
    print(f"{ver} {n} chars(CRLF) / {len(text.replace(chr(13)+chr(10), chr(10)))} plain "
          f"[{'OK' if n <= 2945 else 'OVER by ' + str(n - 2945)}]")
