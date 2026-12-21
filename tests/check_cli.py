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
        for name in (
            "studio.py",
            "studio_cli.py",
            "form_progress.py",
            "form_memory.py",
            "convert.py",
            "start.py",
            "mesh.py",
        ):
            ast.parse(z.read("FORM/" + name))
        names = z.namelist()
        if win:
            assert "FORM/Install-AI.cmd" in names and "FORM/get-blender.cmd" in names
        rbz = path.with_suffix(".rbz")
        assert z.read("FORM/" + rbz.name) == rbz.read_bytes()
        with ZipFile(rbz) as ext:
            assert ext.testzip() is None
            for icon in ("camera16.png", "camera32.png"):
                assert ext.read("form_studio/" + icon).startswith(b"\x89PNG")
            for name in (
                "ai-files.json",
                "ai_worker.py",
                "photo_worker.py",
                "preservation.py",
                "surfaces/diff.jpg",
                "surfaces/nor_gl.jpg",
                "surfaces/rough.jpg",
                "ai_check.py",
                "setup_ai.py",
                "studio_cli.py",
                "form_progress.py",
                "form_memory.py",
                "start.py",
            ):
                assert ext.read("form_studio/" + name) == z.read("FORM/" + name)
            assert not any(
                n.endswith((".skp", ".safetensors", ".env", ".raw", ".glb"))
                for n in ext.namelist()
            )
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
