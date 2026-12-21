"""No downloads or model inference. Simulate one flat tile and a fully flat run."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import tempfile
import json
import sys

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from photo_worker import synthesize, composite


def check(all_flat):
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp)
        base = np.tile(np.arange(1280, dtype="u2") // 12 + 70, (256, 1)).astype("u1")
        Image.fromarray(base).convert("RGB").save(job / "base.png")
        cv2.imwrite(str(job / "surface.png"), np.zeros((256, 1280, 3), dtype="uint16"))
        (job / "style.txt").write_text("birch")
        (job / "materials.json").write_text("[]")

        def fake_pipeline(image, generator, **kwargs):
            if all_flat or generator == 17921:
                out = Image.new("RGB", image.size, "#808080")
            else:
                out = image.point(lambda p: p + 8)
            return SimpleNamespace(images=[out])

        torch = SimpleNamespace(
            inference_mode=nullcontext,
            Generator=lambda **kw: SimpleNamespace(manual_seed=lambda n: n),
        )
        with patch.dict(sys.modules, torch=torch):
            synthesize(fake_pipeline, job)
        composite(job)
        report = json.loads((job / "photo.json").read_text())
        assert report["preserved_tiles"] == (2 if all_flat else 1)
        assert report["changed_pixels"] == 0 if all_flat else report["changed_pixels"] > 0
        out = np.asarray(Image.open(job / "detail.png"))
        assert np.array_equal(out[:, :450, 0], base[:, :450])
        if all_flat:
            assert report["ai"] == "Cycles (no AI changes)"
        else:
            assert np.all(out[:, -450:, 0] == base[:, -450:] + 7)


if __name__ == "__main__":
    check(False)
    check(True)
    print("PASS flat tile retention and reporting")
