param(
    [Parameter(Mandatory = $true)]
    [string]$PlanPath,
    [int]$TimeoutSeconds = 600
)

$ErrorActionPreference = 'Stop'
$planFile = (Resolve-Path -LiteralPath $PlanPath).Path
$plan = Get-Content -LiteralPath $planFile -Raw -Encoding UTF8
if ([string]::IsNullOrWhiteSpace($plan)) { throw 'Plan file is empty.' }
if ($plan.Length -gt 12000) { throw 'Plan exceeds the command-line size limit. Split it into smaller tasks.' }
if ($TimeoutSeconds -lt 1) { throw 'TimeoutSeconds must be positive.' }

$agy = Join-Path $env:LOCALAPPDATA 'agy\bin\agy.exe'
if (-not (Test-Path -LiteralPath $agy)) { throw 'Antigravity CLI is not installed at the default location.' }
& $agy login --status
if ($LASTEXITCODE -ne 0) { throw 'Sign in first with agy login.' }

$prompt = @"
Read and follow .agents/skills/codex-antigravity-workflow/SKILL.md for the implementation role.
Implement the following Codex plan in this repository. Stay within its scope.
Do not read or modify secrets (.env, credentials, tokens). Preserve existing user changes.
Run relevant tests where permissions allow. Do not commit, push, or deploy.
Report changed files, test results, and any remaining blockers.

PLAN:
$plan
"@

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $result = & $agy --model gemini-helium-medium --mode accept-edits --print $prompt --output-format json --print-timeout "${TimeoutSeconds}s"
    $exitCode = $LASTEXITCODE
    $result
    if ($exitCode -ne 0) { exit $exitCode }
    $response = ($result -join "`n") | ConvertFrom-Json
    if ($response.status -ne 'SUCCESS') { exit 1 }
} finally {
    Pop-Location
}
