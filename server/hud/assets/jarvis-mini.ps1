# Jarvis Mini-Modus (nur Windows-PC)
# Versteckt das HUD-Fenster und zeigt Jarvis als kleinen Kreis unten rechts ueber der Taskleiste.
# Der Kreis ist verschiebbar (ziehen), ein Klick holt das HUD zurueck, Rechtsklick zeigt ein Menue.
# Er leuchtet je nach Zustand (hoert zu, denkt nach, spricht) und zeigt Antworten kurz als Sprechblase.
# Dokumente/Fotos auf den Kreis ziehen: Jarvis liest sie ein und fragt per Sprechblase, ob er sie zusammenfassen soll.
# Ein Klick darauf oeffnet das Dokument-Fenster (Beschreibung, Fragen, "Ins Gedaechtnis").
#
# Gestartet vom HUD-Server (Knopf "Mini-Modus" im HUD). Mit -Restore (vom Starter) wird das HUD wieder gezeigt.
# Mit -Place (vom Starter nach dem Oeffnen) wird das neue HUD-Fenster maximiert auf den Hauptbildschirm geholt.
param([switch]$Restore, [switch]$Place)
$ErrorActionPreference = 'Stop'

$hudDir     = Split-Path $PSScriptRoot -Parent          # ...\.openjarvis\hud
$hudProfile = Join-Path $hudDir 'edge-profile'
$hudUrl     = 'http://127.0.0.1:8765/'
$edgePids = @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*$hudProfile*" } | ForEach-Object { [int]$_.ProcessId })

$code = @'
using System;
using System.Collections.Generic;
using System.Diagnostics;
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
    [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool attach);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
}

public static class Hud {
    public static string Url = "http://127.0.0.1:8765/";
    public static string Dir = ".";
    public static string Profile = "";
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

    // HUD-Fenster zeigen: immer maximiert auf dem Hauptbildschirm und ganz vorne.
    // Liegt es auf einem anderen (oder nicht mehr angeschlossenen) Bildschirm, wird es herueber geholt.
    // Ein Vollbild-HUD auf dem Hauptbildschirm bleibt im Vollbild.
    public static void Front(IntPtr h) {
        Native.ShowWindow(h, 5);                                      // SW_SHOW
        if (Native.IsIconic(h)) Native.ShowWindow(h, 9);              // SW_RESTORE
        Rectangle wa = Screen.PrimaryScreen.WorkingArea;
        Screen on = Screen.FromHandle(h);
        Rectangle r = WinRect(h);
        bool full = on.Primary && r == on.Bounds;
        if (!on.Primary || !r.IntersectsWith(wa)) {
            Native.ShowWindow(h, 9);                                  // erst normal, sonst laesst es sich nicht verschieben
            Native.SetWindowPos(h, IntPtr.Zero, wa.X + 40, wa.Y + 40, Math.Min(1500, wa.Width - 80), Math.Min(920, wa.Height - 80), 0x0014);
        }
        if (!full) Native.ShowWindow(h, 3);                           // SW_MAXIMIZE
        // Windows laesst Hintergrund-Prozesse kein Fenster nach vorne holen: kurz an die Eingabe des vorderen Fensters haengen
        uint dummy, fgThread = Native.GetWindowThreadProcessId(Native.GetForegroundWindow(), out dummy);
        uint me = Native.GetCurrentThreadId();
        bool attached = fgThread != 0 && fgThread != me && Native.AttachThreadInput(me, fgThread, true);
        Native.BringWindowToTop(h);
        Native.SetForegroundWindow(h);
        if (attached) Native.AttachThreadInput(me, fgThread, false);
    }

    [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
    static Rectangle WinRect(IntPtr h) {
        RECT r; if (!GetWindowRect(h, out r)) return Rectangle.Empty;
        return Rectangle.FromLTRB(r.L, r.T, r.R, r.B);
    }

    public static void Dpi() { try { Native.SetProcessDPIAware(); } catch { } }

    // Vom Starter nach dem Oeffnen: auf das neue HUD-Fenster warten und es maximiert nach vorne holen.
    public static int Place(int[] pids) {
        List<IntPtr> list = Find(pids, true);
        foreach (IntPtr h in list) Front(h);
        return list.Count;
    }

    public static int ShowAll(List<IntPtr> hidden, int[] pids) {
        int n = 0;
        foreach (IntPtr h in hidden) {
            if (!IsHudClass(h)) continue;
            Front(h); n++;
        }
        try { File.Delete(HiddenFile); } catch { }
        if (n == 0) foreach (IntPtr h in Find(pids, true)) { Front(h); n++; }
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

    // Datei an den HUD-Server schicken (am PC leitet er sie an den Jarvis-Server weiter). learn=0: erst nach "Ins Gedaechtnis" lernen.
    public static Dictionary<string, object> Upload(string file) {
        string boundary = "----jarvis" + DateTime.Now.Ticks.ToString("x");
        string name = Path.GetFileName(file).Replace("\"", "'");
        MemoryStream body = new MemoryStream();
        Action<string> w = delegate (string t) { byte[] b = Encoding.UTF8.GetBytes(t); body.Write(b, 0, b.Length); };
        foreach (string[] kv in new string[][] { new string[] { "learn", "0" }, new string[] { "origin", "mini" } })
            w("--" + boundary + "\r\nContent-Disposition: form-data; name=\"" + kv[0] + "\"\r\n\r\n" + kv[1] + "\r\n");
        w("--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"" + name + "\"\r\nContent-Type: application/octet-stream\r\n\r\n");
        byte[] data = File.ReadAllBytes(file); body.Write(data, 0, data.Length);
        w("\r\n--" + boundary + "--\r\n");
        HttpWebRequest r = (HttpWebRequest)WebRequest.Create(Url + "j/files");
        r.Method = "POST"; r.Timeout = 180000; r.ReadWriteTimeout = 180000; r.Proxy = null;
        r.Headers["X-Jarvis-Device"] = "mini-bubble";
        r.ContentType = "multipart/form-data; boundary=" + boundary; r.ContentLength = body.Length;
        using (Stream s = r.GetRequestStream()) body.WriteTo(s);
        string txt;
        try {
            using (WebResponse resp = r.GetResponse())
            using (StreamReader rd = new StreamReader(resp.GetResponseStream(), Encoding.UTF8)) txt = rd.ReadToEnd();
        } catch (WebException ex) {
            if (ex.Response == null) throw;
            using (StreamReader rd = new StreamReader(ex.Response.GetResponseStream(), Encoding.UTF8)) txt = rd.ReadToEnd();
        }
        return (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(txt);
    }

    // Link (Webseite, Datei-Link, Video) vom Server einlesen lassen
    public static Dictionary<string, object> UploadLink(string url) {
        HttpWebRequest r = (HttpWebRequest)WebRequest.Create(Url + "j/files/url");
        r.Method = "POST"; r.Timeout = 300000; r.ReadWriteTimeout = 300000; r.Proxy = null;
        r.Headers["X-Jarvis-Device"] = "mini-bubble";
        byte[] b = Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(new Dictionary<string, object> { { "url", url }, { "origin", "mini" } }));
        r.ContentType = "application/json"; r.ContentLength = b.Length;
        using (Stream s = r.GetRequestStream()) s.Write(b, 0, b.Length);
        string txt;
        try {
            using (WebResponse resp = r.GetResponse())
            using (StreamReader rd = new StreamReader(resp.GetResponseStream(), Encoding.UTF8)) txt = rd.ReadToEnd();
        } catch (WebException ex) {
            if (ex.Response == null) throw;
            using (StreamReader rd = new StreamReader(ex.Response.GetResponseStream(), Encoding.UTF8)) txt = rd.ReadToEnd();
        }
        return (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(txt);
    }

    // Dokument-Fenster als eigenes Edge-App-Fenster (der Kreis bleibt), sonst im Standard-Browser
    // ids: eine Nummer oder mehrere mit Komma ("4,5,6": Liste oben im Dokument-Fenster)
    public static void OpenDoc(string ids) {
        string first = ids.Split(',')[0];
        string url = Url + "doc?id=" + first + (ids.Contains(",") ? "&ids=" + ids : "");
        try {
            string prof = Profile.Length > 0 ? "--user-data-dir=\"" + Profile + "\" " : "";
            Process.Start("msedge.exe", prof + "--app=\"" + url + "\" --window-size=1100,760");
        } catch {
            try { Process.Start(url); } catch { }
        }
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
    public MethodInvoker ClickAction;   // gesetzt bei Angeboten ("Klick hier ...")
    public Balloon(float scale) {
        this.scale = scale;
        FormBorderStyle = FormBorderStyle.None; ShowInTaskbar = false; TopMost = true;
        StartPosition = FormStartPosition.Manual; BackColor = Color.FromArgb(11, 34, 56);
        Font = new Font("Segoe UI", 10f); DoubleBuffered = true; Cursor = Cursors.Hand;
        hide.Tick += delegate { hide.Stop(); Hide(); };
        Click += delegate { hide.Stop(); Hide(); MethodInvoker a = ClickAction; ClickAction = null; if (a != null) a(); };
    }
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams {
        get { CreateParams cp = base.CreateParams; cp.ExStyle |= 0x80 | 0x08000000; return cp; }   // TOOLWINDOW | NOACTIVATE
    }
    public void Offer(string t, Rectangle bubble, MethodInvoker click) {
        Say(t, bubble); ClickAction = click;
        hide.Stop(); hide.Interval = 30000; hide.Start();
    }
    public void Say(string t, Rectangle bubble) {
        ClickAction = null;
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
    volatile string core = ""; volatile string stColor = ""; volatile bool online = true; volatile bool seenOn = false;
    long seq = -1;
    bool down = false, dragging = false, hover = false, leaving = false;
    volatile bool fileOver = false, uploading = false;
    string lastDoc = "";
    ToolStripMenuItem lastDocItem;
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
        tip.SetToolTip(this, "Jarvis: klicken zum \u00d6ffnen, ziehen zum Verschieben, Dokument hierher ziehen zum Einlesen, Rechtsklick f\u00fcr Men\u00fc");
        AllowDrop = true;

        ContextMenuStrip m = new ContextMenuStrip();
        m.Renderer = new DarkMenu(); m.ShowImageMargin = false;
        m.ForeColor = Color.FromArgb(230, 253, 255); m.Font = new Font("Segoe UI", 10f);
        m.Items.Add("Jarvis \u00f6ffnen", null, delegate { OpenHud(); });
        m.Items.Add("Dokument einlesen...", null, delegate { PickFile(); });
        lastDocItem = new ToolStripMenuItem("Letztes Dokument \u00f6ffnen", null, delegate { if (lastDoc.Length > 0) Hud.OpenDoc(lastDoc); });
        lastDocItem.Enabled = false; m.Items.Add(lastDocItem);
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

    // ---------- Dokumente per Drag & Drop ----------
    protected override void OnDragEnter(DragEventArgs e) {
        if ((e.Data.GetDataPresent(DataFormats.FileDrop) || DropLink(e.Data) != null) && !uploading) { e.Effect = DragDropEffects.Copy; fileOver = true; }
        else e.Effect = DragDropEffects.None;
        base.OnDragEnter(e);
    }
    protected override void OnDragLeave(EventArgs e) { fileOver = false; base.OnDragLeave(e); }
    protected override void OnDragDrop(DragEventArgs e) {
        fileOver = false;
        string[] files = e.Data.GetData(DataFormats.FileDrop) as string[];
        if (files != null && files.Length > 0) StartUpload(files);
        else { string link = DropLink(e.Data); if (link != null) StartUpload(new string[] { link }); }
        base.OnDragDrop(e);
    }
    // Link aus dem Browser (Adressleiste oder Link auf der Seite) auf den Kreis gezogen
    static string DropLink(IDataObject d) {
        try {
            string t = null;
            if (d.GetDataPresent("UniformResourceLocatorW")) {
                MemoryStream ms = d.GetData("UniformResourceLocatorW") as MemoryStream;
                if (ms != null) t = Encoding.Unicode.GetString(ms.ToArray()).TrimEnd('\0');
            }
            if (t == null && d.GetDataPresent(DataFormats.UnicodeText)) t = d.GetData(DataFormats.UnicodeText) as string;
            if (t == null) return null;
            t = t.Trim();
            int i = t.IndexOfAny(new char[] { '\r', '\n', ' ' }); if (i > 0) t = t.Substring(0, i);
            return (t.StartsWith("http://") || t.StartsWith("https://")) ? t : null;
        } catch { return null; }
    }
    void PickFile() {
        using (OpenFileDialog d = new OpenFileDialog()) {
            d.Title = "Dokument f\u00fcr Jarvis"; d.Multiselect = true;
            d.Filter = "Alle Dateien|*.*|Dokumente|*.pdf;*.doc;*.docx;*.odt;*.rtf;*.txt;*.md;*.xls;*.xlsx;*.ods;*.csv;*.ppt;*.pptx;*.odp;*.eml;*.msg;*.epub|Bilder|*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.tif;*.tiff;*.heic|Audio und Video|*.mp3;*.wav;*.m4a;*.ogg;*.mp4;*.mov;*.webm";
            if (d.ShowDialog(this) == DialogResult.OK) StartUpload(d.FileNames);
        }
    }
    void StartUpload(string[] files) {
        if (uploading) return;
        uploading = true;
        balloon.Say("Einen Moment, ich lese das ein ...", Bounds);
        Thread th = new Thread(delegate () {
            List<string> got = new List<string>(); string name = "", err = ""; int ok = 0, bad = 0;
            // Ordner: alle Dateien darin (auch Unterordner), hoechstens 100
            List<string> all = new List<string>();
            foreach (string f in files) {
                if (f.StartsWith("http://") || f.StartsWith("https://")) { all.Add(f); continue; }
                if (Directory.Exists(f)) {
                    try { foreach (string x in Directory.GetFiles(f, "*", SearchOption.AllDirectories)) { string fn = Path.GetFileName(x); if (!fn.StartsWith(".") && !fn.StartsWith("~$")) all.Add(x); } } catch { }
                } else all.Add(f);
            }
            if (all.Count > 100) { all = all.GetRange(0, 100); err = "Nur die ersten 100 Dateien."; }
            int n = 0;
            foreach (string f in all) {
                n++;
                if (all.Count > 1) { int k = n; int tot = all.Count; UI(delegate { balloon.Say("Lese ein: " + k + " von " + tot + " ...", Bounds); }); }
                try {
                    bool isLink = f.StartsWith("http://") || f.StartsWith("https://");
                    if (!isLink && new FileInfo(f).Length > 25L * 1024 * 1024) { err = Path.GetFileName(f) + " ist zu gro\u00df (h\u00f6chstens 25 MB)."; continue; }
                    Dictionary<string, object> j = isLink ? Hud.UploadLink(f) : Hud.Upload(f);
                    if (j.ContainsKey("ok") && Convert.ToBoolean(j["ok"])) {
                        string sid = Convert.ToString(j["id"]); if (!got.Contains(sid)) got.Add(sid);
                        if (name.Length == 0) name = j.ContainsKey("name") && j["name"] != null ? j["name"].ToString() : Path.GetFileName(f); ok++;
                    } else { bad++; err = j.ContainsKey("msg") && j["msg"] != null ? j["msg"].ToString() : (j.ContainsKey("detail") ? Convert.ToString(j["detail"]) : "Hochladen fehlgeschlagen."); }
                } catch (Exception ex) { bad++; err = "Jarvis nicht erreichbar: " + ex.Message; }
            }
            UI(delegate {
                uploading = false;
                if (got.Count > 0) {
                    string open = string.Join(",", got.ToArray());
                    lastDoc = open; lastDocItem.Enabled = true;
                    string miss = bad > 0 ? " (" + bad + " gingen nicht: " + err + ")" : "";
                    string msg = got.Count > 1
                        ? got.Count + " Dateien habe ich" + miss + ". Klick hier: Zusammenfassungen, Fragen und \u201eAlle ins Ged\u00e4chtnis\u201c."
                        : "\u201e" + name + "\u201c habe ich" + miss + ". Soll ich es dir zusammenfassen? Klick hier, dann kannst du auch Fragen dazu stellen.";
                    balloon.Offer(msg, Bounds, delegate { Hud.OpenDoc(open); });
                } else balloon.Say(err.Length > 0 ? err : "Das hat nicht geklappt.", Bounds);
            });
        });
        th.IsBackground = true; th.SetApartmentState(ApartmentState.STA); th.Start();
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
                stColor = j.ContainsKey("color") && j["color"] != null ? j["color"].ToString() : "";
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
        float sp = (uploading || core == "thinking") ? 2.2f : fileOver ? 3f : core == "speaking" ? 1.2f : core == "listening" ? 0.9f : 0.5f;
        angle = (angle + sp) % 360f; Invalidate();
    }
    Color Base() {
        if (fileOver) return Color.FromArgb(125, 249, 255);
        if (uploading) return Color.FromArgb(150, 160, 255);
        if (!online) return Color.FromArgb(255, 181, 71);
        string sc = stColor;   // Statusfarbe aus dem HUD (Designer / per Sprache eingestellt)
        if (sc.Length == 7 && sc[0] == '#') { try { return ColorTranslator.FromHtml(sc); } catch { } }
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
        if (hover || fileOver) l = Math.Min(1f, l + (fileOver ? 0.45f : 0.2f));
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
[JarvisMini.Hud]::Profile = $hudProfile
if ($Restore) { [JarvisMini.Hud]::Dpi(); exit ([JarvisMini.Hud]::Restore([int[]]$edgePids)) }
if ($Place) {
    [JarvisMini.Hud]::Dpi()
    # Edge braucht ein paar Sekunden fuer das Fenster: bis 25 s warten, dann noch einmal nachziehen
    # (Edge stellt beim Laden manchmal die alte Fenster-Position wieder her)
    for ($i = 0; $i -lt 50; $i++) {
        $pids = @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -like "*$hudProfile*" } | ForEach-Object { [int]$_.ProcessId })
        if ([JarvisMini.Hud]::Place([int[]]$pids) -gt 0) { Start-Sleep -Milliseconds 1500; exit ([JarvisMini.Hud]::Place([int[]]$pids)) }
        Start-Sleep -Milliseconds 500
    }
    exit 0
}
[JarvisMini.Bubble]::Run([int[]]$edgePids, $hudDir)
