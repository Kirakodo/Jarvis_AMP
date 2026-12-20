# Echo-Spot-Kernel mit 60 Hz

Der Echo Spot (rook) mit INX-Panel läuft ab Werk mit 50 Hz („For INX/INXE displays, we want 50FPS“ im Amazon-Treiber)
und flackert dabei sichtbar. Dieser Kernel ist derselbe wie im Spot-Image `rook-2026.11.1` (amazon-oss
`android_kernel_amazon_mt8163` @ `3e46726`, gleiche Einstellungen und Version), mit einer Änderung: beim INX-Panel ist
der Abstand zwischen zwei Bildern kürzer (vertikaler Front-Porch 108 → 9 Zeilen). So sind es 60 Hz statt 50 Hz.

- Bau: `.github/workflows/spot-kernel.yml` → Release `spot-kernel` (`Image.gz-dtb`, `Image.gz-dtb.sha256`, `kernel-version.txt`).
- Einspielen: Jarvis-Diagnose › Echo Spot › Bildschirm › „Kernel mit 60 Hz einspielen“ (sichert den alten Kernel vorher).
- Zurück: „Alten Kernel zurückspielen“, oder TWRP › Restore bzw. `fastboot flash boot jarvis-boot-sicherung.img`.
- Lizenz: GPL-2.0 wie der Kernel.
