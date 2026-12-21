"""No downloads or model inference. Simulate one flat tile and a fully flat run."""

from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import tempfile
import json
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from photo_worker import synthesize, composite
from test_preservation import fixture


def check(all_flat):
    with tempfile.TemporaryDirectory() as tmp:
        job = Path(tmp)
        fixture(job)
        base = np.tile(np.arange(1280, dtype="u2") // 12 + 70, (256, 1)).astype("u1")
        Image.fromarray(base).convert("RGB").save(job / "base.png")
        (job / "style.txt").write_text("birch")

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
        assert (
            report["changed_pixels"] == 0 if all_flat else report["changed_pixels"] > 0
        )
        out = np.asarray(Image.open(job / "detail.png"))
        assert np.array_equal(out[:, :450, 0], base[:, :450])
        if all_flat:
            assert report["ai"] == "Cycles (no AI changes)"
        else:
            assert np.all(out[:, -450:, 0] == base[:, -450:] + 5)


if __name__ == "__main__":
    check(False)
    check(True)
    print("PASS flat tile retention and reporting")


def check_memory():
    import form_memory
    from photo_worker import layout

    for ram, compact in [(16, True), (48, False)]:
        with (
            patch("form_memory.physical_bytes", return_value=ram * 1024**3),
            patch.dict("os.environ", FORM_LOW_MEMORY="0"),
        ):
            assert form_memory.low_memory() is compact
            for size in (
                (3840, 2560),
                (2560, 3840),
                (7680, 4320),
                (192, 128),
                (840, 840),
            ):
                (w, h), boxes = layout(size)
                used = np.zeros((h, w), dtype=bool)
                for x, y, r, b in boxes:
                    assert not any(a % 8 for a in (x, y, r, b))
                    assert 0 <= x < r <= w and 0 <= y < b <= h
                    assert max(b - y, r - x) <= (832 if compact else 1184)
                    used[y:b, x:r] = True
                assert used.all()
                if size == (3840, 2560):
                    assert (w, h) == (2160, 1440)
                    assert len(boxes) == (6 if compact else 4)
    print("PASS 16GB / 48GB photo coverage, 4K, 8K, portrait and small images")


if __name__ == "__main__":
    check_memory()
