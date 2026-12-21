"""Shared command line and browser runner for FORM Studio."""

import argparse
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent


def blender():
    path = (
        os.getenv("FORM_BLENDER")
        or shutil.which("blender")
        or (
            "/Applications/Blender.app/Contents/MacOS/Blender"
            if os.name != "nt"
            else str(
                Path(os.environ["ProgramFiles"])
                / "Blender Foundation/Blender 5.2/blender.exe"
            )
        )
    )
    if not Path(path).is_file():
        raise FileNotFoundError(
            "Blender 5.2 required. Set FORM_BLENDER to its executable."
        )
    return path


def auto_camera(job):
    tri = np.memmap(job / "tri2", dtype="<f4", mode="r").reshape(-1, 16)
    points = tri[:: max(1, len(tri) // 60000), :9].reshape(-1, 3)
    points = points[:, [0, 2, 1]] * [1, 1, -1]
    lo, hi = points.min(0), points.max(0)
    if len(points) > 100:
        a, b = np.percentile(points, [6, 94], axis=0)
        if 0.01 < np.linalg.norm(b - a) < np.linalg.norm(hi - lo) / 1.8:
            lo, hi = a, b
    delta = np.array([0.6, 0.6, 1.0])
    forward = -delta / np.linalg.norm(delta)
    right = np.cross(forward, [0, 1, 0])
    return dict(
        width=1536,
        height=1024,
        samples=32,
        eye=((lo + hi) / 2 + delta * max(0.1, np.linalg.norm(hi - lo))).tolist(),
        forward=forward.tolist(),
        right=(right / np.linalg.norm(right)).tolist(),
        fov=56,
        day=0.8,
        lamps=1,
    )


def validate(camera, high_res=False):
    w, h, s = [camera[k] for k in ("width", "height", "samples")]
    if not all(type(x) is int for x in (w, h, s)) or not (
        64 <= min(w, h)
        and max(w, h) <= (7680 if high_res else 4096)
        and w * h <= (40000000 if high_res else 8500000)
        and 1 <= s <= 128
    ):
        raise ValueError("Invalid size or sample count")
    for key in ("forward", "right", "eye"):
        v = np.asarray(camera[key], dtype=float)
        if v.shape != (3,) or not (np.abs(v) < 1e6).all():
            raise ValueError("Invalid camera vector")
    f, r = np.array(camera["forward"]), np.array(camera["right"])
    if abs(f @ r) > 1e-5 * np.linalg.norm(f) * np.linalg.norm(r) or any(
        np.linalg.norm(v) < 1e-5 for v in [r, f]
    ):
        raise ValueError("Invalid camera orientation")
    if not (
        10 <= camera["fov"] <= 120
        and 0 <= camera["day"] <= 4
        and 0 <= camera["lamps"] <= 4
        and -5 <= camera.get("ev", 0) <= 5
    ):
        raise ValueError("Invalid lighting or lens")


def finish(job, reference=None, photo_ai=False):
    report = json.loads((job / "report.json").read_text())
    photo = Image.open(job / "render.png").convert("RGB")
    mask = None
    if (job / "ink.png").exists():
        ink = Image.open(job / "ink.png").convert("RGBA")
        mask = ink.getchannel("A")
        if not photo_ai:
            photo.paste(ink.convert("RGB"), mask=mask)
        report["print_pixels"] = int(np.count_nonzero(np.asarray(mask)))
    if reference:
        plate, coverage = reference
        ref = Image.open(plate).convert("RGB")
        if mask is None or photo.size != ref.size:
            raise ValueError("No matching print pass")
        m = np.fromfile(coverage, dtype=np.uint8).reshape(photo.height, photo.width) > 0
        occupied = np.asarray(mask) > 0
        score = (occupied & m).sum() / max(1, (occupied | m).sum())
        if score < 0.90:
            raise ValueError("Reference print mask does not align")
        photo.paste(ref, mask=Image.fromarray(m))
        report.update(reference_pixels=int(m.sum()), overlap=float(score))
    buf = io.BytesIO()
    photo.save(buf, "PNG")
    if reference:
        rgb = np.asarray(Image.open(buf))
        if not np.array_equal(rgb[m], np.asarray(ref)[m]):
            raise ValueError("Protected pixels changed")
        report["changed_reference_pixels"] = 0
    return buf.getvalue(), report


def run(job, camera, reference=None, photo_ai=False):
    validate(camera, photo_ai)
    for name in ("render.png", "ink.png", "report.json"):
        if (job / name).exists():
            raise FileExistsError("Job directory must be fresh")
    (job / "camera.json").write_text(json.dumps(camera, indent=2))
    command = [
        blender(),
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "7",
        "-P",
        str(ROOT / "studio.py"),
        "--",
        str(job),
    ]
    if photo_ai:
        command.append("--studio-photo")
    subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        check=True,
        timeout=14400 if photo_ai else 1800,
    )
    if photo_ai:
        subprocess.run(
            command + ["--source-passes"],
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=1800,
        )
    return finish(job, reference, photo_ai)


def render_browser(glb, camera, metadata=None):
    from mesh import bake

    with tempfile.TemporaryDirectory() as d:
        job = Path(d)
        bake(glb, job, studio=True)
        from types import SimpleNamespace

        ai = camera.pop("ai", False)
        prompt = camera.pop("prompt", "")
        photo = camera.pop("photoAI", False) is True
        if photo:
            if ai is not True:
                raise ValueError("Photo mode requires local AI")
            ai_runtime()
        png, report = run(job, camera, photo_ai=photo)
        if photo:
            output = photo_finish(job, png, report, prompt)
            if metadata is not None:
                metadata.update(report)
            return output
        if ai is True:
            return polish(
                job,
                png,
                report,
                SimpleNamespace(
                    ai=True, prompt=prompt, protect=None, lock_detail=False
                ),
            )
        return png


def main(convert):

    parser = argparse.ArgumentParser(
        prog="form", description="FORM Studio | local SKP to Cycles"
    )
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("doctor", help="Check local installation")
    p = sub.add_parser("render", help="Render a SketchUp model")
    p.add_argument("model", type=Path)
    p.add_argument("-o", "--output", type=Path, required=True, help="New directory")
    p.add_argument("--camera", type=Path)
    p.add_argument("--samples", type=int, choices=range(1, 129), metavar="1..128")
    p.add_argument("--cpu", action="store_true")
    p.add_argument(
        "--protect", nargs=2, type=Path, metavar=("PLATE.png", "COVERAGE.raw")
    )
    p.add_argument(
        "--ai", action="store_true", help="Use installed offline SDXL and ControlNet"
    )
    p.add_argument(
        "--photo-ai",
        action="store_true",
        help="Generate offline SDXL tiles with native surface and edge locks",
    )
    p.add_argument(
        "--size", choices=["4k", "8k"], help="Photo AI long edge; retain aspect ratio"
    )
    p.add_argument("--prompt", default="", help="Material and mood instructions")
    p.add_argument(
        "--lock-detail",
        action="store_true",
        help="Limit changes to reference material interiors",
    )
    opts = parser.parse_args()
    if opts.action == "doctor":
        import openskp, shapely, mapbox_earcut, defusedxml  # noqa: F401

        print("FORM Studio · SKP dependencies OK")
        subprocess.run([blender(), "--version"], check=True, timeout=30)
        return
    from mesh import bake

    if opts.size and not opts.photo_ai:
        parser.error("--size requires --photo-ai")
    if opts.photo_ai and (opts.ai or opts.lock_detail or opts.protect):
        parser.error(
            "--photo-ai uses built-in artwork protection; use --ai for legacy reference modes"
        )
    if opts.photo_ai:
        ai_runtime()
    if opts.output.exists():
        parser.error("Choose a new output directory")
    if opts.lock_detail and not opts.protect:
        parser.error("--lock-detail requires --protect")
    if opts.protect and not opts.camera:
        parser.error("Reference requires a matching camera")
    if (
        opts.model.suffix.lower() != ".skp"
        or not 0 < opts.model.stat().st_size <= 512 * 1024**2
    ):
        parser.error("Expected SKP up to 512 MiB")
    blender()
    with tempfile.TemporaryDirectory() as d:
        job = Path(d)
        glb = job / "scene.glb"
        print("Converting SKP...", flush=True)
        convert(opts.model.resolve(), glb)
        bake(glb, job, studio=True)
        cam = (
            json.loads(opts.camera.read_text(encoding="utf-8-sig"))
            if opts.camera
            else auto_camera(job)
        )
        if opts.samples:
            cam["samples"] = opts.samples
        if opts.cpu:
            cam["device"] = "cpu"
        if opts.size:
            validate(cam, True)
            scale = (7680 if opts.size == "8k" else 3840) / max(
                cam["width"], cam["height"]
            )
            for key in ("width", "height"):
                cam[key] = round(cam[key] * scale)
        png, report = run(job, cam, opts.protect, opts.photo_ai)
        if opts.photo_ai:
            png = photo_finish(job, png, report, opts.prompt)
        if opts.ai or opts.lock_detail:
            png = polish(job, png, report, opts)
        out = opts.output
        out.mkdir(parents=True, exist_ok=False)
        if opts.photo_ai:
            shutil.copyfile(job / "base.png", out / "before.png")
            shutil.copyfile(job / "tiles.json", out / "tiles.json")
        (out / "render.png").write_bytes(png)
        (out / "report.json").write_text(json.dumps(report, indent=2))
        shutil.copy(job / "camera.json", out)
        if (job / "ink.png").exists():
            shutil.copy(job / "ink.png", out)
        prompt = f"""Use render.png as the only reference for an architectural photograph. Match the exact {cam["width"]} x {cam["height"]} frame, {cam["fov"]} degree vertical field of view, perspective and vanishing points. Preserve every structural edge, ceiling step, opening, fixture, object count and position. Refine only the existing materials, reflections, daylight, light falloff and contact shadows. Do not redraw, translate, sharpen or replace any text, sign, artwork, book cover, spine or logo. Leave uncertain details untouched. No reframing, additions, removals or artificial bloom."""
        (out / "prompt.txt").write_text(
            (opts.prompt + "\n" + prompt).strip(), encoding="utf-8"
        )
        print("Saved", out, report)


def ai_runtime():
    home = Path(os.environ.get("FORM_AI_HOME", Path.home() / ".form-local" / "sdxl-v1"))
    exe = home / ("env/Scripts/python.exe" if os.name == "nt" else "env/bin/python")
    if not exe.is_file() or not all((home / p).is_dir() for p in ("base", "edge")):
        raise ValueError(
            "Existing SDXL/ControlNet environment required. Set FORM_AI_HOME."
        )
    env = dict(
        os.environ,
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        PYTORCH_ENABLE_MPS_FALLBACK="1",
    )
    for k in (
        "PYTHONHOME",
        "PYTHONPATH",
        "HF_TOKEN",
        "OPENAI_API_KEY",
        "HF_ENDPOINT",
    ):
        env.pop(k, None)
    return home, exe, env


def photo_finish(job, png, report, prompt):
    home, exe, env = ai_runtime()
    (job / "base.png").write_bytes(png)
    (job / "style.txt").write_text(prompt, encoding="utf-8")
    for phase in ("infer", "compose"):
        subprocess.run(
            [exe, "-EsB", ROOT / "photo_worker.py", home, phase, job],
            env=env,
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=10800,
        )
    report.update(json.loads((job / "photo.json").read_text()))
    return (job / "detail.png").read_bytes()


def polish(job, png, report, opts):
    original = Image.open(io.BytesIO(png)).convert("RGB")
    result = original
    if opts.ai:
        home, exe, env = ai_runtime()
        (job / "source.png").write_bytes(png)
        (job / "style.txt").write_text(opts.prompt, encoding="utf-8")
        subprocess.run(
            [
                str(exe),
                "-EsB",
                str(ROOT / "ai_worker.py"),
                str(home),
                str(job / "source.png"),
                str(job / "detail.png"),
                str(job / "style.txt"),
            ],
            env=env,
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=1800,
        )
        result = Image.open(job / "detail.png").convert("RGB")
        report["ai"] = "local SDXL + Canny ControlNet"
    if opts.lock_detail:
        # Transfer bounded illumination and fine contrast without hard edge masks.
        from PIL import ImageFilter

        base = Image.open(opts.protect[0]).convert("RGB")
        blur = ImageFilter.GaussianBlur(18)
        a = np.asarray(base, dtype="f")
        delta = np.asarray(result, dtype="f") - a
        low = np.asarray(result.filter(blur), dtype="f") - np.asarray(
            base.filter(blur), dtype="f"
        )
        blend = 0.32 * np.clip(low, -32, 32) + 0.22 * np.clip(delta - low, -13, 13)
        result = Image.fromarray(np.clip(np.rint(a + blend), 0, 255).astype("uint8"))
        report["reference_detail_lock"] = True
    keep = np.zeros((result.height, result.width), bool)
    if (job / "ink.png").exists():
        keep |= np.asarray(Image.open(job / "ink.png").getchannel("A")) > 0
    if opts.protect:
        keep |= np.fromfile(opts.protect[1], dtype=np.uint8).reshape(keep.shape) > 0
    result.paste(original, mask=Image.fromarray(keep))
    buf = io.BytesIO()
    result.save(buf, "PNG")
    if not np.array_equal(
        np.asarray(Image.open(buf))[keep], np.asarray(original)[keep]
    ):
        raise ValueError("Print restoration failed")
    report["unchanged_ink_pixels"] = int(keep.sum())
    return buf.getvalue()
