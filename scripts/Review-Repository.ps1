[CmdletBinding()]
param(
    [string] $Python = 'python',
    [switch] $LocalEvidence
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$cache = Join-Path $repo '.tmp-codex'
$tmp = Join-Path $cache 'tmp'
& git -C $repo check-ignore --no-index -q -- .tmp-codex/tmp/probe
if ($LASTEXITCODE -eq 1) {
    $excludePath = & git -C $repo rev-parse --git-path info/exclude
    if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the repository-local Git exclude file.' }
    if (-not [IO.Path]::IsPathRooted($excludePath)) {
        $excludePath = Join-Path $repo $excludePath
    }
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($excludePath))
    [IO.File]::AppendAllText($excludePath, "`n/.tmp-codex/`n", (New-Object Text.UTF8Encoding($false)))
} elseif ($LASTEXITCODE -ne 0) {
    throw 'Cannot check the local cache exclusion.'
}
[void][IO.Directory]::CreateDirectory($tmp)
$paths = @{
    TEMP = $tmp
    TMP = $tmp
    TMPDIR = $tmp
    CARGO_TARGET_DIR = (Join-Path $cache 'cargo-target')
    CARGO_HOME = (Join-Path $cache 'cargo-home')
    GOCACHE = (Join-Path $cache 'go-build')
    GOMODCACHE = (Join-Path $cache 'go-mod')
    GARBLE_CACHE = (Join-Path $cache 'garble-cache')
    UV_CACHE_DIR = (Join-Path $cache 'uv-cache')
    PIP_CACHE_DIR = (Join-Path $cache 'pip-cache')
    npm_config_cache = (Join-Path $cache 'npm-cache')
    PYTHONDONTWRITEBYTECODE = '1'
}
$before = @{}
Push-Location -LiteralPath $repo
try {
    foreach ($key in $paths.Keys) {
        $before[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        [Environment]::SetEnvironmentVariable($key, $paths[$key], 'Process')
    }
    $cli = @('-B', 'scripts/audit_repository.py')
    if ($LocalEvidence) { $cli += '--local-evidence' }
    & $Python @cli
    if ($LASTEXITCODE -ne 0) { throw 'Repository audit failed.' }
    $wave2 = @('-B', 'scripts/review_wave2.py')
    if ($LocalEvidence) { $wave2 += '--local-evidence' }
    & $Python @wave2
    if ($LASTEXITCODE -ne 0) { throw 'Wave 2 profile and board verification failed.' }
    if ($LocalEvidence) {
        & $Python -B scripts/review_patch_plan.py --board all --check
        if ($LASTEXITCODE -ne 0) { throw 'Read-only configuration evidence plan replay failed.' }
    }
    & git diff --check
    if ($LASTEXITCODE -ne 0) { throw 'Working-tree whitespace check failed.' }
    & git diff --cached --check
    if ($LASTEXITCODE -ne 0) { throw 'Index whitespace check failed.' }
    & git status --short --branch
    if ($LASTEXITCODE -ne 0) { throw 'Git status failed.' }
} finally {
    foreach ($key in $before.Keys) {
        [Environment]::SetEnvironmentVariable($key, $before[$key], 'Process')
    }
    Pop-Location
}
