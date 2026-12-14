# Jarvis-PC-Client entfernen (Gegenstueck zu install-jarvis.ps1 / jarvis-setup.exe).
# Entfernt Verknuepfungen, HUD, Starter, Python und Stimme aus %USERPROFILE%\.openjarvis.
# Das Gehirn auf dem Server bleibt unberuehrt.
#   -KeepConfig   remote.json (Adresse + Passwort) behalten, z. B. fuer eine Neuinstallation
#   -Unattended   ohne Rueckfrage
param([switch]$KeepConfig, [switch]$Unattended)
$ErrorActionPreference = 'Continue'
$cfgDir = Join-Path $env:USERPROFILE '.openjarvis'

if (-not $Unattended) {
    $a = Read-Host 'Jarvis von diesem PC entfernen? (j/n)'
    if ($a -notmatch '^[jJyY]') { exit 0 }
}

# Laufendes Jarvis beenden (HUD-Fenster, HUD-Dienst, Stimme, Starter)
$hudProfile = Join-Path $cfgDir 'hud\edge-profile'
Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object { $_.CommandLine -like "*$hudProfile*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'python.exe', 'pythonw.exe', 'powershell.exe', 'jarvis.exe' -and $_.CommandLine -like "*$cfgDir*" -and $_.ProcessId -ne $PID } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2

# Verknuepfungen (nur die, die den Jarvis-Starter aufrufen)
$sh = New-Object -ComObject WScript.Shell
$dirs = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Startup')) |
    Where-Object { $_ -and (Test-Path $_) }
foreach ($d in $dirs) {
    foreach ($f in (Get-ChildItem -Path $d -Filter '*.lnk' -ErrorAction SilentlyContinue)) {
        $l = $sh.CreateShortcut($f.FullName)
        # alt: powershell/conhost mit dem Starter, neu: launcher\jarvis.exe
        if ($l.Arguments -like '*start-jarvis-remote.ps1*' -or $l.TargetPath -like '*\.openjarvis\launcher\jarvis.exe') {
            Remove-Item $f.FullName -Force; Write-Host "Entfernt: $($f.FullName)"
        }
    }
}

$items = @('hud', 'tts', 'venv', 'python312', 'jarvis-server.pem', 'fern-id', 'fern.off')
if (-not $KeepConfig) { $items += 'remote.json' }
foreach ($i in $items) {
    $p = Join-Path $cfgDir $i
    if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue; Write-Host "Entfernt: $p" }
}
# Launcher zuletzt (dieses Skript liegt evtl. selbst dort)
$launcher = Join-Path $cfgDir 'launcher'
if (Test-Path $launcher) {
    Get-ChildItem $launcher | Where-Object { $_.FullName -ne $PSCommandPath } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}
if ((Test-Path $cfgDir) -and -not (Get-ChildItem $cfgDir -Recurse -File | Where-Object { $_.FullName -ne $PSCommandPath })) {
    Remove-Item $cfgDir -Recurse -Force -ErrorAction SilentlyContinue
}
Write-Host 'Jarvis ist entfernt.'
exit 0
