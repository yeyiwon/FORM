import hashlib
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from form_progress import Progress

vendor = Path(__file__).resolve().parent / "vendor"
if vendor.is_dir():
    sys.path.insert(0, str(vendor))

root = Path(__file__).resolve().parent
token = secrets.token_hex(24)
lock = threading.Lock()
cache = tempfile.TemporaryDirectory()
folder = Path(cache.name)

session = {"id": ""}
current = None


def convert(src, dest, progress=None):
    from studio_cli import worker

    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command.extend(["-EsB", str(root / "start.py")])
    worker(command + ["--convert", str(src), str(dest)], 600, progress, quiet=True)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(90)

    def log_message(self, *args):
        pass

    def headers_for(self, n, mime, metadata=None):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(n))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Scene", session.get("id", ""))
        if metadata and "verification" in metadata and self.headers.get("X-With-Report") == "1":
            self.send_header("X-Report-Length", str(len(self.report_bytes)))
        if metadata and metadata.get("interior_ceiling"):
            self.send_header("X-Interior-Ceiling", "1")
        if metadata and metadata.get("reused"):
            self.send_header("X-Reused", "1")
        if metadata and "preserved_tiles" in metadata:
            self.send_header("X-Original-Tiles", str(metadata["preserved_tiles"]))
            self.send_header("X-AI-Changes", str(metadata["changed_pixels"]))
        self.end_headers()

    def do_GET(self):

        if self.path != "/" + token or self.headers.get("Host") != self.server.address:
            return self.send_error(404)
        if "X-Progress" in self.headers:
            task = current
            if (
                self.headers.get("X-Local") != "1"
                or not task
                or not task.key
                or task.key != self.headers["X-Progress"]
            ):
                return self.send_error(404)
            data = json.dumps(task.snapshot()).encode()
            self.headers_for(len(data), "application/json")
            self.wfile.write(data)
            return
        data = (root / "View.html").read_bytes()
        self.headers_for(len(data), "text/html; charset=utf-8")
        self.wfile.write(data)

    def do_POST(self):
        global current
        if (
            self.path != "/" + token
            or self.headers.get("Host") != self.server.address
            or self.headers.get("Origin") != "http://" + self.server.address
            or self.headers.get("X-Local") != "1"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_error(400)
        if not 0 < n <= 512 * 1024**2:
            return self.send_error(413)
        if not lock.acquire(timeout=0.5):
            return self.send_error(423)
        try:
            current = progress = Progress(self.headers.get("X-Job", "")[:64], n)
            if self.headers.get("X-Frame"):
                if n > 4096 or session["id"] != self.headers["X-Frame"]:
                    return self.send_error(409)

                from mesh import bake
                from render import frame

                try:
                    camera = json.loads(self.rfile.read(n))
                    if camera.get("ai") is True:
                        camera["photoAI"] = True
                    cycles = vendor.is_dir() or camera.get("engine") == "cycles" or camera.get("ai") is True
                    progress.render(camera, cycles)
                    if cycles:
                        from studio_cli import render_browser, RenderCache, gpu_slot

                        metadata = {}
                        if "cache" not in session:
                            session["cache"] = RenderCache(folder)
                        with gpu_slot():
                            png = render_browser(
                                folder / "source.glb",
                                camera,
                                metadata,
                                progress,
                                session["cache"],
                            )
                        progress("send")
                        # Keep the PNG API for existing clients. The bundled viewer
                        # requests a length-prefixed report in the same response.
                        self.report_bytes = b""
                        if "verification" in metadata and self.headers.get("X-With-Report") == "1":
                            self.report_bytes = json.dumps(metadata, allow_nan=False).encode()
                        mime = "application/octet-stream" if self.report_bytes else "image/png"
                        self.headers_for(len(png)+len(self.report_bytes), mime, metadata)
                        if self.report_bytes:
                            self.wfile.write(self.report_bytes)
                        self.wfile.write(png)
                        return
                    work = folder / "work"
                    if not (work / "ready").exists():
                        work.mkdir(exist_ok=True)
                        bake(folder / "source.glb", work)
                        (work / "ready").touch()
                    progress("light")
                    png = frame(folder, camera)
                    progress("send")
                except BlockingIOError:
                    return self.send_error(423)
                except Exception as err:
                    print("Render failed", type(err).__name__, flush=True)
                    return self.send_error(422)
                self.headers_for(len(png), "image/png")
                self.wfile.write(png)
                return
            with tempfile.TemporaryDirectory() as d:
                src = Path(d) / "scene.skp"
                dest = Path(d) / "scene.glb"
                digest = hashlib.sha256()
                with src.open("wb") as f:
                    while n:
                        b = self.rfile.read(min(n, 1048576))
                        if not b:
                            return
                        digest.update(b)
                        f.write(b)
                        n -= len(b)
                if src.stat().st_size < 32:
                    return self.send_error(422)
                if session.get("digest") != digest.digest():
                    try:
                        convert(src, dest, progress)
                    except subprocess.SubprocessError:
                        return self.send_error(422)
                    for name in ("work", "baked", "plate"):
                        if (folder / name).is_dir():
                            shutil.rmtree(folder / name)
                    dest.replace(folder / "source.glb")
                    session.pop("cache", None)
                    session.update(digest=digest.digest())
                else:
                    progress("reuse")
                dest = folder / "source.glb"
                session.update(id=secrets.token_hex(16))
                progress("send")
                self.headers_for(dest.stat().st_size, "model/gltf-binary")
                with dest.open("rb") as f:
                    shutil.copyfileobj(f, self.wfile)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except OSError:
            print("파일 처리 오류 · 임시 공간 및 권한을 확인하세요.")
            self.send_error(500)
        finally:
            current = None
            lock.release()


class Local(ThreadingHTTPServer):
    daemon_threads = False

    def handle_error(self, *args):
        print("요청 처리 실패 · 다시 시도하세요.", flush=True)


def launch():
    import http.client

    try:
        server = Local(("127.0.0.1", 0), Handler)
    except OSError as exc:
        print(
            "로컬 포트를 열 수 없습니다. 오류",
            exc.errno,
            "· 실행 환경의 제한을 확인하세요. 네트워크 보안 설정은 변경하지 마세요.",
        )
        return 1
    with server:
        server.address = "127.0.0.1:" + str(server.server_port)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            conn = http.client.HTTPConnection(
                "127.0.0.1", server.server_port, timeout=5
            )
            try:
                conn.request("GET", "/" + token)
                resp = conn.getresponse()
                if resp.status != 200 or b"<!doctype html>" not in resp.read()[:30]:
                    raise OSError()
            except (OSError, http.client.HTTPException):
                print("첫 화면 응답 실패 · 다시 실행하세요.")
                return 1
            finally:
                conn.close()
            url = "http://" + server.address + "/" + token
            print(
                "서버 준비 완료 · 화면이 안 열리면 아래 주소를 이 PC 브라우저에 붙여 넣으세요. 주소 공유 금지.",
                url,
                "R 입력 후 Enter로 다시 열기 · Q 입력 후 Enter로 종료",
                sep="\n",
                flush=True,
            )

            def open_tab():
                try:
                    if not webbrowser.open(url):
                        print("브라우저 직접 열기가 필요합니다.")
                except Exception:
                    print("브라우저 실행 실패 · 위 주소를 사용하세요.")

            while True:
                if "--headless" not in sys.argv:
                    threading.Thread(target=open_tab, daemon=True).start()
                while True:
                    try:
                        cmd = input().strip().lower()
                    except EOFError:
                        return 0
                    if cmd == "q":
                        return 0
                    if cmd == "r":
                        break
        except KeyboardInterrupt:
            return 0
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    import multiprocessing

    if sys.stdout is not None:
        sys.stdout.reconfigure(errors="replace")
    multiprocessing.freeze_support()
    try:
        if sys.argv[1:2] == ["--convert"]:
            del sys.argv[1]
            import convert  # noqa: F401
        elif sys.argv[1:] and sys.argv[1] != "--headless":
            from studio_cli import main

            try:
                main(convert)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                print("FORM:", exc, file=sys.stderr)
                sys.exit(1)
        else:
            sys.exit(launch())
    finally:
        cache.cleanup()
