"""Run from the unpacked release. No personal model or SketchUp install required."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path.cwd() / "vendor"))
import openskp
from PIL import Image

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    scene = folder / "FORM test.skp"
    model = openskp.create()
    wood = model.add_material("oak", (160, 120, 78))
    # The grazing floor can be completely locked at low resolution. Include
    # a front-facing, explicitly named material with a broad interior.
    wall = model.add_material("stone wall", (134, 135, 138))
    model.add_face(
        [(0, 0, 0), (96, 0, 0), (96, 96, 0), (0, 96, 0)],
        material=wood,
        back_material=wood,
    )
    model.add_face(
        [(0, 96, 0), (96, 96, 0), (96, 96, 80), (0, 96, 80)],
        material=wall,
        back_material=wall,
    )
    model.save(str(scene))
    before = hashlib.sha256(scene.read_bytes()).digest()
    camera = dict(
        width=512,
        height=384,
        samples=3,
        eye=[1, 2, 3],
        forward=[0, -0.4, -1],
        right=[1, 0, 0],
        day=1,
        lamps=1,
        fov=56,
    )
    pose = folder / "camera.json"
    pose.write_text(json.dumps(camera))
    out = folder / "output"
    # Each launcher discovers Blender in the same locations as the desktop user.
    launcher = (
        ["cmd.exe", "/d", "/c", "form.cmd"]
        if sys.platform == "win32"
        else ["./form.command"]
    )
    subprocess.run(
        [
            *launcher,
            "render",
            str(scene),
            "--camera",
            str(pose),
            "--photo-ai" if "--photo-ai" in sys.argv else "--ai",
            "--prompt",
            "natural oak",
            "-o",
            str(out),
        ],
        check=True,
        timeout=1200,
    )
    assert before == hashlib.sha256(scene.read_bytes()).digest()
    assert json.loads((out / "camera.json").read_text()) == camera
    report = json.loads((out / "report.json").read_text())
    assert report["locked_pixels"] < 512 * 384, "No eligible surface in fixture"
    assert "SDXL" in report["ai"], report["ai"]
    if "--photo-ai" in sys.argv or "--ai" in sys.argv:
        assert report["tiles"] == 1 and report["changed_locked_pixels"] == 0
        assert report["changed_pixels"] > 0
        assert (out / "before.png").exists() and (out / "tiles.json").exists()
        print("PASS high-resolution pipeline smoke test", report["changed_pixels"])
    assert "natural oak" in (out / "prompt.txt").read_text(encoding="utf-8")
    with Image.open(out / "render.png") as im:
        assert im.size == (512, 384) and len(im.convert("L").getcolors()) > 5
    print(
        "PASS SKP to Cycles to local SDXL to PNG with original camera and unchanged input"
    )
