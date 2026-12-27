# Stores a Roblox Open Cloud key for the publisher. Only this Windows user on this PC can read the file.
# Nothing else in the loop can open it, and no agent ever sees the key.
$ErrorActionPreference = 'Stop'
$file = Join-Path $env:LOCALAPPDATA 'RobloxPersonalPublishing\full-access.dpapi'
Write-Host @'
Make a key at https://create.roblox.com/dashboard/credentials signed in as the owner of the games, for all experiences:
  universe:write, universe.place:write, universe-places:write, asset:read, asset:write, asset-permissions:write,
  legacy-universe:manage, game-pass:read, game-pass:write, developer-product:read, developer-product:write, universe.place.luau-execution-session:read, universe.place.luau-execution-session:write
'@
if ((Test-Path $file) -and (Read-Host 'A key is already stored. Type replace to change it') -ne 'replace') { return }
$secret = Read-Host 'Paste the key (it stays hidden)' -AsSecureString
$key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)).Trim()
if ($key -notmatch '^[!-~]{12,8192}$') { throw 'That does not look like a key. Nothing changed' }
Add-Type -AssemblyName System.Security
$data = [Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::ASCII.GetBytes($key), $null, 'CurrentUser')
New-Item -ItemType Directory -Force (Split-Path $file) | Out-Null
[IO.File]::WriteAllBytes($file, $data)
Write-Host 'Stored. commission --live checks its owner and its permissions.'
