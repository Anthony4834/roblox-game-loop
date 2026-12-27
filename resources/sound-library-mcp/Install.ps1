# -Prepare only makes the environment. Without it, the server is also added to Codex.
param([switch]$Prepare)
$ErrorActionPreference='Stop'
$venv=Join-Path $env:LOCALAPPDATA 'SoundLibraryMCP\venv'
$python=Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    python -m venv $venv
    if ($LASTEXITCODE) { throw 'Could not prepare Python.' }
}
& $python -m pip install --disable-pip-version-check --quiet -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE) { throw 'Dependency installation failed.' }
& $python -m pip check
if ($LASTEXITCODE) { throw 'Check Python packages.' }
if ($Prepare) { return }
$entry=Join-Path $PSScriptRoot 'server.py'
$existing=codex mcp get sound_library --json 2>$null
if ($LASTEXITCODE -eq 0 -and $existing) {
    $transport=($existing | ConvertFrom-Json).transport
    if ($transport.command -ne $python -or ($transport.args -join ' ') -ne "-E -s $entry") {
        throw 'A different sound_library configuration was found and preserved.'
    }
} else {
    codex mcp add sound_library -- $python -E -s $entry
    if ($LASTEXITCODE) { throw 'Registration failed.' }
}
codex mcp get sound_library
