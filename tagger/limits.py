"""Limits for the worker process, so a model can never take over the computer (two
unlimited test runs froze a desktop computer completely).

- Threads: half the computer's logical processors, at most 8 (the libraries are told
  through their environment variables; ONNX Runtime also through its session options).
- Priority: below normal, so the desktop and other programs stay responsive.
- Processors (Windows): one logical processor per physical core, fastest cores first, as many
  as there are threads. Otherwise Windows puts a below-normal process's threads on the
  efficiency cores and on both halves of the same cores: 2.4 s per image instead of 1.2 s in a
  test.
- Memory: a cap (8 GB).
  - Windows: a job object, set up before the worker runs any code (it starts suspended).
    Allocations past the cap fail, and closing the job (the app ending, even by a crash)
    ends the worker.
  - Linux: RLIMIT_AS (address space, so set at twice the cap) plus the watchdog below.
  - macOS: the watchdog only (no reliable hard limit exists there).
  - Everywhere: a watchdog thread in the worker ends it if its peak memory passes the cap.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

MAX_THREADS = 8
MEMORY_CAP = 8 << 30
THREAD_VARS = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
               "NUMEXPR_NUM_THREADS", "VIPS_CONCURRENCY")
EXIT_OVER_MEMORY = 86


def thread_count(cpus: int | None = None) -> int:
    cpus = cpus if cpus is not None else (os.cpu_count() or 2)
    return max(1, min(MAX_THREADS, cpus // 2))


def pick_processors(cores: list[tuple[int, int]], threads: int) -> int:
    """cores: (efficiency class, mask of its logical processors) per physical core, in
    Windows' order; a higher class is a faster core. -> a mask with the first logical processor
    of the `threads` fastest cores, or 0 (no restriction) when there aren't enough cores."""
    usable = [(eff, mask) for eff, mask in cores if mask]
    if threads < 1 or len(usable) < threads:
        return 0
    order = sorted(range(len(usable)), key=lambda i: (-usable[i][0], i))
    chosen = 0
    for i in order[:threads]:
        mask = usable[i][1]
        chosen |= mask & -mask  # its lowest logical processor
    return chosen


def worker_env(threads: int, base=None) -> dict:
    env = dict(os.environ if base is None else base)
    for var in THREAD_VARS:
        env[var] = str(threads)
    env["MBU_TAGGER_THREADS"] = str(threads)
    return env


# ---------------------------------------------------------------------- Windows
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")

    _JobObjectExtendedLimitInformation = 9
    _LIMIT_AFFINITY = 0x10
    _LIMIT_PRIORITY_CLASS = 0x20
    _LIMIT_PROCESS_MEMORY = 0x100
    _LIMIT_JOB_MEMORY = 0x200
    _LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    BELOW_NORMAL_PRIORITY_CLASS = 0x4000
    CREATE_SUSPENDED = 0x4
    CREATE_NO_WINDOW = 0x08000000
    _PROCESS_SET_QUOTA = 0x0100
    _PROCESS_TERMINATE = 0x0001
    _PROCESS_SUSPEND_RESUME = 0x0800

    class _IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class _Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", _IO),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                             wintypes.DWORD]
    _k32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                               wintypes.DWORD, ctypes.c_void_p]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.GetLogicalProcessorInformationEx.argtypes = [ctypes.c_int, ctypes.c_void_p,
                                                      ctypes.POINTER(wintypes.DWORD)]
    _k32.GetCurrentProcess.restype = wintypes.HANDLE
    _k32.GetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t),
                                            ctypes.POINTER(ctypes.c_size_t)]
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]

    def cores() -> list[tuple[int, int]]:
        """(efficiency class, mask) of each physical core in processor group 0 that this
        process may use; [] if Windows can't say."""
        size = wintypes.DWORD(0)
        _k32.GetLogicalProcessorInformationEx(0, None, ctypes.byref(size))  # 0: cores
        if not size.value:
            return []
        buf = ctypes.create_string_buffer(size.value)
        if not _k32.GetLogicalProcessorInformationEx(0, buf, ctypes.byref(size)):
            return []
        allowed, system = ctypes.c_size_t(), ctypes.c_size_t()
        if not _k32.GetProcessAffinityMask(_k32.GetCurrentProcess(), ctypes.byref(allowed),
                                           ctypes.byref(system)):
            return []
        raw, out, offset = buf.raw, [], 0
        while offset + 8 <= size.value:
            entry_size = int.from_bytes(raw[offset + 4:offset + 8], "little")
            if entry_size <= 0:
                break
            # PROCESSOR_RELATIONSHIP: Flags, EfficiencyClass, 20 reserved, GroupCount, then
            # GROUP_AFFINITY {Mask (pointer-sized), Group} at offset 32 of the entry.
            efficiency = raw[offset + 9]
            mask = int.from_bytes(raw[offset + 32:offset + 32 + ctypes.sizeof(ctypes.c_size_t)],
                                  "little")
            group = int.from_bytes(raw[offset + 32 + ctypes.sizeof(ctypes.c_size_t):
                                       offset + 34 + ctypes.sizeof(ctypes.c_size_t)], "little")
            if group == 0:
                out.append((efficiency, mask & allowed.value))
            offset += entry_size
        return out

    def _check(ok) -> None:
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    class Job:
        """A job object with a memory cap and below-normal priority, that ends everything in
        it when closed."""

        def __init__(self, memory_cap: int = MEMORY_CAP, affinity: int = 0):
            self.handle = _k32.CreateJobObjectW(None, None)
            _check(self.handle)
            info = _Extended()
            b = info.BasicLimitInformation
            b.LimitFlags = (_LIMIT_JOB_MEMORY | _LIMIT_PROCESS_MEMORY | _LIMIT_KILL_ON_JOB_CLOSE
                            | _LIMIT_PRIORITY_CLASS | (_LIMIT_AFFINITY if affinity else 0))
            b.PriorityClass = BELOW_NORMAL_PRIORITY_CLASS
            b.Affinity = affinity
            info.ProcessMemoryLimit = info.JobMemoryLimit = memory_cap
            _check(_k32.SetInformationJobObject(self.handle, _JobObjectExtendedLimitInformation,
                                                ctypes.byref(info), ctypes.sizeof(info)))

        def peak_memory(self) -> int:
            info = _Extended()
            _check(_k32.QueryInformationJobObject(self.handle,
                                                  _JobObjectExtendedLimitInformation,
                                                  ctypes.byref(info), ctypes.sizeof(info), None))
            return info.PeakJobMemoryUsed

        def close(self) -> None:
            if self.handle:
                _k32.CloseHandle(self.handle)  # ends anything still in the job
                self.handle = None

    def spawn(cmd: list[str], env: dict, memory_cap: int = MEMORY_CAP,
              threads: int | None = None):
        """Start cmd suspended, put it in a new job, then let it run. -> (Popen, Job).
        With threads, the job keeps it on that many cores (pick_processors)."""
        affinity = pick_processors(cores(), threads) if threads else 0
        job = Job(memory_cap, affinity)
        proc = subprocess.Popen(cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL,
                                creationflags=CREATE_SUSPENDED | CREATE_NO_WINDOW
                                | BELOW_NORMAL_PRIORITY_CLASS)
        handle = None
        try:
            handle = _k32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE
                                      | _PROCESS_SUSPEND_RESUME, False, proc.pid)
            _check(handle)
            _check(_k32.AssignProcessToJobObject(job.handle, handle))
            if _ntdll.NtResumeProcess(handle) != 0:
                raise OSError("couldn't resume the worker")
        except BaseException:
            proc.kill()
            proc.wait()
            job.close()
            raise
        finally:
            if handle:
                _k32.CloseHandle(handle)
        return proc, job

    def limit_self(memory_cap: int = MEMORY_CAP) -> None:
        """Nothing to do: the job object already applies."""

    class _MemoryCounters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t)]

    _psapi = ctypes.WinDLL("psapi")
    _psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]

    def _win_peak_memory() -> int:
        """Peak committed memory (what the job object's cap counts)."""
        pmc = _MemoryCounters()
        pmc.cb = ctypes.sizeof(pmc)
        if _psapi.GetProcessMemoryInfo(_k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return pmc.PeakPagefileUsage
        return 0

else:
    class Job:  # nothing to hold outside Windows
        def peak_memory(self) -> int:
            return 0

        def close(self) -> None:
            pass

    def spawn(cmd: list[str], env: dict, memory_cap: int = MEMORY_CAP,
              threads: int | None = None):
        proc = subprocess.Popen(cmd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, start_new_session=False)
        return proc, Job()

    def limit_self(memory_cap: int = MEMORY_CAP) -> None:
        """Called first thing in the worker, before any library is imported."""
        # Low priority (niceness 10, or lower already). setpriority rather than os.nice: on
        # macOS, nice() reports success as 0, not the new value, so its answer misleads.
        try:
            current = os.getpriority(os.PRIO_PROCESS, 0)
            os.setpriority(os.PRIO_PROCESS, 0, max(current, 10))
        except OSError:
            pass
        if sys.platform.startswith("linux"):
            import resource
            cap = 2 * memory_cap
            _soft, hard = resource.getrlimit(resource.RLIMIT_AS)
            if hard == resource.RLIM_INFINITY or hard > cap:
                resource.setrlimit(resource.RLIMIT_AS, (cap, cap))


def peak_rss() -> int:
    """This process's peak memory in bytes (0 if unknown)."""
    if sys.platform == "win32":
        return _win_peak_memory()
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024  # bytes on macOS, KB on Linux


def start_watchdog(memory_cap: int = MEMORY_CAP, interval: float = 0.25) -> threading.Thread:
    """End this process at once if its peak memory passes the cap."""
    def watch():
        while True:
            if peak_rss() > memory_cap:
                os._exit(EXIT_OVER_MEMORY)
            time.sleep(interval)

    t = threading.Thread(target=watch, daemon=True, name="memory-watchdog")
    t.start()
    return t
