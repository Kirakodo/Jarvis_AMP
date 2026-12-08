"""Photogrammetrie auf der CPU: viele Fotos rundum -> 3D-Netz (mesh.ply) + Kamera-Positionen (cams.json).

Werkzeuge (install.sh legt sie in jarvis/scan3d/pgm an, aus conda-forge):
  COLMAP (BSD-Lizenz)  : findet gleiche Punkte auf den Fotos und berechnet, wo die Kamera jeweils stand
  OpenMVS (AGPL-Lizenz): rechnet daraus eine dichte Punktwolke und ein geschlossenes Netz
Beide laufen hier als eigene Programme, nichts wird in Jarvis eingebaut.

Ausgabe auf stdout (vom HUD-Server gelesen):
  PROGRESS <0-100> <Text>
  ERROR <Text>
  OK
Nur Standardbibliothek, damit es mit jedem Python laeuft.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def say(p: int, text: str) -> None:
    print(f"PROGRESS {p} {text}", flush=True)


def fail(text: str) -> None:
    print(f"ERROR {text}", flush=True)
    sys.exit(2)


def run(cmd: list[str], log: Path, p0: int, p1: int, text: str, est: float, env: dict) -> None:
    """Programm starten, Fortschritt grob nach Zeit schaetzen (die Programme melden selbst nichts Brauchbares)."""
    say(p0, text)
    with log.open("ab") as lf:
        lf.write(("\n$ " + " ".join(cmd) + "\n").encode())
        lf.flush()
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
        t0, last = time.time(), p0
        while proc.poll() is None:
            time.sleep(2)
            # waechst schnell, naehert sich p1 nur an (Schaetzung est Sekunden)
            frac = 1 - math.exp(-(time.time() - t0) / max(est, 1))
            p = int(p0 + (p1 - p0) * frac * 0.95)
            if p > last:
                last = p
                say(p, text)
    if proc.returncode != 0:
        tail = ""
        try:
            tail = " | ".join(x.strip() for x in log.read_text("utf-8", "replace").splitlines()[-6:] if x.strip() and not x.startswith("$ "))[-240:]
        except OSError:
            pass
        fail(f"{Path(cmd[0]).name} ist fehlgeschlagen ({proc.returncode}): {tail[-240:]}")


def best_model(sparse: Path) -> Path | None:
    """COLMAP kann mehrere Teil-Modelle liefern (sparse/0, sparse/1 ...): das mit den meisten Fotos nehmen."""
    subs = [d for d in sparse.iterdir() if d.is_dir() and (d / "images.bin").exists()] if sparse.is_dir() else []
    return max(subs, key=lambda d: (d / "images.bin").stat().st_size) if subs else None


def qrot(qw: float, qx: float, qy: float, qz: float) -> list[list[float]]:
    return [[1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
            [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
            [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)]]


def read_cams(images_txt: Path) -> list[dict]:
    """images.txt: je Foto 'ID QW QX QY QZ TX TY TZ CAM NAME', dann eine Zeile Punkte.
    Kamera-Mitte C = -R^T t, Blickrichtung = R^T (0,0,1), oben = -R^T (0,1,0)."""
    cams = []
    # Kopfzeilen und Punktzeilen wechseln sich ab; eine Punktzeile kann leer sein, darum leere Zeilen nicht wegwerfen
    lines = [ln for ln in images_txt.read_text("utf-8", "replace").splitlines() if not ln.startswith("#")]
    for ln in lines[0::2]:
        f = ln.split()
        if len(f) < 10:
            continue
        r = qrot(*map(float, f[1:5]))
        t = list(map(float, f[5:8]))
        rt = [[r[j][i] for j in range(3)] for i in range(3)]  # R^T
        c = [-sum(rt[i][k] * t[k] for k in range(3)) for i in range(3)]
        cams.append({"name": f[9], "c": c, "f": [rt[i][2] for i in range(3)], "u": [-rt[i][1] for i in range(3)]})
    return cams


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True, help="Ordner mit JPEG-Fotos")
    ap.add_argument("--work", required=True, help="Arbeitsordner (wird angelegt)")
    ap.add_argument("--bin", required=True, help="Ordner mit colmap, InterfaceCOLMAP, DensifyPointCloud, ReconstructMesh")
    ap.add_argument("--out", required=True, help="Ziel mesh.ply")
    ap.add_argument("--cams", required=True, help="Ziel cams.json")
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--quality", default="medium", choices=["low", "medium", "high"])
    ap.add_argument("--faces", type=int, default=400000, help="hoechstens so viele Dreiecke")
    a = ap.parse_args()

    img, work, bind = Path(a.images), Path(a.work), Path(a.bin)
    n_img = len([x for x in img.iterdir() if x.suffix.lower() in (".jpg", ".jpeg", ".png")])
    if n_img < 8:
        fail(f"Zu wenig Fotos ({n_img}). Für die Photogrammetrie mindestens 12, besser 25 bis 40 rundum.")
    tools = {t: bind / t for t in ("colmap", "InterfaceCOLMAP", "DensifyPointCloud", "ReconstructMesh")}
    for t, p in tools.items():
        if not p.exists():
            fail(f"{t} fehlt. In AMP: Stop, Update, Start.")
    thr = a.threads or os.cpu_count() or 2
    env = dict(os.environ)
    env.setdefault("OMP_NUM_THREADS", str(thr))
    env["QT_QPA_PLATFORM"] = "offscreen"  # COLMAP ohne Bildschirm
    lib = bind.parent / "lib"
    if lib.is_dir():
        env["LD_LIBRARY_PATH"] = f"{lib}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    log = work / "log.txt"
    colmap = str(tools["colmap"])
    sec = n_img * 6  # grobe Zeitschaetzung je Schritt

    # 1) Kamera-Positionen (nur Sparse, die dichte COLMAP-Rechnung braucht eine Grafikkarte)
    run([colmap, "automatic_reconstructor", "--workspace_path", str(work), "--image_path", str(img),
         "--use_gpu", "0", "--dense", "0", "--quality", a.quality, "--single_camera", "1",
         "--num_threads", str(thr)], log, 3, 35, "Sucht gleiche Punkte auf den Fotos …", sec * 2, env)
    model = best_model(work / "sparse")
    if not model:
        fail("Die Fotos passen nicht zusammen. Mehr Fotos mit Überlappung machen (kleine Schritte, Objekt immer im Bild, "
             "Hintergrund mit Struktur, nicht spiegelnd).")
    # 2) Fotos entzerren fuer OpenMVS
    dense = work / "dense"
    run([colmap, "image_undistorter", "--image_path", str(img), "--input_path", str(model), "--output_path", str(dense),
         "--output_type", "COLMAP", "--max_image_size", "2000"], log, 35, 38, "Bereitet die Fotos vor …", 20, env)
    run([colmap, "model_converter", "--input_path", str(dense / "sparse"), "--output_path", str(dense / "sparse"),
         "--output_type", "TXT"], log, 38, 39, "Bereitet die Fotos vor …", 5, env)
    cams = read_cams(dense / "sparse" / "images.txt")
    if len(cams) < 6:
        fail(f"Nur {len(cams)} von {n_img} Fotos passen zusammen. Mehr Fotos in kleineren Schritten rundum machen.")
    say(39, f"{len(cams)} von {n_img} Fotos passen zusammen")
    Path(a.cams).write_text(json.dumps({"n_img": n_img, "cams": cams}), encoding="utf-8")

    # 3) OpenMVS: dichte Punktwolke + Netz (CPU: --cuda-device -2)
    mt = ["--max-threads", str(thr), "-w", str(work)]
    run([str(tools["InterfaceCOLMAP"]), "-i", str(dense), "-o", str(work / "scene.mvs"),
         "--image-folder", str(dense / "images"), *mt], log, 40, 42, "Übergibt an OpenMVS …", 10, env)
    res = {"low": "2", "medium": "1", "high": "0"}[a.quality]
    run([str(tools["DensifyPointCloud"]), "-i", str(work / "scene.mvs"), "-o", str(work / "scene_dense.mvs"),
         "--resolution-level", res, "--max-resolution", "2000", "--cuda-device", "-2", *mt],
        log, 42, 82, "Rechnet die dichte Punktwolke (dauert am längsten) …", sec * 6, env)
    run([str(tools["ReconstructMesh"]), "-i", str(work / "scene_dense.mvs"), "-o", str(work / "scene_mesh.mvs"),
         "--target-face-num", str(a.faces), "--cuda-device", "-2", *mt],
        log, 82, 95, "Baut das 3D-Netz …", sec * 2, env)
    plys = sorted(work.glob("scene_mesh*.ply"), key=lambda x: x.stat().st_mtime)
    if not plys:
        fail("OpenMVS hat kein Netz geliefert. Mehr Fotos mit Überlappung machen.")
    shutil.copyfile(plys[-1], a.out)
    say(96, "Netz fertig")
    print("OK", flush=True)


if __name__ == "__main__":
    main()
