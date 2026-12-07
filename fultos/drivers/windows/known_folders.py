"""Resolve user folders with the Windows shell, including redirected folders."""

import ctypes
from pathlib import Path
from uuid import UUID

DOWNLOADS = UUID("374DE290-123F-4565-9164-39C4925E467B")


def downloads() -> Path:
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(DOWNLOADS.bytes_le)
    path = ctypes.c_wchar_p()
    result = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None,
                                                       ctypes.byref(path))
    if result:
        raise OSError(f"Downloads resolution failed (0x{result & 0xFFFFFFFF:08X}).")
    try:
        if not path.value:
            raise OSError("Windows returned an empty Downloads path.")
        return Path(path.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(path)
