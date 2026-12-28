"""Fertige Dateien fürs Release „rund-display“ aus dem arduino-cli-Bau: jarvis-rund.bin (Update über WLAN), jarvis-rund.factory.bin
(alles ab Adresse 0 inklusive Weckwort-Modell) und rund.json (Version, Größen, Prüfsummen, liest hud_server.py).
Aufruf: paket.py BAU_ORDNER WECKWORT_MODELL(srmodels.bin) ZIEL_ORDNER VERSION"""
import csv
import hashlib
import json
import sys
from pathlib import Path


def teile(csv_datei: Path) -> dict[str, tuple[int, int]]:
    out = {}
    for z in csv.reader(x for x in csv_datei.read_text().splitlines() if x.strip() and not x.startswith("#")):
        z = [x.strip() for x in z]
        out[z[0]] = (int(z[3], 0), int(z[4], 0))
    return out


def main(bau: str, modell: str, ziel: str, version: str) -> None:
    b, z = Path(bau), Path(ziel)
    t = teile(Path(__file__).parent / "jarvis-rund" / "partitions.csv")
    app, sr = (b / "jarvis-rund.ino.bin").read_bytes(), Path(modell).read_bytes()
    if version.encode() not in app:
        raise SystemExit(f"Version {version} steckt nicht in der Firmware")
    stuecke = [(0, (b / "jarvis-rund.ino.bootloader.bin").read_bytes(), 0x8000), (0x8000, (b / "jarvis-rund.ino.partitions.bin").read_bytes(), 0x1000),
               (t["otadata"][0], (b / "boot_app0.bin").read_bytes(), t["otadata"][1]), (t["app0"][0], app, t["app0"][1]), (t["model"][0], sr, t["model"][1])]
    if stuecke[0][1][:1] != b"\xe9" or app[:1] != b"\xe9":
        raise SystemExit("Bootloader oder Firmware ist kein ESP-Image")
    voll = bytearray(b"\xff" * (t["model"][0] + len(sr)))
    for ab, daten, platz in stuecke:
        if len(daten) > platz:
            raise SystemExit(f"Teil ab {ab:#x} ist zu groß: {len(daten)} von {platz} Byte")
        voll[ab:ab + len(daten)] = daten
    z.mkdir(parents=True, exist_ok=True)
    info: dict = {"version": version}
    for k, name, daten in (("app", "jarvis-rund.bin", app), ("komplett", "jarvis-rund.factory.bin", bytes(voll))):
        (z / name).write_bytes(daten)
        info[k] = {"datei": name, "sha256": hashlib.sha256(daten).hexdigest(), "laenge": len(daten)}
    (z / "rund.json").write_text(json.dumps(info, indent=1) + "\n")
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:5])
