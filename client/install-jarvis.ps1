# Jarvis auf einem weiteren Windows-PC installieren (PC-Client: HUD mit Spracherkennung + Stimme, Gehirn auf dem Server).
#
# Am einfachsten: jarvis-setup.exe aus dem Release "pc-client" starten (fragt alles ab und ruft dieses Skript auf):
#   https://github.com/Kirakodo/Jarvis_AMP/releases/download/pc-client/jarvis-setup.exe
# Oder in einer normalen PowerShell (nicht als Administrator noetig):
#   & ([scriptblock]::Create((irm https://raw.githubusercontent.com/Kirakodo/Jarvis_AMP/main/client/install-jarvis.ps1)))
#
# Was passiert (alles im Benutzerprofil, ohne Administrator):
#   1. Server-Adresse und HUD-Passwort abfragen, Zertifikat pruefen (Fingerabdruck wie in der AMP-Konsole), Passwort testen
#   2. Python 3.12 (offizielles NuGet-Paket, nur entpackt) nach %USERPROFILE%\.openjarvis\python312 (nicht AppData)
#   3. Pakete in %USERPROFILE%\.openjarvis\venv (HUD) und tts\.venv (Stimme Piper)
#   4. HUD, Starter, Icon vom aktuellen Stand auf GitHub, VERSION = dieser Stand (danach Auto-Update wie gewohnt)
#   5. remote.json, Verknuepfungen (Desktop, Startmenue, optional Autostart), Jarvis starten
# Nochmal ausfuehren = reparieren/aktualisieren (vorhandene remote.json wird weiter benutzt).
param(
    [string]$Url = '',
    [string]$Password = '',
    [string]$PasswordFile = '',  # Passwort aus Datei (wird danach geloescht), so steht es nicht in der Befehlszeile
    [string]$Fingerprint = '',
    [switch]$Autostart,
    [switch]$NoVoice,
    [switch]$NoStart,
    [switch]$Unattended,      # keine Rueckfragen (Werte nur aus Parametern bzw. vorhandener remote.json)
    [switch]$SkipServerCheck, # nur fuer Tests: Server nicht anfragen
    [string]$Source = '',     # nur fuer Tests: Dateien aus diesem Repo-Ordner statt von GitHub
    [string]$Branch = 'main'
)
$ErrorActionPreference = 'Stop'
if ($PasswordFile -and (Test-Path $PasswordFile)) {
    $Password = ([IO.File]::ReadAllText($PasswordFile)).Trim()
    Remove-Item $PasswordFile -Force -ErrorAction SilentlyContinue
}
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest ist mit Fortschrittsbalken sehr langsam
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Repo      = 'Kirakodo/Jarvis_AMP'
$cfgDir    = Join-Path $env:USERPROFILE '.openjarvis'
$hudDir    = Join-Path $cfgDir 'hud'
$ttsDir    = Join-Path $cfgDir 'tts'
$launchDir = Join-Path $cfgDir 'launcher'
$venvDir   = Join-Path $cfgDir 'venv'
$pyHome    = Join-Path $cfgDir 'python312'
$PyVersion = '3.12.10'
$remoteFile = Join-Path $cfgDir 'remote.json'
$logFile   = Join-Path $launchDir 'install.log'
$null = New-Item -ItemType Directory -Force -Path $cfgDir, $hudDir, $launchDir

$script:step = 0
$total = 7
function Write-Log($msg) { "$(Get-Date -Format s)  [install] $msg" | Out-File -FilePath $logFile -Append -Encoding utf8 }
function Step($msg) { $script:step++; Write-Host ''; Write-Host "[$($script:step)/$total] $msg" -ForegroundColor Cyan; Write-Log $msg }
function Info($msg) { Write-Host "      $msg" }
function Fail($msg, [int]$code = 1) {
    # jarvis-setup.exe liest die Zeile "FEHLER: ..." mit und zeigt sie im Installationsfenster
    Write-Host ''; Write-Host "FEHLER: $($msg -replace "`n", ' ')" -ForegroundColor Red
    Write-Host "Protokoll: $logFile"
    Write-Log "FEHLER: $msg"
    if (-not $Unattended) { Read-Host 'Enter zum Schliessen' | Out-Null }
    exit $code
}
function Ask($prompt, $default = '') {
    if ($Unattended) { return $default }
    $p = if ($default) { "$prompt [$default]" } else { $prompt }
    $a = Read-Host $p
    if ($a) { return $a.Trim() } else { return $default }
}

# Externe Programme: Ausgabe ins Protokoll. In PowerShell 5.1 wuerde 2>&1 bei 'Stop' schon an der ersten Warnung abbrechen.
function Run-Logged($exe, [string[]]$argv) {
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $exe @argv 2>&1 | ForEach-Object { "$_" } | Out-File $logFile -Append -Encoding utf8 } catch { Write-Log "${exe}: $($_.Exception.Message)" }
    $code = $LASTEXITCODE
    $ErrorActionPreference = $eap
    return $code
}
function Pip($exe, [string[]]$pkgs) {
    $base = @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-warn-script-location', '-q', '--upgrade')
    $null = Run-Logged $exe ($base + @('pip'))
    return ((Run-Logged $exe ($base + $pkgs)) -eq 0)
}

Write-Host '=============================================' -ForegroundColor Cyan
Write-Host '   J.A.R.V.I.S.  -  Installation am PC' -ForegroundColor Cyan
Write-Host '=============================================' -ForegroundColor Cyan
Write-Log "Start (Branch $Branch, Quelle $(if ($Source) { $Source } else { 'GitHub' }))"

# ---------------------------------------------------------------- 1) Server
Add-Type -IgnoreWarnings -TypeDefinition @'
#pragma warning disable 0618, SYSLIB0014
using System;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
public static class JarvisNet {
    public static bool LastTrusted;
    // SHA-256 des Server-Zertifikats wie in der AMP-Konsole (AB:12:...)
    public static string Fingerprint(string host, int port) {
        using (var tcp = new TcpClient()) {
            var ar = tcp.BeginConnect(host, port, null, null);
            if (!ar.AsyncWaitHandle.WaitOne(10000)) throw new Exception("Zeitueberschreitung beim Verbinden");
            tcp.EndConnect(ar);
            bool trusted = false;
            using (var ssl = new SslStream(tcp.GetStream(), false, (s, c, ch, e) => { trusted = e == SslPolicyErrors.None; return true; })) {
                ssl.AuthenticateAsClient(host);
                LastTrusted = trusted;
                var der = new X509Certificate2(ssl.RemoteCertificate).RawData;
                using (var sha = SHA256.Create()) {
                    return BitConverter.ToString(sha.ComputeHash(der)).Replace("-", ":");
                }
            }
        }
    }
    // GET mit Basic-Auth; Zertifikat gilt nur, wenn es dem Fingerabdruck entspricht (oder ohne Fingerabdruck normal gueltig ist)
    public static int Get(string url, string password, string fp) {
        var req = (HttpWebRequest)WebRequest.Create(url);
        req.Timeout = 15000;
        req.Headers["Authorization"] = "Basic " + Convert.ToBase64String(System.Text.Encoding.UTF8.GetBytes("jarvis:" + password));
        string want = (fp ?? "").Replace(":", "").ToUpperInvariant();
        req.ServerCertificateValidationCallback = (s, c, ch, e) => {
            if (want.Length == 0) return e == SslPolicyErrors.None;
            using (var sha = SHA256.Create()) {
                return BitConverter.ToString(sha.ComputeHash(new X509Certificate2(c).RawData)).Replace("-", "") == want;
            }
        };
        try { using (var r = (HttpWebResponse)req.GetResponse()) { return (int)r.StatusCode; } }
        catch (WebException ex) {
            var r = ex.Response as HttpWebResponse;
            if (r != null) return (int)r.StatusCode;
            throw;
        }
    }
}
'@

Step 'Verbindung zum Jarvis-Server'
$old = $null
if (Test-Path $remoteFile) { try { $old = Get-Content $remoteFile -Raw | ConvertFrom-Json } catch { $old = $null } }
if (-not $Url -and $old -and $old.url) {
    Info "Vorhandene Verbindung: $($old.url)"
    $keep = Ask 'Diese Verbindung behalten? (j/n)' 'j'
    if ($keep -match '^[jJyY]') { $Url = $old.url; if (-not $Password) { $Password = $old.password }; if (-not $Fingerprint) { $Fingerprint = $old.fingerprint } }
}
if (-not $Url) {
    Info 'Die Adresse steht in der AMP-Konsole in der Zeile "Jarvis ist bereit: https://..."'
    $Url = Ask 'Jarvis-Adresse'
}
if (-not $Url) { Fail 'Keine Server-Adresse angegeben.' }
if ($Url -notmatch '^https?://') { $Url = 'https://' + $Url }
$Url = $Url.TrimEnd('/')
try { $u = [Uri]$Url } catch { Fail "Adresse ungueltig: $Url" }

if (-not $SkipServerCheck) {
    try { $seen = [JarvisNet]::Fingerprint($u.Host, $u.Port) } catch { Fail "Server $($u.Host):$($u.Port) nicht erreichbar ($($_.Exception.Message)). Laeuft die Instanz in AMP?" }
    if ([JarvisNet]::LastTrusted -and -not $Fingerprint) {
        Info 'Echtes Zertifikat (Domain) - kein Fingerabdruck noetig.'
    } elseif ($Fingerprint) {
        if (($Fingerprint -replace ':', '').ToUpper() -ne ($seen -replace ':', '')) {
            Fail "Fingerabdruck passt nicht.`n  erwartet: $Fingerprint`n  Server:   $seen`nNicht weitermachen, falls du den Server-Fingerabdruck nicht kennst."
        }
        Info 'Fingerabdruck passt.'
    } else {
        Info 'Der Server hat ein eigenes Zertifikat. Fingerabdruck:'
        Write-Host "      $seen" -ForegroundColor Yellow
        Info 'Vergleiche ihn mit der Zeile "Zertifikat-Fingerabdruck SHA-256" in der AMP-Konsole.'
        # jarvis-setup.exe zeigt den Fingerabdruck im eigenen Fenster zum Vergleichen und startet dann neu (Exitcode 3)
        if ($Unattended) { Write-Host "##FINGERPRINT $seen"; Fail 'Fingerabdruck nicht bestaetigt (-Fingerprint angeben).' 3 }
        $ok = Ask 'Stimmt er ueberein? (j/n)' 'n'
        if ($ok -notmatch '^[jJyY]') { Fail 'Abgebrochen: Fingerabdruck nicht bestaetigt.' }
        $Fingerprint = $seen
    }
    for ($try = 1; $try -le 3; $try++) {
        if (-not $Password) {
            if ($Unattended) { Fail 'Kein HUD-Passwort angegeben (-Password).' }
            $sec = Read-Host 'HUD-Passwort von Jarvis' -AsSecureString
            $Password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
        }
        try { $code = [JarvisNet]::Get("$Url/update/status", $Password, $Fingerprint) } catch { Fail "Server antwortet nicht: $($_.Exception.Message)" }
        if ($code -eq 200) { Info 'Passwort stimmt.'; break }
        if ($code -eq 429) { Fail 'Zu viele Fehlversuche - Jarvis sperrt diesen PC kurz. In ein paar Minuten nochmal starten.' }
        if ($code -eq 401 -or $code -eq 403) {
            Write-Host '      Passwort falsch.' -ForegroundColor Yellow
            Write-Log 'Passwort falsch'
            $Password = ''
            if ($Unattended -or $try -eq 3) { Fail 'Passwort falsch (nach 10 Fehlversuchen sperrt Jarvis kurz).' }
        } else { Info "Server meldet $code - weiter."; break }
    }
} else { Info 'Server-Pruefung uebersprungen (Test).' }
if (-not $Password -and -not $SkipServerCheck) { Fail 'Kein Passwort.' }

# ---------------------------------------------------------------- 2) Python
Step 'Python 3.12'
function Test-Py($exe) {
    if (-not $exe -or -not (Test-Path $exe)) { return $false }
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { $v = "$(& $exe -c "import sys,platform; print('%d.%d' % sys.version_info[:2], platform.machine())" 2>$null)" } catch { $v = '' }
    $ErrorActionPreference = $eap
    # faster-whisper/piper gibt es fuer Windows nur als x64 (laeuft auf ARM-PCs per Emulation)
    return ($v -match '^3\.(10|11|12) (AMD64|x86_64)')
}
$pyExe = Join-Path $pyHome 'python.exe'
if (-not (Test-Py $pyExe)) {
    # Python aus dem offiziellen NuGet-Paket (python.org): reines Entpacken, kein Installer, keine Registry,
    # stoert kein anderes Python auf dem PC. Immer x64 (laeuft auf ARM-PCs per Emulation).
    $zip = Join-Path $env:TEMP "python-$PyVersion.zip"
    Info "Lade Python $PyVersion (ca. 15 MB) ..."
    try { Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/python/$PyVersion/python.$PyVersion.nupkg" -OutFile $zip -UseBasicParsing }
    catch { Fail "Python-Download fehlgeschlagen: $($_.Exception.Message)" }
    $unz = Join-Path $env:TEMP ("python-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
    try { Expand-Archive $zip -DestinationPath $unz -Force } catch { Fail "Python-Archiv kaputt: $($_.Exception.Message)" }
    Remove-Item $pyHome -Recurse -Force -ErrorAction SilentlyContinue
    Move-Item (Join-Path $unz 'tools') $pyHome
    Remove-Item $zip, $unz -Recurse -Force -ErrorAction SilentlyContinue
    if (-not (Test-Py $pyExe)) { Fail 'Python liess sich nicht einrichten.' }
}
$py = $pyExe
Info "Python: $py"

# ---------------------------------------------------------------- 3) Pakete
Step 'Pakete fuer das HUD (Spracherkennung, Webserver) - dauert ein paar Minuten'
$venvPy = Join-Path $venvDir 'Scripts\python.exe'
if (-not (Test-Py $venvPy)) {
    Remove-Item $venvDir -Recurse -Force -ErrorAction SilentlyContinue
    $null = Run-Logged $py @('-m', 'venv', $venvDir)
    if (-not (Test-Path $venvPy)) { Fail 'venv konnte nicht angelegt werden.' }
}
if (-not (Pip $venvPy @('fastapi', 'uvicorn', 'httpx', 'psutil', 'numpy', 'faster-whisper', 'python-multipart'))) {
    Fail 'Pakete liessen sich nicht installieren (Internet?).'
}
if ((Run-Logged $venvPy @('-c', 'import fastapi, uvicorn, httpx, psutil, numpy, faster_whisper, multipart')) -ne 0) { Fail 'Pakete unvollstaendig (siehe Protokoll).' }
Info 'Pakete ok.'

# ---------------------------------------------------------------- 4) Jarvis-Dateien
Step 'Jarvis-Dateien (HUD, Starter)'
$tmp = Join-Path $env:TEMP ("jarvis-setup-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$null = New-Item -ItemType Directory -Force -Path $tmp
$sha = ''
if ($Source) {
    $root = (Resolve-Path $Source).Path
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { $sha = "$(& git -C $root rev-parse HEAD 2>$null)".Trim() } catch { $sha = '' }
    $ErrorActionPreference = $eap
    if ($sha -notmatch '^[0-9a-f]{40}$') { $sha = '' }
} else {
    try {
        $sha = (Invoke-WebRequest "https://api.github.com/repos/$Repo/commits/$Branch" -UseBasicParsing `
            -Headers @{ Accept = 'application/vnd.github.sha'; 'User-Agent' = 'jarvis-setup' }).Content.Trim()
    } catch { Fail "GitHub nicht erreichbar: $($_.Exception.Message)" }
    if ($sha -notmatch '^[0-9a-f]{40}$') { Fail 'Aktueller Stand auf GitHub nicht lesbar.' }
    $tgz = Join-Path $tmp 'jarvis.tgz'
    try { Invoke-WebRequest "https://codeload.github.com/$Repo/tar.gz/$sha" -OutFile $tgz -UseBasicParsing } catch { Fail "Download fehlgeschlagen: $($_.Exception.Message)" }
    if ((Run-Logged 'tar.exe' @('-xzf', $tgz, '-C', $tmp)) -ne 0) { Fail 'Archiv liess sich nicht entpacken.' }
    $root = (Get-ChildItem $tmp -Directory | Select-Object -First 1).FullName
}
$map = [ordered]@{
    'server\hud\hud_server.py'          = (Join-Path $hudDir 'hud_server.py')
    'server\hud\index.html'             = (Join-Path $hudDir 'index.html')
    'client\start-jarvis-remote.ps1'    = (Join-Path $launchDir 'start-jarvis-remote.ps1')
    'client\install-shortcuts.ps1'      = (Join-Path $launchDir 'install-shortcuts.ps1')
    'client\install-jarvis.ps1'         = (Join-Path $launchDir 'install-jarvis.ps1')
    'client\uninstall-jarvis.ps1'       = (Join-Path $launchDir 'uninstall-jarvis.ps1')
    'client\jarvis.ico'                 = (Join-Path $launchDir 'jarvis.ico')
    'client\jarvis-launcher.cs'         = (Join-Path $launchDir 'jarvis-launcher.cs')
}
# Laufendes HUD (Reparatur/Update) vorher beenden, sonst sind Dateien gesperrt
Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*$cfgDir*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
$n = 0
foreach ($k in $map.Keys) {
    $src = Join-Path $root $k
    if (Test-Path $src) { Copy-Item $src $map[$k] -Force; $n++ } else { Write-Log "fehlt im Stand: $k" }
}
$assets = Join-Path $root 'server\hud\assets'
if (-not (Test-Path $assets)) { Fail 'HUD-Dateien fehlen im Stand.' }
$null = New-Item -ItemType Directory -Force -Path (Join-Path $hudDir 'assets')
Copy-Item (Join-Path $assets '*') (Join-Path $hudDir 'assets') -Recurse -Force
if ($sha) { [IO.File]::WriteAllText((Join-Path $hudDir 'VERSION'), $sha.Trim(), [Text.Encoding]::ASCII) }
Info "$n Dateien + HUD-Bilder/Schriften, Stand $(if ($sha) { $sha.Substring(0, 7) } else { '?' })"

# ---------------------------------------------------------------- 5) Stimme
Step 'Stimme (Piper, offline)'
if ($NoVoice) { Info 'uebersprungen (Jarvis spricht dann mit der Windows-Stimme).' }
else {
    $null = New-Item -ItemType Directory -Force -Path (Join-Path $ttsDir 'voices')
    Copy-Item (Join-Path $root 'server\tts\tts_server.py') (Join-Path $ttsDir 'tts_server.py') -Force
    $ttsPy = Join-Path $ttsDir '.venv\Scripts\python.exe'
    if (-not (Test-Py $ttsPy)) { Remove-Item (Join-Path $ttsDir '.venv') -Recurse -Force -ErrorAction SilentlyContinue; $null = Run-Logged $py @('-m', 'venv', (Join-Path $ttsDir '.venv')) }
    $voiceOk = Pip $ttsPy @('piper-tts')
    $v = 'de_DE-thorsten-high'
    $base = "https://huggingface.co/rhasspy/piper-voices/resolve/main/de/de_DE/thorsten/high/$v"
    foreach ($ext in '.onnx.json', '.onnx') {
        $dest = Join-Path $ttsDir "voices\$v$ext"
        if (-not (Test-Path $dest) -or (Get-Item $dest).Length -lt 1000) {
            if ($ext -eq '.onnx') { Info 'Lade Stimme Thorsten (ca. 110 MB) ...' }
            try { Invoke-WebRequest "$base$ext`?download=true" -OutFile "$dest.part" -UseBasicParsing; Move-Item "$dest.part" $dest -Force }
            catch { $voiceOk = $false; Write-Log "Stimme nicht geladen: $($_.Exception.Message)" }
        }
    }
    if ($voiceOk) { Info 'Stimme ok.' } else { Write-Host '      Stimme nicht vollstaendig - Jarvis nutzt dann die Windows-Stimme. Spaeter nochmal installieren.' -ForegroundColor Yellow }
}

# ---------------------------------------------------------------- 6) Verbindung + Verknuepfungen
Step 'Verbindung speichern und Verknuepfungen anlegen'
if ($Url) {
    $cfg = [ordered]@{ url = $Url; password = $Password }
    if ($Fingerprint) { $cfg.fingerprint = $Fingerprint }
    # Neuer Server/Fingerabdruck: altes gepinntes Zertifikat weg (holt der Starter neu)
    if (-not $old -or $old.url -ne $Url -or $old.fingerprint -ne $Fingerprint) { Remove-Item (Join-Path $cfgDir 'jarvis-server.pem') -ErrorAction SilentlyContinue }
    [IO.File]::WriteAllText($remoteFile, ($cfg | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
}
$sc = Join-Path $launchDir 'install-shortcuts.ps1'
$scArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $sc, '-StartMenu')
if ($Autostart) { $scArgs += '-Autostart' }
& powershell.exe @scArgs | ForEach-Object { Info $_ }
if (-not (Test-Path (Join-Path $launchDir 'jarvis.exe'))) { Write-Log 'jarvis.exe nicht gebaut - Verknuepfung nutzt conhost --headless' }

# ---------------------------------------------------------------- 7) Start
Step 'Fertig'
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
Write-Log "Installiert (Stand $sha)"
Write-Host ''
Write-Host '   Jarvis ist installiert.' -ForegroundColor Green
Info 'Starten: Verknuepfung "Jarvis HUD" auf dem Desktop oder im Startmenue.'
Info 'Beim ersten Start fragt Edge nach dem Mikrofon - erlauben.'
Info 'Updates kommen danach automatisch vom Server.'
Info "Entfernen: Einstellungen > Apps > Jarvis, oder $launchDir\uninstall-jarvis.ps1"
if (-not $NoStart) {
    # Ohne Konsolenfenster: jarvis.exe (Windows-Programm), sonst conhost --headless
    $jexe = Join-Path $launchDir 'jarvis.exe'
    if (Test-Path $jexe) { Start-Process $jexe -WorkingDirectory $launchDir }
    else {
        $conhost = Join-Path $env:SystemRoot 'System32\conhost.exe'
        $psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        Start-Process $conhost -ArgumentList "--headless `"$psExe`" -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$(Join-Path $launchDir 'start-jarvis-remote.ps1')`""
    }
    Info 'Jarvis startet ...'
}
if (-not $Unattended) { Start-Sleep 4 }
exit 0
