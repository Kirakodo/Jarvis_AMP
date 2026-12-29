"""Blender ohne Fenster für Jarvis: startet das Add-on von "MCP for Blender" (ahujasid/mcp-for-blender, GPL-3.0) im Hintergrund.

Läuft als eigener Prozess in der Blender-Umgebung (Python-Paket bpy), nie im Jarvis-Prozess. Das Add-on verweigert den Start ohne
Fenster, weil dort seine Zeitgeber nicht laufen. Hier holt stattdessen eine eigene Schleife die Befehle ab.
Aufruf: python jarvis_blender_host.py <port> <eltern-pid>. Nur auf 127.0.0.1. Meldet "BEREIT <version>" auf stdout.
"""
import importlib.util
import os
import socket
import sys
import threading
import time


def main() -> int:
    port, eltern = int(sys.argv[1]), int(sys.argv[2])
    import bpy
    pfad = os.path.join(os.path.dirname(importlib.util.find_spec("blender_mcp").origin), "bundled", "addon.py")
    spec = importlib.util.spec_from_file_location("blender_mcp_addon", pfad)
    addon = importlib.util.module_from_spec(spec)
    sys.modules["blender_mcp_addon"] = addon
    spec.loader.exec_module(addon)

    class Server(addon.BlenderMCPServer):
        def start(self):
            self.running = True
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.socket.bind(("127.0.0.1", port))
            self.socket.listen(5)
            self.server_thread = threading.Thread(target=self._server_loop, args=(self.socket,), daemon=True)
            self.server_thread.start()

        def is_serving(self):
            return bool(self.running and self.server_thread and self.server_thread.is_alive())

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.environ["HOME"], "leer.blend"))   # jedes Modell faengt damit an
    s = Server("127.0.0.1", port)
    s.start()
    print(f"BEREIT {bpy.app.version_string}", flush=True)
    while s.running and os.getppid() == eltern:   # Jarvis beendet: Blender geht mit
        s._drain_command_queue()
        time.sleep(0.03)
    return 0


if __name__ == "__main__":
    sys.exit(main())
