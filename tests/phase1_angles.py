"""Synthetic camera regression, not evidence of original SketchUp views."""

import json
import math
from pathlib import Path
import sys
import tempfile
import subprocess

import openskp
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mesh import bake
from studio_cli import run, gpu_slot


def test(root):
    # One existing rectangular light and a neutral back wall. No external assets.
    m = openskp.create()
    light = m.add_material("light panel", (240, 240, 240))
    m.add_face(
        [(-48, 0, 90), (48, 0, 90), (48, 70, 90), (-48, 70, 90)],
        material=light,
        back_material=light,
    )
    m.add_face([(-96, 70, 0), (96, 70, 0), (96, 70, 100), (-96, 70, 100)])
    m.add_face([(-96, -96, 0), (96, -96, 0), (96, 96, 0), (-96, 96, 0)])
    skp = root / "합성 검증.skp"
    m.save(str(skp))
    glb = root / "source.glb"
    subprocess.run(
        [sys.executable, "-B", ROOT / "start.py", "--convert", skp, glb],
        check=True,
        timeout=120,
    )
    for fov, pitch in [(62, -36.2), (72.55, 2.7)]:
        folder = root / str(fov)
        folder.mkdir()
        bake(glb, folder, studio=True)
        radians = math.radians(pitch)
        cam = dict(
            width=384,
            height=256,
            samples=3,
            fov=fov,
            eye=[0, 1.4, 1.5],
            day=0.85,
            lamps=0.82,
            right=[1, 0, 0],
            forward=[0, math.sin(radians), -math.cos(radians)],
        )
        _, report = run(folder, cam, photo_ai=True)
        assert not report["interior_ceiling"]
        assert report["panels"] and not report["panel_optics"]["material_slots"]
        assert Image.open(folder / "render.png").size == (384, 256)
        actual = report["calibration"]
        assert (
            abs(actual["projection"][1][1] - 1 / math.tan(math.radians(fov) / 2)) < 1e-5
        )
        assert abs(math.degrees(math.asin(-actual["world"][2][2])) - pitch) < 1e-4
        assert json.loads((folder / "camera.json").read_text()) == cam
        print("PASS synthetic vertical FOV and pitch; no interior filter", fov, pitch)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d, gpu_slot():
        test(Path(d))
