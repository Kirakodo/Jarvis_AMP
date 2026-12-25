"""Programme lernen auf echtem Windows: ein kleines Fenster (Feld, Häkchen, Knopf, Menü, Passwortfeld) wird über die Windows-Bedienungshilfen gelesen,
ausgefüllt und bedient; ein echter Mausklick wird erkannt und ohne Inhalte gemerkt. Startet den Helfer genau so wie das HUD.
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
if ('__PW__' -eq '1') { $p = New-Object Windows.Forms.TextBox; $p.AccessibleName = 'Kennwort'; $p.UseSystemPasswordChar = $true; $p.Left = 20; $p.Top = 170; $f.Controls.Add($p) }
[void]$f.ShowDialog()
'''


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
