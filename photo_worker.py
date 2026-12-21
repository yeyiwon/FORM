"""Offline SDXL lighting and surface synthesis for high-resolution Cycles plates."""

import json
import sys
from pathlib import Path
from form_memory import low_memory
from preservation import preflight, fingerprint, geometry, read, validate_pixels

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
            return [
                (8 * start, 8 * (start + length))
                for start in (min(i * step, units - length) for i in range(count))
            ]
        if s <= 1184:
            return [(0, s)]
        t = ((s + 184) // 16) * 8
        return [(0, t), (s - t, s)]

    xs, ys = spans(W), spans(H)
    return (W, H), [(l, t, r, b) for t, b in ys for l, r in xs]


def synthesize(pipe, job):
    import torch

    (job / "source-lock.json").write_text(json.dumps(fingerprint(job)))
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
    hard, artwork, ids, obj, evidence = geometry(job, base, ink)
    settings = read(job, "tiles.json")
    if [tuple(t["box"]) for t in settings] != boxes:
        raise ValueError("Unexpected inference grid")
    # A tile is a lighting suggestion, never a source of output pixels.
    # Suppress unsupported edges before accumulating per-surface statistics.
    light = np.zeros((H, W), "f")
    weight = np.zeros_like(light)
    native = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    for i, (x, y, r, b) in enumerate(boxes):
        if settings[i]["preserved"]:
            continue
        patch = np.s_[y:b, x:r]
        tile = np.asarray(layer(job, f"tile-{i}", "L"))
        source = native[patch]
        if source.shape != tile.shape:
            raise ValueError("Bad tile")
        contours = cv2.Canny(tile, 35, 92)
        reject = cv2.dilate(contours, np.ones((9, 9), "u1")) > 0
        residual = tile.astype("f") - source
        ok = ~reject & (np.abs(residual) <= 45)
        light[patch] += np.clip(residual, -16, 16) * ok
        weight[patch] += ok

    # Compute a single offset for each (placement, material). Even a
    # plausible generated door or book never contributes its spatial pattern.
    def shrink(a):
        return cv2.resize(a, (W, H), interpolation=cv2.INTER_NEAREST_EXACT)

    selected = (weight > 0) & (shrink(hard.astype("u1")) == 0)
    key = shrink(obj).astype("u4") * 65536 + shrink(ids).astype("u4")
    values = light[selected] / weight[selected]
    keys, index, counts = np.unique(
        key[selected], return_inverse=True, return_counts=True
    )
    gains = np.bincount(index.ravel(), weights=values) / np.maximum(1, counts)
    gains = np.clip(gains * 0.65, -10, 10)
    gains[counts < 48] = 0
    # Flat tile fallback, black, and near-clipped values stay on the plate.
    support = np.zeros((H, W), "u1")
    for tile in settings:
        if not tile["preserved"]:
            x, y, r, b = tile["box"]
            support[y:b, x:r] = 1
    hard |= cv2.resize(support, (w, h), interpolation=cv2.INTER_NEAREST_EXACT) == 0
    hard |= (base.min(axis=2) < 10) | (base.max(axis=2) > 245)
    fade = cv2.distanceTransform((~hard).astype("u1"), cv2.DIST_L2, 3)
    fade = np.minimum(fade / max(10, w / 320), 1)
    result = base.copy()
    if len(keys):
        for top in range(0, h, 256):
            part = np.s_[top : top + 256, :]
            key = obj[part].astype("u4") * 65536 + ids[part].astype("u4")
            ix = np.minimum(np.searchsorted(keys, key), len(keys) - 1)
            delta = np.rint(gains[ix] * (keys[ix] == key) * fade[part]).astype("i2")
            result[part] = (base[part] + delta[:, :, None]).astype("u1")
    validate_pixels(base, result, hard)
    Image.fromarray(hard.astype("u1") * 255).save(
        job / "protected.png", compress_level=1
    )
    with (job / "candidate.png").open("xb") as f:
        Image.fromarray(result).save(f, "PNG", compress_level=2)
    saved = np.asarray(layer(job, "candidate"))
    validate_pixels(base, saved, hard)
    if not np.array_equal(result, saved) or fingerprint(job) != read(
        job, "source-lock.json"
    ):
        raise ValueError("Source or output changed during rendering")
    changed = (saved != base).any(2)
    preserved = sum(bool(t["preserved"]) for t in settings)
    evidence["observed"]["surface_offsets"] = int(
        np.count_nonzero(np.abs(gains) >= 0.5)
    )
    stats = dict(
        ai="offline SDXL + ControlNet Canny"
        if changed.any()
        else "Cycles (no AI changes)",
        preserved_tiles=preserved,
        size=[w, h],
        synthesis_size=[W, H],
        tiles=len(boxes),
        protected_print_pixels=int(ink.sum()),
        changed_print_pixels=int(changed[ink].sum()),
        changed_artwork_pixels=int(changed[artwork].sum()),
        locked_pixels=int(hard.sum()),
        changed_locked_pixels=int(changed[hard].sum()),
        changed_pixels=int(changed.sum()),
        evidence=evidence,
        verification=dict(
            projection="PASS",
            pixel_locks="PASS",
            contour_limit="PASS",
            human_photo_quality="UNKNOWN",
            semantic_inventory="UNKNOWN",
        ),
        input_hashes=read(job, "source-lock.json"),
    )
    (job / "photo.json").write_text(json.dumps(stats, indent=2))
    (job / "candidate.png").rename(job / "detail.png")
    print("PASS projection and protected pixels", stats["locked_pixels"], flush=True)


def main():
    if sys.argv[2] == "infer":
        from ai_worker import load_pipeline

        for path in sys.argv[3:]:
            preflight(Path(path))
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
