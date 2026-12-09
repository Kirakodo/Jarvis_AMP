@echo off
rem Jarvis: wird von der Windows-Installation (dockur/windows) am Ende einmal ausgefuehrt (aus C:\OEM).
rem Richtet den Jarvis-Agenten ein (Port 8770, nur mit Schluessel) und schaltet Ruhezustand/Sperrbildschirm ab.
mkdir C:\Jarvis 2>nul
mkdir C:\Jarvis\Dateien 2>nul
copy /Y C:\OEM\agent.ps1 C:\Jarvis\agent.ps1
copy /Y C:\OEM\token.txt C:\Jarvis\token.txt
rem Jeder (Welt-SID) darf auf Port 8770 lauschen, sprachunabhaengig
netsh http add urlacl url=http://+:8770/ sddl=D:(A;;GX;;;WD)
netsh advfirewall firewall add rule name="Jarvis-Agent" dir=in action=allow protocol=TCP localport=8770
schtasks /create /tn "JarvisAgent" /sc onlogon /ru Jarvis /it /rl highest /f /tr "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File C:\Jarvis\agent.ps1"
powercfg /change monitor-timeout-ac 0
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\Personalization" /v NoLockScreen /t REG_DWORD /d 1 /f
reg add "HKCU\Control Panel\Desktop" /v ScreenSaveActive /t REG_SZ /d 0 /f
rem Absturzmeldungen nicht als Fenster zeigen (Langzeittests zaehlen sie ueber das Ereignisprotokoll)
reg add "HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting" /v DontShowUI /t REG_DWORD /d 1 /f
exit /b 0
