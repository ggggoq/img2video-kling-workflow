from pathlib import Path
import json
import re

from kling_workflow.cli import _load_prompt_inputs
from kling_workflow.prompting import GARMENT_PROTECTION_SUFFIX, validate_shots


PROJECT_ROOT = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵"
SKILL_PATH = Path(".agents/skills/kling-image-to-video/SKILL.md")
GUIDE_PATH = Path("项目运行说明.md")


def test_skill_describes_the_reviewable_offline_analysis_contract():
    text = SKILL_PATH.read_text(encoding="utf-8")

    assert PROJECT_ROOT in text
    assert "04系统配置\\运行可灵工作流.ps1" in text
    assert "-Command 分析款号" in text
    assert "必须位于固定项目根目录的 `03生成结果\\款号\\时间戳` 下" in text
    assert "contact_sheet" in text
    assert "view_image" in text
    assert "对清单内每个成功视频" in text
    review_match = re.search(r"```json[ \t]*\r?\n(.*?)\r?\n[ \t]*```", text, re.DOTALL)
    assert review_match is not None
    review_example = json.loads(review_match.group(1))
    expected_review_fields = {
        "动作顺序",
        "朝向变化",
        "景别与机位",
        "运镜方式",
        "剪辑节奏",
        "建议分镜",
        "应避免的动作",
    }
    assert set(review_example) == {"semantic_review"}
    assert set(review_example["semantic_review"]) == expected_review_fields
    assert "save-prompt" in text
    assert "--run" in text and "--analysis" in text and "--shots" in text
    assert "1–6" in text or "1 到 6" in text
    assert "10 秒" in text
    assert "prompt_sha256" in text


def test_skill_binds_paid_creation_to_current_approval_and_resume_only():
    text = SKILL_PATH.read_text(encoding="utf-8")

    assert "用户未明确发送“开始生成 + 款号”时，不得运行开始生成。" in text
    assert "-Command 开始生成" in text
    assert "--prompt-sha" in text
    assert "--confirm-paid-request" in text
    assert "当前直接消息" in text
    assert "授权必须是当前消息明确表示为该款号开始生成" in text
    assert "不能只因同一消息出现“开始生成”和款号就推定授权" in text
    assert "-Command 继续查询" in text
    assert "不得创建新任务" in text
    assert "不要显示或记录 Access Key、Secret Key、JWT" in text
    assert "Authorization" in text
    assert "不得读取凭据" in text


def test_skill_shots_json_example_is_a_top_level_array(tmp_path):
    text = SKILL_PATH.read_text(encoding="utf-8")

    assert "新建 `分镜.json`" in text
    assert "顶层必须直接是数组" in text
    assert "不能包装在含 `shots` 或 `镜头列表` 的对象中" in text
    fenced_json = re.findall(r"```json[ \t]*\r?\n(.*?)\r?\n[ \t]*```", text, re.DOTALL)
    parsed_examples = [json.loads(example) for example in fenced_json]
    shot_examples = [example for example in parsed_examples if isinstance(example, list)]

    assert shot_examples, "The skill needs a complete JSON shot plan whose top level is an array."
    shots = shot_examples[0]
    assert 1 <= len(shots) <= 6
    for expected_index, shot in enumerate(shots, start=1):
        assert isinstance(shot, dict)
        assert set(shot) == {"index", "duration", "prompt"}
        assert type(shot["index"]) is int and shot["index"] == expected_index
        assert type(shot["duration"]) is int and shot["duration"] >= 1
        assert isinstance(shot["prompt"], str) and 0 < len(shot["prompt"]) <= 512
        assert "<<<element_1>>>" in shot["prompt"]
        assert shot["prompt"].endswith(GARMENT_PROTECTION_SUFFIX)
    assert sum(shot["duration"] for shot in shots) <= 10

    root = tmp_path / "project"
    run_dir = root / "03生成结果" / "KF1" / "20261026-000000"
    run_dir.mkdir(parents=True)
    analysis_path = run_dir / "动作分析.json"
    shots_path = run_dir / "分镜.json"
    analysis_path.write_text('{"动作顺序":"正面自然站立"}', encoding="utf-8")
    shots_path.write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")

    analysis, accepted_shots = _load_prompt_inputs(root, run_dir, analysis_path, shots_path)
    validate_shots(accepted_shots, duration=sum(shot.duration for shot in accepted_shots))
    assert analysis == {"动作顺序": "正面自然站立"}
    assert [(shot.index, shot.duration) for shot in accepted_shots] == [(1, 5)]


def test_beginner_guide_has_copy_ready_examples_and_operating_boundaries():
    text = GUIDE_PATH.read_text(encoding="utf-8")

    examples = re.findall(r"```text\s*\n([^`]+?)\n```", text)
    assert len(examples) >= 3
    assert any("分析款号" in example for example in examples)
    assert any("开始生成 +" in example for example in examples)
    assert any("继续查询" in example for example in examples)

    for item in (
        "01效果参考视频",
        "02款号参考图",
        "03生成结果",
        "04系统配置",
        "正面",
        "2–4 张",
        "最多 4 张",
        "每款一个视频",
        "设置可灵凭据.ps1",
        "公网 IP",
        "03生成结果",
        "继续查询",
        r"F:\桌面 历史资料\个人资料总\gggpt\软件",
    ):
        assert item in text
