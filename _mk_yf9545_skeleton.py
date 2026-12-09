import pathlib

src = pathlib.Path("_jf964_skeleton.py").read_text(encoding="utf-8")

# 1) 只替换 docstring 里那段窗口说明（到 docstring 结束标记为止），不能连带吃掉 PLAN
start = src.index("本款四组窗口")
end = src.index('"""\nfrom __future__')
new_doc = (
    "本款四组窗口（由 _yf9545_activity.py + 逐 1 s / 0.25 s 人工核读确定）：\n"
    "  G1 4.00（正面闭合摆姿 → 转身背对解按扣 → 转回敞开露出内衬与内搭）\n"
    "  G2 4.50（摸脸 → 手扶柜子转身 → 转回站立）\n"
    "  G3 0.00（正面 → 转身背对 → 转回比 V → 侧身抬腿 → 双手张开）\n"
    "  G4 4.50（侧身 → 转回正面 → 挥手 → 双手张开）\n"
)
src = src[:start] + new_doc + src[end:]

# 2) 标识替换
src = src.replace('"""JF96400590 纯骨架分镜', '"""YF95458155 纯骨架分镜')
src = src.replace('SKU = "JF96400590"', 'SKU = "YF95458155"')
src = src.replace('TMPDIR = Path("F:/jp_tmp_frames/jf964_sk")', 'TMPDIR = Path("F:/jp_tmp_frames/yf9545_sk")')
src = src.replace('ROOT / "_check" / "jf964"', 'ROOT / "_check" / "yf9545"')

# 3) PLAN
p0 = src.index("PLAN = {")
p1 = src.index("JITTER =")
new_plan = (
    "PLAN = {\n"
    "    1: (4.00, [4.9, 5.4, 5.9, 6.4, 6.9, 7.9, 8.9, 9.4]),\n"
    "    2: (4.50, [4.9, 5.4, 6.4, 7.4, 8.4, 8.9, 9.4, 9.9]),\n"
    "    3: (0.00, [4.9, 5.4, 6.4, 7.4, 8.4, 8.7, 9.4, 9.7]),\n"
    "    4: (4.50, [4.9, 5.4, 5.9, 6.4, 7.4, 8.4, 9.4, 9.9]),\n"
    "}\n"
)
src = src[:p0] + new_plan + src[p1:]

pathlib.Path("_yf9545_skeleton.py").write_text(src, encoding="utf-8")
print("ok", len(src))
