"""Programme bedienen und beim Zuschauen lernen (läuft im HUD-Dienst auf dem Windows-PC, Nachschlagen/Muster auch auf dem Server).

Drei Teile:
  - WinUI: liest Knöpfe, Menüs und Felder eines Fensters über die Windows-Bedienungshilfen (UI Automation) und bedient sie. Dafür läuft ein
    PowerShell-Helfer mit, es muss nichts installiert werden.
  - Beobachter: merkt sich, welche Knöpfe und Tastenkürzel in welchem Programm benutzt werden. Startet nur, wenn es eingeschaltet ist.
  - ablaeufe(): findet daraus wiederkehrende Abläufe, auch über mehrere Programme und mit Zwischendurch-Wechseln.

Datenschutz: nie aufgezeichnet werden getippte Texte, Passwortfelder, Fenstertitel, Listen- und Link-Inhalte sowie alles in gesperrten Fenstern
(Bank, Bezahlen, Passwort-Manager, privates Surfen, eigene Sperrliste). Die Aufzeichnung bleibt auf dem PC, der eigene Jarvis-Server bekommt nur
fertig erkannte Abläufe. Nur wenn der Nutzer ausdrücklich etwas vormacht („Ich zeige dir …“), werden auch Feldinhalte dieser Vorführung gemerkt.

Bedienen im Hintergrund (Vorbild: Freefall, github.com/walidboulanouar/freefall, MIT; hier eigener Code): Knöpfe über die Bedienungshilfen, sonst Nachrichten
direkt an das Zielfenster. Die Maus des Nutzers bewegt sich nicht und sein Fenster bleibt vorn. Nur was so nicht geht (Kürzel wie Strg+S, manche Programme),
macht Jarvis kurz im Vordergrund, sobald Maus und Tastatur ruhen. Dazu Zeiger und Ja/Nein auf dem Bildschirm, Tastenkürzel zum Sprechen, zweimal Esc stoppt.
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
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

NT = os.name == "nt"
TAGE = 14
PAUSE_SITZUNG = 300
MIN_MAL = 3

# Fenster, in denen weder gelernt noch bedient wird (Titel oder Programmname)
_SPERRE = re.compile(
    r"(?<!daten)(?<!data)bank|sparkasse|volksbank|raiffeisen|commerzbank|\bing\b|\bdkb\b|comdirect|\bn26\b|revolut|\bc24\b|paypal|klarna|\bstripe\b|giropay|\bwero\b|kreditkart|credit ?card|"
    r"elster|finanzamt|depot|trade ?republic|scalable|binance|coinbase|bitpanda|\bkraken\b|wallet|ledger live|metamask|starmoney|finanzblick|wiso|überweis|"
    r"passw[oö]r|kennwort|password|keepass|bitwarden|1password|lastpass|dashlane|nordpass|proton ?pass|enpass|authenticator|anmelden bei|sign in to|windows-sicherheit|windows security|"
    r"inprivate|inkognito|incognito|privates? (?:surfen|fenster|browsing)|private browsing|tor browser", re.I)
# Kasse im Laden: nie mitlernen. Bedienen ja, aber der Kaufknopf fragt jedes Mal und Kartenfelder füllt Jarvis nie aus.
_KASSE = re.compile(r"checkout|zur kasse|bezahl|payment|bestellung (?:prüfen|abschließen)|place (?:your )?order", re.I)
_KARTE = re.compile(r"karten-?\s?(?:nummer|nr)|card.?number|\bcv[vc]\b|cvc2|prüf(?:ziffer|nummer)|security code|\biban\b|gültig bis|ablaufdatum|expir|kennwort|passwor[dt]|\bpin\b|\btan\b", re.I)
# Hier schickt die Eingabetaste eine Nachricht ab
_MESSENGER = re.compile(r"whatsapp|telegram|discord|signal|slack|\bteams\b|messenger|skype|threema|element", re.I)
_JA_KNOPF = re.compile(r"^\s*(?:ja|ok|okay|yes|weiter|fortfahren|bestätigen|confirm|continue|alle|ja, alle|yes to all)\s*[.!]?\s*$", re.I)
_SPERRE_EXE = {"keepass", "keepassxc", "bitwarden", "1password", "credentialuibroker", "consent", "lockapp", "logonui", "starmoney", "electrum", "exodus"}
# Programme, die Jarvis nicht bedient: darüber ließe sich alles ausführen (dafür gibt es eigene Werkzeuge mit Rückfrage)
_NIE_BEDIENEN = {"cmd", "powershell", "pwsh", "powershell_ise", "windowsterminal", "openconsole", "conhost", "wt", "regedit", "mmc", "taskmgr", "gpedit", "secpol", "wscript", "mshta", "bash", "wsl"}
_BROWSER = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "iexplore"}
_HEIKEL = re.compile(
    r"lösch|entfern|delete|remove|papierkorb|\bsend|absend|abschick|senden|veröffentl|publish|\bpost(?:en)?\b|teilen|\bshare\b|kauf|\bbuy\b|bestell|\border\b|bezahl|\bpay\b|"
    r"überweis|formatier|installier|install\b|zurücksetz|\breset\b|nicht speichern|don.?t save|verwerf|discard|überschreib|ersetzen|replace|kündig|abmeld|"
    r"\bzahlen\b|zahlungspflichtig|abonnier|subscribe|unterschr|signier|\btransfer\b|"
    r"sign out|log ?out|freigeben|zustimm|akzeptier|\baccept\b|\bagree\b|drucken|\bprint\b|hochladen|\bupload\b|hinunterfahren|herunterfahren|neu starten|"
    # wie Freefall: Aktionen am PC selbst und Freigaben (Zugriff erlauben oder ablehnen) nie ohne Ja
    r"\brestart\b|\bshut ?down\b|force quit|end task|task beenden|sofort beenden|energie sparen|ruhezustand|\bhibernate\b|power off|neustart|"
    r"erlaub|zulass|\ballow\b|\bgrant\b|\bdeny\b|verweiger|(?<!schnell)(?<!fern)zugriff", re.I)
# wie Freefall 0.6: dieselben Aktionen in Programmen mit anderer Oberflächen-Sprache (Polnisch, Tschechisch, Französisch, Spanisch, Portugiesisch, Italienisch, Niederländisch, Türkisch)
_HEIKEL_FREMD = re.compile(
    r"\busu[nń]|\bwy[sś]lij|\bkup\b|\bzap[lł]a[cć]|\bzam[oó]w|\bwyczy[sś][cć]|\bzainstaluj|\bodinstaluj|\bsmaza|\bodstran|\bodeslat|\bkoupit|\bzaplatit|"
    r"\bsupprim|\benvoyer|\bacheter|\bcommander\b|\bpayer\b|\beffacer|\bpublier|\bd[eé]sinstaller|\bsuprimir|\beliminar?\b|\bborrar|\benviar|\bcomprar|\bpagar|\bpublicar|\bdesinstalar|"
    r"\bexcluir|\bapagar|\binviar?\b|\bcancella(?:re)?\b|\bacquista|\bpaga(?:re)?\b|\bpubblica|\bdisinstalla|\bverwijder|\bverzend|\bverstuur|\bbetalen|\bkopen\b|"
    r"\bsil(?:mek)?\b|\bg[oö]nder|\bsat[iı]n al|\b[oö]de(?:me)?\b", re.I)
_TASTEN_OK = re.compile(r"^(?:(?:ctrl|alt|shift)\+){0,3}(?:[a-z0-9]|f(?:[1-9]|1[0-2])|enter|tab|esc|space|backspace|delete|up|down|left|right|home|end|pageup|pagedown|[+\-.,/])$")
_NAME_ARTEN = {"Button", "MenuItem", "CheckBox", "RadioButton", "SplitButton", "ComboBox", "Edit", "TabItem", "MenuBar", "ToolBar", "Slider", "Spinner"}
_ART_DE = {"Button": "Knopf", "MenuItem": "Menü", "CheckBox": "Häkchen", "RadioButton": "Auswahl", "SplitButton": "Knopf", "ComboBox": "Auswahlliste", "Edit": "Feld", "TabItem": "Reiter",
           "ListItem": "Listeneintrag", "DataItem": "Tabellenzeile", "TreeItem": "Baumeintrag", "Hyperlink": "Link", "Document": "Dokument", "Slider": "Regler", "Spinner": "Zahlenfeld"}


def gesperrt(exe: str, titel: str, eigene: list | None = None, lernen: bool = True) -> bool:
    e = (exe or "").lower().removesuffix(".exe")
    if e in _SPERRE_EXE or _SPERRE.search(f"{exe} {titel}") or lernen and _KASSE.search(titel or ""):
        return True
    return any(x and (x.lower() == e or x.lower() in (titel or "").lower()) for x in eigene or [])


def fremde_schrift(name: str) -> bool:
    """Beschriftung in einer Schrift, für die es hier keine Wortliste gibt (Kyrillisch, Chinesisch, Arabisch …): lieber fragen als raten."""
    b = [c for c in str(name or "") if c.isalpha()]
    return bool(b) and sum("LATIN" not in unicodedata.name(c, "LATIN") for c in b) * 2 > len(b)


def heikel(name: str, taste: str = "") -> bool:
    """Schritt, den Jarvis nie ohne Ja macht."""
    return bool(_HEIKEL.search(name or "") or _HEIKEL_FREMD.search(name or "")) or "delete" in (taste or "").split("+") or taste in ("alt+f4", "ctrl+p", "ctrl+enter")


def _heikel_wort(text: str) -> re.Match | None:
    return _HEIKEL.search(text) or _HEIKEL_FREMD.search(text)


GESTOPPT = "Gestoppt, wie gewünscht (zweimal Esc)."
_KUERZEL_OK = re.compile(r"^(?:(?:(?:ctrl|alt|win)\+)(?:(?:ctrl|alt|shift|win)\+){0,2}(?:[a-z0-9]|space|f(?:[1-9]|1[0-2]))|f(?:[1-9]|1[0-2]))$")
_TASTE_DE = {"strg": "ctrl", "steuerung": "ctrl", "control": "ctrl", "umschalt": "shift", "umschalttaste": "shift", "hochstell": "shift", "windows": "win", "windowstaste": "win", "entf": "delete", "entfernen": "delete",
             "leertaste": "space", "leer": "space", "eingabe": "enter", "eingabetaste": "enter", "return": "enter", "escape": "esc", "tabulator": "tab", "rücktaste": "backspace", "backspace": "backspace", "löschtaste": "backspace",
             "pos1": "home", "ende": "end", "bildauf": "pageup", "bildab": "pagedown", "hoch": "up", "oben": "up", "runter": "down", "unten": "down", "links": "left", "rechts": "right", "plus": "+", "minus": "-"}


def taste_norm(k: str) -> str:
    """„Strg + Umschalt + T“, „Steuerung S“ -> ctrl+shift+t"""
    k = re.sub(r"\b(bild) (auf|ab)\b", r"\1\2", k.lower().strip())
    plus = k.endswith("+") and len(k) > 1
    teile = [_TASTE_DE.get(t, t) for t in re.split(r"[\s+]+", k.rstrip("+") if plus else k) if t] + (["+"] if plus else [])
    return "+".join(teile) or k


def kuerzel_norm(k: str) -> str:
    return "" if k.strip().lower() in ("", "aus", "keins", "kein") else taste_norm(k)


def _wort(s: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", "", s.lower())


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
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase, System.Web.Extensions, System.Windows.Forms, System.Drawing
Add-Type -ReferencedAssemblies UIAutomationClient, UIAutomationTypes, WindowsBase, System.Web.Extensions, System.Core, System.Windows.Forms, System.Drawing -TypeDefinition @'
using System; using System.Collections.Generic; using System.Runtime.InteropServices; using System.Threading;
using System.Windows.Automation; using System.Web.Script.Serialization;
public static class JProg {
  [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")] static extern bool GetCursorPos(out P p);
  [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] static extern void mouse_event(uint f, uint x, uint y, uint d, UIntPtr e);
  [StructLayout(LayoutKind.Sequential)] public struct P { public int X; public int Y; }
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out R r);
  [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr h, ref P p);
  [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(P p);
  [DllImport("user32.dll")] static extern IntPtr ChildWindowFromPointEx(IntPtr h, P p, uint f);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr h, uint m, IntPtr w, IntPtr l, uint f, uint ms, out IntPtr r);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] static extern bool GetGUIThreadInfo(uint t, ref GTI g);
  [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr dc, uint f);
  [DllImport("user32.dll")] static extern uint MapVirtualKey(uint c, uint t);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, System.Text.StringBuilder s, int n);
  [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int i);
  [StructLayout(LayoutKind.Sequential)] public struct R { public int L; public int T; public int Re; public int B; }
  [StructLayout(LayoutKind.Sequential)] public struct GTI { public int cb; public int fl; public IntPtr act; public IntPtr foc; public IntPtr cap; public IntPtr menu; public IntPtr mov; public IntPtr car; public R rc; }
  static IntPtr zuletzt = IntPtr.Zero;   // Unterfenster des letzten Hintergrund-Klicks: dorthin gehen Tasten, wenn das Programm keinen Fokus meldet
  static string Klasse(IntPtr h) { System.Text.StringBuilder s = new System.Text.StringBuilder(200); GetClassName(h, s, 200); return s.ToString(); }
  static uint Pid(IntPtr h) { uint p; GetWindowThreadProcessId(h, out p); return p; }
  static IntPtr Lage(int x, int y) { return new IntPtr((int)(((uint)(y & 0xFFFF) << 16) | (uint)(x & 0xFFFF))); }
  static IntPtr Unter(IntPtr h, int x, int y) {   // tiefstes Unterfenster an der Stelle, auch wenn das Fenster verdeckt ist
    for (int i = 0; i < 20; i++) { P p; p.X = x; p.Y = y; ScreenToClient(h, ref p); IntPtr k = ChildWindowFromPointEx(h, p, 7); if (k == IntPtr.Zero || k == h) break; h = k; } return h; }
  static void Klick(IntPtr top, int x, int y) {
    IntPtr h = Unter(top, x, y); P p; p.X = x; p.Y = y; ScreenToClient(h, ref p); IntPtr l = Lage(p.X, p.Y); zuletzt = h;
    if ((GetWindowLong(h, -16) & 0x20) != 0 && Klasse(h).ToLower().Contains("edit")) throw new Exception("Passwortfeld: das macht der Nutzer selbst");
    // Solche Programme prüfen selbst, ob ihr Knopf an der Stelle oben liegt, und lassen den Klick sonst stillschweigend fallen
    P s; s.X = x; s.Y = y; if (Klasse(h).StartsWith("WindowsForms") && WindowFromPoint(s) != h) throw new Exception("HG: Dieses Programm nimmt verdeckt keine Klicks an");
    if (!PostMessage(h, 0x200, IntPtr.Zero, l)) throw new Exception("HG: Das Fenster nimmt keine Klicks im Hintergrund an");
    PostMessage(h, 0x201, new IntPtr(1), l); Thread.Sleep(30); PostMessage(h, 0x202, IntPtr.Zero, l); }
  static IntPtr Fokusfenster(IntPtr top) {
    uint pid; uint t = GetWindowThreadProcessId(top, out pid); GTI g = new GTI(); g.cb = Marshal.SizeOf(typeof(GTI));
    if (GetGUIThreadInfo(t, ref g)) { if (g.foc != IntPtr.Zero && Pid(g.foc) == pid) return g.foc; if (g.car != IntPtr.Zero && Pid(g.car) == pid) return g.car; }
    if (zuletzt != IntPtr.Zero && Pid(zuletzt) == pid) return zuletzt;
    throw new Exception("HG: Im Hintergrund ist kein Feld gewählt"); }
  static void Zeichen(IntPtr h, string text) { foreach (char c in text.Replace("\r\n", "\n")) { PostMessage(h, 0x102, new IntPtr(c == '\n' ? 13 : (int)c), new IntPtr(1)); } }
  static object TasteHg(long top, int vk) {
    IntPtr h = Fokusfenster(new IntPtr(top)); int sc = (int)MapVirtualKey((uint)vk, 0) << 16; if (vk >= 33 && vk <= 46) sc |= 1 << 24;
    if (!PostMessage(h, 0x100, new IntPtr(vk), new IntPtr(1 | sc))) throw new Exception("HG: Das Fenster nimmt keine Tasten im Hintergrund an");
    Thread.Sleep(20); PostMessage(h, 0x101, new IntPtr(vk), new IntPtr(unchecked((int)0xC0000001) | sc)); return Gut(); }
  static Dictionary<string, object> Gut() { Dictionary<string, object> r = new Dictionary<string, object>(); r["ok"] = true; return r; }
  static object Scroll(long top, int schritte) {   // + = runter
    IntPtr h = new IntPtr(top); R r; GetWindowRect(h, out r); int x = (r.L + r.Re) / 2, y = (r.T + r.B) / 2; IntPtr u = Unter(h, x, y);
    if (!Klasse(u).StartsWith("Chrome_")) {
      AutomationElement best = null; double groesse = 0;
      try { foreach (AutomationElement e in AutomationElement.FromHandle(h).FindAll(TreeScope.Descendants, new PropertyCondition(AutomationElement.IsScrollPatternAvailableProperty, true))) {
        object q; if (!e.TryGetCurrentPattern(ScrollPattern.Pattern, out q) || !((ScrollPattern)q).Current.VerticallyScrollable) continue;
        System.Windows.Rect b = e.Current.BoundingRectangle; if (!b.IsEmpty && b.Width * b.Height > groesse) { groesse = b.Width * b.Height; best = e; } } } catch (Exception) { best = null; }
      if (best != null) { try { ScrollPattern sp = (ScrollPattern)best.GetCurrentPattern(ScrollPattern.Pattern); int n = Math.Max(1, Math.Abs(schritte) / 3);
        for (int i = 0; i < n; i++) sp.ScrollVertical(schritte > 0 ? ScrollAmount.LargeIncrement : ScrollAmount.LargeDecrement); return Gut(); } catch (Exception) {} } }
    int m = schritte > 0 ? 1 : -1; for (int i = 0; i < Math.Abs(schritte); i++) { if (!PostMessage(u, 0x20A, new IntPtr((int)((uint)(short)(-120 * m) << 16)), Lage(x, y))) throw new Exception("Das Fenster lässt sich nicht scrollen"); Thread.Sleep(12); }
    return Gut(); }
  static object Foto(long top) {
    IntPtr h = new IntPtr(top); R r; GetWindowRect(h, out r); int b = r.Re - r.L, ho = r.B - r.T; if (b < 40 || ho < 40) throw new Exception("Das Fenster ist zu klein");
    using (System.Drawing.Bitmap bm = new System.Drawing.Bitmap(b, ho)) {
      using (System.Drawing.Graphics g = System.Drawing.Graphics.FromImage(bm)) { IntPtr dc = g.GetHdc(); try { PrintWindow(h, dc, 2); } finally { g.ReleaseHdc(dc); } }
      int c0 = bm.GetPixel(b / 2, ho / 2).ToArgb(); bool leer = true; for (int i = 1; i < 24 && leer; i++) for (int k = 1; k < 24 && leer; k++) if (bm.GetPixel(b * i / 24, ho * k / 24).ToArgb() != c0) leer = false;
      if (leer) throw new Exception("Von diesem Fenster bekomme ich kein Bild");
      double f = Math.Min(1.0, 1568.0 / Math.Max(b, ho)); using (System.Drawing.Bitmap kl = new System.Drawing.Bitmap(bm, Math.Max(1, (int)(b * f)), Math.Max(1, (int)(ho * f)))) using (System.IO.MemoryStream ms = new System.IO.MemoryStream()) {
        kl.Save(ms, System.Drawing.Imaging.ImageFormat.Jpeg); Dictionary<string, object> d = Gut(); d["jpg"] = Convert.ToBase64String(ms.ToArray()); d["x"] = r.L; d["y"] = r.T; d["b"] = b; d["h"] = ho; return d; } } }
  static object Ort(int i) { if (i < 0 || i >= liste.Count) throw new Exception("Element gibt es nicht mehr"); System.Windows.Rect r = liste[i].Current.BoundingRectangle; if (r.IsEmpty) throw new Exception("Nicht sichtbar");
    Dictionary<string, object> d = Gut(); d["x"] = (int)(r.X + r.Width / 2); d["y"] = (int)(r.Y + r.Height / 2); return d; }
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
  static object Tun(int i, string was, string text, string name, bool hg, long top) {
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
      if (hg) {
        IntPtr f = new IntPtr(c.NativeWindowHandle); if (f == IntPtr.Zero) throw new Exception("HG: Dieses Feld geht nur im Vordergrund");
        if ((GetWindowLong(f, -16) & 0x20) != 0 && Klasse(f).ToLower().Contains("edit")) throw new Exception("Passwortfeld: das macht der Nutzer selbst");
        string vor = Wert(e); IntPtr egal; SendMessageTimeout(f, 0xB1, IntPtr.Zero, new IntPtr(-1), 2, 1500, out egal); Zeichen(f, text);
        for (int w = 0; w < 50; w++) { Thread.Sleep(60); string nun = Wert(e); if (nun != vor || nun.TrimEnd() == text.TrimEnd()) { Thread.Sleep(150); r["wert"] = Wert(e); return r; } }
        throw new Exception("HG: Der Text ist im Hintergrund nicht angekommen"); }
      try { e.SetFocus(); } catch (InvalidOperationException) { Maus(e); } r["tippen"] = true; return r; }
    // Klick: in einem eigenen Faden, denn Invoke wartet, solange ein Dialog offen ist
    Exception fehler = null; bool fertig = false;
    Thread th = new Thread(delegate() { try {
      object q;
      if (e.TryGetCurrentPattern(InvokePattern.Pattern, out q)) ((InvokePattern)q).Invoke();
      else if (e.TryGetCurrentPattern(TogglePattern.Pattern, out q)) ((TogglePattern)q).Toggle();
      else if (e.TryGetCurrentPattern(SelectionItemPattern.Pattern, out q)) ((SelectionItemPattern)q).Select();
      else if (e.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out q)) { ExpandCollapsePattern x = (ExpandCollapsePattern)q; if (x.Current.ExpandCollapseState == ExpandCollapseState.Expanded) x.Collapse(); else x.Expand(); }
      else if (hg) { P z = Mitte(e); Klick(new IntPtr(top), z.X, z.Y); }
      else Maus(e); } catch (Exception ex) { fehler = ex; } fertig = true; });
    th.IsBackground = true; th.SetApartmentState(ApartmentState.MTA); th.Start(); th.Join(4000);
    if (fertig && fehler != null) throw fehler; return r; }
  static P Mitte(AutomationElement e) {
    System.Windows.Point p; if (!e.TryGetClickablePoint(out p)) { System.Windows.Rect r = e.Current.BoundingRectangle; if (r.IsEmpty) throw new Exception("Nicht sichtbar"); p = new System.Windows.Point(r.X + r.Width / 2, r.Y + r.Height / 2); }
    P z; z.X = (int)p.X; z.Y = (int)p.Y; return z; }
  static void Maus(AutomationElement e) { P z = Mitte(e); MausP(z.X, z.Y); }
  static void MausP(int x, int y) {
    P alt; GetCursorPos(out alt); SetCursorPos(x, y); Thread.Sleep(40); mouse_event(2, 0, 0, 0, UIntPtr.Zero); mouse_event(4, 0, 0, 0, UIntPtr.Zero); Thread.Sleep(60); SetCursorPos(alt.X, alt.Y); }
  public static void Lauf() {
    SetProcessDPIAware(); JavaScriptSerializer js = new JavaScriptSerializer(); js.MaxJsonLength = 20000000; Console.Out.WriteLine("{\"bereit\":true}"); Console.Out.Flush();
    string z; while ((z = Console.In.ReadLine()) != null) {
      object r; try {
        Dictionary<string, object> a = js.Deserialize<Dictionary<string, object>>(z); string op = (string)a["op"];
        if (op == "punkt") r = Punkt(); else if (op == "feld") r = Feld(); else if (op == "fokus") r = Fokus();
        else if (op == "lesen") r = Lesen(Convert.ToInt64(a["h"]), Convert.ToInt32(a["max"]));
        else if (op == "ort") r = Ort(Convert.ToInt32(a["i"]));
        else if (op == "foto") r = Foto(Convert.ToInt64(a["h"]));
        else if (op == "scroll") r = Scroll(Convert.ToInt64(a["h"]), Convert.ToInt32(a["n"]));
        else if (op == "taste") r = TasteHg(Convert.ToInt64(a["h"]), Convert.ToInt32(a["vk"]));
        else if (op == "zeichen") { Zeichen(Fokusfenster(new IntPtr(Convert.ToInt64(a["h"]))), (string)a["text"]); r = Gut(); }
        else if (op == "klickp") { int x = Convert.ToInt32(a["x"]), y = Convert.ToInt32(a["y"]); if ((bool)a["hg"]) Klick(new IntPtr(Convert.ToInt64(a["h"])), x, y); else MausP(x, y); r = Gut(); }
        else if (op == "zeig") { JZeig.Zeige(Convert.ToInt32(a["x"]), Convert.ToInt32(a["y"]), (string)a["text"], Convert.ToInt32(a["ms"])); r = Gut(); }
        else if (op == "zeig_weg") { JZeig.Weg(); r = Gut(); }
        else if (op == "frage") { JZeig.Frage((string)a["text"]); r = Gut(); }
        else if (op == "frage_weg") { JZeig.FrageWeg(); r = Gut(); }
        else if (op == "antwort") { Dictionary<string, object> d = Gut(); d["antwort"] = JZeig.antwort; r = d; }
        else r = Tun(Convert.ToInt32(a["i"]), (string)a["was"], (string)a["text"], (string)a["name"], (bool)a["hg"], Convert.ToInt64(a["h"]));
      } catch (Exception ex) { Dictionary<string, object> f = new Dictionary<string, object>(); f["fehler"] = ex.Message; r = f; }
      Console.Out.WriteLine(js.Serialize(r)); Console.Out.Flush(); } }
}
// Zeiger und Ja/Nein auf dem Bildschirm. Nimmt nie den Fokus, der Zeiger lässt Klicks durch.
public class JForm : System.Windows.Forms.Form {
  bool durch;
  public JForm(bool d) { durch = d; Text = "Jarvis"; FormBorderStyle = System.Windows.Forms.FormBorderStyle.None; ShowInTaskbar = false; TopMost = true; StartPosition = System.Windows.Forms.FormStartPosition.Manual;
    AutoScaleMode = System.Windows.Forms.AutoScaleMode.None; DoubleBuffered = true; Left = -9000; Top = -9000; }
  protected override bool ShowWithoutActivation { get { return true; } }
  protected override System.Windows.Forms.CreateParams CreateParams { get { System.Windows.Forms.CreateParams c = base.CreateParams; c.ExStyle |= 0x08000088; if (durch) c.ExStyle |= 0x80020; return c; } }
}
public static class JZeig {
  public static volatile string antwort = "";
  static JForm z, f; static System.Windows.Forms.Label ft; static string text = ""; static float k = 1f; static double vx, vy, zx, zy; static int schritt; static DateTime bis; static ManualResetEvent da = new ManualResetEvent(false);
  static System.Windows.Forms.Timer uhr; static bool an = false;
  static readonly System.Drawing.Color Cyan = System.Drawing.Color.FromArgb(56, 189, 248), Dunkel = System.Drawing.Color.FromArgb(10, 20, 34), Leer = System.Drawing.Color.FromArgb(1, 2, 3);
  static void Start() {
    lock (da) { if (!an) { an = true; Thread t = new Thread(Lauf); t.IsBackground = true; t.SetApartmentState(ApartmentState.STA); t.Start(); } }
    if (!da.WaitOne(8000)) throw new Exception("Die Anzeige startet nicht"); }
  static int S(double v) { return (int)Math.Round(v * k); }
  static void Lauf() {
    z = new JForm(true); z.BackColor = Leer; z.TransparencyKey = Leer; z.Paint += Malen; f = new JForm(false); f.BackColor = Dunkel;
    using (System.Drawing.Graphics g = z.CreateGraphics()) k = g.DpiX / 96f;
    ft = new System.Windows.Forms.Label(); ft.ForeColor = System.Drawing.Color.White; ft.Font = new System.Drawing.Font("Segoe UI", 11f); ft.Left = S(18); ft.Top = S(14); ft.Width = S(444); ft.Height = S(66); f.Controls.Add(ft);
    f.Width = S(480); f.Height = S(136); Knopf("Ja", "ja", 250, true); Knopf("Nein", "nein", 360, false);
    f.Paint += delegate(object o, System.Windows.Forms.PaintEventArgs e) { using (System.Drawing.Pen p = new System.Drawing.Pen(Cyan, S(2))) e.Graphics.DrawRectangle(p, 1, 1, f.Width - 3, f.Height - 3); };
    uhr = new System.Windows.Forms.Timer(); uhr.Interval = 16; uhr.Tick += delegate {
      if (DateTime.UtcNow > bis) { uhr.Stop(); z.Hide(); return; }
      if (schritt < 16) { schritt++; double a = 1 - Math.Pow(1 - schritt / 16.0, 3); z.Left = (int)(vx + (zx - vx) * a) - S(20); z.Top = (int)(vy + (zy - vy) * a) - S(20); } else uhr.Interval = 200; };
    IntPtr h1 = z.Handle, h2 = f.Handle; da.Set(); System.Windows.Forms.Application.Run(); }
  static void Knopf(string t, string wert, int x, bool haupt) {
    System.Windows.Forms.Button b = new System.Windows.Forms.Button(); b.Text = t; b.FlatStyle = System.Windows.Forms.FlatStyle.Flat; b.FlatAppearance.BorderColor = Cyan; b.Font = new System.Drawing.Font("Segoe UI", 10.5f, System.Drawing.FontStyle.Bold);
    b.BackColor = haupt ? Cyan : Dunkel; b.ForeColor = haupt ? Dunkel : System.Drawing.Color.White; b.Left = S(x); b.Top = S(86); b.Width = S(102); b.Height = S(36); b.TabStop = false;
    b.Click += delegate { antwort = wert; f.Hide(); }; f.Controls.Add(b); }
  static void Malen(object o, System.Windows.Forms.PaintEventArgs e) {
    System.Drawing.Graphics g = e.Graphics; using (System.Drawing.Pen p = new System.Drawing.Pen(Cyan, S(4))) g.DrawEllipse(p, S(4), S(4), S(32), S(32));
    using (System.Drawing.SolidBrush b = new System.Drawing.SolidBrush(Cyan)) g.FillEllipse(b, S(16), S(16), S(8), S(8));
    if (text != "") using (System.Drawing.Font fo = new System.Drawing.Font("Segoe UI", 10.5f, System.Drawing.FontStyle.Bold)) using (System.Drawing.SolidBrush d = new System.Drawing.SolidBrush(Dunkel)) using (System.Drawing.Pen p = new System.Drawing.Pen(Cyan, S(1.5))) {
      System.Drawing.Rectangle r = new System.Drawing.Rectangle(S(44), S(2), z.Width - S(46), z.Height - S(5)); g.FillRectangle(d, r); g.DrawRectangle(p, r);
      System.Windows.Forms.TextRenderer.DrawText(g, text, fo, new System.Drawing.Rectangle(r.X + S(8), r.Y + S(5), r.Width - S(16), r.Height - S(10)), System.Drawing.Color.White, Dunkel, System.Windows.Forms.TextFormatFlags.WordBreak); } }
  public static void Zeige(int x, int y, string t, int ms) {
    Start(); z.BeginInvoke((System.Windows.Forms.MethodInvoker)delegate {
      text = t.Length > 160 ? t.Substring(0, 160) : t; int b = S(40), h = S(40);
      if (text != "") using (System.Drawing.Font fo = new System.Drawing.Font("Segoe UI", 10.5f, System.Drawing.FontStyle.Bold)) { System.Drawing.Size m = System.Windows.Forms.TextRenderer.MeasureText(text, fo, new System.Drawing.Size(S(300), 9999), System.Windows.Forms.TextFormatFlags.WordBreak); b = S(44) + m.Width + S(22); h = Math.Max(S(40), m.Height + S(16)); }
      if (z.Visible) { vx = z.Left + S(20); vy = z.Top + S(20); } else { vx = x + S(60); vy = y + S(60); } zx = x; zy = y; schritt = 0; bis = DateTime.UtcNow.AddMilliseconds(ms);
      z.Size = new System.Drawing.Size(b, h); if (!z.Visible) { z.Left = (int)vx - S(20); z.Top = (int)vy - S(20); z.Show(); } z.Invalidate(); uhr.Interval = 16; uhr.Start(); }); }
  public static void Weg() { if (an) z.BeginInvoke((System.Windows.Forms.MethodInvoker)delegate { bis = DateTime.UtcNow; z.Hide(); }); }
  public static void Frage(string t) {
    Start(); antwort = ""; f.BeginInvoke((System.Windows.Forms.MethodInvoker)delegate { ft.Text = t.Length > 260 ? t.Substring(0, 260) : t; System.Drawing.Rectangle w = System.Windows.Forms.Screen.PrimaryScreen.WorkingArea;
      f.Left = w.Left + (w.Width - f.Width) / 2; f.Top = w.Bottom - f.Height - S(28); f.Show(); f.Invalidate(); }); }
  public static void FrageWeg() { if (an) f.BeginInvoke((System.Windows.Forms.MethodInvoker)delegate { f.Hide(); }); }
}
'@
[JProg]::Lauf()
"""


class WinUI:
    """Fenster lesen und bedienen. eingabe = Objekt mit text(s)/vk(vk, down) (im HUD: Fernsteuerung) für Tasten."""
    VK = {"enter": 13, "tab": 9, "esc": 27, "space": 32, "backspace": 8, "delete": 46, "up": 38, "down": 40, "left": 37, "right": 39, "home": 36, "end": 35, "pageup": 33, "pagedown": 34,
          "ctrl": 17, "alt": 18, "shift": 16, "win": 91, "+": 187, "-": 189, ".": 190, ",": 188, "/": 111, **{f"f{i}": 111 + i for i in range(1, 13)}}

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
        self.u.GetWindow.restype, self.u.GetWindow.argtypes = wintypes.HWND, [wintypes.HWND, wintypes.UINT]
        self.u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        self.u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self.u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        self.esc_unten, self.esc_eigen = False, 0.0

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
            if self.u.IsWindowVisible(h) and not self._versteckt(h):
                f = self._fenster(h)
                if f["titel"] and f["titel"] != "Program Manager":
                    out.append(f)
            return True
        self.u.EnumWindows(typ(cb), 0)
        return out

    def _versteckt(self, h) -> bool:
        """Windows hält schlafende Store-Apps und Fenster anderer Desktops „sichtbar“, zeigt sie aber nicht."""
        w = self.w.DWORD()
        try:
            return self.c.windll.dwmapi.DwmGetWindowAttribute(self.w.HWND(h), 14, self.c.byref(w), 4) == 0 and w.value != 0
        except OSError:
            return False

    def besitzer(self, h: int) -> list[int]:
        """Fenster, zu denen dieses gehört (Dialog -> Hauptfenster)."""
        out = []
        for _ in range(6):
            h = int(self.u.GetWindow(h, 4) or 0)
            if not h:
                break
            out.append(h)
        return out

    def aufwecken(self, h: int) -> None:
        """Minimiertes Fenster lesbar machen, ohne es vor das zu legen, was der Nutzer gerade macht."""
        if self.u.IsIconic(h):
            self.u.ShowWindow(h, 4)
            self.u.SetWindowPos(h, 1, 0, 0, 0, 0, 0x0013)
            time.sleep(0.4)

    def ganzer_schirm(self, h: int) -> bool:
        """Füllt das Fenster ohne Rahmen einen ganzen Bildschirm (Spiel)?"""
        r, info = self.w.RECT(), (self.c.c_ulong * 10)(40)
        self.u.GetWindowRect(self.w.HWND(h), self.c.byref(r))
        self.u.MonitorFromWindow.restype = self.c.c_void_p
        self.u.GetMonitorInfoW(self.c.c_void_p(self.u.MonitorFromWindow(self.w.HWND(h), 2)), self.c.byref(info))
        m = [self.c.c_long(info[i]).value for i in range(1, 5)]
        return r.left <= m[0] and r.top <= m[1] and r.right >= m[2] and r.bottom >= m[3] and not self.u.GetWindowLongW(self.w.HWND(h), -16) & 0xC00000 == 0xC00000

    def zurueck(self, h: int) -> None:
        """Dem Nutzer sein Fenster wiedergeben. Windows erlaubt das nur, wer mit dem vorderen Fenster verbunden ist, sonst nach einer Eingabe."""
        if not self.u.IsWindowVisible(h):
            return
        ich = self.c.windll.kernel32.GetCurrentThreadId()
        vorn = self.u.GetWindowThreadProcessId(self.u.GetForegroundWindow(), None)
        an = bool(vorn and vorn != ich and self.u.AttachThreadInput(ich, vorn, True))
        try:
            self.u.SetForegroundWindow(h)
        finally:
            if an:
                self.u.AttachThreadInput(ich, vorn, False)
        time.sleep(0.05)
        if int(self.u.GetForegroundWindow() or 0) != h:
            self.nach_vorn(h)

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

    def tun(self, i: int, was: str, name: str, text: str = "", hg: bool = False, h: int = 0) -> dict:
        return self.ruf("tun", 15, i=i, was=was, name=name, text=text, hg=hg, h=h)

    def taste_hg(self, h: int, kombi: str) -> None:
        if "+" in kombi and kombi != "+":
            raise RuntimeError("HG: Kürzel gehen nur im Vordergrund")
        self.ruf("taste", 8, h=h, vk=self.VK.get(kombi) or ord(kombi.upper()))

    def zeichen_hg(self, h: int, text: str) -> None:
        self.ruf("zeichen", 15, h=h, text=text)

    def klick_punkt(self, h: int, x: int, y: int, hg: bool) -> None:
        self.ruf("klickp", 10, h=h, x=x, y=y, hg=hg)

    def scroll(self, h: int, n: int) -> None:
        self.ruf("scroll", 15, h=h, n=n)

    def foto(self, h: int) -> dict:
        return self.ruf("foto", 20, h=h)

    def ort(self, i: int) -> tuple[int, int]:
        r = self.ruf("ort", 5, i=i)
        return r["x"], r["y"]

    def zeig(self, x: int, y: int, text: str, ms: int) -> None:
        self.ruf("zeig", 12, x=x, y=y, text=text, ms=ms)

    def zeig_weg(self) -> None:
        if self.p:
            self.ruf("zeig_weg", 5)

    def frage(self, text: str) -> None:
        self.ruf("frage", 12, text=text)

    def frage_weg(self) -> None:
        if self.p:
            self.ruf("frage_weg", 5)

    def antwort(self) -> str:
        return str((self.ruf("antwort", 5) or {}).get("antwort") or "")

    def mauszeiger(self) -> tuple[int, int]:
        p = self.w.POINT()
        self.u.GetCursorPos(self.c.byref(p))
        return p.x, p.y

    # ---- Tastenkürzel zum Sprechen, zweimal Esc ----
    def kuerzel_an(self, kombi: str) -> bool:
        """Muss im selben Faden laufen wie kuerzel_gedrueckt()."""
        teile = [t for t in kombi.split("+") if t]
        mod = sum({"alt": 1, "ctrl": 2, "shift": 4, "win": 8}.get(t, 0) for t in teile[:-1])
        return bool(self.u.RegisterHotKey(None, 0x4A56, mod | 0x4000, self.VK.get(teile[-1]) or ord(teile[-1].upper())))

    def kuerzel_aus(self) -> None:
        self.u.UnregisterHotKey(None, 0x4A56)

    def kuerzel_gedrueckt(self) -> bool:
        m = self.w.MSG()
        return bool(self.u.PeekMessageW(self.c.byref(m), None, 0x312, 0x312, 1))

    def spiel_laeuft(self) -> bool:
        """Vollbild-Spiel oder Präsentation vorn: dann gehört die Tastatur ganz dem Programm."""
        z = self.c.c_int(0)
        return self.c.windll.shell32.SHQueryUserNotificationState(self.c.byref(z)) == 0 and z.value in (2, 3, 4)

    def esc(self) -> bool:
        """Neu gedrücktes Esc des Nutzers (nicht das, das Jarvis selbst schickt)."""
        z = self.u.GetAsyncKeyState(27)
        unten, vorher = bool(z & 0x8000), self.esc_unten
        self.esc_unten = unten
        return (unten and not vorher or bool(z & 1) and not unten and not vorher) and time.time() > self.esc_eigen

    def loslassen(self) -> None:
        """Warten, bis Strg/Alt/Umschalt/Win nicht mehr gehalten werden, sonst wird aus einer Taste ein Kürzel."""
        ende = time.time() + 2
        while time.time() < ende and any(self.u.GetAsyncKeyState(v) & 0x8000 for v in (16, 17, 18, 91, 92)):
            time.sleep(0.03)

    def taste(self, kombi: str) -> None:
        if "esc" in kombi.split("+"):
            self.esc_eigen = time.time() + 0.5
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

    def __init__(self, ordner: Path, ui_fabrik, log=print, sprechen=None):
        self.dir, self.ui_fabrik, self.log, self.sprechen = Path(ordner), ui_fabrik, log, sprechen
        self.lk = threading.RLock()
        self._ui = None
        self.cfg = {"an": False, "sperren": [], "hg": True, "zeiger": True, "kuerzel": "ctrl+space"}
        try:
            self.cfg.update(json.loads((self.dir / "schalter.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.zustand, self.fehler, self.faden, self.demo, self.gruen = "aus", "", None, None, 0
        self.zahl_neu = 0
        self.ernte_cache: tuple = (None, None)
        self.gestoppt, self.aktiv_bis, self.esc_faden, self.kz_faden, self.kz_fehler, self.kz_zuletzt = False, 0.0, None, None, "", 0.0
        self.gesehen, self.bekannt, self.folge, self.frage_id, self.frage_antwort = None, set(), None, "", ""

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

    def optionen(self, hg=None, zeiger=None, kuerzel=None) -> dict:
        with self.lk:
            if hg is not None:
                self.cfg["hg"] = bool(hg)
            if zeiger is not None:
                self.cfg["zeiger"] = bool(zeiger)
            if kuerzel is not None:
                k = kuerzel_norm(str(kuerzel))
                if k and not _KUERZEL_OK.match(k):
                    raise RuntimeError("Das Kürzel braucht Strg, Alt oder Win und eine Taste, z. B. Strg+Leertaste, oder eine F-Taste.")
                self.cfg["kuerzel"] = k
            self._speichern()
        self.kuerzel_start()
        time.sleep(0.15)
        return self.stand()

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
                "zeigen": self.demo["name"] if self.demo else "", "schritte": len(self.demo["schritte"]) if self.demo else 0,
                "hg": self.cfg["hg"], "zeiger": self.cfg["zeiger"], "kuerzel": self.cfg["kuerzel"], "kuerzel_fehler": self.kz_fehler}

    def start(self) -> None:
        with self.lk:
            if (self.cfg["an"] or self.demo) and not (self.faden and self.faden.is_alive()):
                self.faden = threading.Thread(target=self._lauf, name="jarvis-lernen", daemon=True)
                self.faden.start()

    # ---- Tastenkürzel zum Sprechen ----
    def kuerzel_start(self) -> None:
        with self.lk:
            if self.cfg["kuerzel"] and self.sprechen and not (self.kz_faden and self.kz_faden.is_alive()):
                self.kz_faden = threading.Thread(target=self._kuerzel_lauf, name="jarvis-kuerzel", daemon=True)
                self.kz_faden.start()

    def _kuerzel_lauf(self) -> None:
        jetzt, geprueft = "", 0.0
        try:
            ui = self.ui
            while self.cfg["kuerzel"]:
                if time.time() - geprueft > 1:  # im Vollbild-Spiel freigeben: Ducken + Springen ist dort dieselbe Kombination
                    geprueft = time.time()
                    soll = "" if ui.spiel_laeuft() else self.cfg["kuerzel"]
                    if soll != jetzt:
                        if jetzt:
                            ui.kuerzel_aus()
                        jetzt = soll if soll and ui.kuerzel_an(soll) else ""
                        self.kz_fehler = "" if jetzt or not soll else "Dieses Kürzel benutzt schon ein anderes Programm. Bitte ein anderes wählen."
                if jetzt and ui.kuerzel_gedrueckt() and time.time() - self.kz_zuletzt > 0.3:
                    doppelt, self.kz_zuletzt = time.time() - self.kz_zuletzt < 8, time.time()
                    if self.sprechen() and not doppelt:
                        threading.Thread(target=self._hoert, daemon=True).start()
                time.sleep(0.04)
            if jetzt:
                ui.kuerzel_aus()
        except Exception as exc:  # noqa: BLE001
            self.kz_fehler = str(exc)[:200] or type(exc).__name__
            self.log(f"[Kürzel] {self.kz_fehler}")

    def _hoert(self) -> None:
        try:
            if self.cfg["zeiger"]:
                x, y = self.ui.mauszeiger()
                self.ui.zeig(x, y, "Ich höre", 2200)
        except Exception:  # noqa: BLE001 - nur Anzeige
            pass

    # ---- Zweimal Esc stoppt ----
    def _wach(self) -> None:
        """Solange Jarvis bedient oder fragt, auf zweimal Esc achten."""
        self.aktiv_bis = time.time() + 180
        with self.lk:
            if not (self.esc_faden and self.esc_faden.is_alive()):
                self.esc_faden = threading.Thread(target=self._esc_lauf, name="jarvis-esc", daemon=True)
                self.esc_faden.start()

    def _esc_lauf(self) -> None:
        letzte = 0.0
        try:
            self.ui.esc()  # früher Gedrücktes zählt nicht
            while time.time() < self.aktiv_bis:
                if self.ui.esc():
                    if time.time() - letzte < 1:
                        self.gestoppt, letzte = True, 0.0
                        if self.frage_id:
                            self.frage_antwort = "nein"
                            self.ui.frage_weg()
                        self.ui.zeig_weg()
                    else:
                        letzte = time.time()
                time.sleep(0.025)
        except Exception as exc:  # noqa: BLE001
            self.log(f"[Esc] {exc}")

    def _halt(self) -> None:
        if self.gestoppt:
            raise RuntimeError(GESTOPPT)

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
    def _andere(self) -> list[dict]:
        return [f for f in self.ui.fenster() if "jarvis" not in f["titel"].lower()]

    def _finde(self, name: str) -> dict:
        def norm(s: str) -> str:
            return re.sub(r"[^a-z0-9äöüß]+", "", s.lower())
        q, fs = norm(name), self._andere()
        if not q:  # das vorderste Fenster; liegt Jarvis selbst vorn, das dahinter
            v = self.ui.vordergrund()
            f = next((f for f in fs if f["h"] == v["h"]), None) or next(iter(fs), None)
            if not f:
                raise RuntimeError("Es ist kein Programm offen.")
            return f
        t = [f for f in fs if q in (norm(f["exe"]), norm(f["titel"]))] or [f for f in fs if q in norm(f["titel"]) or q in norm(f["exe"])] \
            or [f for f in fs if len(norm(f["exe"])) > 3 and norm(f["exe"]) in q]
        if not t:
            raise RuntimeError(f"„{name}“ ist nicht offen.")
        return t[0]

    def _finde_nah(self) -> dict | None:
        """Nach einem Schritt: neuer Dialog oder neues Fenster desselben Programms, sonst dasselbe Fenster. Was der Nutzer nebenher nach vorn holt, zählt nicht."""
        g = self.gesehen["f"] if self.gesehen else None
        gleich = [f for f in self._andere() if g and f["exe"] == g["exe"]]
        if not gleich:
            return None
        neu = [f for f in gleich if f["h"] not in self.bekannt]
        if neu and g["exe"].lower() not in _BROWSER:
            return neu[0]
        dialog = [f for f in gleich if g["h"] in self.ui.besitzer(f["h"])]
        return (dialog or [f for f in gleich if f["h"] == g["h"]] or gleich)[0]

    def _pruefen(self, f: dict) -> None:
        if gesperrt(f["exe"], f["titel"], self.cfg["sperren"], lernen=False):
            raise RuntimeError("Dieses Fenster ist für mich gesperrt (Bank, Passwörter oder deine Sperrliste).")
        if f["exe"].lower() in _NIE_BEDIENEN:
            raise RuntimeError(f"{f['exe']} bediene ich nicht über das Fenster.")
        if f["exe"] == "?":
            raise RuntimeError("Dieses Programm läuft mit Admin-Rechten, da komme ich nicht heran.")

    def sehen(self, programm: str, nah: bool = False) -> dict:
        self._halt()
        self._wach()
        f = (self._finde_nah() if nah else None) or self._finde(programm)
        self._pruefen(f)
        self.ui.aufwecken(f["h"])
        d = self.ui.lesen(f["h"])
        if d.get("pw"):
            raise RuntimeError("Hier ist ein Passwortfeld offen. Bitte melde dich selbst an, dann mache ich weiter.")
        self.gesehen = {"f": f, "el": {e["i"]: e for e in d["elemente"]}}
        self.bekannt = {x["h"] for x in self.ui.fenster()}
        return {"fenster": f["titel"], "programm": f["exe"], "h": f["h"], "elemente": d["elemente"]}

    def bild(self) -> dict:
        """Foto des zuletzt gelesenen Fensters für Programme, die ihre Knöpfe selbst malen. Nur dieses Fenster, nie der ganze Bildschirm."""
        self._halt()
        f = self._ziel()
        if self.ui.ganzer_schirm(f["h"]):
            raise RuntimeError("Spiele und Vollbild-Programme bediene ich nicht.")
        r = self.ui.foto(f["h"])
        self.gesehen["foto"] = {k: r[k] for k in ("x", "y", "b", "h")}
        return {"jpg": r["jpg"], "programm": f["exe"], "fenster": f["titel"]}

    def _ziel(self) -> dict:
        if not self.gesehen:
            raise RuntimeError("Erst das Fenster ansehen.")
        f = next((x for x in self.ui.fenster() if x["h"] == self.gesehen["f"]["h"]), None)
        if not f:
            raise RuntimeError("Das Fenster ist zu.")
        self._pruefen(f)
        return f

    def _warten(self) -> None:
        """Der Nutzer geht vor: erst tippen oder klicken, wenn Maus und Tastatur kurz ruhen."""
        ende = time.time() + 45
        while self.ui.letzte_eingabe() < 1.2:
            self._halt()
            if time.time() > ende:
                raise RuntimeError("Du benutzt den PC gerade, ich wollte nicht dazwischenfunken.")
            time.sleep(0.2)

    def _tun(self, f: dict, hinten, vorn) -> None:
        """Erst im Hintergrund (Maus und vorderes Fenster des Nutzers bleiben), sonst kurz im Vordergrund, wenn er gerade nichts tut."""
        vorher = self.ui.vordergrund()
        if self.cfg["hg"] and hinten:
            if vorher["h"] == f["h"]:
                self._warten()
            self._halt()
            try:
                hinten()
                self._heim(vorher, f)
                return
            except RuntimeError as exc:
                if not str(exc).startswith("HG:"):
                    raise
        self._warten()
        self._halt()
        if not self.ui.nach_vorn(f["h"]):
            raise RuntimeError("Das Fenster lässt sich gerade nicht nach vorn holen.")
        vorn()
        if self.cfg["hg"]:
            self._heim(vorher, f)

    def _heim(self, vorher: dict, f: dict) -> None:
        """Hat sich das Programm nach vorn gedrängelt, bekommt der Nutzer sein Fenster zurück."""
        if vorher["h"] and vorher["h"] != f["h"] and vorher["pid"] != f["pid"]:
            for _ in range(5):  # manche drängeln sich erst einen Moment später vor
                time.sleep(0.08)
                if self.ui.vordergrund()["pid"] == f["pid"]:
                    self.ui.zurueck(vorher["h"])

    def _zeigen(self, i: int | None = None, punkt: tuple | None = None, text: str = "", ms: int = 1600) -> None:
        if not self.cfg["zeiger"]:
            return
        try:
            x, y = punkt or self.ui.ort(i)
            self.ui.zeig(int(x), int(y), text, ms)
        except Exception:  # noqa: BLE001 - nur Anzeige
            pass

    def _punkt(self, p) -> tuple[int, int]:
        fo = (self.gesehen or {}).get("foto")
        if not fo:
            raise RuntimeError("Erst das Fenster ansehen.")
        x, y = float(p[0]), float(p[1])
        if not (0 <= x <= 1000 and 0 <= y <= 1000):
            raise RuntimeError("Der Punkt liegt außerhalb des Fensters.")
        return round(fo["x"] + x * fo["b"] / 1000), round(fo["y"] + y * fo["h"] / 1000)

    def _heikel(self, f: dict, name: str, taste: str = "", bild: bool = False, art: str = "") -> str:
        """Warum dieser Schritt ein Ja braucht, leer = braucht keins."""
        el, kasse = self.gesehen["el"], bool(_KASSE.search(f["titel"]))
        if taste:
            vorn = next((e["n"] for e in el.values() if e.get("fokus")), "")
            if heikel("", taste) or taste in ("ctrl+w", "ctrl+q", "ctrl+f4"):
                return f"Taste {taste}"
            if taste in ("enter", "space") and (heikel(vorn) or kasse):
                return f"Taste {taste}" + (f" auf „{vorn[:80]}“" if vorn else "")
            if taste == "enter" and _MESSENGER.search(f"{f['exe']} {f['titel']}") and not re.search(r"such|search|find", vorn, re.I):
                return "Eingabetaste (schickt die Nachricht ab)"
            return ""
        if heikel(name) or not name.strip() and (kasse or bild):
            return f"„{name[:80]}“" if name.strip() else "eine Stelle ohne Beschriftung"
        if (bild or art in ("Button", "MenuItem", "SplitButton", "Hyperlink")) and fremde_schrift(name):
            return f"„{name[:80]}“ (die Sprache kenne ich nicht)"
        if _JA_KNOPF.match(name) and len(el) < 30:  # „Ja“ in „Wirklich löschen?“
            m = _heikel_wort(" ".join([f["titel"], *(e["n"] for e in el.values() if e["t"] in ("Text", "Edit", "Document", "Pane"))]))
            if m:
                fo, self.folge = self.folge, None  # Sicherheitsfrage zu genau dem, was der Nutzer eben erlaubt hat
                if fo and fo[0] == f["exe"] and time.time() < fo[1] and fo[2] == m.group(0).lower()[:5]:
                    return ""
                return f"„{name[:80]}“ bei „{m.group(0)}“"
        return ""

    def bedienen(self, a: dict) -> dict:
        self._halt()
        f = self._ziel()
        self._wach()
        g, ok, ui = self.gesehen, bool(a.get("ok")), self.ui
        if a.get("scroll"):
            n = max(-30, min(30, int(a["scroll"])))
            vorher = ui.vordergrund()
            ui.scroll(f["h"], n)
            if self.cfg["hg"]:
                self._heim(vorher, f)
            return {"ok": True, "schritt": {"p": f["exe"], "a": "taste", "k": "pagedown" if n > 0 else "pageup"}}
        if a.get("taste"):
            k = taste_norm(str(a["taste"]))
            if not _TASTEN_OK.match(k):
                raise RuntimeError(f"Die Taste „{k}“ gibt es nicht oder sie ist gesperrt.")
            h = not ok and self._heikel(f, "", k)
            if h:
                return {"heikel": h}
            self._tun(f, (lambda: ui.taste_hg(f["h"], k)) if "+" not in k else None, lambda: ui.taste(k))
            return {"ok": True, "schritt": {"p": f["exe"], "a": "taste", "k": k}}
        text = str(a["text"])[:4000] if a.get("text") is not None else None
        if text is not None and _MESSENGER.search(f"{f['exe']} {f['titel']}"):
            text = re.sub(r"\s*\n+\s*", " ", text)  # ein Zeilenumbruch würde die halbe Nachricht abschicken
        if a.get("punkt") is not None:
            name = str(a.get("name") or "")[:120]
            x, y = self._punkt(a["punkt"])
            if text is not None and _KARTE.search(name):
                raise RuntimeError("Passwörter und Kartendaten gibst du bitte selbst ein.")
            h = not ok and self._heikel(f, name, bild=True)
            if h:
                return {"heikel": h}
            self._zeigen(punkt=(x, y), text=name)

            def vorn():
                ui.klick_punkt(f["h"], x, y, False)
                if text is not None:
                    time.sleep(0.2)
                    ui.tippen(text)

            def hinten():
                ui.klick_punkt(f["h"], x, y, True)
                if text is not None:
                    time.sleep(0.2)
                    ui.zeichen_hg(f["h"], text)
            self._tun(f, None if a.get("vorn") else hinten, vorn)
            return {"ok": True, "schritt": {"p": f["exe"], "a": "klick", "t": "Edit" if text is not None else "Button", "n": name[:80], **({"wert": text[:200]} if text is not None else {})}}
        e = g["el"].get(int(a.get("i", -1)))
        if not e:
            raise RuntimeError("Dieses Element gibt es nicht.")
        if e.get("pw") or text is not None and _KARTE.search(e["n"]):
            raise RuntimeError("Passwörter und Kartendaten gibst du bitte selbst ein.")
        s = {"p": f["exe"], "a": "klick", "t": e["t"], "n": e["n"][:80], "id": e.get("id", "")}
        if text is not None:
            self._zeigen(e["i"])

            def vorn():
                r = ui.tun(e["i"], "text", e["n"], text)
                if r.get("tippen"):
                    ui.tun(e["i"], "fokus", e["n"])
                    ui.tippen(text)
            self._tun(f, lambda: ui.tun(e["i"], "text", e["n"], text, hg=True, h=f["h"]), vorn)
            return {"ok": True, "schritt": {**s, "wert": text[:200]}}
        h = not ok and self._heikel(f, e["n"], art=e["t"])
        if h:
            return {"heikel": h if h.startswith("„" + e["n"][:80] + "“ bei") else f"{_ART_DE.get(e['t'], e['t'])} {h}"}
        if ok and heikel(e["n"]):
            m = _HEIKEL.search(e["n"])   # fremde Sprache: kein gemeinsames Wort mit der Sicherheitsfrage, dort fragt Jarvis noch einmal
            self.folge = (f["exe"], time.time() + 45, m.group(0).lower()[:5]) if m else None
        self._zeigen(e["i"], text=e["n"][:60])
        self._tun(f, lambda: ui.tun(e["i"], "klick", e["n"], hg=True, h=f["h"]), lambda: ui.tun(e["i"], "klick", e["n"]))
        return {"ok": True, "schritt": s}

    # ---- Sofort-Befehle ohne KI: gelten dem Fenster, das der Nutzer gerade vor sich hat ----
    def sofort(self, a: dict) -> dict:
        self.gestoppt = False
        ui, was = self.ui, str(a.get("was") or "")
        f = self._finde("")
        self._pruefen(f)
        if was == "scroll":
            ui.scroll(f["h"], max(-60, min(60, int(a.get("n") or 5))))
            return {"ok": True, "programm": f["exe"]}
        if was == "klick":
            self.sehen(str(a.get("programm") or ""))
            q = _wort(str(a.get("name") or ""))
            el = [e for e in self.gesehen["el"].values() if e["n"] and e.get("an", True) and not e.get("pw")]
            rang = [(0 if _wort(e["n"]) == q else 1 if _wort(e["n"]).startswith(q) else 2 if q in _wort(e["n"]) else 9, e["t"] in ("Text", "Document"), len(e["n"]), e["i"]) for e in el]
            best = min(rang, default=(9,))
            if not q or best[0] == 9:
                return {"fehler": f"„{a.get('name')}“ sehe ich in {self.gesehen['f']['exe']} nicht."}
            r = self.bedienen({"i": best[3], "ok": a.get("ok")})
            return {**r, "programm": f["exe"], "name": self.gesehen["el"][best[3]]["n"][:80]}
        self.gesehen = {"f": f, "el": {}}
        ui.loslassen()
        if (ui.fokus() or {}).get("pw"):
            raise RuntimeError("Da ist ein Passwortfeld. Das machst du bitte selbst.")
        if was == "taste":
            k = taste_norm(str(a.get("taste") or ""))
            if not _TASTEN_OK.match(k):
                raise RuntimeError(f"Die Taste „{a.get('taste')}“ kenne ich nicht oder sie ist gesperrt.")
            h = not a.get("ok") and not a.get("fest") and self._heikel(f, "", k)
            if h:
                return {"heikel": h, "programm": f["exe"]}
            if not ui.nach_vorn(f["h"]):
                raise RuntimeError("Das Fenster lässt sich gerade nicht nach vorn holen.")
            for _ in range(max(1, min(10, int(a.get("n") or 1)))):
                ui.taste(k)
                time.sleep(0.05)
            return {"ok": True, "programm": f["exe"]}
        if was == "text":
            if _KASSE.search(f["titel"]):
                raise RuntimeError("In der Kasse tippst du bitte selbst.")
            if not ui.nach_vorn(f["h"]):
                raise RuntimeError("Das Fenster lässt sich gerade nicht nach vorn holen.")
            ui.tippen(re.sub(r"\s*\n+\s*", " ", str(a.get("text") or ""))[:4000])
            return {"ok": True, "programm": f["exe"]}
        return {"fehler": "Unbekannter Sofort-Befehl"}

    def zeig(self, a: dict) -> dict:
        """Nur zeigen, nie klicken („Zeig mir, wo …“)."""
        self._halt()
        self._wach()
        text, ms = str(a.get("text") or "")[:160], max(1000, min(180000, int(a.get("ms") or 60000)))
        x, y = self._punkt(a["punkt"]) if a.get("punkt") is not None else self.ui.ort(int(a["i"]))
        if a.get("vorholen") and self.gesehen:
            self.ui.nach_vorn(self.gesehen["f"]["h"])
        self.ui.zeig(int(x), int(y), text, ms)
        return {"ok": True}

    def antwort(self, fid: str) -> dict:
        """Bis zu 8 Sekunden auf den Klick auf Ja/Nein warten."""
        ende = time.time() + 8
        while self.frage_id == fid:
            self._wach()
            r = self.frage_antwort or self.ui.antwort()
            if r or time.time() > ende:
                if r:
                    self.frage_id = ""
                    self.ui.frage_weg()
                return {"antwort": r}
            time.sleep(0.25)
        return {"antwort": "", "weg": True}

    def aktion(self, a: dict) -> dict:
        op = str(a.get("op") or "")
        if op == "stand":
            return self.stand()
        if op == "schalten":
            return self.schalten(a.get("an"), a.get("sperren"))
        if op == "optionen":
            return self.optionen(a.get("hg"), a.get("zeiger"), a.get("kuerzel"))
        if op == "ernte":
            return self.ernte()
        if op == "vergessen":
            return {"ok": True, "weg": self.vergessen(str(a.get("programm") or ""))}
        if op == "zeigen":
            return self.zeigen(str(a.get("was") or "start"), str(a.get("name") or ""))
        if op == "fenster":
            return {"fenster": [{"titel": f["titel"][:120], "programm": f["exe"]} for f in self.ui.fenster() if not gesperrt(f["exe"], f["titel"], self.cfg["sperren"])][:40]}
        if op == "sehen":
            return self.sehen(str(a.get("programm") or ""), bool(a.get("nah")))
        if op == "bedienen":
            return self.bedienen(a)
        if op == "bild":
            return self.bild()
        if op == "sofort":
            return self.sofort(a)
        if op == "zeig":
            return self.zeig(a)
        if op == "beginn":
            self.gestoppt, self.folge, self.gesehen = False, None, None
            self._wach()
            return {"ok": True}
        if op == "ende":
            if not self.frage_id:
                self.aktiv_bis = 0.0
            self.ui.zeig_weg()
            return {"ok": True}
        if op == "frage":
            self.frage_id, self.frage_antwort = str(a.get("id") or ""), ""
            self._wach()
            self.ui.frage(str(a.get("text") or "")[:260])
            return {"ok": True}
        if op == "antwort":
            return self.antwort(str(a.get("id") or ""))
        if op == "frage_weg":
            if a.get("id") and self.frage_id != a["id"]:
                return {"ok": True}  # da steht schon die nächste Frage
            self.frage_id = ""
            self.ui.frage_weg()
            return {"ok": True}
        return {"fehler": "Unbekannte Aktion"}
