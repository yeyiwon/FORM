import os
import sys, struct
from pathlib import Path

from form_memory import low_memory

HOME = Path(sys.argv[1])
"""Constrain diffusion to material response, preserving source contours."""


def refine(source, generated):
    import numpy as np, cv2
    from PIL import Image

    a = np.asarray(source.convert("RGB")).astype("f")
    b = cv2.resize(
        np.asarray(generated), a.shape[1::-1], interpolation=cv2.INTER_CUBIC
    ).astype("f")

    def edges(x):
        return cv2.Canny(
            cv2.GaussianBlur(
                cv2.cvtColor(x.astype("uint8"), cv2.COLOR_RGB2GRAY), (3, 3), 0
            ),
            45,
            110,
        )

    ea, eb = edges(a), edges(b)

    def dist(e):
        return cv2.distanceTransform(255 - e, cv2.DIST_L2, 3)

    da, db = dist(ea), dist(eb)
    # Reduce contributions from displaced edges, especially silhouettes.
    suspect = ((ea > 0) & (db > 2.5)) | ((eb > 0) & (da > 2.5))
    guard = cv2.GaussianBlur(
        cv2.dilate(suspect.astype("f"), np.ones((11, 11), "u1")), (0, 0), 3
    )
    weight = (0.85 - 0.72 * guard) * (0.3 + 0.7 * np.clip(da / 4, 0, 1))
    delta = b - a

    soft = cv2.GaussianBlur(delta, (0, 0), 6)
    texture = np.clip(delta - soft, -20, 20)
    # Clamp chroma separately to prevent painted wood turning yellow.
    change = weight[:, :, None] * (texture + np.clip(soft, -28, 28))
    light = cv2.cvtColor(change, cv2.COLOR_RGB2GRAY)[:, :, None]
    corrected = a + light + np.clip(change - light, -7, 7)
    return Image.fromarray(np.clip(np.rint(corrected), 0, 255).astype("uint8"))


def dimensions(raw):
    if (
        len(raw) < 33
        or len(raw) > 12000000
        or raw[:8] != b"\x89PNG\r\n\x1a\n"
        or raw[12:16] != b"IHDR"
    ):
        raise ValueError()
    w, h = struct.unpack(">II", raw[16:24])
    if (
        min(w, h) < 128
        or max(w, h) > 4096
        or w * h > 8500000
        or max(w, h) > 3 * min(w, h)
    ):
        raise ValueError()
    scale = min(1, 1152 / max(w, h))
    return (w, h), tuple(max(64, round(s * scale / 8) * 8) for s in (w, h))


def load_pipeline(*, native_attention=False, half_marker=None):
    mode = "auto"
    import torch
    from diffusers import ControlNetModel, StableDiffusionXLControlNetImg2ImgPipeline

    device = (
        "cuda"
        if torch.cuda.is_available()
        else "mps"
        if torch.backends.mps.is_available()
        else "cpu"
    )
    if device == "cpu":
        torch.set_num_threads(min(9, os.cpu_count() or 4))
    print("Loading AI on " + device, flush=True)
    compact = low_memory()
    if compact:
        print("FORM low memory mode (832px photo tiles)", flush=True)
    native_mps = (
        device == "mps" and native_attention
        and getattr(torch.mps, "recommended_max_memory", lambda: 0)() >= 30 * 1024**3
    )
    # SDXL already ships fp16 weights. Keep the VAE's automatic upcast.
    half_mps = (
        device == "mps" and (native_mps or compact)
        and os.environ.get("FORM_MPS_FP32") != "1"
    )
    if half_mps and half_marker is not None:
        half_marker.touch()
    opts = dict(
        local_files_only=True,
        use_safetensors=True,
        variant="fp16",
        torch_dtype=(
            torch.bfloat16
            if os.name == "nt" and device == "cpu"
            else torch.float32
            if device != "cuda" and not half_mps
            else torch.float16
        ),
    )
    net = ControlNetModel.from_pretrained(str(HOME / "edge"), **opts)
    pipe = StableDiffusionXLControlNetImg2ImgPipeline.from_pretrained(
        str(HOME / "base"), controlnet=net, add_watermarker=False, **opts
    )
    if mode == "auto":
        from diffusers import DPMSolverMultistepScheduler

        pipe.scheduler = DPMSolverMultistepScheduler.from_config(
            pipe.scheduler.config, solver_order=2, algorithm_type="dpmsolver++"
        )
    # MPS conv2d requires contiguous inputs. Avoid strided VAE tiles.
    if device != "mps":
        pipe.enable_vae_tiling()
    if device == "cuda":
        if torch.cuda.get_device_properties(0).total_memory < 8 * 1024**3:
            # Avoid loading the entire denoiser on small graphics cards.
            pipe.enable_sequential_cpu_offload()
        else:
            pipe.enable_model_cpu_offload()
    else:
        pipe.to(device)
        if device == "mps":
            # On large Apple GPUs use native scaled dot product attention.
            # Smaller devices trade throughput for lower peak memory.
            if not native_mps:
                pipe.enable_attention_slicing()
            else:
                print("FORM native MPS attention", opts["torch_dtype"], flush=True)
    print("Running local SDXL + ControlNet", flush=True)

    return pipe


def generate(src, dst, style):
    import torch, cv2, numpy as np
    from PIL import Image

    pipe = load_pipeline()
    print("FORM_STAGE infer", flush=True)
    native, size = dimensions(Path(src).read_bytes())
    im = Image.open(src).convert("RGB").resize(size, Image.Resampling.LANCZOS)
    gray = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY)
    contour = Image.fromarray(
        cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 65, 145)
    ).convert("RGB")

    prompt = (
        "architectural interior photograph, accurate geometry, "
        + style[:160]
        + ", natural material grain, true light falloff, contact shadows, detailed reflections, full frame photography"
    )
    with torch.inference_mode():
        result = pipe(
            prompt=prompt,
            negative_prompt="cartoon, CGI, watermark, plastic, new objects, warped lines, invented text, people, harsh bloom",
            image=im,
            control_image=contour,
            width=size[0],
            height=size[1],
            strength=0.45,
            controlnet_conditioning_scale=0.93,
            num_inference_steps=24,
            guidance_scale=5.5,
            generator=torch.Generator(device="cpu").manual_seed(7431),
        ).images[0]
    if max(hi - lo for lo, hi in result.getextrema()) < 10:
        raise RuntimeError("blank")
    with Image.open(src) as source:
        refine(source, result).save(dst, format="PNG")


if __name__ == "__main__":
    generate(sys.argv[2], sys.argv[3], Path(sys.argv[4]).read_text(encoding="utf-8"))
