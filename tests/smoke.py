"""Exercise the same private HTTP interface as the browser, with a generated SKP."""

import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import openskp
from PIL import Image


def run():
    command = sys.argv[1:] or [sys.executable, "start.py"]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "작업 공간.skp"
        model = openskp.create()
        model.add_face([(0, 0, 0), (96, 0, 0), (96, 96, 0), (0, 96, 0)])
        model.add_face([(0, 96, 0), (96, 96, 0), (96, 96, 80), (0, 96, 80)])
        model.save(str(path))
        data = path.read_bytes()
    with subprocess.Popen(
        [*command, "--headless"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env={**os.environ, "PYTHONUTF8": "1"},
    ) as server:
        try:
            url = urlsplit(
                next(
                    line.strip().decode("ascii")
                    for line in server.stdout
                    if line.startswith(b"http://")
                )
            )
            # Drain Blender output while the parent waits for HTTP responses.
            reader = threading.Thread(target=server.stdout.read, daemon=True)
            reader.start()
            assert url.hostname == "127.0.0.1"
            headers = {"X-Local": "1", "Origin": "http://" + url.netloc}

            def request(method, body=None, extra=None, path=url.path):
                with closing(
                    http.client.HTTPConnection(
                        url.hostname,
                        url.port,
                        timeout=1800 if os.getenv("FORM_TEST_PHOTO") else 90,
                    )
                ) as conn:
                    conn.request(method, path, body, {**headers, **(extra or {})})
                    response = conn.getresponse()
                    return (
                        response.status,
                        response.getheader("X-Scene"),
                        response.read(),
                    )

            assert request("GET", path="/")[0] == 404
            assert b"<!doctype html>" in request("GET")[2]
            assert request("POST", data, {"Origin": "null"})[0] == 403
            assert request("POST", b"invalid")[0] == 422
            print("PASS invalid input", flush=True)
            code, scene, glb = request("POST", data)
            assert code == 200 and glb.startswith(b"glTF") and scene, code
            print("PASS SKP import", flush=True)
            args = dict(
                width=192,
                height=128,
                samples=4,
                eye=[1, 2, 3],
                forward=[0, -0.4, -1],
                right=[1, 0, 0],
                day=1,
                lamps=1,
                fov=56,
            )
            if os.getenv("FORM_TEST_PHOTO"):
                args.update(photoAI=True, ai=True, engine="cycles")
            frame = json.dumps(args)
            assert request("POST", frame, {"X-Frame": "stale"})[0] == 409
            status, _, png = request("POST", frame, {"X-Frame": scene})
            assert status == 200
            im = Image.open(io.BytesIO(png))
            assert (
                im.size == (192, 128)
                and sum(bool(v) for v in im.convert("L").histogram()) > 5
            )
            if os.getenv("FORM_TEST_PHOTO"):
                status, _, combined = request(
                    "POST", frame, {"X-Frame": scene, "X-With-Report": "1"}
                )
                assert status == 200 and combined.endswith(png)
                report = json.loads(combined[: -len(png)])
                assert (
                    report["verification"]["pixel_locks"] == "PASS" and report["reused"]
                )
                assert report["evidence"]["observed"]["camera"]["frame"] == [192, 128]
                assert report["changed_pixels"] == 0, (
                    "Unlabeled surfaces must remain unchanged"
                )
                print(
                    "PASS SKP to protected PNG, unknown materials and cached report",
                    flush=True,
                )
            assert request("POST", data)[1] != scene
            assert request("POST", frame, {"X-Frame": scene})[0] == 409
            print("PASS SKP conversion, rendering, session isolation and invalid input")
        finally:
            if server.poll() is None:
                server.stdin.write(b"q\n")
                server.stdin.close()
                server.wait(timeout=15)


if __name__ == "__main__":
    run()
