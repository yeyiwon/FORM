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

    def visit(i, t, f):
        n = scene["nodes"][i]
        t = np.einsum("ij,kj->ik", t, np.asarray(n["matrix"]).reshape(4, 4))
        for child in n.get("children", []):
            visit(child, t, f)
        if "mesh" not in n:
            return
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

    with (out / "tri2").open("wb") as f:
        visit(0, np.eye(4), f)
    if not (out / "tri2").stat().st_size:
        raise ValueError("empty")
