# Legt die Verknuepfung "Jarvis HUD" an (Desktop, optional Startmenue/Autostart), ohne sichtbares Fenster.
#
# Ziel ist launcher\jarvis.exe: ein kleines Windows-Programm (aus jarvis-launcher.cs gebaut), das den Starter
# mit CREATE_NO_WINDOW startet. So geht nie eine Kommandozeile auf, auch nicht wenn Windows Terminal die
# Standardkonsole ist (das ignoriert "powershell.exe -WindowStyle Hidden").
# Laesst sich jarvis.exe nicht bauen, wird wie bisher conhost.exe --headless benutzt.
#
# Aufruf (einmal, in einer normalen PowerShell, nicht aus einer App heraus):
#   powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.openjarvis\launcher\install-shortcuts.ps1"
#   ... -Autostart   legt zusaetzlich den Autostart an
#   ... -StartMenu   legt zusaetzlich einen Eintrag im Startmenue an
#   ... -Migrate     legt nichts neu an: baut nur jarvis.exe (falls noetig) und stellt vorhandene Jarvis-Verknuepfungen
#                    darauf um (macht der Starter bei jedem Start, auch nach Auto-Updates)
param([switch]$Autostart, [switch]$StartMenu, [switch]$Migrate)

$launcherDir = Join-Path $env:USERPROFILE '.openjarvis\launcher'
$starter = Join-Path $launcherDir 'start-jarvis-remote.ps1'
$icon = Join-Path $launcherDir 'jarvis.ico'
$exe = Join-Path $launcherDir 'jarvis.exe'
$src = Join-Path $launcherDir 'jarvis-launcher.cs'
$conhost = Join-Path $env:SystemRoot 'System32\conhost.exe'
$psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'

if (-not (Test-Path $starter)) { Write-Output "Starter fehlt: $starter"; exit 1 }

# jarvis.exe bauen, wenn sie fehlt oder die Quelle neuer ist (z. B. nach einem Update).
# Rueckgabe nur $true/$false, Meldungen sammeln sich in $script:msgs (Write-Output wuerde den Rueckgabewert verfaelschen).
$script:msgs = @()
function Build-JarvisExe {
    if (-not (Test-Path $src)) { return (Test-Path $exe) }
    if ((Test-Path $exe) -and (Get-Item $exe).LastWriteTimeUtc -ge (Get-Item $src).LastWriteTimeUtc) { return $true }
    try {
        $cp = New-Object System.CodeDom.Compiler.CompilerParameters
        $cp.GenerateExecutable = $true
        $cp.GenerateInMemory = $false
        $cp.OutputAssembly = "$exe.neu"
        $null = $cp.ReferencedAssemblies.Add('System.dll')
        $opts = '/target:winexe /optimize+ /nologo'
        if (Test-Path $icon) { $opts += " /win32icon:`"$icon`"" }
        $cp.CompilerOptions = $opts
        $res = (New-Object Microsoft.CSharp.CSharpCodeProvider).CompileAssemblyFromFile($cp, $src)
        if ($res.Errors.HasErrors) {
            $res.Errors | ForEach-Object { $script:msgs += "jarvis.exe: $_" }
            Remove-Item "$exe.neu" -Force -ErrorAction SilentlyContinue
            return (Test-Path $exe)
        }
        Move-Item "$exe.neu" $exe -Force
        $script:msgs += "Gebaut: $exe"
        return $true
    } catch {
        $script:msgs += "jarvis.exe nicht gebaut: $($_.Exception.Message)"
        Remove-Item "$exe.neu" -Force -ErrorAction SilentlyContinue
        return (Test-Path $exe)
    }
}
$haveExe = [bool](Build-JarvisExe)
$script:msgs | ForEach-Object { Write-Output $_ }

function Set-JarvisTarget($l) {
    if ($haveExe) {
        $l.TargetPath = $exe; $l.Arguments = ''; $l.WindowStyle = 1
    } else {
        $l.TargetPath = $conhost
        $l.Arguments = "--headless `"$psExe`" -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$starter`""
        $l.WindowStyle = 7  # minimiert (falls doch eine Konsole entsteht)
    }
    $l.WorkingDirectory = $launcherDir
    $l.Description = 'Jarvis HUD starten'
    if (Test-Path $icon) { $l.IconLocation = $icon }
}
# Ist das eine Jarvis-Verknuepfung (alt: powershell/conhost mit dem Starter, neu: jarvis.exe)?
function Test-JarvisLink($l) { ($l.Arguments -like '*start-jarvis-remote.ps1*') -or ($l.TargetPath -like '*\.openjarvis\launcher\jarvis.exe') }

$sh = New-Object -ComObject WScript.Shell
if ($Migrate) {
    $startup = [Environment]::GetFolderPath('Startup')
    $oldCmd = Join-Path $startup 'Jarvis HUD.cmd'
    if (Test-Path $oldCmd) {  # alter Autostart mit Konsolenfenster
        Remove-Item $oldCmd -Force
        $l = $sh.CreateShortcut((Join-Path $startup 'Jarvis HUD.lnk')); Set-JarvisTarget $l; $l.Save()
        Write-Output 'Autostart: Jarvis HUD.cmd durch Verknuepfung ohne Fenster ersetzt'
    }
    $want = if ($haveExe) { $exe } else { $conhost }
    $dirs = @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('CommonDesktopDirectory'),
              [Environment]::GetFolderPath('Programs'), $startup) | Where-Object { $_ -and (Test-Path $_) }
    foreach ($d in $dirs) {
        foreach ($f in (Get-ChildItem -Path $d -Filter '*.lnk' -ErrorAction SilentlyContinue)) {
            try {
                $l = $sh.CreateShortcut($f.FullName)
                if ((Test-JarvisLink $l) -and $l.TargetPath -ne $want) {
                    Set-JarvisTarget $l; $l.Save()
                    Write-Output "Verknuepfung ohne Fenster umgestellt: $($f.Name)"
                }
            } catch { Write-Output "Verknuepfung $($f.Name) nicht umgestellt: $($_.Exception.Message)" }
        }
    }
    exit 0
}

function New-JarvisShortcut($path) {
    $l = $sh.CreateShortcut($path)
    Set-JarvisTarget $l
    $l.Save()
    Write-Output "Angelegt: $path"
}

New-JarvisShortcut (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Jarvis HUD.lnk')
if ($StartMenu) { New-JarvisShortcut (Join-Path ([Environment]::GetFolderPath('Programs')) 'Jarvis HUD.lnk') }
if ($Autostart) {
    $startup = [Environment]::GetFolderPath('Startup')
    Remove-Item (Join-Path $startup 'Jarvis HUD.cmd') -ErrorAction SilentlyContinue  # alter Autostart mit Konsolenfenster
    New-JarvisShortcut (Join-Path $startup 'Jarvis HUD.lnk')
}
