"""Package prebuilt platform wheels beside the CLI. Blender supplies CPython and numpy."""

from pathlib import Path
import argparse, zipfile


def build(target, wheels, output):
    win = target == "windows-x64"
    launcher = "form.cmd" if win else "form.command"
    files = [
        "start.py",
        "form_progress.py",
        "form_memory.py",
        "studio_cli.py",
        "studio.py",
        "ai_worker.py",
        "photo_worker.py",
        "preservation.py",
        "surfaces/diff.jpg",
        "surfaces/rough.jpg",
        "surfaces/nor_gl.jpg",
        "setup_ai.py",
        "ai_check.py",
        "ai-files.json",
        *(["get-blender.cmd", "Install-AI.cmd"] if win else []),
        "convert.py",
        "mesh.py",
        "render.py",
        "View.html",
        "Three-LICENSE.txt",
        "fflate-LICENSE.txt",
        "CLI.md",
        launcher,
    ]
    paths = [
        p
        for p in wheels.rglob("*")
        if p.is_file()
        and not {"bin", "__pycache__", "Scripts"}.intersection(
            p.relative_to(wheels).parts
        )
        and p.name not in ("uv_cache.json", "uv_build.json", "direct_url.json")
        and p.suffix != ".pyc"
    ]
    assert any(p.suffix == (".pyd" if win else ".so") for p in paths)
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as z:
        for name in files:
            if name.endswith(".cmd"):
                z.writestr("FORM/" + name, Path(name).read_text().replace("\n", "\r\n"))
            else:
                z.write(name, "FORM/" + name)
        for p in paths:
            z.write(p, "FORM/vendor/" + p.relative_to(wheels).as_posix())
    print(output)
    rbz = output.with_suffix(".rbz")
    with zipfile.ZipFile(rbz, "x", zipfile.ZIP_DEFLATED) as bundle:
        for name in (
            "form_studio.rb",
            "form_studio/main.rb",
            "form_studio/panel.html",
            "form_studio/camera16.png",
            "form_studio/camera32.png",
        ):
            bundle.write(Path("sketchup") / name, name)
        for name in files:
            if name not in ("View.html", "get-blender.cmd", "Install-AI.cmd", launcher):
                bundle.write(name, "form_studio/" + name)
        for p in paths:
            bundle.write(p, "form_studio/vendor/" + p.relative_to(wheels).as_posix())
    with zipfile.ZipFile(output, "a") as z:
        z.write(rbz, "FORM/" + rbz.name)
    print(rbz)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=["windows-x64", "macos-arm64"])
    parser.add_argument("wheels", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.target, args.wheels, args.output)
