"""Exercise direct Hide, off tags, nested placements and loose faces with real SKPs."""

from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

import numpy as np
import openskp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mesh import bake, under_ceiling


def check(factory):
    m = factory()
    off = m.add_layer("Off", hidden=True)
    on = m.add_layer("Visible ceiling")
    ceiling = m.add_layer("11 천장 및 조명", hidden=True)
    other = m.add_layer("11 천장 대안", hidden=True)

    def face(height):
        return [(0, 0, height), (10, 0, height), (10, 10, height), (0, 10, height)]

    with m.add_component_definition("Shelf") as shelf:
        shelf.add_face(face(5))
    with m.add_group(name="hidden-parent", layer=off) as parent:
        parent.add_instance(shelf, name="nested", translation=(0, 0, 135))
    # Visible ceiling step: names must never decide visibility.
    with m.add_group(name="천장 단차", layer=on) as step:
        step.add_face(face(30))
    with m.add_group(name="ceiling", layer=ceiling) as panel:
        panel.add_face(face(120))
        panel.add_face(face(125), hidden=True)
        panel.add_instance(shelf, name="off-copy", layer=off)
    with m.add_group(name="alternative", layer=other) as alt:
        alt.add_face(face(130))
    m.add_face(face(0))
    m.add_face(face(80), layer=off)
    m.add_face(face(90), hidden=True)
    m.add_instance(shelf, name="visible", translation=(0, 0, 15))
    m.add_instance(shelf, name="hidden", hidden=True, translation=(0, 0, 95))
    m.add_instance(shelf, name="off-copy", layer=off, translation=(0, 0, 115))
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        src = out / "model.skp"
        m.save(str(src))
        before = hashlib.sha256(src.read_bytes()).digest()
        glb = out / "scene.glb"
        subprocess.run(
            [sys.executable, "-B", ROOT / "convert.py", src, glb], check=True
        )
        assert before == hashlib.sha256(src.read_bytes()).digest()
        raw = glb.read_bytes()
        doc = json.loads(raw[20 : 20 + int.from_bytes(raw[12:16], "little")])
        names = {n["name"] for n in doc["nodes"]}
        assert not names.intersection(
            {"hidden", "off-copy", "hidden-parent", "nested", "alternative"}
        ), names
        bake(glb, out, studio=True)
        rows = np.fromfile(out / "tri2", "<f4").reshape(-1, 16)
        heights = np.unique(np.round(rows[:, :9].reshape(-1, 3)[:, 2] / 0.0254, 2))
        assert np.array_equal(heights, [0, 20, 30]), (heights, names)
        roof = np.fromfile(out / "ceiling.tri", "<f4").reshape(-1, 16)
        assert np.allclose(roof[:, 2:9:3], 120 * .0254) and len(roof)
        assert under_ceiling(out, {"eye": [0.12, 1.5, -0.12]})
        assert not under_ceiling(out, {"eye": [0.12, 4, -0.12]})
        assert not under_ceiling(out, {"eye": [0.12, 1.5, 0.4]})
        print(
            "PASS", factory.__name__, "viewer, interior, overhead, exterior, original file unchanged"
        )


check(openskp.create)
check(openskp.create_vff)
