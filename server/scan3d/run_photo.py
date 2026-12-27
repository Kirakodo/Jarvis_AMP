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


def why(log: Path) -> str:
    """Die aussagekräftigen Zeilen aus dem Protokoll: Abbruchgrund (glog „F…“, Check failed, terminate) statt Stapel."""
    try:
        lines = [x.strip() for x in log.read_text("utf-8", "replace").splitlines() if x.strip() and not x.startswith("$ ")]
    except OSError:
        return ""
    lines = [x for x in lines if not any(k in x for k in ("MEMORYINFO", "VmPeak", "VmSize", "ENDINFO"))]
    key = [x for x in lines if any(k in x.lower() for k in ("check failed", "terminate called", "what():", "bad_alloc", "error",
                                                             "unrecognised option", "unrecognized option", "unknown option", "cannot", "failed"))
           or (len(x) > 5 and x[0] in "FE" and x[1:5].isdigit())]
    return " | ".join((key[-3:] if key else lines[-4:]))[-300:]


def run(cmd: list[str], log: Path, p0: int, p1: int, text: str, est: float, env: dict, soft: bool = False) -> bool:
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
        if soft:
            return False
        step = cmd[1] if Path(cmd[0]).name == "colmap" and len(cmd) > 1 else Path(cmd[0]).name
        fail(f"{step} ist fehlgeschlagen ({proc.returncode}): {why(log)}")
    return True


def colmap_opts(colmap: str, sub: str, env: dict) -> str:
    """Hilfe-Text eines COLMAP-Befehls (die Namen der Optionen haben sich zwischen Versionen geändert)."""
    try:
        r = subprocess.run([colmap, sub, "-h"], capture_output=True, text=True, env=env, timeout=60)
        return r.stdout + r.stderr  # COLMAP 4 schreibt die Hilfe nach stderr, 3.x nach stdout
    except Exception:  # noqa: BLE001
        return ""


def gpu_off(help_text: str, new: str, old: str) -> list[str]:
    """CPU erzwingen: neue Namen (COLMAP 3.12+/4: FeatureExtraction.use_gpu), sonst alte (SiftExtraction.use_gpu)."""
    if f"--{new}.use_gpu" in help_text:
        return [f"--{new}.use_gpu", "0"]
    if f"--{old}.use_gpu" in help_text:
        return [f"--{old}.use_gpu", "0"]
    return []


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
    env.pop("DISPLAY", None)
    lib = bind.parent / "lib"
    if lib.is_dir():
        env["LD_LIBRARY_PATH"] = f"{lib}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    log = work / "log.txt"
    colmap = str(tools["colmap"])
    sec = n_img * 6  # grobe Zeitschaetzung je Schritt

    # 1) Kamera-Positionen in Einzelschritten, alles auf der CPU (Server ohne Grafikkarte und ohne Bildschirm).
    #    automatic_reconstructor ist hier abgestürzt (SIFT-Thread, Abbruch -6), darum alles einzeln mit festen Optionen.
    db, sparse = work / "database.db", work / "sparse"
    sparse.mkdir()
    hx = colmap_opts(colmap, "feature_extractor", env)
    hm = colmap_opts(colmap, "exhaustive_matcher", env)
    size = {"low": 1200, "medium": 1600, "high": 2400}[a.quality]
    nfeat = {"low": 4096, "medium": 8192, "high": 12000}[a.quality]
    def size_opt(sz: int) -> list[str]:
        for k in ("FeatureExtraction.max_image_size", "SiftExtraction.max_image_size"):
            if f"--{k}" in hx:
                return [f"--{k}", str(sz)]
        return []
    def thr_opt(h: str, n: int, new: str, old: str) -> list[str]:
        for k in (f"{new}.num_threads", f"{old}.num_threads"):
            if f"--{k}" in h:
                return [f"--{k}", str(n)]
        return []
    ext = [colmap, "feature_extractor", "--database_path", str(db), "--image_path", str(img),
           "--ImageReader.single_camera", "1", "--ImageReader.camera_model", "SIMPLE_RADIAL",
           *gpu_off(hx, "FeatureExtraction", "SiftExtraction")]
    if "--SiftExtraction.max_num_features" in hx:
        ext += ["--SiftExtraction.max_num_features", str(nfeat)]
    # Viele Threads mit großen Bildern brauchen viel Arbeitsspeicher: höchstens 4, beim zweiten Versuch 1 und kleiner
    if not run(ext + size_opt(size) + thr_opt(hx, min(thr, 4), "FeatureExtraction", "SiftExtraction"),
               log, 3, 14, "Sucht markante Punkte auf den Fotos …", sec, env, soft=True):
        db.unlink(missing_ok=True)
        run(ext + size_opt(1200) + thr_opt(hx, 1, "FeatureExtraction", "SiftExtraction"),
            log, 3, 14, "Sucht markante Punkte (sparsamer zweiter Versuch) …", sec * 2, env)
    run([colmap, "exhaustive_matcher", "--database_path", str(db), *gpu_off(hm, "FeatureMatching", "SiftMatching"),
         *thr_opt(hm, thr, "FeatureMatching", "SiftMatching")], log, 14, 24, "Vergleicht die Fotos miteinander …", sec, env)
    run([colmap, "mapper", "--database_path", str(db), "--image_path", str(img), "--output_path", str(sparse),
         "--Mapper.num_threads", str(thr)], log, 24, 38, "Berechnet, wo die Kamera stand …", sec, env)
    model = best_model(sparse)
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

    # 3) OpenMVS: dichte Punktwolke + Netz. Optionen nur setzen, wenn dieses OpenMVS sie kennt
    #    (--cuda-device gibt es nur in Versionen mit CUDA; eine unbekannte Option bricht sofort mit Code 1 ab).
    def mvs_help(tool: str) -> str:
        try:
            r = subprocess.run([str(tools[tool]), "--help"], capture_output=True, text=True, env=env, timeout=60)
            return r.stdout + r.stderr
        except Exception:  # noqa: BLE001
            return ""

    def opt(h: str, name: str, val: str) -> list[str]:
        return [f"--{name}", val] if f"--{name}" in h or f"{name}," in h or f" {name} " in h else []
    hd, hr = mvs_help("DensifyPointCloud"), mvs_help("ReconstructMesh")
    mt = ["--max-threads", str(thr), "-w", str(work)]
    run([str(tools["InterfaceCOLMAP"]), "-i", str(dense), "-o", str(work / "scene.mvs"),
         "--image-folder", str(dense / "images"), *mt], log, 40, 42, "Übergibt an OpenMVS …", 10, env)
    res = {"low": "2", "medium": "1", "high": "0"}[a.quality]
    dens = [str(tools["DensifyPointCloud"]), "-i", str(work / "scene.mvs"), "-o", str(work / "scene_dense.mvs"),
            "-w", str(work), *opt(hd, "cuda-device", "-2")]
    if not run(dens + opt(hd, "resolution-level", res) + opt(hd, "max-resolution", "2000") + opt(hd, "max-threads", str(thr)),
               log, 42, 82, "Rechnet die dichte Punktwolke (dauert am längsten) …", sec * 6, env, soft=True):
        # zweiter Versuch sparsamer (wenig Arbeitsspeicher): kleinere Bilder, weniger Threads
        run(dens + opt(hd, "resolution-level", "2") + opt(hd, "max-resolution", "1200") + opt(hd, "max-threads", str(min(thr, 2))),
            log, 42, 82, "Rechnet die dichte Punktwolke (sparsamer zweiter Versuch) …", sec * 6, env)
    run([str(tools["ReconstructMesh"]), "-i", str(work / "scene_dense.mvs"), "-o", str(work / "scene_mesh.mvs"),
         "-w", str(work), *opt(hr, "target-face-num", str(a.faces)), *opt(hr, "cuda-device", "-2"), *opt(hr, "max-threads", str(thr))],
        log, 82, 95, "Baut das 3D-Netz …", sec * 2, env)
    plys = sorted(work.glob("scene_mesh*.ply"), key=lambda x: x.stat().st_mtime)
    if not plys:
        fail("OpenMVS hat kein Netz geliefert. Mehr Fotos mit Überlappung machen.")
    shutil.copyfile(plys[-1], a.out)
    say(96, "Netz fertig")
    print("OK", flush=True)


if __name__ == "__main__":
    main()
