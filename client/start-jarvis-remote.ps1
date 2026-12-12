# Jarvis am PC mit dem Gehirn auf dem AMP-Server.
# Laeuft lokal: HUD (mit Spracherkennung) und Piper-Stimme.
# Zum Server geht nur Text: /api/... -> Server-Adresse/api/...
#
# Einmalig anlegen: %USERPROFILE%\.openjarvis\remote.json, Werte aus der AMP-Konsole kopieren:
#   { "url": "<Zeile 'Jarvis ist bereit'>", "password": "<HUD-Passwort>" }
# Nur bei eigenem Zertifikat (ohne Domain) zusaetzlich "fingerprint": "<Zeile 'Zertifikat-Fingerabdruck'>",
# dann wird das Server-Zertifikat beim ersten Start geprueft und als jarvis-server.pem festgepinnt.
#
# Verknuepfung ohne sichtbares Fenster (auch wenn Windows Terminal die Standardkonsole ist):
#   Ziel:      %SystemRoot%\System32\conhost.exe
#   Argumente: --headless "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -WindowStyle Hidden
#              -ExecutionPolicy Bypass -File "%USERPROFILE%\.openjarvis\launcher\start-jarvis-remote.ps1"
# Alte Verknuepfungen (powershell.exe direkt) stellt der Starter beim Start selbst darauf um.
#
# Ausfallsicher: Startet das HUD nicht (z. B. nach einem kaputten Update), spielt der Starter die letzte
# Sicherung aus hud\.backup zurueck und versucht es einmal neu. Klappt auch das nicht, zeigt das Fenster eine
# Fehlerseite mit den letzten Zeilen aus hud-err.log. Alles steht in launcher\launcher.log.
$ErrorActionPreference = 'SilentlyContinue'

$cfgDir  = Join-Path $env:USERPROFILE '.openjarvis'
$hudDir  = Join-Path $cfgDir 'hud'
$ttsDir  = Join-Path $cfgDir 'tts'
$repo    = Join-Path $env:USERPROFILE 'OpenJarvis'
$venvPy  = Join-Path $repo '.venv\Scripts\python.exe'
# Mit jarvis-setup.exe / install-jarvis.ps1 installierte PCs haben ihr Python in .openjarvis\venv
if (-not (Test-Path $venvPy)) { $venvPy = Join-Path $cfgDir 'venv\Scripts\python.exe' }
$logFile = Join-Path $cfgDir 'launcher\launcher.log'
$hudUrl  = 'http://127.0.0.1:8765/'
$hudProfile = Join-Path $hudDir 'edge-profile'

$null = New-Item -ItemType Directory -Force -Path (Split-Path $logFile)
# Ins Log kommen nie Passwoerter oder Inhalte aus remote.json (nur die Server-Adresse)
function Write-Log($msg) { "$(Get-Date -Format s)  [remote] $msg" | Out-File -FilePath $logFile -Append -Encoding utf8 }
function Test-Url($url) { try { $null = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2; return $true } catch { return $false } }

$remote = Get-Content (Join-Path $cfgDir 'remote.json') -Raw | ConvertFrom-Json
if (-not $remote.url) { Write-Log 'remote.json fehlt oder ohne url'; exit 1 }

$edgeExe = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
if (-not (Test-Path $edgeExe)) { $edgeExe = "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe" }
function Test-HudOpen { [bool](Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object { $_.CommandLine -like "*$hudProfile*" }) }
function Open-Hud($url = $hudUrl) {
    # Einstellung "Immer im Vollbild starten" (im HUD unter Einstellungen -> Anzeige) merkt sich das HUD in kiosk.flag
    $kiosk = (Get-Content (Join-Path $hudDir 'kiosk.flag') -Raw -ErrorAction SilentlyContinue) -match '1'
    # Kein --kiosk: Edge-Kiosk laeuft immer InPrivate und vergisst bei jedem Start Mikrofon-/Standort-Freigaben
    # Immer auf dem Hauptbildschirm (Position 0,0) und maximiert; danach holt Place-Hud es sicher nach vorne
    $mode = if ($kiosk) { @("--app=$url", '--window-position=0,0', '--start-fullscreen') } else { @("--app=$url", '--window-position=0,0', '--start-maximized') }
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

# Alte Verknuepfungen (powershell.exe direkt -> sichtbares Terminal-Fenster unter Windows Terminal) auf
# conhost.exe --headless umstellen. Alter Autostart "Jarvis HUD.cmd" wird zur Verknuepfung.
function Update-Shortcuts {
    try {
        $sh = New-Object -ComObject WScript.Shell
        $conhost = Join-Path $env:SystemRoot 'System32\conhost.exe'
        $psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $self = Join-Path $cfgDir 'launcher\start-jarvis-remote.ps1'
        $args2 = "--headless `"$psExe`" -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$self`""
        $icon = Join-Path $cfgDir 'launcher\jarvis.ico'
        $startup = [Environment]::GetFolderPath('Startup')
        $oldCmd = Join-Path $startup 'Jarvis HUD.cmd'
        if (Test-Path $oldCmd) {
            Remove-Item $oldCmd -Force
            $l = $sh.CreateShortcut((Join-Path $startup 'Jarvis HUD.lnk'))
            $l.TargetPath = $conhost; $l.Arguments = $args2; $l.WorkingDirectory = (Split-Path $self); $l.WindowStyle = 7
            if (Test-Path $icon) { $l.IconLocation = $icon }
            $l.Save()
            Write-Log 'Autostart: Jarvis HUD.cmd durch Verknuepfung ohne Fenster ersetzt'
        }
        $dirs = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('CommonDesktopDirectory'),
                  [Environment]::GetFolderPath('Programs'), $startup) | Where-Object { $_ -and (Test-Path $_) }
        foreach ($d in $dirs) {
            foreach ($f in (Get-ChildItem -Path $d -Filter '*.lnk' -ErrorAction SilentlyContinue)) {
                $l = $sh.CreateShortcut($f.FullName)
                if ($l.Arguments -like '*start-jarvis-remote.ps1*' -and $l.TargetPath -notlike '*conhost.exe') {
                    $l.TargetPath = $conhost; $l.Arguments = $args2; $l.WindowStyle = 7
                    $l.Save()
                    Write-Log "Verknuepfung ohne Fenster umgestellt: $($f.Name)"
                }
            }
        }
    } catch { Write-Log "Verknuepfungen nicht umgestellt: $($_.Exception.Message)" }
}

# ---- HUD-Server starten, pruefen, notfalls Sicherung zurueckspielen ----
$errLog = Join-Path $hudDir 'hud-err.log'
$backupRoot = Join-Path $hudDir '.backup'
function Start-HudServer {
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
    if (-not (Test-Path $venvPy)) { Write-Log "Python fehlt: $venvPy"; Remove-Item Env:JARVIS_BACKEND_PASSWORD; return $null }
    # -NoNewWindow: Python teilt sich die (unsichtbare) Konsole des Starters, es geht nie ein Fenster auf
    $p = Start-Process $venvPy -ArgumentList '-I', "`"$(Join-Path $hudDir 'hud_server.py')`"" -NoNewWindow -PassThru `
        -WorkingDirectory $hudDir -RedirectStandardOutput (Join-Path $hudDir 'hud-out.log') -RedirectStandardError $errLog
    Remove-Item Env:JARVIS_BACKEND_PASSWORD
    if ($p) { Write-Log "HUD gestartet (PID $($p.Id)), Server $($remote.url)" } else { Write-Log 'HUD-Server liess sich nicht starten' }
    return $p
}
function Wait-Hud($proc, $secs) {
    for ($i = 0; $i -lt $secs; $i++) {
        if (Test-Url "$($hudUrl)stats") { return $true }
        if ($proc -and $proc.HasExited) { Start-Sleep 1; return (Test-Url "$($hudUrl)stats") }
        Start-Sleep 1
    }
    return $false
}
# Letzte Zeilen des neuesten HUD-Fehlerlogs (Start durch den Starter: hud-err.log, nach Update: hud-update.log)
function Get-HudErrorTail($n = 40) {
    $f = @($errLog, (Join-Path $hudDir 'hud-update.log')) | Where-Object { Test-Path $_ } |
        Sort-Object { (Get-Item $_).LastWriteTime } -Descending | Select-Object -First 1
    if (-not $f) { return '' }
    return ((Get-Content $f -Tail $n -ErrorAction SilentlyContinue) -join "`n")
}
function Test-StartError { (Get-HudErrorTail 200) -match 'Traceback|startup failed|Error' }
function Restore-LastBackup {
    $name = (Get-Content (Join-Path $backupRoot 'latest.txt') -Raw -ErrorAction SilentlyContinue)
    if (-not $name) { Write-Log 'Keine Sicherung vorhanden'; return $false }
    $dir = Join-Path $backupRoot $name.Trim()
    $man = Get-Content (Join-Path $dir 'manifest.json') -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json
    if (-not $man) { Write-Log "Sicherung $($name.Trim()) unvollstaendig"; return $false }
    $verFile = Join-Path $hudDir 'VERSION'
    $cur = (Get-Content $verFile -Raw -ErrorAction SilentlyContinue)
    $cur = if ($cur) { $cur.Trim() } else { '' }
    if ($man.sha -and $cur -eq $man.sha) { Write-Log 'Sicherung hat denselben Stand wie jetzt - nichts zurueckzuspielen'; return $false }
    $n = 0
    foreach ($it in $man.files) {
        $src = Join-Path $dir $it.src
        if (Test-Path $src) {
            $null = New-Item -ItemType Directory -Force -Path (Split-Path $it.dest)
            Copy-Item $src $it.dest -Force
            $n++
        }
    }
    if ($cur) {
        $bad = Join-Path $hudDir 'update-bad.txt'
        if (-not ((Get-Content $bad -ErrorAction SilentlyContinue) -contains $cur)) { Add-Content -Path $bad -Value $cur -Encoding ascii }
    }
    Write-Log "Sicherung $($name.Trim()) zurueckgespielt ($n Dateien), Stand $($cur.Substring(0, [Math]::Min(7, $cur.Length))) wird nicht mehr automatisch installiert"
    return $true
}
function Show-ErrorPage {
    $tail = [System.Net.WebUtility]::HtmlEncode((Get-HudErrorTail 40))
    $logEnc = [System.Net.WebUtility]::HtmlEncode($logFile)
    $errEnc = [System.Net.WebUtility]::HtmlEncode($errLog)
    $html = @"
<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><title>Jarvis startet nicht</title>
<style>body{background:#0b1220;color:#d8e6f5;font:15px/1.5 Segoe UI,sans-serif;margin:40px;max-width:1000px}
h1{color:#ff8a65;font-weight:600}pre{background:#111a2c;border:1px solid #23324d;padding:14px;white-space:pre-wrap;font-size:12px}
code{color:#7fd1ff}</style></head><body>
<h1>Jarvis konnte nicht starten</h1>
<p>Der lokale HUD-Dienst ist nicht hochgekommen. Eine vorhandene Sicherung wurde bereits zur&uuml;ckgespielt und ein
Neustart versucht.</p>
<p><b>So geht es weiter:</b></p>
<ol><li>Dieses Fenster schlie&szlig;en und Jarvis &uuml;ber die Verkn&uuml;pfung noch einmal starten.</li>
<li>Kommt diese Seite wieder: die letzten Zeilen unten (oder die Datei <code>$errEnc</code>) weitergeben.</li>
<li>Ablauf des Starters: <code>$logEnc</code></li></ol>
<p>Letzte Zeilen aus dem Fehlerlog:</p><pre>$tail</pre></body></html>
"@
    $page = Join-Path $hudDir 'fehler.html'
    Set-Content -Path $page -Value $html -Encoding utf8
    Write-Log 'HUD startet nicht - zeige Fehlerseite'
    Open-Hud ('file:///' + ($page -replace '\\', '/'))
}
# Startet den HUD-Server; klappt es nicht, Sicherung zurueck und ein zweiter Versuch. $true = laeuft.
function Start-HudSafe {
    # Ein Update-Waechter arbeitet gerade (neue Version wird geprueft): ihm Zeit lassen
    $running = Join-Path $hudDir 'update.running'
    for ($i = 0; $i -lt 90 -and (Test-Path $running) -and -not (Test-Url "$($hudUrl)stats"); $i++) { Start-Sleep 1 }
    if (Test-Url "$($hudUrl)stats") { return $true }
    $p = Start-HudServer
    $script:startedHud = $p
    if (Wait-Hud $p 45) { return $true }
    if ($p -and -not $p.HasExited) { & taskkill.exe /PID $p.Id /T /F 2>$null | Out-Null }
    if (-not (Test-StartError)) { Write-Log 'HUD antwortet nicht, aber kein Startfehler im Log'; return $false }
    Write-Log "HUD-Startfehler: $(((Get-HudErrorTail 3) -split "`n") -join ' | ')"
    if (-not (Restore-LastBackup)) { return $false }
    $p = Start-HudServer
    $script:startedHud = $p
    return (Wait-Hud $p 45)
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

Update-Shortcuts
if (Test-HudOpen) { if (-not (Show-Hud)) { Open-Hud; Place-Hud }; exit }
Remove-Item (Join-Path $hudDir 'mini.flag'), (Join-Path $hudDir 'mini-hidden.txt') -ErrorAction SilentlyContinue

# 1) Lokales HUD: Spracherkennung hier, Befehle als Text an den Server
$startedHud = $null
$hudOk = Start-HudSafe

# 2) Lokale Stimme (Piper)
$startedTts = $null
if ((Test-Path (Join-Path $ttsDir '.venv\Scripts\python.exe')) -and -not (Test-Url 'http://127.0.0.1:8766/health')) {
    $startedTts = Start-Process (Join-Path $ttsDir '.venv\Scripts\python.exe') -ArgumentList '-I', "`"$(Join-Path $ttsDir 'tts_server.py')`"" `
        -WorkingDirectory $ttsDir -NoNewWindow -PassThru `
        -RedirectStandardOutput (Join-Path $ttsDir 'tts-out.log') -RedirectStandardError (Join-Path $ttsDir 'tts-err.log')
    Write-Log "Sprachdienst gestartet (PID $($startedTts.Id))"
}

if ($hudOk) { Open-Hud } else { Show-ErrorPage }
Place-Hud
# Waechter: faellt der HUD-Dienst spaeter weg (z. B. Absturz nach einem Update), wird er neu gestartet
# (mit Rollback, falls er nicht hochkommt). Hoechstens 3 Versuche pro Sitzung.
$down = 0; $repairs = 0; $tick = 0
while (Test-HudOpen) {
    Start-Sleep 3
    if (-not $hudOk -or (++$tick % 5)) { continue }
    if ((Test-Url "$($hudUrl)stats") -or (Test-Path (Join-Path $hudDir 'update.running'))) { $down = 0; continue }
    $down++
    if ($down -ge 3 -and $repairs -lt 3) {
        $repairs++; $down = 0
        Write-Log "HUD-Dienst antwortet nicht mehr - Neustart (Versuch $repairs)"
        if (-not (Start-HudSafe)) { Write-Log 'Neustart fehlgeschlagen' }
    }
}
Write-Log 'HUD geschlossen - raeume auf'
if ($startedHud) {
    # Auch einen nach Selbst-Update neu gestarteten HUD-Server beenden
    & taskkill.exe /PID $startedHud.Id /T /F 2>$null | Out-Null
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*$hudDir*hud_server.py*" } |
        ForEach-Object { & taskkill.exe /PID $_.ProcessId /T /F 2>$null | Out-Null }
}
if ($startedTts) { & taskkill.exe /PID $startedTts.Id /T /F | Out-Null }
$launcherMutex.ReleaseMutex()
