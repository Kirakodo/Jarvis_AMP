// jarvis.exe: startet den Jarvis-PC-Client (launcher\start-jarvis-remote.ps1) ohne Konsolenfenster.
// Windows-Programm (kein Konsolenprogramm), PowerShell laeuft mit CREATE_NO_WINDOW: es blitzt nie ein
// schwarzes Fenster auf, auch nicht wenn Windows Terminal die Standardkonsole ist.
// Wird bei der Installation bzw. beim ersten Start nach einem Update aus dieser Datei gebaut
// (install-shortcuts.ps1, C#-Compiler von .NET Framework 4, auf jedem Windows 10/11 vorhanden).
// Nur C# 5 verwenden (der eingebaute Compiler kann nichts Neueres).
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;

[assembly: AssemblyTitle("Jarvis")]
[assembly: AssemblyDescription("Jarvis HUD starten")]
[assembly: AssemblyCompany("devsven.de")]
[assembly: AssemblyProduct("Jarvis")]
[assembly: AssemblyCopyright("© 2026 devsven.de")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

static class JarvisStart
{
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int MessageBoxW(IntPtr hWnd, string text, string caption, uint type);

    [STAThread]
    static int Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        // Optional: anderes Skript aus demselben Ordner (z. B. "uninstall-jarvis.ps1"), Standard ist der Starter
        string name = args.Length > 0 && args[0].EndsWith(".ps1", StringComparison.OrdinalIgnoreCase) ? Path.GetFileName(args[0]) : "start-jarvis-remote.ps1";
        string script = Path.Combine(dir, name);
        if (!File.Exists(script))
        {
            MessageBoxW(IntPtr.Zero, "Jarvis ist nicht vollstaendig installiert (" + name + " fehlt).\n\n" +
                        "Bitte jarvis-setup.exe noch einmal ausfuehren.", "Jarvis", 0x10);
            return 2;
        }
        string ps = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
        var psi = new ProcessStartInfo(ps, "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"" + script + "\"");
        psi.UseShellExecute = false;
        psi.CreateNoWindow = true;
        psi.WorkingDirectory = dir;
        try
        {
            Process.Start(psi);
        }
        catch (Exception ex)
        {
            MessageBoxW(IntPtr.Zero, "Jarvis konnte nicht gestartet werden:\n" + ex.Message, "Jarvis", 0x10);
            return 1;
        }
        return 0;
    }
}
