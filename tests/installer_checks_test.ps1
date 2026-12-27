# Tests fuer die Pruefungen im PC-Installer (client/install-jarvis.ps1), ohne echtes Windows.
# Laedt alle Funktionen mit "Jarvis" im Namen direkt aus dem Installer und fuettert sie mit simulierten Werten
# (JSON der Python-Pruefung, Windows-API-Werte, Startfehler). Laeuft mit PowerShell 5.1 und 7 (auch unter Linux).
#   pwsh -NoProfile -File tests/installer_checks_test.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File tests\installer_checks_test.ps1
$ErrorActionPreference = 'Stop'
$installer = Join-Path $PSScriptRoot '..\client\install-jarvis.ps1'
$tok = $null; $err = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile((Resolve-Path $installer).Path, [ref]$tok, [ref]$err)
if ($err) { $err | ForEach-Object { Write-Host "Syntaxfehler: $_" }; exit 1 }
$fns = $ast.FindAll({ param($a) $a -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $a.Name -like '*Jarvis*' }, $false)
foreach ($f in $fns) { . ([scriptblock]::Create($f.Extent.Text)) }
Write-Host "Geladen: $(@($fns).Count) Pruef-Funktionen aus install-jarvis.ps1"

$script:pass = 0; $script:fail = 0
function Check($name, [bool]$cond, $detail = '') {
    if ($cond) { $script:pass++; Write-Host "PASS  $name" }
    else { $script:fail++; Write-Host "FAIL  $name  $detail" -ForegroundColor Red }
}
function Probe($ver = @(3, 12, 10), $plat = 'win-amd64', $bits = 64, $machine = 'AMD64', $missing = @{}) {
    $j = [ordered]@{ version = $ver; executable = 'C:\Users\x\.openjarvis\python312\python.exe'; platform = $plat; bits = $bits; machine = $machine; missing = $missing }
    return [pscustomobject]@{ ExitCode = 0; StdOut = 'JARVIS-PROBE ' + ($j | ConvertTo-Json -Compress); StdErr = ''; StartError = $null; StartMessage = ''; TimedOut = $false }
}
function Fails($code, $start = $null, $msg = '', $stderr = '') {
    return [pscustomobject]@{ ExitCode = $code; StdOut = ''; StdErr = $stderr; StartError = $start; StartMessage = $msg; TimedOut = $false }
}
function Sys($arch, $build, $sac = 0) { return [pscustomobject]@{ OsArch = $arch; Build = $build; SacState = $sac } }
function Show($v) { "[$($v.Kind)] $($v.Reason) | $($v.Fix)" }

Write-Host ''
Write-Host '--- Windows 11 x64, natives x64-Python'
$s = Sys 'x64' 26100
$sv = Get-JarvisSystemVerdict $s
Check 'System ok' $sv.Ok (Show $sv)
$v = Get-JarvisRunVerdict (Probe) $s
Check 'Python gueltig' $v.Ok (Show $v)

Write-Host '--- Windows 11 ARM64, x64-Python per Emulation (der gemeldete Fehlerfall)'
$s = Sys (ConvertFrom-JarvisMachine 0xAA64) 26100
Check 'IsWow64Process2 0xAA64 -> arm64' ($s.OsArch -eq 'arm64')
$sv = Get-JarvisSystemVerdict $s
Check 'System ok (Emulation)' ($sv.Ok -and $sv.Reason -match 'Emulation') (Show $sv)
$v = Get-JarvisRunVerdict (Probe -machine 'ARM64') $s
Check 'Python gueltig trotz platform.machine()=ARM64' $v.Ok (Show $v)
Write-Host "      $($v.Reason)"

Write-Host '--- Windows 11 ARM64, versehentlich ARM64-Python'
$v = Get-JarvisRunVerdict (Probe -plat 'win-arm64' -machine 'ARM64') $s
Check 'ungueltig' (-not $v.Ok -and $v.Kind -eq 'invalid') (Show $v)
Check 'Meldung nennt win-arm64 und win-amd64' ($v.Reason -match 'win-arm64' -and $v.Reason -match 'win-amd64') $v.Reason
Write-Host "      $($v.Reason)"

Write-Host '--- Windows 10 ARM64 (x64-Start schlaegt fehl)'
$s = Sys 'arm64' 19045
$sv = Get-JarvisSystemVerdict $s
Check 'Vorpruefung laesst Python-Test entscheiden' $sv.Ok (Show $sv)
foreach ($c in @(@{ n = 'Startfehler 216'; r = (Fails $null 216 'Diese Version von %1 ist nicht mit der ausgefuehrten Windows-Version kompatibel.') },
                 @{ n = 'Exitcode 0xC000007B'; r = (Fails ([int32]-1073741701)) })) {
    $v = Get-JarvisRunVerdict $c.r $s
    Check "$($c.n) -> auf Windows 11 aktualisieren" (-not $v.Ok -and $v.Kind -eq 'incompatible' -and $v.Fix -match 'Windows 11 aktualisieren' -and -not $v.Retry) (Show $v)
}
Write-Host "      $(Show $v)"

Write-Host '--- Windows 32 Bit'
foreach ($m in 0x14C, 0x1C4) {
    $sv = Get-JarvisSystemVerdict (Sys (ConvertFrom-JarvisMachine $m) 19045)
    Check ('0x{0:X} -> Abbruch 32 Bit' -f $m) (-not $sv.Ok -and $sv.Reason -match '32-Bit') (Show $sv)
}
Check 'RuntimeInformation X86 (0) -> x86' ((ConvertFrom-JarvisOsArchitecture 0) -eq 'x86')
Check 'RuntimeInformation Arm64 (3) -> arm64' ((ConvertFrom-JarvisOsArchitecture 3) -eq 'arm64')
Write-Host "      $(Show $sv)"

Write-Host '--- Windows zu alt'
$sv = Get-JarvisSystemVerdict (Sys 'x64' 17134)
Check 'Build 17134 -> Abbruch' (-not $sv.Ok -and $sv.Reason -match '17763') (Show $sv)
$sv = Get-JarvisSystemVerdict (Sys 'x64' 17763)
Check 'Build 17763 (Win 10 1809) -> ok' $sv.Ok (Show $sv)

Write-Host '--- Falsche Python-Version'
foreach ($ver in @(@(3, 13, 1), @(3, 9, 13))) {
    $v = Get-JarvisRunVerdict (Probe -ver $ver) (Sys 'x64' 26100)
    $t = $ver -join '.'
    Check "Python $t ungueltig, Version in der Meldung" (-not $v.Ok -and $v.Reason -match [regex]::Escape($t)) (Show $v)
}
foreach ($ver in @(@(3, 10, 11), @(3, 11, 9))) {
    $v = Get-JarvisRunVerdict (Probe -ver $ver) (Sys 'x64' 26100)
    Check "Python $($ver -join '.') gueltig" $v.Ok (Show $v)
}
Write-Host "      $(Show (Get-JarvisRunVerdict (Probe -ver @(3, 13, 1)) $null))"

Write-Host '--- 32-Bit-Python auf x64'
$v = Get-JarvisRunVerdict (Probe -plat 'win32' -bits 32 -machine 'AMD64') (Sys 'x64' 26100)
Check 'win32/32 Bit ungueltig' (-not $v.Ok -and $v.Reason -match '32 Bit') (Show $v)

Write-Host '--- Fehlendes Modul'
$v = Get-JarvisRunVerdict (Probe -missing @{ ssl = 'ImportError: DLL load failed while importing _ssl: Das angegebene Modul wurde nicht gefunden.' }) (Sys 'x64' 26100)
Check 'ssl fehlt -> ungueltig, Modulname genannt' (-not $v.Ok -and $v.Kind -eq 'invalid' -and $v.Reason -match '\bssl\b') (Show $v)
$v = Get-JarvisRunVerdict (Probe -missing @{ lzma = 'ModuleNotFoundError'; _decimal = 'ModuleNotFoundError' }) (Sys 'x64' 26100)
Check 'lzma + _decimal fehlen -> beide genannt' ($v.Reason -match 'lzma' -and $v.Reason -match '_decimal') (Show $v)
Write-Host "      $(Show $v)"

Write-Host '--- Smart App Control / App Control'
$s = Sys 'x64' 26100 1
$cases = @(
    @{ n = 'Startfehler 4551'; r = (Fails $null 4551 'Eine Anwendungssteuerungsrichtlinie hat diese Datei blockiert') },
    @{ n = 'Exitcode 0xC0E90002'; r = (Fails ([int32]-1058471934)) },
    @{ n = 'Exitcode 3236495362 (ohne Vorzeichen)'; r = (Fails ([int64]3236495362)) },
    @{ n = 'Fehlertext englisch'; r = (Fails 1 $null '' 'OSError: [WinError 4551] An Application Control policy has blocked this file') }
)
foreach ($c in $cases) {
    $v = Get-JarvisRunVerdict $c.r $s
    Check "$($c.n) -> blockiert, Smart App Control genannt" (-not $v.Ok -and $v.Kind -eq 'blocked' -and $v.Reason -match 'Smart App Control' -and -not $v.Retry) (Show $v)
}
Check 'Hinweis: nicht rueckgaengig' ($v.Fix -match 'nicht rueckgaengig') $v.Fix
Write-Host "      $(Show $v)"
$v = Get-JarvisRunVerdict (Fails $null 4551 'blocked') (Sys 'x64' 26100 0)
Check 'SAC aus, Firmenrichtlinie -> WDAC/IT-Hinweis' ($v.Kind -eq 'blocked' -and $v.Reason -match 'WDAC' -and $v.Fix -match 'IT') (Show $v)
$v = Get-JarvisRunVerdict (Probe -missing @{ _ssl = 'ImportError: DLL load failed while importing _ssl: Eine Anwendungssteuerungsrichtlinie hat diese Datei blockiert.' }) (Sys 'x64' 26100 2)
Check 'Modul durch SAC blockiert -> blockiert statt ungueltig' ($v.Kind -eq 'blocked') (Show $v)
$h = Get-JarvisPipHint 'ImportError: DLL load failed while importing _ext: An Application Control policy has blocked this file.' $null (Sys 'x64' 26100 1)
Check 'pip-Bibliothek blockiert -> SAC-Meldung' ($h.Kind -eq 'blocked') (Show $h)
# Der Installer schaltet nichts ab: kein Schreibzugriff auf die CI-Policy im Skript
$src = Get-Content $installer -Raw
Check 'Installer aendert Smart App Control nie' (-not ($src -match '(Set|New|Remove)-ItemProperty[^\r\n]*CI\\Policy'))

Write-Host '--- Virenscanner sperrt kurz (wiederholen)'
foreach ($c in @(@{ n = 'Startfehler 32 (Datei benutzt)'; r = (Fails $null 32 'Der Prozess kann nicht auf die Datei zugreifen') },
                 @{ n = 'Startfehler 5 (Zugriff verweigert)'; r = (Fails $null 5 'Zugriff verweigert') },
                 @{ n = 'Exitcode 1 ohne Ergebnis'; r = (Fails 1 $null '' 'PermissionError') })) {
    $v = Get-JarvisRunVerdict $c.r (Sys 'x64' 26100)
    Check "$($c.n) -> wird wiederholt" (-not $v.Ok -and $v.Retry) (Show $v)
}

Write-Host '--- PE-Kopf'
$b = New-Object byte[] 512; $b[0] = 0x4D; $b[1] = 0x5A; $b[0x3C] = 0x80
$b[0x80] = 0x50; $b[0x81] = 0x45; $b[0x84] = 0x64; $b[0x85] = 0x86
Check 'Machine 0x8664 -> x64' ((Get-JarvisPeMachine $b) -eq 0x8664 -and (ConvertFrom-JarvisMachine (Get-JarvisPeMachine $b)) -eq 'x64')
$b[0x84] = 0x64; $b[0x85] = 0xAA
Check 'Machine 0xAA64 -> arm64' ((ConvertFrom-JarvisMachine (Get-JarvisPeMachine $b)) -eq 'arm64')
Check 'kein PE -> null' ($null -eq (Get-JarvisPeMachine ([byte[]](1, 2, 3))))

Write-Host '--- pip-Fehler verstaendlich'
$h = Get-JarvisPipHint "ERROR: Could not install packages due to an OSError: [WinError 206] Der Dateiname oder die Erweiterung ist zu lang" $null $null
Check 'MAX_PATH -> LongPathsEnabled-Hinweis' ($h.Kind -eq 'longpath' -and $h.Fix -match 'LongPathsEnabled') (Show $h)
$h = Get-JarvisPipHint 'ProxyError: Cannot connect to proxy.' $null $null
Check 'Proxy -> Proxy-Hinweis' ($h.Kind -eq 'proxy') (Show $h)
$h = Get-JarvisPipHint 'ERROR: No matching distribution found for faster-whisper (from versions: none)' $null $null
Check 'kein Wheel -> Hinweis' ($h.Kind -eq 'nowheel') (Show $h)
Check 'Proxy-Argument fuer pip' (((Get-JarvisProxyArgs 'http://proxy:8080') -join ' ') -eq '--proxy http://proxy:8080' -and @(Get-JarvisProxyArgs '').Count -eq 0)

Write-Host '--- Benutzerpfad mit Umlaut und Leerzeichen'
$tmpRoot = [IO.Path]::GetTempPath()
$home2 = Join-Path $tmpRoot ("Jürgen Müller Ä " + [guid]::NewGuid().ToString('N').Substring(0, 6))
$cfg = Join-Path $home2 '.openjarvis'
$null = New-Item -ItemType Directory -Force -Path $cfg
Check 'Nicht-ASCII erkannt' ((Test-JarvisNonAscii $home2) -and -not (Test-JarvisNonAscii 'C:\Users\Sven'))
$line = ConvertTo-JarvisArgLine @('-I', '-X', 'utf8', "C:\Users\Jürgen Müller\.openjarvis\pycheck.py", 'C:\a b\', 'x"y', '')
Check 'Kommandozeile korrekt quotiert' ($line -eq '-I -X utf8 "C:\Users\Jürgen Müller\.openjarvis\pycheck.py" "C:\a b\\" "x\"y" ""') $line
$probeFile = Join-Path $cfg 'pycheck.py'
[IO.File]::WriteAllText($probeFile, (Get-JarvisProbeScript), (New-Object Text.UTF8Encoding $false))
$py = $null
foreach ($n in 'python3', 'python') {
    $c = Get-Command $n -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c -and $c.Source -notmatch 'WindowsApps') { $py = $c.Source; break }
}
if (-not $py) { Check 'Python fuer den Pfad-Test vorhanden' $false 'kein python im PATH' }
else {
    # Unter Linux liegt auch das Programm selbst im Umlaut-Ordner (Verknuepfung), unter Windows nur das Pruefskript
    $exe = $py
    if (-not $IsWindows -and $PSVersionTable.PSEdition -eq 'Core') {
        $exe = Join-Path $cfg 'python3'
        $null = New-Item -ItemType SymbolicLink -Path $exe -Target $py
    }
    $run = Invoke-JarvisNative $exe @('-I', '-X', 'utf8', $probeFile) 60
    $p = ConvertFrom-JarvisProbe $run.StdOut
    Check 'Pruefskript aus Umlaut-Pfad liefert JSON' ($null -ne $p) "exit $($run.ExitCode) out=$($run.StdOut) err=$($run.StdErr) start=$($run.StartMessage)"
    if ($p) {
        Write-Host "      echtes Python: $((@($p.version)) -join '.') | $($p.platform) | $($p.bits) Bit | machine $($p.machine) | $($p.executable)"
        Check 'alle Pflichtfelder vorhanden' ($p.platform -and [int]$p.bits -in 32, 64 -and @($p.version).Count -eq 3)
        if ($exe -ne $py) { Check 'sys.executable mit Umlaut korrekt zurueck' ($p.executable -eq $exe) "$($p.executable) <> $exe" }
        $v = Get-JarvisPyVerdict $p $null
        Write-Host "      Bewertung: $(Show $v)"
        if ($p.platform -eq 'win-amd64' -and @($p.version)[1] -in 10, 11, 12) { Check 'echtes Windows-Python gueltig' $v.Ok (Show $v) }
    }
    $run = Invoke-JarvisNative (Join-Path $cfg 'gibt-es-nicht.exe') @('-V') 10
    $v = Get-JarvisRunVerdict $run $null
    Check 'fehlende python.exe -> Startfehler, missing' ($v.Kind -eq 'missing' -and -not $v.Ok) "$(Show $v) start=$($run.StartError)"
}
Remove-Item -LiteralPath $home2 -Recurse -Force -ErrorAction SilentlyContinue

Write-Host '--- Netzwerk: Text immer als [string] (Abbruch Setup 1.1.51)'
$shaTxt = '0123456789abcdef0123456789abcdef01234567'
$bytes = [Text.Encoding]::UTF8.GetBytes("$shaTxt`n")
Check 'Byte[] -> Text (5.1 liefert application/vnd.github.sha als Byte[])' ((ConvertTo-JarvisText $bytes).Trim() -eq $shaTxt)
Check 'Byte[] mit BOM -> Text ohne BOM' ((ConvertTo-JarvisText ([byte[]](0xEF, 0xBB, 0xBF) + $bytes)).Trim() -eq $shaTxt)
Check 'String bleibt String' ((ConvertTo-JarvisText 'abc') -eq 'abc')
Check 'Umlaute UTF-8' ((ConvertTo-JarvisText ([Text.Encoding]::UTF8.GetBytes('Jürgen'))) -eq 'Jürgen')
$api = '[{"sha":"' + $shaTxt + '","node_id":"x","commit":{"tree":{"sha":"ffffffffffffffffffffffffffffffffffffffff"}}}]'
Check 'SHA aus API-Liste' ((ConvertFrom-JarvisShaJson $api) -eq $shaTxt)
Check 'SHA aus unlesbarer Antwort -> leer' ((ConvertFrom-JarvisShaJson '<html>Fehler</html>') -eq '')
$atom = '<feed><entry><id>tag:github.com,2008:Grit::Commit/' + $shaTxt + '</id></entry><entry><id>tag:github.com,2008:Grit::Commit/ffffffffffffffffffffffffffffffffffffffff</id></entry></feed>'
Check 'SHA aus Atom-Feed (neuester Eintrag)' ((ConvertFrom-JarvisAtomSha $atom) -eq $shaTxt)
$net = [pscustomobject]@{ Status = 0; Network = $true; Body = ''; Message = 'Der Remotename konnte nicht aufgeloest werden'; RateLimited = $false }
$rl = [pscustomobject]@{ Status = 403; Network = $false; Body = '{"message":"API rate limit exceeded"}'; Message = '403'; RateLimited = $true }
$f = Get-JarvisShaFailure $net $net
Check 'kein Netz -> "nicht erreichbar"' ($f.Kind -eq 'offline' -and $f.Reason -match 'nicht erreichbar') (Show $f)
$f = Get-JarvisShaFailure $rl ([pscustomobject]@{ Status = 429; Network = $false; Body = ''; Message = '429'; RateLimited = $true })
Check 'Rate-Limit + Atom scheitert -> eigene Meldung' ($f.Kind -eq 'ratelimit' -and $f.Reason -notmatch 'nicht erreichbar') (Show $f)
$f = Get-JarvisShaFailure $null $null '<html>Wartung</html>'
Check 'unlesbare Antwort -> "nicht lesbar" + Status + Antwort, NICHT "nicht erreichbar"' ($f.Kind -eq 'unreadable' -and $f.Reason -match 'nicht lesbar \(Status 200\): <html>Wartung' -and $f.Reason -notmatch 'nicht erreichbar') (Show $f)
$f = Get-JarvisShaFailure ([pscustomobject]@{ Status = 502; Network = $false; Body = ('x' * 500); Message = '502'; RateLimited = $false }) $null
Check 'Antworttext auf 200 Zeichen gekuerzt' ($f.Reason -match 'Status 502' -and $f.Reason.Length -lt 300) $f.Reason.Length
$d = Join-Path ([IO.Path]::GetTempPath()) ('jarvis-stand-' + [guid]::NewGuid().ToString('N').Substring(0, 6))
$null = New-Item -ItemType Directory -Force (Join-Path $d 'server/hud')
Set-Content (Join-Path $d 'server/hud/hud_server.py') 'x'
$m = @(Get-JarvisMissing $d @('server/hud/hud_server.py', 'server/tts/tts_server.py'))
Check 'fehlende Datei im Stand erkannt' ($m.Count -eq 1 -and $m[0] -eq 'server/tts/tts_server.py') ($m -join ',')
Check 'ohne Stand -> alles fehlt' (@(Get-JarvisMissing $null @('a', 'b')).Count -eq 2)
Remove-Item -LiteralPath $d -Recurse -Force

# Echter HTTP-Abruf mit dem GitHub-Content-Type (unter PowerShell 5.1 kommt .Content hier als Byte[])
$pyHttp = $null
foreach ($n in 'python3', 'python') {
    $c = Get-Command $n -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c -and $c.Source -notmatch 'WindowsApps') { $pyHttp = $c.Source; break }
}
if ($pyHttp) {
    $srv = Join-Path ([IO.Path]::GetTempPath()) ('jarvis-http-' + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.py')
    $portFile = "$srv.port"
    [IO.File]::WriteAllText($srv, @'
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/rate"):
            self.send_response(403); self.send_header("X-RateLimit-Remaining", "0"); self.send_header("Content-Type", "application/json")
            self.end_headers(); self.wfile.write(b'{"message":"API rate limit exceeded"}'); return
        b = (sys.argv[2] + "\n").encode()
        self.send_response(200); self.send_header("Content-Type", "application/vnd.github.sha; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", 0), H)
with open(sys.argv[1], "w") as f: f.write(str(s.server_address[1]) + "\n")
s.serve_forever()
'@, (New-Object Text.UTF8Encoding $false))
    $spArgs = @{ FilePath = $pyHttp; ArgumentList = @("`"$srv`"", "`"$portFile`"", $shaTxt); PassThru = $true }
    if ($PSVersionTable.PSEdition -eq 'Desktop' -or $IsWindows) { $spArgs.WindowStyle = 'Hidden' }
    $proc = Start-Process @spArgs
    # Auf den Inhalt warten, nicht nur auf die Datei: sonst ist der Port manchmal noch leer und der Test landet auf Port 80 (404)
    $port = ''
    for ($i = 0; $i -lt 100 -and $port -notmatch '^\d+$'; $i++) {
        Start-Sleep -Milliseconds 200
        $port = "$(Get-Content $portFile -ErrorAction SilentlyContinue | Select-Object -First 1)".Trim()
    }
    Check 'Lokaler Test-Server laeuft' ($port -match '^\d+$') "Port: '$port'"
    try {
        $txt = Get-JarvisText "http://127.0.0.1:$port/sha" @{ Accept = 'application/vnd.github.sha' } 10 1
        Check "Get-JarvisText liefert [string] bei application/vnd.github.sha (PowerShell $($PSVersionTable.PSVersion))" ($txt -is [string] -and $txt.Trim() -eq $shaTxt) "$($txt.GetType().FullName): $txt"
    } catch { Check 'Get-JarvisText gegen lokalen Server' $false $_.Exception.Message }
    try { $null = Get-JarvisText "http://127.0.0.1:$port/rate" @{} 10 3; Check 'Rate-Limit wirft' $false } catch {
        Check 'Rate-Limit erkannt (403 + X-RateLimit-Remaining: 0), ohne Wiederholung' ($script:lastHttpError.RateLimited -and $script:lastHttpError.Status -eq 403) ($script:lastHttpError | Out-String)
    }
    $dl = Join-Path ([IO.Path]::GetTempPath()) ('jarvis-dl-' + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.txt')
    Save-JarvisFile "http://127.0.0.1:$port/sha" $dl 10 1
    Check 'Save-JarvisFile: Datei da, keine .part' ((Test-Path $dl) -and -not (Test-Path "$dl.part") -and (Get-Content $dl -Raw).Trim() -eq $shaTxt)
    try { Save-JarvisFile "http://127.0.0.1:$port/rate" "$dl.2" 10 1 } catch { }
    Check 'Save-JarvisFile bei Fehler: keine halbe Datei' (-not (Test-Path "$dl.2") -and -not (Test-Path "$dl.2.part"))
    try { $null = Get-JarvisText 'http://127.0.0.1:9/' @{} 2 1 } catch { }
    Check 'Netzwerkfehler als Network erkannt' ($script:lastHttpError.Network -and $script:lastHttpError.Status -eq 0) ($script:lastHttpError | Out-String)
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    Remove-Item $srv, $portFile, $dl -Force -ErrorAction SilentlyContinue
} else { Check 'Python fuer den HTTP-Test vorhanden' $false }

Write-Host '--- Regeln fuer alle Client-Skripte (statische Pruefung)'
$client = Join-Path $PSScriptRoot '..\client'
$netAllowed = 'Get-JarvisText', 'Save-JarvisFile'
$bare = 'tar', 'tar.exe', 'powershell', 'powershell.exe', 'pwsh', 'pwsh.exe', 'taskkill', 'taskkill.exe', 'git', 'git.exe', 'python', 'python.exe', 'py', 'curl', 'curl.exe', 'wget'
$blocks = @{}
foreach ($file in Get-ChildItem $client -Filter *.ps1) {
    $t = $null; $e = $null
    $a = [System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$t, [ref]$e)
    Check "$($file.Name): ohne Syntaxfehler" (-not $e) ($e -join '; ')
    $content = $a.FindAll({ param($x) $x -is [System.Management.Automation.Language.MemberExpressionAst] -and "$($x.Member)" -eq 'Content' }, $true)
    Check "$($file.Name): kein direktes .Content" (@($content).Count -eq 0) (($content | ForEach-Object { "Zeile $($_.Extent.StartLineNumber): $($_.Extent.Text)" }) -join '; ')
    $bad = @()
    foreach ($c in $a.FindAll({ param($x) $x -is [System.Management.Automation.Language.CommandAst] }, $true)) {
        $name = $c.GetCommandName()
        if (-not $name) { continue }
        $fn = $c.Parent
        while ($fn -and -not ($fn -is [System.Management.Automation.Language.FunctionDefinitionAst])) { $fn = $fn.Parent }
        if ($name -in 'Invoke-WebRequest', 'Invoke-RestMethod', 'iwr', 'irm' -and -not ($fn -and $fn.Name -in $netAllowed)) { $bad += "Zeile $($c.Extent.StartLineNumber): $name ausserhalb von Get-JarvisText/Save-JarvisFile" }
        if ($name -in $bare) { $bad += "Zeile $($c.Extent.StartLineNumber): '$name' ueber den PATH-Namen" }
    }
    if ($a.Extent.Text -match 'Net\.WebClient') { $bad += 'Net.WebClient' }
    Check "$($file.Name): HTTP nur ueber die Hilfsfunktionen, Programme mit festem Pfad" ($bad.Count -eq 0) ($bad -join '; ')
    $txt = [IO.File]::ReadAllText($file.FullName)
    if ($txt -match '(?s)# >>> jarvis-net.*?# <<< jarvis-net') { $blocks[$file.Name] = $Matches[0] }
}
Check 'Netzwerk-Block in install-jarvis.ps1 und start-jarvis-remote.ps1 gleich' ($blocks.Count -eq 2 -and $blocks['install-jarvis.ps1'] -eq $blocks['start-jarvis-remote.ps1']) "gefunden: $($blocks.Keys -join ', ')"

Write-Host ''
Write-Host "Ergebnis: $script:pass bestanden, $script:fail fehlgeschlagen"
if ($script:fail) { exit 1 }
exit 0
