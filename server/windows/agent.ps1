# Jarvis-Agent fuer simulierte Windows-PCs (installiert von install.bat nach C:\Jarvis).
# Laeuft nach der Anmeldung in der Sitzung des Benutzers (Aufgabe "JarvisAgent") und nimmt Auftraege von Jarvis an:
#   GET  /ping              -> {"ok":true,"version":...}
#   POST /ps     {script, timeout}  -> PowerShell-Skript ausfuehren, {"rc","out","err"}
#   POST /upload?name=...   -> Datei nach C:\Jarvis\Dateien speichern, {"pfad"}
#   POST /update            -> neuen Agenten speichern und neu starten
# Nur mit dem Schluessel aus C:\Jarvis\token.txt (Kopfzeile X-Jarvis-Token). Port 8770 ist nur ueber den Server erreichbar.
$ErrorActionPreference = 'Continue'
$AgentVersion = '1'
$Dir = 'C:\Jarvis'
$Port = 8770
$Token = (Get-Content -LiteralPath "$Dir\token.txt" -Raw -ErrorAction SilentlyContinue)
if (-not $Token) { $Token = (Get-Content -LiteralPath 'C:\OEM\token.txt' -Raw) }
$Token = $Token.Trim()
New-Item -ItemType Directory -Force -Path "$Dir\Dateien" | Out-Null
$Utf8 = New-Object System.Text.UTF8Encoding($false)

function Send-Json($ctx, [int]$code, $obj) {
  $b = $Utf8.GetBytes(($obj | ConvertTo-Json -Compress -Depth 4))
  $ctx.Response.StatusCode = $code
  $ctx.Response.ContentType = 'application/json; charset=utf-8'
  $ctx.Response.ContentLength64 = $b.Length
  $ctx.Response.OutputStream.Write($b, 0, $b.Length)
  $ctx.Response.OutputStream.Close()
}

function Read-Body($ctx) {
  $ms = New-Object System.IO.MemoryStream
  $ctx.Request.InputStream.CopyTo($ms)
  return $ms.ToArray()
}

function Invoke-Script([string]$script, [int]$timeout) {
  $pre = '[Console]::OutputEncoding=[Text.Encoding]::UTF8; $OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference="SilentlyContinue"; '
  $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($pre + $script))
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = 'powershell.exe'
  $psi.Arguments = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand $enc"
  $psi.UseShellExecute = $false
  $psi.CreateNoWindow = $true
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.StandardOutputEncoding = [Text.Encoding]::UTF8
  $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
  $p = [System.Diagnostics.Process]::Start($psi)
  $o = $p.StandardOutput.ReadToEndAsync()
  $e = $p.StandardError.ReadToEndAsync()
  if (-not $p.WaitForExit([Math]::Max(1, $timeout) * 1000)) {
    try { & taskkill.exe /PID $p.Id /T /F | Out-Null } catch {}
    return @{ rc = 124; out = ''; err = "Zeitueberschreitung nach $timeout s" }
  }
  $p.WaitForExit()
  return @{ rc = $p.ExitCode; out = $o.Result; err = $e.Result }
}

while ($true) {
  $l = $null
  try {
    $l = New-Object System.Net.HttpListener
    $l.Prefixes.Add("http://+:$Port/")
    $l.Start()
    while ($l.IsListening) {
      $ctx = $l.GetContext()
      try {
        if ($ctx.Request.Headers['X-Jarvis-Token'] -ne $Token) { Send-Json $ctx 403 @{ fehler = 'Schluessel falsch' }; continue }
        $path = $ctx.Request.Url.AbsolutePath
        if ($path -eq '/ping') {
          Send-Json $ctx 200 @{ ok = $true; version = $AgentVersion; rechner = $env:COMPUTERNAME; benutzer = $env:USERNAME }
        } elseif ($path -eq '/ps') {
          $d = $Utf8.GetString((Read-Body $ctx)) | ConvertFrom-Json
          $t = 60; if ($d.timeout) { $t = [int]$d.timeout }
          Send-Json $ctx 200 (Invoke-Script ([string]$d.script) $t)
        } elseif ($path -eq '/upload') {
          $name = [IO.Path]::GetFileName([string]$ctx.Request.QueryString['name'])
          if (-not $name) { $name = 'datei.bin' }
          $dest = Join-Path "$Dir\Dateien" $name
          [IO.File]::WriteAllBytes($dest, (Read-Body $ctx))
          Send-Json $ctx 200 @{ ok = $true; pfad = $dest }
        } elseif ($path -eq '/update') {
          [IO.File]::WriteAllBytes("$Dir\agent.ps1", (Read-Body $ctx))
          Send-Json $ctx 200 @{ ok = $true }
          $l.Stop()
          Start-Process powershell.exe -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$Dir\agent.ps1`""
          exit 0
        } else {
          Send-Json $ctx 404 @{ fehler = 'unbekannt' }
        }
      } catch {
        try { Send-Json $ctx 500 @{ fehler = "$_" } } catch {}
      }
    }
  } catch {
    Start-Sleep -Seconds 3
  } finally {
    if ($l) { try { $l.Close() } catch {} }
  }
}
