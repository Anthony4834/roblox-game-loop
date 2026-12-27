<#
Gets this PC ready for the Roblox game loop. Safe to run again: it only adds what is missing.

  .\Setup.ps1                      install what is missing, record this PC, run the offline checks
  .\Setup.ps1 -Check               only show what is ready
  .\Setup.ps1 -Use chatgpt         use one client even if both are signed in (both, chatgpt, claude)
  .\Setup.ps1 -Effort high         reasoning effort for both clients (xhigh, high)
  .\Setup.ps1 -Owner 123456        the Roblox user the games belong to
  .\Setup.ps1 -PublisherKey        store that user's Roblox Open Cloud key on this PC
#>
param([switch]$Check, [ValidateSet('both','chatgpt','claude')][string]$Use, [ValidateSet('xhigh','high')][string]$Effort,
      [string]$Owner, [switch]$PublisherKey, [switch]$SkipTests)
$ErrorActionPreference = 'Stop'
$loop = Join-Path $PSScriptRoot 'resources\game-loop'
$local = Join-Path $env:LOCALAPPDATA 'RobloxGameLoop'
$py = Join-Path $local 'venv\Scripts\python.exe'

function Assert-Exit($what) { if ($LASTEXITCODE) { throw "$what failed ($LASTEXITCODE)" } }
function Invoke-Host { & $py -B (Join-Path $loop 'host.py') @args }
function Install-App($id, $version) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "Install 'App Installer' from the Microsoft Store, then run this again" }
    Write-Host "Installing $id $version"
    $more = @(); if ($version) { $more = '--version', $version }
    winget install --id $id --exact --source winget @more
    if ($LASTEXITCODE) { Write-Warning "$id did not install. See the list at the end" }
}
function Get-Pinned($url, $sha, $path) {
    if ((Test-Path $path) -and (Get-FileHash $path).Hash -eq $sha) { return }
    New-Item -ItemType Directory -Force (Split-Path $path) | Out-Null
    Write-Host "Downloading $url"
    $old = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
    try { Invoke-WebRequest $url -OutFile $path -UseBasicParsing } finally { $ProgressPreference = $old }
    if ((Get-FileHash $path).Hash -ne $sha) { Remove-Item $path; throw "Not the expected file: $url" }
}
function Get-Client($command, $path) {
    if (Test-Path $path) { return $path }
    (Get-Command $command -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
}
function Get-Claude { Get-Client 'claude.exe' (Join-Path $env:USERPROFILE '.local\bin\claude.exe') }
function Get-Codex {
    $bin = Join-Path $env:LOCALAPPDATA 'OpenAI\Codex\bin'
    $newest = Get-ChildItem $bin -Directory -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending |
        ForEach-Object { Join-Path $_.FullName 'codex.exe' } | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($newest) { return $newest }
    Get-Client 'codex.exe' (Join-Path $bin 'codex.exe')
}
# Asks a client whether it knows a server. A client writes "not found" to its error stream, which is no error here.
function Test-Server($client, $name) {
    $ErrorActionPreference = 'SilentlyContinue'
    & $client mcp get $name 2>&1 | Out-Null
    $LASTEXITCODE -eq 0
}

if ($Check) {
    if (-not (Test-Path $py)) { Write-Host 'Nothing is set up yet. Run .\Setup.ps1'; exit 1 }
    Invoke-Host check
    exit $LASTEXITCODE
}

# Python and the loop's own packages
function Get-Python {
    $usual = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
    if (Test-Path $usual) { return $usual }
    $ErrorActionPreference = 'SilentlyContinue'
    $ask = 'import sys;print(sys.executable if sys.version_info[:2]==(3,13) else str())'
    foreach ($try in @(@('py', '-3.13'), @('python'))) {
        if (-not (Get-Command $try[0])) { continue }
        $more = @($try | Select-Object -Skip 1)
        $found = & $try[0] @more -I -c $ask 2>$null
        if ($LASTEXITCODE -eq 0 -and $found) { return $found }
    }
    $usual
}
$python = Get-Python
if (-not (Test-Path $py)) {
    if (-not (Test-Path $python)) { Install-App 'Python.Python.3.13' '3.13.2'; $python = Get-Python }
    if (-not (Test-Path $python)) { throw 'Install Python 3.13.2 for this user, then run this again' }
    & $python -m venv (Join-Path $local 'venv'); Assert-Exit 'Python environment'
}
$lock = Join-Path $loop 'requirements.lock'
Invoke-Host packages
if ($LASTEXITCODE) {
    & $py -m pip install --disable-pip-version-check --quiet --require-hashes -r $lock; Assert-Exit 'Python packages'
}

if ($PublisherKey) { & (Join-Path $loop 'Set-PublisherKey.ps1'); exit }
if ($Use) { Invoke-Host set use $Use; Assert-Exit 'Client choice' }
if ($Effort) { Invoke-Host set effort $Effort; Assert-Exit 'Effort' }
if ($Owner) { Invoke-Host own $Owner; Assert-Exit 'Owner' }

# Programs made by others, at the versions the loop was proven with
if (-not (Test-Path 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe')) { Install-App 'BlenderFoundation.Blender' '5.2.1' }
if (-not (Test-Path (Join-Path $env:LOCALAPPDATA 'Roblox\Versions'))) { Install-App 'Roblox.RobloxStudio' '' }
if ($Use -ne 'chatgpt' -and -not (Get-Claude) -and ($Use -or -not (Get-Codex))) { Install-App 'Anthropic.ClaudeCode' '' }
if ($Use -ne 'claude' -and -not (Get-Codex) -and ($Use -or -not (Get-Claude))) { Install-App 'OpenAI.Codex' '' }

# MCP servers made by others
$graph = Join-Path $env:LOCALAPPDATA 'Programs\codebase-memory-mcp\codebase-memory-mcp.exe'
if (-not (Test-Path $graph)) {
    $zip = Join-Path $local 'downloads\codebase-memory-mcp-0.8.1.zip'
    Get-Pinned 'https://github.com/DeusData/codebase-memory-mcp/releases/download/v0.8.1/codebase-memory-mcp-windows-amd64.zip' `
        'A602AD090ED3F49D86C55472F73F27AD7055222806A82358F2E08513E027F00F' $zip
    Expand-Archive $zip (Split-Path $graph) -Force
}
$bridge = Join-Path $env:LOCALAPPDATA 'BlenderMCP\venv-1.17.0'
$bridgeExe = Join-Path $bridge 'Scripts\blender-mcp.exe'
if (-not (Test-Path $bridgeExe)) {
    $from = 'https://github.com/newo-ether/blender-mcp/releases/download/v1.17.0/'
    $wheel = Join-Path $local 'downloads\blender_mcp-1.17.0-py3-none-any.whl'
    $addon = Join-Path $local 'downloads\blender_mcp-1.17.0.zip'
    Get-Pinned ($from + 'blender_mcp-1.17.0-py3-none-any.whl') 'A9A9AD4F13C1664E2A7976093CFC847D9520FA8F4C85EB03ACA33CFB767980B0' $wheel
    Get-Pinned ($from + 'blender_mcp-1.17.0.zip') '84C84F4AEAE5754E71D5E577ED159F322EBAE6840E6E772CE75E1A6BEC64DB1D' $addon
    & $python -m venv $bridge; Assert-Exit 'Blender MCP environment'
    & (Join-Path $bridge 'Scripts\python.exe') -m pip install --disable-pip-version-check --quiet $wheel; Assert-Exit 'Blender MCP'
    $blender = 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe'
    if ((Test-Path $blender) -and -not (Test-Path (Join-Path $env:APPDATA 'Blender Foundation\Blender\5.2\extensions\user_default\blender_mcp'))) {
        & $blender --command extension install-file -r user_default --enable $addon
        if ($LASTEXITCODE) { Write-Warning "Install $addon in Blender under Preferences > Get Extensions > Install from Disk" }
    }
}

# Our own MCP servers are in this folder. The loop runs them itself. This adds them to your own chats too.
& (Join-Path $PSScriptRoot 'resources\sound-library-mcp\Install.ps1') -Prepare
$sound = Join-Path $env:LOCALAPPDATA 'SoundLibraryMCP\venv\Scripts\python.exe'
$entry = Join-Path $PSScriptRoot 'resources\sound-library-mcp\server.py'
$space = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'BlenderMCP'
New-Item -ItemType Directory -Force $space | Out-Null
$claude = Get-Claude
if ($claude) {
    if (-not (Test-Server $claude 'codebase-memory-mcp')) { & $claude mcp add --scope user codebase-memory-mcp -- $graph }
    if (-not (Test-Server $claude 'blender')) {
        & $claude mcp add --scope user blender -e BLENDER_HOST=localhost -e BLENDER_PORT=9876 -e "BLENDER_MCP_WORKSPACE=$space" -- $bridgeExe
    }
    if (-not (Test-Server $claude 'sound_library')) { & $claude mcp add --scope user sound_library -- $sound -E -s $entry }
}
$codex = Get-Codex
if ($codex) {
    if (-not (Test-Server $codex 'codebase-memory-mcp')) { & $codex mcp add codebase-memory-mcp -- $graph }
    if (-not (Test-Server $codex 'blender_mcp')) {
        & $codex mcp add blender_mcp --env BLENDER_HOST=localhost --env BLENDER_PORT=9876 --env "BLENDER_MCP_WORKSPACE=$space" -- $bridgeExe
    }
    if (-not (Test-Server $codex 'sound_library')) { & $codex mcp add sound_library -- $sound -E -s $entry }
}

# The modeling guide for your own chats, and the switch for desktop control. Neither replaces one that is there.
foreach ($pair in @(@($codex, '.codex\skills\3d-modeling'), @($claude, '.claude\skills\3d-modeling'))) {
    $to = Join-Path $env:USERPROFILE $pair[1]
    if ($pair[0] -and -not (Test-Path $to)) {
        New-Item -ItemType Directory -Force $to | Out-Null
        Copy-Item (Join-Path $PSScriptRoot 'resources\skills\3d-modeling\SKILL.md') $to
    }
}
$switch = Join-Path $env:USERPROFILE '.agents\computer-use'
if (-not (Test-Path (Join-Path $switch 'cu.py'))) {
    New-Item -ItemType Directory -Force $switch | Out-Null
    Copy-Item (Join-Path $PSScriptRoot 'resources\computer-use\*') $switch
}

Write-Host "`nThis PC"
Invoke-Host record
$ready = $LASTEXITCODE -eq 0
if (-not $SkipTests) {
    Write-Host "`nOffline checks, a few minutes"
    Push-Location $loop
    try { & $py -B loop.py commission; if ($LASTEXITCODE) { $ready = $false } } finally { Pop-Location }
}
if ($ready) {
    Write-Host "`nReady. Next, from resources\game-loop:"
    Write-Host "  python `"$switch\cu.py`" on              lets the testers use Studio on this desktop"
    Write-Host "  & `"$py`" -B loop.py commission --live   one live check of Studio, needed before the first game"
    Write-Host "  & `"$py`" -B loop.py pitch `"Your idea`""
} else {
    Write-Host "`nNot ready yet. Fix the lines marked missing or differs, then run this again."
    exit 1
}
