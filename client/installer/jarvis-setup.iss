; Installationsdatei fuer den Jarvis-PC-Client (Windows 10/11, x64 und ARM).
; Gebaut von .github/workflows/pc-installer.yml (Inno Setup 6.7 oder neuer), Ergebnis im Release "pc-client":
;   https://github.com/Kirakodo/Jarvis_AMP/releases/download/pc-client/jarvis-setup.exe
; Die eigentliche Arbeit macht client/install-jarvis.ps1 (holt immer den aktuellen Stand von GitHub).
; Installiert nur ins Benutzerprofil (%USERPROFILE%\.openjarvis), keine Administratorrechte noetig.
;
; Ohne Kommandozeile: install-jarvis.ps1 laeuft unsichtbar (ExecAndLogOutput), Fortschritt und Meldungen
; erscheinen im Installationsfenster. Jarvis selbst startet ueber launcher\jarvis.exe (Windows-Programm).
; Aussehen wie das HUD: dunkles Design, Hintergrund Void #050B14, Bilder aus make_images.py (assets/logo.png).
;
; Nur fuer Tests (CI), ohne Fenster: jarvis-setup.exe /VERYSILENT /SkipServerCheck /NoStart /Source=<Repo-Ordner>

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#if Ver < EncodeVer(6, 3, 0)
  #error Inno Setup 6.3 oder neuer noetig (ExecAndLogOutput)
#endif

[Setup]
AppId={{6E3B1F2A-9C4D-4B7E-A1D2-4A0B5C7E9F31}
AppName=Jarvis
AppVersion={#AppVersion}
AppVerName=Jarvis (PC-Client)
; Herstellerangaben (Datei-Eigenschaften und Einstellungen > Apps)
AppPublisher=devsven.de
AppPublisherURL=https://devsven.de
AppSupportURL=https://devsven.de
AppUpdatesURL=https://github.com/Kirakodo/Jarvis_AMP/releases/tag/pc-client
AppContact=contact@devsven.de
AppCopyright=Copyright (C) 2026 devsven.de
VersionInfoCompany=devsven.de
VersionInfoCopyright=Copyright (C) 2026 devsven.de
VersionInfoDescription=Jarvis Installation (PC-Client)
VersionInfoProductName=Jarvis
VersionInfoProductVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
DefaultDirName={%USERPROFILE}\.openjarvis\launcher
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableReadyPage=no
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=jarvis-setup
SetupIconFile=..\jarvis.ico
UninstallDisplayIcon={app}\jarvis.ico
UninstallDisplayName=Jarvis
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible or arm64
ArchitecturesInstallIn64BitMode=x64compatible or arm64
; Jarvis-Look
WizardImageFile=build\wizard-1x.bmp,build\wizard-2x.bmp
WizardSmallImageFile=build\wizard-small-1x.bmp,build\wizard-small-2x.bmp
WizardImageBackColor=$140B05
#if Ver >= EncodeVer(6, 6, 0)
WizardStyle=modern dark
#else
WizardStyle=modern
#endif
#if Ver >= EncodeVer(6, 7, 0)
WizardBackColor=#050B14
#endif

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "stimme"; Description: "Stimme ""Thorsten"" installieren (offline, ca. 110 MB)"
Name: "autostart"; Description: "Jarvis mit Windows starten"; Flags: unchecked

[Messages]
de.WelcomeLabel1=J.A.R.V.I.S. auf diesem PC
de.WelcomeLabel2=Jarvis bekommt hier Spracherkennung, Stimme und das HUD. Das Gehirn bleibt auf deinem Server.%n%nDu brauchst die Adresse und das HUD-Passwort aus der AMP-Konsole deiner Jarvis-Instanz.%n%nEs öffnet sich keine Kommandozeile: den Fortschritt siehst du hier im Fenster.
de.FinishedHeadingLabel=Jarvis ist bereit
de.FinishedLabelNoIcons=Jarvis ist installiert und startet gleich.%n%nSpäter starten: Verknüpfung "Jarvis HUD" auf dem Desktop oder im Startmenü. Updates kommen automatisch vom Server.
de.FinishedLabel=Jarvis ist installiert und startet gleich.%n%nSpäter starten: Verknüpfung "Jarvis HUD" auf dem Desktop oder im Startmenü. Updates kommen automatisch vom Server.

[Files]
Source: "..\install-jarvis.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\uninstall-jarvis.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\install-shortcuts.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\start-jarvis-remote.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\jarvis.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\jarvis-launcher.cs"; DestDir: "{app}"; Flags: ignoreversion

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\uninstall-jarvis.ps1"" -Unattended"; \
  Flags: runhidden waituntilterminated; RunOnceId: "JarvisEntfernen"

[Code]
const
  { Jarvis-Farben (TColor = $BBGGRR) }
  JCyan = $EED322;
  JText = $FFFDE6;
  JAmber = $47B5FF;
  StepTicks = 20;

var
  ServerPage: TInputQueryWizardPage;
  LastError, SeenFingerprint: String;
  StepNo, StepTicksDone: Integer;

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
  { Ueberschriften in Reactor Cyan wie im HUD }
  WizardForm.PageNameLabel.Font.Color := JCyan;
  WizardForm.WelcomeLabel1.Font.Color := JCyan;
  WizardForm.FinishedHeadingLabel.Font.Color := JCyan;
  WizardForm.FilenameLabel.Font.Color := JText;
end;

function HasConnection: Boolean;
begin
  Result := FileExists(ExpandConstant('{%USERPROFILE}\.openjarvis\remote.json'));
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID <> ServerPage.ID then Exit;
  if (Trim(ServerPage.Values[0]) = '') and not HasConnection then
  begin
    MsgBox('Bitte die Adresse deines Jarvis-Servers eingeben (Zeile "Jarvis ist bereit: https://..." in der AMP-Konsole).', mbError, MB_OK);
    Result := False;
  end
  else if (Trim(ServerPage.Values[0]) <> '') and (Trim(ServerPage.Values[1]) = '') then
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

{ Jede Ausgabezeile von install-jarvis.ps1: "[3/7] Text" = neuer Schritt, "FEHLER: ..." merken,
  "##FINGERPRINT xx" = Fingerabdruck zum Bestaetigen, sonst Detailzeile unter dem Fortschrittsbalken. }
procedure InstallLog(const S: String; const Error, FirstLine: Boolean);
var
  L: String;
  P, Q, N, T: Integer;
begin
  L := Trim(S);
  if (L = '') or Error then Exit;
  Log('install-jarvis: ' + L);
  if Copy(L, 1, 14) = '##FINGERPRINT ' then
  begin
    SeenFingerprint := Trim(Copy(L, 15, Length(L)));
    Exit;
  end;
  if Copy(L, 1, 7) = 'FEHLER:' then
  begin
    LastError := Trim(Copy(L, 8, Length(L)));
    WizardForm.FilenameLabel.Font.Color := JAmber;
    WizardForm.FilenameLabel.Caption := LastError;
    Exit;
  end;
  if Copy(L, 1, 1) = '[' then
  begin
    P := Pos('/', L);
    Q := Pos(']', L);
    if (P > 2) and (Q > P) then
    begin
      N := StrToIntDef(Copy(L, 2, P - 2), 0);
      T := StrToIntDef(Copy(L, P + 1, Q - P - 1), 0);
      if (N > 0) and (T >= N) then
      begin
        StepNo := N;
        StepTicksDone := 0;
        WizardForm.ProgressGauge.Min := 0;
        WizardForm.ProgressGauge.Max := T * StepTicks;
        WizardForm.ProgressGauge.Position := (N - 1) * StepTicks;
        WizardForm.StatusLabel.Caption := 'Schritt ' + IntToStr(N) + ' von ' + IntToStr(T) + ': ' + Trim(Copy(L, Q + 1, Length(L)));
        WizardForm.FilenameLabel.Caption := '';
        Exit;
      end;
    end;
  end;
  if StepNo > 0 then
  begin
    if StepTicksDone < StepTicks - 1 then
    begin
      StepTicksDone := StepTicksDone + 1;
      WizardForm.ProgressGauge.Position := (StepNo - 1) * StepTicks + StepTicksDone;
    end;
    if Copy(L, 1, 10) <> 'Protokoll:' then WizardForm.FilenameLabel.Caption := L;
  end;
end;

{ install-jarvis.ps1 unsichtbar ausfuehren (keine Kommandozeile), Ausgabe geht an InstallLog }
function RunInstaller(Fingerprint: String): Integer;
var
  Params, PwFile: String;
  Code: Integer;
begin
  { -ExecutionPolicy Bypass gilt nur fuer diesen einen Prozess }
  Params := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\install-jarvis.ps1') + '" -Unattended -SetupVersion "{#AppVersion}"';
  if Clean(ServerPage.Values[0]) <> '' then
  begin
    Params := Params + ' -Url "' + Clean(ServerPage.Values[0]) + '"';
    { Passwort ueber eine Datei, damit es nicht in der Befehlszeile steht. Das Skript loescht sie sofort. }
    PwFile := ExpandConstant('{%USERPROFILE}\.openjarvis\setup-pw.tmp');
    SaveStringToFile(PwFile, ServerPage.Values[1], False);
    Params := Params + ' -PasswordFile "' + PwFile + '"';
  end;
  if Fingerprint <> '' then
    Params := Params + ' -Fingerprint "' + Fingerprint + '"';
  if WizardIsTaskSelected('autostart') then Params := Params + ' -Autostart';
  if not WizardIsTaskSelected('stimme') then Params := Params + ' -NoVoice';
  { nur fuer Tests (CI) }
  if ExpandConstant('{param:SkipServerCheck|0}') <> '0' then Params := Params + ' -SkipServerCheck';
  if ExpandConstant('{param:NoStart|0}') <> '0' then Params := Params + ' -NoStart';
  if ExpandConstant('{param:Source|}') <> '' then Params := Params + ' -Source "' + Clean(ExpandConstant('{param:Source|}')) + '"';
  LastError := '';
  SeenFingerprint := '';
  StepNo := 0;
  WizardForm.FilenameLabel.Font.Color := JText;
  WizardForm.StatusLabel.Caption := 'Jarvis wird eingerichtet ...';
  WizardForm.FilenameLabel.Caption := '';
  if not ExecAndLogOutput(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params, ExpandConstant('{app}'),
                          SW_SHOWNORMAL, ewWaitUntilTerminated, Code, @InstallLog) then
  begin
    LastError := SysErrorMessage(Code);
    Code := -1;
  end;
  DeleteFile(ExpandConstant('{%USERPROFILE}\.openjarvis\setup-pw.tmp'));
  Result := Code;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
  Fp: String;
begin
  if CurStep <> ssPostInstall then Exit;
  Fp := Clean(ServerPage.Values[2]);
  Code := RunInstaller(Fp);
  { Server mit eigenem Zertifikat: Fingerabdruck hier im Fenster vergleichen lassen, dann nochmal }
  if (Code = 3) and (SeenFingerprint <> '') then
  begin
    if SuppressibleMsgBox('Dein Server hat ein eigenes Zertifikat. Fingerabdruck:' + #13#10#13#10 + SeenFingerprint + #13#10#13#10 +
              'Vergleiche ihn mit der Zeile "Zertifikat-Fingerabdruck SHA-256" in der AMP-Konsole.' + #13#10 +
              'Stimmt er ueberein?', mbConfirmation, MB_YESNO, IDNO) = IDYES then
      Code := RunInstaller(SeenFingerprint)
    else
      LastError := 'Abgebrochen: Fingerabdruck nicht bestaetigt.';
  end;
  if Code = 0 then
  begin
    WizardForm.ProgressGauge.Position := WizardForm.ProgressGauge.Max;
    WizardForm.StatusLabel.Caption := 'Jarvis ist eingerichtet.';
    WizardForm.FilenameLabel.Caption := '';
  end
  else
  begin
    if LastError = '' then LastError := 'unbekannter Fehler (Code ' + IntToStr(Code) + ')';
    SuppressibleMsgBox('Die Einrichtung ist nicht fertig geworden:' + #13#10 + LastError + #13#10#13#10 +
           'Protokoll: %USERPROFILE%\.openjarvis\launcher\install.log' + #13#10 +
           'Nochmal versuchen: jarvis-setup.exe erneut starten.', mbError, MB_OK, IDOK);
  end;
end;
