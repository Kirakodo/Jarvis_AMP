# Jarvis am PC mit dem Gehirn auf dem AMP-Server.
# Laeuft lokal: HUD (mit Spracherkennung) und Piper-Stimme.
# Zum Server geht nur Text: /api/... -> Server-Adresse/api/...
#
# Einmalig anlegen: %USERPROFILE%\.openjarvis\remote.json, Werte aus der AMP-Konsole kopieren:
#   { "url": "<Zeile 'Jarvis ist bereit'>", "password": "<HUD-Passwort>" }
# Nur bei eigenem Zertifikat (ohne Domain) zusaetzlich "fingerprint": "<Zeile 'Zertifikat-Fingerabdruck'>",
# dann wird das Server-Zertifikat beim ersten Start geprueft und als jarvis-server.pem festgepinnt.
$ErrorActionPreference = 'SilentlyContinue'

$cfgDir  = Join-Path $env:USERPROFILE '.openjarvis'
$hudDir  = Join-Path $cfgDir 'hud'
$ttsDir  = Join-Path $cfgDir 'tts'
$repo    = Join-Path $env:USERPROFILE 'OpenJarvis'
$venvPy  = Join-Path $repo '.venv\Scripts\python.exe'
$logFile = Join-Path $cfgDir 'launcher\launcher.log'
$hudUrl  = 'http://127.0.0.1:8765/'
$hudProfile = Join-Path $hudDir 'edge-profile'

function Write-Log($msg) { "$(Get-Date -Format s)  [remote] $msg" | Out-File -FilePath $logFile -Append -Encoding utf8 }
function Test-Url($url) { try { $null = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2; return $true } catch { return $false } }

$remote = Get-Content (Join-Path $cfgDir 'remote.json') -Raw | ConvertFrom-Json
if (-not $remote.url) { Write-Log 'remote.json fehlt oder ohne url'; exit 1 }

$edgeExe = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
if (-not (Test-Path $edgeExe)) { $edgeExe = "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe" }
function Test-HudOpen { [bool](Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object { $_.CommandLine -like "*$hudProfile*" }) }
function Open-Hud {
    # Einstellung "Immer im Vollbild starten" (im HUD unter Einstellungen -> Anzeige) merkt sich das HUD in kiosk.flag
    $kiosk = (Get-Content (Join-Path $hudDir 'kiosk.flag') -Raw -ErrorAction SilentlyContinue) -match '1'
    # Kein --kiosk: Edge-Kiosk laeuft immer InPrivate und vergisst bei jedem Start Mikrofon-/Standort-Freigaben
    # Immer auf dem Hauptbildschirm (Position 0,0) und maximiert; danach holt Place-Hud es sicher nach vorne
    $mode = if ($kiosk) { @("--app=$hudUrl", '--window-position=0,0', '--start-fullscreen') } else { @("--app=$hudUrl", '--window-position=0,0', '--start-maximized') }
    Start-Process $edgeExe -ArgumentList ($mode + @("--user-data-dir=`"$hudProfile`"", '--no-first-run', '--no-default-browser-check', `
        '--autoplay-policy=no-user-gesture-required', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'))
}
# HUD laeuft schon: aus dem Mini-Modus (Kreis unten rechts) zurueckholen bzw. nach vorne holen, sonst neues Fenster
$miniScript = Join-Path $hudDir 'assets\jarvis-mini.ps1'
function Show-Hud {
    if (-not (Test-Path $miniScript)) { return $false }
    & powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File $miniScript -Restore | Out-Null
    return ($LASTEXITCODE -gt 0)
}
# Neues HUD-Fenster maximiert auf den Hauptbildschirm und nach vorne holen (wartet bis 25 s auf das Fenster)
function Place-Hud {
    if (Test-Path $miniScript) { & powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File $miniScript -Place | Out-Null }
    else { Start-Sleep 4 }
}

# Nur ein Starter gleichzeitig (z. B. Autostart und Doppelklick auf die Verknuepfung):
# ein zweiter Start holt nur das vorhandene HUD nach vorne
$created = $false
$launcherMutex = New-Object System.Threading.Mutex($true, 'Local\JarvisHudLauncher', [ref]$created)
if (-not $created) {
    Write-Log 'Starter laeuft schon - hole HUD nach vorne'
    for ($i = 0; $i -lt 15; $i++) { if ((Test-HudOpen) -and (Show-Hud)) { exit }; Start-Sleep 2 }
    exit
}

if (Test-HudOpen) { if (-not (Show-Hud)) { Open-Hud; Place-Hud }; exit }
Remove-Item (Join-Path $hudDir 'mini.flag'), (Join-Path $hudDir 'mini-hidden.txt') -ErrorAction SilentlyContinue

# 1) Lokales HUD: Spracherkennung hier, Befehle als Text an den Server
$startedHud = $null
if (-not (Test-Url "$($hudUrl)stats")) {
    $env:JARVIS_BACKEND = ($remote.url.TrimEnd('/') + '/api')
    $env:JARVIS_BACKEND_PASSWORD = $remote.password
    # Mit Fingerabdruck: eigenes Server-Zertifikat festpinnen (jarvis-server.pem).
    # Ohne Fingerabdruck: echtes Zertifikat (Let's Encrypt), normale Pruefung wie im Browser.
    if ($remote.fingerprint) {
        $env:JARVIS_BACKEND_CERT = Join-Path $cfgDir 'jarvis-server.pem'
        $env:JARVIS_BACKEND_FINGERPRINT = $remote.fingerprint
    } else {
        Remove-Item Env:JARVIS_BACKEND_CERT, Env:JARVIS_BACKEND_FINGERPRINT -ErrorAction SilentlyContinue
    }
    $env:PYTHONIOENCODING = 'utf-8'
    $startedHud = Start-Process $venvPy -ArgumentList '-I', "`"$(Join-Path $hudDir 'hud_server.py')`"" -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $hudDir 'hud-out.log') -RedirectStandardError (Join-Path $hudDir 'hud-err.log')
    Remove-Item Env:JARVIS_BACKEND_PASSWORD
    Write-Log "HUD gestartet (PID $($startedHud.Id)), Server $($remote.url)"
    for ($i = 0; $i -lt 30 -and -not (Test-Url "$($hudUrl)stats"); $i++) { Start-Sleep 1 }
}

# 2) Lokale Stimme (Piper)
$startedTts = $null
if ((Test-Path (Join-Path $ttsDir '.venv\Scripts\python.exe')) -and -not (Test-Url 'http://127.0.0.1:8766/health')) {
    $startedTts = Start-Process (Join-Path $ttsDir '.venv\Scripts\python.exe') -ArgumentList '-I', "`"$(Join-Path $ttsDir 'tts_server.py')`"" `
        -WorkingDirectory $ttsDir -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $ttsDir 'tts-out.log') -RedirectStandardError (Join-Path $ttsDir 'tts-err.log')
    Write-Log "Sprachdienst gestartet (PID $($startedTts.Id))"
}

Open-Hud
Place-Hud
while (Test-HudOpen) { Start-Sleep 3 }
Write-Log 'HUD geschlossen - raeume auf'
if ($startedHud) {
    # Auch einen nach Selbst-Update neu gestarteten HUD-Server beenden
    & taskkill.exe /PID $startedHud.Id /T /F 2>$null | Out-Null
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*$hudDir*hud_server.py*" } |
        ForEach-Object { & taskkill.exe /PID $_.ProcessId /T /F 2>$null | Out-Null }
}
if ($startedTts) { & taskkill.exe /PID $startedTts.Id /T /F | Out-Null }
$launcherMutex.ReleaseMutex()
