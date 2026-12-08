"""3D-Scan lokal: ein Foto -> 3D-Modell (GLB, Y oben) mit TripoSR auf der CPU.

Aufruf (vom HUD, in jarvis/scan3d/.venv):
    python -I run_local.py --image foto.jpg --out model.glb [--res 256] [--models DIR]
Schreibt Fortschritt als Zeilen "PROGRESS <prozent> <text>" und am Ende "OK" bzw. "ERROR <text>".
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def say(pct: int, text: str) -> None:
    print(f"PROGRESS {pct} {text}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--res", type=int, default=256, help="Feinheit des Netzes (128 schnell/grob, 256 Standard, 320 fein)")
    ap.add_argument("--models", default=os.environ.get("JARVIS_SCAN3D_MODELS", ""))
    ap.add_argument("--threads", type=int, default=0)
    a = ap.parse_args()

    models = Path(a.models) if a.models else HERE / "models"
    os.environ.setdefault("HF_HOME", str(models / "hf"))
    os.environ.setdefault("U2NET_HOME", str(models / "u2net"))
    if (models / "hf").is_dir():
        os.environ.setdefault("HF_HUB_OFFLINE", "1")  # alles schon geladen: nicht ins Internet

    say(3, "Lade KI-Modell …")
    import numpy as np
    import torch
    import trimesh
    from PIL import Image, ImageOps

    torch.set_num_threads(a.threads or max(1, (os.cpu_count() or 2)))
    import rembg

    from tsr.system import TSR
    from tsr.utils import remove_background, resize_foreground

    t0 = time.time()
    model = TSR.from_pretrained("stabilityai/TripoSR", config_name="config.yaml", weight_name="model.ckpt")
    model.renderer.set_chunk_size(8192)
    model.to("cpu").eval()

    say(15, "Stelle das Objekt frei …")
    img = ImageOps.exif_transpose(Image.open(a.image))
    img.thumbnail((1024, 1024))
    img = remove_background(img.convert("RGB"), rembg.new_session("u2net"))
    img = resize_foreground(img, 0.85)
    arr = np.asarray(img).astype(np.float32) / 255.0
    arr = arr[:, :, :3] * arr[:, :, 3:4] + (1 - arr[:, :, 3:4]) * 0.5
    img = Image.fromarray((arr * 255.0).astype(np.uint8))
    img.save(Path(a.out).with_name("freigestellt.png"))

    say(25, "Baue die Form …")
    with torch.no_grad():
        codes = model([img], device="cpu")
    say(50, f"Rechne das Netz ({a.res}³ Punkte) …")
    mesh = model.extract_mesh(codes, True, resolution=a.res)[0]
    if len(mesh.faces) == 0:
        print("ERROR Kein Objekt erkannt. Anderes Foto mit ruhigem Hintergrund versuchen.", flush=True)
        return 2
    # TripoSR rechnet mit Z oben, GLB (glTF) erwartet Y oben
    mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
    say(95, "Speichere …")
    tmp = Path(a.out).with_suffix(".tmp")
    tmp.write_bytes(trimesh.Scene(mesh).export(file_type="glb"))
    tmp.replace(a.out)
    print(f"PROGRESS 97 Fertig nach {time.time() - t0:.0f} s", flush=True)
    print("OK", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except MemoryError:
        print("ERROR Zu wenig Arbeitsspeicher. In settings.env JARVIS_SCAN3D_RES=128 setzen.", flush=True)
        sys.exit(3)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR {type(exc).__name__}: {str(exc)[:300]}", flush=True)
        sys.exit(1)
