import pathlib

src = pathlib.Path("_tf9546_skeleton.py").read_text(encoding="utf-8")

# 1) docstring 窗口说明
start = src.index("本款四组窗口")
end = src.index('"""\nfrom __future__')
new_doc = (
    "本款四组窗口（由 _kf9246_activity.py + 逐 1 s / 0.25 s 人工核读确定）：\n"
    "  G1 3.00（正面站定 → 转身背对 → 转回正面 → 转身抬手够门上的红挂饰）\n"
    "  G2 4.40（举手过头 → 手臂放下 → 原地小步 → 转身背对 → 转回正面）\n"
    "  G3 1.00（双臂张开 → 转身背对 → 侧身转回 → 双手收到胸前 → 再转身背对）\n"
    "  G4 1.00（手扶头发 → 转身甩发背对 → 转回正面 → 手抬到脸侧 → 原地小步）\n"
)
src = src[:start] + new_doc + src[end:]

# 2) 标识
src = src.replace('"""TF95461860 纯骨架分镜', '"""KF92463330 纯骨架分镜')
src = src.replace('SKU = "TF95461860"', 'SKU = "KF92463330"')
src = src.replace('TMPDIR = Path("F:/jp_tmp_frames/tf9546_sk")', 'TMPDIR = Path("F:/jp_tmp_frames/kf9246_sk")')
src = src.replace('ROOT / "_check" / "tf9546"', 'ROOT / "_check" / "kf9246"')

# 3) PLAN —— 锚点相对窗口，落在 4.9–9.9（与参考切片错开，负责尾段）
p0 = src.index("PLAN = {")
p1 = src.index("JITTER =")
new_plan = (
    "PLAN = {\n"
    "    1: (3.00, [4.9, 5.4, 6.0, 6.6, 7.2, 7.9, 8.6, 9.4]),\n"
    "    2: (4.40, [4.9, 5.4, 6.0, 6.6, 7.9, 8.4, 9.1, 9.8]),\n"
    "    3: (1.00, [4.9, 5.4, 6.3, 7.55, 7.75, 8.2, 8.7, 9.5]),\n"
    "    4: (1.00, [4.9, 5.4, 6.2, 6.9, 7.4, 8.0, 8.6, 9.5]),\n"
    "}\n"
)
src = src[:p0] + new_plan + src[p1:]

pathlib.Path("_kf9246_skeleton.py").write_text(src, encoding="utf-8")
print("written", len(src))
