"""Reproduce the upside-down cover bug without including a user's SKP."""

from pathlib import Path
import json
import runpy
import struct
import sys
import tempfile
from types import SimpleNamespace as Obj
from unittest.mock import patch

tri = Obj(
    positions=[0, 0, 0, 1, 0, 0, 0, 1, 0],
    indices=[0, 1, 2],
    normals=[0, 0, 1] * 3,
    uvs=[0, 0.125, 1, 0.125, 0, 1.25],
    material_index=0,
)
scene = Obj(
    textures=[],
    gltf_materials=[{"pbrMetallicRoughness": {"baseColorFactor": [1] * 4}}],
    mesh_resources=[Obj(id=1, primitives=[tri])],
    scene_hierarchy=Obj(
        matrix=[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
        name="test",
        mesh_resource_id=1,
        children=[],
    ),
)
reader = Obj(
    _core=Obj(full_parse=lambda path: {"defs_dict": {}, "layer_id_to_name": {}}),
    instanced_scene=Obj(build_instanced_scene=lambda data, **kwargs: scene),
)
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "out.glb"
    with (
        patch.dict(sys.modules, openskp=reader),
        patch.object(sys, "argv", ["convert.py", "cover.skp", str(path)]),
    ):
        runpy.run_path(str(Path(__file__).resolve().parents[1] / "convert.py"))
    data = path.read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20 : 20 + n])
    attr = doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
    offset = doc["bufferViews"][doc["accessors"][attr]["bufferView"]]["byteOffset"]
    assert struct.unpack_from("<6f", data, 28 + n + offset) == (
        0,
        0.875,
        1,
        0.875,
        0,
        -0.25,
    )
    print("PASS bottom-up UV to glTF, including tiled values")
