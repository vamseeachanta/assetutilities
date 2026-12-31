# ABOUTME: Tests for downloading a file with GetData, against a server on this machine.
# ABOUTME: Checks the saved bytes and that a failed download keeps the previous file.

import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests
from assetutilities.common.data import GetData

CONTENT = bytes(range(256)) * 8192  # 2 MB, so it arrives in more than one chunk


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/missing"):
            self.send_error(404)
            return
        if self.path.startswith(("/empty", "/partial")):
            partial = self.path.startswith("/partial")
            self.send_response(206 if partial else 204)
            if partial:
                self.send_header("Content-Range", "bytes 0-4/11")
            self.end_headers()
            if partial:
                self.wfile.write(b"first")
            return
        self.send_response(200)
        # The broken file announces more bytes than it sends.
        extra = 10 if self.path.startswith("/broken") else 0
        self.send_header("Content-Length", str(len(CONTENT) + extra))
        self.end_headers()
        self.wfile.write(CONTENT)

    def log_message(self, *_args):
        pass


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()
    thread.join()


def _names(folder):
    return sorted(path.name for path in folder.iterdir())


@pytest.mark.parametrize("address", ["/a%20b/raw%20data.zip", "/raw data.zip?x=/y.txt"])
def test_file_is_saved_under_its_own_name(server, tmp_path, address):
    folder = tmp_path / "new" / "folder"
    result = GetData().download_file_from_url(
        {"url": server + address, "download_to": str(folder)}
    )
    assert result == {"filename": str(folder / "raw data.zip"), "result": True}
    assert (folder / "raw data.zip").read_bytes() == CONTENT
    assert _names(folder) == ["raw data.zip"]


@pytest.mark.parametrize("mask", [0o002, 0o077])
def test_download_uses_normal_file_permissions(server, tmp_path, mask):
    reference = tmp_path / "reference"
    previous = os.umask(mask)
    try:
        reference.write_bytes(b"")
        GetData().download_file_from_url({"url": f"{server}/data.zip", "download_to": tmp_path})
    finally:
        os.umask(previous)
    assert (tmp_path / "data.zip").stat().st_mode == reference.stat().st_mode


def test_an_existing_file_is_replaced(server, tmp_path):
    (tmp_path / "data.zip").write_bytes(b"old")
    cfg = {"url": f"{server}/data.zip", "download_to": str(tmp_path)}
    GetData().download_file_from_url(cfg)
    assert (tmp_path / "data.zip").read_bytes() == CONTENT


@pytest.mark.parametrize("kind", ["missing", "broken", "empty", "partial"])
def test_a_failed_download_keeps_the_old_file(server, tmp_path, kind):
    (tmp_path / "data.zip").write_bytes(b"prior bytes")
    cfg = {"url": f"{server}/{kind}/data.zip", "download_to": str(tmp_path)}
    with pytest.raises(requests.RequestException):
        GetData().download_file_from_url(cfg)
    assert (tmp_path / "data.zip").read_bytes() == b"prior bytes"
    assert _names(tmp_path) == ["data.zip"]


def test_an_address_without_a_file_name_is_refused(tmp_path):
    cfg = {"url": "http://127.0.0.1/", "download_to": str(tmp_path)}
    with pytest.raises(ValueError, match="file name"):
        GetData().download_file_from_url(cfg)


@pytest.mark.parametrize("kind", ["missing", "broken", "complete"])
def test_download_preserves_unrelated_partial_file(server, tmp_path, kind):
    other = tmp_path / "loads.csv.part"
    other.write_bytes(b"resume")
    cfg = {"url": f"{server}/{kind}/loads.csv", "download_to": str(tmp_path)}
    if kind == "complete":
        GetData().download_file_from_url(cfg)
    else:
        with pytest.raises(requests.RequestException):
            GetData().download_file_from_url(cfg)
    assert other.read_bytes() == b"resume"
