"""No GPU required. Verify milestones, warm cache isolation and worker limits."""

from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from form_progress import Progress
import studio_cli as cli

t = [0.0]
task = Progress("test", 1, clock=lambda: t[0])
cam = dict(
    width=3840,
    height=2560,
    samples=32,
    photoAI=True,
    ai=True,
    fov=56,
    eye=[0, 1, 0],
    forward=[0, 0, -1],
    right=[1, 0, 0],
    day=1,
    lamps=1,
)
task.render(cam, True)
last = 0
for mark in (
    "setup",
    "light",
    "samples Remaining: 00:32.56 | Rendered 0/4 Tiles, Sample 16/32",
    "samples Rendered 0/4 Tiles, Sample 32/32",
    "samples Rendered 1/4 Tiles, Sample 32/32",
    "samples Rendered 1/4 Tiles, Sample 3/32",
    "ink",
    "surface",
    "model",
    "infer 0 4 0 1",
    "infer 0 4 5 9",
    "infer 2 4 1 9",
    "compose",
    "send",
):
    t[0] += 1
    task(mark)
    state = task.snapshot()
    assert last <= state["percent"] < 100 and state["eta"] > 0, state
    last = state["percent"]
    if mark.startswith("samples"):
        assert "샘플" in state["label"] and task.fraction < 0.3
    if mark == "infer 2 4 1 9":
        assert "3/4" in state["label"] and "1/9" in state["label"]
assert last >= 95
with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    cache = cli.RenderCache(base)

    mask_hits = []

    def fake_run(job, camera, **kwargs):
        mask_hits.append((job / "surface.png").is_file())
        for name in (
            "render.png",
            "report.json",
            "surface.png",
            "normal.png",
            "ink.png",
        ):
            (job / name).write_bytes(b"ok")
        return b"image", {}

    with (
        patch("mesh.bake") as bake,
        patch.object(cli, "run", side_effect=fake_run) as run,
        patch.object(cli, "ai_runtime"),
        patch.object(cli, "photo_finish", return_value=b"png") as ai,
        patch.object(cli, "finish", return_value=(b"image", {})),
        patch.object(Path, "home", return_value=base),
    ):

        def render(**kwargs):
            meta = {}
            assert (
                cli.render_browser(base / "x", dict(cam, **kwargs), meta, cache=cache)
                == b"png"
            )
            return meta.get("reused")

        assert not render() and render()
        assert (bake.call_count, run.call_count, ai.call_count) == (1, 1, 1)
        assert not render(prompt="oak")
        assert (bake.call_count, run.call_count, ai.call_count) == (1, 1, 2)
        assert not render(fov=50) and not render(day=0) and not render(samples=64)
        assert (bake.call_count, run.call_count, ai.call_count) == (1, 4, 5)
        assert not render(samples=64, day=0.4, lamps=0.9, ev=-0.5)
        assert not render(samples=64, eye=[0, 4, 0])
        assert mask_hits == [False, False, False, False, True, False]
        with cli.gpu_slot():
            try:
                with cli.gpu_slot():
                    raise AssertionError("concurrent render accepted")
            except BlockingIOError:
                pass
        with cli.gpu_slot():
            pass
print(
    "PASS stage progress, ETA, scene cache, prompt-only rerun, invalidation and lock release"
)


# A real process can emit progress markers alongside a carriage-return-only
# tqdm status, and Blender can report samples for multiple tiles.
seen = []
cli.worker(
    [
        sys.executable,
        "-c",
        "print('stage\\rFORM_STAGE light',flush=True);"
        "print('render | Fra: 1 | Remaining: 00:05.50 | Rendered 1/4 Tiles, Sample 2/32');"
        "print('FORM_STAGE infer 0 4 5 9')",
    ],
    timeout=5,
    progress=seen.append,
)
assert (
    seen[0] == "light" and seen[1].startswith("samples ") and seen[2] == "infer 0 4 5 9"
)
print("PASS subprocess stage and sample stream")


# Only a failed accelerated inference may trigger a single FP32 retry.
def check_retry(half, fail_again=False):
    calls = []

    def fake_worker(command, timeout, progress, env):
        stage = command[-2]
        job = command[-1]
        calls.append((stage, env.get("FORM_MPS_FP32")))
        if stage == "infer":
            if half and len(calls) == 1:
                (job / "mps-half").touch()
            if len(calls) == 1 or fail_again:
                raise cli.subprocess.CalledProcessError(7, command)
        else:
            (job / "photo.json").write_text(
                cli.json.dumps(
                    dict(
                        verification=dict(
                            projection="PASS", pixel_locks="PASS", contour_limit="PASS"
                        ),
                        changed_locked_pixels=0,
                        changed_print_pixels=0,
                        changed_artwork_pixels=0,
                    )
                )
            )
            (job / "detail.png").write_bytes(b"image")

    with (
        tempfile.TemporaryDirectory() as d,
        patch.object(cli, "ai_runtime", return_value=(d, "python", {})),
        patch.object(cli, "worker", side_effect=fake_worker),
    ):
        try:
            assert cli.photo_finish(Path(d), b"base", {}, "") == b"image"
        except cli.subprocess.CalledProcessError:
            assert not half or fail_again
        else:
            assert half and not fail_again
        expected = [("infer", None)]
        if half:
            expected.append(("infer", "1"))
            if not fail_again:
                expected.append(("compose", None))
        assert calls == expected, calls


check_retry(True)
check_retry(True, True)
check_retry(False)
print("PASS bounded Metal fallback, failed retries and non-Metal errors")
