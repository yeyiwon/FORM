"""Optional, explicit local model setup. Run with Python 3.12."""

import sys, os, shutil, subprocess
from pathlib import Path

HOME = Path.home() / ".form-local" / "sdxl-v1"
PYTHON = HOME / ("env/Scripts/python.exe" if os.name == "nt" else "env/bin/python")
BASE = "stabilityai/stable-diffusion-xl-base-1.0"
EDGE = "diffusers/controlnet-canny-sdxl-1.0-small"


def env(online=False):
    e = os.environ.copy()
    for k in (
        "PYTHONPATH",
        "PYTHONHOME",
        "HF_TOKEN",
        "HUGGING_FACE_HUB_TOKEN",
        "OPENAI_API_KEY",
        "HF_ENDPOINT",
    ):
        e.pop(k, None)
    e.update(
        HF_HOME=str(HOME / "hub"),
        HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
        PYTORCH_ENABLE_MPS_FALLBACK="1",
        PYTHONUTF8="1",
    )
    for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        e[k] = "0" if online else "1"
    return e


def install():
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Run with Python 3.12")
    if HOME.exists():
        raise SystemExit(f"Existing folder left unchanged: {HOME}")
    if shutil.disk_usage(Path.home()).free < 25 * 1024**3:
        raise SystemExit("25 GiB free space required")
    for repo in (BASE, EDGE):
        print("Review the model card and license: https://huggingface.co/" + repo)
    print("Large download from PyPI, PyTorch and Hugging Face. No project files sent.")
    if (
        input(
            "Install SDXL and Canny ControlNet under ~/.form-local/sdxl-v1? Type YES: "
        )
        != "YES"
    ):
        return
    HOME.mkdir(parents=True, exist_ok=False)

    def call(args):
        subprocess.run(args, env=env(True), check=True, timeout=3600)

    call([sys.executable, "-m", "venv", HOME / "env"])
    args = [PYTHON, "-m", "pip", "install", "--only-binary=:all:"]
    call(
        args
        + ["torch==2.8.0"]
        + (
            ["--index-url", "https://download.pytorch.org/whl/cu128"]
            if os.name == "nt" and shutil.which("nvidia-smi")
            else []
        )
    )
    call(
        args
        + [
            "diffusers==0.35.2",
            "transformers==4.55.4",
            "huggingface-hub==0.34.4",
            "accelerate==1.10.1",
            "safetensors>=0.6.2",
            "opencv-python-headless==4.12.0.88",
            "pillow>=11.3",
            "numpy==2.2.6",
        ]
    )
    call([PYTHON, "-B", Path(__file__), "download"])


def download():
    from huggingface_hub import snapshot_download

    for repo, folder, files in [
        (
            BASE,
            "base",
            [
                "model_index.json",
                "scheduler/*.json",
                "tokenizer/*",
                "tokenizer_2/*",
                "text_encoder*/config.json",
                "text_encoder*/model.fp16.safetensors",
                "unet/config.json",
                "unet/diffusion_pytorch_model.fp16.safetensors",
                "vae/config.json",
                "vae/diffusion_pytorch_model.fp16.safetensors",
            ],
        ),
        (EDGE, "edge", ["config.json", "diffusion_pytorch_model.fp16.safetensors"]),
    ]:
        snapshot_download(
            repo,
            local_dir=HOME / folder,
            allow_patterns=files,
            token=False,
            max_workers=2,
        )


if __name__ == "__main__":
    if (
        sys.argv[1:] == ["download"]
        and Path(sys.executable).absolute() == PYTHON.absolute()
    ):
        download()
    else:
        install()
