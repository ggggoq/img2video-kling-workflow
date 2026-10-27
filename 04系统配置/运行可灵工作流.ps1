[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('初始化', '分析款号', '检查凭据', '设置凭据', '检查连接', '开始生成', '继续查询', '人工水印复核', '本地恢复水印复核')]
    [string]$Command,

    [string]$Sku,

    [string]$PromptSha,
    [string]$Version,
    [string]$TaskId,
    [string]$Evidence,
    [string]$RunDirectory
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$ProjectPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
    throw '未找到项目 Python；请先运行 04系统配置\安装环境.ps1。'
}

switch ($Command) {
    '初始化' {
        $CliArguments = @('init')
    }
    '分析款号' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '分析款号需要提供款号。' }
        $CliArguments = @('prepare', '--sku', $Sku)
    }
    '检查凭据' {
        $CliArguments = @('credential-status')
    }
    '设置凭据' {
        $CliArguments = @('credential-set')
    }
    '检查连接' {
        $CliArguments = @('check-connection')
    }
    '开始生成' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '开始生成需要提供款号。' }
        if ($PromptSha -notmatch '^[0-9a-fA-F]{64}$') { throw '提示词 SHA 必须为 64 位十六进制字符串。' }
        $CliArguments = @('generate', '--sku', $Sku, '--prompt-sha', $PromptSha, '--confirm-paid-request')
    }
    '继续查询' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '继续查询需要提供款号。' }
        $CliArguments = @('resume', '--sku', $Sku)
    }
    '人工水印复核' {
        if ([string]::IsNullOrWhiteSpace($RunDirectory)) { throw '人工水印复核需要提供 RunDirectory。' }
        if ([string]::IsNullOrWhiteSpace($Evidence)) { throw '人工水印复核需要记录逐帧人工复核证据。' }
        $CliArguments = @('verify-no-watermark', '--run', $RunDirectory, '--evidence', $Evidence)
    }
    '本地恢复水印复核' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '本地恢复水印复核需要提供款号。' }
        if ($Version -notmatch '^v\d{3,}$') { throw '本地恢复水印复核需要提供 v001 格式版本号。' }
        $CliArguments = @('resume-local-validation', '--sku', $Sku, '--version', $Version)
        if (-not [string]::IsNullOrWhiteSpace($TaskId)) { $CliArguments += @('--task-id', $TaskId) }
    }
    default {
        throw '不支持的固定命令。'
    }
}

$PreviousProjectRoot = [System.Environment]::GetEnvironmentVariable('KLING_WORKFLOW_PROJECT_ROOT', 'Process')
Push-Location $ProjectRoot
try {
    $env:KLING_WORKFLOW_PROJECT_ROOT = $ProjectRoot
    & $ProjectPython -m kling_workflow.cli @CliArguments
    if ($LASTEXITCODE -ne 0) {
        throw '可灵工作流执行失败；请查看上一条中文错误。'
    }
} finally {
    if ($null -eq $PreviousProjectRoot) {
        Remove-Item Env:KLING_WORKFLOW_PROJECT_ROOT -ErrorAction SilentlyContinue
    } else {
        [System.Environment]::SetEnvironmentVariable('KLING_WORKFLOW_PROJECT_ROOT', $PreviousProjectRoot, 'Process')
    }
    Pop-Location
}
