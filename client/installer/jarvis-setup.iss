; Installationsdatei fuer den Jarvis-PC-Client (Windows 10/11, x64 und ARM).
; Gebaut von .github/workflows/pc-installer.yml (Inno Setup 6), Ergebnis im Release "pc-client":
;   https://github.com/Kirakodo/Jarvis_AMP/releases/download/pc-client/jarvis-setup.exe
; Die eigentliche Arbeit macht client/install-jarvis.ps1 (holt immer den aktuellen Stand von GitHub).
; Installiert nur ins Benutzerprofil (%USERPROFILE%\.openjarvis), keine Administratorrechte noetig.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6E3B1F2A-9C4D-4B7E-A1D2-4A0B5C7E9F31}
AppName=Jarvis
AppVersion={#AppVersion}
AppVerName=Jarvis (PC-Client)
AppPublisher=devsven.de
DefaultDirName={%USERPROFILE}\.openjarvis\launcher
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=no
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=jarvis-setup
SetupIconFile=..\jarvis.ico
UninstallDisplayIcon={app}\jarvis.ico
UninstallDisplayName=Jarvis
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible or arm64
ArchitecturesInstallIn64BitMode=x64compatible or arm64

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "stimme"; Description: "Stimme ""Thorsten"" installieren (offline, ca. 110 MB)"
Name: "autostart"; Description: "Jarvis mit Windows starten"; Flags: unchecked

[Files]
Source: "..\install-jarvis.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\uninstall-jarvis.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\install-shortcuts.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\start-jarvis-remote.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\jarvis.ico"; DestDir: "{app}"; Flags: ignoreversion

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\uninstall-jarvis.ps1"" -Unattended"; \
  Flags: runhidden waituntilterminated; RunOnceId: "JarvisEntfernen"

[Code]
var
  ServerPage: TInputQueryWizardPage;

procedure InitializeWizard;
begin
  ServerPage := CreateInputQueryPage(wpSelectTasks,
    'Verbindung zu deinem Jarvis-Server',
    'Die Werte stehen in der AMP-Konsole deiner Jarvis-Instanz.',
    'Adresse: Zeile "Jarvis ist bereit: https://...". Passwort: dein HUD-Passwort.' + #13#10 +
    'Fingerabdruck: Zeile "Zertifikat-Fingerabdruck SHA-256" (leer lassen: das Setup zeigt ihn dir zum Vergleichen; ' +
    'bei eigener Domain nicht noetig).' + #13#10 +
    'Alles leer lassen = vorhandene Verbindung dieses PCs behalten.');
  ServerPage.Add('Adresse (z. B. https://jarvis.example.com:8765):', False);
  ServerPage.Add('HUD-Passwort:', True);
  ServerPage.Add('Fingerabdruck (optional):', False);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = ServerPage.ID) and (Trim(ServerPage.Values[0]) <> '') and (Trim(ServerPage.Values[1]) = '') then
  begin
    MsgBox('Bitte auch das HUD-Passwort eingeben.', mbError, MB_OK);
    Result := False;
  end;
end;

function Clean(S: String): String;
begin
  Result := Trim(S);
  StringChangeEx(Result, '"', '', True);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Params, PwFile: String;
  Code: Integer;
begin
  if CurStep <> ssPostInstall then Exit;
  Params := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\install-jarvis.ps1') + '"';
  if Clean(ServerPage.Values[0]) <> '' then
  begin
    Params := Params + ' -Url "' + Clean(ServerPage.Values[0]) + '"';
    { Passwort ueber eine Datei, damit es nicht in der Befehlszeile steht. Das Skript loescht sie sofort. }
    PwFile := ExpandConstant('{%USERPROFILE}\.openjarvis\setup-pw.tmp');
    SaveStringToFile(PwFile, ServerPage.Values[1], False);
    Params := Params + ' -PasswordFile "' + PwFile + '"';
  end;
  if Clean(ServerPage.Values[2]) <> '' then
    Params := Params + ' -Fingerprint "' + Clean(ServerPage.Values[2]) + '"';
  if WizardIsTaskSelected('autostart') then Params := Params + ' -Autostart';
  if not WizardIsTaskSelected('stimme') then Params := Params + ' -NoVoice';
  WizardForm.StatusLabel.Caption := 'Jarvis wird eingerichtet (Fenster mit Fortschritt) ...';
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params, ExpandConstant('{app}'),
              SW_SHOWNORMAL, ewWaitUntilTerminated, Code) or (Code <> 0) then
    MsgBox('Die Einrichtung ist nicht fertig geworden.' + #13#10 +
           'Protokoll: %USERPROFILE%\.openjarvis\launcher\install.log' + #13#10 +
           'Nochmal versuchen: jarvis-setup.exe erneut starten.', mbError, MB_OK);
  DeleteFile(ExpandConstant('{%USERPROFILE}\.openjarvis\setup-pw.tmp'));
end;
