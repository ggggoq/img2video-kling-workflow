[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('初始化', '建议命名', '导入并分析', '分析款号', '选择参考组', '检查凭据', '设置凭据', '检查连接', '检查接口', '确认未创建恢复', '开始生成', '审核通过', '审核不通过归档', '继续查询', '登记外部任务', '导入外部结果', '人工水印复核', '本地恢复水印复核', 'Omni离线预检', 'Omni只读检查', 'Omni提交', 'Omni继续查询', 'Omni设置凭据', 'MiniMax离线预检', 'MiniMax批量预检', 'MiniMax提交', 'MiniMax批量提交', 'MiniMax继续查询')]
    [string]$Command,

    [string]$Sku,

    [string]$SourceFolder,
    [string]$RolesJson,

    [string]$PromptSha,
    [string]$Version,
    [string]$FromVersion,

    [string]$ReferenceNumber,

    [string]$TaskId,

    [string]$ExternalTaskId,

    [ValidateSet('mcp', 'api')]
    [string]$Provider = 'mcp',

    [string]$VideoPath,
    [string]$Evidence,
    [string]$Reason,
    [string]$RunDirectory,
    [string]$ManifestPath,
    [string[]]$ApprovalPath,
    [string[]]$ManifestPaths,
    [ValidateSet('omni-fast-v2v-no-water', 'omni-fast', 'omni-fast-no-water')]
    [string]$OmniModel = 'omni-fast-no-water',
    [switch]$ConfirmPaidRequest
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
    '建议命名' {
        if ([string]::IsNullOrWhiteSpace($SourceFolder)) { throw '建议命名需要提供 SourceFolder。' }
        if ([string]::IsNullOrWhiteSpace($RolesJson)) { throw '建议命名需要提供由 Codex 视觉识别生成的 RolesJson。' }
        $CliArguments = @('suggest-names', '--source', $SourceFolder, '--roles-json', $RolesJson)
        if (-not [string]::IsNullOrWhiteSpace($Sku)) {
            $CliArguments += @('--sku', $Sku)
        }
    }
    '导入并分析' {
        if ([string]::IsNullOrWhiteSpace($SourceFolder)) { throw '导入并分析需要提供 SourceFolder。' }
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '导入并分析需要提供 Sku。' }
        $CliArguments = @('import-and-prepare', '--source', $SourceFolder, '--sku', $Sku)
        if (-not [string]::IsNullOrWhiteSpace($RolesJson)) { $CliArguments += @('--roles-json', $RolesJson) }
    }
    '分析款号' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '分析款号需要提供款号。' }
        $CliArguments = @('prepare', '--sku', $Sku)
        if (-not [string]::IsNullOrWhiteSpace($FromVersion)) {
            if ($FromVersion -notmatch '^v\d{3,}$') { throw '修改源版本必须为 v001 格式。' }
            $CliArguments += @('--from', $FromVersion)
        }
    }
    '选择参考组' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '选择参考组需要提供款号。' }
        $CliArguments = @('select-reference-groups', '--sku', $Sku)
        if (-not [string]::IsNullOrWhiteSpace($ReferenceNumber)) {
            $CliArguments += @('--number', $ReferenceNumber)
        }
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
    '检查接口' {
        $CliArguments = @('provider-status')
    }
    '确认未创建恢复' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '确认未创建恢复需要提供款号。' }
        if ($Version -notmatch '^v(?:00[1-9]|0[1-9]\d|[1-9]\d{2,})$') { throw '确认未创建恢复需要提供 v001 格式版本号。' }
        $CliArguments = @('resolve-creation-unknown', '--sku', $Sku, '--version', $Version, '--confirm-no-task-no-charge')
    }
    '开始生成' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '开始生成需要提供款号。' }
        if ([string]::IsNullOrWhiteSpace($PromptSha)) {
            $CliArguments = @('batch-generate', '--sku', $Sku, '--confirm-paid-request')
            if (-not [string]::IsNullOrWhiteSpace($ReferenceNumber)) {
                $CliArguments += @('--number', $ReferenceNumber)
            }
        } else {
            if ($PromptSha -notmatch '^[0-9a-fA-F]{64}$') { throw '提示词 SHA 必须为 64 位十六进制字符串。' }
            $CliArguments = @('generate', '--sku', $Sku, '--prompt-sha', $PromptSha, '--confirm-paid-request')
        }
    }
    '审核通过' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '审核通过需要提供款号。' }
        if ($Version -notmatch '^v\d{3,}$') { throw '审核通过需要提供 v001 格式版本号。' }
        $CliArguments = @('approve', '--sku', $Sku, '--version', $Version)
    }
    '审核不通过归档' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '审核不通过归档需要提供款号。' }
        if ($Version -notmatch '^v\d{3,}$') { throw '审核不通过归档需要提供 v001 格式版本号。' }
        if ([string]::IsNullOrWhiteSpace($Reason)) { throw '审核不通过归档需要提供简短失败原因。' }
        $CliArguments = @('reject', '--sku', $Sku, '--version', $Version, '--reason', $Reason)
    }
    '继续查询' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '继续查询需要提供款号。' }
        $CliArguments = @('resume', '--sku', $Sku)
    }
    '登记外部任务' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '登记外部任务需要提供款号。' }
        if ($Version -notmatch '^v\d{3,}$') { throw '登记外部任务需要提供 v001 格式版本号。' }
        if ($PromptSha -notmatch '^[0-9a-fA-F]{64}$') { throw '提示词 SHA 必须为 64 位十六进制字符串。' }
        if ([string]::IsNullOrWhiteSpace($TaskId) -or [string]::IsNullOrWhiteSpace($ExternalTaskId)) { throw '登记外部任务需要提供 task_id 和 external_task_id。' }
        $CliArguments = @('register-external-task', '--sku', $Sku, '--version', $Version, '--prompt-sha', $PromptSha, '--task-id', $TaskId, '--external-task-id', $ExternalTaskId, '--provider', $Provider, '--confirm-paid-request')
    }
    '导入外部结果' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw '导入外部结果需要提供款号。' }
        if ($Version -notmatch '^v\d{3,}$') { throw '导入外部结果需要提供 v001 格式版本号。' }
        if ([string]::IsNullOrWhiteSpace($TaskId) -or [string]::IsNullOrWhiteSpace($VideoPath)) { throw '导入外部结果需要提供 task_id 和本地 VideoPath。' }
        $CliArguments = @('complete-external-task', '--sku', $Sku, '--version', $Version, '--task-id', $TaskId, '--video-path', $VideoPath)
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
    'Omni离线预检' {
        if ([string]::IsNullOrWhiteSpace($ManifestPath)) { throw 'Omni离线预检需要提供项目内 ManifestPath。' }
        $CliArguments = @('-m', 'kling_workflow.omni_bridge', 'preview', '--manifest', $ManifestPath)
    }
    'Omni只读检查' {
        $CliArguments = @('-m', 'kling_workflow.omni_bridge', 'read-only-check', '--model', $OmniModel)
    }
    'Omni提交' {
        if ([string]::IsNullOrWhiteSpace($ManifestPath)) { throw 'Omni提交需要提供项目内 ManifestPath。' }
        if (-not $ConfirmPaidRequest) { throw 'Omni提交必须显式提供 -ConfirmPaidRequest。' }
        $CliArguments = @('-m', 'kling_workflow.omni_bridge', 'submit', '--manifest', $ManifestPath, '--confirm-paid-request')
    }
    'Omni继续查询' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw 'Omni继续查询需要提供 Sku。' }
        if ($Version -notmatch '^v(?:00[1-9]|0[1-9]\d|[1-9]\d{2,5})$') { throw 'Omni继续查询需要提供 v001 格式版本号。' }
        $CliArguments = @('-m', 'kling_workflow.omni_bridge', 'resume', '--sku', $Sku, '--version', $Version)
    }
    'Omni设置凭据' {
        $CliArguments = @('-m', 'kling_workflow.omni_bridge', 'set-credential')
    }
    'MiniMax离线预检' {
        if ([string]::IsNullOrWhiteSpace($ManifestPath)) { throw 'MiniMax离线预检需要提供项目内 ManifestPath。' }
        $CliArguments = @('-m', 'kling_workflow.minimax_cli', 'preview', '--manifest', $ManifestPath)
    }
    'MiniMax批量预检' {
        $SelectedManifests = $ManifestPaths
        if (-not $SelectedManifests -or $SelectedManifests.Count -eq 0) {
            if (-not [string]::IsNullOrWhiteSpace($ManifestPath)) { $SelectedManifests = @($ManifestPath) }
        }
        if (-not $SelectedManifests -or $SelectedManifests.Count -eq 0) { throw 'MiniMax批量预检需要提供一个或多个 ManifestPaths。' }
        $CliArguments = @('-m', 'kling_workflow.minimax_cli', 'batch-preview')
        foreach ($SelectedManifest in $SelectedManifests) { $CliArguments += @('--manifest', $SelectedManifest) }
    }
    'MiniMax提交' {
        if ([string]::IsNullOrWhiteSpace($ManifestPath)) { throw 'MiniMax提交需要提供 ManifestPath。' }
        if (-not $ApprovalPath -or $ApprovalPath.Count -ne 1 -or [string]::IsNullOrWhiteSpace($ApprovalPath[0])) { throw 'MiniMax提交需要提供一份主管签署的 ApprovalPath。' }
        if (-not $ConfirmPaidRequest) { throw 'MiniMax提交必须显式提供 -ConfirmPaidRequest。' }
        $CliArguments = @('-m', 'kling_workflow.minimax_cli', 'submit', '--manifest', $ManifestPath, '--approval-file', $ApprovalPath[0], '--confirm-paid-request')
    }
    'MiniMax批量提交' {
        if (-not $ManifestPaths -or $ManifestPaths.Count -eq 0) { throw 'MiniMax批量提交需要提供 ManifestPaths。' }
        if (-not $ApprovalPath) { throw 'MiniMax批量提交需要按顺序提供对应的 ApprovalPath 列表。' }
        if ($ApprovalPath.Count -ne $ManifestPaths.Count) { throw 'ManifestPaths 与 ApprovalPath 数量必须一致。' }
        if (-not $ConfirmPaidRequest) { throw 'MiniMax批量提交必须显式提供 -ConfirmPaidRequest。' }
        $CliArguments = @('-m', 'kling_workflow.minimax_cli', 'batch-submit', '--confirm-paid-request')
        for ($Index = 0; $Index -lt $ManifestPaths.Count; $Index++) {
            $CliArguments += @('--manifest', $ManifestPaths[$Index], '--approval-file', $ApprovalPath[$Index])
        }
    }
    'MiniMax继续查询' {
        if ([string]::IsNullOrWhiteSpace($Sku)) { throw 'MiniMax继续查询需要提供 Sku。' }
        if ($Version -notmatch '^v\d{3,}$') { throw 'MiniMax继续查询需要提供 v001 格式版本号。' }
        if ($ReferenceNumber -notmatch '^\d+$') { throw 'MiniMax继续查询需要提供 ReferenceNumber 参考组编号。' }
        $CliArguments = @('-m', 'kling_workflow.minimax_cli', 'resume', '--sku', $Sku, '--version', $Version, '--group-number', $ReferenceNumber)
    }
    default {
        throw '不支持的固定命令。'
    }
}

$PreviousProjectRoot = [System.Environment]::GetEnvironmentVariable('KLING_WORKFLOW_PROJECT_ROOT', 'Process')
Push-Location $ProjectRoot
try {
    $env:KLING_WORKFLOW_PROJECT_ROOT = $ProjectRoot
    if ($Command.StartsWith('Omni', [System.StringComparison]::Ordinal) -or $Command.StartsWith('MiniMax', [System.StringComparison]::Ordinal)) {
        & $ProjectPython @CliArguments
    } else {
        & $ProjectPython -m kling_workflow.cli @CliArguments
    }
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
