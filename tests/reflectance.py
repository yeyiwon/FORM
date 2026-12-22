"""Surface detail must vary a finish without darkening the colour stored in the SKP."""

import math
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
import openskp
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mesh import bake
from studio_cli import gpu_slot, run

# Four coplanar panels, one colour, one light. Only the finish differs.
FINISHES = ["plain", "ceiling", "stone", "birch"]


def test(root, grey):
    m = openskp.create()
    finishes = [m.add_material(name, (grey, grey, grey)) for name in FINISHES]
    for i, finish in enumerate(finishes):
        x = 40 * (i - 2)
        m.add_face(
            [(x, 0, 0), (x + 40, 0, 0), (x + 40, 40, 0), (x, 40, 0)],
            material=finish,
            back_material=finish,
        )
    skp, glb = root / "finishes.skp", root / "source.glb"
    m.save(str(skp))
    subprocess.run(
        [sys.executable, "-B", ROOT / "start.py", "--convert", skp, glb],
        check=True,
        timeout=120,
    )
    bake(glb, root, studio=True)
    # Straight down at the 160 x 40 inch strip, which fills the 4:1 frame.
    height = 0.508 / math.tan(math.radians(20))
    cam = dict(
        width=512,
        height=128,
        samples=32,
        fov=40,
        eye=[0, height, -0.508],
        right=[1, 0, 0],
        forward=[0, -1, 0],
        day=0.12,
        lamps=0,
    )
    run(root, cam, photo_ai=True)
    grey_image = np.asarray(Image.open(root / "render.png").convert("L"), dtype=float)
    levels = {
        name: grey_image[24:104, 128 * i + 24 : 128 * i + 104].mean()
        for i, name in enumerate(FINISHES)
    }
    print(grey, {k: round(v, 1) for k, v in levels.items()}, flush=True)
    return levels


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d, gpu_slot():
        for grey in (128, 188):
            folder = Path(d) / str(grey)
            folder.mkdir()
            levels = test(folder, grey)
            assert 40 < levels["plain"] < 215, "Test exposure is clipped"
            for name in FINISHES[1:]:
                assert abs(levels[name] - levels["plain"]) <= 8, (name, levels)
        # A white in the SKP must not render darker than a light grey.
        plain = []
        for grey in (225, 245):
            folder = Path(d) / str(grey)
            folder.mkdir()
            plain.append(test(folder, grey)["plain"])
        assert plain[0] < plain[1] < 245, ("White is darker than grey", plain)
    print("PASS surface detail keeps the source reflectance")
