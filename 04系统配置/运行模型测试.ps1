[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$Command = 'prepare',
    [string]$Plan,
    [string]$RunId,
    [string]$ProjectRoot,
    [switch]$ConfirmPaidRequest
)

$ErrorActionPreference = 'Stop'
$LauncherRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$ProjectPython = Join-Path $LauncherRoot '.venv\Scripts\python.exe'
$ExitCode = 1
$PreviousUtf8 = [Environment]::GetEnvironmentVariable('PYTHONUTF8', 'Process')
$PreviousEncoding = [Environment]::GetEnvironmentVariable('PYTHONIOENCODING', 'Process')
$PreviousConsoleEncoding = [Console]::OutputEncoding
$PreviousOutputEncoding = $OutputEncoding
try {
    if (-not (Test-Path -LiteralPath $ProjectPython -PathType Leaf)) {
        [Console]::Error.WriteLine('Project Python unavailable; restore the existing project venv.')
        exit 1
    }
    if (-not $ProjectRoot) {
        $ProjectRoot = $env:KLING_WORKFLOW_PROJECT_ROOT
        if (-not $ProjectRoot) { $ProjectRoot = $LauncherRoot }
    }
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $OutputEncoding = [Console]::OutputEncoding
    $CliArguments = @('--project-root', $ProjectRoot, $Command)
    if ($PSBoundParameters.ContainsKey('Plan')) { $CliArguments += @('--plan', $Plan) }
    if ($PSBoundParameters.ContainsKey('RunId')) { $CliArguments += @('--run-id', $RunId) }
    if ($ConfirmPaidRequest) { $CliArguments += '--confirm-paid-request' }
    # Nonzero native exit codes must be preserved, not converted to PS errors.
    $PSNativeCommandUseErrorActionPreference = $false
    & $ProjectPython -B -m kling_workflow.model_test_cli @CliArguments
    $ExitCode = $LASTEXITCODE
} catch {
    [Console]::Error.WriteLine('Launcher failed; check the project venv and local permissions.')
    $ExitCode = 1
} finally {
    [Environment]::SetEnvironmentVariable('PYTHONUTF8', $PreviousUtf8, 'Process')
    [Environment]::SetEnvironmentVariable('PYTHONIOENCODING', $PreviousEncoding, 'Process')
    [Console]::OutputEncoding = $PreviousConsoleEncoding
    $OutputEncoding = $PreviousOutputEncoding
}
exit $ExitCode
