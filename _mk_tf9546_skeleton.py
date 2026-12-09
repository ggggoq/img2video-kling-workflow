import pathlib

src = pathlib.Path("_yf9545_skeleton.py").read_text(encoding="utf-8")

# 1) docstring 里的窗口说明
start = src.index("本款四组窗口")
end = src.index('"""\nfrom __future__')
new_doc = (
    "本款四组窗口（由 _tf9546_activity.py + 逐 1 s / 0.25 s 人工核读确定）：\n"
    "  G1 2.00（正面走近 → 转身背对走开 → 侧身走回 → 正面双手摸头发 → 再转身 → 转回正面）\n"
    "  G2 1.30（侧前方双手合掌 → 正面 → 双手举起 → 手抬到脸旁 → 双臂张开站定，全程不转身）\n"
    "  G3 2.50（正面比 V → 手放下 → 转身背对走 → 侧身回身 → 正面站定，骨架避开 8.3–10.0 s 转身段：\n          该段 mediapipe 会把躯干判成横躺、手臂拉成一米长，实测 8.90 s 三版锚点全部畸形）\n"
    "  G4 3.00（正面抬腿 → 背对走 → 转回正面走 → 手抬到脸旁 → 转身）\n"
)
src = src[:start] + new_doc + src[end:]

# 2) 标识
src = src.replace('"""YF95458155 纯骨架分镜', '"""TF95461860 纯骨架分镜')
src = src.replace('SKU = "YF95458155"', 'SKU = "TF95461860"')
src = src.replace('TMPDIR = Path("F:/jp_tmp_frames/yf9545_sk")', 'TMPDIR = Path("F:/jp_tmp_frames/tf9546_sk")')
src = src.replace('ROOT / "_check" / "yf9545"', 'ROOT / "_check" / "tf9546"')

# 3) PLAN —— 锚点是相对窗口的秒数，统一落在 4.9–10.0（与参考切片同段）
p0 = src.index("PLAN = {")
p1 = src.index("JITTER =")
new_plan = (
    "PLAN = {\n"
    "    1: (2.00, [4.9, 5.4, 5.9, 6.4, 7.0, 7.6, 8.4, 9.1]),\n"
    "    2: (1.30, [4.9, 5.4, 6.4, 7.1, 8.0, 8.6, 9.2, 9.7]),\n"
    "    3: (2.50, [4.9, 5.3, 5.7, 7.6, 8.0, 8.6, 9.2, 9.7]),\n"
    "    4: (3.00, [4.9, 5.4, 6.4, 7.0, 7.6, 8.4, 9.2, 9.8]),\n"
    "}\n"
)
src = src[:p0] + new_plan + src[p1:]

pathlib.Path("_tf9546_skeleton.py").write_text(src, encoding="utf-8")
print("written", len(src))
