# Tekee jaettavan paketin release\AeMacroFriend.zip. Mukaan otetaan vain nimetyt tiedostot, joten dist-kansion
# omat mobit, makrot ja asetukset eivät voi päätyä pakettiin.
$dist = Join-Path $PSScriptRoot "dist"
$release = Join-Path $PSScriptRoot "release"
$stage = Join-Path $release "AeMacroFriend"
$zip = Join-Path $release "AeMacroFriend.zip"

if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force $stage | Out-Null
Copy-Item (Join-Path $dist "AeMacroFriend.exe") $stage -ErrorAction Stop
Copy-Item (Join-Path $dist "AeMacroFriend Launcher.exe") $stage -ErrorAction Stop
Copy-Item (Join-Path $PSScriptRoot "README_release.txt") (Join-Path $stage "README.txt") -ErrorAction Stop
Compress-Archive -Path $stage -DestinationPath $zip -Force
Remove-Item $stage -Recurse -Force
Write-Output "Release created: $zip ($([math]::Round((Get-Item $zip).Length / 1MB, 1)) MB)"
