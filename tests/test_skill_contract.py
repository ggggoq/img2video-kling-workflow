from pathlib import Path
import json
import re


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
