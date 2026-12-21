# Luo dist-kansioon pikakuvakkeen AeMacroFriend.lnk, joka avaa käynnistimen. Kuvakkeen voi vetää työpöydälle.
$dist = Join-Path $PSScriptRoot "dist"
$launcher = Join-Path $dist "AeMacroFriend Launcher.exe"
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut((Join-Path $dist "AeMacroFriend.lnk"))
$link.TargetPath = $launcher
$link.WorkingDirectory = $dist
$link.IconLocation = "$launcher,0"
$link.Description = "AeMacroFriend - macros and mob hunting for Ashen Empires"
$link.Save()
Write-Output "Shortcut created: $(Join-Path $dist 'AeMacroFriend.lnk')"
