"""Programme lernen auf echtem Windows: ein kleines Fenster (Feld, Häkchen, Knopf, Menü, Passwortfeld) wird über die Windows-Bedienungshilfen gelesen,
ausgefüllt und bedient; ein echter Mausklick wird erkannt und ohne Inhalte gemerkt. Dazu verdeckt im Hintergrund bedienen (Maus und vorderes Fenster bleiben),
Klick nach Bild, Scrollen, Zeiger, Ja/Nein auf dem Bildschirm und Tastenkürzel. Startet den Helfer genau so wie das HUD.
Aufruf (nur Windows): python tests/programme_windows_test.py
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
if os.name != "nt":
    print("SKIP nur unter Windows")
    sys.exit(0)

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="prog-win-"))
spec = importlib.util.spec_from_file_location("jarvis_programme", ROOT / "server" / "hud" / "assets" / "jarvis_programme.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)
fehler = []


def check(ok, was):
    print(("OK   " if ok else "FEHL ") + was, flush=True)
    if not ok:
        fehler.append(was)


APP = r'''
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$f = New-Object Windows.Forms.Form; $f.Text = 'Testkasse'; $f.Width = 420; $f.Height = 320; $f.StartPosition = 'Manual'; $f.Left = 60; $f.Top = 60; $f.TopMost = $true
$t = New-Object Windows.Forms.TextBox; $t.Name = 'kunde'; $t.AccessibleName = 'Kunde'; $t.Left = 20; $t.Top = 40; $t.Width = 200; $f.Controls.Add($t)
$c = New-Object Windows.Forms.CheckBox; $c.Name = 'stamm'; $c.Text = 'Stammkunde'; $c.Left = 20; $c.Top = 80; $f.Controls.Add($c)
$b = New-Object Windows.Forms.Button; $b.Name = 'ok'; $b.Text = 'Speichern'; $b.Left = 20; $b.Top = 120; $b.Width = 120
$b.Add_Click({ [IO.File]::WriteAllText($args[0].Tag, $t.Text + '|' + $c.Checked, (New-Object Text.UTF8Encoding $false)) }); $b.Tag = '__AUS__'; $f.Controls.Add($b)
$d = New-Object Windows.Forms.Button; $d.Name = 'del'; $d.Text = 'Kunde löschen'; $d.Left = 160; $d.Top = 120; $d.Width = 120; $f.Controls.Add($d)
$m = New-Object Windows.Forms.Panel; $m.Left = 20; $m.Top = 160; $m.Width = 120; $m.Height = 60; $m.BackColor = 'SteelBlue'; $m.Tag = '__AUS__.mal'
$m.Add_MouseClick({ param($o, $e) [IO.File]::WriteAllText($o.Tag, "$($e.X),$($e.Y)") }); if ('__PW__' -ne '1') { $f.Controls.Add($m) }
$l = New-Object Windows.Forms.ListBox; $l.Name = 'liste'; $l.AccessibleName = 'Liste'; $l.Left = 300; $l.Top = 40; $l.Width = 90; $l.Height = 60; 1..60 | % { [void]$l.Items.Add("Zeile $_") }; $f.Controls.Add($l)
if ('__PW__' -eq '1') { $p = New-Object Windows.Forms.TextBox; $p.AccessibleName = 'Kennwort'; $p.UseSystemPasswordChar = $true; $p.Left = 20; $p.Top = 170; $f.Controls.Add($p) }
[void]$f.ShowDialog()
'''


DECKEL = r'''
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$f = New-Object Windows.Forms.Form; $f.Text = 'Svens Arbeit'; $f.Width = 700; $f.Height = 520; $f.StartPosition = 'Manual'; $f.Left = 20; $f.Top = 20; $f.TopMost = $true
$t = New-Object Windows.Forms.TextBox; $t.Left = 20; $t.Top = 20; $f.Controls.Add($t)
[void]$f.ShowDialog()
'''


def deckel():
    f = tmp / "deckel.ps1"
    f.write_text(DECKEL, encoding="utf-8-sig")
    return subprocess.Popen(["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(f)], creationflags=0x08000000)


def warte(bed, zeit=10.0):
    t_ = time.time()
    while time.time() - t_ < zeit:
        if bed():
            return True
        time.sleep(0.1)
    return False


def hintergrund():
    """Svens Fenster liegt vorn und deckt alles zu. Jarvis arbeitet dahinter."""
    import ctypes
    from ctypes import wintypes
    d = deckel()
    try:
        if not warte(lambda: any(f["titel"] == "Svens Arbeit" for f in ui.fenster()), 40):
            check(False, "zweites Fenster ist nicht aufgegangen")
            return
        h = next(f["h"] for f in ui.fenster() if f["titel"] == "Svens Arbeit")
        ui.nach_vorn(h)
        ctypes.windll.user32.SetCursorPos(300, 300)
        time.sleep(0.5)
        maus, vorn = ui.mauszeiger(), ui.vordergrund()["titel"]
        print("vorn:", vorn, "Maus:", maus, flush=True)
        for x in (aus, Path(f"{aus}.mal")):
            x.unlink(missing_ok=True)
        s_ = P.sehen("Testkasse")
        e_ = {e["n"]: e for e in s_["elemente"]}
        r_ = P.bedienen({"i": e_["Kunde"]["i"], "text": "Hintergrund"})
        print("nach dem Tippen vorn:", ui.vordergrund()["titel"], flush=True)
        P.bedienen({"i": e_["Speichern"]["i"]})
        print("nach dem Klick vorn:", ui.vordergrund()["titel"], flush=True)
        check(warte(aus.exists) and aus.read_text(encoding="utf-8").startswith("Hintergrund|"), f"verdecktes Fenster bedient ({r_})")
        b = P.bild()
        check(b["jpg"].startswith("/9j/") and len(b["jpg"]) > 2000, f"Bild des verdeckten Fensters ({len(b['jpg'])} Zeichen, {P.gesehen['foto']})")
        kn = wintypes.RECT()
        u_ = ctypes.windll.user32
        fo = P.gesehen["foto"]
        u_.GetWindowRect(wintypes.HWND(s_["h"]), ctypes.byref(kn))
        pt = wintypes.POINT(70, 180)  # Mitte des gemalten Felds, im Fenster gemessen
        u_.ClientToScreen(wintypes.HWND(s_["h"]), ctypes.byref(pt))
        P.bedienen({"punkt": [(pt.x - fo["x"]) * 1000 / fo["b"], (pt.y - fo["y"]) * 1000 / fo["h"]], "name": "Blaues Feld"})
        mal = Path(f"{aus}.mal")
        ok = warte(mal.exists, 6)
        check(ok and all(abs(int(x) - y) < 6 for x, y in zip(mal.read_text().split(","), (50, 20))), f"Klick nach Bild trifft ({mal.read_text() if ok else 'nichts'})")
        print("nach dem Bild-Klick vorn:", ui.vordergrund()["titel"], flush=True)
        r_ = P.bedienen({"scroll": 5})
        check(r_.get("ok"), "Scrollen im Hintergrund")
        check(ui.mauszeiger() == maus and ui.vordergrund()["titel"] == vorn, f"Svens Maus und Fenster sind geblieben ({ui.mauszeiger()}, {ui.vordergrund()['titel']!r})")

        # Zeiger und Ja/Nein
        P.zeig({"i": e_["Speichern"]["i"], "text": "Klick hier", "ms": 4000})
        time.sleep(0.6)
        check(ui.vordergrund()["titel"] == vorn, "der Zeiger nimmt den Fokus nicht")
        P.aktion({"op": "frage", "id": "a1", "text": "Darf ich „Löschen“ drücken?"})
        time.sleep(0.8)
        knoepfe = []
        typ = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def kind(h_, _l):
            t_ = ctypes.create_unicode_buffer(60)
            u_.GetWindowTextW(wintypes.HWND(h_), t_, 60)
            if t_.value.strip().startswith("Ja") and t_.value.strip() != "Jarvis" and u_.IsWindowVisible(wintypes.HWND(h_)):
                knoepfe.append(h_)
            return True

        def oben(h_, _l):
            t_ = ctypes.create_unicode_buffer(60)
            u_.GetWindowTextW(wintypes.HWND(h_), t_, 60)
            if t_.value == "Jarvis":
                u_.EnumChildWindows(wintypes.HWND(h_), typ(kind), 0)
            return True
        u_.EnumWindows(typ(oben), 0)
        check(bool(knoepfe) and ui.vordergrund()["titel"] == vorn, f"Ja/Nein steht auf dem Bildschirm, ohne den Fokus zu nehmen ({knoepfe}, {ui.vordergrund()['titel']!r})")
        if knoepfe:
            u_.GetWindowRect(wintypes.HWND(knoepfe[0]), ctypes.byref(kn))
            u_.SetCursorPos((kn.left + kn.right) // 2, (kn.top + kn.bottom) // 2)
            time.sleep(0.2)
            u_.mouse_event(2, 0, 0, 0, 0)
            time.sleep(0.1)
            u_.mouse_event(4, 0, 0, 0, 0)
            r_ = P.aktion({"op": "antwort", "id": "a1"})
            check(r_.get("antwort") == "ja", f"Klick auf Ja kommt an ({r_})")

        # Tastenkürzel, Esc
        rufe = []
        P.sprechen = lambda: rufe.append(1) or False
        P.optionen(kuerzel="ctrl+alt+j")
        time.sleep(1.5)
        if P.kz_fehler or ui.spiel_laeuft():
            print("SKIP Tastenkürzel:", P.kz_fehler or "Vollbild", flush=True)
        else:
            for v, u2 in ((17, True), (18, True), (74, True), (74, False), (18, False), (17, False)):
                ui.eingabe.vk(v, u2)
            check(warte(lambda: rufe, 3), "Strg+Alt+J ruft Jarvis")
        P.optionen(kuerzel="aus")
        P.aktion({"op": "beginn"})
        time.sleep(0.2)
        for _ in range(2):
            ui.eingabe.vk(27, True)
            time.sleep(0.08)
            ui.eingabe.vk(27, False)
            time.sleep(0.15)
        check(warte(lambda: P.gestoppt, 2), "zweimal Esc stoppt")
        P.aktion({"op": "beginn"})
        P.aktion({"op": "ende"})
    finally:
        d.kill()


def starte(pw):
    aus = tmp / f"aus{pw}.txt"
    f = tmp / f"app{pw}.ps1"
    f.write_text(APP.replace("__AUS__", str(aus)).replace("__PW__", pw), encoding="utf-8-sig")
    return subprocess.Popen(["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(f)], creationflags=0x08000000), aus


class Tasten:
    """Ersatz für die Fernsteuerung im HUD (nur Tasten)."""
    def vk(self, v, unten=True):
        import ctypes
        ctypes.windll.user32.keybd_event(v, 0, 0 if unten else 2, 0)


ui = M.WinUI(tmp / "pc", Tasten())
P = M.Programme(tmp / "pc", lambda: ui, log=print)
M._NIE_BEDIENEN = M._NIE_BEDIENEN - {"powershell"}  # das Testfenster gehört zu powershell.exe
app, aus = starte("0")
app2 = None
try:
    t = time.time()
    while True:
        try:
            s = P.sehen("Testkasse")
            break
        except RuntimeError as exc:
            if time.time() - t > 60:
                raise
            print("warte:", exc, flush=True)
            time.sleep(1)
    el = {e["n"]: e for e in s["elemente"]}
    check({"Kunde", "Stammkunde", "Speichern"} <= set(el), f"Fenster gelesen: {[(e['t'], e['n'], e['id']) for e in s['elemente']]}")
    P._warten = lambda: None
    r = P.bedienen({"i": el["Kunde"]["i"], "text": "Müller & Söhne"})
    check(r.get("ok"), f"Feld ausgefüllt ({r})")
    P.bedienen({"i": el["Stammkunde"]["i"]})
    P.bedienen({"i": el["Speichern"]["i"]})
    t = time.time()
    while not aus.exists() and time.time() - t < 10:
        time.sleep(0.2)
    check(aus.exists() and aus.read_text(encoding="utf-8") == "Müller & Söhne|True", f"das Programm hat es bekommen: {aus.read_text(encoding='utf-8') if aus.exists() else 'nichts'}")
    s = P.sehen("Testkasse")
    el = {e["n"]: e for e in s["elemente"]}
    check(el["Kunde"].get("w") == "Müller & Söhne" and el["Stammkunde"].get("w") == "an", "neuer Zustand ist lesbar")
    check("Kunde löschen" in P.bedienen({"i": el["Kunde löschen"]["i"]}).get("heikel", ""), "Löschen nur mit Ja")

    hintergrund()
    s = P.sehen("Testkasse")

    # echter Mausklick -> gemerkt, ohne Titel und Inhalt
    P.schalten(True)
    time.sleep(0.5)
    ui.nach_vorn(s["h"])
    import ctypes
    u = ctypes.windll.user32
    from ctypes import wintypes
    kn = u.FindWindowExW(wintypes.HWND(s["h"]), None, None, "Speichern")
    r = wintypes.RECT()
    if kn and u.GetWindowRect(wintypes.HWND(kn), ctypes.byref(r)) and u.SetCursorPos((r.left + r.right) // 2, (r.top + r.bottom) // 2):
        time.sleep(0.2)
        u.mouse_event(2, 0, 0, 0, 0)
        time.sleep(0.15)
        u.mouse_event(4, 0, 0, 0, 0)
        time.sleep(2.5)
        f = tmp / "pc" / "ereignisse.jsonl"
        d = f.read_text(encoding="utf-8") if f.exists() else ""
        check("Speichern" in d and "Testkasse" not in d and "Müller" not in d, f"Klick erkannt, ohne Titel und Inhalt: {d!r} {P.stand()}")
    else:
        print("SKIP Mausklick (kein Bildschirm auf diesem Rechner)")
    P.schalten(False)
    app.kill()
    app.wait()

    app2, _ = starte("1")
    t, text = time.time(), ""
    while time.time() - t < 60 and "Passwort" not in text:
        try:
            P.sehen("Testkasse")
            text = "gelesen!"
        except RuntimeError as exc:
            text = str(exc)
        time.sleep(0.5)
    check("Passwortfeld" in text, f"Fenster mit Passwortfeld: {text}")
finally:
    P.cfg["an"] = False
    ui.ende()
    for a in (app, app2):
        if a:
            a.kill()
print()
print("FEHLER:" if fehler else "Alles OK", *fehler, sep="\n  ")
sys.exit(1 if fehler else 0)
