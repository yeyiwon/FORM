"""Synthetic calibration with a same-material seam and hidden text risks."""

import json
import sys
import tempfile
from pathlib import Path
from unittest import TestCase, main

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from preservation import (
    camera_evidence,
    geometry,
    validate_pixels,
    read,
    infer,
    preflight,
    junctions,
)


def fixture(job, w=1280, h=256):
    image = np.full((h, w, 3), 125, "u1")
    Image.fromarray(image).save(job / "base.png")
    camera = dict(
        width=w, height=h, eye=[0, 0, 0], right=[1, 0, 0], forward=[0, 0, -1], fov=90
    )
    measures = dict(
        world=[[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1]],
        projection=[[h / w, 0, 0, 0], [0, 1, 0, 0], [0, 0, -1, -0.02], [0, 0, -1, 0]],
    )
    data = {
        "camera": camera,
        "report": dict(interior_ceiling=False, calibration=measures),
        "materials": [
            dict(name=name, image=None, color=[1] * 4)
            for name in ["oak", "glass", "unknown", "logo"]
        ],
        "instances": dict(
            visible=3,
            placements=[dict(names=[name]) for name in ["shelf", "table", "글자"]],
        ),
    }
    for name, value in data.items():
        (job / (name + ".json")).write_text(json.dumps(value))
    surface = np.full((h, w, 3), 1, dtype="uint16")
    surface[:, :, 1] = 5000
    surface[:, w // 2 :, 0] = 2
    cv2.imwrite(str(job / "surface.png"), surface)
    normals = np.full_like(surface, 32768)
    normals[:, :, 0] = 65535
    cv2.imwrite(str(job / "normal.png"), normals)
    return image


class Protection(TestCase):
    def test_reference(self):
        from studio_cli import finish

        with tempfile.TemporaryDirectory() as d:
            job = Path(d)
            fixture(job)
            Image.new("RGB", (12, 10), "white").save(job / "render.png")
            Image.new("RGB", (12, 10), "red").save(job / "old.png")
            coverage = np.full((10, 12), 255, "u1")
            ink = Image.new("RGBA", (12, 10), "black")
            ink.save(job / "ink.png")
            ref = job / "old.png", job / "coverage.raw"
            coverage.tofile(ref[1])
            _, report = finish(job, ref, photo_ai=True)
            self.assertEqual(report["reference_pixels"], 120)
            self.assertEqual(report["changed_reference_pixels"], 0)
            coverage[0, 0] = 0
            coverage.tofile(ref[1])
            with self.assertRaisesRegex(ValueError, "identical"):
                finish(job, ref, photo_ai=True)

    def test_camera(self):
        with tempfile.TemporaryDirectory() as d:
            j = Path(d)
            fixture(j)
            c = read(j, "camera.json")
            m = read(j, "report.json")["calibration"]
            self.assertEqual(
                camera_evidence(c, m)["vanishing_xyz_homogeneous_px"][1][2], 0
            )
            for edit in [
                dict(fov=70),
                dict(width=640),
                dict(eye=[1, 2, 0]),
                dict(right=[-1, 0, 0]),
            ]:
                with self.assertRaises(ValueError):
                    camera_evidence(dict(c, **edit), m)

    def test_groups(self):
        self.assertEqual(infer("LASBOOK furniture v16"), "furniture")
        self.assertEqual(infer("Books 123"), "artwork")
        self.assertEqual(infer("책장"), "shelf")
        with tempfile.TemporaryDirectory() as d:
            j = Path(d)
            base = fixture(j)
            s = cv2.imread(str(j / "surface.png"), -1)
            s[:, :40] = 0
            s[:, 60:90, 2] = 2
            s[:, 100:130, 2] = 3
            s[:, 140:170, 2] = 4
            s[:, 180:210, 0] = 3
            s[:, 280:370, 1] = 3500
            cv2.imwrite(str(j / "surface.png"), s)
            n = cv2.imread(str(j / "normal.png"), -1)
            n[:, 410:440, 0] = 0
            cv2.imwrite(str(j / "normal.png"), n)
            ink = np.zeros(base.shape[:2], bool)
            ink[:, 480] = True
            preflight(j)
            mask, art, _, _, _ = geometry(j, base, ink)
            self.assertTrue(mask[:, [20, 75, 115, 155, 195, 280, 410, 480, 640]].all())
            self.assertTrue(art[:, [155, 195, 480]].all())
            self.assertFalse(mask[:, 540].any())
            cv2.imwrite(str(j / "normal.png"), n.astype("u1"))
            with self.assertRaises(ValueError):
                preflight(j)
            with self.assertRaises(ValueError):
                geometry(j, base, ink)

    def test_contact_is_only_a_candidate(self):
        ids = np.array([[1, 2, 3]], dtype="u2")
        normal = np.array(
            [[[65535, 32768, 32768], [32768, 65535, 32768], [32768, 65535, 32768]]],
            dtype="u2",
        )
        info = junctions(ids, np.array([[1000, 1010, 1400]], dtype="u2"), normal, ids)
        self.assertEqual(info["possible_contact_slots"], [[1, 2, 1]])
        self.assertEqual(info["foreground_background_slots"], [[2, 3, 1]])

    def test_invalid_output(self):
        src = np.full((80, 100, 3), 100, "u1")
        lock = np.zeros(src.shape[:2], bool)
        lock[:10, :] = True
        for area, value in [
            (np.s_[0, 0], 101),
            (np.s_[30:45, 20:50], 110),
            (np.s_[50, 50], [99, 100, 102]),
            (np.s_[65, 65], 120),
        ]:
            copy = src.copy()
            copy[area] = value
            with self.assertRaises(ValueError):
                validate_pixels(src, copy, lock)
        with self.assertRaises(ValueError):
            validate_pixels(src, src[:-1], lock)


if __name__ == "__main__":
    main()
