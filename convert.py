import gc
import re
import sys
from pathlib import Path

# Parsing builds millions of live objects; cycle collection only rescans them.
# This process converts one file and exits.
gc.disable()

vendor = Path(__file__).resolve().parent / "vendor"
if vendor.is_dir():
    sys.path.insert(0, str(vendor))

from openskp import _core, instanced_scene

path = Path(sys.argv[1])
if path.suffix.lower() != ".skp":
    raise ValueError("SKP 파일을 선택하세요")


# OpenSKP 1.10 preserves hidden placements in its scene graph. Resolve face
# tags before triangulation, while individual tag IDs are still available.
def visible_scene(path):
    print("FORM_STAGE parse", flush=True)
    parsed = _core.full_parse(str(path))
    print("FORM_STAGE geometry", flush=True)
    off = {
        i
        for i, name in parsed["layer_id_to_name"].items()
        if parsed.get("layer_hidden", {}).get(name)
    }
    for definition in parsed["defs_dict"].values():
        builder = definition["builder"]
        if off:
            for face in builder.faces.values():
                if face.get("layer") in off:
                    face["hidden"] = True
        # Remove placements, never definitions shared by visible copies.
        builder.instances[:] = [i for i in builder.instances if not i.get("hidden")]
    return instanced_scene.build_instanced_scene(parsed, include_curve_sets=False)


s = visible_scene(path)
print("FORM_STAGE pack", flush=True)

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


# Only detached, explicitly tagged ceiling assemblies can be used for photos.
# Never revive individual Hide, alternative layouts or other disabled tags.
ceiling_tags = {
    tag for tag, off in getattr(s, "layer_hidden", {}).items()
    if off and re.fullmatch(
        r"[\d. _-]*(?:천장(?:\s*및\s*조명)?|ceiling(?:\s*(?:&|and)\s*lighting)?)",
        tag.strip(), re.I,
    )
}


def branches(node):
    for child in node.children:
        if child.hidden:
            continue
        if not s.layer_hidden.get(child.layer, False):
            yield child, False
        elif child.layer in ceiling_tags:
            yield child, True


def used_meshes(node):
    if node.mesh_resource_id is not None:
        yield node.mesh_resource_id
    for child, _ in branches(node):
        yield from used_meshes(child)


used = set(used_meshes(s.scene_hierarchy))
ids = {}
for r in s.mesh_resources:
    if r.id not in used:
        continue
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


def emit(n, ceiling=False):
    d = dict(matrix=list(n.matrix), name=n.name or n.definition_name or "")
    i = push("nodes", d)
    if n.mesh_resource_id in ids:
        d["mesh"] = ids[n.mesh_resource_id]
    children, detached = [], []
    for child, off in branches(n):
        target = detached if off and not ceiling else children
        target.append(emit(child, ceiling or off))
    if detached:
        d["extras"] = {"formCeiling": detached}
    layer = getattr(n, "layer", None)
    if layer and layer not in ("Layer0", "Untagged"):
        d.setdefault("extras", {})["formLayer"] = layer
    if children:
        d["children"] = children
    return i


emit(s.scene_hierarchy)
g["buffers"] = [dict(byteLength=len(buf))]
b = json.dumps(g, separators=(",", ":")).encode()
b += b" " * (-len(b) % 4)
with open(sys.argv[2], "xb") as stream:
    stream.write(
        struct.pack("<4sIIII", b"glTF", 2, 28 + len(b) + len(buf), len(b), 0x4E4F534A)
        + b
        + struct.pack("<II", len(buf), 0x004E4942)
    )
    stream.write(buf)
print(len(buf), len(ids), len(g["nodes"]), len(g["textures"]))
