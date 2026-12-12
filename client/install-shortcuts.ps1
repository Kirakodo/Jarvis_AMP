# Legt die Verknuepfung "Jarvis HUD" auf dem Desktop an (optional auch im Autostart), ohne sichtbares Fenster.
#
# Warum conhost.exe --headless? Ist Windows Terminal die Standardkonsole (Windows 11), ignoriert es
# "powershell.exe -WindowStyle Hidden" und auch "minimiert" in der Verknuepfung: der Starter erschiene als
# offenes Terminal-Fenster "Jarvis HUD". conhost --headless startet PowerShell ganz ohne Konsolenfenster.
#
# Aufruf (einmal, in einer normalen PowerShell, nicht aus einer App heraus):
#   powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.openjarvis\launcher\install-shortcuts.ps1"
#   ... -Autostart   legt zusaetzlich den Autostart an
#   ... -StartMenu   legt zusaetzlich einen Eintrag im Startmenue an
param([switch]$Autostart, [switch]$StartMenu)

$launcherDir = Join-Path $env:USERPROFILE '.openjarvis\launcher'
$starter = Join-Path $launcherDir 'start-jarvis-remote.ps1'
$icon = Join-Path $launcherDir 'jarvis.ico'
$conhost = Join-Path $env:SystemRoot 'System32\conhost.exe'
$psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$arguments = "--headless `"$psExe`" -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$starter`""

if (-not (Test-Path $starter)) { Write-Host "Starter fehlt: $starter"; exit 1 }

function New-JarvisShortcut($path) {
    $sh = New-Object -ComObject WScript.Shell
    $l = $sh.CreateShortcut($path)
    $l.TargetPath = $conhost
    $l.Arguments = $arguments
    $l.WorkingDirectory = $launcherDir
    $l.WindowStyle = 7  # minimiert (falls doch eine Konsole entsteht)
    if (Test-Path $icon) { $l.IconLocation = $icon }
    $l.Save()
    Write-Host "Angelegt: $path"
}

New-JarvisShortcut (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Jarvis HUD.lnk')
if ($StartMenu) { New-JarvisShortcut (Join-Path ([Environment]::GetFolderPath('Programs')) 'Jarvis HUD.lnk') }
if ($Autostart) {
    $startup = [Environment]::GetFolderPath('Startup')
    Remove-Item (Join-Path $startup 'Jarvis HUD.cmd') -ErrorAction SilentlyContinue  # alter Autostart mit Konsolenfenster
    New-JarvisShortcut (Join-Path $startup 'Jarvis HUD.lnk')
}
