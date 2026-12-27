[CmdletBinding(PositionalBinding=$false)]
param()
$ErrorActionPreference = 'Stop'

# The installed copy runs only inside the trusted broker's fresh staging tree.
# The game copy delegates staging and pin checks back to that broker.
$loop = Split-Path -Parent $PSScriptRoot
if ((Split-Path -Leaf $PSScriptRoot) -cne 'templates' -or (Split-Path -Leaf $loop) -cne 'game-loop') {
    $broker = Join-Path $loop 'resources\game-loop\build.py'
    $python = Join-Path $env:LOCALAPPDATA 'RobloxGameLoop\venv\Scripts\python.exe'
    & $python -I -B $broker --local $PSScriptRoot
    exit $LASTEXITCODE
}

$tools = Join-Path (Split-Path -Parent $loop) 'tools'
$check = Join-Path $loop 'checks\place.luau'
function Invoke-CheckedTool([string] $Name, [string[]] $Arguments) {
    & (Join-Path $tools "$Name.exe") @Arguments
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Invoke-CheckedTool 'luau-compile' @('--null', 'src')
Invoke-CheckedTool 'luau-analyze' @('--mode=nonstrict', 'src')
Invoke-CheckedTool 'luau' @('units.luau')
Invoke-CheckedTool 'lune' @('run', $check, 'expected.json')
Invoke-CheckedTool 'rojo' @('build', 'default.project.json', '-o', 'clean.rbxl')
Invoke-CheckedTool 'lune' @('run', $check, 'clean.rbxl', 'expected.json')
exit 0
