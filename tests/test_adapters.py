import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from venturi.adapters.http_source import HttpSourceClient
from venturi.adapters.local_landing import LocalLandingStore
from venturi.ports.source import SourceUnavailableError


@pytest.fixture
def http_server():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            if self.path.startswith("/ok"):
                body = b"a;b\n1;2\n"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(int(self.path.strip("/").split("?")[0]))

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", calls
    server.shutdown()


def _client(retries=2) -> HttpSourceClient:
    return HttpSourceClient(timeout_seconds=5, retries=retries, backoff_seconds=0, user_agent="test")


def test_http_fetch_with_params(http_server):
    base, calls = http_server
    assert _client().fetch(f"{base}/ok", {"where": "a b"}, "Test") == b"a;b\n1;2\n"
    assert calls == ["/ok?where=a+b"]


def test_http_server_error_is_retried_then_readable(http_server):
    base, calls = http_server
    with pytest.raises(SourceUnavailableError, match="RTE eco2mix injoignable : HTTP 503"):
        _client(retries=2).fetch(f"{base}/503", {}, "RTE eco2mix")
    assert len(calls) == 2


def test_http_client_error_is_not_retried(http_server):
    base, calls = http_server
    with pytest.raises(SourceUnavailableError):
        _client(retries=3).fetch(f"{base}/404", {}, "Open-Meteo")
    assert len(calls) == 1


def test_local_landing_save_list_purge(tmp_path):
    landing = LocalLandingStore(tmp_path)
    old = landing.save("data/raw/src/x/", b"old", "csv", datetime(2026, 12, 1, tzinfo=UTC))
    new = landing.save("data/raw/src/x/", b"new", "csv", datetime(2026, 12, 5, 8, 30, tzinfo=UTC))
    assert new.path.endswith("20261205T083000Z.csv")

    files = landing.list_files("data/raw/src/x/")
    assert {f.path for f in files} == {old.path, new.path}
    # Aucun fichier temporaire ne reste dans le dossier.
    assert not list((tmp_path / "data/raw/src/x").glob(".*"))
    # La purge se base sur la date du fichier : tout est plus récent qu'hier.
    assert landing.purge("data/raw/src/x/", datetime.now(UTC) - timedelta(days=1)) == 0
    assert landing.purge("data/raw/src/x/", datetime.now(UTC) + timedelta(minutes=1)) == 2
    assert landing.list_files("data/raw/missing/") == []
