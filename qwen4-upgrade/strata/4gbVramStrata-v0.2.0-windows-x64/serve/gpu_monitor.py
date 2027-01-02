"""Read-only NVIDIA telemetry. Never adjust device settings."""
import os
import threading
from pathlib import Path
import subprocess
import time

def sample():
    tool = Path(os.environ.get("SystemRoot","C:/Windows"))/"System32/nvidia-smi.exe"
    try:
        line = subprocess.check_output([str(tool),"--id=0",
            "--query-gpu=temperature.gpu,memory.used,memory.total",
            "--format=csv,noheader,nounits"], timeout=2, creationflags=subprocess.CREATE_NO_WINDOW,
            stderr=subprocess.DEVNULL, text=True)
        temp, used, total = map(int, line.strip().split(","))
        if not 0 < temp < 130 or not 0 <= used <= total or not total:
            return None
        return dict(celsius=temp, used_mib=used, total_mib=total)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None

def policy(values, cooling=False):
    if not values:
        return 'unknown'
    temp = values['celsius']
    free = values['total_mib'] - values['used_mib']
    if temp >= 82 or free < 128 or (cooling and (temp > 76 or free < 256)):
        return 'cooling'
    return 'light' if temp >= 75 or free < 400 else 'normal'

class Monitor:
    def __init__(self):
        self.stopped = threading.Event()
        self.last = None
        self.at = 0
        self._recent = None
        self.thread = threading.Thread(target=self.poll,daemon=True,name="gpu-sampler")

    def poll(self):
        while not self.stopped.is_set():
            started = time.monotonic()
            values = sample()
            # Publish the timestamp and values together. The UI can keep its
            # older reading on failure, but placement must get a fresh one.
            self._recent = (started, values) if values else None
            if values:
                self.last = dict(values, mode=policy(values, (self.last or {}).get("mode")=="cooling"))
                self.at = time.monotonic()
            self.stopped.wait(3 if values else 12)

    def snapshot(self):
        return self.last if time.monotonic()-self.at < 9 else None

    def recent(self, since=0.0):
        """Return a GPU reading begun after the previous model exited."""
        reading = self._recent
        if reading is None or self.stopped.is_set():
            return None
        started, values = reading
        if started < since or time.monotonic() - started >= 3:
            return None
        return values.copy()

    def close(self):
        self.stopped.set()
        self.thread.join(3)
