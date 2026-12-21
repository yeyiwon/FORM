"""Offline archive checks. These checks do not replace Windows or Mac runtime tests."""

import ast
from pathlib import Path
from zipfile import ZipFile
import struct
import sys
import stat


def verify(path):
    with ZipFile(path) as z:
        assert z.testzip() is None
        win = "FORM/form.cmd" in z.namelist()
        if not win:
            assert z.getinfo("FORM/form.command").external_attr >> 16 & stat.S_IXUSR
        assert z.read("FORM/View.html").startswith(b"<!doctype html>")
        for name in ("studio.py", "studio_cli.py", "convert.py", "start.py", "mesh.py"):
            ast.parse(z.read("FORM/" + name))
        names = z.namelist()
        assert not any(
            n.endswith((".skp", ".glb", ".raw", ".pyc", ".env")) for n in names
        )
        count = 0
        for n in names:
            assert n.startswith("FORM/") and ".." not in Path(n).parts
            if not n.endswith((".pyd", ".so", ".dylib", ".dll")):
                continue
            data = z.read(n)
            if win:
                offset = struct.unpack_from("<I", data, 60)[0]
                assert data[offset : offset + 6] == b"PE\x00\x00\x64\x86", n
                assert not n.endswith((".dylib", ".so"))
            else:
                assert not n.endswith((".pyd", ".dll"))
                assert data[:8] == bytes.fromhex("cffaedfe0c000001") or data[
                    :4
                ] == bytes.fromhex("cafebabe"), n
            count += 1
        for dep in (
            "PIL",
            "shapely",
            "openskp",
            "mapbox_earcut",
            "defusedxml",
            "trimesh",
        ):
            assert "FORM/vendor/" + dep + "/__init__.py" in names
        assert count >= 4
        print("PASS", path.name, "native modules", count)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        verify(Path(path))
