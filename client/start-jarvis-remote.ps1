# Jarvis am PC mit dem Gehirn auf dem AMP-Server.
# Laeuft lokal: HUD (mit Spracherkennung) und Piper-Stimme.
# Zum Server geht nur Text: /api/... -> Server-Adresse/api/...
#
# Einmalig anlegen: %USERPROFILE%\.openjarvis\remote.json, Werte aus der AMP-Konsole kopieren:
#   { "url": "<Zeile 'Jarvis ist bereit'>", "password": "<HUD-Passwort>" }
# Nur bei eigenem Zertifikat (ohne Domain) zusaetzlich "fingerprint": "<Zeile 'Zertifikat-Fingerabdruck'>",
# dann wird das Server-Zertifikat beim ersten Start geprueft und als jarvis-server.pem festgepinnt.
#
# Start ohne sichtbares Fenster: Verknuepfung "Jarvis HUD" -> %USERPROFILE%\.openjarvis\launcher\jarvis.exe
# (startet dieses Skript mit CREATE_NO_WINDOW, siehe jarvis-launcher.cs). Fallback ohne jarvis.exe:
#   conhost.exe --headless powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File <dieses Skript>
# Alte Verknuepfungen stellt der Starter beim Start selbst um (install-shortcuts.ps1 -Migrate).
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
$Utf8NoBom = New-Object Text.UTF8Encoding $false
function Write-Log($msg) { [IO.File]::AppendAllText($logFile, "$(Get-Date -Format s)  [remote] $msg`r`n", $Utf8NoBom) }
# >>> jarvis-net (gleicher Block in install-jarvis.ps1 und start-jarvis-remote.ps1, tests/installer_checks_test.ps1 prueft das)
# Alle HTTP-Aufrufe gehen NUR ueber Get-JarvisText und Save-JarvisFile. PowerShell-5.1-Fallen, die das vermeidet:
#  - .Content ist bei unbekannten Content-Types (z. B. application/vnd.github.sha) ein Byte[] statt Text -> wir lesen
#    immer RawContentStream und dekodieren selbst als UTF-8 (5.1 und 7 gleich).
#  - TLS 1.2/1.3 und der Windows-Proxy muessen in 5.1 ausdruecklich gesetzt werden.
#  - Fehler-Objekte unterscheiden sich (WebException in 5.1, HttpResponseException in 7) -> Get-JarvisHttpError.
function ConvertTo-JarvisText($raw) {
    if ($null -eq $raw) { return '' }
    if ($raw -is [string]) { return $raw }
    $b = [byte[]]@($raw)
    $start = if ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF) { 3 } else { 0 }
    return [Text.Encoding]::UTF8.GetString($b, $start, $b.Length - $start)
}

function Initialize-JarvisNet {
    if ($script:jarvisNetReady) { return }
    $p = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    try { [Net.ServicePointManager]::SecurityProtocol = $p -bor [Net.SecurityProtocolType]::Tls13 } catch { [Net.ServicePointManager]::SecurityProtocol = $p }
    try {
        $wp = [Net.WebRequest]::GetSystemWebProxy()
        $wp.Credentials = [Net.CredentialCache]::DefaultNetworkCredentials
        [Net.WebRequest]::DefaultWebProxy = $wp
    } catch { }
    $script:jarvisNetReady = $true
}

# Statuscode, Rate-Limit und Antworttext aus einem Fehler von Invoke-WebRequest (5.1 und 7)
function Get-JarvisHttpError($err) {
    $e = $err.Exception
    $resp = $null
    try { $resp = $e.Response } catch { }
    $status = 0; $remaining = ''
    if ($resp) {
        try { $status = [int]$resp.StatusCode } catch { }
        try { $remaining = "$($resp.Headers['X-RateLimit-Remaining'])" } catch { }
        if (-not $remaining) { try { $vals = $null; if ($resp.Headers.TryGetValues('X-RateLimit-Remaining', [ref]$vals)) { $remaining = "$(@($vals)[0])" } } catch { } }
    }
    $body = ''
    try { $body = "$($err.ErrorDetails.Message)" } catch { }
    if ($body.Length -gt 200) { $body = $body.Substring(0, 200) }
    return [pscustomobject]@{
        Status = $status; Network = ($status -eq 0); Body = $body; Message = $e.Message
        RateLimited = (($status -eq 403 -or $status -eq 429) -and ("$remaining" -eq '0' -or $status -eq 429))
    }
}

# Text holen: immer [string], bis zu $tries Versuche (Netzwerkfehler, 5xx, 429), Zeitlimit. Wirft bei Fehlschlag;
# Details in $script:lastHttpError.
function Get-JarvisText([string]$url, [hashtable]$headers = @{}, [int]$timeoutSec = 30, [int]$tries = 3) {
    Initialize-JarvisNet
    $h = @{ 'User-Agent' = 'jarvis-setup' }
    foreach ($k in $headers.Keys) { $h[$k] = $headers[$k] }
    $script:lastHttpError = $null
    for ($i = 1; $i -le $tries; $i++) {
        try {
            $r = Invoke-WebRequest -Uri $url -Headers $h -UseBasicParsing -TimeoutSec $timeoutSec -ErrorAction Stop
            return (ConvertTo-JarvisText $r.RawContentStream.ToArray())
        } catch {
            $script:lastHttpError = Get-JarvisHttpError $_
            $s = $script:lastHttpError.Status
            if ($i -eq $tries -or $script:lastHttpError.RateLimited -or ($s -ge 400 -and $s -lt 500 -and $s -ne 408 -and $s -ne 429)) { throw }
            Start-Sleep -Seconds (2 * $i)
        }
    }
}

# Datei laden: nach "$path.part", Groesse > 0 pruefen, dann umbenennen. Wirft bei Fehlschlag.
function Save-JarvisFile([string]$url, [string]$path, [int]$timeoutSec = 1800, [int]$tries = 3) {
    Initialize-JarvisNet
    $part = "$path.part"
    $script:lastHttpError = $null
    for ($i = 1; $i -le $tries; $i++) {
        try {
            Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue
            Invoke-WebRequest -Uri $url -OutFile $part -Headers @{ 'User-Agent' = 'jarvis-setup' } -UseBasicParsing -TimeoutSec $timeoutSec -ErrorAction Stop
            if (-not (Test-Path -LiteralPath $part) -or (Get-Item -LiteralPath $part).Length -le 0) { throw "Download leer: $url" }
            Move-Item -LiteralPath $part $path -Force
            return
        } catch {
            if ($_.Exception.Response) { $script:lastHttpError = Get-JarvisHttpError $_ }
            Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue
            $s = if ($script:lastHttpError) { $script:lastHttpError.Status } else { 0 }
            if ($i -eq $tries -or ($s -ge 400 -and $s -lt 500 -and $s -ne 408 -and $s -ne 429)) { throw }
            Start-Sleep -Seconds (3 * $i)
        }
    }
}
# <<< jarvis-net
$SysPowerShell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$SysTaskkill = Join-Path $env:SystemRoot 'System32\taskkill.exe'
function Test-Url($url) { try { $null = Get-JarvisText $url @{} 2 1; return $true } catch { return $false } }

$remote = Get-Content (Join-Path $cfgDir 'remote.json') -Raw | ConvertFrom-Json
if (-not $remote.url) { Write-Log 'remote.json fehlt oder ohne url'; exit 1 }

$edgeExe = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
if (-not (Test-Path $edgeExe)) { $edgeExe = "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe" }
function Test-HudOpen { [bool](Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object { $_.CommandLine -like "*$hudProfile*" }) }
function Open-Hud($url = $hudUrl) {
    # Einstellung "Immer im Vollbild starten" (im HUD unter Einstellungen -> Anzeige) merkt sich das HUD in kiosk.flag
    $kiosk = (Get-Content (Join-Path $hudDir 'kiosk.flag') -Raw -ErrorAction SilentlyContinue) -match '1'
    # Kein --kiosk: Edge-Kiosk laeuft immer InPrivate und vergisst bei jedem Start Mikrofon-/Standort-Freigaben
    # Wie zuletzt oeffnen: hud\fenster.json schreibt der HUD-Dienst (assets\jarvis_fenster.py), der das Fenster gleich danach
    # genau an seinen Platz setzt. Gibt es noch nichts Gemerktes: maximiert auf dem Hauptbildschirm.
    $last = Get-Content (Join-Path $hudDir 'fenster.json') -Raw -ErrorAction SilentlyContinue | ConvertFrom-Json -ErrorAction SilentlyContinue
    $mode = @("--app=$url")
    if (-not $last) { $mode += '--window-position=0,0' }
    if ($kiosk -or $last.voll) { $mode += '--start-fullscreen' } elseif (-not $last -or $last.max) { $mode += '--start-maximized' }
    Start-Process $edgeExe -ArgumentList ($mode + @("--user-data-dir=`"$hudProfile`"", '--no-first-run', '--no-default-browser-check', `
        '--autoplay-policy=no-user-gesture-required', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'))
}
# HUD laeuft schon: aus dem Mini-Modus (Kreis unten rechts) zurueckholen bzw. nach vorne holen, sonst neues Fenster
$miniScript = Join-Path $hudDir 'assets\jarvis-mini.ps1'
function Show-Hud {
    if (-not (Test-Path $miniScript)) { return $false }
    & $SysPowerShell -NoProfile -STA -ExecutionPolicy Bypass -File $miniScript -Restore | Out-Null
    return ($LASTEXITCODE -gt 0)
}
# Neues HUD-Fenster nach vorne holen (wartet bis 25 s auf das Fenster), Platz und Groesse setzt der HUD-Dienst
function Place-Hud {
    if (Test-Path $miniScript) { & $SysPowerShell -NoProfile -STA -ExecutionPolicy Bypass -File $miniScript -Place | Out-Null }
    else { Start-Sleep 4 }
}

# Verknuepfungen auf launcher\jarvis.exe umstellen (Windows-Programm ohne Konsolenfenster; wird bei Bedarf aus
# jarvis-launcher.cs gebaut, z. B. nach einem Auto-Update). Alte Varianten (powershell.exe direkt, conhost --headless,
# Autostart "Jarvis HUD.cmd") werden mit umgestellt. Laeuft im selben Prozess, startet kein weiteres Fenster.
function Update-Shortcuts {
    $sc = Join-Path $cfgDir 'launcher\install-shortcuts.ps1'
    if (-not (Test-Path $sc)) { return }
    try { & $sc -Migrate | ForEach-Object { Write-Log "$_" } } catch { Write-Log "Verknuepfungen nicht umgestellt: $($_.Exception.Message)" }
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
    if ($p -and -not $p.HasExited) { & $SysTaskkill /PID $p.Id /T /F 2>$null | Out-Null }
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
    & $SysTaskkill /PID $startedHud.Id /T /F 2>$null | Out-Null
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*$hudDir*hud_server.py*" } |
        ForEach-Object { & $SysTaskkill /PID $_.ProcessId /T /F 2>$null | Out-Null }
}
if ($startedTts) { & $SysTaskkill /PID $startedTts.Id /T /F | Out-Null }
$launcherMutex.ReleaseMutex()
