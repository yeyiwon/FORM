"""Build FORM in a dedicated virtual environment, from the repository root."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def run(*args):
    subprocess.run(args, check=True)


win = os.name == "nt"
exe = "trace.exe" if win else "trace"
run(shutil.which("npm.cmd" if win else "npm"), "run", "build")
if win:
    run(
        "cl.exe",
        "/nologo",
        "/std:c++17",
        "/O2",
        "/EHsc",
        "/MT",
        "/D_CRT_SECURE_NO_WARNINGS",
        "trace.cpp",
        "/Fe:trace.exe",
    )
else:
    run("c++", "-std=c++17", "-O3", "-pthread", "trace.cpp", "-o", exe)
if "--source" not in sys.argv:
    run(
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--noconfirm",
        "--name",
        "FORM",
        "--add-data",
        "View.html:.",
        "--add-data",
        "studio.py:.",
        "--add-data","ai_worker.py:.",
        "--add-binary",
        exe + ":.",
        "--collect-all",
        "openskp",
        "--hidden-import",
        "mapbox_earcut",
        "--copy-metadata",
        "trimesh",
        "--copy-metadata",
        "openskp",
        "start.py",
    )
    shutil.copy("Three-LICENSE.txt", "dist/FORM")
    import importlib.metadata as metadata
    import sysconfig

    notices = Path("dist/FORM/notices")
    notices.mkdir(exist_ok=True)
    for name in (
        "openskp",
        "numpy",
        "shapely",
        "mapbox-earcut",
        "defusedxml",
        "trimesh",
        "Pillow",
        "pyinstaller",
    ):
        dist = metadata.distribution(name)
        for item in dist.files or []:
            if "LICENSE" in item.name.upper() or "COPYING" in item.name.upper():
                shutil.copy(dist.locate_file(item), notices / (name + "-" + item.name))
    python_license = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    if python_license.exists():
        shutil.copy(python_license, notices / "Python-LICENSE.txt")
    shutil.copy("fflate-LICENSE.txt", "dist/FORM")
