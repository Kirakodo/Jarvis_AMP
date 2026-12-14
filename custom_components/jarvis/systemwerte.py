"""Werte von Home Assistant selbst für Jarvis (Geräte-Fenster, Sprache).

Home Assistant kann kein Jarvis-HUD öffnen, das sonst die Werte eines Geräts meldet. Darum meldet die
Integration sie selbst an /j/device-stats: CPU, RAM, Speicher, Laufzeit, Temperatur des Rechners
(aus /proc, ohne Zusatzpakete), HA-Version, Entitäten und – bei HA OS/Supervised – Supervisor-Daten.
"""

from __future__ import annotations

import os
import shutil
import time
from typing import Any

from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant

_last_cpu: tuple[int, int] | None = None


def _cpu_sample() -> tuple[int, int] | None:
    try:
        with open("/proc/stat", encoding="ascii") as f:
            parts = [int(x) for x in f.readline().split()[1:]]
    except (OSError, ValueError):
        return None
    idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
    return idle, sum(parts)


def cpu_percent(prev: tuple[int, int] | None, cur: tuple[int, int] | None) -> float | None:
    """Auslastung zwischen zwei Messungen aus /proc/stat (idle, gesamt)."""
    if not prev or not cur or cur[1] <= prev[1]:
        return None
    return round(100.0 * (1 - (cur[0] - prev[0]) / (cur[1] - prev[1])), 1)


def parse_meminfo(text: str) -> dict[str, float]:
    """RAM aus /proc/meminfo: Prozent, belegt und gesamt in GB."""
    kb: dict[str, int] = {}
    for line in text.splitlines():
        k, _, v = line.partition(":")
        if v.strip().split():
            kb[k.strip()] = int(v.strip().split()[0])
    tot, avail = kb.get("MemTotal"), kb.get("MemAvailable", kb.get("MemFree"))
    if not tot or avail is None:
        return {}
    used = tot - avail
    return {"ram_percent": round(used / tot * 100, 1), "ram_total_gb": round(tot / 1048576, 1), "ram_used_gb": round(used / 1048576, 1)}


def read_system(config_dir: str) -> dict[str, Any]:
    """Blockierend (im Executor aufrufen): Werte des Rechners, auf dem HA läuft."""
    global _last_cpu  # noqa: PLW0603
    st: dict[str, Any] = {}
    cur = _cpu_sample()
    cpu = cpu_percent(_last_cpu, cur)
    _last_cpu = cur
    if cpu is not None:
        st["cpu"] = cpu
    st["cpu_count"] = os.cpu_count() or None
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            st.update(parse_meminfo(f.read()))
    except OSError:
        pass
    try:
        du = shutil.disk_usage(config_dir)
        st["disk_percent"] = round(du.used / du.total * 100, 1)
        st["disk_total_gb"], st["disk_used_gb"] = round(du.total / 1e9, 1), round(du.used / 1e9, 1)
    except OSError:
        pass
    try:
        with open("/proc/uptime", encoding="ascii") as f:
            st["uptime_s"] = int(float(f.read().split()[0]))
    except (OSError, ValueError, IndexError):
        pass
    try:
        with open("/sys/class/thermal/thermal_zone0/temp", encoding="ascii") as f:
            t = int(f.read().strip()) / 1000
            if 0 < t < 130:
                st["cpu_temp_c"] = round(t, 1)
    except (OSError, ValueError):
        pass
    try:
        u = os.uname()
        st["kernel"], st["arch"] = u.release, u.machine
    except OSError:
        pass
    return {k: v for k, v in st.items() if v is not None}


def _supervisor(hass: HomeAssistant) -> dict[str, Any]:
    """Supervisor-Daten, die HA selbst schon abfragt (nur HA OS/Supervised)."""
    st: dict[str, Any] = {}
    try:
        from homeassistant.components import hassio  # noqa: PLC0415
    except ImportError:
        return st
    try:
        if not hassio.is_hassio(hass):
            st["installation"] = "Container/Core (ohne Supervisor)"
            return st
    except Exception:  # noqa: BLE001
        return st
    st["installation"] = "Home Assistant OS"

    def get(name: str) -> dict:
        fn = getattr(hassio, name, None)
        try:
            return (fn(hass) if fn else None) or {}
        except Exception:  # noqa: BLE001
            return {}

    info, host, osi, core = get("get_info"), get("get_host_info"), get("get_os_info"), get("get_core_stats")
    if info:
        if not info.get("hassos"):
            st["installation"] = "Supervised"
        if info.get("supervisor"):
            st["supervisor"] = info["supervisor"]
    if host:
        st["host"] = host.get("hostname") or ""
        st["os"] = host.get("operating_system") or ""
        if host.get("disk_total") and host.get("disk_used") is not None:  # ganze Platte statt nur /config
            st["disk_total_gb"], st["disk_used_gb"] = host["disk_total"], host["disk_used"]
            st["disk_percent"] = round(host["disk_used"] / host["disk_total"] * 100, 1)
    if osi.get("version"):
        st["os_version"] = osi["version"]
        if osi.get("update_available") and osi.get("version_latest"):
            st["os_update"] = osi["version_latest"]
    if osi.get("board"):
        st["board"] = osi["board"]
    if core:
        if core.get("cpu_percent") is not None:
            st["ha_cpu"] = round(float(core["cpu_percent"]), 1)
        if core.get("memory_usage"):
            st["ha_ram_mb"] = int(core["memory_usage"] / 1048576)
    return {k: v for k, v in st.items() if v not in ("", None)}


async def collect(hass: HomeAssistant, integration_version: str = "") -> dict[str, Any]:
    """Alle Werte für /j/device-stats."""
    st: dict[str, Any] = {"app": "ha", "quelle": "Jarvis-Integration", "ha_version": HA_VERSION}
    if integration_version:
        st["integration_version"] = integration_version
    st.update(await hass.async_add_executor_job(read_system, hass.config.config_dir))
    st.update(_supervisor(hass))
    st["ha_name"] = hass.config.location_name or ""
    st["ha_zustand"] = {"running": "läuft", "starting": "startet", "stopping": "stoppt"}.get(str(hass.state.value), str(hass.state.value))
    states = hass.states.async_all()
    st["entitaeten"] = len(states)
    st["nicht_verfuegbar"] = sum(1 for s in states if s.state == "unavailable")
    st["updates"] = sum(1 for s in states if s.domain == "update" and s.state == "on")
    st["integrationen"] = len({c.split(".")[0] for c in hass.config.components})
    st["ts"] = int(time.time())
    return {k: v for k, v in st.items() if v not in ("", None)}
