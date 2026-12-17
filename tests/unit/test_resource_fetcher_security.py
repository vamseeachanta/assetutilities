# ABOUTME: Security regression tests for web-contextualization ResourceFetcher.
# ABOUTME: Pins the http/https scheme allowlist added in review 2026-05-23.

import importlib.util
import tempfile
from pathlib import Path

import pytest

# The module lives under a hyphenated directory ("web-contextualization") and
# is not importable as a normal package, so load it by file path.
_MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "modules"
    / "web-contextualization"
    / "resource_fetcher.py"
)


def _load_resource_fetcher():
    spec = importlib.util.spec_from_file_location(
        "resource_fetcher_under_test", _MODULE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ResourceFetcher


ResourceFetcher = _load_resource_fetcher()


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "gopher://example.com/1",
        "ftp://example.com/x",
        "FILE:///etc/passwd",
    ],
)
def test_fetch_rejects_non_http_schemes(url):
    """Non-http(s) schemes must be rejected before any fetch is attempted."""
    with tempfile.TemporaryDirectory() as tmp:
        fetcher = ResourceFetcher(cache_dir=Path(tmp))
        path, metadata = fetcher.fetch(url)

    assert path is None
    assert metadata["status"] == "failed"
    assert "scheme" in (metadata["error"] or "").lower()


def test_fetch_accepts_http_scheme_passes_validation(monkeypatch):
    """An http(s) URL passes the scheme gate and reaches the download step.

    The download methods are stubbed so the test makes no network call (a real
    call to an unroutable address waited out every timeout, about 150 s).
    """
    attempted = []

    def fake_download(self, url, output_path, metadata):
        attempted.append(url)
        metadata["error"] = "stubbed download failure"
        return False

    for name in ("_fetch_with_requests", "_fetch_with_wget", "_fetch_with_curl"):
        monkeypatch.setattr(ResourceFetcher, name, fake_download)

    with tempfile.TemporaryDirectory() as tmp:
        fetcher = ResourceFetcher(cache_dir=Path(tmp))
        path, metadata = fetcher.fetch("http://192.0.2.1/nope.html")

    error = (metadata.get("error") or "").lower()
    assert "scheme" not in error
    assert attempted, "an http URL must get past the scheme gate to a download"
