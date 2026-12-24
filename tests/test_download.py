import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ptissunspot.download import DownloadError, fetch

type Reply = tuple[int, bytes]


class ScriptedServer(HTTPServer):
    """Answers each request with the next scripted reply."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), ScriptedHandler)
        self.replies: list[Reply] = []
        self.request_count = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/continuum.fits"


class ScriptedHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        assert isinstance(self.server, ScriptedServer)
        self.server.request_count += 1
        status, body = self.server.replies.pop(0)
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[ScriptedServer]:
    monkeypatch.setattr("ptissunspot.download.RETRY_DELAYS_S", (0.0, 0.0))
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    scripted = ScriptedServer()
    thread = threading.Thread(target=scripted.serve_forever)
    thread.start()
    yield scripted
    scripted.shutdown()
    thread.join()
    scripted.server_close()


def test_body_is_returned(server: ScriptedServer) -> None:
    server.replies = [(200, b"SIMPLE  =")]
    assert fetch(server.url) == b"SIMPLE  ="


def test_server_error_is_retried(server: ScriptedServer) -> None:
    server.replies = [(503, b""), (200, b"SIMPLE  =")]
    assert fetch(server.url) == b"SIMPLE  ="


def test_missing_file_fails_without_retrying(server: ScriptedServer) -> None:
    server.replies = [(404, b"")]
    with pytest.raises(DownloadError, match=r"continuum\.fits: HTTP 404"):
        fetch(server.url)
    assert server.request_count == 1


def test_persistent_server_error_names_the_url(server: ScriptedServer) -> None:
    server.replies = [(503, b""), (503, b""), (503, b"")]
    with pytest.raises(DownloadError, match=r"continuum\.fits: HTTP 503"):
        fetch(server.url)


@pytest.mark.usefixtures("server")
def test_unreachable_host_is_a_download_error() -> None:
    # Port 1 on localhost refuses connections.
    with pytest.raises(DownloadError, match=r"http://127\.0\.0\.1:1/"):
        fetch("http://127.0.0.1:1/")
