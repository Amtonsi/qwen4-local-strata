"""Keep the bridge available while releasing idle llama.cpp model memory."""
import ctypes as c
from ctypes import wintypes as w
import logging
import os
import subprocess
import threading
import time

LOG = logging.getLogger(__name__)
IDLE_SECONDS = 600
VMWARE_SECONDS = 60
POLL_SECONDS = 5
VM_WORKERS = frozenset(("vmware-vmx.exe", "vmware-vmx-debug.exe", "vmware-vmx-stats.exe"))


class _ProcessEntry(c.Structure):
    # PROCESSENTRY32W, tlhelp32.h. Read the executable name only.
    _fields_ = [
        ("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("pid", w.DWORD),
        ("defaultHeap", c.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
        ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
        ("name", w.WCHAR * 260),
    ]


def vmware_running():
    """True for a VM worker, not just the VMware Workstation window."""
    if os.name != "nt":
        return False
    kernel = c.WinDLL("kernel32", use_last_error=True)
    snapshot = kernel.CreateToolhelp32Snapshot
    snapshot.argtypes, snapshot.restype = [w.DWORD, w.DWORD], w.HANDLE
    first, following = kernel.Process32FirstW, kernel.Process32NextW
    for fn in (first, following):
        fn.argtypes, fn.restype = [w.HANDLE, c.POINTER(_ProcessEntry)], w.BOOL
    close = kernel.CloseHandle
    close.argtypes, close.restype = [w.HANDLE], w.BOOL
    handle = snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        entry = _ProcessEntry()
        entry.dwSize = c.sizeof(entry)
        ok = first(handle, c.byref(entry))
        while ok:
            if entry.name.casefold() in VM_WORKERS:
                return True
            ok = following(handle, c.byref(entry))
        error = c.get_last_error()
        if error != 18:  # ERROR_NO_MORE_FILES
            raise c.WinError(error)
        return False
    finally:
        close(handle)


class MemoryPolicy:
    """Only completed loads and actual inference requests reset the idle clock."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.last_use = None
        self.last_unload = None
        self.vmware = False
        self.stopped = threading.Event()

    def touch(self):
        self.last_use = self.clock()

    def released(self, reason):
        self.last_unload = reason
        self.last_use = None

    def snapshot(self):
        since = self.last_use
        return dict(vmware=self.vmware, last_unload=self.last_unload,
                    timeout_seconds=VMWARE_SECONDS if self.vmware else IDLE_SECONDS,
                    idle_seconds=max(0, int(self.clock() - since)) if since is not None else 0)

    def refresh(self):
        try:
            self.vmware = vmware_running()
        except OSError:
            # Keep the last known state. A snapshot error must not disable idle unload.
            pass

    def poll(self, engine):
        while not self.stopped.wait(POLL_SECONDS):
            self.refresh()
            try:
                engine.release_if_idle()
            except (OSError, subprocess.SubprocessError, RuntimeError) as error:
                LOG.warning("Idle unload deferred (%s)", type(error).__name__)

    def start(self, engine):
        self.refresh()  # /health must report the VM state before the supervisor warms up.
        self.worker = threading.Thread(target=self.poll, args=(engine,), daemon=True,
                                       name="strata-idle-memory")
        self.worker.start()

    def close(self):
        self.stopped.set()
        self.worker.join()
