import json
from pathlib import Path

from PIL import Image

from kling_workflow import muse_bridge, muse_client, muse_credentials


class NoCredentialAccess:
    def __init__(self):
        self.status_calls = 0
        self.read_calls = 0

    def status(self):
        self.status_calls += 1
        return {"api-key": "ABSENT"}

    def read(self):
        self.read_calls += 1
        raise AssertionError("offline preview must not read credentials")


class NoNetworkClient:
    def __init__(self, api_key_provider):
        self.provider = api_key_provider

    def close(self):
        return None

    def get_model_catalog(self):
        raise AssertionError("offline preview must not access network")

    def post_video(self, body):
        raise AssertionError("offline preview must not submit")


def test_cli_three_image_preview_is_offline_and_reports_review_artifact(tmp_path, monkeypatch, capsys):
    prompt = tmp_path / "review prompt.txt"
    prompt.write_text("模特按分镜自然向前走。", encoding="utf-8")
    image_paths = []
    for name, color in (("model.png", "red"), ("reverse.png", "blue"), ("story.png", "green")):
        path = tmp_path / name
        Image.new("RGB", (9, 16), color).save(path)
        image_paths.append(path)
    credentials = NoCredentialAccess()
    monkeypatch.setenv("MUSE_BRIDGE_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setattr(muse_credentials, "MuseCredentialStore", lambda: credentials)
    monkeypatch.setattr(muse_client, "MuseClient", NoNetworkClient)

    code = muse_bridge.main([
        "preview-image", "--sku", "SKU1", "--version", "v001",
        "--prompt-file", str(prompt), "--model-image", str(image_paths[0]),
        "--reverse-flat", str(image_paths[1]), "--action-storyboard", str(image_paths[2]),
    ])

    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert output["state"] == "validated"
    assert output["submitted"] is False
    assert output["seconds"] == "10"
    assert output["aspect_ratio"] == "9:16"
    assert output["prompt_review_path"].endswith("v001.prompt.txt")
    assert credentials.status_calls == 0
    assert credentials.read_calls == 0


def test_cli_logs_preview_refusal_and_argument_parse_failure_without_prompt_data(tmp_path, monkeypatch, capsys):
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("模特按分镜自然向前走。", encoding="utf-8")
    images = []
    for name, color in (("model.png", "red"), ("reverse.png", "blue"), ("story.png", "green")):
        path = tmp_path / name
        Image.new("RGB", (9, 16), color).save(path)
        images.append(path)
    monkeypatch.setenv("MUSE_BRIDGE_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setattr(muse_client, "MuseClient", NoNetworkClient)
    common = ["--sku", "SKU1", "--version", "v001", "--prompt-file", str(prompt),
              "--model-image", str(images[0]), "--reverse-flat", str(images[1]),
              "--action-storyboard", str(images[2])]

    assert muse_bridge.main(["preview-image", *common]) == 0
    preview_output = json.loads(capsys.readouterr().out)
    assert muse_bridge.main(["submit-image", *common, "--prompt-sha256", preview_output["prompt_sha256"]]) != 0
    assert muse_bridge.main(["preview-image", "--sku"]) != 0
    capsys.readouterr()

    logs = list((tmp_path / "06_处理日志").glob("*.jsonl"))
    assert len(logs) == 3
    for path in logs:
        content = path.read_text(encoding="utf-8")
        assert preview_output["prompt_sha256"] not in content
        assert "https://" not in content


def test_powershell_launcher_uses_windows_powershell_compatible_utf8_bom():
    project_root = Path(__file__).resolve().parents[1]
    launcher = project_root / "04系统配置" / "运行Muse工作流.ps1"
    raw = launcher.read_bytes()

    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    assert "ValidateSet('模型目录只读检查'" not in text
    assert "Parameter(Mandatory = $true)" not in text


def test_cli_parse_errors_are_redacted_and_help_still_works(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MUSE_BRIDGE_PROJECT_ROOT", str(tmp_path))
    sentinel = "SYNTHETIC_SECRET_SENTINEL"

    malformed = [
        [f"https://example.invalid/?token={sentinel}"],
        ["preview-image", f"--{sentinel}"],
        ["preview-video", "--seconds", sentinel],
        ["preview-video", "--seconds", "7"],
    ]
    for arguments in malformed:
        assert muse_bridge.main(arguments) != 0
        captured = capsys.readouterr()
        assert sentinel not in captured.out + captured.err
        assert json.loads(captured.out)["message"] == "命令参数缺失或无效"

    assert muse_bridge.main(["--help"]) == 0
    assert "usage:" in capsys.readouterr().out
    logs = list((tmp_path / "06_处理日志").glob("*.jsonl"))
    assert len(logs) == 5
    assert all('"status":"refused"' in path.read_text(encoding="utf-8") for path in logs[:4])

