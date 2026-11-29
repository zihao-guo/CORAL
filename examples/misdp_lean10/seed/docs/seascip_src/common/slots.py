"""flock-based CPU slot pool shared across processes."""
from __future__ import annotations

import fcntl
import os
import time

DEFAULT_CORES = list(range(16, 76))
DEFAULT_SLOT_DIR = "/dev/shm/seascip_slots"


class Slot:
    """Context manager: acquires one slot; `.core` is the pinned core id."""

    def __init__(self, slot_dir: str = DEFAULT_SLOT_DIR, cores=None, poll: float = 0.5, timeout: float | None = None,
                 deadline: float | None = None):
        self.slot_dir = slot_dir
        self.cores = list(cores) if cores is not None else list(DEFAULT_CORES)
        self.poll = poll
        self.timeout = timeout
        self.deadline = deadline
        self.core: int | None = None
        self._fd: int | None = None

    def acquire(self) -> int:
        os.makedirs(self.slot_dir, exist_ok=True)
        t0 = time.time()
        while True:
            self._check_deadline()                      # expiry BEFORE trying any core
            for core in self.cores:
                fd = os.open(os.path.join(self.slot_dir, f"slot_cpu{core}.lock"), os.O_RDWR | os.O_CREAT, 0o666)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    os.close(fd)
                    continue
                self._fd, self.core = fd, core
                try:
                    self._check_deadline()              # ... and immediately before handing the slot out
                except TimeoutError:
                    self.release()
                    raise
                return core
            if self.timeout is not None and time.time() - t0 > self.timeout:
                raise TimeoutError("no free CPU slot")
            time.sleep(self.poll)

    def _check_deadline(self) -> None:
        if self.deadline is not None and time.time() >= self.deadline:
            raise TimeoutError("CPU slot not granted: absolute deadline reached")

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
            self._fd = None
            self.core = None

    def __enter__(self) -> int:
        return self.acquire()

    def __exit__(self, *a) -> None:
        self.release()
