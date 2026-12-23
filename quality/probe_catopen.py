"""Benign local regression for glibc's catalog lookup, using only two valid catalogs.

Run inside a disposable Linux container with a private temporary directory.
No malformed catalogs, command execution or external paths are involved.
"""

import ctypes
import json
import os
import struct
from pathlib import Path
from tempfile import TemporaryDirectory


def probe():
    # One well-formed catalog entry (set 1, message 1), in both byte orders.
    header = struct.pack("<III", 0x960408DE, 1, 1)
    entries = struct.pack("<III", 2, 1, 0) + struct.pack(">III", 2, 1, 0)
    libc = ctypes.CDLL(None)
    libc.catopen.argtypes = [ctypes.c_char_p, ctypes.c_int]
    libc.catopen.restype = ctypes.c_void_p
    libc.catgets.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_char_p]
    libc.catgets.restype = ctypes.c_char_p
    libc.catclose.argtypes = [ctypes.c_void_p]

    with TemporaryDirectory() as folder:
        root = Path(folder)
        for directory, message in (("trusted/C", b"trusted"), ("outside", b"outside")):
            path = root / directory
            path.mkdir(parents=True)
            (path / "probe.cat").write_bytes(header + entries + message + b"\x00")
        os.environ["NLSPATH"] = str(root / "trusted" / "%L" / "%N")

        def lookup(locale):
            os.environ["LANG"] = locale
            catalog = libc.catopen(b"probe.cat", 0)
            if catalog == ctypes.c_void_p(-1).value:
                return "unavailable"
            try:
                return libc.catgets(catalog, 1, 1, b"missing").decode()
            finally:
                libc.catclose(catalog)

        normal = lookup("C")
        traversal = lookup("../outside")
        if normal != "trusted" or traversal not in ("trusted", "outside"):
            raise RuntimeError("Unexpected catalog fixture behavior")
        return {"control": normal, "traversal": traversal, "path_traversal_blocked": traversal == "trusted"}


if __name__ == "__main__":
    print(json.dumps(probe()))
