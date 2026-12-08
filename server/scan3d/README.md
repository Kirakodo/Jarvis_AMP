# 3D-Scan lokal (TripoSR)

Macht auf dem Server aus einem Foto ein 3D-Modell, ohne Cloud. Grundlage: [TripoSR](https://github.com/VAST-AI-Research/TripoSR)
von Tripo AI und Stability AI (MIT-Lizenz, siehe `tsr/LICENSE`). Der Ordner `tsr/` ist eine Kopie des Originals,
geändert ist nur `tsr/models/isosurface.py` (PyMCubes statt torchmcubes, damit nichts kompiliert werden muss).

- `install.sh` legt `jarvis/scan3d/.venv` an (PyTorch nur für CPU) und lädt die Modelle nach `jarvis/scan3d/models`.
- Das HUD startet `run_local.py` je Scan als eigenen Prozess.

## Viele Fotos (Photogrammetrie)

- `run_photo.py`: Fotos -> COLMAP einzeln (`feature_extractor`, `exhaustive_matcher`, `mapper`, alles mit `use_gpu 0`; bei Absturz zweiter Versuch mit 1 Thread und kleineren Bildern) -> OpenMVS
  (`InterfaceCOLMAP`, `DensifyPointCloud`, `ReconstructMesh`, alles mit `--cuda-device -2` = CPU) -> `mesh.ply` + `cams.json`.
- Die Programme kommen aus conda-forge und liegen in `jarvis/scan3d/pgm` (install.sh Schritt 9). Sie werden nur
  aufgerufen, nicht in Jarvis eingebaut. Lizenzen: COLMAP BSD-3-Clause, OpenMVS AGPL-3.0.
