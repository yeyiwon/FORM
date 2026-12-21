"""Keep photo inference and composition on the same grid across processes."""
import os
import sys


def physical_bytes():
    if os.name == "nt":
        import ctypes

        kib = ctypes.c_ulonglong()
        if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kib)):
            return kib.value * 1024
        return 0
    try:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, ValueError, OSError):
        return 0


def low_memory():
    ram = physical_bytes()
    # Unknown Windows RAM is treated conservatively, including virtual machines.
    return (0 < ram <= 20 * 1024**3 or (not ram and sys.platform == "win32")
            or os.environ.get("FORM_LOW_MEMORY") == "1")
