"""对交接的 12 组跑 bridge.prepare()，纯本地校验，不联网不上传不建单。

输出每组：是否可 prepare、角色顺序、四图尺寸、参考片时长、请求体字节、失败原因。
用法： ./.venv/Scripts/python.exe _kf_prepare_audit.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵")
sys.path.insert(0, str(ROOT / "src"))

from kling_workflow.minimax_bridge import MiniMaxBridge, MiniMaxBridgeError  # noqa: E402

GROUPS = {
    "QF92323954 G2 v002": ".minimax_bridge/staging/executor2_QF92323954_20261114/G2_v002_R04/manifest.json",
    "QF92323954 G3 v003": ".minimax_bridge/staging/executor2_QF92323954_20261114/G3_v003_R02/manifest.json",
    "QF92323954 G4 v005": ".minimax_bridge/staging/executor2_QF92323954_20261114/G4_v005_R02/manifest.json",
    "KF94413070 G3 v006": ".minimax_bridge/staging/executor2_KF94413070_G3_v006_R02_20261114/manifest.json",
    "KF95497470 G3 v006": ".minimax_bridge/staging/executor1_KF95497470_G3_v006_dot_revision_02_DOT-20261114-KF95497470-G3-REWRITE-01/manifest.json",
    "NF95412560 G3 v007": ".minimax_bridge/staging/executor2_NF95412560_G3_v007_R01_20261114/manifest.json",
    "KF96456882 G1 v001": "06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R04/G1/manifest.json",
    "KF96456882 G4 v004": "06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R04/G4/manifest.json",
    "QF92323954 G1 v001": ".minimax_bridge/staging/executor2_QF92323954_20261114/G1_v001_R03/manifest.json",
    "NF96413070 G2 v005": ".minimax_bridge/staging/executor1_NF96413070_G2_v005_dot_revision_04_DOT-20261114-NF96413070-G2-REWRITE-01/manifest.json",
    "KF96456882 G2 v002": "06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R05/G2/manifest.json",
    "KF96456882 G3 v003": "06_处理日志/2026-11-16_DOT-20261116-KF96456882-E3-PREP-01/R03/G3/manifest.json",
}


def main() -> int:
    bridge = MiniMaxBridge(ROOT)
    ok = 0
    for label, rel in GROUPS.items():
        p = ROOT / rel
        if not p.is_file():
            print(f"!! {label:<20} manifest 缺失 {rel}")
            continue
        try:
            prep = bridge.prepare(p)
        except MiniMaxBridgeError as exc:
            print(f"XX {label:<20} FAIL: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001
            print(f"XX {label:<20} ERROR: {type(exc).__name__} {exc}")
            continue
        ok += 1
        sz = prep.request_body_bytes if hasattr(prep, "request_body_bytes") else "?"
        print(f"OK {label:<20} sku={prep.sku} ver={prep.version} roles={list(prep.roles)} "
              f"assets={len(prep.assets)} body={sz}B")
        for a in prep.assets:
            print(f"     {a.role:<18} {a.width}x{a.height} {a.size_bytes/1048576:6.2f}MB")
    print(f"\n可 prepare：{ok}/{len(GROUPS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
