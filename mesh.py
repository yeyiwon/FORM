import json
import struct

import numpy as np


def bake(path, out, studio=False):
    raw = path.read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    scene = json.loads(raw[20 : 20 + size])

    def get(i):
        acc = scene["accessors"][i]
        v = scene["bufferViews"][acc["bufferView"]]
        return np.frombuffer(
            raw,
            "<u4" if acc["componentType"] == 5125 else "<f4",
            v["byteLength"] // 4,
            28 + size + v["byteOffset"],
        )

    mats = scene["materials"]
    if len(mats) > 64000:
        raise ValueError("materials")
    if studio:
        materials = []
        for m in scene["materials"]:
            pbr = m["pbrMetallicRoughness"]
            filename = None
            if "baseColorTexture" in pbr:
                ix = scene["textures"][pbr["baseColorTexture"]["index"]]["source"]
                image = scene["images"][ix]
                v = scene["bufferViews"][image["bufferView"]]
                start = 28 + size + v.get("byteOffset", 0)
                filename = f"tex-{ix}." + (
                    "png" if image["mimeType"] == "image/png" else "jpg"
                )
                (out / filename).write_bytes(raw[start : start + v["byteLength"]])
            materials.append(
                dict(
                    name=m.get("name", ""), color=pbr["baseColorFactor"], image=filename
                )
            )
        (out / "materials.json").write_text(json.dumps(materials))
    else:
        colors = np.zeros((65536, 3), np.float32)
        for i, m in enumerate(mats):
            colors[i] = np.array(m["pbrMetallicRoughness"]["baseColorFactor"][:3]) ** (
                1 / 2.2
            )
        colors.tofile(out / "mats")

        import io

        from PIL import Image

        budget = 256 * 1024**2
        with (out / "maps").open("wb") as stream:
            for i, material in enumerate(mats):
                tex = material["pbrMetallicRoughness"].get("baseColorTexture")
                if not tex:
                    continue
                image = scene["images"][scene["textures"][tex["index"]]["source"]]
                view = scene["bufferViews"][image["bufferView"]]
                start = 28 + size + view["byteOffset"]
                with Image.open(
                    io.BytesIO(raw[start : start + view["byteLength"]])
                ) as im:
                    if im.width * im.height > 32000000:
                        raise ValueError("oversize image")
                    im.thumbnail((2048, 2048))
                    budget -= im.width * im.height * 3
                    if budget < 0:
                        raise ValueError("texture budget")
                    stream.write(struct.pack("<III", i, im.width, im.height))
                    stream.write(im.convert("RGB").tobytes())

    detached = []
    placements = []

    def visit(i, t, f, names=()):
        n = scene["nodes"][i]
        t = np.einsum("ij,kj->ik", t, np.asarray(n["matrix"]).reshape(4, 4))
        if studio:
            layer = n.get("extras", {}).get("formLayer")
            if layer and layer not in names:
                names = names + (layer,)
            names = names + (n.get("name", ""),)
            detached.extend(
                (j, t, names) for j in n.get("extras", {}).get("formCeiling", [])
            )
        for child in n.get("children", []):
            visit(child, t, f, names)
        if "mesh" not in n:
            return
        start = f.tell()
        for part in scene["meshes"][n["mesh"]]["primitives"]:
            m = part["material"]
            material = mats[m]
            if (
                not studio
                and material["pbrMetallicRoughness"]["baseColorFactor"][3] < 0.4
            ):
                continue
            attrs = part["attributes"]
            p = (
                np.einsum(
                    "ij,kj->ik",
                    get(attrs["POSITION"]).reshape(-1, 3).astype("d"),
                    t[:3, :3],
                )
                + t[:3, 3]
            )
            p = p[:, [0, 2, 1]] * [1, -1, 1]
            ix = get(part["indices"]).reshape(-1, 3)
            uv = (
                get(attrs["TEXCOORD_0"]).reshape(-1, 2)
                if "TEXCOORD_0" in attrs
                else np.zeros((len(p), 2))
            )
            faces = p[ix]

            if (
                not 0 <= m < len(mats)
                or not np.isfinite(faces).all()
                or np.max(np.abs(faces)) > 1e8
            ):
                raise ValueError("geometry")
            if f.tell() + 64 * len(ix) > 12000000 * 64:
                raise ValueError("triangle limit")
            np.column_stack(
                (faces.reshape(-1, 9), uv[ix].reshape(-1, 6), np.full(len(ix), m))
            ).astype("<f4").tofile(f)

        if studio and f.tell() > start:
            placements.append(
                dict(node=i, names=names, triangles=(f.tell() - start) // 64)
            )

    with (out / "tri2").open("wb") as f:
        visit(0, np.eye(4), f)
    if not (out / "tri2").stat().st_size:
        raise ValueError("empty")

    visible = len(placements)
    if detached:
        with (out / "ceiling.tri").open("xb") as f:
            for j, transform, names in detached:
                visit(j, transform, f, names)
    if studio:
        (out / "instances.json").write_text(
            json.dumps(
                dict(visible=visible, placements=placements), separators=(",", ":")
            )
        )


def under_ceiling(job, camera):
    """Check the actual footprint above the eye, in Cycles coordinates."""
    path = job / "ceiling.tri"
    if not path.exists() or not path.stat().st_size:
        return False
    x, height, z = camera["eye"]
    rows = np.memmap(path, "<f4", "r").reshape(-1, 16)
    for i in range(0, len(rows), 65536):
        pts = rows[i : i + 65536, :9].reshape(-1, 3, 3)
        h = pts[:, :, 2]
        flat = pts[(h.min(axis=1) > height + 0.02) & (np.ptp(h, axis=1) < 0.001)]
        a, b, c = (flat[:, :, :2] - np.array([x, -z])).transpose(1, 0, 2)

        def cross(u, v):
            return u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]

        ab, bc, ca = cross(a, b), cross(b, c), cross(c, a)
        inside = ((ab >= -1e-7) & (bc >= -1e-7) & (ca >= -1e-7)) | (
            (ab <= 1e-7) & (bc <= 1e-7) & (ca <= 1e-7)
        )
        if np.any(inside & (np.abs(ab + bc + ca) > 1e-3)):
            return True
    return False
