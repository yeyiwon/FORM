"""Measure an isolated run using the real converter, Cycles and optionally Photo AI."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mesh import bake
from studio_cli import gpu_slot, photo_finish, run
from PIL import Image


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skp", type=Path)
    parser.add_argument("camera", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--ai", action="store_true")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    dst = args.output.resolve()
    dst.mkdir(exist_ok=False)
    cam = json.loads(args.camera.read_text())
    if args.preview:
        cam["samples"] = 6
    metrics = dict(source=digest(args.skp), worker=digest(ROOT / "studio.py"))
    start = last = time.perf_counter()

    def mark(key):
        nonlocal last
        t = time.perf_counter()
        metrics[key] = round(t - last, 3)
        metrics["wall_s"] = round(t - start, 3)
        last = t
        print("MEASURE", key, metrics[key], flush=True)

    with gpu_slot():
        scene = dst / "source.glb"
        subprocess.run(
            [
                sys.executable,
                "-B",
                ROOT / "start.py",
                "--convert",
                args.skp.resolve(),
                scene,
            ],
            check=True,
            timeout=600,
        )
        mark("convert_s")
        bake(scene, dst, studio=True)
        mark("bake_s")
        ref = None
        if args.baseline:
            old = args.baseline
            if cam != json.loads((old / "camera.json").read_text()):
                raise ValueError("Mismatched camera")
            for key in ("tri2", "ceiling.tri", "materials.json", "instances.json"):
                if digest(old / key) != digest(dst / key):
                    raise ValueError(f"Scene changed: {key}")
            if (old / "ink.png").is_file():
                mask = dst / "coverage.raw"
                with Image.open(old / "ink.png") as im:
                    mask.write_bytes(im.getchannel("A").tobytes())
                ref = old / "final.png", mask
            mark("registration_s")
        data, report = run(dst, cam, reference=ref, photo_ai=True)
        mark("cycles_and_passes_s")
        if args.ai:
            data = photo_finish(dst, data, report, "")
            mark("photo_s")
        (dst / "final.png").write_bytes(data)
        (dst / "summary.json").write_text(json.dumps(report, indent=2))
        if metrics["source"] != digest(args.skp):
            raise ValueError("Input modified")
        metrics["device"] = report["device"]
        metrics["output"] = digest(dst / "final.png")
        metrics["job_bytes"] = sum(
            f.stat().st_size for f in dst.iterdir() if f.is_file()
        )
        (dst / "metrics.json").write_text(json.dumps(metrics, indent=2))
        print(metrics)


if __name__ == "__main__":
    main()
