import math
import os
import struct
import subprocess
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def chunk(tag, data):
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data))
    )


def frame(folder, camera):
    w, h, s = [int(camera[k]) for k in ("width", "height", "samples")]
    if not (
        64 <= w <= 4096
        and 64 <= h <= 4096
        and w * h <= 8500000
        and s in (4, 8, 16, 32, 64)
    ):
        raise ValueError("size")

    def vec(k):
        x, y, z = map(float, camera[k])
        if not all(math.isfinite(v) and abs(v) < 1e6 for v in [x, y, z]):
            raise ValueError("position")
        return [x, -z, y]

    fov, day, art = [float(camera[k]) for k in ("fov", "day", "lamps")]
    if not (10 <= fov <= 120 and 0 <= day <= 4 and 0 <= art <= 4):
        raise ValueError("light")
    args = [
        w,
        h,
        s,
        *vec("eye"),
        *vec("forward"),
        *vec("right"),
        fov,
        "image.ppm",
        day,
        art,
    ]
    subprocess.run(
        [str(ROOT / ("trace.exe" if os.name == "nt" else "trace")), *map(str, args)],
        cwd=folder,
        check=True,
        timeout=1200,
    )
    raw = (folder / "image.ppm").read_bytes().split(b"\n", 3)[3]
    if len(raw) != 3 * w * h:
        raise ValueError("truncated image")
    pixels = b"".join(b"\0" + raw[i : i + 3 * w] for i in range(0, len(raw), 3 * w))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels, 3))
        + chunk(b"IEND", b"")
    )
