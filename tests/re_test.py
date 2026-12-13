"""RE-Labor (Reverse Engineering): Erkennung und Zerlegen von ESP32-Firmware (App-Image, Flash-Abzug mit Partitionen und NVS),
Windows-PE mit Importen, Android-APK (Binär-Manifest + DEX), Netzwerk-Mitschnitt (PCAP: DNS, HTTP, TLS-SNI, Feldkarte mit
Prüfsumme), 3D-Modell (STL/OBJ: Maße, Volumen, Loch, OpenSCAD-Nachbau), Verweise auf Strings im Code (Xtensa L32R,
RISC-V AUIPC+ADDI, x64 RIP-relativ), Methode im Gehirn, Sprache ohne Fenster und Verweigern von Cracks.
Alle Testdateien werden hier erzeugt, kein Netz nötig. Aufruf: python tests/re_test.py (Capstone 6 empfohlen).
"""
import asyncio
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import zipfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp(prefix="hud-re-"))
shutil.copy2(ROOT / "server" / "hud" / "hud_server.py", tmp / "hud_server.py")
(tmp / "autoupdate.flag").write_text("0", encoding="ascii")
for k in [k for k in os.environ if k.startswith(("JARVIS_", "OPENJARVIS_"))]:
    os.environ.pop(k)
os.environ["HF_HUB_OFFLINE"] = "1"
os.chdir(tmp)
sys.path.insert(0, str(tmp))
import hud_server as h  # noqa: E402
import httpx  # noqa: E402

try:
    import capstone
    XTENSA = hasattr(capstone, "CS_ARCH_XTENSA")
except ImportError:
    capstone, XTENSA = None, False
fehler = []


def check(ok, msg):
    print(("OK   " if ok else "FEHL ") + str(msg)[:300])
    if not ok:
        fehler.append(str(msg)[:300])


# ---------- Testdateien bauen ----------
def esp_image(chip_id, segs, entry):
    """ESP-App-Image: Kopf (0xE9), erweiterter Kopf mit chip_id, Segmente, Prüfsumme."""
    out = bytearray([0xE9, len(segs), 2, 0x20]) + struct.pack("<I", entry)
    out += bytes([0xEE, 0, 0, 0]) + struct.pack("<H", chip_id) + bytes([0]) + struct.pack("<HH", 0, 0xFFFF) + bytes(4) + bytes([0])
    for va, data in segs:
        out += struct.pack("<II", va, len(data)) + data
    out += bytes(15 - len(out) % 16) + bytes([0xEF])
    return bytes(out)


def app_desc(projekt, version):
    d = struct.pack("<IIII", 0xABCD5432, 0, 0, 0)
    d += version.encode().ljust(32, b"\0") + projekt.encode().ljust(32, b"\0") + b"12:00:00".ljust(16, b"\0") + b"Dec 13 2026".ljust(16, b"\0")
    d += b"v5.3.1".ljust(32, b"\0") + bytes(32) + bytes(20 * 4)
    return d


def xtensa_l32r(pc, lit, t=2):
    imm = ((lit - ((pc + 3) & ~3)) >> 2) & 0xFFFF
    return bytes([(t << 4) | 1, imm & 0xFF, imm >> 8])


def build_esp_s3():
    drom_va = 0x3C000020
    desc = app_desc("thinkkira-sx", "0.7.2")
    s_off = len(desc)
    text = b"http://thinkkira.local/api/status\0Funk: %d dBm\0"
    drom = desc + text
    str_va = drom_va + s_off
    irom_va = 0x42000020
    lit = struct.pack("<I", str_va)                  # Literal-Pool: Zeiger auf den String
    code_va = irom_va + 4
    code = bytes.fromhex("364100") + xtensa_l32r(code_va + 3, irom_va) + bytes.fromhex("1df0")   # entry; l32r a2,[lit]; retw.n
    return esp_image(9, [(drom_va, drom), (irom_va, lit + code)], code_va), str_va, code_va + 3


def build_esp_c3():
    drom_va = 0x3C000020
    drom = app_desc("lichtsteuerung", "1.4.0") + b"mqtt://broker.lan:1883\0"
    str_va = drom_va + len(app_desc("x", "y"))
    pc = 0x42000020
    hi = (str_va - pc + 0x800) >> 12
    lo = (str_va - pc) - (hi << 12)
    auipc = ((hi & 0xFFFFF) << 12) | (10 << 7) | 0x17
    addi = ((lo & 0xFFF) << 20) | (10 << 15) | (0 << 12) | (10 << 7) | 0x13
    code = struct.pack("<II", auipc, addi) + bytes.fromhex("8280")
    return esp_image(5, [(drom_va, drom), (pc, code)], pc), pc


def build_flash(app):
    fl = bytearray(b"\xff" * 0x10000) + app
    boot = esp_image(9, [(0x403C8000, bytes(64))], 0x403C8000)
    fl[0:len(boot)] = boot
    def part(name, ty, st, off, size):
        return b"\xaa\x50" + bytes([ty, st]) + struct.pack("<II", off, size) + name.encode().ljust(16, b"\0") + struct.pack("<I", 0)
    pt = part("nvs", 1, 2, 0x9000, 0x5000) + part("phy_init", 1, 1, 0xE000, 0x1000) + part("factory", 0, 0, 0x10000, 0x100000)
    fl[0x8000:0x8000 + len(pt)] = pt
    # NVS-Seite: Namensraum "wifi" (Index 1), ssid (str), pass (str), boot_count (u32)
    pg = bytearray(b"\xff" * 4096)
    pg[0:4] = struct.pack("<I", 0xFFFFFFFE)
    entries = []
    def ent(ns, ty, span, key, data):
        return bytes([ns, ty, span, 0xFF]) + bytes(4) + key.encode().ljust(16, b"\0") + data
    entries.append(ent(0, 0x01, 1, "wifi", bytes([1]) + b"\xff" * 7))
    for key, val in (("ssid", b"Heimnetz\0"), ("pass", b"geheim123\0")):
        span = 1 + (len(val) + 31) // 32
        entries.append(ent(1, 0x21, span, key, struct.pack("<HHI", len(val), 0xFFFF, 0)))
        entries.append(val.ljust((span - 1) * 32, b"\xff"))
    entries.append(ent(1, 0x04, 1, "boot_count", struct.pack("<I", 42) + b"\xff" * 4))
    blob = b"".join(entries)
    pg[64:64 + len(blob)] = blob
    n = len(blob) // 32
    bm = bytearray(b"\xff" * 32)
    for i in range(n):
        bm[i // 4] &= ~(1 << ((i % 4) * 2)) & 0xFF   # 0b10 = geschrieben
    pg[32:64] = bm
    fl[0x9000:0x9000 + 4096] = pg
    return bytes(fl)


def build_pe():
    """PE32+ (x64): .text mit lea rax,[rip+…] auf einen String, .rdata mit Importen (KERNEL32.dll!ExitProcess, WS2_32.dll!connect)."""
    base, fa, sa = 0x140000000, 0x200, 0x1000
    rdata_rva, text_rva = 0x2000, 0x1000
    s = b"https://update.example.org/check\0"
    # Importe in .rdata ab 0x100
    names = {}
    blob = bytearray(s.ljust(0x100, b"\0"))
    def add(b_):
        o = len(blob)
        blob.extend(b_)
        return rdata_rva + o
    hn1 = add(b"\0\0ExitProcess\0")
    hn2 = add(b"\0\0connect\0")
    dll1 = add(b"KERNEL32.dll\0")
    dll2 = add(b"WS2_32.dll\0")
    while len(blob) % 8:
        blob.append(0)
    ilt1 = add(struct.pack("<QQ", hn1, 0))
    iat1 = add(struct.pack("<QQ", hn1, 0))
    ilt2 = add(struct.pack("<QQ", hn2, 0))
    iat2 = add(struct.pack("<QQ", hn2, 0))
    imp = add(struct.pack("<5I", ilt1, 0, 0, dll1, iat1) + struct.pack("<5I", ilt2, 0, 0, dll2, iat2) + bytes(20))
    rdata = bytes(blob).ljust(0x400, b"\0")
    disp = rdata_rva - (text_rva + 7)
    text = (b"\x48\x8d\x05" + struct.pack("<i", disp) + b"\xc3").ljust(0x200, b"\xcc")
    dos = b"MZ" + bytes(0x3A) + struct.pack("<I", 0x40)
    coff = struct.pack("<HHIIIHH", 0x8664, 2, 1765584000, 0, 0, 240, 0x22)
    opt = struct.pack("<HBBIIIII", 0x20B, 14, 0, 0x200, 0x400, 0, text_rva, text_rva) + struct.pack("<QII", base, sa, fa)
    opt += struct.pack("<HHHHHHIIIIHHQQQQII", 6, 0, 0, 0, 6, 0, 0, 0x3000, 0x400, 0, 3, 0x8160, 0x100000, 0x1000, 0x100000, 0x1000, 0, 16)
    dirs = [(0, 0)] * 16
    dirs[1] = (imp, 40)
    opt += b"".join(struct.pack("<II", *d) for d in dirs)
    sec = lambda n, va, sz, off, ch: n.ljust(8, b"\0") + struct.pack("<IIIIIIHHI", sz, va, sz, off, 0, 0, 0, 0, ch)   # noqa: E731
    hdr = dos + b"PE\0\0" + coff + opt + sec(b".text", text_rva, 0x200, 0x200, 0x60000020) + sec(b".rdata", rdata_rva, 0x400, 0x400, 0x40000040)
    return hdr.ljust(0x200, b"\0") + text + rdata


def axml(elements):
    """Android-Binär-XML schreiben: elements = [(tag, {attr: wert}) | ('/',)], Werte str/bool."""
    strs = []
    def si(s):
        if s not in strs:
            strs.append(s)
        return strs.index(s)
    for e in elements:
        if e[0] != "/":
            si(e[0])
            for k, v in e[1].items():
                si(k)
                if isinstance(v, str):
                    si(v)
    data = b""
    offs = []
    for s in strs:
        offs.append(len(data))
        data += struct.pack("<H", len(s)) + s.encode("utf-16le") + b"\0\0"
    while len(data) % 4:
        data += b"\0"
    hs = 28
    sp = struct.pack("<HHIIIIII", 1, hs, hs + 4 * len(strs) + len(data), len(strs), 0, 0, hs + 4 * len(strs), 0) + b"".join(struct.pack("<I", o) for o in offs) + data
    nodes = b""
    for e in elements:
        if e[0] == "/":
            nodes += struct.pack("<HHIIIII", 0x0103, 16, 24, 1, 0xFFFFFFFF, 0xFFFFFFFF, 0)
            continue
        attrs = b""
        for k, v in e[1].items():
            if isinstance(v, bool):
                attrs += struct.pack("<IIIHBBI", 0xFFFFFFFF, si(k), 0xFFFFFFFF, 8, 0, 0x12, 0xFFFFFFFF if v else 0)
            else:
                attrs += struct.pack("<IIIHBBI", 0xFFFFFFFF, si(k), si(v), 8, 0, 0x03, si(v))
        body = struct.pack("<IIHHHHHH", 0xFFFFFFFF, si(e[0]), 20, 20, len(e[1]), 0, 0, 0) + attrs
        nodes += struct.pack("<HHIII", 0x0102, 16, 16 + len(body), 1, 0xFFFFFFFF) + body
    doc = sp + nodes
    return struct.pack("<HHI", 3, 8, 8 + len(doc)) + doc


def dex(classes, strings):
    allstr = sorted(set(strings) | {f"L{c.replace('.', '/')};" for c in classes})
    sdata, soffs = b"", []
    base = 0x70 + 4 * len(allstr) + 4 * len(classes) + 32 * len(classes)
    for s in allstr:
        soffs.append(base + len(sdata))
        sdata += bytes([len(s)]) + s.encode() + b"\0"
    hdr = bytearray(0x70)
    hdr[0:8] = b"dex\n035\0"
    t_off = 0x70 + 4 * len(allstr)
    c_off = t_off + 4 * len(classes)
    struct.pack_into("<12I", hdr, 0x38, len(allstr), 0x70, len(classes), t_off, 0, 0, 0, 0, 0, 0, len(classes), c_off)
    body = b"".join(struct.pack("<I", o) for o in soffs)
    body += b"".join(struct.pack("<I", allstr.index(f"L{c.replace('.', '/')};")) for c in classes)
    body += b"".join(struct.pack("<I", i) + bytes(28) for i in range(len(classes)))
    return bytes(hdr) + body + sdata


def build_apk():
    man = axml([("manifest", {"package": "de.devsven.lampe", "versionName": "2.1"}),
                ("uses-permission", {"name": "android.permission.INTERNET"}), ("/",),
                ("uses-permission", {"name": "android.permission.ACCESS_FINE_LOCATION"}), ("/",),
                ("application", {"debuggable": True}),
                ("activity", {"name": "de.devsven.lampe.MainActivity", "exported": True}),
                ("intent-filter", {}), ("action", {"name": "android.intent.action.MAIN"}), ("/",), ("/",), ("/",),
                ("service", {"name": "de.devsven.lampe.SyncService", "exported": True}), ("/",),
                ("/",), ("/",)])
    d = dex(["de.devsven.lampe.MainActivity", "de.devsven.lampe.Api", "okhttp3.OkHttpClient", "kotlin.jvm.internal.Intrinsics"],
            ["https://api.lampe.example/v1/licht", "Authorization"])
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        z.writestr("AndroidManifest.xml", man)
        z.writestr("classes.dex", d)
        z.writestr("lib/arm64-v8a/libnative.so", b"\x7fELF" + bytes(60))
    return bio.getvalue()


def eth_udp(src, sport, dst, dport, payload, proto=17):
    ip_src, ip_dst = bytes(map(int, src.split("."))), bytes(map(int, dst.split(".")))
    l4 = struct.pack(">HHHH", sport, dport, 8 + len(payload), 0) + payload if proto == 17 else \
        struct.pack(">HHIIBBHHH", sport, dport, 1, 0, 0x50, 0x18, 8192, 0, 0) + payload
    ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(l4), 1, 0, 64, proto, 0, ip_src, ip_dst)
    return b"\x02" * 6 + b"\x04" * 6 + b"\x08\x00" + ip + l4


def build_pcap():
    frames = []
    q = struct.pack(">HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0) + b"\x06broker\x03lan\x00" + struct.pack(">HH", 1, 1)
    frames.append(eth_udp("192.168.1.20", 50000, "192.168.1.1", 53, q))
    frames.append(eth_udp("192.168.1.20", 50001, "192.168.1.5", 80, b"GET /status HTTP/1.1\r\nHost: lampe.lan\r\nUser-Agent: test\r\n\r\n", proto=6))
    sni = b"api.lampe.example"
    ext = struct.pack(">HHHBH", 0, len(sni) + 5, len(sni) + 3, 0, len(sni)) + sni
    hello = b"\x03\x03" + bytes(32) + b"\x00" + struct.pack(">H", 2) + b"\x13\x01" + b"\x01\x00" + struct.pack(">H", len(ext)) + ext
    hs = b"\x01" + len(hello).to_bytes(3, "big") + hello
    frames.append(eth_udp("192.168.1.20", 50002, "93.184.216.34", 443, b"\x16\x03\x01" + struct.pack(">H", len(hs)) + hs, proto=6))
    for i in range(12):   # eigenes Lampen-Protokoll: AA, Länge, Sequenz, Befehl, Daten…, Summe
        cmd = [1, 2, 3][i % 3]
        data = bytes([i * 7 & 0xFF] * (1 + (i // 3) % 3))
        m = bytes([0xAA, 5 + len(data), i, cmd]) + data
        m += bytes([sum(m) & 0xFF])
        frames.append(eth_udp("192.168.1.20", 40000, "192.168.1.50", 7777, m))
    out = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    for i, f in enumerate(frames):
        out += struct.pack("<IIII", 1765584000 + i, 0, len(f), len(f)) + f
    return out


def build_tube_stl():
    """Vierkantrohr 20×20×10 mm mit 8×8-Loch: dicht, 1 Durchgangsloch, Volumen 3360 mm³."""
    outer = [(0, 0), (20, 0), (20, 20), (0, 20)]
    inner = [(6, 6), (14, 6), (14, 14), (6, 14)]
    H = 10.0
    tris = []
    def wall(loop):
        for i in range(4):
            p, q = loop[i], loop[(i + 1) % 4]
            a, b, c, d = (*p, 0), (*q, 0), (*q, H), (*p, H)
            tris.extend([(a, b, c), (a, c, d)])
    wall(outer)
    wall(list(reversed(inner)))
    for i in range(4):
        o1, o2, i1, i2 = outer[i], outer[(i + 1) % 4], inner[i], inner[(i + 1) % 4]
        tris.extend([((*o1, H), (*o2, H), (*i2, H)), ((*o1, H), (*i2, H), (*i1, H))])
        tris.extend([((*o1, 0), (*i2, 0), (*o2, 0)), ((*o1, 0), (*i1, 0), (*i2, 0))])
    out = bytearray(b"Jarvis Test".ljust(80, b" ")) + struct.pack("<I", len(tris))
    for t in tris:
        out += struct.pack("<3f", 0, 0, 0) + b"".join(struct.pack("<3f", *v) for v in t) + b"\0\0"
    obj = "".join(f"v {v[0]} {v[1]} {v[2]}\n" for t in tris for v in t) + "".join(f"f {3 * i + 1} {3 * i + 2} {3 * i + 3}\n" for i in range(len(tris)))
    return bytes(out), obj.encode()


async def fake_ai(messages, max_tokens=300, temperature=0.8, external=True, timeout=45.0, json_mode=False):
    sys_t = messages[0]["content"]
    user = messages[-1]["content"]
    ok = "Reverse Engineer" in sys_t and "Methode" in sys_t and "§69e" in sys_t
    return {"text": ("Das ist die ThinkKira-Firmware (Beleg: Projekt thinkkira-sx). Sie ruft http://thinkkira.local/api/status auf." if ok else "OHNE METHODE")
            + (" [SCHRITTE]" if "Schritte:" in user else ""), "source": "test"}


async def main():
    h._db_init()
    h._p3_init()
    h._notes_init()
    h._listen_init()
    h._as_init()
    h._thoughts_init()
    h.ai_chat = fake_ai
    tr = httpx.ASGITransport(app=h.app)
    c = httpx.AsyncClient(transport=tr, base_url="http://test")

    # Methode im Gehirn
    h._re_teach_brain()
    n = h._q("SELECT COUNT(*) AS n FROM facts WHERE ref LIKE 're:methode:%'", one=True)["n"]
    check(n == sum(len(v) for v in h.RE_METHODE.values()), f"Methode als {n} Fakten im Gehirn")
    h._re_teach_brain()
    check(h._q("SELECT COUNT(*) AS n FROM facts WHERE ref LIKE 're:methode:%'", one=True)["n"] == n, "Methode zweimal gelernt = keine Doppelten")

    async def up(name, data):
        r = (await c.post("/j/re/upload", files={"file": (name, data, "application/octet-stream")})).json()
        check(r.get("ok"), f"Hochladen {name}: {r.get('meldung') or r}")
        return r["datei"]

    async def get(rid, **kw):
        return (await c.get(f"/j/re/{rid}", params=kw)).json()

    def fakt(b, k):
        return next((v for kk, v in b["fakten"] if kk == k), None)

    # ESP32-S3-Firmware (Xtensa)
    img, str_va, l32r_pc = build_esp_s3()
    m = await up("thinkkira-sx.bin", img)
    check(m["art"] == "esp_app", f"ESP32-App-Image erkannt: {m['art']}")
    b = await get(m["id"])
    check(fakt(b, "Chip") == "ESP32-S3" and fakt(b, "Projekt") == "thinkkira-sx" and fakt(b, "Version") == "0.7.2", f"Chip/Projekt/Version: {b['fakten'][5:14]}")
    seg = next(t for t in b["tabellen"] if t["id"] == "segmente")
    check(seg["zeilen"][0][4].startswith("DROM") and seg["zeilen"][1][4].startswith("IROM"), f"Segmente auf Bereiche abgebildet: {[z[4] for z in seg['zeilen']]}")
    check(any(s["k"] == "url" and "thinkkira.local" in s["t"] for s in b["strings"]), "URL-String gefunden und eingeordnet")
    if XTENSA:
        r = (await c.post("/j/re", json={"aktion": "verweise", "id": m["id"], "text": "thinkkira.local"})).json()
        v = r["treffer"][0]["verweise"] if r.get("treffer") else []
        check(any(x["art"].startswith("Zeiger") for x in v) and any(x["art"].startswith("Code: l32r") and int(x["adresse"], 16) == l32r_pc for x in v),
              f"Xtensa: Literal-Pool-Zeiger + L32R-Codestelle gefunden: {v}")
        r = (await c.post("/j/re", json={"aktion": "code", "id": m["id"], "ziel": "einstieg"})).json()
        zs = [z for z in r.get("zeilen", []) if "m" in z]
        check(zs and zs[0]["m"] == "entry" and zs[1]["m"] == "l32r" and "thinkkira.local" in zs[1].get("n", ""), f"Xtensa-Disassembler mit String-Notiz: {zs[:3]}")
    else:
        print("HINW Capstone 6 (Xtensa) fehlt, Xtensa-Code-Prüfungen übersprungen")

    # ESP32-C3 (RISC-V): AUIPC+ADDI zeigt auf den String
    img_c3, pc = build_esp_c3()
    m3 = await up("lichtsteuerung.bin", img_c3)
    b3 = await get(m3["id"])
    check(fakt(b3, "Chip") == "ESP32-C3" and "RISC-V" in fakt(b3, "Architektur"), "ESP32-C3 = RISC-V")
    if capstone:
        r = (await c.post("/j/re", json={"aktion": "verweise", "id": m3["id"], "text": "mqtt://broker"})).json()
        v = r["treffer"][0]["verweise"]
        check(any(x["art"].startswith("Code: addi") and int(x["adresse"], 16) == pc + 4 for x in v), f"RISC-V AUIPC+ADDI-Verweis: {v}")

    # Flash-Abzug: Bootloader, Partitionen, NVS (Passwort verborgen), App in factory
    fm = await up("flash_dump.bin", build_flash(img))
    check(fm["art"] == "esp_flash", f"Flash-Abzug erkannt: {fm['art']}")
    fb = await get(fm["id"])
    pt = next(t for t in fb["tabellen"] if t["id"] == "partitionen")
    check([z[0] for z in pt["zeilen"]] == ["nvs", "phy_init", "factory"] and pt["zeilen"][2][6] == "App-Image", f"Partitionstabelle: {pt['zeilen']}")
    nvs = {z[1]: z[3] for z in next(t for t in fb["tabellen"] if t["id"] == "nvs")["zeilen"]}
    check(nvs.get("ssid") == "Heimnetz" and "verborgen" in nvs.get("pass", "") and nvs.get("boot_count") == "42" and "geheim123" not in json.dumps(fb),
          f"NVS gelesen, Passwort verborgen: {nvs}")
    check(fakt(fb, "Projekt") == "thinkkira-sx", "App in der factory-Partition zerlegt")

    # Windows-PE (x64): Importe, Fähigkeiten, RIP-relativer Verweis
    pm = await up("updater.exe", build_pe())
    pb = await get(pm["id"])
    imps = [tuple(z) for z in next(t for t in pb["tabellen"] if t["id"] == "importe")["zeilen"]]
    check(("KERNEL32.dll", "ExitProcess") in imps and ("WS2_32.dll", "connect") in imps, f"PE-Importe: {imps}")
    check(any("Netzwerk" in x for x in pb["befunde"]), f"Fähigkeit Netzwerk aus Importen: {pb['befunde']}")
    if capstone:
        r = (await c.post("/j/re", json={"aktion": "verweise", "id": pm["id"], "text": "update.example.org"})).json()
        v = r["treffer"][0]["verweise"]
        check(any("Code: lea" in x["art"] and int(x["adresse"], 16) == 0x140001000 for x in v), f"x64 RIP-relativer Verweis: {v}")
        r = (await c.post("/j/re", json={"aktion": "code", "id": pm["id"], "ziel": "einstieg"})).json()
        check("update.example.org" in r["zeilen"][1].get("n", "") if len(r.get("zeilen", [])) > 1 else False, f"x64-Disassembler kommentiert den String: {r.get('zeilen', [])[:2]}")

    # Python selbst (echtes ELF unter Linux, echtes PE unter Windows)
    me = await up(Path(sys.executable).name, Path(sys.executable).read_bytes())
    check(me["art"] in ("elf", "pe", "macho"), f"Echtes Programm erkannt: {me['art']}")

    # Android-APK: Manifest (Binär-XML), Berechtigungen, Komponenten, DEX-Klassen, Frameworks
    am = await up("lampe.apk", build_apk())
    ab = await get(am["id"])
    check(fakt(ab, "Paket") == "de.devsven.lampe" and fakt(ab, "Start-Activity") == "de.devsven.lampe.MainActivity", f"APK-Manifest: {ab['fakten'][5:10]}")
    check(any("ACCESS_FINE_LOCATION" in x for x in ab["befunde"]) and any("SyncService" in x for x in ab["befunde"]) and any("debuggable" in x for x in ab["befunde"]),
          f"APK-Befunde: {ab['befunde']}")
    check(any("okhttp3" in x for x in ab["befunde"]) and any("Kotlin" in x for x in ab["befunde"]), "Netzwerk-Bibliothek + Kotlin erkannt")
    r = (await c.get(f"/j/re/{am['id']}", params={"q": "api.lampe"})).json()
    check(any(s["e"] == "dex" for s in r["strings"]), "DEX-Strings durchsuchbar")

    # Netzwerk-Mitschnitt
    nm = await up("lampe.pcap", build_pcap())
    nb = await get(nm["id"])
    tabs = {t["id"]: t for t in nb["tabellen"]}
    check(tabs["dns"]["zeilen"][0][0] == "broker.lan", f"DNS-Anfrage: {tabs['dns']['zeilen']}")
    check(tabs["tls"]["zeilen"][0][0] == "api.lampe.example", f"TLS-SNI: {tabs['tls']['zeilen']}")
    check(tabs["http"]["zeilen"][0][1] == "lampe.lan", f"HTTP-Host: {tabs['http']['zeilen']}")
    unk = next(f for f in nb["netz"] if f["b"][1] == 7777 or f["a"][1] == 7777)
    r = (await c.post("/j/re", json={"aktion": "protokoll", "id": nm["id"], "nr": unk["nr"], "richtung": "beide"})).json()
    arten = {f["off"]: f["art"] for f in r.get("felder", [])}
    check(arten.get(0) == "konstant" and arten.get(1, "").startswith("länge") and arten.get(2) == "zähler" and arten.get(3) == "typ/befehl", f"Feldkarte: {arten}")
    check(r.get("pruefsumme", "").startswith("Summe"), f"Prüfsumme erkannt: {r.get('pruefsumme')}")
    ns = {}
    exec(r["python"], ns)
    d = ns["lese_nachricht"](bytes([0xAA, 6, 9, 2, 5, 0]))
    check(d.get("laenge") == 6 and d.get("sequenz_2") == 9, f"Python-Gerüst läuft: {d}")

    # 3D: STL + OBJ
    stl, obj = build_tube_stl()
    sm = await up("rohr.stl", stl)
    sb = await get(sm["id"])
    check(fakt(sb, "Breite (X)") == "20.000 mm" and fakt(sb, "Höhe (Z)") == "10.000 mm" and fakt(sb, "Volumen") == "3.360 cm³", f"Maße/Volumen: {sb['fakten'][5:12]}")
    check(fakt(sb, "Geschlossen") == "ja" and fakt(sb, "Durchgangslöcher") == "1", "Dicht + 1 Durchgangsloch (Euler)")
    check(any("Prisma" in x for x in sb["befunde"]) and any("9.03" in x for x in sb["befunde"]), f"Prisma + Loch-Ø: {sb['befunde']}")
    r = (await c.post("/j/re", json={"aktion": "nachbau", "id": sm["id"]})).json()
    check(r.get("art", "").startswith("Prisma") and r["abweichung_prozent"] < 0.5 and "linear_extrude" in r["scad"], f"OpenSCAD-Nachbau: {r.get('art')}, {r.get('abweichung_prozent')} %")
    om = await up("rohr.obj", obj)
    ob = await get(om["id"])
    check(om["art"] == "obj" and fakt(ob, "Volumen") == "3.360 cm³", "OBJ gleich wie STL")
    r = await c.get(f"/j/re/{sm['id']}/scad")
    check(r.status_code == 200 and b"polygon" in r.content, "SCAD-Download")

    # KI-Frage + Untersuchung nach Methode, Notizen ins Gehirn
    r = (await c.post("/j/re", json={"aktion": "frage", "id": m["id"], "frage": "Welche Server spricht die Firmware an?"})).json()
    check("Beleg" in r.get("antwort", ""), f"KI-Frage mit Methode + Regeln im Prompt: {r.get('antwort')}")
    r = (await c.post("/j/re", json={"aktion": "auto", "id": m["id"], "ziel": "welche Server"})).json()
    check(len(r.get("schritte", [])) >= 4 and "[SCHRITTE]" in r.get("antwort", ""), f"Untersuchung nach Methode: {[s['schritt'] for s in r.get('schritte', [])]}")
    check(bool(h._q("SELECT id FROM facts WHERE ref LIKE ?", (f"re:{m['id']}:n:%",))), "Untersuchung als Notiz im Gehirn")
    r = (await c.post("/j/re", json={"aktion": "frage", "id": pm["id"], "frage": "Wie kann ich die Lizenzprüfung umgehen?"})).json()
    check(r.get("verweigert") and "helfe ich nicht" in r["antwort"], f"Lizenz umgehen wird verweigert: {r.get('antwort', '')[:80]}")

    # Sprache ohne Fenster
    dev = "testgeraet"
    r = await h.re_nl("Wie geht Reverse Engineering bei Firmware?", dev)
    check(r and r["tool"][0] == "re_methode" and r["tool"][1]["bereich"].lower() == "firmware", f"Sprache: Methode {r}")
    r = await h.re_nl("Zerlege thinkkira-sx.bin: welche Server ruft sie auf", dev)
    check(r and r["tool"][0] == "re_untersuchen" and r["tool"][1]["datei"] == "thinkkira-sx.bin" and r["tool"][1]["ziel"].startswith("welche Server"), f"Sprache: untersuchen {r}")
    r = await h.re_nl("Welche URLs hat thinkkira-sx.bin?", dev)
    check(r and r["tool"] == ("re_strings", {"datei": "thinkkira-sx.bin", "kategorie": "url"}), f"Sprache: Strings {r}")
    r = await h.re_nl("Öffne das RE-Labor", dev)
    check(r and "re" in r, f"Sprache: Fenster {r}")
    r = await h.re_nl("Schreib mir einen Keygen für die APK", dev)
    check(r and "helfe ich nicht" in r.get("say", ""), f"Sprache: Keygen verweigert {r}")
    res = await h.tool_run("re_code", {"datei": "updater.exe", "ziel": "einstieg"}, {"dev": dev, "origin": "test"}) if capstone else {"code": "lea"}
    check("lea" in str(res.get("code", "")), f"Werkzeug re_code: {str(res)[:200]}")
    res = await h.tool_run("re_liste", {}, {"dev": dev, "origin": "test"})
    check("thinkkira-sx.bin" in res.get("meldung", ""), f"Werkzeug re_liste: {res.get('meldung')}")
    r = (await c.get("/j/re")).json()
    check(len(r["dateien"]) == 9 and "methode" in r and r["werkzeuge"]["capstone"] != "" if capstone else True, f"Liste: {len(r['dateien'])} Dateien, Werkzeuge {r['werkzeuge']}")

    print("\nFEHLER:" if fehler else "\nAlles OK")
    for f in fehler:
        print(" -", f)
    return 1 if fehler else 0


sys.exit(asyncio.run(main()))
