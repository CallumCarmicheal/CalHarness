"""Which programs use how much graphics memory and RAM.

NVIDIA's own library gives no memory per program on Windows, so there the numbers come from Windows' own counters,
the ones behind Task Manager. Everything is optional: what cannot be measured is None.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

import psutil
import pynvml

NVIDIA = 0x10DE
INSTANCE = re.compile(r"pid_(\d+)_luid_0x([0-9a-f]+)_0x([0-9a-f]+)", re.I)
OTHERS_FROM = 50 * 1024 * 1024  # Smaller users of graphics memory are only counted together.


@dataclass
class Process:
    pid: int
    parent: int
    name: str
    path: str
    vram: int | None
    started: float

    @cached_property
    def ram(self) -> int:
        """Only asked for what is shown, since a computer runs hundreds of programs."""
        try:
            return psutil.Process(self.pid).memory_info().rss
        except (psutil.Error, OSError):
            return 0  # Ended meanwhile, or not ours to look at.


@dataclass
class Program:
    """One line in the monitor: a program with all its processes."""

    name: str
    processes: list[Process] = field(default_factory=list)

    @property
    def running(self) -> bool:
        return bool(self.processes)

    def shown(self) -> dict[str, Any]:
        vram = [p.vram for p in self.processes if p.vram is not None]
        most = sorted(self.processes, key=lambda p: (-(p.vram or 0), -p.ram))
        return {
            "name": self.name,
            "vram": sum(vram) if vram else None,
            "ram": sum(p.ram for p in self.processes),
            "count": len(most),
            "processes": [
                {"pid": p.pid, "name": p.name, "path": p.path, "vram": p.vram, "ram": p.ram} for p in most[:12]
            ],
        }


class _WindowsCounters:
    """The performance counter "GPU Process Memory", for NVIDIA cards only when Windows says which ones those are.

    "Dedicated Usage" also exists, but it keeps counting what is no longer on the card: on 26 Dec 2026 it gave 24.9 GB for
    all programs while the card held 16.4 GB, and "Local Usage" gave 15.3 GB.
    """

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class Value(ctypes.Structure):
            _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_longlong)]

        class Item(ctypes.Structure):
            _fields_ = [("name", wintypes.LPWSTR), ("value", Value)]

        self.ctypes, self.Item, self.pdh = ctypes, Item, ctypes.WinDLL("pdh")
        handle, dword = ctypes.c_void_p, wintypes.DWORD
        self.pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(handle)]
        self.pdh.PdhAddEnglishCounterW.argtypes = [handle, wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(handle)]
        self.pdh.PdhCollectQueryData.argtypes = [handle]
        self.pdh.PdhGetFormattedCounterArrayW.argtypes = [
            handle,
            dword,
            ctypes.POINTER(dword),
            ctypes.POINTER(dword),
            ctypes.c_void_p,
        ]
        self.query, self.counter = handle(), handle()
        if self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)) or self.pdh.PdhAddEnglishCounterW(
            self.query, r"\GPU Process Memory(*)\Local Usage", 0, ctypes.byref(self.counter)
        ):
            raise OSError("Windows has no counters for graphics memory")
        self.cards = self._nvidia()

    @staticmethod
    def _nvidia() -> set[int]:
        import winreg

        found = set()
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\DirectX") as root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, i)) as key:
                            if winreg.QueryValueEx(key, "VendorId")[0] == NVIDIA:
                                found.add(int(winreg.QueryValueEx(key, "AdapterLuid")[0]))
                    except (OSError, ValueError, TypeError):
                        continue
        except OSError:
            pass
        return found

    def read(self) -> dict[int, int]:
        ctypes, size, count = self.ctypes, self.ctypes.c_ulong(0), self.ctypes.c_ulong(0)
        if self.pdh.PdhCollectQueryData(self.query):
            return {}
        large = 0x400  # PDH_FMT_LARGE
        self.pdh.PdhGetFormattedCounterArrayW(self.counter, large, ctypes.byref(size), ctypes.byref(count), None)
        if not size.value:
            return {}
        buffer = ctypes.create_string_buffer(size.value)
        if self.pdh.PdhGetFormattedCounterArrayW(self.counter, large, ctypes.byref(size), ctypes.byref(count), buffer):
            return {}
        rows = []
        for item in ctypes.cast(buffer, ctypes.POINTER(self.Item))[: count.value]:
            match = INSTANCE.match(item.name or "")
            if match and item.value.status in (0, 1):
                rows.append((int(match[1]), int(match[2], 16) << 32 | int(match[3], 16), item.value.value))
        known = self.cards & {card for _, card, _ in rows}
        out: dict[int, int] = {}
        for pid, card, used in rows:
            if not known or card in known:
                out[pid] = out.get(pid, 0) + used
        return out


def _nvidia_read() -> dict[int, int]:
    out: dict[int, int] = {}
    pynvml.nvmlInit()
    for i in range(pynvml.nvmlDeviceGetCount()):
        card = pynvml.nvmlDeviceGetHandleByIndex(i)
        for ask in (pynvml.nvmlDeviceGetComputeRunningProcesses, pynvml.nvmlDeviceGetGraphicsRunningProcesses):
            for p in ask(card):
                if p.usedGpuMemory:
                    out[p.pid] = max(out.get(p.pid, 0), p.usedGpuMemory)
    return out


def _running() -> list[tuple[int, int, str]]:
    """(number, parent, name) of every process. psutil would ask Windows for each parent on its own, which takes seconds."""
    if sys.platform != "win32":
        return [
            (p.info["pid"], p.info["ppid"] or 0, p.info["name"] or "")
            for p in psutil.process_iter(["pid", "ppid", "name"])
        ]
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("usage", wintypes.DWORD),
            ("pid", wintypes.DWORD),
            ("heap", ctypes.c_size_t),
            ("module", wintypes.DWORD),
            ("threads", wintypes.DWORD),
            ("parent", wintypes.DWORD),
            ("priority", ctypes.c_long),
            ("flags", wintypes.DWORD),
            ("name", ctypes.c_wchar * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if snapshot in (None, wintypes.HANDLE(-1).value):
        return []
    try:
        entry, found = Entry(size=ctypes.sizeof(Entry)), []
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found.append((entry.pid, entry.parent, entry.name))
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        return found
    finally:
        kernel.CloseHandle(snapshot)


def _path_and_start(pid: int) -> tuple[str, float]:
    """Empty and 0 for what belongs to Windows itself or has ended."""
    if sys.platform != "win32":
        try:
            p = psutil.Process(pid)
            return p.exe() or "", p.create_time()
        except (psutil.Error, OSError):
            return "", 0.0
    import ctypes
    from ctypes import wintypes

    # psutil has other ways to find a path when this one is refused, and those take seconds for all programs together.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype, kernel.OpenProcess.argtypes = (
        wintypes.HANDLE,
        [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD],
    )
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return "", 0.0
    try:
        path, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        found = path.value if kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)) else ""
        times = [wintypes.FILETIME() for _ in range(4)]
        started = kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times))
        return found, ((times[0].dwHighDateTime << 32) + times[0].dwLowDateTime) / 1e7 if started else 0.0
    finally:
        kernel.CloseHandle(handle)


class Reader:
    """Makes the tables. Use it from one thread at a time."""

    def __init__(self) -> None:
        self._read: Any = None
        self._known: dict[
            tuple[int, int, str], tuple[str, float]
        ] = {}  # Path and start. Asking for them is the slow part.

    def _memory(self) -> dict[int, int] | None:
        try:
            if self._read is None:
                self._read = _WindowsCounters().read if sys.platform == "win32" else _nvidia_read
            return self._read()
        except (OSError, AttributeError, pynvml.NVMLError):
            self._read = lambda: None
            return None

    def table(self) -> Table:
        memory, found, known = self._memory(), [], {}
        for key in _running():
            pid, parent, name = key
            known[key] = self._known.get(key) or _path_and_start(pid)
            path, started = known[key]
            found.append(Process(pid, parent, name, path, None if memory is None else memory.get(pid, 0), started))
        self._known = known
        return Table(found)


class Table:
    """All processes at one moment."""

    def __init__(self, processes: Iterable[Process]):
        self.by_id = {p.pid: p for p in processes}
        self.children: dict[int, list[Process]] = {}
        for p in self.by_id.values():
            parent = self.by_id.get(p.parent)
            if (
                parent and parent.pid != p.pid and parent.started <= p.started
            ):  # Windows gives old numbers to new programs.
                self.children.setdefault(parent.pid, []).append(p)

    def with_children(self, first: Iterable[Process]) -> list[Process]:
        found, left = {}, list(first)
        while left:
            p = left.pop()
            if p.pid not in found:
                found[p.pid] = p
                left += self.children.get(p.pid, [])
        return list(found.values())

    def find(self, *, folder: str = "", names: Iterable[str] = (), port: int | None = None) -> list[Process]:
        """Programs that were started from a folder, have one of these names, or answer at a port of this computer. With all they started."""
        first, wanted = [], {n.lower() for n in names}
        inside = (
            os.path.join(os.path.normcase(os.path.abspath(folder.strip().strip('"'))), "")
            if folder.strip().strip('"')
            else None
        )
        for p in self.by_id.values():
            if p.name.lower() in wanted or (inside and p.path and os.path.normcase(p.path).startswith(inside)):
                first.append(p)
        if port:
            try:
                pids = {
                    c.pid
                    for c in psutil.net_connections("tcp")
                    if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == port
                }
            except (psutil.Error, OSError):
                pids = set()
            first += [self.by_id[pid] for pid in pids if pid in self.by_id]
        return self.with_children(first)


def grouped(table: Table, programs: list[Program]) -> list[dict[str, Any]]:
    """The given programs, then what else uses graphics memory. A process counts for the first program that has it."""
    taken: set[int] = set()
    shown = []
    for program in programs:
        mine = [p for p in program.processes if p.pid not in taken]
        taken |= {p.pid for p in mine}
        shown.append({**Program(program.name, mine).shown(), "known": True})
    rest: dict[str, list[Process]] = {}
    for p in table.by_id.values():
        if p.pid not in taken and p.vram:
            rest.setdefault(p.name, []).append(p)
    big = {name: found for name, found in rest.items() if sum(p.vram or 0 for p in found) >= OTHERS_FROM}
    shown += sorted(
        (
            {**Program(re.sub(r"\.exe$", "", name, flags=re.I), found).shown(), "known": False}
            for name, found in big.items()
        ),
        key=lambda p: -p["vram"],
    )
    small = [p for name, found in rest.items() if name not in big for p in found]
    if small:
        shown.append({**Program("Smaller programs", small).shown(), "known": False})
    return shown
