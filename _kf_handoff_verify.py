"""交接 12 组只读核对：目录存在性、manifest/prompt/图/参考片哈希、角色顺序、字符数。

不写任何文件、不联网、不扣费。只输出核对结果。
用法： ./.venv/Scripts/python.exe _kf_handoff_verify.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵")
HANDOFF = Path(r"C:\Users\user063\Desktop\视频生成交接_资料")

# 监管者终审表（8 组冻结）+ 交接清单（4 组未冻结）
FROZEN = {
    ("QF92323954", "G2", "v002"): (".minimax_bridge/staging/executor2_QF92323954_20261114/G2_v002_R04",
                                   "72fd6793d9db9be6c0de3c0cf806de348636fa4c47ef17bfe4c547a59c27f8f8",
                                   "86c5de80d7d17c5cb57f947f7383a643874d6c586d6587b58b7adac1cbd5c423", 2837),
    ("QF92323954", "G3", "v003"): (".minimax_bridge/staging/executor2_QF92323954_20261114/G3_v003_R02",
                                   "fdf672bc7067b16d1496bd7cd818514fda4bbb73372754c1dff0345c3a3c3abe",
                                   "7a6268261d8e3351bbbcee56f0b683dc7b7601130edeeb6ef49f030d07c5e61c", 2775),
    ("QF92323954", "G4", "v005"): (".minimax_bridge/staging/executor2_QF92323954_20261114/G4_v005_R02",
                                   "f2b1ff483b3ecb9eff14a6ba81679f6dad8844ebc798ddfbac7d378b1d20c41f",
                                   "d132786fd5ae4528fb126d503cd8e2168728438dda8f891b54f389049cb35e13", 2690),
    ("KF94413070", "G3", "v006"): (".minimax_bridge/staging/executor2_KF94413070_G3_v006_R02_20261114",
                                   "fd5ec3ffc202c5f1a823c8ad768e98d77bfe4e7274d212e8d8cb47240d7ff4da",
                                   "1633e2d518a6302e6277619d9a423d0a6798d1ed0f6e3c468c01036047434c41", 2942),
    ("KF95497470", "G3", "v006"): (".minimax_bridge/staging/executor1_KF95497470_G3_v006_dot_revision_02_DOT-20261114-KF95497470-G3-REWRITE-01",
                                   "e402c9c346ad2ba4a92719f7ae45f947391908d0a72ab9ea603a3a3f18aedde2",
                                   "4fce50b7b76571b6400b556072c585df3f011f5af816b7c5fe80a4f764a4dfc3", 2731),
    ("NF95412560", "G3", "v007"): (".minimax_bridge/staging/executor2_NF95412560_G3_v007_R01_20261114",
                                   "f7fd46238a45292af25d1cb1ceedd66239d649c780e66fac3f0ece3553513006",
                                   "b3681c990ba604425b2119a89faed0af068e37f6eea7a5c679be1b8146a273ad", 2918),
    ("KF96456882", "G1", "v001"): ("06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R04/G1",
                                   "e1f0b8ab540450f1940eb70b3a9cafef6d3bf54605036c96b6b1a93f14090e49",
                                   "6ae879b73fe7e211dd997e6a1f6341bd3968a1adcc1600b5c4f9c0006aaf7b30", 2458),
    ("KF96456882", "G4", "v004"): ("06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R04/G4",
                                   "9120ff82f80023c06f59349c6bea28fe91034c1afc06bac762f3f0da0185d16d",
                                   "c9fffdfef089d350716edd1fdf78acea5b2e9ba36083e0cfcc56787820ed4fcf", 2941),
}

DRAFT = {
    ("QF92323954", "G1", "v001"): ".minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03",
    ("NF96413070", "G2", "v005"): ".minimax_bridge/staging/executor1_NF96413070_G2_v005_dot_revision_04_DOT-20261114-NF96413070-G2-REWRITE-01",
    ("KF96456882", "G2", "v002"): "06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R05/G2",
    ("KF96456882", "G3", "v003"): "06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R03/G3",
}

ROLES = ["model_image", "reverse_worn", "front_flat", "action_storyboard"]


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_group(sku: str, grp: str, ver: str, rel: str, msha: str | None, psha: str | None, chars: int | None) -> dict:
    d = ROOT / rel
    out = {"key": f"{sku} {grp} {ver}", "dir": rel, "exists": d.is_dir(), "issues": []}
    if not d.is_dir():
        out["issues"].append("目录不存在")
        return out
    man_p = d / "manifest.json"
    pr_p = d / "prompt.txt"
    if not man_p.is_file():
        out["issues"].append("缺 manifest.json")
    if not pr_p.is_file():
        out["issues"].append("缺 prompt.txt")
    if pr_p.is_file():
        raw = pr_p.read_bytes()
        out["prompt_sha"] = sha(pr_p)
        out["prompt_chars_crlf"] = raw.count(b"\r\n") + len(raw.replace(b"\r\n", b"\n").splitlines()[-1]) \
            if b"\r\n" in raw else len(raw.decode("utf-8"))
        # 权威口径：CRLF 字符数 = 用 \r\n 解码后的字符数
        out["prompt_chars_crlf"] = len(raw.decode("utf-8"))
        out["crlf_pairs"] = raw.count(b"\r\n")
        out["has_lone_lf"] = raw.replace(b"\r\n", b"").count(b"\n") > 0
        if psha and out["prompt_sha"] != psha:
            out["issues"].append("prompt SHA 不符")
        if chars and out["prompt_chars_crlf"] != chars:
            out["issues"].append(f"字符数 {out['prompt_chars_crlf']} != {chars}")
    if man_p.is_file():
        out["manifest_sha"] = sha(man_p)
        if msha and out["manifest_sha"] != msha:
            out["issues"].append("manifest SHA 不符")
        try:
            m = json.loads(man_p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            out["issues"].append(f"manifest 解析失败 {e}")
            return out
        imgs = m.get("images") or m.get("image_paths") or {}
        out["manifest_keys"] = sorted(m.keys())
        if isinstance(imgs, dict):
            order = list(imgs.keys())
            out["role_order"] = order
            if order != ROLES:
                out["issues"].append(f"角色顺序 {order}")
            for r in ROLES:
                p = imgs.get(r)
                if not p:
                    out["issues"].append(f"缺图 {r}")
                elif not (ROOT / p).is_file():
                    out["issues"].append(f"图不存在 {r}")
        else:
            out["issues"].append("images 结构异常")
        ref = m.get("reference_video") or {}
        if isinstance(ref, dict):
            rp = ref.get("path")
            if not rp:
                out["issues"].append("缺 reference_video")
            elif not (ROOT / rp).is_file():
                out["issues"].append("参考片不存在")
            elif ref.get("sha256") and sha(ROOT / rp) != ref["sha256"]:
                out["issues"].append("参考片 SHA 不符")
            else:
                out["ref_bytes"] = (ROOT / rp).stat().st_size
        md = m.get("model") or m.get("model_name")
        out["model"] = md
        out["duration"] = m.get("duration") or m.get("duration_seconds")
        out["ratio"] = m.get("ratio") or m.get("aspect_ratio")
    files = [f.name for f in d.iterdir() if f.is_file()] if d.is_dir() else []
    out["files"] = files
    return out


def main() -> int:
    aps = Path(r"C:\Users\user063\Desktop\视频生成交接_资料")
    print("=" * 100)
    print("A. 八组已冻结（监管者终审 PASS）")
    print("=" * 100)
    res = []
    for (sku, grp, ver), (rel, msha, psha, chars) in FROZEN.items():
        r = check_group(sku, grp, ver, rel, msha, psha, chars)
        res.append(r)
        flag = "OK " if not r["issues"] else "!! "
        print(f"{flag}{r['key']:<22} {r['dir'][-52:]}")
        for i in r["issues"]:
            print(f"     - {i}")
        if r.get("prompt_chars_crlf") is not None:
            print(f"     chars={r['prompt_chars_crlf']} ref_bytes={r.get('ref_bytes')} model={r.get('model')} "
                  f"dur={r.get('duration')} ratio={r.get('ratio')} roles={r.get('role_order')}")
    print()
    print("=" * 100)
    print("B. 四组未冻结（离线稿）")
    print("=" * 100)
    for (sku, grp, ver), rel in DRAFT.items():
        r = check_group(sku, grp, ver, rel, None, None, None)
        flag = "OK " if not r["issues"] else "!! "
        print(f"{flag}{r['key']:<22} {r['dir'][-52:]}")
        for i in r["issues"]:
            print(f"     - {i}")
        if r.get("prompt_chars_crlf") is not None:
            print(f"     chars={r['prompt_chars_crlf']} files={r.get('files')}")
    # 对比交接资料中的 prompt.txt 与项目内的 prompt.txt
    print()
    print("=" * 100)
    print("C. 交接资料 prompt.txt 与项目内 prompt.txt 是否同字节")
    print("=" * 100)
    for (sku, grp, ver), (rel, *_rest) in list(FROZEN.items()) + [(k, (v,)) for k, v in DRAFT.items()]:
        src = HANDOFF / f"{sku}_{grp}" / "prompt.txt"
        dst = ROOT / rel / "prompt.txt"
        if not src.is_file():
            print(f"-- {sku} {grp}: 交接资料缺 prompt.txt")
            continue
        if not dst.is_file():
            print(f"!! {sku} {grp}: 项目内缺 prompt.txt")
            continue
        a, b = sha(src), sha(dst)
        print(f"{'OK ' if a == b else '!! '}{sku} {grp:<3} handoff={a[:12]} project={b[:12]}"
              f"  bytes {src.stat().st_size}/{dst.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
