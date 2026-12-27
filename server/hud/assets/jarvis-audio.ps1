# Jarvis: Windows-Audio steuern (Ausgabe-/Eingabegeraete, Lautstaerke, Stumm, Balance, Pegel, App-Lautstaerken).
# Nutzt die Windows Core Audio API (MMDevice, IAudioEndpointVolume, IPolicyConfig, Audio-Sitzungen) per C#.
# Aufruf:  -Serve            Dauerbetrieb: je Zeile ein JSON-Auftrag auf stdin, je Zeile eine JSON-Antwort auf stdout
#          -Op liste [-Arg '{"..."}']   Einmal ausfuehren
# Auftraege (op): liste, standard {id, komm}, lautstaerke {id|art, prozent|delta}, stumm {id|art, an}, balance {id|art, wert -100..100},
#                 kurz (nur Standardgeraete: Prozent und stumm, fuer Tasten mit Stand), medien {umschalten},
#                 app {pid|name, prozent|delta, stumm}, pegel, ducking {wert 0..3}, systemsteuerung {seite}
param([string]$Op = "", [string]$Arg = "{}", [switch]$Serve)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
try { [Console]::InputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

if (-not ("JarvisAudio.Ctl" -as [type])) {
Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

namespace JarvisAudio {
  [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorCo { }
  [ComImport, Guid("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9")] class PolicyConfigCo { }

  [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IMMDeviceEnumerator {
    [PreserveSig] int EnumAudioEndpoints(int dataFlow, int stateMask, out IMMDeviceCollection devices);
    [PreserveSig] int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint);
    [PreserveSig] int GetDevice([MarshalAs(UnmanagedType.LPWStr)] string id, out IMMDevice device);
  }
  [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IMMDeviceCollection {
    [PreserveSig] int GetCount(out int count);
    [PreserveSig] int Item(int index, out IMMDevice device);
  }
  [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IMMDevice {
    [PreserveSig] int Activate(ref Guid iid, int clsCtx, IntPtr activationParams, [MarshalAs(UnmanagedType.IUnknown)] out object iface);
    [PreserveSig] int OpenPropertyStore(int access, out IPropertyStore store);
    [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
    [PreserveSig] int GetState(out int state);
  }
  [StructLayout(LayoutKind.Sequential)] struct PKEY { public Guid fmtid; public int pid; }
  [StructLayout(LayoutKind.Explicit, Size = 24)] struct PROPVARIANT { [FieldOffset(0)] public short vt; [FieldOffset(8)] public IntPtr p; }
  [ComImport, Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPropertyStore {
    [PreserveSig] int GetCount(out int count);
    [PreserveSig] int GetAt(int i, out PKEY key);
    [PreserveSig] int GetValue(ref PKEY key, out PROPVARIANT v);
  }
  [ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAudioEndpointVolume {
    [PreserveSig] int RegisterControlChangeNotify(IntPtr notify);
    [PreserveSig] int UnregisterControlChangeNotify(IntPtr notify);
    [PreserveSig] int GetChannelCount(out uint count);
    [PreserveSig] int SetMasterVolumeLevel(float db, ref Guid ctx);
    [PreserveSig] int SetMasterVolumeLevelScalar(float level, ref Guid ctx);
    [PreserveSig] int GetMasterVolumeLevel(out float db);
    [PreserveSig] int GetMasterVolumeLevelScalar(out float level);
    [PreserveSig] int SetChannelVolumeLevel(uint ch, float db, ref Guid ctx);
    [PreserveSig] int SetChannelVolumeLevelScalar(uint ch, float level, ref Guid ctx);
    [PreserveSig] int GetChannelVolumeLevel(uint ch, out float db);
    [PreserveSig] int GetChannelVolumeLevelScalar(uint ch, out float level);
    [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool mute, ref Guid ctx);
    [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
    [PreserveSig] int GetVolumeStepInfo(out uint step, out uint count);
    [PreserveSig] int VolumeStepUp(ref Guid ctx);
    [PreserveSig] int VolumeStepDown(ref Guid ctx);
    [PreserveSig] int QueryHardwareSupport(out uint mask);
    [PreserveSig] int GetVolumeRange(out float minDb, out float maxDb, out float incDb);
  }
  [ComImport, Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAudioMeterInformation {
    [PreserveSig] int GetPeakValue(out float peak);
  }
  [ComImport, Guid("F8679F50-850A-41CF-9C72-430F290290C8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IPolicyConfig {
    [PreserveSig] int GetMixFormat([MarshalAs(UnmanagedType.LPWStr)] string id, IntPtr fmt);
    [PreserveSig] int GetDeviceFormat([MarshalAs(UnmanagedType.LPWStr)] string id, int def, IntPtr fmt);
    [PreserveSig] int ResetDeviceFormat([MarshalAs(UnmanagedType.LPWStr)] string id);
    [PreserveSig] int SetDeviceFormat([MarshalAs(UnmanagedType.LPWStr)] string id, IntPtr a, IntPtr b);
    [PreserveSig] int GetProcessingPeriod([MarshalAs(UnmanagedType.LPWStr)] string id, int def, IntPtr a, IntPtr b);
    [PreserveSig] int SetProcessingPeriod([MarshalAs(UnmanagedType.LPWStr)] string id, IntPtr a);
    [PreserveSig] int GetShareMode([MarshalAs(UnmanagedType.LPWStr)] string id, IntPtr a);
    [PreserveSig] int SetShareMode([MarshalAs(UnmanagedType.LPWStr)] string id, IntPtr a);
    [PreserveSig] int GetPropertyValue([MarshalAs(UnmanagedType.LPWStr)] string id, int store, IntPtr key, IntPtr v);
    [PreserveSig] int SetPropertyValue([MarshalAs(UnmanagedType.LPWStr)] string id, int store, IntPtr key, IntPtr v);
    [PreserveSig] int SetDefaultEndpoint([MarshalAs(UnmanagedType.LPWStr)] string id, int role);
    [PreserveSig] int SetEndpointVisibility([MarshalAs(UnmanagedType.LPWStr)] string id, int visible);
  }
  [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAudioSessionManager2 {
    [PreserveSig] int GetAudioSessionControl(IntPtr guid, int flags, out IntPtr ctl);
    [PreserveSig] int GetSimpleAudioVolume(IntPtr guid, int flags, out IntPtr vol);
    [PreserveSig] int GetSessionEnumerator(out IAudioSessionEnumerator e);
  }
  [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAudioSessionEnumerator {
    [PreserveSig] int GetCount(out int count);
    [PreserveSig] int GetSession(int i, out IAudioSessionControl2 s);
  }
  [ComImport, Guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IAudioSessionControl2 {
    [PreserveSig] int GetState(out int state);
    [PreserveSig] int GetDisplayName([MarshalAs(UnmanagedType.LPWStr)] out string name);
    [PreserveSig] int SetDisplayName([MarshalAs(UnmanagedType.LPWStr)] string name, ref Guid ctx);
    [PreserveSig] int GetIconPath([MarshalAs(UnmanagedType.LPWStr)] out string path);
    [PreserveSig] int SetIconPath([MarshalAs(UnmanagedType.LPWStr)] string path, ref Guid ctx);
    [PreserveSig] int GetGroupingParam(out Guid g);
    [PreserveSig] int SetGroupingParam(ref Guid g, ref Guid ctx);
    [PreserveSig] int RegisterAudioSessionNotification(IntPtr n);
    [PreserveSig] int UnregisterAudioSessionNotification(IntPtr n);
    [PreserveSig] int GetSessionIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string id);
    [PreserveSig] int GetSessionInstanceIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string id);
    [PreserveSig] int GetProcessId(out uint pid);
    [PreserveSig] int IsSystemSoundsSession();
  }
  [ComImport, Guid("87CE5498-68D6-44E5-9215-6F5E7C5D0A6B"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface ISimpleAudioVolume {
    [PreserveSig] int SetMasterVolume(float level, ref Guid ctx);
    [PreserveSig] int GetMasterVolume(out float level);
    [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool mute, ref Guid ctx);
    [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
  }

  public class Geraet {
    public string id; public string name; public string art; public bool standard; public bool standard_komm;
    public int lautstaerke; public bool stumm; public int kanaele; public int balance; public double pegel;
  }
  public class AppTon { public int pid; public string name; public int lautstaerke; public bool stumm; public double pegel; public bool aktiv; }

  public static class Ctl {
    static Guid IID_EPV = new Guid("5CDF2C82-841E-4546-9722-0CF74078229A");
    static Guid IID_METER = new Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064");
    static Guid IID_SM2 = new Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F");
    static Guid PK_NAME = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0");   // PKEY_Device_FriendlyName, pid 14
    const int CLSCTX_ALL = 23;

    static IMMDeviceEnumerator En() { return (IMMDeviceEnumerator)new MMDeviceEnumeratorCo(); }
    static void Chk(int hr, string was) { if (hr != 0) throw new Exception(was + " (0x" + hr.ToString("X8") + ")"); }

    static string Id(IMMDevice d) { string s; Chk(d.GetId(out s), "GetId"); return s; }
    static string Name(IMMDevice d) {
      try {
        IPropertyStore ps; if (d.OpenPropertyStore(0, out ps) != 0) return "";
        PKEY k = new PKEY(); k.fmtid = PK_NAME; k.pid = 14; PROPVARIANT v;
        if (ps.GetValue(ref k, out v) != 0 || v.vt != 31 || v.p == IntPtr.Zero) return "";
        return Marshal.PtrToStringUni(v.p);
      } catch { return ""; }
    }
    static T Act<T>(IMMDevice d, Guid iid) { object o; Chk(d.Activate(ref iid, CLSCTX_ALL, IntPtr.Zero, out o), "Activate"); return (T)o; }
    static string DefId(int flow, int role) {
      try { IMMDevice d; if (En().GetDefaultAudioEndpoint(flow, role, out d) != 0) return ""; return Id(d); } catch { return ""; }
    }
    static int Flow(string art) { return art == "eingabe" ? 1 : 0; }

    public static List<Geraet> Liste(string art) {
      var res = new List<Geraet>(); int flow = Flow(art);
      string def = DefId(flow, 1), komm = DefId(flow, 2);
      IMMDeviceCollection c; Chk(En().EnumAudioEndpoints(flow, 1, out c), "EnumAudioEndpoints");
      int n; c.GetCount(out n);
      for (int i = 0; i < n; i++) {
        IMMDevice d; if (c.Item(i, out d) != 0) continue;
        var g = new Geraet(); g.id = Id(d); g.name = Name(d); g.art = art; g.standard = g.id == def; g.standard_komm = g.id == komm;
        try {
          var v = Act<IAudioEndpointVolume>(d, IID_EPV); float lv; bool m; uint ch;
          v.GetMasterVolumeLevelScalar(out lv); v.GetMute(out m); v.GetChannelCount(out ch);
          g.lautstaerke = (int)Math.Round(lv * 100); g.stumm = m; g.kanaele = (int)ch; g.balance = Bal(v, ch);
        } catch { }
        try { var me = Act<IAudioMeterInformation>(d, IID_METER); float p; me.GetPeakValue(out p); g.pegel = Math.Round(p, 3); } catch { }
        res.Add(g);
      }
      return res;
    }
    static int Bal(IAudioEndpointVolume v, uint ch) {
      if (ch != 2) return 0;
      float l, r; v.GetChannelVolumeLevelScalar(0, out l); v.GetChannelVolumeLevelScalar(1, out r);
      if (Math.Abs(l - r) < 0.005) return 0;
      return l > r ? -(int)Math.Round((1 - r / Math.Max(l, 0.0001f)) * 100) : (int)Math.Round((1 - l / Math.Max(r, 0.0001f)) * 100);
    }
    static IMMDevice Dev(string id, string art) {
      IMMDevice d;
      if (!string.IsNullOrEmpty(id)) { Chk(En().GetDevice(id, out d), "Geraet nicht gefunden"); return d; }
      Chk(En().GetDefaultAudioEndpoint(Flow(art), 1, out d), art == "eingabe" ? "Kein Mikrofon gefunden" : "Kein Lautsprecher gefunden");
      return d;
    }
    public static void Standard(string id, bool auchKomm) {
      var pc = (IPolicyConfig)new PolicyConfigCo();
      Chk(pc.SetDefaultEndpoint(id, 0), "Standard (Konsole)");
      Chk(pc.SetDefaultEndpoint(id, 1), "Standard (Multimedia)");
      if (auchKomm) Chk(pc.SetDefaultEndpoint(id, 2), "Standard (Kommunikation)");
    }
    public static int Lautstaerke(string id, string art, double prozent, double delta, bool rel) {
      var v = Act<IAudioEndpointVolume>(Dev(id, art), IID_EPV); var g = Guid.Empty; float cur; v.GetMasterVolumeLevelScalar(out cur);
      double neu = rel ? cur * 100 + delta : prozent; neu = Math.Max(0, Math.Min(100, neu));
      Chk(v.SetMasterVolumeLevelScalar((float)(neu / 100.0), ref g), "Lautstaerke");
      if (neu > 0) { bool m; v.GetMute(out m); if (m && rel && delta > 0) v.SetMute(false, ref g); }
      return (int)Math.Round(neu);
    }
    public static bool Stumm(string id, string art, int an) {   // an: 1 an, 0 aus, -1 umschalten
      var v = Act<IAudioEndpointVolume>(Dev(id, art), IID_EPV); var g = Guid.Empty; bool m; v.GetMute(out m);
      bool neu = an < 0 ? !m : an == 1; Chk(v.SetMute(neu, ref g), "Stumm"); return neu;
    }
    public static int Balance(string id, string art, int wert) {
      var v = Act<IAudioEndpointVolume>(Dev(id, art), IID_EPV); var g = Guid.Empty; uint ch; v.GetChannelCount(out ch);
      if (ch != 2) throw new Exception("Balance geht nur bei Stereo-Geraeten (2 Kanaele), dieses hat " + ch);
      wert = Math.Max(-100, Math.Min(100, wert)); float l = 1f, r = 1f;
      if (wert < 0) r = 1f - (-wert) / 100f; else if (wert > 0) l = 1f - wert / 100f;
      float master; v.GetMasterVolumeLevelScalar(out master);
      Chk(v.SetChannelVolumeLevelScalar(0, l, ref g), "Balance links"); Chk(v.SetChannelVolumeLevelScalar(1, r, ref g), "Balance rechts");
      v.SetMasterVolumeLevelScalar(master, ref g);
      return wert;
    }
    static object[] KurzEins(string art) {   // Prozent, stumm; kein Geraet: null
      try { var v = Act<IAudioEndpointVolume>(Dev("", art), IID_EPV); float lv; bool m; v.GetMasterVolumeLevelScalar(out lv); v.GetMute(out m);
        return new object[] { (int)Math.Round(lv * 100), m }; } catch { return null; }
    }
    public static object[][] Kurz() { return new object[][] { KurzEins("ausgabe"), KurzEins("eingabe") }; }
    public static double[] Pegel() {
      double o = 0, i = 0;
      try { var me = Act<IAudioMeterInformation>(Dev("", "ausgabe"), IID_METER); float p; me.GetPeakValue(out p); o = p; } catch { }
      try { var me = Act<IAudioMeterInformation>(Dev("", "eingabe"), IID_METER); float p; me.GetPeakValue(out p); i = p; } catch { }
      return new double[] { Math.Round(o, 3), Math.Round(i, 3) };
    }
    static IEnumerable<IAudioSessionControl2> Sitzungen() {
      var sm = Act<IAudioSessionManager2>(Dev("", "ausgabe"), IID_SM2); IAudioSessionEnumerator e;
      Chk(sm.GetSessionEnumerator(out e), "Sitzungen"); int n; e.GetCount(out n);
      for (int i = 0; i < n; i++) { IAudioSessionControl2 s; if (e.GetSession(i, out s) == 0 && s != null) yield return s; }
    }
    static string ProzName(uint pid, IAudioSessionControl2 s) {
      if (s.IsSystemSoundsSession() == 0) return "Systemklaenge";
      try {
        var p = System.Diagnostics.Process.GetProcessById((int)pid);
        try { var t = p.MainModule.FileVersionInfo.FileDescription; if (!string.IsNullOrEmpty(t)) return t; } catch { }
        return p.ProcessName;
      } catch { }
      string dn; s.GetDisplayName(out dn); return string.IsNullOrEmpty(dn) ? ("PID " + pid) : dn;
    }
    public static List<AppTon> Apps() {
      var res = new List<AppTon>(); var seen = new HashSet<string>();
      foreach (var s in Sitzungen()) {
        try {
          uint pid; s.GetProcessId(out pid); int st; s.GetState(out st);
          if (st == 2) continue;   // abgelaufen
          var a = new AppTon(); a.pid = (int)pid; a.name = ProzName(pid, s); a.aktiv = st == 1;
          var v = (ISimpleAudioVolume)s; float lv; bool m; v.GetMasterVolume(out lv); v.GetMute(out m);
          a.lautstaerke = (int)Math.Round(lv * 100); a.stumm = m;
          try { var me = (IAudioMeterInformation)s; float p; me.GetPeakValue(out p); a.pegel = Math.Round(p, 3); } catch { }
          if (seen.Add(a.pid + "|" + a.name)) res.Add(a);
        } catch { }
      }
      return res;
    }
    public static List<AppTon> AppSetzen(int pid, string name, double prozent, double delta, int stumm) {
      var res = new List<AppTon>(); var g = Guid.Empty; name = (name ?? "").ToLowerInvariant();
      foreach (var s in Sitzungen()) {
        try {
          uint p; s.GetProcessId(out p); string nm = ProzName(p, s);
          bool hit = pid > 0 ? p == pid : (name.Length > 0 && (nm.ToLowerInvariant().Contains(name) || ProcName(p).Contains(name)));
          if (!hit) continue;
          var v = (ISimpleAudioVolume)s;
          if (!double.IsNaN(prozent) || !double.IsNaN(delta)) {
            float cur; v.GetMasterVolume(out cur);
            double neu = !double.IsNaN(prozent) ? prozent : cur * 100 + delta; neu = Math.Max(0, Math.Min(100, neu));
            v.SetMasterVolume((float)(neu / 100.0), ref g);
          }
          if (stumm >= 0) v.SetMute(stumm == 1, ref g);
          float lv; bool m; v.GetMasterVolume(out lv); v.GetMute(out m);
          var a = new AppTon(); a.pid = (int)p; a.name = nm; a.lautstaerke = (int)Math.Round(lv * 100); a.stumm = m; res.Add(a);
        } catch { }
      }
      return res;
    }
    static string ProcName(uint pid) { try { return System.Diagnostics.Process.GetProcessById((int)pid).ProcessName.ToLowerInvariant(); } catch { return ""; } }
  }
}
"@
}

function Get-A($a, $k, $d = $null) { if ($null -ne $a -and $a.PSObject.Properties.Name -contains $k -and $null -ne $a.$k) { return $a.$k } return $d }
function Num($v) { if ($null -eq $v -or "$v" -eq "") { return [double]::NaN } return [double]$v }
function AnWert($v) { if ($null -eq $v) { return -1 } if ($v -is [bool]) { if ($v) { return 1 } else { return 0 } } if ("$v" -match '^(1|true|an|ja)$') { return 1 } return 0 }

function Ducking {
  $p = "HKCU:\Software\Microsoft\Multimedia\Audio"
  try { return [int](Get-ItemProperty -Path $p -Name UserDuckingPreference -ErrorAction Stop).UserDuckingPreference } catch { return 1 }
}

# Was laeuft gerade (Spotify, Browser ...)? Windows-Mediensteuerung, nur Windows PowerShell 5.1
function Medien([bool]$umschalten) {
  if (-not $script:Medienverwaltung) {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $typ = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
    $m = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
    $t = $m.MakeGenericMethod($typ).Invoke($null, @($typ::RequestAsync()))
    if (-not $t.Wait(4000)) { throw "Mediensteuerung antwortet nicht" }
    $script:Medienverwaltung = $t.Result
  }
  $s = $script:Medienverwaltung.GetCurrentSession()
  if ($null -eq $s) { return @{ da = $false; spielt = $false } }
  if ($umschalten) { [void]$s.TryTogglePlayPauseAsync() }
  return @{ da = $true; spielt = ("$($s.GetPlaybackInfo().PlaybackStatus)" -eq "Playing"); programm = "$($s.SourceAppUserModelId)" }
}

function Do-Op([string]$op, $a) {
  switch ($op) {
    "liste" {
      return @{ ausgabe = @([JarvisAudio.Ctl]::Liste("ausgabe")); eingabe = @([JarvisAudio.Ctl]::Liste("eingabe")); apps = @([JarvisAudio.Ctl]::Apps()); ducking = (Ducking) }
    }
    "standard" {
      $id = [string](Get-A $a "id" ""); if (-not $id) { throw "id fehlt" }
      [JarvisAudio.Ctl]::Standard($id, [bool](Get-A $a "komm" $true)); return @{ ok = $true }
    }
    "lautstaerke" {
      $d = Num (Get-A $a "delta"); $rel = -not [double]::IsNaN($d)
      $v = [JarvisAudio.Ctl]::Lautstaerke([string](Get-A $a "id" ""), [string](Get-A $a "art" "ausgabe"), (Num (Get-A $a "prozent" 50)), $(if ($rel) { $d } else { 0 }), $rel)
      return @{ ok = $true; lautstaerke = $v }
    }
    "stumm" { return @{ ok = $true; stumm = [JarvisAudio.Ctl]::Stumm([string](Get-A $a "id" ""), [string](Get-A $a "art" "ausgabe"), (AnWert (Get-A $a "an"))) } }
    "balance" { return @{ ok = $true; balance = [JarvisAudio.Ctl]::Balance([string](Get-A $a "id" ""), [string](Get-A $a "art" "ausgabe"), [int](Get-A $a "wert" 0)) } }
    "app" {
      $r = @([JarvisAudio.Ctl]::AppSetzen([int](Get-A $a "pid" 0), [string](Get-A $a "name" ""), (Num (Get-A $a "prozent")), (Num (Get-A $a "delta")), $(if ($null -eq (Get-A $a "stumm")) { -1 } else { AnWert (Get-A $a "stumm") })))
      if (-not $r.Count) { throw "Kein Programm mit Ton gefunden: $(Get-A $a 'name' (Get-A $a 'pid'))" }
      return @{ ok = $true; apps = $r }
    }
    "kurz" {
      $k = [JarvisAudio.Ctl]::Kurz(); $r = @{}
      foreach ($i in 0, 1) { if ($k[$i]) { $r[@("ausgabe", "eingabe")[$i]] = @{ lautstaerke = $k[$i][0]; stumm = $k[$i][1] } } }
      return $r
    }
    "medien" { return (Medien ([bool](Get-A $a "umschalten" $false))) }
    "pegel" { $p = [JarvisAudio.Ctl]::Pegel(); return @{ ausgabe = $p[0]; eingabe = $p[1] } }
    "ducking" {
      $w = [int](Get-A $a "wert" 1); if ($w -lt 0 -or $w -gt 3) { throw "wert 0..3" }
      $p = "HKCU:\Software\Microsoft\Multimedia\Audio"; if (-not (Test-Path $p)) { New-Item -Path $p -Force | Out-Null }
      Set-ItemProperty -Path $p -Name UserDuckingPreference -Value $w -Type DWord; return @{ ok = $true; ducking = $w }
    }
    "systemsteuerung" {
      $s = [string](Get-A $a "seite" "sound")
      if ($s -eq "mixer") { Start-Process "ms-settings:apps-volume" } elseif ($s -eq "klassisch") { Start-Process "control.exe" "mmsys.cpl" } else { Start-Process "ms-settings:sound" }
      return @{ ok = $true }
    }
    default { throw "Unbekannte Audio-Aktion: $op" }
  }
}

function Run-One([string]$op, $a) {
  try { $r = Do-Op $op $a } catch { $r = @{ fehler = ($_.Exception.Message -replace "^Exception calling .*?: ", "").Trim('"') } }
  return ($r | ConvertTo-Json -Depth 6 -Compress)
}

if ($Serve) {
  $in = [Console]::In
  while ($true) {
    $line = $in.ReadLine()
    if ($null -eq $line) { break }
    if (-not $line.Trim()) { continue }
    try { $j = $line | ConvertFrom-Json } catch { [Console]::Out.WriteLine('{"fehler":"kein JSON"}'); [Console]::Out.Flush(); continue }
    $out = Run-One ([string]$j.op) $j.args
    [Console]::Out.WriteLine(($out -replace "`r?`n", " ")); [Console]::Out.Flush()
  }
} else {
  $a = $null; try { $a = $Arg | ConvertFrom-Json } catch { }
  Run-One $Op $a
}
