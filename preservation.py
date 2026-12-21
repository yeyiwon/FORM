"""Measurements from the Cycles camera and first-hit passes. No generative input."""

import hashlib
import json
import re
from PIL import Image

import cv2
import numpy as np

# Names are evidence for a policy, not a measurement of what a surface is.
PRINT = re.compile(
    r"(?<![a-z])book(?!case|shelf)|spine|pages|poster|signage|logo|letter|text(?!ure)|print|livros|책(?!장)|서적|표지|문자|글자|간판|로고|포스터",
    re.I,
)
KINDS = {
    "plant": "plant|tree|foliage|ficus|식물|식재|화분",
    "shelf": "shelf|shelves|bookcase|책장|서가",
    "furniture": "furniture|table|chair|stool|loveseat|sofa|desk|가구|테이블|의자|소파|책상",
    "column": "column|pillar|기둥",
    "opening": "window|door|opening|창호|출입|개구부|창문",
    "ceiling": "ceiling|천장|천정",
    "wall": "wall|벽체|내벽|외벽",
    "floor": "floor|바닥|마루",
    "fixture": "lamp|light|luminaire|chandelier|조명|등기구|샹들리에",
    "glass": "glass|유리",
    "wood": "wood|birch|oak|walnut|timber|maple|veneer|자작|목재|나무|오크|원목",
    "stone": "stone|tile|marble|석재|타일|대리석",
    "metal": "steel|alumin[iu]|brass|chrome|metal|gold|골드|스텐|금속",
    "fabric": "fabric|linen|wool|upholstery|패브릭|직물|린넨",
}
RULES = [(k, re.compile(v, re.I)) for k, v in KINDS.items()]


def infer(name):
    if PRINT.search(name):
        return "artwork"
    return next((k for k, rx in RULES if rx.search(name)), "unknown")


def read(job, name):
    return json.loads((job / name).read_text(encoding="utf8"))


def camera_evidence(cam, measured):
    w, h = cam["width"], cam["height"]

    def unit(key):
        v = np.asarray(cam[key], float)
        return v / np.linalg.norm(v)

    r, f = unit("right"), unit("forward")
    up = np.cross(r, f)
    focal = h / (2 * np.tan(np.deg2rad(cam["fov"]) / 2))
    world = np.eye(4)
    world[:3, :3] = np.stack((r, up, -f), axis=1)
    world[:3, 3] = cam["eye"]
    # glTF (x,y,z) -> Blender (x,-z,y)
    expected = world[[0, 2, 1, 3]].copy()
    expected[1] *= -1
    proj = np.array(measured["projection"])
    xy = np.array([[2 * focal / w, 0, 0, 0], [0, 2 * focal / h, 0, 0]])
    if not (
        np.allclose(expected, measured["world"], atol=2e-5, rtol=1e-6)
        and np.allclose(xy, proj[:2], atol=2e-5)
        and np.allclose(proj[3], [0, 0, -1, 0], atol=2e-5)
    ):
        raise ValueError("Camera projection does not match the requested frame")
    # Homogeneous pixel coordinates, including vanishing points at infinity.
    vps = np.stack((w / 2 * f + focal * r, h / 2 * f - focal * up, f), axis=1)
    horizon = np.cross(vps[0], vps[2])
    return dict(
        frame=[w, h],
        vertical_fov_deg=cam["fov"],
        camera_to_world_y_up=world.tolist(),
        vanishing_xyz_homogeneous_px=vps.tolist(),
        horizon_abc=horizon.tolist(),
    )


def preflight(job):
    """Reject bad calibration or mask formats before loading SDXL."""
    cam = read(job, "camera.json")
    camera_evidence(cam, read(job, "report.json")["calibration"])
    for name in ("normal.png", "surface.png"):
        with (job / name).open("rb") as stream:
            header = stream.read(26)
        with Image.open(job / name) as img:
            if (
                img.format != "PNG"
                or img.size != (cam["width"], cam["height"])
                or header[24:26] != bytes([16, 2])
            ):
                raise ValueError(f"Invalid projection pass {name}")


def fingerprint(job):
    result = {}
    for name in (
        "camera.json",
        "instances.json",
        "materials.json",
        "report.json",
        "base.png",
        "ink.png",
        "surface.png",
        "normal.png",
    ):
        path = job / name
        if name == "ink.png" and not path.exists():
            continue
        with path.open("rb") as stream:
            result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def junctions(obj, depth, normal, ids):
    """Neighbour evidence only. Similar Z in a single view is not proof of contact."""
    overlap = contact = 0
    front, touching = {}, {}
    for axis in (0, 1):
        a = np.s_[:-1, :] if axis == 0 else np.s_[:, :-1]
        b = np.s_[1:, :] if axis == 0 else np.s_[:, 1:]
        seam = (obj[a] != obj[b]) | (ids[a] != ids[b])
        seam &= (obj[a] > 0) & (obj[b] > 0) & (depth[a] < 65535) & (depth[b] < 65535)
        da = depth[a][seam].astype("i4") - depth[b][seam]
        # Positions on either side of a visible step in view depth.
        x, y = obj[a][seam], obj[b][seam]
        dot = np.sum(
            (normal[a][seam].astype("f") / 32767.5 - 1)
            * (normal[b][seam].astype("f") / 32767.5 - 1),
            axis=1,
        )
        near = (np.abs(da) <= 20) & (np.abs(dot) < 0.85)
        separated = (np.abs(da) >= 110) & (x != y)
        contact += int(near.sum())
        overlap += int(separated.sum())
        for left, right, which, counts in (
            (np.where(da < 0, x, y), np.where(da < 0, y, x), separated, front),
            (np.minimum(x, y), np.maximum(x, y), near, touching),
        ):
            code = left[which].astype("u4") * 65536 + right[which]
            keys, n = np.unique(code, return_counts=True)
            for pair, num in zip(keys, n):
                counts[int(pair)] = counts.get(int(pair), 0) + int(num)

    def top(counts):
        return [
            [k // 65536, k % 65536, n]
            for k, n in sorted(counts.items(), key=lambda p: -p[1])[:12]
        ]

    return dict(
        depth_step_samples=overlap,
        foreground_background_slots=top(front),
        possible_contact_samples=contact,
        possible_contact_slots=top(touching),
    )


def geometry(job, base, ink):
    h, w = base.shape[:2]
    cam, report = read(job, "camera.json"), read(job, "report.json")
    camera = camera_evidence(cam, report["calibration"])
    if camera["frame"] != [w, h]:
        raise ValueError("Camera frame changed")
    mats = read(job, "materials.json")
    if any(m["image"] for m in mats) and not (job / "ink.png").exists():
        raise ValueError("Missing print pass")
    doc = read(job, "instances.json")
    rows = doc["placements"][: None if report["interior_ceiling"] else doc["visible"]]

    def plane(name):
        a = cv2.imdecode(np.fromfile(job / name, dtype="u1"), cv2.IMREAD_UNCHANGED)
        if a is None or a.shape != (h, w, 3) or a.dtype != np.uint16:
            raise ValueError(f"Invalid projection pass {name}")
        return a

    surface = plane("surface.png")
    ids, depth, obj = (surface[:, :, i].copy() for i in (2, 1, 0))
    del surface
    if (
        ids.max() > len(mats)
        or obj.max() > min(len(rows), 65535)
        or np.any((ids == 0) != (obj == 0))
        or not obj.any()
    ):
        raise ValueError("Invalid or empty instance projection")
    normal = plane("normal.png")
    if np.any((normal.max(axis=2) == 0) & (obj > 0)):
        raise ValueError("Missing visible normals")

    k = np.ones((3, 3), "u1")

    def span(a):
        return cv2.dilate(a, k) - cv2.erode(a, k)

    seams = (span(ids) > 0) | (span(depth) > 65) | (span(obj) > 0)
    for c in range(3):
        seams |= span(normal[:, :, c]) > 4800
    adjacent = junctions(obj, depth, normal, ids)
    del normal
    edges = cv2.Canny(cv2.cvtColor(base, cv2.COLOR_RGB2GRAY), 36, 88)
    seams |= edges > 0

    # The first hit is an observed placement. A category inferred from its
    # ancestry is never used to invent missing material or fill empty space.
    labels = ["background"]
    for row in rows[:65534]:
        kinds = [infer(s) for s in reversed(row["names"])]
        labels.append(
            "artwork"
            if "artwork" in kinds
            else next((v for v in kinds if v != "unknown"), "unknown")
        )
    if len(rows) >= 65535:
        labels.append("overflow")
    mat_labels = ["background"] + [infer(m["name"]) for m in mats]
    print_mat = np.array(
        [False]
        + [
            bool(m["image"]) or kind == "artwork"
            for m, kind in zip(mats, mat_labels[1:])
        ]
    )
    artwork = ink | print_mat[ids] | np.array([s == "artwork" for s in labels])[obj]
    allow = {"wood", "stone", "metal", "fabric", "ceiling", "floor", "wall"}
    eligible = np.array(
        [False]
        + [
            kind in allow and m["color"][3] == 1 and not m["image"]
            for m, kind in zip(mats, mat_labels[1:])
        ]
    )
    fixed = np.array(
        [
            s in ("artwork", "glass", "opening", "plant", "fixture", "overflow")
            for s in labels
        ]
    )
    locked = ~eligible[ids] | fixed[obj] | (depth == 0) | (depth == 65535) | seams
    locked = cv2.dilate(locked.astype("u1"), k, iterations=2) > 0
    locked |= cv2.dilate(artwork.astype("u1"), k, iterations=4) > 0
    # Bounding boxes and nearest/farthest *visible* depth, never whole object
    # counts or distances inferred behind the first surface.
    visible = np.bincount(obj.ravel(), minlength=len(labels))
    instances = {}
    boxes = {}
    for index in np.flatnonzero(visible[1:]) + 1:
        kind = labels[index]
        instances[kind] = instances.get(kind, 0) + 1
    for kind in sorted(instances):
        selection = np.asarray([s == kind for s in labels])[obj]
        boxes[kind] = dict(
            bounds_xywh=list(cv2.boundingRect(selection.astype("u1"))),
            depth_mm=[int(depth[selection].min()), int(depth[selection].max())],
            visible_placements=instances[kind],
        )
    # Co-occurrence of a furniture label and print textures is only a
    # shelving candidate. Never infer a book count from the number of faces.
    print_slots = np.unique(obj[artwork])
    shelves = [int(i) for i in print_slots if labels[i] in {"shelf", "furniture"}]
    counts = np.bincount(ids.ravel(), minlength=len(mat_labels))
    evidence = dict(
        observed=dict(
            camera=camera,
            placement_count=len(rows),
            visible_placement_slots=int(np.count_nonzero(visible[1:])),
            visible_material_pixels={str(i): int(n) for i, n in enumerate(counts) if n},
            silhouette_and_edge_pixels=int(seams.sum()),
            artwork_and_texture_pixels=int(artwork.sum()),
            empty_pixels=int(visible[0]),
        ),
        inferred=dict(
            visible_groups=boxes,
            material_slot_classes=mat_labels,
            adjacency=adjacent,
            furniture_with_artwork_slots=shelves[:128],
            furniture_with_artwork_count=len(shelves),
            light_panel_material_ids=[i + 1 for i in report.get("panels", [])],
            model_assumptions=[
                "roughness",
                "diffuse albedo cap",
                "sun and sky intensity",
                "panel radiance",
                "thin glass Fresnel response",
            ],
            source="SKP node and material names; no semantic certainty",
        ),
        unknown=[
            "objects behind surfaces",
            "unmarked lettering",
            "real photometry",
            "physical contacts",
        ],
    )
    return locked, artwork, ids, obj, evidence


def validate_pixels(base, result, locked):
    if result.shape != base.shape or result.dtype != base.dtype:
        raise ValueError("Output frame changed")
    delta = result.astype("i2") - base
    if np.any(delta[locked]):
        raise ValueError("Protected pixels changed")
    if np.abs(delta).max() > 10 or np.ptp(delta, axis=2).max() > 1:
        raise ValueError("Unapproved chroma or exposure change")
    # Only low-gradient light may be transferred; no new sharp transition.
    for axis in (0, 1):
        if np.abs(np.diff(delta[:, :, 0], axis=axis)).max() > 3:
            raise ValueError("Unapproved contour")
