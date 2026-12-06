# Jarvis Mini-Modus (nur Windows-PC)
# Versteckt das HUD-Fenster und zeigt Jarvis als kleinen Kreis unten rechts ueber der Taskleiste.
# Der Kreis ist verschiebbar (ziehen), ein Klick holt das HUD zurueck, Rechtsklick zeigt ein Menue.
# Er leuchtet je nach Zustand (hoert zu, denkt nach, spricht) und zeigt Antworten kurz als Sprechblase.
#
# Gestartet vom HUD-Server (Knopf "Mini-Modus" im HUD). Mit -Restore (vom Starter) wird das HUD wieder gezeigt.
param([switch]$Restore)
$ErrorActionPreference = 'Stop'

$hudDir     = Split-Path $PSScriptRoot -Parent          # ...\.openjarvis\hud
$hudProfile = Join-Path $hudDir 'edge-profile'
$hudUrl     = 'http://127.0.0.1:8765/'
$edgePids = @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*$hudProfile*" } | ForEach-Object { [int]$_.ProcessId })

$code = @'
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace JarvisMini {

static class Native {
    public delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr lParam);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(IntPtr hWnd, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int cmd);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}

public static class Hud {
    public static string Url = "http://127.0.0.1:8765/";
    public static string Dir = ".";
    static string HiddenFile { get { return Path.Combine(Dir, "mini-hidden.txt"); } }

    static string Text(IntPtr h, bool cls) {
        StringBuilder sb = new StringBuilder(256);
        if (cls) Native.GetClassName(h, sb, 256); else Native.GetWindowText(h, sb, 256);
        return sb.ToString();
    }
    static bool IsHudClass(IntPtr h) { return Native.IsWindow(h) && Text(h, true) == "Chrome_WidgetWin_1"; }

    // HUD-Fenster: Fenster der Edge-Prozesse mit dem HUD-Profil (Starter), sonst Edge-App-Fenster mit dem HUD-Titel
    public static List<IntPtr> Find(int[] pids, bool visibleOnly) {
        HashSet<uint> set = new HashSet<uint>();
        foreach (int p in pids) set.Add((uint)p);
        List<IntPtr> byPid = new List<IntPtr>(), byTitle = new List<IntPtr>();
        Native.EnumWindows(delegate (IntPtr h, IntPtr l) {
            if (visibleOnly && !Native.IsWindowVisible(h)) return true;
            if (!IsHudClass(h)) return true;
            string title = Text(h, false);
            if (title.Length == 0) return true;
            uint pid; Native.GetWindowThreadProcessId(h, out pid);
            if (set.Contains(pid)) byPid.Add(h);
            else if (title == "J.A.R.V.I.S") byTitle.Add(h);
            return true;
        }, IntPtr.Zero);
        return byPid.Count > 0 ? byPid : byTitle;
    }

    public static List<IntPtr> HideAll(int[] pids) {
        List<IntPtr> list = Find(pids, true);
        StringBuilder sb = new StringBuilder();
        foreach (IntPtr h in list) { Native.ShowWindow(h, 0); sb.AppendLine(h.ToInt64().ToString()); }   // SW_HIDE
        try { File.WriteAllText(HiddenFile, sb.ToString()); } catch { }
        return list;
    }

    public static List<IntPtr> Saved() {
        List<IntPtr> list = new List<IntPtr>();
        try {
            foreach (string line in File.ReadAllLines(HiddenFile)) {
                long v; if (long.TryParse(line.Trim(), out v)) list.Add(new IntPtr(v));
            }
        } catch { }
        return list;
    }

    public static int ShowAll(List<IntPtr> hidden, int[] pids) {
        int n = 0;
        foreach (IntPtr h in hidden) {
            if (!IsHudClass(h)) continue;
            Native.ShowWindow(h, 5);                                  // SW_SHOW
            if (Native.IsIconic(h)) Native.ShowWindow(h, 9);          // SW_RESTORE
            Native.SetForegroundWindow(h); n++;
        }
        try { File.Delete(HiddenFile); } catch { }
        if (n == 0) foreach (IntPtr h in Find(pids, true)) {
            if (Native.IsIconic(h)) Native.ShowWindow(h, 9);
            Native.SetForegroundWindow(h); n++;
        }
        return n;
    }

    public static string Http(string method, string path, string body) {
        HttpWebRequest r = (HttpWebRequest)WebRequest.Create(Url + path);
        r.Method = method; r.Timeout = 2000; r.ReadWriteTimeout = 2000; r.Proxy = null;
        r.Headers["X-Jarvis-Device"] = "mini-bubble";
        if (body != null) {
            byte[] b = Encoding.UTF8.GetBytes(body);
            r.ContentType = "application/json"; r.ContentLength = b.Length;
            using (Stream s = r.GetRequestStream()) s.Write(b, 0, b.Length);
        }
        using (WebResponse resp = r.GetResponse())
        using (StreamReader rd = new StreamReader(resp.GetResponseStream(), Encoding.UTF8)) return rd.ReadToEnd();
    }

    public static void SetOff() { try { Http("POST", "local/mini", "{\"on\": false}"); } catch { } }

    // Vom Starter: Mini-Modus beenden und HUD zeigen. Rueckgabe = Anzahl gezeigter HUD-Fenster.
    public static int Restore(int[] pids) {
        SetOff();
        Thread.Sleep(1200);   // laufender Kreis holt das HUD selbst zurueck
        return ShowAll(Saved(), pids);
    }
}

class DarkMenu : ToolStripProfessionalRenderer {
    protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e) {
        Color c = e.Item.Selected ? Color.FromArgb(18, 64, 92) : Color.FromArgb(11, 34, 56);
        using (SolidBrush b = new SolidBrush(c)) e.Graphics.FillRectangle(b, new Rectangle(Point.Empty, e.Item.Size));
    }
    protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e) {
        using (Pen p = new Pen(Color.FromArgb(34, 211, 238))) e.Graphics.DrawRectangle(p, 0, 0, e.AffectedBounds.Width - 1, e.AffectedBounds.Height - 1);
    }
    protected override void OnRenderSeparator(ToolStripSeparatorRenderEventArgs e) {
        using (Pen p = new Pen(Color.FromArgb(60, 34, 211, 238))) e.Graphics.DrawLine(p, 6, e.Item.Height / 2, e.Item.Width - 6, e.Item.Height / 2);
    }
}

// Sprechblase neben dem Kreis (stiehlt keinen Fokus)
class Balloon : Form {
    string text = "";
    float scale;
    System.Windows.Forms.Timer hide = new System.Windows.Forms.Timer();
    public Balloon(float scale) {
        this.scale = scale;
        FormBorderStyle = FormBorderStyle.None; ShowInTaskbar = false; TopMost = true;
        StartPosition = FormStartPosition.Manual; BackColor = Color.FromArgb(11, 34, 56);
        Font = new Font("Segoe UI", 10f); DoubleBuffered = true; Cursor = Cursors.Hand;
        hide.Tick += delegate { hide.Stop(); Hide(); };
        Click += delegate { hide.Stop(); Hide(); };
    }
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams {
        get { CreateParams cp = base.CreateParams; cp.ExStyle |= 0x80 | 0x08000000; return cp; }   // TOOLWINDOW | NOACTIVATE
    }
    public void Say(string t, Rectangle bubble) {
        t = (t ?? "").Trim();
        if (t.Length == 0) return;
        if (t.Length > 260) t = t.Substring(0, 257).TrimEnd() + "...";
        text = t;
        int pad = (int)(12 * scale), maxW = (int)(300 * scale);
        Size sz;
        using (Graphics g = CreateGraphics())
            sz = TextRenderer.MeasureText(g, text, Font, new Size(maxW - 2 * pad, 2000), TextFormatFlags.WordBreak);
        int w = Math.Min(maxW, sz.Width + 2 * pad), h = sz.Height + 2 * pad;
        Rectangle wa = Screen.FromRectangle(bubble).WorkingArea;
        int gap = (int)(8 * scale);
        int x = bubble.Left - w - gap;
        if (x < wa.Left) x = bubble.Right + gap;
        int y = Math.Max(wa.Top, Math.Min(bubble.Bottom - h, wa.Bottom - h));
        Bounds = new Rectangle(x, y, w, h);
        using (GraphicsPath p = Round(new Rectangle(0, 0, w, h), (int)(10 * scale))) Region = new Region(p);
        Invalidate();
        if (!Visible) Show();
        Native.SetWindowPos(Handle, new IntPtr(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010);
        hide.Stop(); hide.Interval = Math.Min(20000, Math.Max(6000, text.Length * 70)); hide.Start();
    }
    static GraphicsPath Round(Rectangle r, int rad) {
        GraphicsPath p = new GraphicsPath(); int d = rad * 2;
        p.AddArc(r.Left, r.Top, d, d, 180, 90); p.AddArc(r.Right - d, r.Top, d, d, 270, 90);
        p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90); p.AddArc(r.Left, r.Bottom - d, d, d, 90, 90);
        p.CloseFigure(); return p;
    }
    protected override void OnPaint(PaintEventArgs e) {
        Graphics g = e.Graphics; g.SmoothingMode = SmoothingMode.AntiAlias;
        int pad = (int)(12 * scale);
        using (GraphicsPath p = Round(new Rectangle(0, 0, Width - 1, Height - 1), (int)(10 * scale)))
        using (Pen pen = new Pen(Color.FromArgb(34, 211, 238), Math.Max(1f, scale))) g.DrawPath(pen, p);
        TextRenderer.DrawText(g, text, Font, new Rectangle(pad, pad, Width - 2 * pad, Height - 2 * pad),
            Color.FromArgb(230, 253, 255), TextFormatFlags.WordBreak);
    }
}

public class Bubble : Form {
    int[] pids; string posFile;
    List<IntPtr> hidden = new List<IntPtr>();
    float scale = 1f; int D;
    float angle = 0f; DateTime t0 = DateTime.Now;
    volatile string core = ""; volatile bool online = true; volatile bool seenOn = false;
    long seq = -1;
    bool down = false, dragging = false, hover = false, leaving = false;
    Point downScreen, downLoc;
    System.Windows.Forms.Timer anim = new System.Windows.Forms.Timer(), watch = new System.Windows.Forms.Timer();
    Balloon balloon;
    ToolTip tip = new ToolTip();

    public Bubble(int[] pids, string posFile) {
        this.pids = pids; this.posFile = posFile;
        using (Graphics g = CreateGraphics()) scale = g.DpiX / 96f;
        D = (int)(88 * scale);
        FormBorderStyle = FormBorderStyle.None; ShowInTaskbar = false; TopMost = true;
        StartPosition = FormStartPosition.Manual; BackColor = Color.FromArgb(5, 11, 20);
        DoubleBuffered = true; Cursor = Cursors.Hand; Text = "Jarvis";
        ClientSize = new Size(D, D);
        using (GraphicsPath p = new GraphicsPath()) { p.AddEllipse(0, 0, D, D); Region = new Region(p); }
        Location = LoadPos();
        balloon = new Balloon(scale);
        tip.SetToolTip(this, "Jarvis: klicken zum \u00d6ffnen, ziehen zum Verschieben, Rechtsklick f\u00fcr Men\u00fc");

        ContextMenuStrip m = new ContextMenuStrip();
        m.Renderer = new DarkMenu(); m.ShowImageMargin = false;
        m.ForeColor = Color.FromArgb(230, 253, 255); m.Font = new Font("Segoe UI", 10f);
        m.Items.Add("Jarvis \u00f6ffnen", null, delegate { OpenHud(); });
        m.Items.Add("Zur\u00fcck in die Ecke", null, delegate { Location = DefaultPos(); SavePos(); });
        m.Items.Add(new ToolStripSeparator());
        m.Items.Add("Jarvis beenden", null, delegate { Quit(); });
        ContextMenuStrip = m;

        anim.Interval = 33; anim.Tick += delegate { Step(); }; anim.Start();
        watch.Interval = 2000; watch.Tick += delegate { Watch(); }; watch.Start();
        Thread th = new Thread(Poll); th.IsBackground = true; th.Start();
    }

    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams {
        get { CreateParams cp = base.CreateParams; cp.ExStyle |= 0x80; return cp; }   // TOOLWINDOW: nicht in Alt+Tab
    }
    protected override void OnShown(EventArgs e) {
        base.OnShown(e);
        hidden = Hud.HideAll(pids);
    }

    // ---------- Position ----------
    Point DefaultPos() {
        Rectangle wa = Screen.PrimaryScreen.WorkingArea; int m = (int)(20 * scale);
        return new Point(wa.Right - D - m, wa.Bottom - D - m);
    }
    Point Clamp(Point p) {
        Rectangle wa = Screen.FromPoint(new Point(p.X + D / 2, p.Y + D / 2)).WorkingArea;
        return new Point(Math.Max(wa.Left, Math.Min(p.X, wa.Right - D)), Math.Max(wa.Top, Math.Min(p.Y, wa.Bottom - D)));
    }
    Point LoadPos() {
        try {
            Dictionary<string, object> j = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(File.ReadAllText(posFile));
            Point p = new Point(Convert.ToInt32(j["x"]), Convert.ToInt32(j["y"]));
            foreach (Screen s in Screen.AllScreens)
                if (s.WorkingArea.Contains(new Point(p.X + D / 2, p.Y + D / 2))) return Clamp(p);
        } catch { }
        return DefaultPos();
    }
    void SavePos() {
        try { File.WriteAllText(posFile, "{\"x\": " + Left + ", \"y\": " + Top + "}"); } catch { }
    }

    // ---------- Maus ----------
    protected override void OnMouseEnter(EventArgs e) { hover = true; base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { hover = false; base.OnMouseLeave(e); }
    protected override void OnMouseDown(MouseEventArgs e) {
        if (e.Button == MouseButtons.Left) { down = true; dragging = false; downScreen = Cursor.Position; downLoc = Location; }
        base.OnMouseDown(e);
    }
    protected override void OnMouseMove(MouseEventArgs e) {
        if (down) {
            Point c = Cursor.Position; int dx = c.X - downScreen.X, dy = c.Y - downScreen.Y;
            if (!dragging && Math.Abs(dx) + Math.Abs(dy) > 5 * scale) { dragging = true; balloon.Hide(); }
            if (dragging) Location = new Point(downLoc.X + dx, downLoc.Y + dy);
        }
        base.OnMouseMove(e);
    }
    protected override void OnMouseUp(MouseEventArgs e) {
        if (e.Button == MouseButtons.Left && down) {
            down = false;
            if (dragging) { Location = Clamp(Location); SavePos(); }
            else OpenHud();
        }
        base.OnMouseUp(e);
    }

    // ---------- HUD zurueck / beenden ----------
    void OpenHud() {
        if (leaving) return; leaving = true;
        anim.Stop(); watch.Stop(); balloon.Hide(); Hide();
        Hud.ShowAll(hidden, pids);
        ThreadPool.QueueUserWorkItem(delegate { Hud.SetOff(); });
        Thread.Sleep(150);
        Application.Exit();
    }
    void Quit() {
        if (leaving) return; leaving = true;
        Hud.SetOff();
        foreach (IntPtr h in hidden) if (Native.IsWindow(h)) Native.PostMessage(h, 0x0010, IntPtr.Zero, IntPtr.Zero);   // WM_CLOSE
        try { File.Delete(Path.Combine(Hud.Dir, "mini-hidden.txt")); } catch { }
        Application.Exit();
    }
    void Watch() {
        Native.SetWindowPos(Handle, new IntPtr(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010);   // oben bleiben, ueber der Taskleiste
        if (hidden.Count == 0) return;
        foreach (IntPtr h in hidden) if (Native.IsWindow(h)) return;
        // HUD wurde geschlossen: Kreis auch weg
        leaving = true; Hud.SetOff(); Application.Exit();
    }

    // ---------- Zustand vom HUD-Server ----------
    void Poll() {
        DateTime start = DateTime.Now;
        while (!leaving) {
            try {
                Dictionary<string, object> j = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(Hud.Http("GET", "local/mini", null));
                online = true;
                bool on = j.ContainsKey("on") && Convert.ToBoolean(j["on"]);
                core = j.ContainsKey("core") && j["core"] != null ? j["core"].ToString() : "";
                long s = j.ContainsKey("seq") ? Convert.ToInt64(j["seq"]) : 0;
                string txt = j.ContainsKey("text") && j["text"] != null ? j["text"].ToString() : "";
                if (on) seenOn = true;
                if (!on && (seenOn || (DateTime.Now - start).TotalSeconds > 5)) { UI(delegate { OpenHud(); }); return; }
                if (seq < 0) seq = s;
                else if (s != seq) { seq = s; UI(delegate { if (!dragging) balloon.Say(txt, Bounds); }); }
            } catch { online = false; }
            Thread.Sleep(400);
        }
    }
    void UI(MethodInvoker a) { try { if (IsHandleCreated) BeginInvoke(a); } catch { } }

    // ---------- Zeichnen ----------
    void Step() {
        float sp = core == "thinking" ? 2.2f : core == "speaking" ? 1.2f : core == "listening" ? 0.9f : 0.5f;
        angle = (angle + sp) % 360f; Invalidate();
    }
    Color Base() {
        if (!online) return Color.FromArgb(255, 181, 71);
        switch (core) {
            case "listening": return Color.FromArgb(110, 240, 200);
            case "speaking": return Color.FromArgb(60, 220, 255);
            case "thinking": return Color.FromArgb(150, 160, 255);
            default: return Color.FromArgb(34, 211, 238);
        }
    }
    float Level() {
        double t = (DateTime.Now - t0).TotalSeconds;
        float l;
        if (!online) l = 0.45f;
        else if (core == "listening") l = 0.65f + 0.35f * (float)Math.Abs(Math.Sin(t * 4));
        else if (core == "speaking") l = 0.55f + 0.45f * (float)Math.Abs(Math.Sin(t * 9) * Math.Sin(t * 2.7));
        else if (core == "thinking") l = 0.6f + 0.4f * (float)(0.5 + 0.5 * Math.Sin(t * 6));
        else l = 0.55f + 0.12f * (float)Math.Sin(t * 1.6);
        if (hover) l = Math.Min(1f, l + 0.2f);
        return l;
    }
    static Color A(Color c, float a) { return Color.FromArgb(Math.Max(0, Math.Min(255, (int)(a * 255))), c); }

    protected override void OnPaint(PaintEventArgs e) {
        Graphics g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias; g.PixelOffsetMode = PixelOffsetMode.HighQuality;
        float R = D / 2f, k = (R - 1) / 98f, lv = Level();
        Color c = Base();
        g.Clear(Color.FromArgb(5, 11, 20));
        g.TranslateTransform(R, R);

        using (GraphicsPath gp = new GraphicsPath()) {           // Leuchten in der Mitte
            gp.AddEllipse(-R, -R, 2 * R, 2 * R);
            using (PathGradientBrush b = new PathGradientBrush(gp)) {
                b.CenterColor = A(c, 0.10f + 0.28f * lv); b.SurroundColors = new Color[] { Color.FromArgb(0, c) };
                g.FillEllipse(b, -R, -R, 2 * R, 2 * R);
            }
        }
        using (Pen p = new Pen(A(c, 0.35f * (0.6f + 0.4f * lv)), Math.Max(1f, 1.2f * k))) g.DrawEllipse(p, -94 * k, -94 * k, 188 * k, 188 * k);

        GraphicsState st = g.Save();
        g.RotateTransform(-angle * 0.6f);
        using (Pen p = new Pen(A(c, 0.7f * lv), 5 * k)) {
            p.DashPattern = new float[] { 0.3f, 0.9f };
            g.DrawEllipse(p, -88 * k, -88 * k, 176 * k, 176 * k);
        }
        g.Restore(st);

        st = g.Save();
        g.RotateTransform(angle);
        using (Pen p = new Pen(A(c, 0.5f + 0.45f * lv), 8 * k)) {
            p.DashPattern = new float[] { 8.5f, 1.4f };
            g.DrawEllipse(p, -72 * k, -72 * k, 144 * k, 144 * k);
        }
        g.Restore(st);

        using (Pen p = new Pen(A(c, 0.45f), Math.Max(1f, 1.5f * k))) {
            p.DashPattern = new float[] { 1.3f, 2f };
            g.DrawEllipse(p, -60 * k, -60 * k, 120 * k, 120 * k);
        }

        PointF[] hex = new PointF[6];
        for (int i = 0; i < 6; i++) {
            double a = Math.PI / 180 * (60 * i - 90);
            hex[i] = new PointF((float)(50 * k * Math.Cos(a)), (float)(50 * k * Math.Sin(a)));
        }
        using (SolidBrush b = new SolidBrush(Color.FromArgb(6, 25, 42))) g.FillPolygon(b, hex);
        using (Pen p = new Pen(A(c, 0.75f + 0.25f * lv), Math.Max(1.2f, 2.5f * k))) g.DrawPolygon(p, hex);

        using (Pen p = new Pen(Color.FromArgb(230, 253, 255), 7 * k)) {   // "J" wie im Logo
            p.StartCap = LineCap.Square; p.EndCap = LineCap.Square;
            g.DrawLine(p, -8 * k, -22 * k, 16 * k, -22 * k);
            p.StartCap = LineCap.Flat;
            g.DrawLine(p, 10 * k, -22 * k, 10 * k, 6 * k);
            p.StartCap = LineCap.Flat; p.EndCap = LineCap.Square;
            g.DrawArc(p, -16 * k, -7 * k, 26 * k, 26 * k, 0, 180);
        }
        g.ResetTransform();
    }

    public static void Run(int[] pids, string hudDir) {
        bool created;
        Mutex mtx = new Mutex(true, "Local\\JarvisMiniBubble", out created);
        if (!created) return;                                   // laeuft schon
        Hud.Dir = hudDir;
        try { Native.SetProcessDPIAware(); } catch { }
        Application.EnableVisualStyles();
        Application.Run(new Bubble(pids, Path.Combine(hudDir, "mini.json")));
        GC.KeepAlive(mtx);
    }
}
}
'@

Add-Type -TypeDefinition $code -Language CSharp -ReferencedAssemblies System.Windows.Forms, System.Drawing, System.Web.Extensions
[JarvisMini.Hud]::Url = $hudUrl
[JarvisMini.Hud]::Dir = $hudDir
if ($Restore) { exit ([JarvisMini.Hud]::Restore([int[]]$edgePids)) }
[JarvisMini.Bubble]::Run([int[]]$edgePids, $hudDir)
