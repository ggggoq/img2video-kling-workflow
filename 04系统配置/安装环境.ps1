[CmdletBinding(PositionalBinding = $false)]
param([switch]$Online)

$ErrorActionPreference = 'Stop'
$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$VenvDirectory = Join-Path $ProjectRoot '.venv'
$ProjectPython = Join-Path $VenvDirectory 'Scripts\python.exe'
$BundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
$LockFile = Join-Path $ProjectRoot 'requirements.lock.txt'

# 2026-12-09：默认仍离线；新电脑可使用项目内 wheelhouse 或显式选择 -Online。
$PackageSource = @()
if (-not $Online) {
    $Wheelhouse = Join-Path $ProjectRoot 'wheelhouse'
    if ($env:KLING_WHEELHOUSE) {
        $Wheelhouse = $env:KLING_WHEELHOUSE
        if (-not [System.IO.Path]::IsPathRooted($Wheelhouse)) {
            $Wheelhouse = Join-Path $ProjectRoot $Wheelhouse
        }
    } elseif (-not (Test-Path -LiteralPath $Wheelhouse -PathType Container)) {
        $Wheelhouse = 'F:\桌面 历史资料\个人资料总\gggpt\软件\kling-workflow-install\wheelhouse'
    }
    if (-not (Test-Path -LiteralPath $Wheelhouse -PathType Container)) {
        throw '离线依赖目录不存在；请准备 wheelhouse、设置 KLING_WHEELHOUSE，或显式使用 -Online。'
    }
    $PackageSource = @('--no-index', '--find-links', $Wheelhouse)
}

$PythonArgs = @()
if (Test-Path -LiteralPath $ProjectPython -PathType Leaf) {
    $BootstrapPython = $ProjectPython
} elseif (Test-Path -LiteralPath $VenvDirectory) {
    throw '现有 .venv 缺少 Windows Python；请在不含旧 .venv 的下载副本中安装。'
} elseif ($env:KLING_PYTHON) {
    $BootstrapPython = $env:KLING_PYTHON
} elseif (Test-Path -LiteralPath $BundledPython -PathType Leaf) {
    $BootstrapPython = $BundledPython
} else {
    $Launcher = Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue
    if (-not $Launcher) {
        throw '找不到 Python 启动器；请安装 Python 3.12，或将 KLING_PYTHON 设为其 python.exe 路径。'
    }
    $BootstrapPython = $Launcher.Source
    $PythonArgs = @('-3.12')
}

$PythonVersion = (& $BootstrapPython @PythonArgs --version | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $PythonVersion -notmatch '^Python 3\.12\.') {
    throw '需要 Python 3.12；项目环境未被替换。'
}

if (-not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
    & $BootstrapPython @PythonArgs -m venv $VenvDirectory
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
        throw '无法创建项目虚拟环境；未删除任何现有文件。'
    }
}

$WheelInstall = @('-m', 'pip', 'install', '--disable-pip-version-check', '--only-binary=:all:') + $PackageSource
& $ProjectPython @WheelInstall --requirement $LockFile 'setuptools==84.2.1' 'wheel==0.48.0'
if ($LASTEXITCODE -ne 0) {
    throw '依赖安装失败；请查看上方错误并检查当前 Windows 架构的固定版本 wheel 是否可用。'
}

$ProjectInstallArguments = @(
    '-m', 'pip', 'install', '--disable-pip-version-check', '--no-index',
    '--no-deps', '--no-build-isolation', '-e', $ProjectRoot
)
& $ProjectPython @ProjectInstallArguments
if ($LASTEXITCODE -ne 0) {
    throw '本地项目安装失败；请检查项目文件和虚拟环境。'
}

& $ProjectPython -m pip check
if ($LASTEXITCODE -ne 0) {
    throw '依赖一致性检查失败；请查看上方错误。'
}
Write-Output '可灵工作流本地环境已就绪。'
