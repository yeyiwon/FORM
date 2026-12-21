"""Offline SDXL lighting and surface synthesis for high-resolution Cycles plates."""

import json
import re
import sys
from pathlib import Path
from form_memory import low_memory

import cv2
import numpy as np
from PIL import Image, ImageFilter

cv2.setNumThreads(4)


def layer(job, name, mode="RGB"):
    with Image.open(job / (name + ".png")) as im:
        if im.width * im.height > 40000000 or im.format != "PNG":
            raise ValueError("Expected a PNG under 40 megapixels")
        return im.convert(mode)


def mask(job, size):
    if not (job / "ink.png").exists():
        return Image.new("L", size)
    ink = layer(job, "ink", "RGBA").getchannel("A")
    if ink.size != size:
        raise ValueError("Artwork mask mismatch")
    return ink.point(lambda value: 255 if value else 0)


def layout(size):
    compact = low_memory()
    scale = min(1.0, 2160 / max(size))
    W, H = [max(64, round(s * scale / 8) * 8) for s in size]

    def spans(s):
        if compact and s > 832:
            # Work in 8-pixel units. At least 144 pixels overlap. The full
            # 2160px synthesis canvas and native Cycles resolution stay intact.
            units, overlap = s // 8, 18
            stride = 104 - overlap
            count = (units - overlap + stride - 1) // stride
            step = (units - overlap + count - 1) // count
            length = step + overlap
            return [(8 * start, 8 * (start + length))
                    for start in (min(i * step, units - length) for i in range(count))]
        if s <= 1184:
            return [(0, s)]
        t = ((s + 184) // 16) * 8
        return [(0, t), (s - t, s)]

    xs, ys = spans(W), spans(H)
    return (W, H), [(l, t, r, b) for t, b in ys for l, r in xs]


def synthesize(pipe, job):
    import torch

    base = layer(job, "base")
    ink = mask(job, base.size)
    work, boxes = layout(base.size)
    # Clear artwork before any resampling, including antialias coverage.
    protected = ink.filter(ImageFilter.MaxFilter(5))
    base.paste((147, 144, 138), (0, 0, *base.size), protected)
    src = base.resize(work, Image.Resampling.LANCZOS)
    src.save(job / "input.png", compress_level=1)
    style = (job / "style.txt").read_text(encoding="utf-8")[:160]
    settings = []
    embeddings = None
    for i, box in enumerate(boxes):
        tile = src.crop(box)
        a = np.asarray(tile)
        gray = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 42, 105)
        control = Image.fromarray(edges).convert("RGB")
        prompt = (
            "RAW editorial architectural photograph, real built interior, diffuse bounced daylight, gentle falloff of window light, subtle reflections, tactile surfaces, fine grain of wood, natural micro shadows, clean straight verticals, "
            + style
        )
        opts = dict(
            strength=0.55,
            controlnet_conditioning_scale=0.91,
            num_inference_steps=18,
            guidance_scale=5.4,
        )
        seed = 17921 + i
        print("SDXL", job.name, i + 1, len(boxes), tile.size, flush=True)

        def on_step(pipeline, step, timestep, values):
            print(
                "FORM_STAGE infer",
                i,
                len(boxes),
                step + 1,
                pipeline.num_timesteps,
                flush=True,
            )
            return values

        print("FORM_STAGE infer", i, len(boxes), 0, 1, flush=True)
        with torch.inference_mode():
            if embeddings is None:
                negative = "CGI, illustration, video game, plastic, people, typography, clutter, new furniture, harsh bloom, warped edges, grainy, watermark"
                if hasattr(pipe, "encode_prompt"):
                    # The prompt, negative prompt and CFG are shared by every tile.
                    pos, neg, pooled, pooled_neg = pipe.encode_prompt(
                        prompt=prompt,
                        negative_prompt=negative,
                        device=pipe._execution_device,
                        do_classifier_free_guidance=True,
                    )
                    embeddings = dict(
                        prompt_embeds=pos,
                        negative_prompt_embeds=neg,
                        pooled_prompt_embeds=pooled,
                        negative_pooled_prompt_embeds=pooled_neg,
                    )
                else:
                    embeddings = dict(prompt=prompt, negative_prompt=negative)
            out = pipe(
                **embeddings,
                callback_on_step_end=on_step,
                image=tile,
                control_image=control,
                width=tile.width,
                height=tile.height,
                generator=torch.Generator(device="cpu").manual_seed(seed),
                **opts,
            ).images[0]
        # A uniform sky or wall can collapse to a flat color. A zero delta
        # keeps the physical plate and fades smoothly into a good neighbor.
        fallback = bool(np.asarray(out.convert("L")).std() < 3)
        if fallback:
            if (job / "mps-half").exists() and np.asarray(out).max() == 0:
                raise FloatingPointError("Black MPS tile")
            print("Keeping physical tile", i + 1, flush=True)
            out = tile
        out.save(job / f"tile-{i}.png", compress_level=1)
        settings.append(dict(seed=seed, box=box, preserved=fallback, **opts))
    (job / "tiles.json").write_text(json.dumps(settings, indent=2))


def composite(job):
    """Transfer generated light/finish to the original pixels; never warp the plate."""
    base = np.asarray(layer(job, "base"))
    h, w = base.shape[:2]
    ink = np.asarray(mask(job, (w, h))) > 0
    small = np.asarray(layer(job, "input"))
    (W, H), boxes = layout((w, h))
    if small.shape[:2] != (H, W):
        raise ValueError("AI input size mismatch")
    surface = cv2.imdecode(
        np.fromfile(job / "surface.png", dtype="u1"), cv2.IMREAD_UNCHANGED
    )
    if surface is None or surface.shape != (h, w, 3) or surface.dtype != np.uint16:
        raise ValueError("Missing native 16-bit geometry")
    ids = surface[:, :, 2].copy()
    depth = surface[:, :, 1].copy()
    del surface
    k = np.ones((3, 3), "u1")

    def span(a):
        return cv2.dilate(a, k) - cv2.erode(a, k)

    native_edges = cv2.Canny(cv2.cvtColor(base, cv2.COLOR_RGB2GRAY), 54, 132)
    # A slope on a continuous surface isn't a depth discontinuity.
    boundary = (span(ids) > 0) | (span(depth) > 110) | (native_edges > 0)
    hard = cv2.dilate(boundary.astype("u1"), k) > 0
    hard |= cv2.dilate(ink.astype("u1"), k, iterations=4) > 0
    distance = cv2.distanceTransform((~hard).astype("u1"), cv2.DIST_L2, 3)
    alpha = np.minimum(1.0, distance / max(2, w / 900))
    del distance, depth

    def edges(a):
        return cv2.Canny(
            cv2.GaussianBlur(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), (3, 3), 0), 30, 83
        )

    def window(n):
        x = np.minimum(np.arange(n) + 1, np.arange(n, 0, -1))
        return np.sin(np.minimum(1, x / 95) * np.pi / 2).astype("f") ** 2

    acc = np.zeros((H, W, 3), "f")
    weights = np.zeros((H, W), "f")
    for i, (x, y, r, b) in enumerate(boxes):
        patch = np.s_[y:b, x:r]
        a = small[patch]
        g = np.asarray(layer(job, f"tile-{i}"))
        if a.shape != g.shape:
            raise ValueError("Bad tile")
        # Reject generated contours unsupported by the source geometry.
        new = (edges(g) > 0) & (cv2.dilate(edges(a), k, iterations=2) == 0)
        danger = cv2.GaussianBlur(
            cv2.dilate(new.astype("f"), k, iterations=4), (0, 0), 2
        )
        diff = g.astype("f") - a
        low = cv2.GaussianBlur(diff, (0, 0), 8)
        micro = diff - cv2.GaussianBlur(diff, (0, 0), 1.25)
        detail = diff - low - micro
        gain = (
            np.clip(low, -39, 39) * 0.88
            + np.clip(detail, -24, 24) * 0.85
            + np.clip(micro, -13, 13) * 0.65
        )
        lum = cv2.cvtColor(gain, cv2.COLOR_RGB2GRAY)[:, :, None]
        gain = lum + np.clip((gain - lum) * 0.76, -11, 11)
        wt = window(b - y)[:, None] * window(r - x)[None, :]
        weights[patch] += wt
        acc[patch] += gain * ((1 - danger) * wt)[:, :, None]
    if weights.min() <= 0:
        raise ValueError("Incomplete overlap")
    delta = acc / weights[:, :, None]
    # A diffusion model sometimes invents grout lines. Keep the native floor
    # texture and use only broad, same-material illumination on hard flooring.
    materials = json.loads((job / "materials.json").read_text(encoding="utf8"))
    is_floor = np.array(
        [False]
        + [
            bool(re.search(r"floor|tile|porcelain|바닥|타일|마루", m["name"], re.I))
            for m in materials
        ]
    )
    floor = is_floor[ids]
    coarse = None
    if floor.any():
        scale = (max(1, W // 6), max(1, H // 6))
        support = cv2.resize(floor.astype("f"), scale, interpolation=cv2.INTER_AREA)
        weighted = (
            cv2.resize(delta, scale, interpolation=cv2.INTER_AREA) * support[:, :, None]
        )
        blurred = cv2.GaussianBlur(weighted, (0, 0), 5)
        density = cv2.GaussianBlur(support, (0, 0), 5)
        coarse = cv2.resize(
            blurred / np.maximum(density[:, :, None], 0.12),
            (W, H),
            interpolation=cv2.INTER_LINEAR,
        )
    result = base.copy()
    # Bound native memory use. Global pixel centres stay identical across bands.
    map_x = (np.arange(w, dtype="f") + 0.5) * (W / w) - 0.5
    for top in range(0, h, 384):
        bot = min(h, top + 384)
        yy = (np.arange(top, bot, dtype="f") + 0.5) * (H / h) - 0.5
        u, v = np.meshgrid(map_x, yy)
        change = cv2.remap(
            delta, u, v, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
        )
        if coarse is not None and floor[top:bot].any():
            light = cv2.remap(
                coarse, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
            )
            select = floor[top:bot]
            change[select] = np.clip(light[select], -18, 18)
        result[top:bot] = np.clip(
            np.rint(base[top:bot] + change * alpha[top:bot, :, None]), 0, 255
        ).astype("u1")
    result[hard] = base[hard]
    with (job / "detail.png").open("xb") as f:
        Image.fromarray(result).save(f, "PNG", compress_level=2)
    saved = np.asarray(layer(job, "detail"))
    changed = (saved != base).any(2)
    if changed[hard].any():
        raise ValueError("Boundary or print changed")
    settings = json.loads((job / "tiles.json").read_text())
    preserved = sum(bool(t.get("preserved")) for t in settings)
    stats = {
        "ai": "offline SDXL + ControlNet Canny"
        if changed.any()
        else "Cycles (no AI changes)",
        "preserved_tiles": preserved,
        "size": [w, h],
        "synthesis_size": [W, H],
        "tiles": len(boxes),
        "floor_pixels": int(floor.sum()),
        "protected_print_pixels": int(ink.sum()),
        "changed_print_pixels": int(changed[ink].sum()),
        "locked_pixels": int(hard.sum()),
        "changed_locked_pixels": int(changed[hard].sum()),
        "changed_pixels": int(changed.sum()),
    }
    (job / "photo.json").write_text(json.dumps(stats, indent=2))
    print(stats, flush=True)


def main():
    if sys.argv[2] == "infer":
        from ai_worker import load_pipeline

        pipe = load_pipeline(
            native_attention=True, half_marker=Path(sys.argv[3]) / "mps-half"
        )
        for path in sys.argv[3:]:
            synthesize(pipe, Path(path))
    else:
        for path in sys.argv[3:]:
            composite(Path(path))


if __name__ == "__main__":
    main()
