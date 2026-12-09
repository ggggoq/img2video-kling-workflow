from pathlib import Path
import cv2
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵")
NAS=Path(r"\\192.168.2.19\团队文件-商品-2026\00-AI买家秀\2-种草视频\素材\KF95497470")
OUT=ROOT/".minimax_bridge/staging/executor2_repair_20261112/KF95497470/source_review_frames"
OUT.mkdir(parents=True,exist_ok=True)
font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf",16)
for group in range(1,5):
    src=NAS/str(group)/"KF95497470_动作参考_01.mp4"
    cap=cv2.VideoCapture(str(src)); fps=cap.get(cv2.CAP_PROP_FPS); n=cap.get(cv2.CAP_PROP_FRAME_COUNT); dur=n/fps
    step=.5
    times=[]
    t=0.0
    while t < dur-0.01: times.append(t); t+=step
    if group in (3,4):
        # Add exact transition times from current supervisor review.
        times.extend(([5.6,6.3,8.0,9.8,10.6] if group==3 else [4.25,4.8,5.2,5.7,6.2,6.6,7.2,7.6,7.9,8.5,9.05,9.1,9.3,14.2]))
    times=sorted(set(round(x,3) for x in times if x < dur))
    cellw,cellh=210,370; cols=5; rows=(len(times)+cols-1)//cols
    sheet=Image.new("RGB",(cols*cellw,rows*cellh),(247,248,250)); draw=ImageDraw.Draw(sheet)
    for i,t in enumerate(times):
        cap.set(cv2.CAP_PROP_POS_MSEC,t*1000); ok,frame=cap.read()
        if not ok: continue
        rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB); thumb=Image.fromarray(rgb); thumb.thumbnail((cellw-8,cellh-38))
        x=(i%cols)*cellw+(cellw-thumb.width)//2; y=(i//cols)*cellh+30
        sheet.paste(thumb,(x,y)); draw.text(((i%cols)*cellw+8,(i//cols)*cellh+6),f"G{group} source {t:.3f}s",font=font,fill=(15,35,55))
    cap.release(); sheet.save(OUT/f"G{group}_timeline_{step:g}s.jpg",quality=92)
print("source review contact sheets written")
