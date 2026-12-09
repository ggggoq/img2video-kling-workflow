from pathlib import Path
import json
import re
import pytest

from kling_workflow.cli import _load_prompt_inputs
from kling_workflow.prompting import (
    GARMENT_PROTECTION_SUFFIX,
    OBJECT_CONTINUITY_SUFFIX,
    validate_shots,
)


PROJECT_ROOT = r"F:\桌面 历史资料\个人资料总\gggpt\项目\02图生视频-可灵"
SKILL_PATH = Path(".agents/skills/kling-image-to-video/SKILL.md")
GUIDE_PATH = Path("项目运行说明.md")


def test_skill_describes_the_reviewable_offline_analysis_contract():
    text = SKILL_PATH.read_text(encoding="utf-8")

    assert PROJECT_ROOT in text
    assert "04系统配置\\运行可灵工作流.ps1" in text
    assert "-Command 分析款号" in text
    assert "-FromVersion v001" in text
    assert "必须位于固定项目根目录的 `04_历史版本\\款号\\.workflow\\vNNN`" in text
    assert "02_待审核\\SKU\\v001.mp4" in text
    assert "03_审核通过\\SKU\\SKU_v001.mp4" in text
    assert "04_历史版本\\SKU\\v001.json" in text
    assert "contact_sheet" in text
    assert "view_image" in text
    assert "对清单内每个成功视频" in text
    review_match = re.search(r"```json[ \t]*\r?\n(.*?)\r?\n[ \t]*```", text, re.DOTALL)
    assert review_match is not None
    review_example = json.loads(review_match.group(1))
    expected_review_fields = {
        "动作时间轴",
        "身体朝向",
        "转身方向与角度",
        "左右手动作",
        "手提物状态与换手",
        "步伐",
        "头部与视线",
        "摆臂",
        "衣服整理",
        "插兜",
        "机位高度",
        "景别",
        "构图",
        "运镜",
        "镜头连续性与真实切镜",
        "未知与冲突",
    }
    assert set(review_example) == {"semantic_review"}
    assert set(review_example["semantic_review"]) == expected_review_fields
    assert "save-prompt" in text
    assert "--run" in text and "--analysis" in text and "--shots" in text
    assert "1–6" in text or "1 到 6" in text
    assert "不设固定 10 秒上限" in text
    assert "非整数时长必须在提交前停止" in text
    assert "原速" in text
    assert "prompt_sha256" in text


def test_skill_binds_paid_creation_to_current_approval_and_resume_only():
    text = SKILL_PATH.read_text(encoding="utf-8")

    assert "用户未在当前消息明确发送对应款号的“开始生成视频【款号】”时，不得运行开始生成。" in text
    assert "-Command 开始生成" in text
    assert "--prompt-sha" in text
    assert "--confirm-paid-request" in text
    assert "当前直接消息" in text
    assert "授权必须是当前消息明确表示为该款号开始生成" in text
    assert "不能只因同一消息出现“开始生成”和款号就推定授权" in text
    assert "-Command 继续查询" in text
    assert "不得创建新任务" in text
    assert "不要显示或记录 API Key" in text
    assert "单个隐藏输入框" in text
    assert "Authorization" in text
    assert "不得读取凭据" in text


def test_skill_prefers_linked_account_mcp_for_web_inspiration_credits():
    text = SKILL_PATH.read_text(encoding="utf-8")

    assert "https://klingai.com/mcp" in text
    assert "account.credit.read" in text
    assert "generation.create" in text
    assert "网页端共用" in text
    assert "API Key" in text
    assert "不得自动切换" in text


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
        assert GARMENT_PROTECTION_SUFFIX in shot["prompt"]
        assert shot["prompt"].endswith(OBJECT_CONTINUITY_SUFFIX)
    assert sum(shot["duration"] for shot in shots) > 0

    root = tmp_path / "project"
    (root / "01_素材库" / "KF1").mkdir(parents=True)
    run_dir = root / "04_历史版本" / "KF1" / ".workflow" / "v001"
    run_dir.mkdir(parents=True)
    analysis_path = run_dir / "动作分析.json"
    shots_path = run_dir / "分镜.json"
    analysis_path.write_text('{"动作顺序":"正面自然站立"}', encoding="utf-8")
    shots_path.write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")

    analysis, accepted_shots = _load_prompt_inputs(root, run_dir, analysis_path, shots_path)
    validate_shots(accepted_shots, duration=sum(shot.duration for shot in accepted_shots))
    assert analysis == {"动作顺序": "正面自然站立"}
    assert [(shot.index, shot.duration) for shot in accepted_shots] == [(1, 5)]


def test_processing_log_records_model_role_reason_and_limits_sol_to_one_review(tmp_path):
    from kling_workflow.processing_log import ProcessingLog, ProcessingLogError

    log = ProcessingLog.start(
        tmp_path,
        command="prepare",
        sku="KF1",
        network_mode="offline",
        paid_authorization_present=False,
    )
    log.record_step(
        model="Web", role="source_lookup", reason="核对公开模型能力信息",
        result="完成", evidence="公开产品文档",
    )
    log.record_step(
        model="Luna", role="initial_draft", reason="汇总当前款号本地参考证据",
        result="草稿已保存", evidence="本地联系表",
    )
    log.record_step(
        model="Sol", role="review", reason="执行本轮唯一审核",
        result="通过", evidence="提示词约束检查",
    )
    with pytest.raises(ProcessingLogError, match="一次审核"):
        log.record_step(
            model="Sol", role="review", reason="重复审核",
            result="通过", evidence="重复调用",
        )
    log.record_step(
        model="local", role="query", reason="查询已提交任务",
        result="状态已读取", evidence="本地任务编号",
    )
    log.record_step(
        model="local", role="download", reason="下载明确无水印结果",
        result="校验通过", evidence="本地视频校验",
    )
    log.finish(status="success", exit_code=0)

    lines = log.path.read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in lines]
    steps = [entry for entry in entries if entry["event"] == "step"]
    assert [(entry["model"], entry["role"]) for entry in steps] == [
        ("Web", "source_lookup"),
        ("Luna", "initial_draft"), ("Sol", "review"),
        ("local", "query"), ("local", "download"),
    ]
    assert all(entry.get("reason") and entry.get("recorded_at_utc") for entry in steps)
    assert all(set(entry) <= {
        "schema_version", "event", "recorded_at_utc", "model", "role", "reason",
        "result", "evidence", "exception",
    } for entry in steps)
    assert all("hidden reasoning" not in line.lower() for line in lines)


def test_processing_log_preserves_legacy_timestamp_task_context(tmp_path):
    from kling_workflow.processing_log import ProcessingLog

    log = ProcessingLog.start(
        tmp_path,
        command="record-role-step",
        sku="KF1",
        version="20261027-120000",
        network_mode="offline",
        paid_authorization_present=False,
    )
    with pytest.raises(TypeError):
        log.record_step(
            model="Sol", role="review", reason="复核旧目录任务", result="approved",
            sku="KF1", version="20261027-120000", prompt_sha256="a" * 64,
        )
    log.record_step(
        model="Sol", role="review", reason="复核旧目录任务", result="approved",
        evidence="SHA 已核对", sku="KF1", version="20261027-120000",
    )
    log.finish(status="success", exit_code=0)
    entries = [json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()]
    assert entries[0]["version"] == "20261027-120000"
    assert entries[1]["version"] == "20261027-120000"
    assert "prompt_sha256" not in log.path.read_text(encoding="utf-8")


def test_beginner_guide_has_copy_ready_examples_and_operating_boundaries():
    text = GUIDE_PATH.read_text(encoding="utf-8")

    examples = re.findall(r"```text\s*\n([^`]+?)\n```", text)
    assert len(examples) >= 3
    assert any("分析款号" in example for example in examples)
    assert any("开始生成 +" in example for example in examples)
    assert any("继续查询" in example for example in examples)
    assert "-FromVersion v001" in text
    assert "文件夹路径" in text
    assert "建议命名" in text
    assert "导入并分析" in text
    assert "当前直接消息" in text
    assert "人工复核" in text

    for item in (
        "01_素材库",
        "02_待审核",
        "03_审核通过",
        "04_历史版本",
        "05_系统配置",
        "需求.txt",
        "审核标准.txt",
        "动作参考视频",
        "0.25 秒",
        "固定为 9:16",
        "aspect_ratio='9:16'",
        "不得删减",
        "审核通过",
        "每款一个视频",
        "设置可灵凭据.ps1",
        "公网 IP",
        "继续查询",
        r"02_待审核\SKU\v001.mp4",
        r"03_审核通过\SKU\SKU_v001.mp4",
        r"04_历史版本\SKU\v001.json",
        "v1000",
        "audit_status",
        "MCP",
        r"F:\桌面 历史资料\个人资料总\gggpt\软件\kling-workflow-install\wheelhouse",
    ):
        assert item in text
