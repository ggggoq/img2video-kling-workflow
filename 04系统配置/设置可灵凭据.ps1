[CmdletBinding(PositionalBinding = $false)]
param()

$ErrorActionPreference = 'Stop'
$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$ProjectPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
    throw '未找到项目 Python；请先运行 04系统配置\安装环境.ps1。'
}

Push-Location $ProjectRoot
try {
    & $ProjectPython -m kling_workflow.cli credential-set
    if ($LASTEXITCODE -ne 0) {
        throw '凭据设置失败；请查看上一条中文错误。'
    }
} finally {
    Pop-Location
}
