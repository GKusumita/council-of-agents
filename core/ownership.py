"""Cross-process owner lock: Windows named mutex, flock on POSIX test hosts."""
import hashlib
import os
from core.runtime_paths import CouncilError

class RuntimeOwner:
    def __init__(self, root):
        self.root, self.handle = root, None

    def acquire(self):
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            self.kernel.CreateMutexW.restype = wintypes.HANDLE
            self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            self.kernel.ReleaseMutex.argtypes = [wintypes.HANDLE]
            self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            name = "Local\\CouncilOfAgents-" + hashlib.sha256(str(self.root).lower().encode()).hexdigest()
            self.handle = self.kernel.CreateMutexW(None, False, name)
            if not self.handle:
                raise CouncilError("Cannot create runtime mutex")
            status = self.kernel.WaitForSingleObject(self.handle, 0)
            if status not in (0, 0x80):
                self.kernel.CloseHandle(self.handle)
                self.handle = None
                raise CouncilError("Another runtime owns this workspace")
        else:
            import fcntl
            self.handle = open(self.root/"owner.lock", "a")
            try:
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                self.handle.close(); self.handle = None
                raise CouncilError("Another runtime owns this workspace") from None
        return self

    def close(self):
        if self.handle is not None:
            if os.name == "nt":
                self.kernel.ReleaseMutex(self.handle)
                self.kernel.CloseHandle(self.handle)
            else:
                self.handle.close()
            self.handle = None
