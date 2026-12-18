# ABOUTME: Runs the download_data configuration shapes through the engine without a network.
# ABOUTME: Covers the packaged defaults, the live test's input file and rejected shapes.

import io
import logging
import socket
import zipfile
from pathlib import Path

import pytest
import requests
import yaml
from assetutilities.common.download_data.dwnld_from_zipurl import DownloadDataFromURL
from assetutilities.engine import engine

HERE = Path(__file__).parent
FIRST = "https://example.invalid/first.zip"
SECOND = "https://example.invalid/second.zip"


@pytest.fixture(autouse=True)
def served(monkeypatch):
    """Serve one synthetic ZIP file for every address and record the addresses."""

    def no_network(*_args, **_kwargs):
        raise AssertionError("Offline tests must not open a connection")

    monkeypatch.setattr(socket, "create_connection", no_network)
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("wells.txt", "a,b\n1,2\n")
    addresses = []

    class Response:
        def __init__(self):
            self.content = content.getvalue()

        def raise_for_status(self):
            pass

    def get(url, **_options):
        addresses.append(url)
        return Response()

    monkeypatch.setattr(requests, "get", get)
    return addresses


def run(folder, input_data):
    path = folder / "download.yml"
    path.write_text(
        yaml.safe_dump({"basename": "download_data", "input_data": input_data}),
        encoding="utf-8",
    )
    return engine(str(path))


@pytest.mark.parametrize(
    "urls",
    [
        {"one": FIRST, "two": SECOND},
        [FIRST, SECOND],
        [{"url": FIRST}, {"url": SECOND}],
    ],
    ids=["mapping", "list", "list of mappings"],
)
def test_engine_downloads_only_the_given_addresses(tmp_path, served, urls):
    run(tmp_path, {"urls": urls, "out_directory": str(tmp_path / "new" / "out")})
    assert served == [FIRST, SECOND]
    written = sorted(path.name for path in (tmp_path / "new" / "out").iterdir())
    assert written == ["first_wells.csv", "second_wells.csv"]


def test_default_output_is_the_results_folder(tmp_path, served):
    run(tmp_path, {"urls": [FIRST]})
    assert (tmp_path / "results" / "first_wells.csv").read_text() == "a,b\n1,2\n"


@pytest.mark.parametrize(
    ("input_data", "message"),
    [
        ({}, "at least one address"),
        ({"urls": {}}, "at least one address"),
        ({"urls": FIRST}, "at least one address"),
        ({"urls": [FIRST, {"address": SECOND}]}, "entry 2 is not an address"),
        ({"urls": [" "]}, "entry 1 is not an address"),
    ],
)
def test_unusable_addresses_are_rejected_before_any_download(
    tmp_path, served, input_data, message
):
    with pytest.raises(ValueError, match=message):
        run(tmp_path, input_data)
    assert served == []


def test_unreadable_member_is_named_and_skipped(tmp_path, served, monkeypatch, caplog):
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("empty.txt", "")
        archive.writestr("wells.txt", "a,b\n1,2\n")
    response = requests.get(FIRST)
    response.content = content.getvalue()
    monkeypatch.setattr(requests, "get", lambda *_args, **_options: response)
    cfg = {"input_data": {"urls": [FIRST], "out_directory": str(tmp_path)}}
    with caplog.at_level(logging.WARNING):
        DownloadDataFromURL().router(cfg)
    assert [path.name for path in tmp_path.iterdir()] == ["first_wells.csv"]
    assert "Could not read empty.txt" in caplog.text


def test_live_input_file_has_a_supported_shape(tmp_path, served):
    cfg = yaml.safe_load((HERE / "dwnld_from_zipurl.yml").read_text(encoding="utf-8"))
    cfg["input_data"]["out_directory"] = str(tmp_path)
    DownloadDataFromURL().router(cfg)
    assert served == list(cfg["input_data"]["urls"].values())
    assert len(served) == 3
