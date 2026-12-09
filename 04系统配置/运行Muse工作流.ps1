[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$Command,

    [string]$Sku,
    [string]$Version,
    [string]$PromptFile,
    [string]$PromptSha256,
    [string]$ModelImage,
    [string]$ReverseFlat,
    [string]$ActionStoryboard,
    [string]$SourceVideo,
    [string]$Seconds = '20',
    [switch]$ConfirmPaidRequest,
    [switch]$ConfirmMediaUpload,
    [switch]$ConfirmVideoContinuation
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$ProjectPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
    throw '未找到项目 Python；请先运行 04系统配置\安装环境.ps1。'
}

$CliArguments = @($Command)
switch ($Command) {
    '模型目录只读检查' { $CliArguments = @('list-models') }
    '检查凭据' { $CliArguments = @('credential-status') }
    '设置凭据' { $CliArguments = @('set-credential') }
    '三图离线预检' {
        $CliArguments = @('preview-image', '--sku', $Sku, '--version', $Version, '--prompt-file', $PromptFile,
            '--model-image', $ModelImage, '--reverse-flat', $ReverseFlat, '--action-storyboard', $ActionStoryboard)
    }
    '视频续写离线预检' {
        $CliArguments = @('preview-video', '--sku', $Sku, '--version', $Version, '--prompt-file', $PromptFile,
            '--model-image', $ModelImage, '--reverse-flat', $ReverseFlat, '--source-video', $SourceVideo,
            '--seconds', [string]$Seconds)
    }
    '提交三图任务' {
        $CliArguments = @('submit-image', '--sku', $Sku, '--version', $Version, '--prompt-file', $PromptFile,
            '--model-image', $ModelImage, '--reverse-flat', $ReverseFlat, '--action-storyboard', $ActionStoryboard,
            '--prompt-sha256', $PromptSha256)
        if ($ConfirmPaidRequest) { $CliArguments += '--confirm-paid-request' }
    }
    '提交视频续写' {
        $CliArguments = @('submit-video', '--sku', $Sku, '--version', $Version, '--prompt-file', $PromptFile,
            '--model-image', $ModelImage, '--reverse-flat', $ReverseFlat, '--source-video', $SourceVideo,
            '--seconds', [string]$Seconds, '--prompt-sha256', $PromptSha256
        )
        if ($ConfirmPaidRequest) { $CliArguments += '--confirm-paid-request' }
        if ($ConfirmMediaUpload) { $CliArguments += '--confirm-media-upload' }
        if ($ConfirmVideoContinuation) { $CliArguments += '--confirm-video-continuation' }
    }
    '继续查询' {
        $CliArguments = @('resume', '--sku', $Sku, '--version', $Version)
    }
    default { }
}

$PreviousProjectRoot = [System.Environment]::GetEnvironmentVariable('MUSE_BRIDGE_PROJECT_ROOT', 'Process')
Push-Location $ProjectRoot
try {
    $env:MUSE_BRIDGE_PROJECT_ROOT = $ProjectRoot
    & $ProjectPython -m kling_workflow.muse_bridge @CliArguments
    if ($LASTEXITCODE -ne 0) {
        throw 'Muse 工作流执行失败；请查看上一条安全状态结果。'
    }
} finally {
    if ($null -eq $PreviousProjectRoot) {
        Remove-Item Env:MUSE_BRIDGE_PROJECT_ROOT -ErrorAction SilentlyContinue
    } else {
        [System.Environment]::SetEnvironmentVariable('MUSE_BRIDGE_PROJECT_ROOT', $PreviousProjectRoot, 'Process')
    }
    Pop-Location
}
