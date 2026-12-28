"""How busy this computer is. Everything is optional: what cannot be measured is None."""

from __future__ import annotations

import platform
import sys
import threading
import time
from typing import Any

import psutil
import pynvml

MB = 1024 * 1024


def _cpu_name() -> str:
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def currency() -> str:
    """Of the region set in Windows, such as GBP. Empty when unknown; the page then goes by the browser's language."""
    if sys.platform != "win32":
        return ""
    import ctypes

    found = ctypes.create_unicode_buffer(16)
    ctypes.windll.kernel32.GetLocaleInfoEx(None, 0x15, found, 16)  # LOCALE_SINTLSYMBOL of the user's own format.
    return found.value if len(found.value) == 3 and found.value.isalpha() else ""


class Hardware:
    """Only NVIDIA cards are measured, through the library that comes with their driver."""

    def __init__(self) -> None:
        self._cards: list[Any] | None = None
        self._disk: tuple[float, int, int] | None = None
        self._cpu: dict[str, Any] | None = None
        self._lock = threading.Lock()

    def sample(self) -> dict[str, Any]:
        """Takes some milliseconds, so call it on a thread. The first CPU and disk values need a call before them."""
        if self._cpu is None:
            self._cpu = {"name": _cpu_name(), "cores": psutil.cpu_count(logical=False), "threads": psutil.cpu_count()}
            psutil.cpu_percent(None)
        ram = psutil.virtual_memory()
        return {
            "gpus": self._gpus(),
            "cpu": {**self._cpu, "load": psutil.cpu_percent(None)},
            "ram": {"used": ram.total - ram.available, "total": ram.total},
            "disk": self._disk_speed(),
        }

    def _disk_speed(self) -> dict[str, float] | None:
        try:
            counters = psutil.disk_io_counters()
        except (OSError, RuntimeError):
            return None
        if not counters:
            return None
        now, last = (time.monotonic(), counters.read_bytes, counters.write_bytes), self._disk
        self._disk = now
        if not last or now[0] - last[0] < 0.2 or now[0] - last[0] > 30:
            return None
        return {
            "read": max(0, now[1] - last[1]) / (now[0] - last[0]),
            "write": max(0, now[2] - last[2]) / (now[0] - last[0]),
        }

    def _found(self) -> list[Any]:
        with self._lock:
            if self._cards is None:
                try:
                    pynvml.nvmlInit()
                    self._cards = [pynvml.nvmlDeviceGetHandleByIndex(i) for i in range(pynvml.nvmlDeviceGetCount())]
                except (pynvml.NVMLError, OSError):
                    self._cards = []
            return self._cards

    def _gpus(self) -> list[dict[str, Any]]:
        return [self._gpu(card) for card in self._found()]

    def power(self) -> float | None:
        """What all cards draw together now, in watts."""
        watts = []
        for card in self._found():
            try:
                watts.append(pynvml.nvmlDeviceGetPowerUsage(card) / 1000)
            except (pynvml.NVMLError, OSError):
                pass
        return sum(watts) if watts else None

    @staticmethod
    def _gpu(card: Any) -> dict[str, Any]:
        def read(ask: Any, *args: Any) -> Any:
            try:
                return ask(card, *args)
            except (pynvml.NVMLError, OSError):
                return None  # Not every card or driver answers everything.

        name, memory, load = (
            read(pynvml.nvmlDeviceGetName),
            read(pynvml.nvmlDeviceGetMemoryInfo),
            read(pynvml.nvmlDeviceGetUtilizationRates),
        )
        power, limit = read(pynvml.nvmlDeviceGetPowerUsage), read(pynvml.nvmlDeviceGetEnforcedPowerLimit)
        into, out = (
            read(pynvml.nvmlDeviceGetPcieThroughput, pynvml.NVML_PCIE_UTIL_RX_BYTES),
            read(pynvml.nvmlDeviceGetPcieThroughput, pynvml.NVML_PCIE_UTIL_TX_BYTES),
        )
        return {
            "name": name.decode() if isinstance(name, bytes) else name or "Graphics card",
            "load": load.gpu if load else None,
            "memory": {"used": memory.used, "total": memory.total} if memory else None,
            "temperature": read(pynvml.nvmlDeviceGetTemperature, pynvml.NVML_TEMPERATURE_GPU),
            "fan": read(pynvml.nvmlDeviceGetFanSpeed),
            "power": power / 1000 if power is not None else None,
            "power_limit": limit / 1000 if limit else None,
            "pcie": {
                "gen": read(pynvml.nvmlDeviceGetCurrPcieLinkGeneration),
                "lanes": read(pynvml.nvmlDeviceGetCurrPcieLinkWidth),
                "into": into * 1024 if into is not None else None,
                "out": out * 1024 if out is not None else None,
            },
        }
