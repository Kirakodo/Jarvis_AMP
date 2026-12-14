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
    [string]$Branch = 'main',
    [string]$SetupVersion = ''   # von jarvis-setup.exe (nur fuers Protokoll)
)
$ErrorActionPreference = 'Stop'
if ($PasswordFile -and (Test-Path $PasswordFile)) {
    $Password = ([IO.File]::ReadAllText($PasswordFile)).Trim()
    Remove-Item $PasswordFile -Force -ErrorAction SilentlyContinue
}
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest ist mit Fortschrittsbalken sehr langsam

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
function Fail($msg, [int]$code = 1, [string]$fix = '') {
    # jarvis-setup.exe liest die Zeile "FEHLER: ..." mit und zeigt sie im Installationsfenster.
    # Eine Zeile: Ursache und, wenn bekannt, was der Nutzer jetzt tun soll.
    if ($fix) { $msg = "$msg Was tun: $fix" }
    Write-Host ''; Write-Host "FEHLER: $($msg -replace "`r?`n", ' ')" -ForegroundColor Red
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
# Die Ausgabe des letzten Aufrufs steht danach in $script:lastOut (fuer verstaendliche Fehlermeldungen).
function Run-Logged($exe, [string[]]$argv) {
    $eap = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    $script:lastOut = ''
    $global:LASTEXITCODE = 0
    try {
        $lines = @(& $exe @argv 2>&1 | ForEach-Object { "$_" })
        $script:lastOut = $lines -join "`n"
        $lines | Out-File $logFile -Append -Encoding utf8
    } catch { $script:lastOut = $_.Exception.Message; Write-Log "${exe}: $($_.Exception.Message)" }
    $code = $LASTEXITCODE
    $ErrorActionPreference = $eap
    return $code
}
# Python nur isoliert (-I: kein anderes Python, keine PYTHON*-Variablen, kein Benutzer-site) und mit UTF-8 starten
$PyFlags = @('-I', '-X', 'utf8')
function Pip($exe, [string[]]$pkgs) {
    $base = $PyFlags + @('-m', 'pip', 'install', '--disable-pip-version-check', '--no-warn-script-location', '-q', '--upgrade') + (Get-JarvisProxyArgs $script:proxy)
    $null = Run-Logged $exe ($base + @('pip'))
    return ((Run-Logged $exe ($base + $pkgs)) -eq 0)
}
function Fail-Pip($what) {
    $h = Get-JarvisPipHint $script:lastOut $script:sys.LongPaths $script:sys
    Write-Log "pip ($what): $($h.Kind) | $($h.Reason)"
    Fail "$what - $($h.Reason)" 1 $h.Fix
}

# ---------------------------------------------------------------- Pruefungen (ohne Windows testbar)
# Grundsatz: Architektur und Windows-Version nie an Namen festmachen (platform.machine(), PROCESSOR_ARCHITECTURE,
# Produktnamen). Entscheidend ist, was das konkrete Python kann. Die Funktionen mit "Jarvis" im Namen laedt
# tests/installer_checks_test.ps1 direkt aus dieser Datei und prueft sie mit simulierten Werten.

# Prueft im Python selbst, was Jarvis braucht. Eine Zeile "JARVIS-PROBE {json}" auf stdout.
function Get-JarvisProbeScript {
    return @'
import json, sys
r = {"version": list(sys.version_info[:3]), "executable": sys.executable, "platform": "", "bits": 0, "machine": ""}
try:
    import sysconfig
    r["platform"] = sysconfig.get_platform()
except Exception as e:
    r["platform_error"] = repr(e)
try:
    import struct
    r["bits"] = struct.calcsize("P") * 8
except Exception:
    pass
try:
    import platform
    r["machine"] = platform.machine()  # nur fuers Protokoll, nie als Kriterium
except Exception:
    pass
miss = {}
for m in ("ssl", "sqlite3", "ctypes", "venv", "ensurepip", "zlib", "lzma", "_decimal"):
    try:
        __import__(m)
    except BaseException as e:
        miss[m] = "%s: %s" % (type(e).__name__, e)
r["missing"] = miss
print("JARVIS-PROBE " + json.dumps(r, ensure_ascii=True))
'@
}

function ConvertFrom-JarvisProbe([string]$stdout) {
    foreach ($line in ("$stdout" -split "`r?`n")) {
        if ($line.StartsWith('JARVIS-PROBE ')) {
            try { return ($line.Substring(13) | ConvertFrom-Json) } catch { return $null }
        }
    }
    return $null
}

# Sperre durch Smart App Control / App Control (WDAC): Fehler 4551, Status 0xC0E90002 (= 3236495362) oder der Fehlertext.
# Zahlen dezimal: Hex-Literale wie 0xFFFFFFFF sind in PowerShell vorzeichenbehaftet (-1).
function Test-JarvisBlocked([string]$text, $startError, $exitCode) {
    if ($startError -eq 4551) { return $true }
    if ($null -ne $exitCode -and (([int64]$exitCode -band [int64]4294967295) -eq [int64]3236495362)) { return $true }
    return ("$text" -match '4551|0xC0E90002|Anwendungssteuerungsrichtlinie|Application Control policy|Smart App Control')
}

function Get-JarvisSacName($state) {
    switch ("$state") { '0' { 'aus' } '1' { 'an' } '2' { 'Testmodus (Evaluation)' } default { 'nicht vorhanden' } }
}

function New-JarvisVerdict([bool]$ok, [string]$kind, [string]$reason = '', [string]$fix = '', [bool]$retry = $false, $probe = $null) {
    return [pscustomobject]@{ Ok = $ok; Kind = $kind; Reason = $reason; Fix = $fix; Retry = $retry; Probe = $probe }
}

function Get-JarvisBlockedVerdict($sys, [string]$what = 'Python') {
    if ($sys -and ("$($sys.SacState)" -eq '1' -or "$($sys.SacState)" -eq '2')) {
        return New-JarvisVerdict $false 'blocked' "Smart App Control hat $what blockiert." `
            'Windows-Sicherheit > App- und Browsersteuerung > Smart App Control auf "Aus" stellen und Setup neu starten. Achtung: Abschalten laesst sich nicht rueckgaengig machen (nur mit Windows-Neuinstallation).'
    }
    return New-JarvisVerdict $false 'blocked' "Eine App-Control-Richtlinie (WDAC) hat $what blockiert." `
        'Die IT/den Administrator bitten, den Ordner %USERPROFILE%\.openjarvis zuzulassen, dann Setup neu starten.'
}

# Ist das gepruefte Python fuer Jarvis brauchbar? $p = JSON der Pruefung (ConvertFrom-JarvisProbe)
function Get-JarvisPyVerdict($p, $sys = $null) {
    $v = @($p.version)
    $ver = ($v | Select-Object -First 3) -join '.'
    $why = @()
    if ($v.Count -lt 2 -or [int]$v[0] -ne 3 -or [int]$v[1] -lt 10 -or [int]$v[1] -gt 12) {
        $why += "Python $ver passt nicht (Jarvis braucht 3.10 bis 3.12)"
    }
    if ("$($p.platform)" -ne 'win-amd64' -or [int]$p.bits -ne 64) {
        $why += "Python ist fuer $($p.platform) mit $($p.bits) Bit gebaut, noetig ist win-amd64 mit 64 Bit (faster-whisper und piper-tts gibt es nur als win_amd64)"
    }
    $miss = @()
    $missText = ''
    if ($p.missing) {
        foreach ($m in $p.missing.PSObject.Properties) { $miss += $m.Name; $missText += " $($m.Value)" }
    }
    if ($miss.Count) {
        if (Test-JarvisBlocked $missText $null $null) {
            $b = Get-JarvisBlockedVerdict $sys "Teile von Python ($($miss -join ', '))"
            $b.Probe = $p
            return $b
        }
        $why += "Python-Module fehlen: $($miss -join ', ')"
    }
    if ($why.Count) {
        return New-JarvisVerdict $false 'invalid' ($why -join '; ') 'Setup erneut starten, es richtet sein eigenes Python neu ein.' $false $p
    }
    return New-JarvisVerdict $true 'ok' "Python $ver, $($p.platform), $($p.bits) Bit" '' $false $p
}

# Ergebnis eines Python-Starts bewerten. $run: StartError, StartMessage, ExitCode, StdOut, StdErr, TimedOut
function Get-JarvisRunVerdict($run, $sys = $null) {
    $probe = ConvertFrom-JarvisProbe $run.StdOut
    if ($probe) { return Get-JarvisPyVerdict $probe $sys }
    $text = "$($run.StartMessage) $($run.StdErr) $($run.StdOut)"
    $code = $run.ExitCode
    $se = $run.StartError
    if (Test-JarvisBlocked $text $se $code) { return Get-JarvisBlockedVerdict $sys }
    $badImage = ($null -ne $code -and (([int64]$code -band [int64]4294967295) -eq [int64]3221225595))
    if ($se -eq 216 -or $se -eq 193 -or $badImage -or $text -match 'nicht kompatibel|not compatible with the version of Windows|not a valid Win32 application|keine zulaessige Win32-Anwendung') {
        if ($sys -and $sys.OsArch -eq 'arm64') {
            return New-JarvisVerdict $false 'incompatible' 'Dieses Windows 10 auf ARM kann keine x64-Programme ausfuehren.' 'Bitte auf Windows 11 aktualisieren und Setup erneut starten.'
        }
        return New-JarvisVerdict $false 'incompatible' 'Python laesst sich auf diesem Windows nicht starten (Programm passt nicht zum System).' 'Windows Update ausfuehren und Setup erneut starten.'
    }
    if ($se -eq 2 -or $se -eq 3) { return New-JarvisVerdict $false 'missing' 'python.exe fehlt.' 'Setup erneut starten.' }
    $why = "Python-Pruefung ohne Ergebnis (Exitcode $code)."
    if ($run.TimedOut) { $why = 'Python antwortet nicht (Zeitueberschreitung).' }
    if ($null -ne $se) { $why = "Python startet nicht (Fehler $se): $($run.StartMessage)" }
    # Virenscanner sperrt frisch entpackte Dateien oft kurz: wiederholen
    return New-JarvisVerdict $false 'error' $why 'Virenscanner kurz pausieren oder den Ordner %USERPROFILE%\.openjarvis erlauben, dann Setup erneut starten.' $true
}

# Windows-Prozessorkennung (IMAGE_FILE_MACHINE_*) -> Architektur
function ConvertFrom-JarvisMachine([int]$m) {
    switch ($m) { 0x8664 { 'x64' } 0xAA64 { 'arm64' } 0x14C { 'x86' } 0x1C4 { 'arm' } default { '' } }
}

# Machine-Feld aus dem PE-Kopf einer .exe (0x8664 = x64), $null wenn kein PE
function Get-JarvisPeMachine([byte[]]$b) {
    if (-not $b -or $b.Length -lt 0x40 -or $b[0] -ne 0x4D -or $b[1] -ne 0x5A) { return $null }
    $pe = [BitConverter]::ToInt32($b, 0x3C)
    if ($pe -lt 0 -or $pe + 6 -gt $b.Length) { return $null }
    if ($b[$pe] -ne 0x50 -or $b[$pe + 1] -ne 0x45 -or $b[$pe + 2] -ne 0 -or $b[$pe + 3] -ne 0) { return $null }
    return [int][BitConverter]::ToUInt16($b, $pe + 4)
}

# RuntimeInformation.OSArchitecture (Zahl) -> Architektur (Ersatz, falls IsWow64Process2 fehlt)
function ConvertFrom-JarvisOsArchitecture([int]$a) {
    switch ($a) { 0 { 'x86' } 1 { 'x64' } 2 { 'arm' } 3 { 'arm64' } default { '' } }
}

function Get-JarvisWindowsName([int]$build) { if ($build -ge 22000) { 'Windows 11' } else { 'Windows 10' } }

# Kann Jarvis auf diesem Windows laufen? $s: OsArch (aus der Windows-API), Build
function Get-JarvisSystemVerdict($s) {
    $b = [int]$s.Build
    if ($b -gt 0 -and $b -lt 17763) {
        return New-JarvisVerdict $false 'too-old' "Windows-Build $b ist zu alt (noetig: Windows 10 Version 1809, Build 17763, oder neuer)." 'Windows Update ausfuehren und Setup erneut starten.'
    }
    $name = Get-JarvisWindowsName $b
    switch ("$($s.OsArch)") {
        'x64' { return New-JarvisVerdict $true 'ok' "$name x64" }
        'arm64' {
            if ($b -ge 22000) { return New-JarvisVerdict $true 'ok' 'Windows 11 auf ARM: x64-Python laeuft per Emulation' }
            return New-JarvisVerdict $true 'ok' 'Windows 10 auf ARM: ob x64-Programme laufen, zeigt die Python-Pruefung'
        }
        'x86' { return New-JarvisVerdict $false 'x86' '32-Bit-Windows wird nicht unterstuetzt.' 'Jarvis braucht ein 64-Bit-Windows (x64 oder Windows 11 auf ARM).' }
        'arm' { return New-JarvisVerdict $false 'x86' '32-Bit-Windows (ARM) wird nicht unterstuetzt.' 'Jarvis braucht ein 64-Bit-Windows (x64 oder Windows 11 auf ARM).' }
        default { return New-JarvisVerdict $true 'ok' 'Architektur unbekannt, die Python-Pruefung entscheidet' }
    }
}

# Kommandozeile fuer ein natives Programm (Windows-Regeln fuer Anfuehrungszeichen und Backslashes)
function ConvertTo-JarvisArgLine([string[]]$argv) {
    $parts = @()
    foreach ($a in $argv) {
        if ($a -ne '' -and $a -notmatch '[\s"]') { $parts += $a; continue }
        $s = $a -replace '(\\*)"', '$1$1\"'
        $s = $s -replace '(\\+)$', '$1$1'
        $parts += '"' + $s + '"'
    }
    return ($parts -join ' ')
}

function Test-JarvisNonAscii([string]$s) { return ($s -match '[^\x00-\x7F]') }

function Get-JarvisProxyArgs([string]$proxy) { if ($proxy) { return @('--proxy', $proxy) } else { return @() } }

# Verstaendliche Ursache, wenn pip scheitert (eine Zeile + was tun)
function Get-JarvisPipHint([string]$text, $longPaths = $null, $sys = $null) {
    if (Test-JarvisBlocked $text $null $null) { return Get-JarvisBlockedVerdict $sys 'eine Jarvis-Bibliothek' }
    if ($text -match 'WinError 206|filename or extension is too long|Dateiname oder die Erweiterung ist zu lang|MAX_PATH|path too long' -or
        ($text -match 'No such file or directory' -and $text -match '[A-Za-z]:\\[^\r\n]{240,}')) {
        $fix = 'Lange Pfade erlauben ("LongPathsEnabled" = 1 unter HKLM\SYSTEM\CurrentControlSet\Control\FileSystem, als Administrator), dann Setup erneut starten.'
        if ("$longPaths" -eq '1') { $fix = 'Lange Pfade sind schon erlaubt: Setup erneut starten, sonst Protokoll pruefen.' }
        return New-JarvisVerdict $false 'longpath' 'Ein Dateipfad ist fuer Windows zu lang (ueber 260 Zeichen).' $fix
    }
    if ($text -match 'ProxyError|Cannot connect to proxy|407 Proxy') {
        return New-JarvisVerdict $false 'proxy' 'Der Proxy laesst pip nicht durch.' 'Proxy-Einstellungen in Windows pruefen (Einstellungen > Netzwerk > Proxy), dann Setup erneut starten.'
    }
    if ($text -match 'CERTIFICATE_VERIFY_FAILED|SSLError|SSL: ') {
        return New-JarvisVerdict $false 'tls' 'Die sichere Verbindung zu pypi.org scheitert (Zertifikat).' 'HTTPS-Pruefung im Virenscanner/Firmen-Proxy fuer pypi.org erlauben oder anderes Netz nutzen, dann Setup erneut starten.'
    }
    if ($text -match 'No matching distribution|from versions: none') {
        return New-JarvisVerdict $false 'nowheel' 'Ein Paket gibt es fuer dieses Python nicht.' 'Setup erneut starten (richtet das passende Python neu ein).'
    }
    if ($text -match 'getaddrinfo failed|Failed to establish a new connection|Read timed out|ConnectTimeout|NewConnectionError') {
        return New-JarvisVerdict $false 'offline' 'Keine Verbindung zu pypi.org.' 'Internetverbindung pruefen und Setup erneut starten.'
    }
    return New-JarvisVerdict $false 'pip' 'Pakete liessen sich nicht installieren.' 'Internetverbindung pruefen und Setup erneut starten (Details im Protokoll).'
}

# Natives Programm starten, Exitcode/stdout/stderr getrennt; Startfehler (z. B. 4551 = App Control) als Zahl
function Invoke-JarvisNative([string]$exe, [string[]]$argv, [int]$timeoutSec = 120) {
    $r = [ordered]@{ ExitCode = $null; StdOut = ''; StdErr = ''; StartError = $null; StartMessage = ''; TimedOut = $false }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $exe
    $psi.Arguments = ConvertTo-JarvisArgLine $argv
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
    $psi.EnvironmentVariables['PYTHONUTF8'] = '1'
    $psi.EnvironmentVariables['PYTHONIOENCODING'] = 'utf-8'
    try { $p = [Diagnostics.Process]::Start($psi) } catch {
        $e = $_.Exception
        while ($e.InnerException) { $e = $e.InnerException }
        if ($e -is [ComponentModel.Win32Exception]) { $r.StartError = $e.NativeErrorCode }
        $r.StartMessage = $e.Message
        return [pscustomobject]$r
    }
    $errTask = $p.StandardError.ReadToEndAsync()
    $outTask = $p.StandardOutput.ReadToEndAsync()
    if (-not $p.WaitForExit($timeoutSec * 1000)) { try { $p.Kill() } catch { }; $r.TimedOut = $true }
    $p.WaitForExit(5000) | Out-Null
    if ($outTask.Wait(5000)) { $r.StdOut = $outTask.Result }
    if ($errTask.Wait(5000)) { $r.StdErr = $errTask.Result }
    if (-not $r.TimedOut) { $r.ExitCode = $p.ExitCode }
    return [pscustomobject]$r
}

# Echte Systemwerte (Windows-API und Registry, keine Umgebungsvariablen)
function Get-SystemInfo {
    $s = [ordered]@{ OsArch = ''; ArchSource = ''; Build = 0; Version = ''; DisplayVersion = ''; ProductName = ''; SacState = $null; LongPaths = $null }
    $cv = $null
    try { $cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction Stop } catch { }
    $v = [Environment]::OSVersion.Version
    $s.Build = $v.Build
    if ($cv -and "$($cv.CurrentBuildNumber)" -match '^\d+$') { $s.Build = [int]$cv.CurrentBuildNumber }
    $s.Version = "$($v.Major).$($v.Minor).$($s.Build)" + $(if ($cv -and $null -ne $cv.UBR) { ".$($cv.UBR)" } else { '' })
    if ($cv) { $s.DisplayVersion = "$($cv.DisplayVersion)"; $s.ProductName = "$($cv.ProductName)" }
    try {
        if (-not ('JarvisSys.K32' -as [type])) {
            Add-Type -Namespace JarvisSys -Name K32 -ErrorAction Stop -MemberDefinition @'
[DllImport("kernel32.dll", SetLastError = true)] public static extern bool IsWow64Process2(IntPtr process, out ushort processMachine, out ushort nativeMachine);
[DllImport("kernel32.dll")] public static extern IntPtr GetCurrentProcess();
'@
        }
        $pm = [uint16]0; $nm = [uint16]0
        if ([JarvisSys.K32]::IsWow64Process2([JarvisSys.K32]::GetCurrentProcess(), [ref]$pm, [ref]$nm)) {
            $s.OsArch = ConvertFrom-JarvisMachine $nm; $s.ArchSource = ('IsWow64Process2 0x{0:X4}' -f [int]$nm)
        }
    } catch { }
    if (-not $s.OsArch) {
        try {
            $s.OsArch = ConvertFrom-JarvisOsArchitecture ([int][Runtime.InteropServices.RuntimeInformation]::OSArchitecture)
            $s.ArchSource = 'RuntimeInformation.OSArchitecture'
        } catch { }
    }
    if (-not $s.OsArch -and -not [Environment]::Is64BitOperatingSystem) { $s.OsArch = 'x86'; $s.ArchSource = 'Is64BitOperatingSystem' }
    try { $s.SacState = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -ErrorAction Stop).VerifiedAndReputablePolicyState } catch { }
    try { $s.LongPaths = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -ErrorAction Stop).LongPathsEnabled } catch { }
    return [pscustomobject]$s
}

# TLS 1.2 (und 1.3, falls vorhanden) fuer nuget.org, github.com, huggingface.co - alte Windows-10-Staende koennen es sonst nicht
function Enable-Tls {
    $p = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    try { [Net.ServicePointManager]::SecurityProtocol = $p -bor [Net.SecurityProtocolType]::Tls13 }
    catch { [Net.ServicePointManager]::SecurityProtocol = $p }
    return "$([Net.ServicePointManager]::SecurityProtocol)"
}

# Systemproxy (Windows-Einstellungen) fuer Downloads und pip uebernehmen
function Get-SystemProxy {
    try {
        $wp = [Net.WebRequest]::GetSystemWebProxy()
        $wp.Credentials = [Net.CredentialCache]::DefaultNetworkCredentials
        [Net.WebRequest]::DefaultWebProxy = $wp
        $u = [Uri]'https://pypi.org/'
        $pu = $wp.GetProxy($u)
        if ($pu -and $pu.AbsoluteUri -ne $u.AbsoluteUri) { return $pu.AbsoluteUri.TrimEnd('/') }
    } catch { }
    return ''
}

# Ein konkretes Python pruefen (bis zu 3 Versuche, Virenscanner sperrt frisch entpackte Dateien manchmal kurz)
function Test-Py($exe, $label) {
    if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { Write-Log "Python-Pruefung ${label}: fehlt ($exe)"; return (New-JarvisVerdict $false 'missing' 'python.exe fehlt.') }
    $pe = $null
    try {
        $fs = [IO.File]::OpenRead($exe); $buf = New-Object byte[] 4096; $n = $fs.Read($buf, 0, $buf.Length); $fs.Close()
        $pe = Get-JarvisPeMachine $buf[0..($n - 1)]
    } catch { }
    $peText = if ($null -ne $pe) { '0x{0:X4} ({1})' -f $pe, (ConvertFrom-JarvisMachine $pe) } else { '?' }
    for ($i = 1; $i -le 3; $i++) {
        $run = Invoke-JarvisNative $exe ($PyFlags + @($probeFile)) 90
        $v = Get-JarvisRunVerdict $run $script:sys
        $p = $v.Probe
        if ($p) {
            Write-Log ("Python-Pruefung {0} (Versuch {1}): {2} | Version {3} | {4} | {5} Bit | machine {6} (nur Info) | PE {7} | {8}" -f
                $label, $i, $(if ($v.Ok) { 'gueltig' } else { 'UNGUELTIG' }), ((@($p.version)) -join '.'), $p.platform, $p.bits, $p.machine, $peText, $p.executable)
        } else {
            Write-Log "Python-Pruefung $label (Versuch $i): $($v.Kind) | PE $peText"
        }
        if (-not $v.Ok) {
            Write-Log "  Bedingung verletzt: $($v.Reason)"
            Write-Log "  Exitcode: $($run.ExitCode) | Startfehler: $($run.StartError) $($run.StartMessage)"
            if ($run.StdOut) { Write-Log "  stdout: $(($run.StdOut.Trim() -replace "`r?`n", ' | '))" }
            if ($run.StdErr) { Write-Log "  stderr: $(($run.StdErr.Trim() -replace "`r?`n", ' | '))" }
        }
        if ($v.Ok -or -not $v.Retry -or $i -eq 3) { return $v }
        Start-Sleep -Seconds (2 * $i)
    }
}

Write-Host '=============================================' -ForegroundColor Cyan
Write-Host '   J.A.R.V.I.S.  -  Installation am PC' -ForegroundColor Cyan
Write-Host '=============================================' -ForegroundColor Cyan
Write-Log "Start (Branch $Branch, Quelle $(if ($Source) { $Source } else { 'GitHub' }))"

# ---------------------------------------------------------------- 0) System-Vorpruefung (vor jedem Download)
$script:sys = Get-SystemInfo
$tls = Enable-Tls
$script:proxy = Get-SystemProxy
# pip und alles, was es startet: UTF-8 (Benutzerpfade mit Umlauten)
$env:PYTHONUTF8 = '1'; $env:PYTHONIOENCODING = 'utf-8'
Write-Log "Setup-Version: $(if ($SetupVersion) { $SetupVersion } else { '(ohne Setup)' })"
Write-Log ("Windows: {0} {1} | Build {2} | Version {3} | Produktname laut Registry: {4} (nur Info)" -f (Get-JarvisWindowsName $script:sys.Build), $script:sys.DisplayVersion, $script:sys.Build, $script:sys.Version, $script:sys.ProductName)
Write-Log "OS-Architektur: $(if ($script:sys.OsArch) { $script:sys.OsArch } else { 'unbekannt' }) (Quelle: $($script:sys.ArchSource))"
Write-Log "PowerShell: $($PSVersionTable.PSVersion) $($PSVersionTable.PSEdition) | Prozess 64 Bit: $([Environment]::Is64BitProcess)"
Write-Log "Smart App Control: $(Get-JarvisSacName $script:sys.SacState) (VerifiedAndReputablePolicyState=$($script:sys.SacState))"
Write-Log "Benutzerpfad: $env:USERPROFILE | Nicht-ASCII: $(if (Test-JarvisNonAscii $env:USERPROFILE) { 'ja' } else { 'nein' }) | Leerzeichen: $(if ($env:USERPROFILE -match ' ') { 'ja' } else { 'nein' })"
Write-Log "Lange Pfade (LongPathsEnabled): $(if ($null -ne $script:sys.LongPaths) { $script:sys.LongPaths } else { 'nicht gesetzt' }) | TLS: $tls | Proxy: $(if ($script:proxy) { $script:proxy } else { 'keiner' })"
$sv = Get-JarvisSystemVerdict $script:sys
Write-Log "System-Vorpruefung: $(if ($sv.Ok) { 'ok' } else { 'ABBRUCH' }) - $($sv.Reason)"
if (-not $sv.Ok) { Fail $sv.Reason 1 $sv.Fix }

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
# Pruefskript als Datei (keine verschachtelten Anfuehrungszeichen ueber die Kommandozeile, PS 5.1 verstuemmelt sie)
$probeFile = Join-Path $cfgDir 'pycheck.py'
[IO.File]::WriteAllText($probeFile, (Get-JarvisProbeScript), (New-Object Text.UTF8Encoding $false))
$pyExe = Join-Path $pyHome 'python.exe'
# Vorhandenes Python (z. B. von einem abgebrochenen Lauf) erst pruefen, nur wenn ungueltig neu entpacken
$pv = if (Test-Path -LiteralPath $pyExe) { Test-Py $pyExe 'python312 (vorhanden)' } else { $null }
if ($pv -and -not $pv.Ok -and $pv.Kind -eq 'blocked') { Fail $pv.Reason 1 $pv.Fix }
if (-not $pv -or -not $pv.Ok) {
    if ($pv) { Info "Vorhandenes Python unbrauchbar ($($pv.Reason)) - wird neu eingerichtet." }
    # Python aus dem offiziellen NuGet-Paket (python.org): reines Entpacken, kein Installer, keine Registry, kein PATH,
    # stoert kein anderes Python auf dem PC. Immer x64 (laeuft auf Windows 11 ARM per Emulation).
    $zip = Join-Path $env:TEMP "python-$PyVersion.zip"   # PS 5.1: Expand-Archive braucht die Endung .zip
    Info "Lade Python $PyVersion (ca. 15 MB) ..."
    try { Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/python/$PyVersion/python.$PyVersion.nupkg" -OutFile $zip -UseBasicParsing }
    catch { Fail "Python-Download fehlgeschlagen: $($_.Exception.Message)" 1 'Internetverbindung (und Proxy) pruefen, dann Setup erneut starten.' }
    $unz = Join-Path $env:TEMP ("python-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
    try { Expand-Archive -LiteralPath $zip -DestinationPath $unz -Force } catch { Fail "Python-Archiv kaputt: $($_.Exception.Message)" 1 'Setup erneut starten.' }
    Remove-Item -LiteralPath $pyHome -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $pyHome) { Fail "Alter Python-Ordner ist gesperrt: $pyHome" 1 'Jarvis beenden (oder PC neu starten), dann Setup erneut starten.' }
    Move-Item -LiteralPath (Join-Path $unz 'tools') $pyHome
    Remove-Item -LiteralPath $zip, $unz -Recurse -Force -ErrorAction SilentlyContinue
    $pv = Test-Py $pyExe 'python312'
    if (-not $pv.Ok) { Fail "Python liess sich nicht einrichten: $($pv.Reason)" 1 $pv.Fix }
}
$py = $pyExe
Info "Python: $($pv.Reason)"

# venv anlegen bzw. vorhandenes pruefen; unbrauchbar -> neu
function Ensure-Venv($dir, $label) {
    $vpy = Join-Path $dir 'Scripts\python.exe'
    $vv = if (Test-Path -LiteralPath $vpy) { Test-Py $vpy "$label (vorhanden)" } else { $null }
    if ($vv -and $vv.Ok) { return $vpy }
    if ($vv -and $vv.Kind -eq 'blocked') { Fail $vv.Reason 1 $vv.Fix }
    Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue
    if ((Run-Logged $py ($PyFlags + @('-m', 'venv', $dir))) -ne 0 -or -not (Test-Path -LiteralPath $vpy)) {
        $h = Get-JarvisPipHint $script:lastOut $script:sys.LongPaths $script:sys
        if ($h.Kind -eq 'pip') { Fail "$label konnte nicht angelegt werden." 1 'Setup erneut starten (Details im Protokoll).' }
        Fail "$label konnte nicht angelegt werden: $($h.Reason)" 1 $h.Fix
    }
    $vv = Test-Py $vpy $label
    if (-not $vv.Ok) { Fail "${label}: $($vv.Reason)" 1 $vv.Fix }
    return $vpy
}

# ---------------------------------------------------------------- 3) Pakete
Step 'Pakete fuer das HUD (Spracherkennung, Webserver) - dauert ein paar Minuten'
$venvPy = Ensure-Venv $venvDir 'HUD-venv'
if (-not (Pip $venvPy @('fastapi', 'uvicorn', 'httpx', 'psutil', 'numpy', 'faster-whisper', 'python-multipart'))) {
    Fail-Pip 'Pakete fuer das HUD'
}
if ((Run-Logged $venvPy ($PyFlags + @('-c', 'import fastapi, uvicorn, httpx, psutil, numpy, faster_whisper, multipart'))) -ne 0) {
    if (Test-JarvisBlocked $script:lastOut $null $null) { $b = Get-JarvisBlockedVerdict $script:sys 'eine Jarvis-Bibliothek'; Fail $b.Reason 1 $b.Fix }
    Fail 'Pakete unvollstaendig.' 1 'Setup erneut starten (Details im Protokoll).'
}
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
    $ttsPy = Ensure-Venv (Join-Path $ttsDir '.venv') 'Stimmen-venv'
    $voiceOk = Pip $ttsPy @('piper-tts')
    if (-not $voiceOk) { $h = Get-JarvisPipHint $script:lastOut $script:sys.LongPaths $script:sys; Write-Log "Stimme (pip): $($h.Reason) $($h.Fix)"; Info $h.Reason }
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
