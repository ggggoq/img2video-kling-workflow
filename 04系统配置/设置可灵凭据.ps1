[CmdletBinding(PositionalBinding = $false)]
param()

$ErrorActionPreference = 'Stop'
$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$ProjectPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
    throw '未找到项目 Python；请先运行 04系统配置\安装环境.ps1。'
}

$PreviousProjectRoot = [System.Environment]::GetEnvironmentVariable('KLING_WORKFLOW_PROJECT_ROOT', 'Process')
Push-Location $ProjectRoot
try {
    $env:KLING_WORKFLOW_PROJECT_ROOT = $ProjectRoot
    & $ProjectPython -m kling_workflow.cli credential-set
    if ($LASTEXITCODE -ne 0) {
        throw '凭据设置失败；请查看上一条中文错误。'
    }
} finally {
    if ($null -eq $PreviousProjectRoot) {
        Remove-Item Env:KLING_WORKFLOW_PROJECT_ROOT -ErrorAction SilentlyContinue
    } else {
        [System.Environment]::SetEnvironmentVariable('KLING_WORKFLOW_PROJECT_ROOT', $PreviousProjectRoot, 'Process')
    }
    Pop-Location
}
