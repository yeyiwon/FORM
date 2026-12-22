"""Fail closed on changes to the scene, camera, print coverage and first-hit passes."""

import hashlib
import json
from pathlib import Path
import sys
import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from preservation import read, validate_pixels, camera_evidence


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def png(folder, name):
    data = cv2.imdecode(
        np.fromfile(folder / (name + ".png"), dtype="u1"), cv2.IMREAD_UNCHANGED
    )
    check(data is not None, name)
    return data


def projection(folder, ui):
    cam = read(folder, "camera.json")
    for key in ("eye", "forward", "right", "width", "height", "fov"):
        check(np.allclose(cam[key], ui["view"][key], atol=1e-7, rtol=0), key)
    c = read(folder, "report.json")["calibration"]
    camera_evidence(cam, c)
    data = np.memmap(folder / "tri2", dtype="<f4", mode="r").reshape(-1, 16)
    pts = data[::17, :9].reshape(-1, 3).astype("d")
    v = np.column_stack((pts, np.ones(len(pts))))
    web_to_blender = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]])

    def project(proj, world):
        clip = np.einsum(
            "ij,kj->ki", np.einsum("ij,jk->ik", proj, np.linalg.inv(world)), v
        )
        check(np.isfinite(clip).all(), "Non-finite projection")
        return clip[:, :2] / clip[:, 3:4], clip[:, 3]

    a, z = project(
        np.array(ui["projection"]).reshape(4, 4).T,
        web_to_blender @ np.array(ui["world"]).reshape(4, 4).T,
    )
    b, _ = project(np.array(c["projection"]), np.array(c["world"]))
    valid = (z > 0.025) & (np.abs(a).max(axis=1) <= 1)
    err = np.linalg.norm(
        (a[valid] - b[valid]) * [cam["width"] / 2, cam["height"] / 2], axis=1
    )
    check(len(err) > 0 and err.max() <= 0.1, "Viewport registration")
    return dict(vertices=len(err), max_pixel_error=float(err.max()))


def compare(left, right, ui):
    a, b = [read(p, "summary.json") for p in (left, right)]
    check(
        read(left, "metrics.json")["source"] == read(right, "metrics.json")["source"],
        "SKP changed",
    )
    keys = [
        "tri2",
        "ceiling.tri",
        "camera.json",
        "instances.json",
        "materials.json",
        "source.glb",
    ]
    keys.extend(sorted(t.name for t in left.glob("tex-*")))
    hashes = {name: sha(left / name) for name in keys}
    for name, value in hashes.items():
        check(value == sha(right / name), name + " changed")
    for key in ["calibration", "triangles", "interior_ceiling", "device", "panels"]:
        check(a[key] == b[key], key)
    check(
        b["panel_optics"]["material_slots"] == [i + 1 for i in b["panels"]],
        "Emitter slots",
    )
    surface = png(left, "surface")
    mismatches = (surface != png(right, "surface")).sum(axis=(0, 1))
    normal_changed = int(
        np.any(png(left, "normal") != png(right, "normal"), axis=2).sum()
    )
    check(
        not mismatches.any() and normal_changed == 0,
        f"Changed ID/depth/material {mismatches}, normal {normal_changed}",
    )
    ink = png(left, "ink")[:, :, 3]
    check(np.array_equal(ink, png(right, "ink")[:, :, 3]), "Coverage")
    mask = ink > 0
    check(mask.any(), "Empty print mask")
    old, new = [png(p, "final")[:, :, :3] for p in (left, right)]
    check(np.array_equal(old[mask], new[mask]), "Printed pixels changed")
    check(b["panel_optics"]["model"] == "schlick_plate_v1", "No panel experiment")
    check(("verification" in a) == ("verification" in b), "Different AI paths")
    for p, report in ((left, a), (right, b)):
        check(
            sha(p / "final.png") == read(p, "metrics.json")["output"], "Corrupt output"
        )
        check(np.array_equal(png(p, "final")[:, :, :3].shape[:2], mask.shape), "Frame")
        if "verification" in report:
            check(
                all(
                    report["verification"].get(k) == "PASS"
                    for k in ("projection", "pixel_locks", "contour_limit")
                ),
                "Unverified photo",
            )
            check(
                report["changed_locked_pixels"] == 0
                and report["changed_artwork_pixels"] == 0,
                "Artwork changed",
            )
            locked = png(p, "protected") > 0
            check(
                locked[mask].all() and locked.sum() == report["locked_pixels"],
                "Print lock missing",
            )
            validate_pixels(png(p, "base")[:, :, :3], png(p, "final")[:, :, :3], locked)
    h, w = ink.shape
    panel = np.isin(surface[:, :, 2], b["panel_optics"]["material_slots"])
    inside = cv2.distanceTransform(panel.astype("u1"), cv2.DIST_L2, 5) > 6
    normals = png(left, "normal")[:, :, ::-1] / 32767.5 - 1
    yy, xx = np.indices((h, w))
    ray = np.stack(
        (
            xx + 0.5 - w / 2,
            h / 2 - yy - 0.5,
            np.full_like(xx, -h / 2 * float(a["calibration"]["projection"][1][1])),
        ),
        axis=2,
    )
    ray = np.einsum("ij,hwj->hwi", np.asarray(a["calibration"]["world"])[:3, :3], ray)
    check(np.isfinite(ray).all(), "Invalid camera ray")
    cos = np.abs((ray * normals).sum(axis=2)) / np.linalg.norm(ray, axis=2)
    check(inside.any(), "Insufficient panel area")

    def levels(img):
        y = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        def region(m):
            return (
                dict(n=int(m.sum()), median=float(np.median(y[m]))) if m.any() else None
            )

        return dict(
            mean=float(y.mean()),
            ge245=int((y >= 245).sum()),
            panel_p05_p50_p95=np.percentile(y[inside], [5, 50, 95]).tolist(),
            steep=region(inside & (cos < 0.25)),
            face=region(inside & (cos > 0.40)),
        )

    return dict(
        inputs=hashes,
        projection=projection(right, ui),
        first_hit_changed_bgr=mismatches.tolist(),
        normal_changed=normal_changed,
        print_pixels=int(mask.sum()),
        changed_print_pixels=0,
        panel_pixels=int(panel.sum()),
        inner_pixels=int(inside.sum()),
        physical=[levels(png(p, "render")) for p in (left, right)],
        output=[levels(img) for img in (old, new)],
        protected=b.get("locked_pixels"),
        human_quality="UNKNOWN",
    )


if __name__ == "__main__":
    result = compare(
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        json.loads(Path(sys.argv[3]).read_text())["lock"],
    )
    print(json.dumps(result, indent=2))
