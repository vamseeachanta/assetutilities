"""Offline examples for the ZIP-to-CSV boundary; no engineering data is used."""

import io
import zipfile

import pytest
import requests

from assetutilities.common.download_data.dwnld_from_zipurl import DownloadDataFromURL, _read_member


@pytest.fixture(autouse=True)
def reject_network(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("Offline ZIP tests must not send HTTP requests")

    monkeypatch.setattr(requests.sessions.Session, "request", unexpected_request)


def test_download_and_process_zip_mocked(monkeypatch, tmp_path):
    """Hand calculation: ZIP stem + '_' + member stem + '.csv'.

    APDRawData.zip and well_data/sample.csv yield APDRawData_sample.csv.
    Reading then writing the synthetic CSV preserves its header and sole row:
    a,b followed by 1,2. A directory member produces no output file.
    """
    payload = "a,b\n1,2\n"
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("well_data/", "")
        zipped.writestr("well_data/sample.csv", payload)
    calls = []

    class FakeResponse:
        content = archive.getvalue()

        def raise_for_status(self):
            calls.append("status checked")

    url = "https://example.invalid/APDRawData.zip"

    def fake_get(request_url, *, timeout):
        assert request_url == url
        assert timeout is not None
        return FakeResponse()

    monkeypatch.setattr(requests, "get", fake_get)
    cfg = {"input_data": {"out_directory": str(tmp_path)}}
    DownloadDataFromURL().download_and_process_zip(url, cfg)

    assert calls == ["status checked"]
    assert [path.name for path in tmp_path.iterdir()] == ["APDRawData_sample.csv"]
    assert (tmp_path / "APDRawData_sample.csv").read_text() == payload


def download_members(monkeypatch, tmp_path, members):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as zipped:
        for name, data in members.items():
            zipped.writestr(name, data)
    response = requests.Response()
    response.status_code = 200
    response._content = archive.getvalue()
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response)
    cfg = {"input_data": {
        "out_directory": tmp_path, "urls": ["https://example.invalid/wells.zip"],
    }}
    DownloadDataFromURL().router(cfg)


def test_all_depths_are_written(monkeypatch, tmp_path):
    data = "depth\n" + "".join(f"{n}\n" for n in range(1, 201))
    download_members(monkeypatch, tmp_path, {"log.csv": data})
    assert (tmp_path / "wells_log.csv").read_text() == data


def test_missing_timestamp_preserves_all_integer_keys(monkeypatch, tmp_path):
    # The first two keys are 100 ns apart, below the 256 ns float spacing here.
    rows = [f"{1767225600000000000 + i * 100},{15 if i == 0 else 100.5}," for i in range(100)]
    data = "\n".join(["time_ns,load,missing", *rows, ",50,", ""])
    download_members(monkeypatch, tmp_path, {"log.csv": data})
    assert (tmp_path / "wells_log.csv").read_text() == data


def test_zip_reader_requires_archive_and_member_objects():
    with zipfile.ZipFile(io.BytesIO(), "w") as archive:
        archive.writestr("table.csv", "value\n1\n")
        with pytest.raises(ValueError, match="member"):
            _read_member(archive, "table.csv")
        with pytest.raises(ValueError, match="archive"):
            _read_member(None, archive.infolist()[0])


@pytest.mark.parametrize("name,data", [
    ("well.pdf", b"%PDF-1.7\n%%EOF\n"),
    ("well.prj", b""),
    ("well.txt", b'depth\n"unterminated\n'),
])
@pytest.mark.parametrize("sidecar_first", [True, False])
def test_unreadable_sidecar_does_not_claim_csv(monkeypatch, tmp_path, name, data, sidecar_first):
    csv = "depth\n50\n"
    members = {name: data, "well.csv": csv}
    if not sidecar_first:
        members = dict(reversed(members.items()))
    download_members(monkeypatch, tmp_path, members)
    assert (tmp_path / "wells_well.csv").read_text() == csv


def test_duplicate_outputs_rejected_before_extraction(monkeypatch, tmp_path):
    members = {
        "other.csv": "x\n1\n",
        "A/log.csv": "depth\n50\n",
        "B/log.csv": "depth\n200\n",
    }
    with pytest.raises(ValueError, match="wells_log.csv"):
        download_members(monkeypatch, tmp_path, members)
    assert not list(tmp_path.iterdir())


def test_http_failure_writes_no_output(monkeypatch, tmp_path):
    """A failed HTTP status raises before ZIP processing; output set is empty."""

    class FailedResponse:
        def raise_for_status(self):
            raise requests.HTTPError("synthetic response failure")

    url = "https://example.invalid/archive.zip"

    def fake_get(request_url, *, timeout):
        assert request_url == url
        assert timeout is not None
        return FailedResponse()

    monkeypatch.setattr(requests, "get", fake_get)
    cfg = {"input_data": {"out_directory": str(tmp_path)}}
    with pytest.raises(requests.HTTPError, match="synthetic response failure"):
        DownloadDataFromURL().download_and_process_zip(
            url,
            cfg,
        )
    assert list(tmp_path.iterdir()) == []


def test_hardlinked_zip_outputs_rejected_before_extraction(monkeypatch, tmp_path):
    first, last = tmp_path / "wells_first.csv", tmp_path / "wells_last.csv"
    first.write_text("preserve\n")
    last.hardlink_to(first)
    members = {"other.csv": "x\n1\n", "first.csv": "x\n50\n", "last.csv": "x\n200\n"}
    with pytest.raises(ValueError, match="Duplicate ZIP output"):
        download_members(monkeypatch, tmp_path, members)
    assert first.read_text() == last.read_text() == "preserve\n"
    assert not (tmp_path / "wells_other.csv").exists()


@pytest.mark.parametrize("field", ["url", "out_directory"])
@pytest.mark.parametrize("bad", [None, False, float("nan"), " ", "bad\x00path"])
def test_invalid_zip_arguments_rejected_before_request(tmp_path, field, bad):
    url = bad if field == "url" else "https://example.invalid/test.zip"
    cfg = {"input_data": {"out_directory": bad if field == "out_directory" else tmp_path}}
    with pytest.raises(ValueError, match=field):
        DownloadDataFromURL().download_and_process_zip(url, cfg)
