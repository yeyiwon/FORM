import sys
from pathlib import Path

vendor = Path(__file__).resolve().parent / "vendor"
if vendor.is_dir():
    sys.path.insert(0, str(vendor))

import openskp

path = Path(sys.argv[1])
if path.suffix.lower() != ".skp":
    raise ValueError("SKP 파일을 선택하세요")
s = openskp.SkpFile.open(str(path)).build_instanced_scene()
import json
import struct

import numpy as np

g = dict(
    asset={"version": "2.0"},
    scenes=[dict(nodes=[0])],
    scene=0,
    nodes=[],
    meshes=[],
    materials=[],
    accessors=[],
    bufferViews=[],
    images=[],
    textures=[],
)
buf = bytearray()


def push(k, v):
    i = len(g[k])
    g[k].append(v)
    return i


def view(b):
    i = push("bufferViews", dict(buffer=0, byteOffset=len(buf), byteLength=len(b)))
    buf.extend(b)
    buf.extend(bytes(-len(buf) % 4))
    return i


def acc(a, n, idx=False):
    ar = np.asarray(a, dtype="<u4" if idx else "<f4").reshape(-1, n)
    d = dict(
        bufferView=view(ar.tobytes()),
        count=len(ar),
        componentType=5125 if idx else 5126,
        type="SCALAR" if idx else "VEC" + str(n),
    )
    if n == 3:
        d.update(min=ar.min(0).tolist(), max=ar.max(0).tolist())
    return push("accessors", d)


for t in s.textures:
    i = push(
        "images",
        dict(
            bufferView=view(t.data),
            mimeType="image/png" if t.data.startswith(b"\x89PNG") else "image/jpeg",
        ),
    )
    push("textures", dict(source=i))
for m in s.gltf_materials:
    p = m["pbrMetallicRoughness"]
    c = p["baseColorFactor"]
    q = dict(
        baseColorFactor=[x**2.2 for x in c[:3]] + [c[3]],
        metallicFactor=0,
        roughnessFactor=0.75,
    )
    if "baseColorTexture" in p:
        q.update(
            baseColorTexture={"index": p["baseColorTexture"]["index"]},
            baseColorFactor=[1, 1, 1, c[3]],
        )
    push(
        "materials",
        dict(
            name=m.get("name", ""),
            doubleSided=True,
            pbrMetallicRoughness=q,
            alphaMode="BLEND" if c[3] < 1 else "OPAQUE",
        ),
    )
ids = {}
for r in s.mesh_resources:
    ps = []
    for a in r.primitives:
        if not len(a.indices):
            continue
        at = dict(POSITION=acc(a.positions, 3), NORMAL=acc(a.normals, 3))
        if len(a.uvs):
            # OpenSKP local UVs are bottom-up. glTF addresses images from the top.
            uv = np.array(a.uvs, dtype="<f4").reshape(-1, 2)
            uv[:, 1] = 1 - uv[:, 1]
            at["TEXCOORD_0"] = acc(uv, 2)
        ps.append(
            dict(
                attributes=at,
                indices=acc(a.indices, 1, True),
                material=a.material_index,
            )
        )
    if ps:
        ids[r.id] = push("meshes", dict(primitives=ps))


def emit(n):
    d = dict(matrix=list(n.matrix), name=n.name or n.definition_name or "")
    i = push("nodes", d)
    if n.mesh_resource_id in ids:
        d["mesh"] = ids[n.mesh_resource_id]
    if n.children:
        d["children"] = [emit(c) for c in n.children]
    return i


emit(s.scene_hierarchy)
g["buffers"] = [dict(byteLength=len(buf))]
b = json.dumps(g, separators=(",", ":")).encode()
b += b" " * (-len(b) % 4)
open(sys.argv[2], "xb").write(
    struct.pack("<4sIIII", b"glTF", 2, 28 + len(b) + len(buf), len(b), 0x4E4F534A)
    + b
    + struct.pack("<II", len(buf), 0x004E4942)
    + buf
)
print(len(buf), len(ids), len(g["nodes"]), len(g["textures"]))
