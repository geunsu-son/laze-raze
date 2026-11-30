"""Small standard-library development server for the Laze / Raze prototypes."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import errno
import mimetypes
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parent
HOST = "0.0.0.0"
PORT = 8789

mimetypes.add_type("text/html", ".html")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("image/png", ".png")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("application/json", ".json")


class PlannerHandler(SimpleHTTPRequestHandler):
    """Serve project files and fall back to the app shell for client routes."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_head(self):
        requested_path = unquote(urlsplit(self.path).path)
        relative = requested_path.lstrip("/")
        candidate = (ROOT / relative).resolve()
        try:
            candidate.relative_to(ROOT)
        except ValueError:
            self.send_error(404, "File not found")
            return None

        if candidate.is_file():
            return super().send_head()

        suffix = Path(requested_path).suffix.lower()
        if suffix:
            self.send_error(404, "File not found")
            return None

        index = ROOT / "index.html"
        if not index.is_file():
            self.send_error(404, "File not found")
            return None
        try:
            source = index.open("rb")
        except OSError:
            self.send_error(404, "File not found")
            return None
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(index.stat().st_size))
        self.end_headers()
        return source

def main():
    try:
        server = ThreadingHTTPServer((HOST, PORT), PlannerHandler)
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            raise SystemExit(f"Port {PORT} is already in use. Stop the other server and try again.") from error
        raise
    print(f"Laze / Raze Planner listening on http://{HOST}:{PORT} and http://127.0.0.1:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
