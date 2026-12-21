"""Independently recheck an exported local Photo AI CLI folder.

Run with FORM's AI Python. Optionally compare the protected print region with
the previous render supplied to --protect. No model or network access.
"""

import argparse
import hashlib
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from preservation import geometry, read, validate_pixels


def audit(folder, reference=None):
    report = read(folder, "report.json")
    for name in (
        "camera.json",
        "materials.json",
        "instances.json",
        "surface.png",
        "normal.png",
        "base.png",
        "ink.png",
    ):
        if name == "ink.png" and name not in report["input_hashes"]:
            continue
        src = folder / ("before.png" if name == "base.png" else name)
        with src.open("rb") as stream:
            if (
                hashlib.file_digest(stream, "sha256").hexdigest()
                != report["input_hashes"][name]
            ):
                raise ValueError(f"Input changed: {src.name}")

    def rgb(path):
        with Image.open(path) as image:
            return np.asarray(image.convert("RGB"))

    base = rgb(folder / "before.png")
    final = rgb(folder / "render.png")
    ink = np.zeros(base.shape[:2], bool)
    if (folder / "ink.png").exists():
        with Image.open(folder / "ink.png") as im:
            ink = np.asarray(im.getchannel("A")) > 0
    essential, _, _, _, evidence = geometry(folder, base, ink)
    with Image.open(folder / "protected.png") as image:
        locked = np.asarray(image.convert("L")) > 0
    if locked.shape != ink.shape or np.any(essential & ~locked):
        raise ValueError("Missing required protection")
    if (
        locked.sum() != report["locked_pixels"]
        or evidence["observed"]["camera"] != report["evidence"]["observed"]["camera"]
    ):
        raise ValueError("Report does not match exported scene")
    validate_pixels(base, final, locked)
    changed = int(np.count_nonzero(np.any(final != base, axis=2)))
    if changed != report["changed_pixels"]:
        raise ValueError("Output does not match report")
    if reference:
        old = rgb(reference)
        if (
            not ink.any()
            or old.shape != final.shape
            or not np.array_equal(old[ink], final[ink])
        ):
            raise ValueError("Reference artwork mismatch")
    return dict(
        locked=int(locked.sum()),
        changed=changed,
        reference_print_pixels=int(ink.sum()) if reference else None,
        human_photo_quality="UNKNOWN",
        semantic_inventory="UNKNOWN",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    print("PASS", audit(args.folder, args.reference))
