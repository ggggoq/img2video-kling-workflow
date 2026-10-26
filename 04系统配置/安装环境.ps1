[CmdletBinding(PositionalBinding = $false)]
param()

$ErrorActionPreference = 'Stop'
$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$VenvDirectory = Join-Path $ProjectRoot '.venv'
$ProjectPython = Join-Path $VenvDirectory 'Scripts\python.exe'
$BundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
$Wheelhouse = 'F:\桌面 历史资料\个人资料总\gggpt\软件\kling-workflow-install\wheelhouse'
$LockFile = Join-Path $ProjectRoot 'requirements.lock.txt'

if (-not (Test-Path -LiteralPath $Wheelhouse -PathType Container)) {
    throw '离线依赖目录不存在，未联网安装；请先准备固定版本的 wheel 文件。'
}

if (Test-Path -LiteralPath $ProjectPython -PathType Leaf) {
    $BootstrapPython = $ProjectPython
} elseif (Test-Path -LiteralPath $VenvDirectory) {
    throw '项目虚拟环境已存在但缺少 Python；为保护现有环境，安装已停止。'
} elseif (Test-Path -LiteralPath $BundledPython -PathType Leaf) {
    $BootstrapPython = $BundledPython
} else {
    $BootstrapPython = Read-Host '未找到项目或 Codex Python，请输入 Python 3.12 的 python.exe 完整路径'
    if (-not (Test-Path -LiteralPath $BootstrapPython -PathType Leaf)) {
        throw '指定的 Python 文件不存在，未修改项目环境。'
    }
}

$PythonVersion = (& $BootstrapPython --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $PythonVersion -notmatch '^Python 3\.12\.') {
    throw '需要 Python 3.12；项目环境未被替换。'
}

if (-not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
    & $BootstrapPython -m venv $VenvDirectory
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
        throw '无法创建项目虚拟环境；未删除任何现有文件。'
    }
}

$InstallArguments = @(
    '-m', 'pip', 'install', '--disable-pip-version-check', '--no-index',
    '--find-links', $Wheelhouse, '--requirement', $LockFile
)
& $ProjectPython @InstallArguments
if ($LASTEXITCODE -ne 0) {
    throw '离线依赖安装失败；请检查固定版本 wheel 是否齐全。'
}

$BuildToolArguments = @(
    '-m', 'pip', 'install', '--disable-pip-version-check', '--no-index',
    '--find-links', $Wheelhouse, '--no-deps', 'setuptools==84.2.1', 'wheel==0.48.0'
)
& $ProjectPython @BuildToolArguments
if ($LASTEXITCODE -ne 0) {
    throw '离线构建工具安装失败；请检查 wheelhouse 中的固定版本 wheel。'
}

$ProjectInstallArguments = @(
    '-m', 'pip', 'install', '--disable-pip-version-check', '--no-index',
    '--no-deps', '--no-build-isolation', '-e', $ProjectRoot
)
& $ProjectPython @ProjectInstallArguments
if ($LASTEXITCODE -ne 0) {
    throw '本地项目离线安装失败；请检查项目文件和虚拟环境。'
}

Write-Output '可灵工作流本地环境已就绪。'
