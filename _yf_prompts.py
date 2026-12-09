# -*- coding: utf-8 -*-
"""YF95402255 五组提示词（Ref2VA 六段式）。"""
import os

V001 = """subject_definitions:
<Subject 1> is the girl in <Picture 1>: about eight, long dark-brown hair, a cornflower-blue beret, thin round glasses, a soft smile.
<Subject 2> is her outfit in <Picture 1>, <Picture 2>: pastel-pink quilted hooded puffer, square quilting, a grey teddy-bear appliqué on her left chest pocket, five pale snaps, two flap pockets; grey pleated skirt; dark-grey leggings; ribbed pink leg warmers; pink snow boots; its back in <Picture 4> is plain pink with the same quilting.
<Subject 3> is the setting in <Picture 1>: a children's boutique, white tiled floor, pale-wood counter with white panels, a folding screen with small posters, a pale-wood table and two chairs at the left, a glass wall at the right.
<Subject 4> is the motion of <Video 1>, 0.0-4.9 s: rhythm, weight shift, turn direction, step length.
<Picture 3> is the storyboard for [Shot 1], 0.0-10.0 s.
<Audio 1> is the sync track of <Video 1>.

summary:
[reference generation + audio reference] One continuous ten-second vertical shot of <Subject 1> in <Subject 3> wearing <Subject 2>, following <Subject 4> for 4.9 s then <Picture 3>.

retention_analysis:
<Subject 1>: fully_preserved - face, glasses, beret, hair.
<Subject 2>: fully_preserved - bear appliqué, snaps, quilting, skirt, leggings, leg warmers, boots.
<Subject 3>: fully_preserved - floor, counter, screen, table, chairs, glass wall.
<Subject 4>: partially_preserved - rhythm, turn, weight shift reused; its navy tracksuit and bedroom dropped.
<Picture 3>: partially_preserved - pose timing reused; its outfit and room dropped.
<Audio 1>: reference - ambience only.

detailed_description:
Handheld phone footage, soft indoor daylight. [Shot 1] Full-body vertical frame, head to shoes, in <Subject 3> wearing <Subject 2>. Handheld phone camera, not a tripod: faint tremor, wrist drift, slight roll; never a push-in, zoom, cut or second shot. She never sits, crouches or leans on the chair; hands empty.
00:00.000 Back to the lens, arms hanging, weight on the left foot; dust drifts in the light.
00:01.600 Still back, weight rolls onto the right foot, hair swaying.
00:02.800 Shoulders lead, she turns right into three-quarters.
00:03.600 Facing lens, both hands come up in front of her shoulders, palms out.
00:05.000 The hands sweep outward to waist width.
00:06.400 They keep rising to shoulder height, palms forward.
00:07.800 The left arm drops; the right arm alone stays out to the side.
00:09.000 Both hands rise beside her head, smile, held to 00:10.000.
The two-hand raise happens exactly twice, at 00:03.600 and 00:09.000; the arm sweep once, the turn once; nothing repeats a third time or fills the middle as a transition. Only she is present: no second person, face swap, outfit change, fused or extra limb. <Subject 2> identical throughout.

overall_soundscape:
Quiet shop tone, faint footsteps, soft hum.

non_diegetic_music:
N/A
"""

V002 = """subject_definitions:
<Subject 1> is the girl in <Picture 1>: about eight, long dark hair, a pink bow headband, a calm smile.
<Subject 2> is her outfit in <Picture 1>, <Picture 2>: pastel-pink quilted hooded puffer, square quilting, a grey teddy-bear appliqué on her left chest pocket, five pale snaps, two flap pockets; grey pleated skirt; dark-grey leggings; ribbed pink leg warmers; pink snow boots; a small pink backpack; its back in <Picture 4> is plain pink with the same quilting.
<Subject 3> is the setting in <Picture 1>: a coffee-shop entrance, grey wooden deck underfoot, a glass door with white lettering, a black chalkboard sign at the left, a plain white wall.
<Subject 4> is the motion of <Video 1>, 0.0-4.9 s: rhythm, walking cadence, turn direction.
<Picture 3> is the storyboard for [Shot 1], 0.0-10.0 s.
<Audio 1> is the sync track of <Video 1>.

summary:
[reference generation + audio reference] One continuous ten-second vertical shot of <Subject 1> in <Subject 3> wearing <Subject 2>, following <Subject 4> for 4.9 s then <Picture 3>.

retention_analysis:
<Subject 1>: fully_preserved - face, headband, hair.
<Subject 2>: fully_preserved - bear appliqué, snaps, quilting, skirt, leggings, leg warmers, boots, backpack.
<Subject 3>: fully_preserved - deck, glass door, lettering, chalkboard, white wall.
<Subject 4>: partially_preserved - cadence and turn reused; its reindeer sweater, white bench and shop interior dropped.
<Picture 3>: partially_preserved - pose timing reused; its outfit and shop dropped.
<Audio 1>: reference - ambience only.

detailed_description:
Handheld phone footage, cool overcast daylight. [Shot 1] Full-body vertical frame, head to shoes, in <Subject 3> wearing <Subject 2>. Handheld phone camera, not a tripod: faint tremor, wrist drift, slight roll; never a push-in, zoom, cut or second shot. No bench appears: she never sits, and the chalkboard stays where it is without being touched.
00:00.000 Three-quarters to the lens, stepping right, arms swinging.
00:01.200 Full back, walking away two steps, the plain pink back of <Picture 4>.
00:02.400 Still walking away, arms swinging loosely.
00:03.600 She slows to a stop in profile, head dipping.
00:04.800 She turns back into the lens, hair swinging round.
00:06.000 Facing lens, right hand up at shoulder height, one short wave.
00:07.400 The hand drops, both hands meet loosely in front of her waist.
00:09.000 Both arms settle at her sides, smile held to 00:10.000.
Only one wave and one turn; the hands-in-front moment occurs once; nothing repeats or pads the middle. Only she is present: no second person, face swap, outfit change, fused or extra limb. <Subject 2> identical throughout.

overall_soundscape:
Street hush, faint passing cars, a light wooden echo underfoot.

non_diegetic_music:
N/A
"""

V003 = """subject_definitions:
<Subject 1> is the girl in <Picture 1>: about eight, long dark hair, no hat, rosy cheeks, a bright smile.
<Subject 2> is her outfit in <Picture 1>, <Picture 2>: pastel-pink quilted hooded puffer, square quilting, a grey teddy-bear appliqué on her left chest pocket, five pale snaps, two flap pockets; grey pleated skirt; dark-grey leggings; ribbed pink leg warmers; pink snow boots; a small pink shoulder bag; its back in <Picture 4> is plain pink with the same quilting.
<Subject 3> is the setting in <Picture 1>: a wall of stacked round cabin logs, a wooden post, packed snow with dry grass, a pale winter sky.
<Subject 4> is the motion of <Video 1>, 0.0-4.9 s: rhythm, arm swing, turn direction, step length.
<Picture 3> is the storyboard for [Shot 1], 0.0-10.0 s.
<Audio 1> is the sync track of <Video 1>.

summary:
[reference generation + audio reference] One continuous ten-second vertical shot of <Subject 1> in <Subject 3> wearing <Subject 2>, following <Subject 4> for 4.9 s then <Picture 3>.

retention_analysis:
<Subject 1>: fully_preserved - face, loose hair, no hat.
<Subject 2>: fully_preserved - bear appliqué, snaps, quilting, skirt, leggings, leg warmers, boots, bag.
<Subject 3>: fully_preserved - log wall, post, snow, grass, sky.
<Subject 4>: partially_preserved - rhythm and turn reused; its beret, mittens, reindeer sweater and park dropped.
<Picture 3>: partially_preserved - pose timing reused; its outfit and park dropped.
<Audio 1>: reference - ambience only.

detailed_description:
Handheld phone footage, flat winter daylight. [Shot 1] Full-body vertical frame, head to shoes, in <Subject 3> wearing <Subject 2>. Handheld phone camera, not a tripod: faint tremor, wrist drift, slight roll; never a push-in, zoom, cut or second shot. Snow keeps drifting past and the dry grass moves; she never sits on the logs or leans on the post.
00:00.000 Facing lens, both arms spread to waist height, palms open.
00:01.400 Right foot steps forward, body easing sideways.
00:02.600 She turns right, easing into profile, arms low.
00:03.800 Back view, walking two steps along the logs.
00:05.000 Still walking, arms swinging.
00:06.200 Her steps slow, still in profile.
00:07.400 She comes back round to the lens.
00:08.600 Facing lens, arms at her sides, smile held to 00:10.000.
The spread arms happen once, the step once, one turn each way; nothing repeats or pads the middle. Only she is present: no second person, face swap, outfit change, fused or extra limb. <Subject 2> identical throughout.

overall_soundscape:
Cold open air, light wind, snow crunch, distant birds.

non_diegetic_music:
N/A
"""

V004 = """subject_definitions:
<Subject 1> is the girl in <Picture 1>: about eight, long dark hair, a pink ribbed knit beanie, a soft smile.
<Subject 2> is her outfit in <Picture 1>, <Picture 2>: pastel-pink quilted hooded puffer, square quilting, a grey teddy-bear appliqué on her left chest pocket, five pale snaps, two flap pockets; grey pleated skirt; dark-grey leggings; ribbed pink leg warmers; pink snow boots; its back in <Picture 4> is plain pink with the same quilting.
<Subject 3> is the setting in <Picture 1>: a paved footpath between tall trees with white-painted trunks, autumn leaves on the slabs, soft overcast light.
<Subject 4> is the motion of <Video 1>, 0.0-3.5 s: rhythm, step cadence, weight shift.
<Picture 3> is the storyboard for [Shot 1], 0.0-10.0 s.
<Audio 1> is the sync track of <Video 1>.

summary:
[reference generation + audio reference] One continuous ten-second vertical shot of <Subject 1> in <Subject 3> wearing <Subject 2>, following <Subject 4> for 3.5 s then <Picture 3>.

retention_analysis:
<Subject 1>: fully_preserved - face, beanie, hair.
<Subject 2>: fully_preserved - bear appliqué, snaps, quilting, skirt, leggings, leg warmers, boots.
<Subject 3>: fully_preserved - path, slabs, trunks, leaves, light.
<Subject 4>: partially_preserved - cadence and weight shift reused; its red coat, beret and Christmas street dropped.
<Picture 3>: partially_preserved - pose timing reused; its outfit and street dropped.
<Audio 1>: reference - ambience only.

detailed_description:
Handheld phone footage, soft overcast daylight. [Shot 1] Full-body vertical frame, head to shoes, in <Subject 3> wearing <Subject 2>. Handheld phone camera, not a tripod: faint tremor, wrist drift, slight roll; never a push-in, zoom, cut or second shot. Leaves keep falling and the branches move; she never sits or crouches.
00:00.000 Facing lens, right hand resting at the edge of her beanie.
00:01.800 The hand drops and she eases sideways, arms low.
00:03.600 She walks two steps toward the lens, arms swinging.
00:05.400 One more step, chin up, leaves drifting past.
00:07.000 She stops square to the lens, arms at her sides.
00:08.600 Right hand rises to the beanie for one light press; smile to 00:10.000.
The hand-to-beanie happens exactly twice, at the opening and at 00:08.600; the walk once; nothing repeats a third time or pads the middle. Only she is present: no second person, face swap, outfit change, fused or extra limb. <Subject 2> identical throughout.

overall_soundscape:
Quiet autumn park, rustling leaves, faint distant traffic.

non_diegetic_music:
N/A
"""

V005 = """subject_definitions:
<Subject 1> is the girl in <Picture 1>: about eight, long wavy dark hair with small clips, a calm smile.
<Subject 2> is her outfit in <Picture 1>, <Picture 2>: pastel-pink quilted hooded puffer, square quilting, a grey teddy-bear appliqué on her left chest pocket, five pale snaps, two flap pockets; beige-and-pink plaid pleated skirt; white knee socks; white furry snow boots; a small white pom bag; its back in <Picture 4> is plain pink with the same quilting.
<Subject 3> is the setting in <Picture 1>: a concrete pillar and wall, a glass door reflecting the street, grey concrete floor, low stone steps at the right, a green plant.
<Subject 4> is the motion of <Video 1>, 0.0-4.9 s: rhythm, walking cadence, turn direction.
<Picture 3> is the storyboard for [Shot 1], 0.0-10.0 s.
<Audio 1> is the sync track of <Video 1>.

summary:
[reference generation + audio reference] One continuous ten-second vertical shot of <Subject 1> in <Subject 3> wearing <Subject 2>, following <Subject 4> for 4.9 s then <Picture 3>.

retention_analysis:
<Subject 1>: fully_preserved - face, wavy hair, clips.
<Subject 2>: fully_preserved - bear appliqué, snaps, quilting, plaid skirt, socks, boots, bag.
<Subject 3>: fully_preserved - pillar, glass door, floor, steps, plant.
<Subject 4>: partially_preserved - cadence and turn reused; its mint tracksuit, white cap, easel and studio dropped.
<Picture 3>: partially_preserved - pose timing reused; its outfit and studio dropped.
<Audio 1>: reference - ambience only.

detailed_description:
Handheld phone footage, soft daylight with a cool cast. [Shot 1] Full-body vertical frame, head to shoes, in <Subject 3> wearing <Subject 2>. Handheld phone camera, not a tripod: faint tremor, wrist drift, slight roll; never a push-in, zoom, cut or second shot. Reflections slide across the glass door; she never sits on the steps or leans on the pillar.
00:00.000 Facing lens, arms hanging, weight even.
00:00.800 Shoulders lead, she turns right away from the lens.
00:02.000 Full back, walking two steps, the plain pink back of <Picture 4>.
00:03.200 Still walking, arms swinging, hair moving.
00:04.400 She stops, head dipping slightly.
00:05.600 Her head turns back over her shoulder toward the lens.
00:06.800 She turns fully round to the lens, coat swinging.
00:08.000 Right hand tucks a strand of hair behind her ear.
00:09.200 The hand drops, smile held to 00:10.000.
The turn happens exactly twice, one at each end; the hair tuck once; nothing repeats a third time or pads the middle. Only she is present: no second person, face swap, outfit change, fused or extra limb. <Subject 2> identical throughout.

overall_soundscape:
Quiet street corner, faint footsteps, light traffic.

non_diegetic_music:
N/A
"""

PROMPTS = {"v001": V001, "v002": V002, "v003": V003, "v004": V004, "v005": V005}

if __name__ == "__main__":
    root = os.path.dirname(os.path.abspath(__file__))
    for ver, txt in PROMPTS.items():
        p = os.path.join(root, f"_yf_{ver}.txt")
        open(p, "w", encoding="utf-8", newline="\n").write(txt)
        print(ver, len(txt.replace("\n", "\r\n")))
