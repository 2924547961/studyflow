param()
$ErrorActionPreference = 'Stop'
$pluginBase = Join-Path $env:USERPROFILE '.codex/plugins/cache/openai-bundled/chrome'
$versions = Get-ChildItem -LiteralPath $pluginBase -Directory | Sort-Object Name -Descending
$plugin = $versions | Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'scripts/check-extension-installed.js') } | Select-Object -First 1
if (-not $plugin) { throw 'Installed Chromium diagnostics not found' }
$nodeCommand = Get-Command node -ErrorAction SilentlyContinue
if (-not $nodeCommand) { throw 'Node runtime not found on PATH' }
$checks = @(
    @{ File='chrome-is-running.js'; Arguments=@('--browser','edge','--json') },
    @{ File='check-extension-installed.js'; Arguments=@('--browser','edge','--json') },
    @{ File='check-native-host-manifest.js'; Arguments=@('--browser','edge','--json') }
)
foreach ($check in $checks) {
    $entry = Join-Path $plugin.FullName ('scripts/' + $check.File)
    if (-not (Test-Path -LiteralPath $entry)) { throw "Missing diagnostic: $entry" }
    $arguments = $check.Arguments
    $result = & $nodeCommand.Source $entry @arguments
    [pscustomobject]@{ check=$check.File; exit_code=$LASTEXITCODE; result=($result -join "`n") } | ConvertTo-Json -Compress
}
[pscustomobject]@{ launch_script=(Join-Path $plugin.FullName 'scripts/open-chrome-window.js'); launch_arguments=@('--browser','edge'); automatic_launch_requires_existing_task_authorization=$true } | ConvertTo-Json -Compress
