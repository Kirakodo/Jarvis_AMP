# 3D-Scan lokal (TripoSR)

Macht auf dem Server aus einem Foto ein 3D-Modell, ohne Cloud. Grundlage: [TripoSR](https://github.com/VAST-AI-Research/TripoSR)
von Tripo AI und Stability AI (MIT-Lizenz, siehe `tsr/LICENSE`). Der Ordner `tsr/` ist eine Kopie des Originals,
geändert ist nur `tsr/models/isosurface.py` (PyMCubes statt torchmcubes, damit nichts kompiliert werden muss).

- `install.sh` legt `jarvis/scan3d/.venv` an (PyTorch nur für CPU) und lädt die Modelle nach `jarvis/scan3d/models`.
- Das HUD startet `run_local.py` je Scan als eigenen Prozess.
