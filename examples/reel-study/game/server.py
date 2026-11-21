"""Serves the game page and its read-only JSON API (see web/api.md). python server.py [--port 4110]"""
from __future__ import annotations

import argparse
import json
import mimetypes
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import service  # noqa: E402
from service import ApiError  # noqa: E402
from ledger import HERE  # noqa: E402

WEB = HERE / "web" / "index.html"


class Handler(BaseHTTPRequestHandler):
    server_version = "ReelGame/1"

    def log_message(self, fmt, *args):  # noqa: A003
        sys.stderr.write("%s %s\n" % (self.command, self.path))

    def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _not_found(self, msg: str = "not found") -> None:
        self._json({"error": msg}, 404)

    def _query(self) -> dict:
        return {k: v[0] for k, v in parse_qs(urlsplit(self.path).query, keep_blank_values=True).items()}

    def do_GET(self):  # noqa: N802
        path = unquote(urlsplit(self.path).path)
        try:
            if path in ("/", "/index.html"):
                try:
                    body = Path(WEB).read_bytes()
                except OSError:
                    return self._not_found("no page")
                return self._send(200, body, "text/html; charset=utf-8")
            if path.startswith("/shots/"):
                return self._shot(path)
            if path.startswith("/videos/"):
                return self._video(path)
            if path.startswith("/api/"):
                try:
                    return self._api(path)
                except ApiError as e:
                    return self._json(e.payload(), e.status)
            return self._not_found()
        except Exception as exc:  # noqa: BLE001
            self._json({"error": str(exc)}, 500)

    def _api(self, path: str) -> None:
        parts = path[len("/api/"):].strip("/").split("/")
        if parts and parts[0] == "jobs":
            if parts == ["jobs"]:
                return self._json(service.jobs())
            if len(parts) == 2:
                return self._json(service.job(parts[1]))
            return self._not_found()
        if parts and parts[0] == "scripts":
            if parts == ["scripts"]:
                return self._json(service.scripts())
            if len(parts) == 2:
                return self._json(service.script(parts[1]))
            return self._not_found()
        if parts == ["queue"]:
            return self._json(service.queue_info())
        if parts == ["wanted"]:
            return self._json(service.wanted())
        if parts == ["playbook"]:
            return self._json(service.playbook(self._query().get("format") or None))
        if len(parts) == 3 and parts[0] == "reels" and parts[2] in ("anatomy", "advice"):
            return self._json(service.reel_file(parts[1], parts[2]))
        if parts == ["overview"]:
            return self._json(service.overview())
        if parts == ["entries"]:
            return self._json(service.entries())
        if parts == ["performance"]:
            return self._json(service.performance(self._query().get("metric") or None))
        if len(parts) == 2 and parts[0] == "entries":
            return self._json(service.entry(parts[1]))
        if len(parts) == 2 and parts[0] == "reels":
            return self._json(service.reel(parts[1]))
        self._not_found()

    def _body_json(self, optional: bool = False):
        """The JSON object in the request body, or None after sending a 400."""
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if size > service.MAX_SCRIPT_BODY:
            left = min(size, 8 * 1024 * 1024)   # read what was sent so the client sees the answer, not a reset
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
            self._json({"error": "that is too much text (200 KB at most)"}, 400)
            return None
        raw = self.rfile.read(size) if size > 0 else b""
        if not raw.strip():
            if optional:
                return {}
            self._json({"error": "nothing was sent"}, 400)
            return None
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json({"error": "the request was not valid JSON"}, 400)
            return None
        if not isinstance(body, dict):
            self._json({"error": "the request must be a JSON object"}, 400)
            return None
        return body

    def _video(self, path: str) -> None:
        f = service.video_file(path[len("/videos/"):])
        if f is None:
            return self._not_found()
        size = f.stat().st_size
        ctype = service.VIDEO_TYPES.get(f.suffix.lower()) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"^bytes=(\d*)-(\d*)$", rng.strip())
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(f, "rb") as fh:
                fh.seek(start)
                left = length
                while left > 0:
                    chunk = fh.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _shot(self, path: str) -> None:
        parts = path[len("/shots/"):].split("/")
        if len(parts) != 3:
            return self._not_found()
        f = service.shot_file(*parts)
        if f is None:
            return self._not_found()
        try:
            body = f.read_bytes()
        except OSError:
            return self._not_found()
        self._send(200, body, "image/jpeg", "max-age=3600")

    def do_POST(self):  # noqa: N802
        try:
            try:
                self._post()
            except ApiError as e:
                self._json(e.payload(), e.status)
        except Exception as exc:  # noqa: BLE001
            self._json({"error": str(exc)}, 500)

    def _post(self) -> None:
        url = urlsplit(self.path)
        path = url.path
        if path == "/api/sync":
            try:
                out = service.sync()
            except Exception as exc:  # noqa: BLE001
                return self._json({"ok": False, "error": str(exc)}, 500)
            return self._json({"ok": True, "built_at": out["built_at"]})
        if path == "/api/upload":
            return self._upload()
        parts = path.strip("/").split("/")
        if path == "/api/scripts":
            body = self._body_json()
            if body is None:
                return
            return self._json(service.new_script(body))
        if len(parts) == 4 and parts[:2] == ["api", "scripts"] and parts[3] == "versions":
            if not service.SCRIPT_RE.match(parts[2]):
                return self._not_found("no such script")
            body = self._body_json(optional=True)
            if body is None:
                return
            return self._json(service.new_version(parts[2], body))
        if path == "/api/links":
            body = self._body_json()
            if body is None:
                return
            return self._json(service.add_links(body.get("links")))
        if path in ("/api/research", "/api/anatomy", "/api/advice"):
            return self._json(service.start_task(path.rsplit("/", 1)[1]), 202)
        if len(parts) == 4 and parts[:2] == ["api", "jobs"] and parts[3] in ("start", "cancel", "discard", "details", "refresh"):
            if not service.JOB_RE.match(parts[2]) or service.read_job(parts[2]) is None:
                return self._not_found("no such job")
            if parts[3] == "details":
                body = self._body_json()
                if body is None:
                    return
                return self._json(service.job_details(parts[2], body))
            return self._json(service.job_action(parts[2], parts[3]))
        self._not_found()

    def _upload(self) -> None:
        q = self._query()
        filename = q.pop("filename", "")
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = 0
        name, ext, meta = service.check_upload(filename, size, q)
        tmp = service.upload_part()
        try:
            left = size
            with open(tmp, "wb") as fh:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        break
                    fh.write(chunk)
                    left -= len(chunk)
            if left > 0:
                tmp.unlink(missing_ok=True)
                return self._json({"error": "the upload was cut short"}, 400)
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            return self._json({"error": f"could not save the video: {exc}"}, 500)
        self._json(service.finish_upload(tmp, name, ext, meta))


def make_server(host: str = "127.0.0.1", port: int = 4110) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Reel game page and API")
    ap.add_argument("--port", type=int, default=4110)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args(argv)
    try:
        service.sync()
    except Exception as exc:  # noqa: BLE001
        print(f"could not rebuild the database, serving the existing one: {exc}")
    srv = make_server(a.host, a.port)
    print(f"serving on http://{a.host}:{srv.server_address[1]}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
