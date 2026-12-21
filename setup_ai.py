"""Install a private runtime and verified weights. Only the explicit installer goes online."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
HOME = Path.home() / ".form-local" / "sdxl-v1"
WIN = os.name == "nt"
PYTHON = HOME / ("env/Scripts/python.exe" if WIN else "env/bin/python")
REPOS = {
    "base": (
        "stabilityai/stable-diffusion-xl-base-1.0",
        "462165984030d82259a11f4367a4eed129e94a7b",
    ),
    "edge": (
        "diffusers/controlnet-canny-sdxl-1.0-small",
        "edd85f64c5f87dfb6d73762949d9daca16389518",
    ),
}
UV = "https://files.pythonhosted.org/packages/11/0b/50e13ebc1eedb36d88524b7740f78351be33213073e3faf81ac8925d0c6e/uv-0.9.18-py3-none-win_amd64.whl"
UV_SHA = "c82b0e2e36b33e2146fba5f0ae6906b9679b3b5fe6a712e5d624e45e441e58e9"
PACKAGES = [
    "diffusers==0.35.2",
    "transformers==4.55.4",
    "huggingface-hub==0.34.4",
    "accelerate==1.10.1",
    "safetensors>=0.6.2",
    "opencv-python-headless==4.12.0.88",
    "pillow>=11.3",
    "numpy==2.2.6",
    "torch==2.8.0",
]


def run(*args, offline=False):
    env = os.environ.copy()
    for k in (
        "PYTHONHOME",
        "PYTHONPATH",
        "HF_TOKEN",
        "HUGGING_FACE_HUB_TOKEN",
        "OPENAI_API_KEY",
        "HF_ENDPOINT",
        "VIRTUAL_ENV",
    ):
        env.pop(k, None)
    env.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        PYTORCH_ENABLE_MPS_FALLBACK="1",
        PYTHONUTF8="1",
        UV_NO_CACHE="1",
        UV_HTTP_TIMEOUT="180",
    )
    subprocess.run(
        args,
        check=True,
        env=env,
        stdin=subprocess.DEVNULL,
        timeout=1800 if offline else 3600,
    )


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url, path, sha, size=None):
    if path.exists():
        if digest(path) == sha:
            return
        raise SystemExit(
            f"Existing file has unexpected contents. Left untouched: {path}"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".partial")
    if part.exists() and (not size or part.stat().st_size >= size):
        if digest(part) == sha:
            part.rename(path)
            return
        part.unlink()
    cmd = [
        "curl.exe" if WIN else "curl",
        "-q",
        "-fLsS",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--max-time",
        "2400",
        "--retry",
        "2",
        "--output",
        str(part),
    ]
    if part.exists():
        try:
            run(*cmd, "-C", "-", url)
        except subprocess.CalledProcessError:
            run(*cmd, url)
    else:
        run(*cmd, url)
    if digest(part) != sha:
        part.unlink()
        raise SystemExit(f"SHA-256 mismatch: {path.name}")
    part.rename(path)


def runtime():
    if WIN:
        wheel = HOME / "uv.whl"
        fetch(UV, wheel, UV_SHA)
        uv = HOME / "uv.exe"
        with zipfile.ZipFile(wheel) as z:
            member = next(n for n in z.namelist() if n.endswith("/uv.exe"))
            uv.write_bytes(z.read(member))
        if not PYTHON.exists():
            run(
                uv,
                "venv",
                "--no-project",
                "--managed-python",
                "--python",
                "3.12",
                HOME / "env",
            )
        pip = [uv, "pip", "install", "--python", PYTHON, "--only-binary=:all:"]
        if shutil.which("nvidia-smi"):
            pip.extend(["--index", "https://download.pytorch.org/whl/cu128"])
    else:
        if sys.version_info[:2] != (3, 12):
            raise SystemExit("Run with Python 3.12")
        if not PYTHON.exists():
            run(sys.executable, "-m", "venv", HOME / "env")
        pip = [PYTHON, "-m", "pip", "install", "--only-binary=:all:"]
    run(*pip, *PACKAGES)


def verify():
    print("Checking offline inference...", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        run(PYTHON, "-EsB", ROOT / "ai_check.py", HOME, tmp, offline=True)


def install(*, reuse=False):
    files = json.loads((ROOT / "ai-files.json").read_text())
    marker = HOME / "form-installer-v1"
    ready = HOME / "verified.json"
    if HOME.exists() and not marker.is_file():
        if PYTHON.is_file() and all((HOME / f).is_file() for f in files):
            verify()
            return
        raise SystemExit(f"Existing unmanaged folder left unchanged: {HOME}")
    if (
        ready.is_file()
        and PYTHON.is_file()
        and all(
            (HOME / f).is_file()
            and (HOME / f).stat().st_size == v[0]
            and digest(HOME / f) == v[1]
            for f, v in files.items()
        )
    ):
        if reuse and ready.read_text() == json.dumps(REPOS):
            print("FORM_AI_READY", flush=True)
            return
        verify()
        return
    if WIN:
        import ctypes

        ram_kib = ctypes.c_ulonglong()
        if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(
            ctypes.byref(ram_kib)
        ):
            print(f"Installed RAM: {ram_kib.value / 1024**2:.1f} GiB")
            if ram_kib.value < 12 * 1024**2:
                raise SystemExit(
                    "Insufficient memory for this SDXL setup. Use form.cmd with Cycles."
                )
    gpu = WIN and shutil.which("nvidia-smi")
    need = (
        sum(size for f, (size, _) in files.items() if not (HOME / f).exists())
        + (10 if gpu else 3) * 1024**3
    )
    if shutil.disk_usage(Path.home()).free < need:
        raise SystemExit("Insufficient space. Allow 25 GiB free.")
    HOME.mkdir(parents=True, exist_ok=True)
    marker.touch()
    print("Installing Python and local AI runtime...", flush=True)
    runtime()
    for i, (name, (size, sha)) in enumerate(files.items(), 1):
        folder, rel = name.split("/", 1)
        repo, rev = REPOS[folder]
        print(f"[{i}/{len(files)}] {name} ({size // 1000000} MB)", flush=True)
        fetch(
            f"https://huggingface.co/{repo}/resolve/{rev}/{rel}", HOME / name, sha, size
        )
    verify()
    temp = ready.with_suffix(".tmp")
    temp.write_text(json.dumps(REPOS))
    temp.replace(ready)


if __name__ == "__main__":
    reuse = sys.argv[1:] == ["--accept", "--reuse"]
    if not reuse and sys.argv[1:] != ["--accept"]:
        for repo, _ in REPOS.values():
            print("Review https://huggingface.co/" + repo)
        if input("Install local AI (allow 25 GiB free)? Type YES: ") != "YES":
            sys.exit(1)
    HOME.parent.mkdir(exist_ok=True)
    with (HOME.parent / "install.lock").open("a+b") as lock:
        if WIN:
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        install(reuse=reuse)
