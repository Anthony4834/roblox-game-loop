# Add this workspace's tools to this PowerShell process only.
$toolDir = Join-Path $PSScriptRoot 'tools'
if (($env:Path -split ';')[0] -ne $toolDir) {
    $env:Path = "$toolDir;$env:Path"
}
