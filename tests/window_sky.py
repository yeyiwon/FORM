"""The visible sky must lose its flat white without changing the light it casts."""

import ast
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


def constants():
    """Average over a vertical window equals the former flat sky, per channel."""
    names = ("SKY_HORIZON", "SKY_ZENITH", "SKY_SEEN")
    value = {
        n.targets[0].id: ast.literal_eval(n.value)
        for n in ast.parse((ROOT / "studio.py").read_text()).body
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in names
    }
    e = (np.arange(200000) + 0.5) / 200000 * math.pi - math.pi / 2
    zenith = np.exp(-0.32 / np.maximum(np.sin(e), 0.001))
    share = np.average(zenith, weights=np.cos(e) ** 2)
    for h, z, flat in zip(value["SKY_HORIZON"], value["SKY_ZENITH"], (0.66, 0.82, 1)):
        assert abs(h * (1 - share) + z * share - flat) < 0.005, (h, z, flat)
    assert 0 < value["SKY_SEEN"] < 1


def room(root):
    # Floor, ceiling and back wall; the camera looks out through the open side.
    m = openskp.create()
    hidden = m.add_layer("11 천장 및 조명", hidden=True)
    with m.add_group(name="ceiling", layer=hidden) as g:
        g.add_face([(0, 0, 100), (160, 0, 100), (160, 160, 100), (0, 160, 100)])
    m.add_face([(0, 0, 0), (160, 0, 0), (160, 160, 0), (0, 160, 0)])
    m.add_face([(0, 0, 0), (160, 0, 0), (160, 0, 100), (0, 0, 100)])
    skp, glb = root / "room.skp", root / "source.glb"
    m.save(str(skp))
    subprocess.run(
        [sys.executable, "-B", ROOT / "start.py", "--convert", skp, glb],
        check=True,
        timeout=120,
    )
    bake(glb, root, studio=True)
    cam = dict(
        width=384,
        height=256,
        samples=8,
        fov=56,
        eye=[2, 1.4, -1],
        right=[1, 0, 0],
        forward=[0, 0, -1],
        day=0.85,
        lamps=0,
        ev=0,
    )
    _, report = run(root, cam, photo_ai=True)
    assert report["interior_ceiling"]
    # Eight bits are enough here: depth beyond 256 mm makes every surface nonzero.
    sky = np.asarray(Image.open(root / "surface.png").convert("RGB"))[:, :, 1] == 0
    assert sky.sum() > 2000, "The inspection pass no longer has an empty background"
    r, g, b = np.asarray(Image.open(root / "render.png"))[sky].mean(0)
    print("visible sky", [round(x) for x in (r, g, b)], flush=True)
    assert 170 < g < 225 and b - r > 5, "Visible sky is clipped, grey or dark"


if __name__ == "__main__":
    constants()
    with tempfile.TemporaryDirectory() as d, gpu_slot():
        room(Path(d))
    print("PASS visible sky below white with unchanged window light")
