"""Programme bedienen und beim Zuschauen lernen (läuft im HUD-Dienst auf dem Windows-PC, Nachschlagen/Muster auch auf dem Server).

Drei Teile:
  - WinUI: liest Knöpfe, Menüs und Felder eines Fensters über die Windows-Bedienungshilfen (UI Automation) und bedient sie. Dafür läuft ein
    PowerShell-Helfer mit, es muss nichts installiert werden.
  - Beobachter: merkt sich, welche Knöpfe und Tastenkürzel in welchem Programm benutzt werden. Startet nur, wenn es eingeschaltet ist.
  - ablaeufe(): findet daraus wiederkehrende Abläufe, auch über mehrere Programme und mit Zwischendurch-Wechseln.

Datenschutz: nie aufgezeichnet werden getippte Texte, Passwortfelder, Fenstertitel, Listen- und Link-Inhalte sowie alles in gesperrten Fenstern
(Bank, Bezahlen, Passwort-Manager, privates Surfen, eigene Sperrliste). Die Aufzeichnung bleibt auf dem PC, der eigene Jarvis-Server bekommt nur
fertig erkannte Abläufe. Nur wenn der Nutzer ausdrücklich etwas vormacht („Ich zeige dir …“), werden auch Feldinhalte dieser Vorführung gemerkt.
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import subprocess
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

NT = os.name == "nt"
TAGE = 14
PAUSE_SITZUNG = 300
MIN_MAL = 3

# Fenster, in denen weder gelernt noch bedient wird (Titel oder Programmname)
_SPERRE = re.compile(
    r"(?<!daten)(?<!data)bank|sparkasse|volksbank|raiffeisen|commerzbank|\bing\b|\bdkb\b|comdirect|\bn26\b|revolut|\bc24\b|paypal|klarna|\bstripe\b|giropay|\bwero\b|kreditkart|credit ?card|"
    r"elster|finanzamt|depot|trade ?republic|scalable|binance|coinbase|bitpanda|\bkraken\b|wallet|ledger live|metamask|starmoney|finanzblick|wiso|"
    r"checkout|zur kasse|bezahl|payment|überweis|"
    r"passw[oö]r|kennwort|password|keepass|bitwarden|1password|lastpass|dashlane|nordpass|proton ?pass|enpass|authenticator|anmelden bei|sign in to|windows-sicherheit|windows security|"
    r"inprivate|inkognito|incognito|privates? (?:surfen|fenster|browsing)|private browsing|tor browser", re.I)
_SPERRE_EXE = {"keepass", "keepassxc", "bitwarden", "1password", "credentialuibroker", "consent", "lockapp", "logonui", "starmoney", "electrum", "exodus"}
# Programme, die Jarvis nicht bedient: darüber ließe sich alles ausführen (dafür gibt es eigene Werkzeuge mit Rückfrage)
_NIE_BEDIENEN = {"cmd", "powershell", "pwsh", "powershell_ise", "windowsterminal", "openconsole", "conhost", "wt", "regedit", "mmc", "taskmgr", "gpedit", "secpol", "wscript", "mshta", "bash", "wsl"}
_BROWSER = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "iexplore"}
_HEIKEL = re.compile(
    r"lösch|entfern|delete|remove|papierkorb|\bsend|absend|abschick|senden|veröffentl|publish|\bpost(?:en)?\b|teilen|\bshare\b|kauf|\bbuy\b|bestell|\border\b|bezahl|\bpay\b|"
    r"überweis|formatier|installier|install\b|zurücksetz|\breset\b|nicht speichern|don.?t save|verwerf|discard|überschreib|ersetzen|replace|kündig|abmeld|"
    r"sign out|log ?out|freigeben|zustimm|akzeptier|\baccept\b|\bagree\b|drucken|\bprint\b|hochladen|\bupload\b|hinunterfahren|herunterfahren|neu starten", re.I)
_TASTEN_OK = re.compile(r"^(?:(?:ctrl|alt|shift)\+){0,3}(?:[a-z0-9]|f(?:[1-9]|1[0-2])|enter|tab|esc|space|backspace|delete|up|down|left|right|home|end|pageup|pagedown|[+\-.,/])$")
_NAME_ARTEN = {"Button", "MenuItem", "CheckBox", "RadioButton", "SplitButton", "ComboBox", "Edit", "TabItem", "MenuBar", "ToolBar", "Slider", "Spinner"}
_ART_DE = {"Button": "Knopf", "MenuItem": "Menü", "CheckBox": "Häkchen", "RadioButton": "Auswahl", "SplitButton": "Knopf", "ComboBox": "Auswahlliste", "Edit": "Feld", "TabItem": "Reiter",
           "ListItem": "Listeneintrag", "DataItem": "Tabellenzeile", "TreeItem": "Baumeintrag", "Hyperlink": "Link", "Document": "Dokument", "Slider": "Regler", "Spinner": "Zahlenfeld"}


def gesperrt(exe: str, titel: str, eigene: list | None = None) -> bool:
    e = (exe or "").lower().removesuffix(".exe")
    if e in _SPERRE_EXE or _SPERRE.search(f"{exe} {titel}"):
        return True
    return any(x and (x.lower() == e or x.lower() in (titel or "").lower()) for x in eigene or [])


def heikel(name: str, taste: str = "") -> bool:
    """Schritt, den Jarvis nie ohne Ja macht."""
    return bool(_HEIKEL.search(name or "")) or "delete" in (taste or "").split("+") or taste in ("alt+f4", "ctrl+p", "ctrl+enter")


def sauber(el: dict, exe: str) -> dict | None:
    """Aus einem angeklickten Element nur das behalten, was die Bedienung beschreibt, nie Inhalte."""
    art = str(el.get("t") or "")
    if el.get("pw"):
        return None
    name = str(el.get("n") or "").strip()
    behalten = art in _NAME_ARTEN and not (art == "TabItem" and exe.lower() in _BROWSER)
    # Namen mit Adressen, langen Zahlen oder ganzen Sätzen sind Inhalte (Mail-Betreff, IBAN, Kontakt …)
    if not behalten or len(name) > 60 or re.search(r"@|https?:|\d{5,}|(?:\d[ .-]?){8,}", name):
        name = ""
    name = re.sub(r"\s*\((?:\d+|Strg|Ctrl|Alt|Umschalt|Shift)[^)]*\)|\t.*$", "", name)
    kid = str(el.get("id") or "")
    return {"t": art, "n": name, "id": kid if re.fullmatch(r"[A-Za-z_][\w.-]{1,50}", kid) and not re.search(r"\d{4,}", kid) else ""}


# ---------------- Abläufe erkennen ----------------
def _schluessel(e: dict) -> str:
    return "|".join((e["p"], e.get("a") or "klick", e.get("k") or e.get("n") or e.get("id") or e.get("t") or "?"))


def _sitzungen(ev: list[dict]) -> list[list[dict]]:
    out, akt = [], []
    for e in sorted(ev, key=lambda e: e["z"]):
        if akt and e["z"] - akt[-1]["z"] > PAUSE_SITZUNG:
            out.append(akt)
            akt = []
        akt.append(e)
    return out + ([akt] if akt else [])


def _gruppen(s: list[dict]) -> list[set]:
    """Programme, zwischen denen kopiert und eingefügt wurde, gehören zu einem Ablauf."""
    kopiert, gr = None, []
    for e in s:
        if e.get("k") in ("ctrl+c", "ctrl+x"):
            kopiert = e
        elif e.get("k") == "ctrl+v" and kopiert and kopiert["p"] != e["p"] and e["z"] - kopiert["z"] < 180:
            neu = {kopiert["p"], e["p"]}
            for g in [g for g in gr if g & neu]:
                gr.remove(g)
                neu |= g
            gr.append(neu)
    return gr


def ablaeufe(ev: list[dict], min_mal: int = MIN_MAL) -> list[dict]:
    """Wiederkehrende Abläufe. Dieselbe Aufzeichnung wird mehrfach gelesen: je Programm für sich (Wechsel dazwischen stören dann nicht),
    je Gruppe verbundener Programme und als Ganzes. So bleibt ein Ablauf erkennbar, auch wenn man mittendrin etwas anderes tut."""
    stroeme: dict[tuple, list[list[dict]]] = defaultdict(list)
    for s in _sitzungen(ev):
        for p in {e["p"] for e in s}:
            stroeme[("p", p)].append([e for e in s if e["p"] == p])
        for g in _gruppen(s):
            stroeme[("g", *sorted(g))].append([e for e in s if e["p"] in g])
        if len({e["p"] for e in s}) > 1:
            stroeme[("alle",)].append(s)
    kand: dict[tuple, tuple[int, list[dict]]] = {}
    for teile in stroeme.values():
        folgen = []
        for s in teile:
            f = [e for i, e in enumerate(s) if not i or _schluessel(e) != _schluessel(s[i - 1])]
            folgen.append((f, [_schluessel(e) for e in f]))
        for n in range(3, 16):
            zahl, wo, letzte = Counter(), {}, {}
            for si, (f, k) in enumerate(folgen):
                for i in range(len(k) - n + 1):
                    g = tuple(k[i:i + n])
                    if letzte.get(g, (-1, -99))[0] == si and i < letzte[g][1] + n:
                        continue  # überlappt mit dem letzten Fund
                    letzte[g] = (si, i)
                    zahl[g] += 1
                    wo[g] = f[i:i + n]
            treffer = {g: z for g, z in zahl.items() if z >= min_mal and len({x for x in g}) >= max(3, n * 2 // 3)
                       and sum(bool(e.get("k") or e.get("n")) for e in wo[g]) >= 2}
            if not treffer:
                break
            for g, z in treffer.items():
                if z > kand.get(g, (0, []))[0]:
                    kand[g] = (z, wo[g])
    gut: list[tuple[tuple, int, list[dict]]] = []

    def drin(a: tuple, b: tuple) -> bool:
        it = iter(b)
        return all(x in it for x in a)
    for g, (z, w) in sorted(kand.items(), key=lambda x: (-len(x[0]), -x[1][0])):
        # Teilstücke und um ein paar Schritte verschobene Fassungen desselben Ablaufs weglassen
        if any(drin(g, h) and z < zh * 2 or len(set(g) & set(h)) >= 0.75 * len(set(g)) and z < zh * 2 for h, zh, _w in gut):
            continue
        gut.append((g, z, w))
    out = []
    for g, z, w in sorted(gut, key=lambda x: -x[1] * len(x[0]))[:30]:
        out.append({"id": hashlib.sha256("\n".join(g).encode()).hexdigest()[:12], "mal": z, "programme": list(dict.fromkeys(e["p"] for e in w)),
                    "schritte": [{k: v for k, v in e.items() if k != "z" and v} for e in w]})
    return out


def schritt_text(e: dict) -> str:
    if e.get("a") == "taste":
        return f"{e['p']}: Taste {e.get('k')}"
    art = _ART_DE.get(e.get("t") or "", "Stelle")
    s = f"{e['p']}: {art}" + (f" „{e['n']}“" if e.get("n") else f" ({e['id']})" if e.get("id") else "")
    return s + (f" = „{e['wert']}“" if e.get("wert") else "")


# ---------------- Windows ----------------
_HOST = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase, System.Web.Extensions
Add-Type -ReferencedAssemblies UIAutomationClient, UIAutomationTypes, WindowsBase, System.Web.Extensions, System.Core -TypeDefinition @'
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Threading;
using System.Windows.Automation; using System.Web.Script.Serialization;
public static class JProg {
  [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] static extern bool GetCursorPos(out P p);
  [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] static extern void mouse_event(uint f, uint x, uint y, uint d, UIntPtr e);
  [StructLayout(LayoutKind.Sequential)] public struct P { public int X; public int Y; }
  static List<AutomationElement> liste = new List<AutomationElement>();
  static AutomationElement feld = null;
  static string Art(ControlType t) { string s = t.ProgrammaticName; int i = s.LastIndexOf('.'); return i >= 0 ? s.Substring(i + 1) : s; }
  static string Wert(AutomationElement e) {
    object p; try { if (e.TryGetCurrentPattern(ValuePattern.Pattern, out p)) return ((ValuePattern)p).Current.Value ?? "";
      if (e.TryGetCurrentPattern(TextPattern.Pattern, out p)) return ((TextPattern)p).DocumentRange.GetText(2000) ?? ""; } catch (Exception) {} return ""; }
  static Dictionary<string, object> Bild(AutomationElement e) {
    AutomationElement.AutomationElementInformation c = e.Current; Dictionary<string, object> d = new Dictionary<string, object>();
    d["n"] = c.Name ?? ""; d["t"] = Art(c.ControlType); d["id"] = c.AutomationId ?? ""; d["pw"] = c.IsPassword; d["pid"] = c.ProcessId; return d; }
  static object Punkt() {
    P p; GetCursorPos(out p);
    AutomationElement e = AutomationElement.FromPoint(new System.Windows.Point(p.X, p.Y));
    if (e == null) return null;
    string t = Art(e.Current.ControlType);
    for (int i = 0; i < 3 && (t == "Text" || t == "Image" || t == "Custom" || t == "Group"); i++) {
      AutomationElement o = TreeWalker.ControlViewWalker.GetParent(e); if (o == null) break; string ot = Art(o.Current.ControlType);
      if (ot == "Window" || ot == "Pane" || ot == "Document") break; e = o; t = ot; }
    Dictionary<string, object> d = Bild(e);
    if ((t == "Edit" || t == "Document" || t == "ComboBox") && !(bool)d["pw"]) feld = e; else feld = null;
    return d; }
  static object Feld() { Dictionary<string, object> d = new Dictionary<string, object>(); d["wert"] = feld == null || feld.Current.IsPassword ? "" : Wert(feld); return d; }
  static object Fokus() { AutomationElement e = AutomationElement.FocusedElement; return e == null ? null : (object)Bild(e); }
  static object Lesen(long h, int max) {
    AutomationElement root = AutomationElement.FromHandle(new IntPtr(h)); liste.Clear();
    CacheRequest cr = new CacheRequest(); cr.TreeScope = TreeScope.Element; cr.AutomationElementMode = AutomationElementMode.Full;
    foreach (AutomationProperty ap in new AutomationProperty[] { AutomationElement.NameProperty, AutomationElement.ControlTypeProperty, AutomationElement.AutomationIdProperty,
      AutomationElement.IsEnabledProperty, AutomationElement.IsOffscreenProperty, AutomationElement.IsPasswordProperty, AutomationElement.HasKeyboardFocusProperty, AutomationElement.ProcessIdProperty }) cr.Add(ap);
    List<object> aus = new List<object>(); bool pw = false; DateTime ende = DateTime.UtcNow.AddSeconds(9);
    Queue<AutomationElement> q = new Queue<AutomationElement>(); int gesehen = 0;
    using (cr.Activate()) {
      q.Enqueue(TreeWalker.ControlViewWalker.Normalize(root, cr));
      while (q.Count > 0 && aus.Count < max && gesehen < 6000 && DateTime.UtcNow < ende) {
        AutomationElement e = q.Dequeue(); if (e == null) continue; gesehen++;
        try {
          if (e.Cached.IsOffscreen && gesehen > 1) continue;
          string t = Art(e.Cached.ControlType), n = e.Cached.Name ?? ""; bool p = e.Cached.IsPassword; pw = pw || p;
          bool bedien = t != "Pane" && t != "Group" && t != "Custom" && t != "Image" && t != "Separator" && t != "ScrollBar" && t != "Thumb" && t != "Window" && t != "TitleBar";
          if (bedien && (n != "" || t == "Edit" || t == "ComboBox" || t == "Document" || t == "Button")) {
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["i"] = liste.Count; d["t"] = t; d["n"] = n.Length > 200 ? n.Substring(0, 200) : n; d["id"] = e.Cached.AutomationId ?? ""; d["an"] = e.Cached.IsEnabled; d["pw"] = p; d["fokus"] = e.Cached.HasKeyboardFocus;
            if (!p && (t == "Edit" || t == "ComboBox" || t == "Document" || t == "Spinner")) { string w = Wert(e); d["w"] = w.Length > 400 ? w.Substring(0, 400) : w; }
            object tp; if ((t == "CheckBox" || t == "Button") && e.TryGetCurrentPattern(TogglePattern.Pattern, out tp)) d["w"] = ((TogglePattern)tp).Current.ToggleState == ToggleState.On ? "an" : "aus";
            liste.Add(e); aus.Add(d); }
          AutomationElement k = TreeWalker.ControlViewWalker.GetFirstChild(e, cr);
          while (k != null && q.Count < 6000 && DateTime.UtcNow < ende) { q.Enqueue(k); k = TreeWalker.ControlViewWalker.GetNextSibling(k, cr); }
        } catch (ElementNotAvailableException) {} catch (COMException) {} catch (InvalidOperationException) {} } }
    Dictionary<string, object> r = new Dictionary<string, object>(); r["elemente"] = aus; r["pw"] = pw; return r; }
  static object Tun(int i, string was, string text, string name) {
    if (i < 0 || i >= liste.Count) throw new Exception("Element gibt es nicht mehr");
    AutomationElement e = liste[i]; object p; AutomationElement.AutomationElementInformation c = e.Current;
    if (c.IsPassword) throw new Exception("Passwortfeld: das macht der Nutzer selbst");
    string jetzt = c.Name ?? ""; if (jetzt.Length > 200) jetzt = jetzt.Substring(0, 200);
    if (jetzt != name) throw new Exception("Das Fenster hat sich verändert, bitte neu lesen");
    if (!c.IsEnabled) throw new Exception("Ist gerade grau (nicht bedienbar)");
    Dictionary<string, object> r = new Dictionary<string, object>(); r["ok"] = true;
    if (was == "fokus") { try { e.SetFocus(); } catch (InvalidOperationException) { Maus(e); } return r; }
    if (was == "text") {
      if (e.TryGetCurrentPattern(ValuePattern.Pattern, out p) && !((ValuePattern)p).Current.IsReadOnly) {
        ((ValuePattern)p).SetValue(text); Thread.Sleep(120); r["wert"] = Wert(e); return r; }
      try { e.SetFocus(); } catch (InvalidOperationException) { Maus(e); } r["tippen"] = true; return r; }
    // Klick: in einem eigenen Faden, denn Invoke wartet, solange ein Dialog offen ist
    Exception fehler = null; bool fertig = false;
    Thread th = new Thread(delegate() { try {
      object q;
      if (e.TryGetCurrentPattern(InvokePattern.Pattern, out q)) ((InvokePattern)q).Invoke();
      else if (e.TryGetCurrentPattern(TogglePattern.Pattern, out q)) ((TogglePattern)q).Toggle();
      else if (e.TryGetCurrentPattern(SelectionItemPattern.Pattern, out q)) ((SelectionItemPattern)q).Select();
      else if (e.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out q)) { ExpandCollapsePattern x = (ExpandCollapsePattern)q; if (x.Current.ExpandCollapseState == ExpandCollapseState.Expanded) x.Collapse(); else x.Expand(); }
      else Maus(e); } catch (Exception ex) { fehler = ex; } fertig = true; });
    th.IsBackground = true; th.SetApartmentState(ApartmentState.MTA); th.Start(); th.Join(4000);
    if (fertig && fehler != null) throw fehler; return r; }
  static void Maus(AutomationElement e) {
    System.Windows.Point p; if (!e.TryGetClickablePoint(out p)) { System.Windows.Rect r = e.Current.BoundingRectangle; if (r.IsEmpty) throw new Exception("Nicht sichtbar"); p = new System.Windows.Point(r.X + r.Width / 2, r.Y + r.Height / 2); }
    P alt; GetCursorPos(out alt); SetCursorPos((int)p.X, (int)p.Y); Thread.Sleep(40); mouse_event(2, 0, 0, 0, UIntPtr.Zero); mouse_event(4, 0, 0, 0, UIntPtr.Zero); Thread.Sleep(60); SetCursorPos(alt.X, alt.Y); }
  public static void Lauf() {
    SetProcessDPIAware(); JavaScriptSerializer js = new JavaScriptSerializer(); js.MaxJsonLength = 20000000; Console.Out.WriteLine("{\"bereit\":true}"); Console.Out.Flush();
    string z; while ((z = Console.In.ReadLine()) != null) {
      object r; try {
        Dictionary<string, object> a = js.Deserialize<Dictionary<string, object>>(z); string op = (string)a["op"];
        if (op == "punkt") r = Punkt(); else if (op == "feld") r = Feld(); else if (op == "fokus") r = Fokus();
        else if (op == "lesen") r = Lesen(Convert.ToInt64(a["h"]), Convert.ToInt32(a["max"]));
        else r = Tun(Convert.ToInt32(a["i"]), (string)a["was"], (string)a["text"], (string)a["name"]);
      } catch (Exception ex) { Dictionary<string, object> f = new Dictionary<string, object>(); f["fehler"] = ex.Message; r = f; }
      Console.Out.WriteLine(js.Serialize(r)); Console.Out.Flush(); } }
}
'@
[JProg]::Lauf()
"""


class WinUI:
    """Fenster lesen und bedienen. eingabe = Objekt mit text(s)/vk(vk, down) (im HUD: Fernsteuerung) für Tasten."""
    VK = {"enter": 13, "tab": 9, "esc": 27, "space": 32, "backspace": 8, "delete": 46, "up": 38, "down": 40, "left": 37, "right": 39, "home": 36, "end": 35, "pageup": 33, "pagedown": 34,
          "ctrl": 17, "alt": 18, "shift": 16, "+": 187, "-": 189, ".": 190, ",": 188, "/": 111, **{f"f{i}": 111 + i for i in range(1, 13)}}

    def __init__(self, ordner: Path, eingabe=None):
        if not NT:
            raise RuntimeError("Das geht nur an einem Windows-PC.")
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        self.c, self.w, self.u, self.ordner, self.eingabe = ctypes, wintypes, ctypes.WinDLL("user32", use_last_error=True), Path(ordner), eingabe
        self.u.GetForegroundWindow.restype = wintypes.HWND
        self.u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        for f in ("IsWindowVisible", "SetForegroundWindow", "IsIconic"):
            getattr(self.u, f).argtypes = [wintypes.HWND]
        self.u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.u.GetAsyncKeyState.restype = ctypes.c_short
        self.p, self.q, self.lk = None, None, threading.RLock()
        self.exe: dict[int, str] = {}
        self.unten: set[int] = set()

    # ---- PowerShell-Helfer ----
    def _start(self) -> None:
        self.ordner.mkdir(parents=True, exist_ok=True)
        f = self.ordner / "bedienung.ps1"
        f.write_text(_HOST, encoding="utf-8-sig")
        self.p = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-MTA", "-ExecutionPolicy", "Bypass", "-File", str(f)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, creationflags=0x08000000)
        q: queue.Queue = queue.Queue()

        def lesen(p=self.p):
            for z in p.stdout:
                q.put(z)
            q.put(b"")
        threading.Thread(target=lesen, daemon=True).start()
        self.q = q
        if b"bereit" not in q.get(timeout=60):
            raise RuntimeError("Die Windows-Bedienungshilfe startet nicht.")

    def ruf(self, op: str, zeit: float = 15, **kw):
        with self.lk:
            if not self.p or self.p.poll() is not None:
                self._start()
            self.p.stdin.write((json.dumps({"op": op, **kw}) + "\n").encode())
            self.p.stdin.flush()
            try:
                z = self.q.get(timeout=zeit)
            except queue.Empty:
                self.ende()
                raise RuntimeError("Das Programm antwortet nicht.") from None
            if not z:
                self.p = None
                raise RuntimeError("Die Windows-Bedienungshilfe ist abgestürzt.")
            r = json.loads(z.decode("utf-8"))
        if isinstance(r, dict) and r.get("fehler"):
            raise RuntimeError(r["fehler"])
        return r

    def ende(self) -> None:
        with self.lk:
            if self.p:
                self.p.kill()
            self.p = None

    # ---- Fenster ----
    def _name(self, pid: int) -> str:
        if pid not in self.exe:
            try:
                import psutil  # noqa: PLC0415
                self.exe[pid] = psutil.Process(pid).name().removesuffix(".exe").removesuffix(".EXE")
            except Exception:  # noqa: BLE001 - Programm mit Admin-Rechten oder schon zu
                return "?"
            if len(self.exe) > 400:
                self.exe.clear()
        return self.exe.get(pid, "?")

    def _fenster(self, h) -> dict:
        b = self.c.create_unicode_buffer(400)
        self.u.GetWindowTextW(h, b, 400)
        pid = self.w.DWORD()
        self.u.GetWindowThreadProcessId(h, self.c.byref(pid))
        return {"h": int(h or 0), "titel": b.value, "pid": pid.value, "exe": self._name(pid.value) if pid.value else "?"}

    def vordergrund(self) -> dict:
        return self._fenster(self.u.GetForegroundWindow())

    def fenster(self) -> list[dict]:
        out = []
        typ = self.c.WINFUNCTYPE(self.w.BOOL, self.w.HWND, self.w.LPARAM)

        def cb(h, _l):
            if self.u.IsWindowVisible(h):
                f = self._fenster(h)
                if f["titel"] and f["titel"] != "Program Manager":
                    out.append(f)
            return True
        self.u.EnumWindows(typ(cb), 0)
        return out

    def nach_vorn(self, h: int) -> bool:
        if self.u.IsIconic(h):
            self.u.ShowWindow(h, 9)
        for _ in range(8):
            if int(self.u.GetForegroundWindow() or 0) == h:
                return True
            if self.eingabe:  # Windows erlaubt den Wechsel nur kurz nach einer Eingabe
                self.eingabe.vk(18, True)
                self.eingabe.vk(18, False)
            self.u.SetForegroundWindow(h)
            time.sleep(0.12)
        return int(self.u.GetForegroundWindow() or 0) == h

    def letzte_eingabe(self) -> float:
        """Sekunden, seit jemand Maus oder Tastatur benutzt hat."""
        class LI(self.c.Structure):
            _fields_ = [("cbSize", self.w.UINT), ("dwTime", self.w.DWORD)]
        li = LI(self.c.sizeof(LI), 0)
        self.u.GetLastInputInfo(self.c.byref(li))
        return ((self.c.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000

    # ---- Bedienen ----
    def lesen(self, h: int, n: int = 400) -> dict:
        return self.ruf("lesen", 20, h=h, max=n)

    def tun(self, i: int, was: str, name: str, text: str = "") -> dict:
        return self.ruf("tun", 15, i=i, was=was, name=name, text=text)

    def taste(self, kombi: str) -> None:
        vks = [self.VK.get(k) or ord(k.upper()) for k in (kombi.split("+") if not kombi.endswith("+") else [*kombi[:-1].rstrip("+").split("+"), "+"]) if k]
        for v in vks:
            self.eingabe.vk(v, True)
        for v in reversed(vks):
            self.eingabe.vk(v, False)

    def tippen(self, s: str) -> None:
        self.eingabe.text(s)

    # ---- Beobachten: nur Mausklick, Strg-Kürzel, Eingabetaste und F-Tasten, nie getippter Text ----
    def ereignisse(self) -> list[str]:
        def neu(vk: int) -> bool:
            unten = bool(self.u.GetAsyncKeyState(vk) & 0x8000)
            vorher = vk in self.unten
            (self.unten.add if unten else self.unten.discard)(vk)
            return unten and not vorher
        out = ["klick"] if neu(1) else []
        strg, alt = self.u.GetAsyncKeyState(17) & 0x8000, self.u.GetAsyncKeyState(18) & 0x8000
        if strg and not alt:  # Strg+Alt = AltGr, das ist normaler Text
            um = "shift+" if self.u.GetAsyncKeyState(16) & 0x8000 else ""
            out += [f"ctrl+{um}{chr(v).lower()}" for v in range(65, 91) if neu(v)]
        else:
            self.unten = {v for v in self.unten if not 65 <= v <= 90}
        out += [n for n, v in (("enter", 13), *((f"f{i}", 111 + i) for i in range(1, 13))) if neu(v)]
        return out

    def punkt(self) -> dict | None:
        return self.ruf("punkt", 3)

    def feldwert(self) -> str:
        return str((self.ruf("feld", 3) or {}).get("wert") or "")

    def fokus(self) -> dict | None:
        return self.ruf("fokus", 3)


# ---------------- Beobachter + Aktionen am PC ----------------
class Programme:
    """Alles am PC: Schalter (Standard aus), Aufzeichnung, Vormachen, Bedienen. ui_fabrik erst bei Bedarf."""

    def __init__(self, ordner: Path, ui_fabrik, log=print):
        self.dir, self.ui_fabrik, self.log = Path(ordner), ui_fabrik, log
        self.lk = threading.RLock()
        self._ui = None
        self.cfg = {"an": False, "sperren": []}
        try:
            self.cfg.update(json.loads((self.dir / "schalter.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.zustand, self.fehler, self.faden, self.demo, self.gruen = "aus", "", None, None, 0
        self.zahl_neu = 0
        self.ernte_cache: tuple = (None, None)

    @property
    def ui(self):
        with self.lk:
            if self._ui is None:
                self._ui = self.ui_fabrik()
            return self._ui

    # ---- Schalter ----
    def _speichern(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        t = self.dir / "schalter.tmp"
        t.write_text(json.dumps(self.cfg, ensure_ascii=False), encoding="utf-8")
        t.replace(self.dir / "schalter.json")

    def schalten(self, an: bool | None = None, sperren: list | None = None) -> dict:
        with self.lk:
            if an is not None:
                self.cfg["an"] = bool(an)
            if sperren is not None:
                self.cfg["sperren"] = [str(x).strip()[:60] for x in sperren if len(str(x).strip()) >= 2][:100]
            self._speichern()
        self.start()
        return self.stand()

    def stand(self) -> dict:
        laeuft = bool(self.faden and self.faden.is_alive())
        return {"moeglich": NT or self._ui is not None, "an": self.cfg["an"], "zustand": self.zustand if laeuft else "aus", "fehler": self.fehler, "sperren": self.cfg["sperren"],
                "zeigen": self.demo["name"] if self.demo else "", "schritte": len(self.demo["schritte"]) if self.demo else 0}

    def start(self) -> None:
        with self.lk:
            if (self.cfg["an"] or self.demo) and not (self.faden and self.faden.is_alive()):
                self.faden = threading.Thread(target=self._lauf, name="jarvis-lernen", daemon=True)
                self.faden.start()

    # ---- Beobachten ----
    def _lauf(self) -> None:
        self.zustand, self.fehler, letzte_pw, geprueft = "lernt", "", 0.0, 0.0
        try:
            ui = self.ui
            ui.ereignisse()  # was schon gedrückt ist, zählt nicht
            while self.cfg["an"] or self.demo:
                if time.time() - geprueft > 1:  # Anzeige in der Kopfzeile: gerade ein gesperrtes Fenster vorn?
                    geprueft, f = time.time(), ui.vordergrund()
                    self.zustand = "pausiert" if gesperrt(f["exe"], f["titel"], self.cfg["sperren"]) else "lernt"
                    if self.demo and self.zustand == "lernt":
                        self._feld_merken(ui, False)  # schon beim Tippen: nach „OK“ ist das Feld oft weg
                for e in ui.ereignisse():
                    try:
                        letzte_pw = self._ereignis(ui, e, letzte_pw)
                    except Exception as exc:  # noqa: BLE001 - ein Klick ins Leere ist kein Grund aufzuhören
                        self.fehler = str(exc)[:200]
                time.sleep(0.02)
        except Exception as exc:  # noqa: BLE001
            self.fehler = str(exc)[:200] or type(exc).__name__
            self.log(f"[Lernen] {self.fehler}")
        self.zustand = "aus"

    def _ereignis(self, ui, was: str, letzte_pw: float) -> float:
        f = ui.vordergrund()
        jetzt = time.time()
        if gesperrt(f["exe"], f["titel"], self.cfg["sperren"]) or f["exe"].lower() in ("?", "jarvis", "explorer") and not f["titel"] or "jarvis" in f["titel"].lower():
            self.zustand = "pausiert"
            return letzte_pw
        if self.demo:
            self._feld_merken(ui)
        if was == "klick":
            el = ui.punkt()
            if not el:
                return letzte_pw
            if el.get("pw"):
                self.zustand = "pausiert"
                return jetzt
            s = sauber(el, f["exe"])
            if not s or not (s["n"] or s["id"] or s["t"] in _ART_DE):
                return letzte_pw
            ev = {"z": round(jetzt, 1), "p": f["exe"], "a": "klick", **s}
        else:
            if jetzt - letzte_pw < 30 or (was == "enter" and (ui.fokus() or {}).get("pw")):
                return letzte_pw  # rund um ein Passwortfeld gar nichts
            ev = {"z": round(jetzt, 1), "p": f["exe"], "a": "taste", "k": was}
        if jetzt - letzte_pw < 30:
            return letzte_pw
        self.zustand = "lernt"
        if self.demo:
            self.demo["schritte"].append(ev)
            self.demo["schritte"] = self.demo["schritte"][-200:]
            if ev.get("t") in ("Edit", "Document", "ComboBox"):
                self.demo["feld"] = (ev, ui.feldwert())
        if self.cfg["an"]:
            self.dir.mkdir(parents=True, exist_ok=True)
            with self.lk, (self.dir / "ereignisse.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
            self.zahl_neu += 1
        return letzte_pw

    def _feld_merken(self, ui, zu: bool = True) -> None:
        """Vormachen: Was am Ende im Feld steht, gehört zum Schritt (nur hier, nie beim Lernen im Hintergrund)."""
        d = self.demo
        if not d or not d.get("feld"):
            return
        ev, vorher = d["feld"]
        if zu:
            d["feld"] = None
        try:
            w = ui.feldwert()
        except Exception:  # noqa: BLE001 - Feld ist schon weg
            return
        if w and w != vorher and len(w) <= 300 and not re.search(r"\b[A-Z]{2}\d{2}(?: ?\w{4}){3,}|\b(?:\d[ -]?){13,19}\b", w):  # keine IBAN/Karten
            ev["wert"] = w

    def _lesen(self) -> list[dict]:
        f = self.dir / "ereignisse.jsonl"
        ab, out = time.time() - TAGE * 86400, []
        with self.lk:
            try:
                zeilen = f.read_text(encoding="utf-8").splitlines()
            except OSError:
                return []
            for z in zeilen:
                try:
                    e = json.loads(z)
                    if e["z"] >= ab:
                        out.append(e)
                except (ValueError, KeyError, TypeError):
                    continue
            out = out[-20000:]
            if len(out) < len(zeilen) * 0.8:
                f.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in out), encoding="utf-8")
        return out

    def ernte(self) -> dict:
        """Erkannte Abläufe und benutzte Knöpfe je Programm. Nur das geht an den eigenen Server."""
        n = self.zahl_neu
        if self.ernte_cache[0] != n:
            ev = self._lesen()
            prof: dict[str, Counter] = defaultdict(Counter)
            for e in ev:
                if e.get("a") == "taste" or e.get("n"):
                    prof[e["p"]][schritt_text(e).split(": ", 1)[1]] += 1
            self.ernte_cache = (n, {"ablaeufe": ablaeufe(ev), "profil": {p: [[k, z] for k, z in c.most_common(40)] for p, c in prof.items() if sum(c.values()) >= 5}, "ereignisse": len(ev)})
        return {**self.ernte_cache[1], **self.stand()}

    def vergessen(self, programm: str = "") -> int:
        with self.lk:
            ev = self._lesen()
            rest = [e for e in ev if programm and e["p"].lower() != programm.lower()]
            f = self.dir / "ereignisse.jsonl"
            if f.exists():
                f.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rest), encoding="utf-8")
            self.zahl_neu += 1
        return len(ev) - len(rest)

    # ---- Vormachen ----
    def zeigen(self, was: str, name: str = "") -> dict:
        if was == "start":
            self.ui  # noqa: B018 - meldet sofort, wenn es hier nicht geht
            self.demo = {"name": name[:120] or "Ablauf", "schritte": [], "feld": None}
            self.start()
            return {"ok": True}
        d = self.demo
        if not d:
            return {"fehler": "Gerade wird nichts vorgemacht."}
        if was == "fertig":
            self._feld_merken(self.ui)
        self.demo = None
        return {"ok": True, "name": d["name"], "schritte": [{k: v for k, v in e.items() if k != "z" and v} for e in d["schritte"]] if was == "fertig" else []}

    # ---- Bedienen ----
    def _finde(self, name: str) -> dict:
        q = re.sub(r"[^a-z0-9äöüß]+", "", name.lower())
        fs = [f for f in self.ui.fenster() if "jarvis" not in f["titel"].lower()]
        if not q:
            v = self.ui.vordergrund()
            return next((f for f in fs if f["h"] == v["h"]), None) or (_ for _ in ()).throw(RuntimeError("Es ist kein Programm offen."))

        def norm(s: str) -> str:
            return re.sub(r"[^a-z0-9äöüß]+", "", s.lower())
        t = [f for f in fs if q in (norm(f["exe"]), norm(f["titel"]))] or [f for f in fs if q in norm(f["titel"]) or q in norm(f["exe"])] \
            or [f for f in fs if len(norm(f["exe"])) > 3 and norm(f["exe"]) in q]
        if not t:
            raise RuntimeError(f"„{name}“ ist nicht offen.")
        return t[0]

    def _pruefen(self, f: dict) -> None:
        if gesperrt(f["exe"], f["titel"], self.cfg["sperren"]):
            raise RuntimeError("Dieses Fenster ist für mich gesperrt (Bank, Bezahlen, Passwörter oder deine Sperrliste).")
        if f["exe"].lower() in _NIE_BEDIENEN:
            raise RuntimeError(f"{f['exe']} bediene ich nicht über das Fenster.")
        if f["exe"] == "?":
            raise RuntimeError("Dieses Programm läuft mit Admin-Rechten, da komme ich nicht heran.")

    def sehen(self, programm: str) -> dict:
        f = self._finde(programm)
        self._pruefen(f)
        d = self.ui.lesen(f["h"])
        if d.get("pw"):
            raise RuntimeError("Hier ist ein Passwortfeld offen. Bitte melde dich selbst an, dann mache ich weiter.")
        self.gesehen = {"f": f, "el": {e["i"]: e for e in d["elemente"]}}
        return {"fenster": f["titel"], "programm": f["exe"], "h": f["h"], "elemente": d["elemente"]}

    def _warten(self) -> None:
        """Der Nutzer geht vor: erst tippen oder klicken, wenn Maus und Tastatur kurz ruhen."""
        ende = time.time() + 45
        while self.ui.letzte_eingabe() < 1.2:
            if time.time() > ende:
                raise RuntimeError("Du benutzt den PC gerade, ich wollte nicht dazwischenfunken.")
            time.sleep(0.2)

    def bedienen(self, a: dict) -> dict:
        g = getattr(self, "gesehen", None)
        if not g:
            raise RuntimeError("Erst das Fenster ansehen.")
        f = next((x for x in self.ui.fenster() if x["h"] == g["f"]["h"]), None)
        if not f:
            raise RuntimeError("Das Fenster ist zu.")
        self._pruefen(f)
        ok = bool(a.get("ok"))
        if a.get("taste"):
            k = str(a["taste"]).lower().replace("strg", "ctrl").replace("umschalt", "shift").replace("entf", "delete").replace(" ", "")
            if not _TASTEN_OK.match(k):
                raise RuntimeError(f"Die Taste „{k}“ gibt es nicht oder sie ist gesperrt.")
            vorn = next((e for e in g["el"].values() if e.get("fokus")), {})
            if not ok and (heikel("", k) or k in ("enter", "space") and heikel(vorn.get("n", ""))):
                return {"heikel": f"Taste {k}" + (f" auf „{vorn['n']}“" if vorn.get("n") else "")}
            self._warten()
            if not self.ui.nach_vorn(f["h"]):
                raise RuntimeError("Das Fenster lässt sich gerade nicht nach vorn holen.")
            self.ui.taste(k)
            return {"ok": True, "schritt": {"p": f["exe"], "a": "taste", "k": k}}
        e = g["el"].get(int(a.get("i", -1)))
        if not e:
            raise RuntimeError("Dieses Element gibt es nicht.")
        if e.get("pw"):
            raise RuntimeError("Passwörter gibst du bitte selbst ein.")
        s = {"p": f["exe"], "a": "klick", "t": e["t"], "n": e["n"][:80], "id": e.get("id", "")}
        if a.get("text") is not None:
            text = str(a["text"])[:4000]
            r = self.ui.tun(e["i"], "text", e["n"], text)
            if r.get("tippen"):
                self._warten()
                if not self.ui.nach_vorn(f["h"]):
                    raise RuntimeError("Das Fenster lässt sich gerade nicht nach vorn holen.")
                self.ui.tun(e["i"], "fokus", e["n"])
                self.ui.tippen(text)
            return {"ok": True, "schritt": {**s, "wert": text[:200]}}
        if not ok and heikel(e["n"]):
            return {"heikel": f"{_ART_DE.get(e['t'], e['t'])} „{e['n'][:80]}“"}
        self._warten()
        self.ui.tun(e["i"], "klick", e["n"])
        return {"ok": True, "schritt": s}

    def aktion(self, a: dict) -> dict:
        op = str(a.get("op") or "")
        if op == "stand":
            return self.stand()
        if op == "schalten":
            return self.schalten(a.get("an"), a.get("sperren"))
        if op == "ernte":
            return self.ernte()
        if op == "vergessen":
            return {"ok": True, "weg": self.vergessen(str(a.get("programm") or ""))}
        if op == "zeigen":
            return self.zeigen(str(a.get("was") or "start"), str(a.get("name") or ""))
        if op == "fenster":
            return {"fenster": [{"titel": f["titel"][:120], "programm": f["exe"]} for f in self.ui.fenster() if not gesperrt(f["exe"], f["titel"], self.cfg["sperren"])][:40]}
        if op == "sehen":
            return self.sehen(str(a.get("programm") or ""))
        if op == "bedienen":
            return self.bedienen(a)
        return {"fehler": "Unbekannte Aktion"}
