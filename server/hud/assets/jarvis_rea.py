"""REA (github.com/morluto/rea, MIT) und Ghidra für das RE-Labor von Jarvis. Nur Standardbibliothek.

Läuft gleich auf dem Jarvis-Server und am Windows-PC:
- einrichten(): lädt feste, per SHA-256 geprüfte Versionen (Node, REA, auf dem Server dazu Java 25 + Ghidra 12.2). Ohne root.
- analyse(): fragt REA je nach Dateiart nach Schutzfunktionen, Importen, Signaturen, .NET-Klassen, Electron-Aufbau … und macht
  daraus deutsche Fakten, Befunde und Tabellen.
- dekompilieren(): Ghidra schreibt jede Funktion als lesbaren C-Pseudocode. ESP32-Images werden dafür in eine ELF-Datei verpackt.

Alles nur STATISCH: untersuchte Programme werden nie gestartet. Erlaubt sind ausschließlich die Befehle in ERLAUBT, die
Prozesse bekommen eine leere Umgebung ohne Schlüssel und ohne Weg ins Netz.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import signal
import ssl
import struct
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REA_VERSION = "7.2.0"
NODE_VERSION = "24.24.0"
GHIDRA_VERSION = "12.2"
JAVA_VERSION = "25.0.5.1"
JADX_VERSION = "1.5.6"
_NODE = f"https://nodejs.org/dist/v{NODE_VERSION}/node-v{NODE_VERSION}-"
_MS = "https://packages.microsoft.com/ubuntu/24.04/prod/pool/main/m/msopenjdk-25/msopenjdk-25_"
PAKETE = {
    "node": {
        "linux-x64": (_NODE + "linux-x64.tar.xz", "e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17"),
        "linux-arm64": (_NODE + "linux-arm64.tar.xz", "1d72b6c0f94bed300f455af7a57c373b1b899cf6768c51176b336a200db5de31"),
        "win-x64": (_NODE + "win-x64.zip", "97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc"),
    },
    "java": {
        "linux-x64": (_MS + "25.0.5.1-2_amd64.deb", "6aa4973ce646d53a8463f06db2a72184789ea65a22a4c3363826c5e31838072c"),
    },
    "ghidra": {
        "linux-x64": ("https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip",
                      "2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67"),
    },
    "jadx": {
        "linux-x64": (f"https://github.com/skylot/jadx/releases/download/v{JADX_VERSION}/jadx-{JADX_VERSION}.zip", "545ea2be9c242511bc145755cf4bda2485ade42966e096f8b4d3da2a230e8974"),
    },
}
# Neuere Versionen auf Knopfdruck (Fenster Updates): Prüfsumme aus der offiziellen Quelle, dann Probe, erst danach gelten sie (Rea.aktualisieren)
GITHUB = {"ghidra": ("NationalSecurityAgency/ghidra", r"ghidra_([\d.]+)_PUBLIC_\d{8}\.zip"), "jadx": ("skylot/jadx", r"jadx-([\d.]+)\.zip")}
NAMEN = {"rea": "REA", "ghidra": "Ghidra", "jadx": "jadx"}
PLATZ_REA = 900 * 1024 * 1024        # Node + REA beim Auspacken
PLATZ_GHIDRA = 2600 * 1024 * 1024    # dazu Java + Ghidra
MAX_AUSGABE = 64 * 1024 * 1024

# Nur diese (statischen) REA-Befehle darf Jarvis aufrufen. Alles, was Programme startet, mitschneidet oder ins Netz geht, fehlt absichtlich.
ERLAUBT = {
    "inspect-artifact", "inspect-binary-hardening", "inspect-pe-imports", "inspect-native-exports", "inspect-pe-resources",
    "inspect-pe-certificates", "inspect-pe-overlay", "inspect-pe-load-config", "identify-native-toolchain", "inspect-rust-binary",
    "inspect-go-binary", "inspect-managed-artifact", "inspect-managed-members", "inventory-managed-features",
    "inspect-managed-native-boundaries", "inspect-elf-dependencies", "inspect-elf-notes", "inspect-native-initializers",
    "inspect-dwarf-units", "inspect-apk-signature", "identify-flutter-build", "inspect-firmware-architecture-candidates",
    "inspect-byte-entropy", "analyze-javascript-application", "decompile-all", "doctor",
}
_NATIV = ["inspect-binary-hardening", "inspect-native-exports", "identify-native-toolchain", "inspect-rust-binary", "inspect-go-binary"]
OPS = {
    "pe": [*_NATIV, "inspect-pe-imports", "inspect-pe-certificates", "inspect-pe-overlay", "inspect-pe-resources",
           "inspect-pe-load-config", "inspect-managed-artifact"],
    "elf": [*_NATIV, "inspect-elf-dependencies", "inspect-elf-notes", "inspect-native-initializers", "inspect-dwarf-units"],
    "macho": _NATIV,
    "apk": ["inspect-apk-signature", "identify-flutter-build", "inspect-artifact"],
    "jar": ["inspect-artifact"], "zip": ["inspect-artifact"],
    "esp_app": ["inspect-firmware-architecture-candidates", "inspect-byte-entropy"],
    "esp_flash": ["inspect-firmware-architecture-candidates", "inspect-byte-entropy"],
    "cortexm": ["inspect-firmware-architecture-candidates", "inspect-byte-entropy"],
    "bin": ["inspect-artifact", "inspect-firmware-architecture-candidates", "inspect-byte-entropy"],
}
_NET = ["inspect-managed-members", "inventory-managed-features", "inspect-managed-native-boundaries"]
TITEL = {
    "inspect-artifact": "Inhalt und Aufbau", "inspect-binary-hardening": "Schutzfunktionen", "inspect-pe-imports": "Benutzte Windows-Funktionen",
    "inspect-native-exports": "Angebotene Funktionen", "inspect-pe-resources": "Ressourcen", "inspect-pe-certificates": "Signatur",
    "inspect-pe-overlay": "Angehängte Daten", "inspect-pe-load-config": "Startcode (TLS)", "identify-native-toolchain": "Programmiersprache",
    "inspect-rust-binary": "Rust-Bausteine", "inspect-go-binary": "Go-Bausteine", "inspect-managed-artifact": ".NET-Steckbrief",
    "inspect-managed-members": ".NET-Klassen", "inventory-managed-features": ".NET-Aufzählungen", "inspect-managed-native-boundaries": ".NET zu Windows",
    "inspect-elf-dependencies": "Benutzte Bibliotheken", "inspect-elf-notes": "Bau-Kennungen", "inspect-native-initializers": "Startfunktionen",
    "inspect-dwarf-units": "Quelldateien (Debug)", "inspect-apk-signature": "App-Signatur", "identify-flutter-build": "Flutter",
    "inspect-firmware-architecture-candidates": "Prozessor-Erkennung", "inspect-byte-entropy": "Dichte Bereiche",
    "analyze-javascript-application": "JavaScript/Electron-Aufbau",
}
DEKOMPILIERBAR = ("pe", "elf", "macho", "esp_app", "esp_flash", "cortexm")


class ReaFehler(RuntimeError):
    pass


class ReaPasstNicht(ReaFehler):
    """Neue Version, die in der Probe nicht mit Jarvis zusammen lief."""

    def __init__(self, version: str, text: str):
        super().__init__(text)
        self.version = version


def _zahl(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v or "")))


def plattform() -> str:
    m = platform.machine().lower()
    arch = "x64" if m in ("x86_64", "amd64") else "arm64" if m in ("aarch64", "arm64") else m
    return ("win-" if os.name == "nt" else "linux-") + arch


def node_passt(version: str) -> bool:
    """REA 7.2 braucht Node ^22.23.4, ^24.22.1 oder >=26.12.1."""
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", version or "")
    if not m:
        return False
    v = tuple(int(x) for x in m.groups())
    return (22, 23, 4) <= v < (23,) or (24, 22, 1) <= v < (25,) or v >= (26, 12, 1)


def _lies(d, *weg, sonst=None):
    for w in weg:
        d = d.get(w) if isinstance(d, dict) else None
    return sonst if d is None else d


def _tab(tid: str, titel: str, spalten: list, zeilen: list, hinweis: str = "") -> dict:
    return {"id": "rea_" + tid, "titel": titel, "spalten": spalten, "zeilen": [[("" if c is None else c) for c in z] for z in zeilen[:3000]],
            "mehr": max(0, len(zeilen) - 3000), "hinweis": hinweis}


def _weg(p: Path) -> None:
    shutil.rmtree(p, ignore_errors=True)


# ---------------- ESP32/ESP8266-Image -> ELF, damit Ghidra es wie ein normales Programm öffnet ----------------
def esp_funktionen(raw: bytes, segs: list, xtensa: bool) -> list[int]:
    """Funktionsanfänge finden: Ziele von Aufrufen und Zeigern, an denen wirklich eine Funktion beginnt."""
    code = [s for s in segs if s["code"]]
    ziele: set = set()
    if xtensa:
        kand = set()                                     # „entry a1, n“ steht am Anfang jeder Funktion (windowed ABI)
        for s in code:
            d = raw[s["off"]:s["off"] + s["size"]]
            i = d.find(b"\x36")
            while i >= 0:
                if i + 2 < len(d) and (s["va"] + i) % 4 == 0 and d[i + 1] & 15 == 1 and d[i + 2] < 0x20:
                    kand.add(s["va"] + i)
                i = d.find(b"\x36", i + 1)
        for s in code:                                   # call4/call8/call12: 18-Bit-Ziel in Worten
            d, va = raw[s["off"]:s["off"] + s["size"]], s["va"]
            for i in range(len(d) - 2):
                b = d[i]
                if b & 0x0F == 5 and b & 0x30:
                    o = (b | d[i + 1] << 8 | d[i + 2] << 16) >> 6
                    o -= (o & 0x20000) << 1
                    z = ((va + i) & ~3) + (o << 2) + 4
                    if z in kand:
                        ziele.add(z)
        for s in segs:                                   # Zeiger in Literal-Pools und Tabellen
            d = raw[s["off"]:s["off"] + s["size"] // 4 * 4]
            ziele.update(w for (w,) in struct.iter_unpack("<I", d) if w in kand)
        return sorted(ziele)
    for s in code:
        d, va = raw[s["off"]:s["off"] + s["size"]], s["va"]
        for i in range(0, len(d) - 7, 2):
            w = struct.unpack_from("<I", d, i)[0]
            z = None
            if w & 0xFFF == 0x0EF:                       # jal ra
                imm = (w >> 31) << 20 | (w >> 12 & 0xFF) << 12 | (w >> 20 & 1) << 11 | (w >> 21 & 0x3FF) << 1
                z = va + i + imm - ((imm & 0x100000) << 1)
            elif w & 0x7F == 0x17:                       # auipc + jalr ra
                n = struct.unpack_from("<I", d, i + 4)[0]
                if n & 0xFFF == 0x0E7 and n >> 15 & 31 == w >> 7 & 31:
                    lo = n >> 20
                    z = (va + i + (w & 0xFFFFF000) + lo - ((lo & 0x800) << 1)) & 0xFFFFFFFF
            if z and z % 2 == 0 and any(c["va"] <= z < c["va"] + c["size"] - 1 for c in code):
                ziele.add(z)
    return sorted(ziele)


def esp_elf(raw: bytes, chip: str, einstieg: int, segmente: list, maximal: int = 60000) -> tuple[bytes, int]:
    """segmente: [{va, size, off, code}]. Gibt (ELF-Datei, Zahl der gefundenen Funktionen)."""
    xt = chip in ("ESP32", "ESP32-S2", "ESP32-S3", "ESP8266")
    segs = [s for s in segmente if s["size"] and s["va"] and s["off"] >= 0 and s["off"] + s["size"] <= len(raw)]
    if not any(s["code"] for s in segs):
        raise ReaFehler("In diesem Image finde ich keinen Code-Bereich.")
    fn = esp_funktionen(raw, segs, xt)[:maximal]
    if einstieg not in fn:
        fn.insert(0, einstieg)

    def nur_lesen(s):  # Flash-Konstanten: dann zeigt Ghidra die Texte direkt an
        return 0x3C000000 <= s["va"] < 0x3FC00000 and not 0x3FF00000 <= s["va"]
    namen, idx = bytearray(b"\0"), {}

    def nm(t: str) -> int:
        if t not in idx:
            idx[t] = len(namen)
            namen.extend(t.encode() + b"\0")
        return idx[t]
    out, ph, secs = bytearray(52 + 32 * len(segs)), b"", [(0,) * 10]
    for i, s in enumerate(segs):
        out.extend(b"\0" * ((s["va"] - len(out)) % 4096))
        o = len(out)
        out += raw[s["off"]:s["off"] + s["size"]]
        ro = nur_lesen(s)
        ph += struct.pack("<8I", 1, o, s["va"], s["va"], s["size"], s["size"], 5 if s["code"] else 4 if ro else 6, 4096)
        secs.append((nm(f".{'text' if s['code'] else 'rodata' if ro else 'data'}.{i}"), 1, 6 if s["code"] else 2 if ro else 3, s["va"], o, s["size"], 0, 0, 4, 0))
    if xt:  # das schreibt sonst der Assembler: Literale relativ zum Befehl, ABI (ESP8266: call0, ESP32: windowed)
        t = f"USE_ABSOLUTE_LITERALS=0\nABI={1 if chip == 'ESP8266' else 0}\n\0".encode()
        t += b"\0" * (-len(t) % 4)
        note = struct.pack("<3I", 12, len(t), 1) + b"Xtensa_Info\0" + t
        out.extend(b"\0" * (-len(out) % 4))
        secs.append((nm(".xtensa.info"), 7, 0, 0, len(out), len(note), 0, 0, 1, 0))
        out += note
    out.extend(b"\0" * (-len(out) % 4))
    sym = bytearray(16)
    for v in fn:
        sh = next((i + 1 for i, s in enumerate(segs) if s["va"] <= v < s["va"] + s["size"]), 0xFFF1)
        sym += struct.pack("<IIIBBH", nm("einstieg" if v == einstieg else f"fn_{v:08x}"), v, 0, 0x12, 0, sh)
    si = len(secs)
    secs.append((nm(".symtab"), 2, 0, 0, len(out), len(sym), si + 1, 1, 4, 16))
    out += sym
    n1 = nm(".strtab")
    secs.append((n1, 3, 0, 0, len(out), len(namen), 0, 0, 1, 0))
    out += namen
    out.extend(b"\0" * (-len(out) % 4))
    sho = len(out)
    for x in secs:
        out += struct.pack("<10I", *x)
    out[:52] = b"\x7fELF\x01\x01\x01" + b"\0" * 9 + struct.pack("<HHIIIIIHHHHHH", 2, 94 if xt else 243, 1, einstieg, 52, sho,
                                                               0x300 if xt else 1, 52, 32, len(segs), 40, len(secs), si + 1)
    out[52:52 + len(ph)] = ph
    return bytes(out), len(fn)


# ---------------- REA-Antworten -> deutsche Fakten/Befunde/Tabellen ----------------
_SCHUTZ = {
    "dynamic_base": "ASLR (zufällige Adressen)", "high_entropy_va": "ASLR mit 64 Bit", "nx_compat": "DEP (Daten nicht ausführbar)", "nx": "NX (Daten nicht ausführbar)",
    "force_integrity": "Signaturzwang", "no_seh": "Ohne alte Fehlerbehandlung (NO_SEH)", "guard_cf": "Control Flow Guard", "cfg_instrumented": "Control Flow Guard eingebaut",
    "authenticode_present": "Digital signiert", "debug_record_present": "Debug-Angaben enthalten", "pie": "PIE (zufällige Adressen)", "relro": "RELRO",
    "bind_now": "Sofort-Bindung (BIND_NOW)", "stack_canary": "Stack-Wächter", "canary": "Stack-Wächter", "fortify": "FORTIFY", "rpath": "Fester Suchpfad (RPATH)",
    "runpath": "Suchpfad (RUNPATH)", "stripped": "Symbole entfernt", "textrel": "Beschreibbarer Code (TEXTREL)", "rwx_segments": "Speicher schreib- und ausführbar",
}
_ZUSTAND = {"enabled": "an", "disabled": "aus", "present": "ja", "absent": "nein", "partial": "teilweise", "full": "voll", "unknown": "unbekannt", "not-applicable": "passt nicht",
            "not_applicable": "passt nicht"}
_API = [("Netzwerk", r"^(WSA|socket|connect|send|recv|Internet|Http|WinHttp|Dns|getaddrinfo|URLDownload)"), ("Dateien", r"^(CreateFile|WriteFile|ReadFile|DeleteFile|MoveFile|FindFirstFile|CopyFile)"),
        ("Registry", r"^Reg[A-Z]"), ("Prozesse", r"^(CreateProcess|OpenProcess|ShellExecute|WinExec|TerminateProcess|CreateRemoteThread)"),
        ("Verschlüsselung", r"^(Crypt|BCrypt|NCrypt)"), ("Dienste", r"^(OpenSCManager|CreateService|StartService)"), ("Fenster", r"^(CreateWindow|RegisterClass|MessageBox|DialogBox)"),
        ("USB/Seriell/HID", r"^(SetupDi|HidD_|HidP_|WinUsb|SetCommState|DeviceIoControl)")]


def _w_hardening(n):
    zeilen, an, aus = [], [], []
    for img in n.get("images") or []:
        for r in img.get("rows") or []:
            name = _SCHUTZ.get(r.get("property"), str(r.get("property") or "").replace("_", " "))
            st = str(r.get("state") or "")
            zeilen.append([name, _ZUSTAND.get(st, st), r.get("basis") or ""])
            if r.get("property") in ("dynamic_base", "nx_compat", "guard_cf", "pie", "nx", "relro", "stack_canary", "canary"):
                (an if st in ("enabled", "present", "full") else aus if st in ("disabled", "absent") else []).append(name)
    bef = [("Schutz an: " + ", ".join(an) + ". " if an else "") + ("Schutz fehlt: " + ", ".join(aus) + "." if aus else "")] if an or aus else []
    return [], bef, [_tab("schutz", "Schutzfunktionen (Härtung)", ["Schutz", "Stand", "Beleg"], zeilen)]


def _w_imports(n):
    zeilen, arten = [], {}
    for quelle, spaet in ((n.get("imports"), ""), (n.get("delay_imports"), " (erst bei Bedarf)")):
        for d in quelle or []:
            for f in d.get("functions") or []:
                nm = f.get("name") or f"#{f.get('ordinal')}"
                zeilen.append([(d.get("name") or "") + spaet, nm, f.get("iat_va") or ""])
                for art, rx in _API:
                    if re.match(rx, nm):
                        arten.setdefault(art, []).append(nm)
    bef = ["Das Programm kann laut Importen: " + "; ".join(f"{k} ({', '.join(dict.fromkeys(v[:4]))})" for k, v in arten.items()) + "."] if arten else []
    fak = [["Imphash", _lies(n, "imphash", "md5")]] if _lies(n, "imphash", "md5") else []
    return fak, bef, [_tab("importe", "Benutzte Windows-Funktionen", ["DLL", "Funktion", "Adresse"], zeilen)]


def _w_exports(n):
    ex = n.get("exports") or []
    return ([["Angebotene Funktionen", str(len(ex))]] if ex else []), [], [_tab("exporte", "Angebotene Funktionen (Exporte)", ["Name", "Adresse/RVA", "Größe", "Art"],
            [[e.get("name") or f"#{e.get('ordinal')}", e.get("value") or e.get("va") or e.get("rva") or e.get("forwarder") or "", e.get("size"), e.get("type")] for e in ex])]


def _w_toolchain(n):
    v = n.get("verdict") or {}
    if not v.get("language"):
        return [], [], []
    return [["Sprache/Compiler", f"{v['language']} {v.get('version') or ''}".strip()]], [f"Geschrieben in {v['language']} ({v.get('basis') or 'Marker gefunden'})."], []


def _w_rust(n):
    pk = _lies(n, "auditable_metadata", "packages", sonst=[]) or []
    if not (n.get("rustc_commit") or pk):
        return [], [], []
    return [["Rust-Compiler", str(n.get("rustc_commit") or "")[:40] or "erkannt"]], [f"Rust-Programm{f' mit {len(pk)} Bausteinen' if pk else ''}."], \
        ([_tab("rust", "Rust-Bausteine", ["Paket", "Version", "Quelle"], [[p.get("name"), p.get("version"), p.get("source")] for p in pk])] if pk else [])


def _w_go(n):
    b = n.get("build_info")
    if not b:
        return [], [], []
    m = b.get("module") or {}
    z = [["Einstellung", s.get("key"), s.get("value")] for s in m.get("settings") or []] + [["Baustein", d.get("path"), d.get("version")] for d in m.get("dependencies") or []]
    return [["Go-Version", b.get("go_version")], ["Go-Modul", m.get("path")]], [f"Go-Programm ({b.get('go_version')}), Modul {m.get('path') or 'unbekannt'}."], \
        [_tab("go", "Go: Bau-Angaben und Bausteine", ["Art", "Name", "Wert"], z)]


def _w_net(n):
    k = n.get("classification") or {}
    if k.get("status") in (None, "not-managed"):
        return [], [], []
    a, fw = n.get("assembly") or {}, n.get("target_frameworks") or []
    fwt = ", ".join(str(f.get("name") or f.get("value") or f) if isinstance(f, dict) else str(f) for f in fw[:3])
    fak = [["Laufzeit", f".NET ({k.get('runtime_family') or ''}, {k.get('implementation') or ''})"]]
    if a:
        fak.append(["Assembly", f"{a.get('name')} {a.get('version')}"])
    if fwt:
        fak.append(["Ziel-Framework", fwt])
    return fak, [f".NET-Programm: Klassen und Methoden sind mit Namen lesbar{f' ({fwt})' if fwt else ''}."], \
        [_tab("net_ref", ".NET: benutzte Bibliotheken", ["Name", "Version"], [[r.get("name"), r.get("version")] for r in n.get("references") or [] if isinstance(r, dict)])]


def _net_typ(t) -> str:
    """valuetype:20 (Name) / class:5 (Name) -> Name"""
    return re.sub(r"(?:valuetype|class):\d+ \(([^()]*)\)", r"\1", str(t or ""))


def _net_sig(m) -> str:
    s = m.get("signature") or {}
    if not isinstance(s, dict) or s.get("parse_status") != "decoded":
        return ""
    if s.get("kind") == "field":
        return _net_typ(s.get("field_type"))
    return f"{_net_typ(s.get('return_type'))} ({', '.join(_net_typ(p) for p in s.get('parameter_types') or [])})"


def _w_net_member(n):
    ty, me = n.get("types") or [], n.get("methods") or []
    zahl: dict = {}
    for m in me:
        zahl[m.get("declaring_type")] = zahl.get(m.get("declaring_type"), 0) + 1
    li = _lies(n, "user_strings", "literals", sonst=[]) or []
    txt = [x.get("value") or x.get("text") or x.get("decoded") if isinstance(x, dict) else x for x in li]

    return [["Klassen / Methoden", f"{len(ty)} / {len(me)}"]], [], [
        _tab("net_klassen", ".NET-Klassen", ["Klasse", "Methoden"], [[t.get("full_name") or t.get("name"), zahl.get(t.get("full_name") or t.get("name"), 0)] for t in ty]),
        _tab("net_methoden", ".NET-Methoden", ["Klasse", "Methode", "Signatur", "Token"], [[m.get("declaring_type"), m.get("name"), _net_sig(m)[:160], m.get("token")] for m in me]),
        _tab("net_texte", ".NET-Texte im Code", ["Text"], [[str(t)[:300]] for t in txt if t])]


def _w_net_enum(n):
    en = n.get("enums") or []
    return [], [], [_tab("net_enum", ".NET-Aufzählungen (feste Werte)", ["Name", "Werte"],
                         [[e.get("type"), ", ".join(f"{m.get('name')}={m.get('value')}" for m in (e.get("members") or [])[:30])] for e in en])] if en else []


def _w_net_nativ(n):
    z = []
    for p in n.get("pinvoke_imports") or []:
        z.append([p.get("import_scope_name"), p.get("import_name"), p.get("member_name")])
    return [], ([f"Ruft {len(z)} Windows-/C-Funktionen direkt auf (P/Invoke)."] if z else []), ([_tab("net_nativ", ".NET ruft diese Windows-/C-Funktionen auf", ["DLL", "Funktion", "aus"], z)] if z else [])


def _dn(d) -> str:
    """Name aus einem Zertifikat: erst der Klarname (CN), sonst alles."""
    if not isinstance(d, dict):
        return str(d or "")
    a = {x.get("oid_name"): x.get("value") for x in d.get("attributes") or [] if isinstance(x, dict)}
    return str(a.get("commonName") or a.get("organizationName") or d.get("text") or "")


def _datum(t) -> str:
    """460114235959Z (UTCTime) oder 20460114… -> 14.01.2046"""
    t = str((t or {}).get("text") if isinstance(t, dict) else t or "")
    if re.match(r"\d{4}-\d\d-\d\d", t):
        return f"{t[8:10]}.{t[5:7]}.{t[:4]}"
    m = re.match(r"(\d\d|\d{4})(\d\d)(\d\d)\d{4}", t[:12] if len(t) < 14 or not t[13].isdigit() else t)
    if not m:
        return t
    j = m.group(1) if len(m.group(1)) == 4 else ("19" if int(m.group(1)) >= 50 else "20") + m.group(1)
    return f"{m.group(3)}.{m.group(2)}.{j}"


def _w_cert(n):
    z = []
    for e in n.get("entries") or []:
        for c in _lies(e, "pkcs7", "certificates", sonst=[]) or []:
            z.append([_dn(c.get("subject")), _dn(c.get("issuer")), _datum(c.get("not_after") or _lies(c, "validity", "not_after")), c.get("der_sha256")])
    if z:
        aus = {x[1] for x in z if x[1] != x[0]}
        inh = next((x[0] for x in z if x[0] not in aus and "timestamp" not in x[0].lower()), z[0][0])
        bef = [f"Digital signiert von {inh}. Ob die Signatur noch gültig ist, prüft nur Windows (am PC)."]
    else:
        bef = ["Enthält eine Signatur, deren Zertifikate ich nicht lesen kann."] if n.get("entries") else ["Nicht digital signiert."]
    return [], bef, ([_tab("zertifikate", "Signatur-Zertifikate", ["Inhaber", "Aussteller", "Gültig bis", "SHA-256"], z)] if z else [])


def _w_overlay(n):
    r = [x for x in n.get("ranges") or [] if x.get("role") != "certificate_table"]
    if not r:
        return [], [], []
    return [], ["Hinter dem Programm hängen weitere Daten (typisch für Installer und selbstentpackende Archive)."], \
        [_tab("overlay", "Angehängte Daten", ["Offset", "Bytes"], [[hex(int(x.get("offset") or 0)), x.get("size")] for x in r])]


_RES = {1: "Mauszeiger", 2: "Bild", 3: "Symbol", 4: "Menü", 5: "Dialog", 6: "Texte", 9: "Tastenkürzel", 10: "Rohdaten", 11: "Meldungstabelle", 12: "Mauszeiger-Gruppe",
        14: "Symbol-Gruppe", 16: "Versionsangaben", 24: "Manifest"}


def _w_res(n):
    def nm(x):
        return x.get("name") or x.get("text") or x.get("value") or x.get("id") if isinstance(x, dict) else x
    z = [[_RES.get(nm(r.get("type")), nm(r.get("type"))), nm(r.get("name")), _lies(r, "payload", "location", "bytes"), _lies(r, "payload", "sha256")] for r in n.get("resources") or []]
    return [], [], ([_tab("ressourcen", "Ressourcen (Symbole, Texte, Dialoge)", ["Art", "Name", "Bytes", "SHA-256"], z)] if z else [])


def _w_tls(n):
    cb = _lies(n, "tls", "callbacks", sonst=[]) or []
    if not cb:
        return [], [], []
    return [], [f"{len(cb)} TLS-Startfunktionen laufen schon vor dem eigentlichen Einstieg."], [_tab("tls", "TLS-Startfunktionen", ["Adresse"], [[c.get("va") if isinstance(c, dict) else c] for c in cb])]


def _w_elfdep(n):
    ne = [x.get("name") for x in n.get("needed") or []]
    mx = [x.get("maximum") for x in n.get("derived_version_maxima") or []]
    fak = [["Lader", _lies(n, "interpreter", "path")]] if _lies(n, "interpreter", "path") else []
    if mx:
        fak.append(["Braucht mindestens", ", ".join(str(x).replace("_", " ") for x in mx if x)])
    im = n.get("imports") or []
    return fak, ([f"Braucht die Bibliotheken {', '.join(str(x) for x in ne[:12])}."] if ne else ["Statisch gebaut: braucht keine Bibliotheken."]), \
        [_tab("elf_importe", "Benutzte Funktionen aus Bibliotheken", ["Funktion", "Version", "Bibliothek"],
              [[i.get("name"), _lies(i, "version", "name"), _lies(i, "version", "file")] for i in im])]


def _w_elfnote(n):
    fak = []
    for e in n.get("entries") or []:
        g = e.get("gnu") or {}
        if g.get("build_id_hex") and not any(f[0] == "Build-ID" for f in fak):
            fak.append(["Build-ID", g["build_id_hex"]])
    return fak, [], []


def _w_init(n):
    e = n.get("entries") or []
    return [], [], ([_tab("init", "Startfunktionen (laufen vor main)", ["Art", "Adresse", "Name"], [[x.get("kind"), x.get("value_va"), _lies(x, "symbol", "name")] for x in e])] if e else [])


def _w_dwarf(n):
    u = n.get("units") or []
    if not u:
        return [], [], []
    return [], [f"Debug-Angaben enthalten: {n.get('total_units') or len(u)} Quelldateien mit Originalnamen."], \
        [_tab("dwarf", "Quelldateien aus den Debug-Angaben", ["Datei", "Ordner", "Compiler"], [[x.get("name"), x.get("comp_dir") or x.get("compilation_directory"), x.get("producer")] for x in u])]


def _w_apksig(n):
    z, ps = [], n.get("posture") or {}
    for sch, s in (n.get("schemes") or {}).items():
        for g in (s or {}).get("signers") or []:
            c = g.get("certificate") or {}
            z.append([sch, c.get("subject"), _datum(c.get("not_after")), c.get("sha256_fingerprint"), "ja" if all(d.get("matches_apk") for d in g.get("digests") or []) else "nein"])
    bef = [f"App ist signiert ({ps.get('strongest_scheme') or 'v1'}), Inhaber {z[0][1]}."] if z else ["App ist nicht signiert."]
    if ps.get("v1_only"):
        bef.append("Nur die alte v1-Signatur: der Inhalt ließe sich auf alten Android-Versionen unbemerkt ändern.")
    if z and any(x[4] == "nein" for x in z):
        bef.append("Achtung: Prüfsumme und Inhalt passen nicht zusammen, die APK wurde nach dem Signieren verändert.")
    return [], bef, [_tab("apk_sig", "App-Signatur", ["Verfahren", "Inhaber", "Gültig bis", "Fingerabdruck (SHA-256)", "Inhalt unverändert"], z)]


def _w_flutter(n):
    if not n.get("flutter_detected"):
        return [], [], []
    return [["Flutter", ", ".join(str(a.get("abi") if isinstance(a, dict) else a) for a in n.get("abis") or []) or "erkannt"]], ["Flutter-App: die Logik steckt als Maschinencode in libapp.so."], []


def _w_arch(n):
    z = [[c.get("rank"), f"{c.get('cpu_family')} {c.get('word_size') or ''} Bit {c.get('byte_order') or ''}", c.get("detector"), c.get("rationale")] for c in n.get("candidates") or []]
    return ([["Prozessor (REA)", z[0][1]]] if z else []), [], ([_tab("prozessor", "Erkannte Prozessoren", ["Rang", "Prozessor", "Verfahren", "Begründung"], z)] if z else [])


def _w_entropy(n):
    r = [x for x in n.get("runs") or [] if x.get("classification") == "high"]
    return [], ([f"{len(r)} dichte Bereiche (komprimiert oder verschlüsselt), der größte bei {hex(int(max(r, key=lambda x: x.get('length') or 0).get('offset') or 0))}."] if r else []), \
        ([_tab("dicht", "Dichte Bereiche (komprimiert/verschlüsselt)", ["Offset", "Bytes"], [[hex(int(x.get("offset") or 0)), x.get("length")] for x in r])] if r else [])


def _w_artifact(n):
    z, zahl = [], {}
    for s in n.get("substeps") or []:
        r = _lies(s, "evidence", "normalized_result", sonst={}) or {}
        fmt = {x.get("artifact_id"): x for x in r.get("nodes") or []}
        for o in r.get("occurrences") or []:
            k = fmt.get(o.get("artifact_id")) or {}
            z.append([o.get("path") or o.get("logical_path") or o.get("name") or "", k.get("format") or "", k.get("size") or k.get("bytes") or k.get("byte_length")])
            zahl[k.get("format") or "?"] = zahl.get(k.get("format") or "?", 0) + 1
    if len(z) < 2:
        return [], [], []
    bek = [f"{v}× {k}" for k, v in sorted(zahl.items(), key=lambda x: -x[1]) if k not in ("file", "?", "directory")][:6]
    return [["Dateien im Paket", len(z)]], ["Darin erkannt: " + ", ".join(bek) + "."] if bek else [], [_tab("inhalt", "Enthaltene Dateien", ["Pfad", "Format", "Bytes"], z)]


def _w_js(n):
    knoten = _lies(n, "graph", "nodes", sonst=[]) or []

    def p(k):
        return ((k.get("observations") or [{}])[0] or {}).get("properties") or {}
    gr: dict = {}
    for k in knoten:
        gr.setdefault(k.get("kind"), []).append(p(k))
    fak, bef, tab = [], [], []
    for x in gr.get("package", [])[:1]:
        fak.append(["JavaScript-Paket", f"{x.get('name') or ''} {x.get('version') or ''}".strip()])
    ep = [[x.get("value") or x.get("expression") or "", x.get("mechanism") or "", x.get("endpoint_kind") or ""] for x in gr.get("endpoint", [])]
    ipc = [[x.get("channel") or x.get("channel_expression") or "", x.get("operation") or "", x.get("side") or ""] for x in gr.get("ipc-channel", [])]
    mod = sorted({str(x.get("specifier") or x.get("declared_specifier") or "") for x in gr.get("javascript-module", [])} - {""})
    if gr.get("electron-main") or gr.get("browser-window"):
        bef.append("Electron-Programm: Oberfläche und Logik sind JavaScript und damit gut lesbar.")
    if ep:
        bef.append(f"Netzwerk-Aufrufe im JavaScript: {len(ep)}, z. B. " + ", ".join(str(e[0])[:60] for e in ep[:3]) + ".")
        tab.append(_tab("js_netz", "JavaScript: Netzwerk-Aufrufe", ["Ziel", "Aufruf", "Art"], ep))
    if ipc:
        tab.append(_tab("js_ipc", "Electron: Kanäle zwischen Oberfläche und Programm", ["Kanal", "Vorgang", "Seite"], ipc))
    if mod:
        tab.append(_tab("js_module", "JavaScript: benutzte Module", ["Modul"], [[m] for m in mod]))
    w = _lies(n, "summary", sonst={}) or {}
    if w.get("browser_windows"):
        fak.append(["Electron-Fenster", str(w["browser_windows"])])
    if n.get("statistics"):
        fak.append(["JavaScript-Dateien", str(_lies(n, "statistics", "parsed_javascript_files", sonst=0))])
    return fak, bef, tab


WANDLER = {
    "inspect-binary-hardening": _w_hardening, "inspect-pe-imports": _w_imports, "inspect-native-exports": _w_exports, "identify-native-toolchain": _w_toolchain,
    "inspect-rust-binary": _w_rust, "inspect-go-binary": _w_go, "inspect-managed-artifact": _w_net, "inspect-managed-members": _w_net_member,
    "inventory-managed-features": _w_net_enum, "inspect-managed-native-boundaries": _w_net_nativ, "inspect-pe-certificates": _w_cert, "inspect-pe-overlay": _w_overlay,
    "inspect-pe-resources": _w_res, "inspect-pe-load-config": _w_tls, "inspect-elf-dependencies": _w_elfdep, "inspect-elf-notes": _w_elfnote,
    "inspect-native-initializers": _w_init, "inspect-dwarf-units": _w_dwarf, "inspect-apk-signature": _w_apksig, "identify-flutter-build": _w_flutter,
    "inspect-firmware-architecture-candidates": _w_arch, "inspect-byte-entropy": _w_entropy, "inspect-artifact": _w_artifact, "analyze-javascript-application": _w_js,
}


def art_von(kopf: bytes, name: str = "") -> str:
    """Grobe Dateiart für die Analyse am PC (auf dem Server weiß das RE-Labor es schon)."""
    if kopf[:2] == b"MZ":
        return "pe"
    if kopf[:4] == b"\x7fELF":
        return "elf"
    if kopf[:4] == b"PK\x03\x04":
        return "apk" if name.lower().endswith(".apk") else "zip"
    return "asar" if name.lower().endswith(".asar") else "bin"


class Rea:
    def __init__(self, basis: Path, quelle: Path, node: str = "", ghidra: bool = True, log=None):
        self.basis, self.quelle, self.node_vorschlag = Path(basis).resolve(), Path(quelle).resolve(), node
        self.plattform = plattform()
        self.mit_ghidra = bool(ghidra and self.plattform in PAKETE["ghidra"])
        self.log = log or (lambda t: None)
        self._schloss = threading.Lock()
        self._node_ok: dict = {}

    # ---------- Stand ----------
    def _wunsch(self, was: str) -> dict:
        """Selbst geholte neuere Version {"version", bei Ghidra/jadx "url" und "sha256"}. {} = es gilt die mit Jarvis gelieferte."""
        try:
            x = json.loads(self._lese("soll.json") or "{}").get(was) or {}
        except ValueError:
            return {}
        return x if _zahl(x.get("version")) > _zahl(self.geliefert(was)) else {}

    def _merke_wunsch(self, was: str, x: dict | None) -> None:
        try:
            d = json.loads(self._lese("soll.json") or "{}")
        except ValueError:
            d = {}
        d.pop(was, None)
        (self.basis / "soll.json").write_text(json.dumps({**d, was: x} if x else d), "utf-8")

    @staticmethod
    def geliefert(was: str) -> str:
        return {"rea": REA_VERSION, "ghidra": GHIDRA_VERSION, "jadx": JADX_VERSION}[was]

    def _ver(self, was: str) -> str:
        return self._wunsch(was).get("version") or self.geliefert(was)

    def _soll(self) -> str:
        if w := self._wunsch("rea"):
            return "npm-" + w["version"]
        return hashlib.sha256(b"".join((self.quelle / f).read_bytes() for f in ("package.json", "package-lock.json"))).hexdigest()[:16]

    def _lese(self, name: str) -> str:
        try:
            return (self.basis / name).read_text("utf-8").strip()
        except OSError:
            return ""

    def node(self) -> str:
        for p in (self.node_vorschlag, str(self.basis / "node" / ("node.exe" if os.name == "nt" else "bin/node"))):
            if not p or not Path(p).is_file():
                continue
            if p not in self._node_ok:
                try:
                    v = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=20, **self._still()).stdout.strip()
                except (OSError, subprocess.SubprocessError):
                    v = ""
                self._node_ok[p] = node_passt(v) and bool(self._npm(p))
            if self._node_ok[p]:
                return p
        return ""

    @staticmethod
    def _npm(node: str) -> str:
        n = Path(node).resolve()
        for p in (n.parent.parent / "lib" / "node_modules" / "npm" / "bin" / "npm-cli.js", n.parent / "node_modules" / "npm" / "bin" / "npm-cli.js"):
            if p.is_file():
                return str(p)
        return ""

    def rea_js(self) -> Path:
        return self.basis / "pkg" / "node_modules" / "rea-agents" / "scripts" / "rea.mjs"

    def java(self) -> str:
        p = self.basis / "java"
        return str(p) if (p / "bin" / "javac").is_file() else ""

    def ghidra(self) -> str:
        p = self.basis / "ghidra"
        return str(p) if (p / "support" / "analyzeHeadless").is_file() else ""

    def jadx(self) -> str:
        p = self.basis / "jadx" / "bin" / "jadx"
        return str(p) if p.is_file() and self.java() else ""

    def bereit(self) -> bool:
        return bool(self.rea_js().is_file() and self.node())

    def ghidra_bereit(self) -> bool:
        return bool(self.mit_ghidra and self.bereit() and self.java() and self.ghidra())

    def aktuell(self) -> bool:
        return self.bereit() and self._lese("stand") == self._soll() and (not self.mit_ghidra or
                                                                         (self.ghidra_bereit() and self._lese("ghidra.stand") == self._ver("ghidra") and self._lese("java.stand") == JAVA_VERSION
                                                                          and self.jadx() and self._lese("jadx.stand") == self._ver("jadx")))

    def status(self) -> dict:
        b = self.bereit()
        return {"bereit": b, "version": self._lese("version") if b else "", "ghidra": self._ver("ghidra") if self.ghidra_bereit() else "", "ghidra_moeglich": self.mit_ghidra,
                "jadx": self._ver("jadx") if self.jadx() else "", "moeglich": self.plattform in PAKETE["node"], "aktuell": self.aktuell(), "plattform": self.plattform}

    # ---------- Einrichten ----------
    def _ssl(self):
        c = ssl.create_default_context()
        try:
            import certifi  # noqa: PLC0415
            c.load_verify_locations(certifi.where())
        except Exception:  # noqa: BLE001 - dann reichen die Zertifikate des Systems
            pass
        return c

    def _laden(self, was: str, ziel: Path, fortschritt, von: int, bis: int) -> Path:
        w = self._wunsch(was) if was in GITHUB else {}
        url, soll = (w["url"], w["sha256"]) if w else PAKETE[was][self.plattform]
        letzter: Exception | None = None
        for versuch in range(3):
            try:
                h, n = hashlib.sha256(), 0
                req = urllib.request.Request(url, headers={"User-Agent": "Jarvis-RE-Labor"})
                op = urllib.request.build_opener(urllib.request.ProxyHandler(), urllib.request.HTTPSHandler(context=self._ssl()))
                with op.open(req, timeout=60) as r, open(ziel, "wb") as f:
                    ges = int(r.headers.get("Content-Length") or 0)
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        f.write(b)
                        h.update(b)
                        n += len(b)
                        fortschritt(f"Lade {was.capitalize()}: {n >> 20}{f' von {ges >> 20}' if ges else ''} MB", von + int((bis - von) * (n / ges if ges else 0)))
                if h.hexdigest() != soll:
                    raise ReaFehler(f"Die Prüfsumme von {was.capitalize()} stimmt nicht. Ich habe die Datei verworfen.")
                return ziel
            except (OSError, ReaFehler) as exc:
                letzter = exc
                ziel.unlink(missing_ok=True)
                time.sleep(2 * versuch)
        raise ReaFehler(f"{was.capitalize()} konnte ich nicht laden: {str(letzter)[:200]}")

    @staticmethod
    def _zip(arch: Path, ziel: Path, ohne=()) -> None:
        """Entpackt ohne den obersten Ordner und behält Ausführrechte."""
        wurzel = ziel.resolve()
        with zipfile.ZipFile(arch) as z:
            for i in z.infolist():
                rel = i.filename.split("/", 1)[1] if "/" in i.filename else ""
                if not rel or i.is_dir() or rel.startswith(tuple(ohne) or ("\0",)):
                    continue
                p = (ziel / rel).resolve()
                if wurzel not in p.parents:
                    raise ReaFehler("Unerlaubter Pfad im Archiv.")
                p.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as q, open(p, "wb") as f:
                    shutil.copyfileobj(q, f, 1 << 20)
                if os.name != "nt" and (i.external_attr >> 16) & 0o111:
                    p.chmod(0o755)

    @staticmethod
    def _tar(t: tarfile.TarFile, ziel: Path, vor: str) -> None:
        """Entpackt nur, was unter vor/<ordner>/ liegt, ohne diesen Ordner; Verknüpfungen nach außen werden ausgelassen."""
        wurzel = ziel.resolve()
        for m in t:
            n = m.name.removeprefix("./")
            if not n.startswith(vor):
                continue
            rel = n[len(vor):].split("/", 1)
            if len(rel) < 2 or not rel[1]:
                continue
            p = ziel / rel[1]
            if ".." in Path(rel[1]).parts or (wurzel != p.parent.resolve() and wurzel not in p.parent.resolve().parents):
                raise ReaFehler("Unerlaubter Pfad im Archiv.")
            if m.isdir():
                p.mkdir(parents=True, exist_ok=True)
            elif m.issym():
                if os.path.isabs(m.linkname) or wurzel not in Path(os.path.normpath(wurzel / p.parent.relative_to(ziel) / m.linkname)).parents:
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                if not p.is_symlink() and not p.exists():
                    p.symlink_to(m.linkname)
            elif m.isfile():
                p.parent.mkdir(parents=True, exist_ok=True)
                with t.extractfile(m) as q, open(p, "wb") as f:
                    shutil.copyfileobj(q, f, 1 << 20)
                p.chmod(0o755 if m.mode & 0o111 else 0o644)

    @staticmethod
    def _deb(arch: Path, ziel: Path, vor: str) -> None:
        with open(arch, "rb") as f:
            if f.read(8) != b"!<arch>\n":
                raise ReaFehler("Das Java-Paket ist beschädigt.")
            while True:
                k = f.read(60)
                if len(k) < 60:
                    raise ReaFehler("Im Java-Paket fehlt der Inhalt.")
                n, name = int(k[48:58]), k[:16].decode("ascii", "replace").strip().rstrip("/")
                if name.startswith("data.tar"):
                    break
                f.seek(n + n % 2, 1)
            start = f.tell()

            class Teil:  # nur dieses Stück der Datei
                def read(self, m=-1):
                    rest = start + n - f.tell()
                    return f.read(rest if m is None or m < 0 else min(m, rest)) if rest > 0 else b""
            with tarfile.open(fileobj=Teil(), mode="r|" + name.rsplit(".", 1)[-1]) as t:
                Rea._tar(t, ziel, vor)

    def _tauschen(self, neu: Path, name: str, behalten: bool = False) -> None:
        z, alt = self.basis / name, self.basis / (name + ".alt")
        _weg(alt)
        if z.exists():
            z.rename(alt)
        neu.rename(z)
        if not behalten:
            _weg(alt)

    def _rea_holen(self, p: Path, tmp: Path) -> str:
        """REA mit allen Paketen nach p laden (Prüfsummen von npm, ohne Installations-Skripte der Pakete). Rückgabe: Version."""
        p.mkdir()
        for f in ("package.json", "package-lock.json"):
            shutil.copyfile(self.quelle / f, p / f)
        env = self._umgebung(netz=True)
        env["npm_config_cache"] = str(tmp / "npm")
        npm = lambda *a: subprocess.run([self.node(), self._npm(self.node()), *a, "--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error"],  # noqa: E731
                                        cwd=p, env=env, capture_output=True, timeout=1800, **self._still())
        r = None
        if w := self._wunsch("rea"):   # Prüfsummen-Liste für die neuere Version aus der npm-Registry erneuern
            r = npm("install", "--package-lock-only", "--save-exact", f"rea-agents@{w['version']}")
        if not r or not r.returncode:
            r = npm("ci")
        js = p / "node_modules" / "rea-agents"
        if r.returncode or not (js / "scripts" / "rea.mjs").is_file():
            raise ReaFehler("REA konnte ich nicht laden: " + (r.stderr or r.stdout).decode("utf-8", "replace").strip()[-300:])
        return json.loads((js / "package.json").read_text("utf-8")).get("version", "")

    def _archiv_auspacken(self, was: str, a: Path, z: Path) -> None:
        z.mkdir()
        if was == "ghidra":
            self._zip(a, z, ohne=("docs/",))
        else:
            with zipfile.ZipFile(a) as arch:          # ohne gemeinsamen obersten Ordner; extractall hält Pfade im Ziel
                arch.extractall(z)
            if (z / "bin" / "jadx").is_file():
                (z / "bin" / "jadx").chmod(0o755)
        a.unlink()

    # ---------- Neuere Version holen ----------
    def _netz(self, url: str) -> dict:
        op = urllib.request.build_opener(urllib.request.ProxyHandler(), urllib.request.HTTPSHandler(context=self._ssl()))
        with op.open(urllib.request.Request(url, headers={"User-Agent": "Jarvis-RE-Labor", "Accept": "application/json"}), timeout=30) as r:
            return json.loads(r.read(20_000_000))

    def neueste(self, was: str) -> dict:
        """Neueste Version laut offizieller Quelle, mit Prüfsumme."""
        if was == "rea":
            return {"version": str(self._netz("https://registry.npmjs.org/rea-agents/latest")["version"])}
        repo, muster = GITHUB[was]
        for a in self._netz(f"https://api.github.com/repos/{repo}/releases/latest").get("assets") or []:
            m, d = re.fullmatch(muster, str(a.get("name"))), str(a.get("digest") or "")
            url = str(a.get("browser_download_url") or "")
            if m and re.fullmatch(r"sha256:[0-9a-f]{64}", d) and url.startswith(f"https://github.com/{repo}/releases/download/"):
                return {"version": m[1], "url": url, "sha256": d[7:]}
        raise ReaFehler(f"Zur neuesten Version von {NAMEN[was]} gibt es gerade keine Datei mit Prüfsumme.")

    def _probe_stand(self) -> dict:
        """Was REA an einem kleinen Programm und einer kleinen JavaScript-App erkennt: {Prüfung: Zahl der Ergebnisse}. Vorher und nachher verglichen."""
        t = Path(tempfile.mkdtemp(prefix="probe-", dir=self._ordner("heim/tmp")))
        out: dict = {}
        try:
            (t / "app").mkdir()
            (t / "app" / "package.json").write_text('{"name":"probe","version":"1.0.0","main":"main.js"}', "utf-8")
            (t / "app" / "main.js").write_text('const fs=require("fs");module.exports=()=>fetch("https://example.org/api").then(r=>r.json());\n', "utf-8")
            prog = next((x for x in ("/usr/bin/true", "/bin/true", "/bin/ls") if Path(x).is_file()), "")
            for art, d in (("elf", prog), ("js", t / "app")):
                if d:
                    e = self.analyse(Path(d), art, "Probe")
                    out.update({f"{art}: {x['name']}": True for x in e["schritte"] if x["ok"]})
                    out.update({f"{art}: Tabelle {x['titel']}": True for x in e["tabellen"]})
            return out
        finally:
            _weg(t)

    def _probe(self, was: str, vorher: dict) -> str:
        """Läuft die neue Version wirklich mit Jarvis? "" = ja, sonst der Grund."""
        t = Path(tempfile.mkdtemp(prefix="probe-", dir=self._ordner("heim/tmp")))
        try:
            if was == "rea":
                nachher = self._probe_stand()
                fehlt = [k for k in vorher if k not in nachher]
                if fehlt:
                    return "liefert nicht mehr alles: " + ", ".join(fehlt[:4])
            if was in ("rea", "ghidra") and self.mit_ghidra and self.ghidra() and self.java():
                if '"healthy":false' in json.dumps(self.rufen("doctor", "--provider", "ghidra", timeout=300, roh=True)).replace(" ", ""):
                    return "besteht die Selbstprüfung mit Ghidra nicht."
                self.dekompilieren(Path("/usr/bin/true" if Path("/usr/bin/true").is_file() else "/bin/true"), t / "c", limit=3, timeout=900)
            if was == "jadx":
                (t / "Probe.java").write_text('public class Probe { static int doppelt(int x) { return x * 2; } }', "utf-8")
                subprocess.run([str(Path(self.java()) / "bin" / "javac"), "-d", str(t), str(t / "Probe.java")], check=True, capture_output=True, timeout=120, env=self._umgebung())
                self.java_quellcode(t / "Probe.class", t / "java", "class", timeout=300)
                if not any("doppelt" in x.read_text("utf-8", "replace") for x in (t / "java").rglob("*") if x.is_file()):
                    return "übersetzt ein einfaches Programm nicht richtig zurück."
            return ""
        except (ReaFehler, OSError, subprocess.SubprocessError) as exc:
            return str(exc)[:240]
        finally:
            _weg(t)

    def aktualisieren(self, was: str, fortschritt=None) -> str:
        """Neueste Version von rea, ghidra oder jadx holen, ausprobieren und nur dann behalten. Rückgabe: Version."""
        fs = fortschritt or (lambda t, p: None)
        name, ordner = NAMEN[was], "pkg" if was == "rea" else was
        if not self.bereit() or (was != "rea" and not (self.java() and (self.basis / ordner).is_dir())):
            raise ReaFehler(f"{name} ist noch nicht eingerichtet.")
        if not self._schloss.acquire(blocking=False):
            raise ReaFehler("REA wird gerade eingerichtet, bitte danach nochmal.")
        try:
            x, stand = self.neueste(was), "version" if was == "rea" else was + ".stand"
            ist, wunsch_alt = self._lese(stand), self._wunsch(was)
            if _zahl(x["version"]) <= _zahl(ist):
                return ist
            if shutil.disk_usage(self.basis).free < (PLATZ_GHIDRA if was == "ghidra" else PLATZ_REA):
                raise ReaFehler(f"Zu wenig freier Platz für {name} {x['version']}.")
            tmp = self.basis / "laden"
            _weg(tmp)
            tmp.mkdir()
            vorher = {}
            if was == "rea":
                fs("Merke, was REA jetzt erkennt", 5)
                vorher = self._probe_stand()
            behalten = getauscht = False
            try:
                self._merke_wunsch(was, x)
                fs(f"Lade {name} {x['version']}", 15)
                neu = tmp / ordner
                if was == "rea":
                    self._rea_holen(neu, tmp)
                else:
                    self._archiv_auspacken(was, self._laden(was, tmp / f"{was}.zip", fs, 15, 70), neu)
                if was == "ghidra":
                    m = re.search(r"^application\.java\.min=(\d+)", self._text(neu / "Ghidra" / "application.properties"), re.M)
                    if m and int(m[1]) > _zahl(JAVA_VERSION)[0]:
                        raise ReaPasstNicht(x["version"], f"Ghidra {x['version']} braucht Java {m[1]}, Jarvis bringt Java {_zahl(JAVA_VERSION)[0]} mit.")
                self._tauschen(neu, ordner, behalten=True)
                getauscht = True
                fs(f"Probiere {name} {x['version']} aus", 75)
                if grund := self._probe(was, vorher):
                    raise ReaPasstNicht(x["version"], f"{name} {x['version']} {grund}")
                (self.basis / stand).write_text(x["version"], "utf-8")
                if was == "rea":
                    (self.basis / "stand").write_text(self._soll(), "utf-8")
                behalten = True
                return x["version"]
            finally:
                if not behalten:
                    self._merke_wunsch(was, wunsch_alt or None)
                    alt = self.basis / (ordner + ".alt")
                    if getauscht and alt.exists():
                        _weg(self.basis / ordner)
                        alt.rename(self.basis / ordner)
                _weg(self.basis / (ordner + ".alt"))
        finally:
            _weg(self.basis / "laden")
            self._schloss.release()

    def zurueck(self, was: str) -> str:
        """Selbst geholte Version verwerfen. Danach lädt einrichten() wieder die mit Jarvis gelieferte. Rückgabe: verworfene Version."""
        v = self._wunsch(was).get("version", "")
        self._merke_wunsch(was, None)
        return v

    @staticmethod
    def _text(p: Path) -> str:
        try:
            return p.read_text("utf-8", "replace")
        except OSError:
            return ""

    def einrichten(self, fortschritt=None, neu: bool = False) -> dict:
        """Alles Fehlende laden. fortschritt(text, prozent). Schon Vorhandenes bleibt, bis das Neue vollständig da ist."""
        fs = fortschritt or (lambda t, p: None)
        if self.plattform not in PAKETE["node"]:
            raise ReaFehler(f"REA gibt es für dieses System nicht ({self.plattform}).")
        if not self._schloss.acquire(blocking=False):
            raise ReaFehler("REA wird gerade schon eingerichtet.")
        try:
            self.basis.mkdir(parents=True, exist_ok=True)
            if neu:
                for f in ("stand", "ghidra.stand", "java.stand", "jadx.stand"):
                    (self.basis / f).unlink(missing_ok=True)
            tmp = self.basis / "laden"
            _weg(tmp)
            tmp.mkdir()
            gh_fehlt = self.mit_ghidra and not (self.ghidra() and self._lese("ghidra.stand") == self._ver("ghidra"))
            ja_fehlt = self.mit_ghidra and not (self.java() and self._lese("java.stand") == JAVA_VERSION)
            rea_fehlt = not self.rea_js().is_file() or self._lese("stand") != self._soll()
            braucht = (PLATZ_REA if rea_fehlt else 0) + (PLATZ_GHIDRA if gh_fehlt or ja_fehlt else 0)
            frei = shutil.disk_usage(self.basis).free
            if frei < braucht:
                raise ReaFehler(f"Zu wenig Platz: {braucht / 1e9:.1f} GB nötig, {frei / 1e9:.1f} GB frei.")
            if not self.node():
                a = self._laden("node", tmp / "node.arch", fs, 1, 10)
                fs("Packe Node aus", 11)
                z = tmp / "node"
                z.mkdir()
                if a.read_bytes()[:2] == b"PK":
                    self._zip(a, z)
                else:
                    with tarfile.open(a, "r:xz") as t:
                        self._tar(t, z, "")
                a.unlink()
                self._tauschen(z, "node")
                self._node_ok.clear()
                if not self.node():
                    raise ReaFehler("Node lässt sich hier nicht starten.")
            if rea_fehlt:
                fs(f"Lade REA {self._ver('rea')} (rund 240 MB)", 14)
                p = tmp / "pkg"
                v = self._rea_holen(p, tmp)
                self._tauschen(p, "pkg")
                (self.basis / "version").write_text(v, "utf-8")
                (self.basis / "stand").write_text(self._soll(), "utf-8")
                _weg(tmp / "npm")
            if ja_fehlt:
                a = self._laden("java", tmp / "java.deb", fs, 30, 42)
                fs("Packe Java aus", 43)
                z = tmp / "java"
                z.mkdir()
                self._deb(a, z, "usr/lib/jvm/")
                a.unlink()
                _weg(z / "jmods")
                (z / "lib" / "src.zip").unlink(missing_ok=True)
                if not (z / "bin" / "javac").is_file():
                    raise ReaFehler("Im Java-Paket fehlt javac.")
                self._tauschen(z, "java")
                (self.basis / "java.stand").write_text(JAVA_VERSION, "utf-8")
            if gh_fehlt:
                a = self._laden("ghidra", tmp / "ghidra.zip", fs, 46, 86)
                fs("Packe Ghidra aus", 88)
                z = tmp / "ghidra"
                self._archiv_auspacken("ghidra", a, z)
                self._tauschen(z, "ghidra")
                (self.basis / "ghidra.stand").write_text(self._ver("ghidra"), "utf-8")
            if self.mit_ghidra and not (self.jadx() and self._lese("jadx.stand") == self._ver("jadx")):
                a = self._laden("jadx", tmp / "jadx.zip", fs, 89, 93)
                z = tmp / "jadx"
                self._archiv_auspacken("jadx", a, z)
                self._tauschen(z, "jadx")
                (self.basis / "jadx.stand").write_text(self._ver("jadx"), "utf-8")
            if self.mit_ghidra and (gh_fehlt or ja_fehlt or rea_fehlt):
                fs("Prüfe Ghidra", 94)
                d = self.rufen("doctor", "--provider", "ghidra", timeout=300, roh=True)
                txt = json.dumps(d)
                if '"healthy": false' in txt or '"healthy":false' in txt:
                    self.log(f"[REA] Ghidra-Prüfung: {txt[:800]}")
                    raise ReaFehler("Ghidra ist da, meldet aber einen Fehler bei der Selbstprüfung.")
            fs("Fertig", 100)
            return self.status()
        finally:
            _weg(self.basis / "laden")
            self._schloss.release()

    # ---------- Aufruf ----------
    @staticmethod
    def _still() -> dict:
        return {"creationflags": 0x08000000} if os.name == "nt" else {}

    def _umgebung(self, netz: bool = False, speicher_mb: int = 0) -> dict:
        """Nur das Nötigste: keine Schlüssel, eigenes Zuhause, ohne netz=True zeigt der Proxy ins Leere."""
        heim = self.basis / "heim"
        tmp = heim / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        node = self.node()
        pfad = [str(Path(node).parent)] if node else []
        env = {"HOME": str(heim), "TMPDIR": str(tmp), "TEMP": str(tmp), "TMP": str(tmp), "LANG": "C.UTF-8", "DO_NOT_TRACK": "1", "NO_COLOR": "1", "CI": "1",
               "NO_UPDATE_NOTIFIER": "1", "REA_AGENT_RESULT_BUDGET_BYTES": "10485760"}
        if os.name == "nt":
            env.update({k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "SYSTEMDRIVE", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE") if k in os.environ})
            env.update(USERPROFILE=str(heim), APPDATA=str(heim), LOCALAPPDATA=str(heim))
            pfad += [os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")]
        else:
            pfad += ["/usr/local/bin", "/usr/bin", "/bin"]
        env["PATH"] = os.pathsep.join(pfad)
        if netz:
            env.update({k: v for k, v in os.environ.items() if k.lower() in ("http_proxy", "https_proxy", "no_proxy", "ssl_cert_file", "node_extra_ca_certs")})
        else:
            env.update({k: "http://127.0.0.1:9" for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}, NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
        if self.ghidra_bereit():
            env.update(GHIDRA_INSTALL_DIR=self.ghidra(), JAVA_HOME=self.java(), GHIDRA_HEADLESS_MAXMEM=f"{max(1024, speicher_mb or 2048)}M",
                       REA_GHIDRA_STARTUP_TIMEOUT_MS=str(3 * 3600 * 1000))
        return env

    def rufen(self, befehl: str, *args: str, timeout: float = 240, roh: bool = False, abbruch=None, takt=None, speicher_mb: int = 0) -> dict:
        """Einen erlaubten REA-Befehl ausführen. abbruch() -> True beendet ihn, takt() wird etwa jede Sekunde aufgerufen."""
        if befehl not in ERLAUBT:
            raise ReaFehler(f"Der REA-Befehl {befehl} ist in Jarvis nicht erlaubt.")
        if not self.bereit():
            raise ReaFehler("REA ist noch nicht eingerichtet.")
        cmd = [self.node(), str(self.rea_js()), befehl, *[str(a) for a in args], "--json"]
        extra = self._still()
        if os.name != "nt":
            extra["start_new_session"] = True
            if shutil.which("nice"):
                cmd = ["nice", "-n", "10", *cmd]
        with tempfile.TemporaryFile() as aus, tempfile.TemporaryFile() as err:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=aus, stderr=err, env=self._umgebung(speicher_mb=speicher_mb), cwd=self.basis, **extra)
            t0, grund = time.time(), ""
            try:
                while p.poll() is None:
                    if abbruch and abbruch():
                        grund = "Abgebrochen."
                    elif time.time() - t0 > timeout:
                        grund = f"Zeitlimit ({int(timeout / 60) or 1} Min.) erreicht."
                    if grund:
                        break
                    if takt:
                        takt()
                    try:
                        p.wait(1.0 if takt else 0.25)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                self._beenden(p)
            if grund:
                raise ReaFehler(grund)
            aus.seek(0)
            txt = aus.read(MAX_AUSGABE)
            err.seek(0, 2)
            err.seek(max(0, err.tell() - 2000))
            fehl = err.read().decode("utf-8", "replace")
        try:
            d = json.loads(txt)
        except ValueError:
            raise ReaFehler("REA hat nichts Lesbares geantwortet: " + (fehl.strip()[-300:] or f"Code {p.returncode}")) from None
        if isinstance(d, dict) and d.get("code") and d.get("message") and "normalized_result" not in d:
            raise ReaFehler(str(d["message"])[:400])
        if roh:
            return d
        buendel = _lies(d, "evidence_bundle", "path")
        if buendel:  # großes Ergebnis: steht vollständig in einer Datei im eigenen Zuhause
            bp = Path(buendel).resolve()
            if (self.basis / "heim").resolve() in bp.parents and bp.is_file():
                recs = json.loads(bp.read_text("utf-8")).get("records") or []
                bp.unlink(missing_ok=True)
                op = befehl.replace("-", "_")
                d = next((r for r in recs if r.get("operation") == op), recs[-1] if recs else {})
        n = d.get("normalized_result") if isinstance(d, dict) else None
        return n if isinstance(n, dict) else d

    def aufraeumen(self) -> int:
        """Nach einem Neustart von Jarvis: übrig gebliebene eigene Prozesse (Ghidra läuft in einer eigenen Gruppe) beenden, Zwischendateien löschen."""
        n, heim = 0, self.basis / "heim"
        if os.name != "nt" and heim.is_dir():
            marke = f"HOME={heim}".encode()
            for d in Path("/proc").glob("[0-9]*"):
                try:
                    if int(d.name) != os.getpid() and marke in (d / "environ").read_bytes().split(b"\0"):
                        os.kill(int(d.name), signal.SIGKILL)
                        n += 1
                except (OSError, ValueError):
                    continue
        _weg(heim / "tmp")
        return n

    @staticmethod
    def _beenden(p: subprocess.Popen) -> None:
        if os.name == "nt":
            if p.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=0x08000000)
        else:
            try:  # auch Kinder (Ghidra/Java), die übrig geblieben sind
                os.killpg(p.pid, signal.SIGTERM if p.poll() is None else signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            if p.poll() is None:
                try:
                    p.wait(8)
                except subprocess.TimeoutExpired:
                    pass
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            pass

    # ---------- Analyse ----------
    def _js_ordner(self, datei: Path, ziel: Path) -> bool:
        """Web-Teile (JavaScript) aus APK/ZIP holen: höchstens 4000 Dateien und 200 MB."""
        n = ges = 0
        with zipfile.ZipFile(datei) as z:
            for i in z.infolist():
                f = i.filename
                if i.is_dir() or not re.search(r"\.(m?js|cjs|html?|json|asar)$", f, re.I) or i.file_size > 40 << 20 or n >= 4000 or ges > 200 << 20:
                    continue
                p = (ziel / f).resolve()
                if ziel.resolve() not in p.parents or len(str(p)) > 240:
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with z.open(i) as q, open(p, "wb") as a:
                        shutil.copyfileobj(q, a, 1 << 20)
                except (OSError, RuntimeError, zipfile.BadZipFile):
                    continue
                n, ges = n + bool(re.search(r"\.(m?js|cjs|asar)$", f, re.I)), ges + i.file_size
        return n > 0

    def analyse(self, datei: Path, art: str, name: str = "", fortschritt=None) -> dict:
        """Alle passenden REA-Prüfungen. Ordner (installierte Electron-Programme) gehen mit art='js'."""
        datei = Path(datei)
        ops = [(o, datei) for o in OPS.get(art, [])]
        fs = fortschritt or (lambda t, p: None)
        arbeit = Path(tempfile.mkdtemp(prefix="rea-", dir=self._ordner("heim/tmp")))
        try:
            if art in ("js", "asar"):
                q = datei
                if art == "asar" and datei.suffix.lower() != ".asar":
                    q = arbeit / "app.asar"
                    shutil.copyfile(datei, q)
                ops = [("analyze-javascript-application", q)]
            elif art in ("apk", "zip", "jar"):
                (arbeit / "js").mkdir()
                try:
                    if self._js_ordner(datei, arbeit / "js"):
                        ops.append(("analyze-javascript-application", arbeit / "js"))
                except (OSError, zipfile.BadZipFile):
                    pass
            if not ops:
                raise ReaFehler("Für diese Dateiart hat REA keine Prüfung. Dafür gibt es die eigenen Reiter im RE-Labor.")
            erg, offen, fertig = {}, list(ops), [0]
            t0 = time.time()

            def eins(o):
                try:
                    r = self.rufen(o[0], str(o[1]), timeout=300)
                    w = WANDLER[o[0]](r)
                except ReaFehler as exc:
                    w = str(exc)
                except Exception as exc:  # noqa: BLE001 - eine Prüfung darf die anderen nicht stoppen
                    self.log(f"[REA] {o[0]}: {exc!r}")
                    w = f"Antwort nicht verstanden ({type(exc).__name__})"
                fertig[0] += 1
                fs(TITEL.get(o[0], o[0]), int(100 * fertig[0] / max(1, len(offen))))
                return o[0], w
            with ThreadPoolExecutor(3) as ex:
                erg.update(ex.map(eins, ops))
                if art == "pe" and isinstance(erg.get("inspect-managed-artifact"), tuple) and erg["inspect-managed-artifact"][0]:
                    netz = [(o, datei) for o in _NET]
                    offen += netz
                    erg.update(ex.map(eins, netz))
            fakten, befunde, tabellen, schritte = [], [], [], []
            for o, _q in offen:
                w = erg.get(o)
                if isinstance(w, str):
                    schritte.append({"name": TITEL.get(o, o), "ok": False, "text": w[:300]})
                    continue
                schritte.append({"name": TITEL.get(o, o), "ok": True, "text": ""})
                fakten += [[a, str(b)] for a, b in w[0] if b not in (None, "")]
                befunde += [b for b in w[1] if b]
                tabellen += [t for t in w[2] if t and t["zeilen"]]
            if not any(s["ok"] for s in schritte):
                raise ReaFehler("REA konnte die Datei nicht auswerten: " + schritte[0]["text"])
            return {"version": self._lese("version"), "t": time.time(), "dauer": round(time.time() - t0, 1), "art": art, "name": name or datei.name,
                    "fakten": fakten, "befunde": befunde, "tabellen": tabellen, "schritte": schritte}
        finally:
            _weg(arbeit)
            _weg(self.basis / "heim" / ".cache" / "rea" / "evidence")

    def _ordner(self, rel: str) -> Path:
        p = self.basis / rel
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ---------- Quellcode: .NET (REA) ----------
    def net_quellcode(self, datei: Path, ziel: Path) -> int:
        """Je .NET-Klasse eine lesbare Datei: Felder, Methoden mit Signatur und Befehlen (IL), Namen und Texte eingesetzt."""
        n = self.rufen("inspect-managed-members", str(datei), timeout=600)
        ty, me, fe = n.get("types") or [], n.get("methods") or [], n.get("fields") or []
        if not me:
            raise ReaFehler("In dieser .NET-Datei finde ich keine Methoden.")
        namen = {x["token"]: str(x.get("full_name") or x.get("name")) for x in ty}
        namen.update({x["token"]: f"{x.get('declaring_type')}.{x.get('name')}" for x in [*me, *fe]})
        namen.update({x["token"]: f"{x.get('parent_name') or ''}.{x.get('name')}" for x in n.get("member_refs") or []})
        texte = {x.get("token"): x.get("value") for x in _lies(n, "user_strings", "literals", sonst=[]) or []}
        rufe = {(x.get("caller_token"), x.get("il_offset")): f"{x.get('target_declaring_type') or ''}.{x.get('target_name')}" for x in n.get("call_edges") or [] if x.get("target_name")}
        felder, methoden = {}, {}
        for x in fe:
            felder.setdefault(x.get("declaring_type_token"), []).append(x)
        for x in me:
            methoden.setdefault(x.get("declaring_type_token"), []).append(x)
        q = _Schreiber(ziel)
        for t in ty:
            z = [f"class {t.get('full_name') or t.get('name')}" + (f" : {namen[t['extends_token']]}" if t.get("extends_token") in namen else ""), "{"]
            for f in felder.get(t["token"], []):
                k = _lies(f, "constant", "value")
                z.append(f"    {_net_sig(f)} {f.get('name')}" + (f" = {json.dumps(k, ensure_ascii=False)}" if k is not None else "") + ";")
            for m in methoden.get(t["token"], []):
                sg = _net_sig(m)
                ret, _, par = sg.partition(" (")
                z += ["", f"    {ret} {m.get('name')}({par or ')'}   // {m['token']}", "    {"]
                for a in _lies(m, "body", "anchors", sonst=[]) or []:
                    o, art = a.get("operand"), a.get("operand_kind")
                    if art == "string":
                        o = json.dumps(texte.get(o, o), ensure_ascii=False)
                    elif art in ("method", "field", "type"):
                        o = rufe.get((m["token"], a.get("il_offset"))) or namen.get(o, o)
                    elif art == "branch":
                        o = f"-> IL_{int(o):04x}" if str(o).lstrip("-").isdigit() else o
                    z.append(f"        IL_{int(a.get('il_offset') or 0):04x}: {a.get('opcode')}" + (f" {o}" if o is not None else ""))
                z.append("    }")
            z.append("}")
            if len(z) > 3:
                q.dazu(t["token"], str(t.get("full_name") or t.get("name")), "\n".join(z))
        return q.fertig()

    # ---------- Quellcode: JavaScript (Electron, Web-Apps) ----------
    @staticmethod
    def _js_text(name: str, b: bytes) -> str:
        t = b.decode("utf-8", "replace")
        if re.search(r"\.(m?js|cjs)$", name, re.I) and len(t) / (t.count("\n") + 1) > 300:
            t = js_umbrechen(t)
        return t[:3_000_000]

    def js_quellcode(self, datei: Path, ziel: Path, art: str) -> int:
        """Alle JavaScript-/HTML-Dateien aus APK, ZIP oder app.asar zum Lesen ablegen (gepackte Zeilen umgebrochen)."""
        q = _Schreiber(ziel)
        for name, b in js_dateien(Path(datei), art):
            t = self._js_text(name, b)
            if "\0" not in t[:2000]:
                q.dazu(name, name, t)
        if not q.n:
            raise ReaFehler("In dieser Datei steckt kein JavaScript.")
        return q.fertig()

    def java_quellcode(self, datei: Path, ziel: Path, art: str, fortschritt=None, abbruch=None, timeout: float = 3600) -> int:
        """APK, DEX, JAR oder .class mit jadx zu Java, dazu HTML/JavaScript aus dem Paket. Eigener Code zuerst, bekannte Bibliotheken danach."""
        if not self.jadx():
            raise ReaFehler("jadx ist auf diesem System nicht eingerichtet.")
        fs = fortschritt or (lambda t, p: None)
        arbeit = Path(tempfile.mkdtemp(prefix="jadx-", dir=self._ordner("heim/tmp")))
        try:
            q = arbeit / f"datei.{art}"           # jadx erkennt die Art an der Endung
            shutil.copyfile(datei, q)
            env = {**self._umgebung(), "JAVA_HOME": self.java(), "JAVA_OPTS": "-Xmx2g"}
            with tempfile.TemporaryFile() as aus:
                p = subprocess.Popen(["sh", self.jadx(), "--no-res", "--show-bad-code", "-j", "2", "-d", str(arbeit / "aus"), str(q)], stdin=subprocess.DEVNULL, stdout=aus, stderr=aus,
                                     env=env, cwd=arbeit, start_new_session=True)
                t0, grund = time.time(), ""
                try:
                    while p.poll() is None and not grund:
                        grund = "Abgebrochen." if abbruch and abbruch() else "Zeitlimit erreicht." if time.time() - t0 > timeout else ""
                        fs(f"jadx übersetzt zurück zu Java ({int(time.time() - t0)} s)", 0)
                        try:
                            p.wait(1.0)
                        except subprocess.TimeoutExpired:
                            pass
                finally:
                    self._beenden(p)
                if grund:
                    raise ReaFehler(grund)
                aus.seek(0)
                fehl = aus.read().decode("utf-8", "replace")
            w = arbeit / "aus" / "sources"
            alle = sorted(w.rglob("*.java"), key=lambda x: (bool(_JAVA_LIB.match(x.relative_to(w).as_posix())), x.relative_to(w).as_posix())) if w.is_dir() else []
            s = _Schreiber(ziel)
            for x in alle:
                n = x.relative_to(w).as_posix()[:-5].replace("/", ".")
                s.dazu(n, n, x.read_text("utf-8", "replace")[:3_000_000])
            if art in ("apk", "jar"):
                for name, b in js_dateien(q, art):
                    s.dazu(name, name, self._js_text(name, b))
            if not s.n:
                raise ReaFehler("jadx hat keinen Java-Code gefunden: " + fehl.strip()[-200:])
            return s.fertig()
        except zipfile.BadZipFile:
            raise ReaFehler("Das Paket ist beschädigt.") from None
        finally:
            _weg(arbeit)

    # ---------- Quellcode (Ghidra) ----------
    def dekompilieren(self, datei: Path, ziel: Path, args: tuple = (), fortschritt=None, abbruch=None, timeout: float = 3 * 3600, speicher_mb: int = 0, limit: int = 0) -> dict:
        """Alle Funktionen als C-Pseudocode nach ziel/functions. Setzt eine unterbrochene Arbeit fort."""
        if not self.ghidra_bereit():
            raise ReaFehler("Ghidra ist auf diesem System nicht eingerichtet." if self.mit_ghidra else "Ghidra läuft nur auf dem Jarvis-Server (64-Bit-Linux).")
        fs = fortschritt or (lambda t, p: None)
        ziel = Path(ziel)
        ziel.parent.mkdir(parents=True, exist_ok=True)
        weiter = (ziel / "decompile-journal.jsonl").is_file()
        if ziel.exists() and not weiter:
            _weg(ziel)
        t0 = time.time()

        def takt():
            n = 0
            try:
                n = sum(1 for _ in os.scandir(ziel / "functions"))
            except OSError:
                pass
            fs(f"{n} Funktionen geschrieben" if n else f"Ghidra untersucht das Programm ({int(time.time() - t0) // 60} Min.)", n)
        a = [str(datei), "--output", str(ziel), "--provider", "ghidra", *args]
        if weiter:
            a.append("--resume")
        if limit:
            a += ["--limit", str(limit)]
        fehler = ""
        try:
            d = self.rufen("decompile-all", *a, timeout=timeout, abbruch=abbruch, takt=takt, speicher_mb=speicher_mb)
        except ReaFehler as exc:
            d, fehler = {}, str(exc)
        fk = funktionen_index(ziel)
        if not fk:
            raise ReaFehler(fehler or "Ghidra hat keine Funktionen gefunden.")
        c = d.get("counts") or {}
        return {"funktionen": len(fk), "offen": int(c.get("remaining") or 0), "fehler": fehler, "fehlgeschlagen": int(c.get("failed") or 0), "dauer": round(time.time() - t0)}


# ---------------- JavaScript aus Paketen holen ----------------
_JAVA_LIB = re.compile(r"(androidx?|kotlinx?|javax?|okhttp3|okio|retrofit2|dagger|io/reactivex|org/(apache|json|jetbrains|intellij|slf4j|chromium)|com/(google|android|facebook|squareup|bumptech|fasterxml)|defpackage)/")
_JS_RX = re.compile(r"\.(m?js|cjs|html?|vue|ts)$", re.I)


def asar_dateien(datei: Path):
    """app.asar (Electron) lesen: (Pfad, Offset, Bytes) je Datei."""
    with open(datei, "rb") as f:
        k = f.read(16)
        if len(k) < 16 or struct.unpack_from("<I", k)[0] != 4:
            raise ReaFehler("Das ist kein gültiges asar-Paket.")
        kopf, n = struct.unpack_from("<I", k, 4)[0], struct.unpack_from("<I", k, 12)[0]
        if n > 64 << 20:
            raise ReaFehler("Der asar-Kopf ist zu groß.")
        try:
            baum = json.loads(f.read(n))
        except ValueError:
            raise ReaFehler("Der asar-Kopf ist beschädigt.") from None
    stapel, out = [("", baum)], []
    while stapel:
        vor, d = stapel.pop()
        for name, x in (d.get("files") or {}).items():
            if isinstance(x.get("files"), dict):
                stapel.append((f"{vor}{name}/", x))
            elif "offset" in x and not x.get("unpacked"):
                out.append((vor + name, 8 + kopf + int(x["offset"]), int(x.get("size") or 0)))
    return sorted(out)


def js_dateien(datei: Path, art: str, zahl: int = 3000, menge: int = 120 << 20):
    ges = n = 0
    if art == "asar":
        with open(datei, "rb") as f:
            alle = [x for x in asar_dateien(datei) if _JS_RX.search(x[0])]
            for name, o, g in sorted(alle, key=lambda x: ("node_modules/" in x[0], x[0])):   # eigener Code zuerst
                if n >= zahl or ges + g > menge:
                    break
                f.seek(o)
                yield name, f.read(g)
                n, ges = n + 1, ges + g
        return
    with zipfile.ZipFile(datei) as z:
        for i in sorted(z.infolist(), key=lambda x: ("node_modules/" in x.filename, x.filename)):
            if i.is_dir() or not (_JS_RX.search(i.filename) or i.filename.endswith(".asar")) or ges + i.file_size > menge or n >= zahl:
                continue
            try:
                b = z.read(i)
            except (RuntimeError, zipfile.BadZipFile, NotImplementedError):
                continue
            ges += len(b)
            if i.filename.endswith(".asar"):
                with tempfile.TemporaryDirectory() as td:
                    p = Path(td) / "a.asar"
                    p.write_bytes(b)
                    try:
                        for name, c in js_dateien(p, "asar", zahl - n, menge):
                            yield f"{i.filename}/{name}", c
                            n += 1
                    except ReaFehler:
                        pass
                continue
            yield i.filename, b
            n += 1


def js_umbrechen(t: str) -> str:
    """Zusammengepresstes JavaScript nach ; { } umbrechen, Texte bleiben unangetastet. Nur zum Lesen."""
    out, tiefe, i, n, offen = [], 0, 0, len(t), []      # offen: Klammern um die aktuelle Stelle, „for(;;)“ bleibt so in einer Zeile
    while i < n:
        c = t[i]
        if c in "\"'`":
            j = i + 1
            while j < n and t[j] != c:
                j += 2 if t[j] == "\\" else 1
            out.append(t[i:j + 1])
            i = j + 1
            continue
        if c in "([{":
            offen.append(c)
        elif c in ")]}" and offen:
            offen.pop()
        if c == "{":
            tiefe += 1
            out.append("{\n" + "  " * min(tiefe, 20))
        elif c == "}":
            tiefe = max(0, tiefe - 1)
            out.append("\n" + "  " * min(tiefe, 20) + "}")
            if i + 1 < n and t[i + 1] not in ";,)]}.\n":
                out.append("\n" + "  " * min(tiefe, 20))
        elif c == ";" and (not offen or offen[-1] == "{"):
            out.append(";\n" + "  " * min(tiefe, 20) if i + 1 < n and t[i + 1] != "}" else ";")
        else:
            out.append(c)
        i += 1
    return "".join(out)


# ---------------- Quellcode lesen und durchsuchen (ohne REA) ----------------
class _Schreiber:
    """Legt Quellcode im selben Aufbau ab wie Ghidra (functions/ + Journal), damit Lesen und Suchen überall gleich gehen."""

    def __init__(self, ziel: Path):
        self.ziel, self.neu, self.n = Path(ziel), Path(str(ziel) + ".neu"), 0
        _weg(self.neu)
        (self.neu / "functions").mkdir(parents=True)
        self.j = open(self.neu / "decompile-journal.jsonl", "w", encoding="utf-8")

    def dazu(self, adresse: str, name: str, text: str) -> None:
        rel = f"functions/{self.n:06d}.txt"
        b = text.encode("utf-8", "replace")
        (self.neu / rel).write_bytes(b)
        self.j.write(json.dumps({"address": adresse, "name": name, "status": "written", "relative_path": rel, "g": len(b)}, ensure_ascii=False) + "\n")
        self.n += 1

    def fertig(self) -> int:
        self.j.close()
        _weg(self.ziel)
        self.neu.rename(self.ziel)
        return self.n


def funktionen_index(ziel: Path) -> list[dict]:
    """[{a: Adresse, n: Name, g: Bytes, d: Datei}] aus dem Journal, nach Adresse sortiert."""
    out: dict = {}
    try:
        with open(Path(ziel) / "decompile-journal.jsonl", encoding="utf-8") as f:
            for z in f:
                try:
                    r = json.loads(z)
                except ValueError:
                    continue
                rel = r.get("relative_path")
                if r.get("status") != "written" or not rel or ".." in rel or not rel.startswith("functions/"):
                    continue
                g = int(r.get("g") or 0)
                for b in _lies(r, "body", "ranges", sonst=[]) or []:
                    try:
                        g += int(str(b["end"]).split(":")[-1], 16) - int(str(b["start"]).split(":")[-1], 16) + 1
                    except (KeyError, ValueError):
                        pass
                out[r["address"]] = {"a": r["address"], "n": r.get("name") or r["address"], "g": g, "d": rel}
    except OSError:
        return []

    def wert(f):
        try:
            return int(f["a"].split(":")[-1], 16)
        except ValueError:
            return 0  # Java und JavaScript: Reihenfolge wie abgelegt
    return sorted(out.values(), key=wert)


def funktion_lesen(ziel: Path, f: dict) -> str:
    try:
        t = (Path(ziel) / f["d"]).read_text("utf-8", "replace")
    except OSError:
        raise ReaFehler("Diese Funktion ist nicht mehr da. Bitte den Quellcode neu erzeugen.") from None
    zl = t.split("\n")
    i = 0
    while f["d"].endswith(".c") and i < len(zl) and (zl[i].startswith("// ") or not zl[i].strip()):
        i += 1
    return "\n".join(zl[i:]).strip()


def funktionen_suchen(ziel: Path, index: list[dict], text: str, limit: int = 60) -> list[dict]:
    """Treffer im Namen zuerst, dann im Pseudocode (Zeile dazu)."""
    q = text.lower().strip()
    if not q:
        return []
    out = [{**f, "z": ""} for f in index if q in f["n"].lower() or q in f["a"].lower()][:limit]
    da = {f["a"] for f in out}
    for f in index:
        if len(out) >= limit:
            break
        if f["a"] in da:
            continue
        try:
            t = funktion_lesen(ziel, f)
        except ReaFehler:
            continue
        i = t.lower().find(q)
        if i >= 0:
            s = t.rfind("\n", 0, i) + 1
            e = t.find("\n", i)
            out.append({**f, "z": t[s:e if e > 0 else None].strip()[:200]})
    return out


def ist_net(raw: bytes) -> bool:
    """PE-Datei mit .NET-Code (CLR-Verzeichnis gesetzt)?"""
    try:
        pe = struct.unpack_from("<I", raw, 0x3C)[0]
        if raw[pe:pe + 4] != b"PE\0\0":
            return False
        opt = pe + 24
        verz = opt + (112 if struct.unpack_from("<H", raw, opt)[0] == 0x20B else 96)
        return struct.unpack_from("<I", raw, verz - 4)[0] > 14 and struct.unpack_from("<I", raw, verz + 14 * 8)[0] > 0
    except (struct.error, IndexError):
        return False


# ---------------- Am PC: installierte Programme finden und zum Zerlegen freigeben ----------------
ENDUNGEN = {".exe", ".dll", ".sys", ".ocx", ".node", ".asar", ".jar", ".apk", ".so", ".elf", ".uf2", ".hex", ".bin", ".pcap", ".pcapng", ".stl", ".3mf", ".obj"}
MAX_HOLEN = 300 * 1024 * 1024


def programme() -> list[dict]:
    """Installierte Windows-Programme: Name, Version, Hersteller, Ordner, Hauptdatei."""
    if os.name != "nt":
        raise ReaFehler("Installierte Programme kann ich nur an einem Windows-PC auflisten.")
    import winreg  # noqa: PLC0415
    out: dict = {}
    pfad = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for wurzel, sicht in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY), (winreg.HKEY_CURRENT_USER, 0)):
        try:
            k = winreg.OpenKey(wurzel, pfad, 0, winreg.KEY_READ | sicht)
        except OSError:
            continue
        with k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as u:
                        def w(n, u=u):
                            try:
                                return str(winreg.QueryValueEx(u, n)[0]).strip().strip('"')
                            except OSError:
                                return ""
                        name = w("DisplayName")
                        if not name or w("SystemComponent") == "1" or w("ParentKeyName"):
                            continue
                        p = programm_eintrag(name, w("DisplayVersion"), w("Publisher"), w("InstallLocation"), w("DisplayIcon"))
                        if p:
                            out.setdefault(name.lower(), p)
                except OSError:
                    continue
    return sorted(out.values(), key=lambda p: p["name"].lower())


def programm_eintrag(name: str, version: str, hersteller: str, ordner: str, symbol: str) -> dict | None:
    datei = re.sub(r",-?\d+$", "", symbol or "").strip('"')
    if not (datei.lower().endswith(".exe") and Path(datei).is_file()) or re.search(r"unins|setup|install", Path(datei).name, re.I):
        datei = ""
    if not ordner or not Path(ordner).is_dir():
        ordner = str(Path(datei).parent) if datei else ""
    if not ordner or re.fullmatch(r"[A-Za-z]:[\\/]?(Windows([\\/].*)?)?", ordner, re.I):
        return None
    return {"name": name, "version": version, "hersteller": hersteller, "ordner": ordner, "datei": datei}


def programm_dateien(ordner: str, name: str = "", limit: int = 300) -> list[dict]:
    """Zerlegbare Dateien eines Programmordners; Hauptprogramm und eigener Code zuerst."""
    w = Path(ordner)
    if not w.is_dir():
        raise ReaFehler("Diesen Ordner gibt es am PC nicht.")
    out, t0 = [], time.time()
    for wo, dirs, dateien in os.walk(w):
        tiefe = len(Path(wo).relative_to(w).parts)
        if tiefe >= 5 or time.time() - t0 > 15:
            dirs[:] = []
        for f in dateien:
            p = Path(wo) / f
            if p.suffix.lower() in ENDUNGEN - {".bin", ".obj"}:
                try:
                    g = p.stat().st_size
                except OSError:
                    continue
                out.append({"pfad": str(p), "name": str(p.relative_to(w)), "groesse": g, "tiefe": tiefe})
    kurz = re.sub(r"[^a-z0-9]", "", (name or w.name).lower())

    def rang(d):
        n = Path(d["pfad"]).name.lower()
        st = re.sub(r"[^a-z0-9]", "", Path(n).stem)
        if n == "app.asar":
            return 0
        if n.endswith(".exe") and st and (st in kurz or kurz[:6] and kurz[:6] in st) and not re.search(r"unins|setup|update|crash", n):
            return 1
        return 2 if n.endswith(".exe") and not re.search(r"unins|setup|update|crash", n) else 3 if n.endswith(".dll") else 4
    return sorted(out, key=lambda d: (rang(d), d["tiefe"], -d["groesse"]))[:limit]


def pruefe_pfad(pfad: str) -> Path:
    p = Path(pfad or "")
    if not p.is_absolute() or p.suffix.lower() not in ENDUNGEN or not p.is_file():
        raise ReaFehler("Diese Datei finde ich am PC nicht, oder ihre Art gehört nicht ins RE-Labor.")
    if p.stat().st_size > MAX_HOLEN:
        raise ReaFehler("Die Datei ist größer als 300 MB. „Am PC ansehen“ geht trotzdem.")
    return p


def stueck(pfad: str, offset: int, n: int) -> tuple[int, bytes]:
    p = pruefe_pfad(pfad)
    with open(p, "rb") as f:
        f.seek(max(0, offset))
        return p.stat().st_size, f.read(max(1, min(n, 4 << 20)))


def signatur(pfad: Path) -> dict:
    """Nur Windows kann sagen, ob eine Signatur wirklich gültig ist (Kette, Sperrlisten)."""
    if os.name != "nt":
        return {}
    ps = "$s=Get-AuthenticodeSignature -LiteralPath $env:JARVIS_DATEI; [Console]::OutputEncoding=[Text.Encoding]::UTF8; @{stand=[string]$s.Status; inhaber=[string]$s.SignerCertificate.Subject} | ConvertTo-Json -Compress"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, timeout=40, env={**os.environ, "JARVIS_DATEI": str(pfad)}, creationflags=0x08000000)
        d = json.loads(r.stdout.decode("utf-8", "replace"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    return {"stand": {"Valid": "gültig", "NotSigned": "nicht signiert", "HashMismatch": "ungültig, die Datei wurde verändert", "NotTrusted": "nicht vertrauenswürdig",
                      "UnknownError": "nicht vertrauenswürdig"}.get(d.get("stand"), d.get("stand") or "unbekannt"),
            "inhaber": (re.search(r'CN="?([^",]+)', d.get("inhaber") or "") or [None, ""])[1]}
